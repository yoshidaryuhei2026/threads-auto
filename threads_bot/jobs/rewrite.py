"""手動：これから投稿する分（承認・下書き）のうち、今のルール（NGワード・使えない表現など）に
合わなくなったものだけを書き直す。status はそのまま残す。"""
from __future__ import annotations

import logging
from typing import Any, Dict

from .. import generator
from ..config import LABEL_TO_TYPE
from ..context import Context
from ..linkutil import build_line_url
from ..store import QUEUE, STATUS_APPROVED, STATUS_DRAFT
from ..timeutil import parse_sheet_datetime

log = logging.getLogger(__name__)


def run(ctx: Context) -> Dict[str, Any]:
    now = ctx.now()
    queue = ctx.store.read(QUEUE)
    lc = ctx.cfg["line"]
    sample_url = build_line_url(lc.get("line_url_post") or "https://lin.ee/xxxxxxxxxxxxxxxxxxxx",
                                add_tracking=bool(lc.get("add_tracking_params")), pid="q20260101-01")
    targets = []
    for r in queue:
        if (r.get("status") or "").strip() not in (STATUS_APPROVED, STATUS_DRAFT) or (r.get("投稿ID") or "").strip():
            continue
        when = parse_sheet_datetime(r.get("予定日時", ""), ctx.tzname)
        ptype = LABEL_TO_TYPE.get((r.get("タイプ") or "").strip())
        if when is None or when <= now or ptype is None:
            continue
        _, errs = generator.check_draft(r.get("本文", ""), ptype, ctx.cfg, sample_url, [])
        if errs:
            targets.append((r, when, ptype, errs))
    if not targets:
        ctx.notifier.send("ℹ️ 書き直しが必要な投稿はありませんでした")
        return {"rewritten": 0, "failed": 0}
    if ctx.llm is None:
        raise RuntimeError("ANTHROPIC_API_KEY が未設定のため書き直せません")

    keep = [r.get("本文", "") for r in queue if r.get("本文") and all(r is not t[0] for t in targets)][-30:]
    slots = [(when, ptype) for _, when, ptype, _ in targets]
    drafts, failed = generator.generate(ctx.llm, ctx.cfg, slots, keep, [], sample_url)
    by_when = {(d["when"], d["type"]): d["body"] for d in drafts}
    done = []
    for r, when, ptype, errs in targets:
        body = by_when.get((when, ptype))
        if body is None:
            continue
        ctx.store.update(QUEUE, r["_row"], {"本文": body})
        done.append(f"・{r.get('予定日時')} {r.get('タイプ')}（{'／'.join(errs)}）")
    msg = [f"✏️ ルールに合わない投稿を{len(done)}本書き直しました（status はそのまま）"] + done
    if failed:
        msg.append(f"⚠️ 書き直せなかった投稿が{len(failed)}本あります（元の本文のまま）:")
        msg += ["・" + f for f in failed]
    ctx.notifier.send("\n".join(msg))
    return {"rewritten": len(done), "failed": len(failed)}
