"""ログやエラー文からトークン等を消す。"""
from __future__ import annotations

import re
from typing import List

_SECRETS: List[str] = []
_PATTERNS = [
    re.compile(r"(access_token=)[^&\s\"']+"),
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+"),
    re.compile(r"(discord(?:app)?\.com/api/webhooks/)[^\s\"']+"),
    re.compile(r"(sk-ant-)[A-Za-z0-9_\-]+"),
]


def register(*secrets: str) -> None:
    for s in secrets:
        if s and len(s) >= 6 and s not in _SECRETS:
            _SECRETS.append(s)


def redact(text: object) -> str:
    s = str(text)
    for sec in _SECRETS:
        s = s.replace(sec, "***")
    for p in _PATTERNS:
        s = p.sub(r"\1***", s)
    return s
