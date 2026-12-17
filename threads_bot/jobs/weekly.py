"""F7 → F1. 週次（月曜9:00）：学習ループ → 翌週分の下書き生成。"""
from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any, Dict, List

from .. import generator, learning
from ..config import PLACEHOLDER_MARKS, TYPE_LABELS
from ..context import Context
from ..linkutil import build_line_url
from ..store import DAILY, QUEUE, STATUS_APPROVED, STATUS_DRAFT
from ..timeutil import fmt, parse_sheet_datetime

log = logging.getLogger(__name__)


def learn(ctx: Context, queue_rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    ic = ctx.cfg["insights"]
    daily = ctx.store.read(DAILY)
    since = learning.weeks_ago(ctx.now(), int(ic.get("learning_weeks", 4)))
    top = learning.top_posts(daily, queue_rows, since=since, tzname=ctx.tzname,
                             n=int(ic.get("top_posts_for_prompt", 5)),
                             min_views=int(ic.get("min_views_for_ranking", 30)))
    stats = learning.type_stats(daily, since=since, tzname=ctx.tzname)
    msg = ["📈 週次の振り返り（直近{}週）".format(ic.get("learning_weeks", 4))]
    if top:
        msg.append("反応が良かった投稿 TOP{}:".format(len(top)))
        for i, t in enumerate(top, 1):
            msg.append(f"{i}. [{t['type']}] {t['er']:.1%}（表示{t['views']}）{t['body'][:40]}…")
    else:
        msg.append("まだランキングに使える数値がありません")
    msg.append(learning.ratio_suggestion(stats, ctx.cfg["posting"].get("type_ratio") or {}))
    ctx.notifier.send("\n".join(msg))
    return top


def config_warnings(cfg: Dict[str, Any]) -> List[str]:
    w = []
    for k in ("daily_wage", "area", "hours", "work", "contract_type"):
        v = str(cfg["job"].get(k, ""))
        if not v.strip() or any(m in v for m in PLACEHOLDER_MARKS):
            w.append(f"config.yaml の job.{k} が未記入です（「{v}」）")
    if not cfg["line"].get("line_url_post"):
        w.append("config.yaml の line.line_url_post が未設定です（投稿時に失敗します）")
    if not cfg["line"].get("line_url_reply"):
        w.append("config.yaml の line.line_url_reply が未設定です（自動返信できません）")
    return w


def next_start(ctx: Context, queue_rows: List[Dict[str, Any]]) -> date:
    """下書きの開始日：明日、またはキューの最後の予定日の翌日の遅い方。"""
    tomorrow = (ctx.now() + timedelta(days=1)).date()
    last = None
    for r in queue_rows:
        d = parse_sheet_datetime(r.get("予定日時", ""), ctx.tzname)
        if d and (last is None or d.date() > last):
            last = d.date()
    if last and last + timedelta(days=1) > tomorrow:
        return last + timedelta(days=1)
    return tomorrow


def run(ctx: Context) -> Dict[str, Any]:
    queue = ctx.store.read(QUEUE)
    try:
        top = learn(ctx, queue)
    except Exception as e:  # noqa: BLE001 学習に失敗しても生成は続ける
        log.exception("学習ループに失敗")
        ctx.notifier.error("週次の振り返りに失敗しました（下書き生成は続けます）", e)
        top = []
    return generate(ctx, queue, top)


def regenerate(ctx: Context) -> Dict[str, Any]:
    """これから先の「下書き」をすべて消して、作り直す（承認済み・投稿済みは残す）。"""
    now = ctx.now()
    queue = ctx.store.read(QUEUE)
    targets = []
    for r in queue:
        when = parse_sheet_datetime(r.get("予定日時", ""), ctx.tzname)
        if (r.get("status") or "").strip() == STATUS_DRAFT and not (r.get("投稿ID") or "").strip() \
                and when is not None and when > now:
            targets.append(r["_row"])
    ctx.store.delete_rows(QUEUE, targets)
    ctx.notifier.send(f"🗑 これから先の下書き{len(targets)}本を消して、作り直します")
    remaining = ctx.store.read(QUEUE)
    return generate(ctx, remaining, [])


def topup(ctx: Context, min_days: int = 3) -> Dict[str, Any]:
    """予定の残りが min_days 日を切ったら、次の分の下書きを作る（月曜の定期実行が動かなかったときの保険）。"""
    queue = ctx.store.read(QUEUE)
    start = next_start(ctx, queue)
    if start > (ctx.now() + timedelta(days=min_days)).date():
        return {"created": 0}
    log.info("予定が %s までしかないので、下書きを追加で作ります", start - timedelta(days=1))
    return generate(ctx, queue, [])


def refresh(ctx: Context) -> Dict[str, Any]:
    """明日以降のまだ投稿していない分（承認・下書き）を作り直す。設定（求人の魅力など）を変えたとき用。
    作り直し前に承認済みだった場合は、新しい投稿も「承認」にする。"""
    tomorrow = (ctx.now() + timedelta(days=1)).date()
    queue = ctx.store.read(QUEUE)
    targets, was_approved = [], False
    for r in queue:
        st = (r.get("status") or "").strip()
        when = parse_sheet_datetime(r.get("予定日時", ""), ctx.tzname)
        if st in (STATUS_DRAFT, STATUS_APPROVED) and not (r.get("投稿ID") or "").strip() \
                and when is not None and when.date() >= tomorrow:
            targets.append(r["_row"])
            was_approved = was_approved or st == STATUS_APPROVED
    ctx.store.delete_rows(QUEUE, targets)
    ctx.notifier.send(f"🔄 明日以降の未投稿{len(targets)}本を、今の設定で作り直します")
    result = generate(ctx, ctx.store.read(QUEUE), [], status=STATUS_APPROVED if was_approved else STATUS_DRAFT)
    return result


def generate(ctx: Context, queue: List[Dict[str, Any]], top: List[Dict[str, Any]],
             status: str = STATUS_DRAFT) -> Dict[str, Any]:
    pc = ctx.cfg["posting"]
    warnings = config_warnings(ctx.cfg)
    if warnings:
        ctx.notifier.send("📝 設定の確認をお願いします\n" + "\n".join("・" + w for w in warnings))
        if pc.get("auto_approve"):
            ctx.notifier.send("⚠️ auto_approve が true のまま求人情報が未記入なので、下書き生成を中止しました")
            return {"created": 0}

    if ctx.llm is None:
        raise RuntimeError("ANTHROPIC_API_KEY が未設定のため下書きを作れません")

    start = next_start(ctx, queue)
    if start > (ctx.now() + timedelta(days=14)).date():
        ctx.notifier.send(f"ℹ️ 下書きは {start - timedelta(days=1)} まで既にあるので、今回は作りませんでした")
        return {"created": 0}

    days = int(pc.get("days_per_batch", 7))
    tzinfo = ctx.now().tzinfo
    slots = generator.build_slots(start, days, pc.get("times") or [], pc.get("type_ratio") or {},
                                  bool(ctx.cfg["job"].get("voices")), tzinfo)
    recent = [r.get("本文", "") for r in queue if r.get("本文")][-30:]
    lc = ctx.cfg["line"]
    sample_url = build_line_url(lc.get("line_url_post") or "https://lin.ee/xxxxxxxxxxxxxxxxxxxx",
                                add_tracking=bool(lc.get("add_tracking_params")), pid="q20260101-01")

    drafts, failed = generator.generate(ctx.llm, ctx.cfg, slots, recent, top, sample_url)

    seq_by_day: Dict[str, int] = {}
    rows = []
    for d in drafts:
        day = d["when"].strftime("%Y%m%d")
        seq_by_day[day] = seq_by_day.get(day, 0) + 1
        rows.append({
            "id": f"{day}-{seq_by_day[day]:02d}",
            "予定日時": fmt(d["when"]),
            "タイプ": TYPE_LABELS.get(d["type"], d["type"]),
            "本文": d["body"],
            "画像URL(任意)": "",
            "status": status,
        })
    # 下書き追加はシートへの書き込みだけ（Threadsには出ない）なので DRY_RUN でも行う
    ctx.store.append(QUEUE, rows)

    msg = [f"✍️ 下書きを{len(rows)}本作りました（{start}〜{start + timedelta(days=days - 1)}）",
           ("承認済みとして登録したので、そのまま予定どおり投稿されます" if status == STATUS_APPROVED else
            "スプレッドシート「投稿キュー」で内容を確認し、OKなら status を「承認」に変えてください")]
    if failed:
        msg.append(f"⚠️ 作れなかった枠が{len(failed)}件あります:")
        msg += ["・" + f for f in failed]
    ctx.notifier.send("\n".join(msg))
    return {"created": len(rows), "failed": len(failed)}
