"""日時の扱い（シートの文字列 ⇔ datetime）。"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, tzinfo
from typing import Optional

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    from backports.zoneinfo import ZoneInfo  # type: ignore

FMT = "%Y-%m-%d %H:%M"
_DT_RE = re.compile(
    r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?$"
)


def tz(name: str) -> tzinfo:
    return ZoneInfo(name)


def now(tzname: str) -> datetime:
    return datetime.now(ZoneInfo(tzname))


def fmt(dt: datetime) -> str:
    return dt.strftime(FMT)


def parse_sheet_datetime(value: str, tzname: str) -> Optional[datetime]:
    """「2026-11-30 07:00」「2026/11/30 7:00:00」「２０２６/１１/３０」などを読む。"""
    if not value:
        return None
    s = unicodedata.normalize("NFKC", str(value)).strip()
    s = s.replace("/", "-").replace("T", " ").replace("年", "-").replace("月", "-").replace("日", "")
    s = re.sub(r"\s+", " ", s)
    m = _DT_RE.match(s)
    if not m:
        return None
    y, mo, d, h, mi, sec = m.groups()
    try:
        return datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0), int(sec or 0),
                        tzinfo=ZoneInfo(tzname))
    except ValueError:
        return None


def parse_api_timestamp(value: str) -> Optional[datetime]:
    """Threads APIの '2026-11-23T03:04:05+0000' 形式。"""
    if not value:
        return None
    for f in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S.%f%z"):
        try:
            return datetime.strptime(value, f)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
