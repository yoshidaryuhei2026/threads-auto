"""F6. インサイト記録と日次レポート（毎日23:30）。"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from .. import learning
from ..context import Context
from ..store import ACCOUNT, DAILY, QUEUE, REPLY_LOG
from ..threads_api import ThreadsAPIError
from ..timeutil import fmt, parse_api_timestamp

log = logging.getLogger(__name__)


def _line_urls(cfg: Dict[str, Any]) -> List[str]:
    lc = cfg["line"]
    return [u.split("?")[0] for u in (lc.get("line_url_post"), lc.get("line_url_reply"),
                                       lc.get("line_url_profile")) if u]


def run(ctx: Context) -> Dict[str, Any]:
    now = ctx.now()
    today = now.strftime("%Y-%m-%d")
    lookback = int(ctx.cfg["insights"].get("lookback_days", 14))

    queue = {r.get("投稿ID"): r for r in ctx.store.read(QUEUE) if r.get("投稿ID")}
    posts = ctx.api.list_my_threads(since=now - timedelta(days=lookback))

    rows: List[Dict[str, Any]] = []
    errors = 0
    for p in posts:
        pid = str(p.get("id"))
        try:
            m = ctx.api.media_insights(pid)
        except ThreadsAPIError as e:
            errors += 1
            log.warning("投稿 %s の数値取得に失敗: %s", pid, e)
            continue
        ts = parse_api_timestamp(p.get("timestamp") or "")
        rows.append({
            "記録日": today,
            "投稿ID": pid,
            "投稿日時": fmt(ts.astimezone(now.tzinfo)) if ts else "",
            "タイプ": (queue.get(pid) or {}).get("タイプ") or "手動投稿",
            "本文冒頭": (p.get("text") or "")[:40].replace("\n", " "),
            **{k: m.get(k, 0) for k in ("views", "likes", "replies", "reposts", "quotes")},
            "エンゲージメント率": f"{learning.engagement_rate(m):.4f}",
        })

    prev_daily = [r for r in ctx.store.read(DAILY) if (r.get("記録日") or "") < today]
    ctx.store.append(DAILY, rows)

    followers: Optional[int] = None
    try:
        followers = ctx.api.followers_count()
    except ThreadsAPIError as e:
        log.warning("フォロワー数の取得に失敗: %s", e)
    line_clicks = total_clicks = ""
    try:
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        clicks = ctx.api.link_clicks(start, now)
        total_clicks = sum(v for _, v in clicks)
        urls = _line_urls(ctx.cfg)
        line_clicks = sum(v for u, v in clicks if any(u.startswith(x) for x in urls))
    except ThreadsAPIError as e:
        log.info("リンククリック数は取得できませんでした: %s", e)

    prev_acc = [r for r in ctx.store.read(ACCOUNT) if (r.get("記録日") or "") < today]
    ctx.store.append(ACCOUNT, [{"記録日": today, "フォロワー数": "" if followers is None else followers,
                                "LINEリンククリック数": line_clicks, "全リンククリック数": total_clicks}])

    report = build_report(ctx, now, posts, rows, prev_daily, prev_acc, followers, line_clicks)
    if errors:
        report += f"\n（{errors}件の投稿で数値を取得できませんでした）"
    ctx.notifier.send(report)
    return {"recorded": len(rows)}


def build_report(ctx: Context, now: datetime, posts, rows, prev_daily, prev_acc,
                 followers: Optional[int], line_clicks) -> str:
    today = now.strftime("%Y-%m-%d")
    posted_today = 0
    for p in posts:
        ts = parse_api_timestamp(p.get("timestamp") or "")
        if ts and ts.astimezone(now.tzinfo).strftime("%Y-%m-%d") == today:
            posted_today += 1

    logs_today = [r for r in ctx.store.read(REPLY_LOG) if (r.get("記録日時") or "").startswith(today)]
    replied = sum(1 for r in logs_today if r.get("対応") == "返信済み")
    interest = sum(1 for r in logs_today if r.get("判定") == "興味あり")
    hidden = sum(1 for r in logs_today if r.get("対応") == "非表示")

    fdiff = ""
    if followers is not None:
        last = next((r for r in reversed(prev_acc) if str(r.get("フォロワー数") or "").strip()), None)
        if last:
            d = followers - int(float(last["フォロワー数"]))
            fdiff = f"（{'+' if d >= 0 else ''}{d}）"

    prev = learning.latest_per_post(prev_daily)
    best = None
    for r in rows:
        before = int(float((prev.get(r["投稿ID"]) or {}).get("views") or 0))
        gain = int(r["views"]) - before
        if best is None or gain > best[0]:
            best = (gain, r)

    lines = [f"📊 日次レポート {now.month}/{now.day}",
             f"投稿 {posted_today}本／自動返信 {replied}件（うち興味あり {interest}件）／非表示 {hidden}件",
             f"フォロワー {followers if followers is not None else '取得失敗'}{fdiff}"]
    if line_clicks != "":
        lines.append(f"LINEリンクのクリック（今日）: {line_clicks}")
    if best and best[0] > 0:
        r = best[1]
        lines.append(f"一番伸びた投稿: [{r['タイプ']}] +{best[0]}表示「{r['本文冒頭']}…」")

    stats: Dict[str, List[float]] = {}
    for r in rows:
        stats.setdefault(r["タイプ"], []).append(learning.engagement_rate(r))
    if stats:
        lines.append("タイプ別 平均エンゲージメント率（直近{}日）:".format(ctx.cfg["insights"].get("lookback_days", 14)))
        for t, v in sorted(stats.items(), key=lambda x: -sum(x[1]) / len(x[1])):
            lines.append(f"・{t}: {sum(v) / len(v):.1%}（{len(v)}投稿）")
    return "\n".join(lines)
