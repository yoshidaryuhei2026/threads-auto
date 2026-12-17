"""手動：下書きをまとめて承認する。予定時刻を過ぎた下書きは遅れて出ないよう「却下」にする。"""
from __future__ import annotations

import logging
from typing import Any, Dict

from ..context import Context
from ..store import QUEUE, STATUS_APPROVED, STATUS_DRAFT, STATUS_REJECTED
from ..timeutil import parse_sheet_datetime

log = logging.getLogger(__name__)


def run(ctx: Context) -> Dict[str, Any]:
    now = ctx.now()
    approved = rejected = 0
    for r in ctx.store.read(QUEUE):
        if (r.get("status") or "").strip() != STATUS_DRAFT or (r.get("投稿ID") or "").strip():
            continue
        when = parse_sheet_datetime(r.get("予定日時", ""), ctx.tzname)
        if when is None:
            continue
        if when > now:
            ctx.store.update(QUEUE, r["_row"], {"status": STATUS_APPROVED})
            approved += 1
        else:
            ctx.store.update(QUEUE, r["_row"], {"status": STATUS_REJECTED})
            rejected += 1
    ctx.notifier.send(f"✅ 下書き{approved}本を承認しました（予定時刻を過ぎた{rejected}本は却下）")
    return {"approved": approved, "rejected": rejected}
