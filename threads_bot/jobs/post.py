"""F3. 自動投稿（15分ごと）。

承認済み かつ 予定日時を過ぎた投稿を、古い順に投稿する。
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Dict, List, Optional

from .. import generator, textcheck
from ..context import Context
from ..linkutil import PLACEHOLDER, build_line_url, render_body
from ..store import QUEUE, STATUS_APPROVED, STATUS_DRAFT, STATUS_FAILED, STATUS_POSTED, STATUS_REJECTED
from ..threads_api import ThreadsAPIError
from ..timeutil import fmt, parse_sheet_datetime

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 3


def due_items(ctx: Context) -> List[Dict[str, Any]]:
    """投稿してよい行。予定時刻の early_minutes 分前から対象にする（GitHubの起動が不規則なため）。"""
    now = ctx.now() + timedelta(minutes=int(ctx.cfg["posting"].get("early_minutes", 0) or 0))
    auto = bool(ctx.cfg["posting"].get("auto_approve"))
    ok_status = {STATUS_APPROVED} | ({STATUS_DRAFT} if auto else set())
    items = []
    for r in ctx.store.read(QUEUE):
        if (r.get("status") or "").strip() not in ok_status:
            continue
        if (r.get("投稿ID") or "").strip():  # 冪等性：投稿IDがある行は二度と投稿しない
            continue
        when = parse_sheet_datetime(r.get("予定日時", ""), ctx.tzname)
        if when is None:
            log.warning("行%s: 予定日時「%s」が読めません", r["_row"], r.get("予定日時"))
            continue
        if when <= now:
            items.append({**r, "_when": when})
    items.sort(key=lambda r: (r["_when"], r["_row"]))
    return items


def render(ctx: Context, item: Dict[str, Any]) -> str:
    lc = ctx.cfg["line"]
    if not lc.get("line_url_post"):
        return (item.get("本文") or "").strip()  # {line_url} を残したまま → 未設定エラーにする
    url = build_line_url(lc.get("line_url_post", ""), add_tracking=bool(lc.get("add_tracking_params")),
                         pid=f"q{item.get('id', '')}")
    return render_body(item.get("本文", ""), url).strip()


def _find_existing(recent: List[Dict[str, Any]], text: str) -> Optional[str]:
    target = textcheck.normalize(text)
    for p in recent:
        if textcheck.normalize(p.get("text") or "") == target:
            return str(p.get("id"))
    return None


def run(ctx: Context) -> Dict[str, int]:
    result = {"posted": 0, "failed": 0}
    items = due_items(ctx)
    pc = ctx.cfg["posting"]
    now = ctx.now()
    max_delay = int(pc.get("max_delay_minutes", 0) or 0)
    late = [r for r in items if r["_when"].date() < now.date()
            or (max_delay and now - r["_when"] > timedelta(minutes=max_delay))]
    for r in late:
        log.warning("行%s: 予定（%s）に間に合わなかったので見送ります", r["_row"], r.get("予定日時"))
        if not ctx.dry_run:
            ctx.store.update(QUEUE, r["_row"], {"status": STATUS_REJECTED,
                                                "エラー": "予定の日（時刻）に投稿できなかったため見送り"})
    if late:
        ctx.notifier.send(f"⏭ 予定に間に合わなかった投稿{len(late)}本を見送りました")
    items = [r for r in items if r not in late]
    if items:
        hours = pc.get("active_hours") or [0, 24]
        if not (int(hours[0]) <= now.hour < int(hours[1])):
            log.info("投稿する時間帯（%s時〜%s時）の外なので見送ります", hours[0], hours[1])
            return result
        gap = int(pc.get("min_interval_minutes", 0) or 0)
        last = max((t for t in (parse_sheet_datetime(r.get("投稿日時", ""), ctx.tzname)
                                for r in ctx.store.read(QUEUE) if (r.get("投稿ID") or "").strip()) if t),
                   default=None)
        if gap and last and now - last < timedelta(minutes=gap):
            log.info("前回の投稿（%s）から%d分たっていないので見送ります", fmt(last), gap)
            return result
    if not items:
        log.info("投稿する予定のものはありません")
        return result

    limit = ctx.api.publishing_limit()
    if limit["posts_remaining"] <= 0:
        ctx.notifier.send("⚠️ Threadsの24時間の投稿上限（250件）に達しているため、投稿を見送りました")
        return result

    max_n = int(ctx.cfg["posting"].get("max_posts_per_run", 1) or 1)
    try:
        recent = ctx.api.list_my_threads(since=ctx.now() - timedelta(days=3), max_items=50)
    except ThreadsAPIError as e:
        log.warning("直近投稿の取得に失敗（二重投稿チェックを省略）: %s", e)
        recent = []

    for item in items[:max_n]:
        row = item["_row"]
        text = render(ctx, item)
        image = (item.get("画像URL(任意)") or "").strip() or None

        problems = []
        if not generator.link_in_post(ctx.cfg) and generator.has_link(item.get("本文", "")):
            problems.append("本文にURLが入っています（posting.link_in_post が false のため投稿しません）")
        elif PLACEHOLDER in text:
            problems.append("LINE URL（line_url_post）が config.yaml に未設定です")
        problems += textcheck.validate_post(text, ng_words=ctx.cfg.get("ng_words") or [],
                                            max_emoji=99, required_hashtags=None)
        if problems:
            _fail(ctx, item, "／".join(problems))
            result["failed"] += 1
            continue

        post_text, poll = textcheck.split_poll(text)
        problems = textcheck.poll_errors(poll)
        if problems:
            _fail(ctx, item, "／".join(problems))
            result["failed"] += 1
            continue
        text = post_text
        existing = _find_existing(recent, text)
        if existing:
            log.warning("行%s: 同じ本文が既に投稿されています（ID %s）。二重投稿を防ぎました", row, existing)
            if not ctx.dry_run:
                ctx.store.update(QUEUE, row, {"status": STATUS_POSTED, "投稿ID": existing,
                                              "エラー": "既存の同じ投稿を検出（二重投稿防止）"})
            continue

        last_err: Optional[Exception] = None
        media_id = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                media_id = ctx.api.post(post_text, image_url=image, poll=poll)
                break
            except ThreadsAPIError as e:
                last_err = e
                log.warning("行%s: 投稿失敗 %d/%d回目: %s", row, attempt, MAX_ATTEMPTS, e)
                if not e.retryable or attempt == MAX_ATTEMPTS:
                    break
                ctx.sleep(5 * 2 ** (attempt - 1))  # 5秒 → 10秒（指数バックオフ）
                # 実は成功していた場合に備えて再確認
                try:
                    recent = ctx.api.list_my_threads(since=ctx.now() - timedelta(hours=2), max_items=20)
                    media_id = _find_existing(recent, text)
                    if media_id:
                        break
                except ThreadsAPIError:
                    pass

        if media_id:
            if ctx.dry_run:
                log.info("[DRY RUN] 行%s を「投稿済み」にするはずだった", row)
            else:
                ctx.store.update(QUEUE, row, {"status": STATUS_POSTED, "投稿ID": media_id,
                                              "投稿日時": fmt(ctx.now()), "エラー": ""})
            result["posted"] += 1
            log.info("行%s を投稿しました（ID %s）", row, media_id)
        else:
            _fail(ctx, item, str(last_err))
            result["failed"] += 1
    return result


def _fail(ctx: Context, item: Dict[str, Any], reason: str) -> None:
    row = item["_row"]
    if ctx.dry_run:
        log.warning("[DRY RUN] 行%s は失敗扱いになるはずだった: %s", row, reason)
    else:
        ctx.store.update(QUEUE, row, {"status": STATUS_FAILED, "エラー": reason[:500]})
    ctx.notifier.send(f"❌ 投稿に失敗しました（シート{row}行目 / id {item.get('id')}）\n理由: {reason}\n"
                      f"本文を直して status を「承認」に戻すと再投稿されます")
