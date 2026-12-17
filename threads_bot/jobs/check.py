"""手動：シートで「投稿済み」の投稿が Threads 上に残っているか確認する（削除・非公開の検出）。"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Dict

from ..context import Context
from ..store import QUEUE

log = logging.getLogger(__name__)


def run(ctx: Context, days: int = 14) -> Dict[str, Any]:
    live = {str(t.get("id")): t for t in ctx.api.list_my_threads(ctx.now() - timedelta(days=days))}
    posted = [r for r in ctx.store.read(QUEUE) if (r.get("投稿ID") or "").strip()]
    missing = [r for r in posted if r["投稿ID"].strip() not in live]
    for r in posted:
        state = "なし（削除？）" if r in missing else "あり"
        log.info("行%s %s [%s] %s → %s「%s」", r["_row"], r.get("投稿日時") or r.get("予定日時"),
                 r.get("タイプ"), r["投稿ID"], state, (r.get("本文") or "").replace("\n", " ")[:40])
    sheet_ids = {r["投稿ID"].strip() for r in posted}
    for t in live.values():
        if str(t.get("id")) not in sheet_ids:
            log.info("シート外の投稿 %s %s「%s」", t.get("timestamp"), t.get("id"),
                     (t.get("text") or "").replace("\n", " ")[:40])
    upcoming = [r for r in ctx.store.read(QUEUE)
                if (r.get("status") or "").strip() in ("承認", "下書き") and not (r.get("投稿ID") or "").strip()]
    for r in upcoming[:10]:
        log.info("予定 行%s %s [%s] %s\n%s", r["_row"], r.get("予定日時"), r.get("タイプ"), r.get("status"), r.get("本文"))
    lines = [f"🔎 投稿チェック：シートの投稿済み{len(posted)}本のうち、Threadsに無いもの{len(missing)}本"]
    for r in missing:
        lines.append(f"・{r.get('投稿日時') or r.get('予定日時')} [{r.get('タイプ')}] {(r.get('本文') or '').replace(chr(10), ' ')[:30]}…")
    ctx.notifier.send("\n".join(lines))
    return {"posted": len(posted), "live": len(live), "missing": len(missing)}
