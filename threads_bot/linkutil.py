"""LINE URL の組み立て（流入経路・投稿IDパラメータ）。"""
from __future__ import annotations

from typing import Dict, Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

PLACEHOLDER = "{line_url}"


def build_line_url(base: str, *, add_tracking: bool = False, pid: Optional[str] = None) -> str:
    if not base:
        return ""
    if not add_tracking:
        return base
    u = urlparse(base)
    q = dict(parse_qsl(u.query, keep_blank_values=True))
    q["src"] = "threads"
    if pid:
        q["pid"] = str(pid)
    return urlunparse(u._replace(query=urlencode(q)))


class _SafeDict(dict):
    def __missing__(self, key):  # 未知の {xxx} はそのまま残す
        return "{" + key + "}"


def fill(template: str, values: Dict[str, str]) -> str:
    try:
        return template.format_map(_SafeDict(values))
    except (ValueError, IndexError):
        # 「{」単体などテンプレートが壊れているときは単純置換だけ
        out = template
        for k, v in values.items():
            out = out.replace("{" + k + "}", str(v))
        return out


def render_body(body: str, line_url: str) -> str:
    return (body or "").replace(PLACEHOLDER, line_url)
