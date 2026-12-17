"""各ジョブが使う部品をまとめたもの。テストでは偽物に差し替える。"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, Optional

from .config import Settings
from .notifier import Notifier
from .store import BaseStore
from .timeutil import now as _now


@dataclass
class Context:
    cfg: Dict[str, Any]
    settings: Settings
    store: BaseStore
    api: Any                      # ThreadsAPI
    notifier: Notifier
    llm: Any = None               # LLM（Anthropic APIキーが無ければ None）
    gh: Any = None                # GitHubSecrets（任意）
    clock: Optional[Callable[[], datetime]] = None
    sleep: Callable[[float], None] = field(default=lambda s: None)

    @property
    def dry_run(self) -> bool:
        return self.settings.dry_run

    @property
    def tzname(self) -> str:
        return self.cfg["account"]["timezone"]

    def now(self) -> datetime:
        return self.clock() if self.clock else _now(self.tzname)
