"""コメントの取得方法。

初期版は「ポーリング」（15分ごとにAPIで取りに行く）。
将来 Webhook に切り替えるときは、同じ iter_comments() を持つクラスを作って差し替える。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterator, Optional, Protocol

from .timeutil import parse_api_timestamp


@dataclass
class Comment:
    id: str
    post_id: str
    post_text: str
    username: str
    text: str
    timestamp: Optional[datetime]
    hidden: bool = False


class CommentSource(Protocol):
    def iter_comments(self) -> Iterator[Comment]: ...


class PollingCommentSource:
    def __init__(self, api, now: datetime, lookback_days: int, my_username: str):
        self.api = api
        self.now = now
        self.lookback_days = lookback_days
        self.my_username = (my_username or "").lower()

    def iter_comments(self) -> Iterator[Comment]:
        posts = self.api.list_my_threads(since=self.now - timedelta(days=self.lookback_days))
        for p in posts:
            pid = str(p.get("id"))
            for r in self.api.list_replies(pid):
                username = str(r.get("username") or "")
                if r.get("is_reply_owned_by_me") or username.lower() == self.my_username:
                    continue  # 自分の返信は対象外
                yield Comment(
                    id=str(r.get("id")),
                    post_id=pid,
                    post_text=p.get("text") or "",
                    username=username,
                    text=r.get("text") or "",
                    timestamp=parse_api_timestamp(r.get("timestamp") or ""),
                    hidden=str(r.get("hide_status") or "").upper() == "HIDDEN",
                )
