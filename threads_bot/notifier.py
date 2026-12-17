"""Discord通知。失敗してもジョブは止めない。"""
from __future__ import annotations

import logging
from typing import List

import requests

from .redact import redact

log = logging.getLogger(__name__)
LIMIT = 1900


class Notifier:
    def __init__(self, webhook_url: str, dry_run: bool = False, session=None):
        self.url = webhook_url
        self.dry_run = dry_run
        self.session = session or requests.Session()
        self.sent: List[str] = []  # テスト・確認用

    def send(self, text: str) -> bool:
        prefix = "【DRY RUN】" if self.dry_run else ""
        text = redact(prefix + text)
        self.sent.append(text)
        # 公開リポジトリのため、ログには1行目だけ出す（コメントした人の名前や本文を残さない）
        log.info("[Discord] %s", text.splitlines()[0][:120] if text else "")
        if not self.url:
            log.warning("DISCORD_WEBHOOK_URL が未設定のため、通知はログ出力のみです")
            return False
        ok = True
        for i in range(0, len(text), LIMIT):
            chunk = text[i:i + LIMIT]
            try:
                r = self.session.post(self.url, json={"content": chunk}, timeout=15)
                if r.status_code >= 300:
                    log.error("Discord通知に失敗: HTTP %s", r.status_code)
                    ok = False
            except Exception as e:  # noqa: BLE001
                log.error("Discord通知に失敗: %s", redact(e))
                ok = False
        return ok

    def error(self, title: str, detail: object) -> bool:
        return self.send(f"⚠️ {title}\n```\n{redact(detail)[:1500]}\n```")
