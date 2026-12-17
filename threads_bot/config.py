"""config.yaml と環境変数（GitHub Secrets）の読み込み。"""
from __future__ import annotations

import copy
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

import yaml

ROOT = Path(__file__).resolve().parent.parent

# config.yaml に書き忘れた項目があっても止まらないための既定値
DEFAULTS: Dict[str, Any] = {
    "account": {"timezone": "Asia/Tokyo"},
    "posting": {
        "times": ["07:00", "12:15", "20:30"],
        "auto_approve": False,
        "max_posts_per_run": 1,
        "link_in_post": False,
        "max_delay_minutes": 0,
        "early_minutes": 0,
        "min_interval_minutes": 0,
        "active_hours": [0, 24],
        "type_ratio": {"募集告知": 3, "現場の1日": 2, "QandA": 2, "働く人の声": 1, "お金の話": 1},
        "days_per_batch": 7,
    },
    "job": {
        "daily_wage": "",
        "payment": "",
        "area": "",
        "hours": "",
        "work": "",
        "contract_type": "",
        "requirements": "",
        "monthly_work_days": [],
        "wage_examples": [],
        "strengths": [],
        "details": [],
        "voices": [],
    },
    "line": {
        "line_url_post": "",
        "line_url_reply": "",
        "line_url_profile": "",
        "add_tracking_params": False,
    },
    "reply": {
        "max_per_run": 30,
        "lookback_days": 14,
        "max_comment_age_hours": 48,
        "hide_ng_replies": True,
        "interest_keywords": [],
        "negative_keywords": [],
        "question_keywords": {},
        "answers": {},
        "answer_closings": ["詳しくはLINEで案内しています👇 {line_url}"],
        "templates_question": ["ご質問ありがとうございます！LINEで詳しくお答えします👇 {line_url}"],
        "templates_interest": ["コメントありがとうございます！詳細はLINEで案内しています👇 {line_url}"],
    },
    "ng_words": [],
    "banned_phrases": [],
    "ai": {"generate_model": "claude-sonnet-5-5", "classify_model": "claude-haiku-5-5"},
    "insights": {
        "lookback_days": 14,
        "learning_weeks": 4,
        "top_posts_for_prompt": 5,
        "min_views_for_ranking": 30,
    },
    "token": {"warn_days_before_expiry": 14, "secret_name": "THREADS_ACCESS_TOKEN"},
    "notify": {"discord_webhook_secret_name": "DISCORD_WEBHOOK_URL"},
}

# 投稿タイプの内部キー → 表示名
TYPE_LABELS = {
    "募集告知": "募集告知",
    "現場の1日": "現場の1日",
    "QandA": "Q&A",
    "働く魅力": "働く魅力",
    "働く人の声": "働く人の声",
    "お金の話": "お金の話",
    "あるある": "あるある",
    "投票": "投票",
}
LABEL_TO_TYPE = {v: k for k, v in TYPE_LABELS.items()}

PLACEHOLDER_MARKS = ("〇〇", "○○", "（安価", "（最安")


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        elif v is not None:
            out[k] = v
    return out


def load_config(path: Optional[str] = None) -> Dict[str, Any]:
    p = Path(path or os.environ.get("CONFIG_PATH") or ROOT / "config.yaml")
    with open(p, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    cfg = _deep_merge(DEFAULTS, raw)
    return apply_env_overrides(cfg)


def apply_env_overrides(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """公開リポジトリに書きたくない値を、GitHub Secrets（環境変数）から差し込む。
    - LINE_URL: 誘導先のLINE URL（line_url_post / reply / profile の空欄を埋める）
    - EXTRA_BANNED_PHRASES: 投稿に入れない言葉（会社名など）。カンマ区切り
    """
    url = (os.environ.get("LINE_URL") or "").strip()
    if url:
        line = cfg.setdefault("line", {})
        for k in ("line_url_post", "line_url_reply", "line_url_profile"):
            if not (line.get(k) or "").strip():
                line[k] = url
    extra = [w.strip() for w in re.split(r"[,、\n]", os.environ.get("EXTRA_BANNED_PHRASES") or "") if w.strip()]
    if extra:
        cfg["banned_phrases"] = extra + [w for w in (cfg.get("banned_phrases") or []) if w not in extra]
    return cfg


def _truthy(v: Optional[str], default: bool) -> bool:
    if v is None or v.strip() == "":
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Settings:
    """GitHub Secrets / 環境変数から読む値。ログには絶対に出さない。"""

    threads_token: str = ""
    threads_user_id: str = "me"
    anthropic_api_key: str = ""
    spreadsheet_id: str = ""
    google_sa_json: str = ""
    discord_webhook_url: str = ""
    gh_pat: str = ""
    github_repository: str = ""
    dry_run: bool = True
    token_expires_at_override: str = ""
    token_expires_at_set: str = ""

    @classmethod
    def from_env(cls, cfg: Dict[str, Any]) -> "Settings":
        webhook_name = cfg["notify"].get("discord_webhook_secret_name") or "DISCORD_WEBHOOK_URL"
        token_name = cfg["token"].get("secret_name") or "THREADS_ACCESS_TOKEN"
        e = os.environ.get
        return cls(
            threads_token=e(token_name, "") or "",
            threads_user_id=(e("THREADS_USER_ID") or "me").strip(),
            anthropic_api_key=e("ANTHROPIC_API_KEY", "") or "",
            spreadsheet_id=(e("SPREADSHEET_ID") or "").strip(),
            google_sa_json=e("GOOGLE_SERVICE_ACCOUNT_JSON", "") or "",
            discord_webhook_url=(e(webhook_name) or "").strip(),
            gh_pat=e("GH_PAT", "") or "",
            github_repository=e("GITHUB_REPOSITORY", "") or "",
            # 安全側に倒す：未設定なら DRY_RUN（投稿・返信しない）
            dry_run=_truthy(e("DRY_RUN"), True),
            token_expires_at_override=(e("TOKEN_EXPIRES_AT_OVERRIDE") or "").strip(),
            token_expires_at_set=(e("TOKEN_EXPIRES_AT_SET") or "").strip(),
        )

    def secrets(self) -> list:
        return [s for s in (self.threads_token, self.anthropic_api_key, self.google_sa_json,
                            self.discord_webhook_url, self.gh_pat) if s]
