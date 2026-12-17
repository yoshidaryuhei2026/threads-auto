"""F4. コメント自動返信（15分ごと）。"""
from __future__ import annotations

import logging
import random
from datetime import timedelta
from typing import Any, Dict, List, Optional

from .. import classifier as C
from ..comment_source import Comment, PollingCommentSource
from ..context import Context
from ..linkutil import build_line_url
from ..store import REPLY_LOG
from ..threads_api import ThreadsAPIError
from ..timeutil import fmt

log = logging.getLogger(__name__)


def run(ctx: Context, source=None, rng: Optional[random.Random] = None) -> Dict[str, int]:
    rc = ctx.cfg["reply"]
    stats = {"seen": 0, "replied": 0, "hidden": 0, "notified": 0, "skipped": 0, "interest": 0}

    logs = ctx.store.read(REPLY_LOG)
    processed = {r.get("コメントID") for r in logs}
    replied_pairs = {(r.get("投稿ID"), (r.get("ユーザー名") or "").lower())
                     for r in logs if r.get("対応") == "返信済み"}
    recent_texts = [r.get("返信内容") for r in logs[-30:] if r.get("返信内容")]

    max_replies = int(rc.get("max_per_run", 30))
    try:
        remaining = ctx.api.publishing_limit()["replies_remaining"]
        max_replies = min(max_replies, max(0, remaining))
        if remaining <= 0:
            ctx.notifier.send("⚠️ Threadsの24時間の返信上限（1,000件）に達しているため、自動返信を止めています")
    except ThreadsAPIError as e:
        log.warning("返信上限の確認に失敗: %s", e)

    if source is None:
        me = ctx.api.me()
        source = PollingCommentSource(ctx.api, ctx.now(), int(rc.get("lookback_days", 14)),
                                      me.get("username", ""))

    max_age = timedelta(hours=float(rc.get("max_comment_age_hours", 48)))
    new_logs: List[Dict[str, Any]] = []
    to_review: List[str] = []

    def add_log(c: Comment, cls: Optional[C.Classification], action: str, text: str = "", reply_id: str = ""):
        new_logs.append({
            "記録日時": fmt(ctx.now()), "投稿ID": c.post_id, "コメントID": c.id,
            "ユーザー名": c.username, "コメント本文": c.text[:1000],
            "判定": cls.label if cls else "", "判定方法": cls.method if cls else "",
            "対応": action, "返信内容": text, "返信ID": reply_id,
        })

    try:
        for c in source.iter_comments():
            if c.id in processed:
                continue
            if stats["replied"] >= max_replies:
                log.info("この回の返信上限（%d件）に達したので、残りは次回に回します", max_replies)
                break
            stats["seen"] += 1
            processed.add(c.id)
            try:
                if c.timestamp and ctx.now() - c.timestamp > max_age:
                    add_log(c, None, "対象外（古いコメント）")
                    stats["skipped"] += 1
                    continue
                if c.hidden:
                    add_log(c, None, "対象外（非表示済み）")
                    stats["skipped"] += 1
                    continue

                cls = C.classify(c.text, ctx.cfg, ctx.llm)
                if cls.label == C.INTEREST:
                    stats["interest"] += 1
                pair = (c.post_id, c.username.lower())
                line_url = build_line_url(ctx.cfg["line"].get("line_url_reply", ""),
                                          add_tracking=bool(ctx.cfg["line"].get("add_tracking_params")),
                                          pid=c.post_id)
                action = C.decide_action(cls, ctx.cfg, already_replied=pair in replied_pairs,
                                         line_url=line_url, recent_texts=recent_texts, rng=rng)
                if cls.label == C.CHAT and rc.get("chat_auto_reply") and pair not in replied_pairs:
                    chat = C.chat_reply(c.text, ctx.cfg, ctx.llm)  # 売り込みなしの返事で会話を続ける
                    if chat:
                        action = C.Action("reply", text=chat)

                if action.kind == "reply":
                    reply_id = ctx.api.reply(c.id, action.text)
                    replied_pairs.add(pair)
                    recent_texts.append(action.text)
                    stats["replied"] += 1
                    add_log(c, cls, "返信済み", action.text, reply_id)
                elif action.kind == "hide":
                    ctx.api.hide_reply(c.id)
                    stats["hidden"] += 1
                    add_log(c, cls, "非表示")
                elif action.kind == "notify":
                    stats["notified"] += 1
                    to_review.append(f"・@{c.username}「{c.text[:120]}」（{cls.label}／{action.reason}）")
                    add_log(c, cls, "要確認（Discord通知）")
                else:
                    stats["skipped"] += 1
                    add_log(c, cls, f"返信しない（{action.reason}）")
            except Exception as e:  # noqa: BLE001  1件の失敗で全体を止めない
                log.exception("コメント %s の処理に失敗", c.id)
                add_log(c, None, f"エラー: {str(e)[:200]}")
                ctx.notifier.error(f"コメント処理に失敗（@{c.username}）", e)
    finally:
        if new_logs:
            if ctx.dry_run:
                for r in new_logs:
                    log.info("[DRY RUN] 返信ログに記録するはずだった: %s", r)
            else:
                ctx.store.append(REPLY_LOG, new_logs)

    if to_review:
        ctx.notifier.send("👀 要確認コメントがあります（自動返信していません）\n" + "\n".join(to_review))
    log.info("返信ジョブ結果: %s", stats)
    return stats
