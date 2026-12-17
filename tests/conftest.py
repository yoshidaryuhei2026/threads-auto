from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from threads_bot.config import Settings, load_config  # noqa: E402
from threads_bot.context import Context  # noqa: E402
from threads_bot.notifier import Notifier  # noqa: E402
from threads_bot.store import MemoryStore  # noqa: E402
from threads_bot.threads_api import ThreadsAPIError  # noqa: E402
from threads_bot.timeutil import tz  # noqa: E402

JST = tz("Asia/Tokyo")
NOW = datetime(2026, 11, 23, 12, 20, tzinfo=JST)


class FakeAPI:
    def __init__(self, dry_run: bool = False):
        self.dry_run = dry_run
        self.posts: List[Dict[str, Any]] = []
        self.replies: Dict[str, List[Dict[str, Any]]] = {}
        self.calls: List[tuple] = []
        self.fail_post_times = 0
        self.fail_status = 500
        self.seq = 0
        self.posts_remaining = 250
        self.replies_remaining = 1000

    def me(self):
        return {"id": "1", "username": "meimon_official"}

    def publishing_limit(self):
        return {"posts_remaining": self.posts_remaining, "replies_remaining": self.replies_remaining}

    def post(self, text, image_url=None, reply_to_id=None, poll=None):
        self.last_poll = poll
        if self.fail_post_times > 0:
            self.fail_post_times -= 1
            raise ThreadsAPIError("HTTP 500: boom", status=self.fail_status)
        self.seq += 1
        if self.dry_run:
            return f"DRYRUN-{self.seq}"
        self.calls.append(("post", text, image_url, reply_to_id))
        mid = f"M{self.seq}"
        if not reply_to_id:
            self.posts.append({"id": mid, "text": text, "timestamp": "2026-11-23T03:00:00+0000"})
        return mid

    def reply(self, comment_id, text):
        return self.post(text, reply_to_id=comment_id)

    def hide_reply(self, reply_id, hide=True):
        if not self.dry_run:
            self.calls.append(("hide", reply_id))

    def list_my_threads(self, since, max_items=200):
        return list(self.posts)

    def list_replies(self, media_id):
        return list(self.replies.get(media_id, []))

    def media_insights(self, media_id):
        return {"views": 100, "likes": 5, "replies": 2, "reposts": 1, "quotes": 0}

    def followers_count(self):
        return 120

    def link_clicks(self, since, until):
        return [("https://lin.ee/reply", 3)]


class FakeLLM:
    def __init__(self, responses=None, label="雑談"):
        self.responses = list(responses or [])
        self.label = label
        self.calls: List[Dict[str, Any]] = []

    def json(self, **kw):
        self.calls.append(kw)
        if self.responses:
            return self.responses.pop(0)
        return {"label": self.label, "topic": "なし"}


@pytest.fixture
def cfg():
    c = load_config()
    c["line"]["line_url_post"] = "https://lin.ee/post"
    c["line"]["line_url_reply"] = "https://lin.ee/reply"
    c["posting"]["topic_tags"] = []
    c["banned_phrases"] = ["ACME"] + list(c.get("banned_phrases") or [])  # 会社名の代わり
    c["posting"].update(auto_approve=False, early_minutes=0)  # テストは手動承認・時刻どおりが前提
    c["posting"]["times"] = ["07:00", "12:15", "20:30"]  # テストは1日3本前提
    c["posting"]["link_in_post"] = True  # 既存テストは本文にURLを入れる方式。リンク無し方式は test_link_free.py
    c["job"]["contract_type"] = "雇用（アルバイト）"
    return c


def make_ctx(cfg, *, dry_run=False, llm=None, api=None, store=None):
    s = Settings(dry_run=dry_run, threads_token="tok_abcdef")
    return Context(cfg=cfg, settings=s, store=store or MemoryStore(), api=api or FakeAPI(dry_run=dry_run),
                   notifier=Notifier("", dry_run=dry_run), llm=llm, clock=lambda: NOW)


@pytest.fixture
def ctx(cfg):
    return make_ctx(cfg)
