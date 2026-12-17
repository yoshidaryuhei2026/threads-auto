"""F8. トークン管理（週1回）。

1. 保存してある失効日を見て、14日を切っていたら Discord に警告
2. GH_PAT があれば、長期トークンをリフレッシュして GitHub Secrets を自動更新
   GH_PAT が無ければリフレッシュはせず、失効日の警告だけ行う（手動更新方式）
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from ..context import Context
from ..timeutil import fmt, parse_sheet_datetime

log = logging.getLogger(__name__)
KEY = "token_expires_at"


def _expiry(ctx: Context) -> Optional[datetime]:
    raw = ctx.settings.token_expires_at_override or ctx.store.get_system(KEY) or ""
    if ctx.settings.token_expires_at_override:
        log.info("テスト用に失効日を %s として扱います", raw)
    return parse_sheet_datetime(raw, ctx.tzname)


def check_expiry(ctx: Context) -> Optional[int]:
    exp = _expiry(ctx)
    warn_days = int(ctx.cfg["token"].get("warn_days_before_expiry", 14))
    if exp is None:
        ctx.notifier.send("⚠️ Threadsトークンの失効日がわかりません。スプレッドシートの「システム」シートに "
                          "key=token_expires_at, value=失効日（例 2027-01-20 00:00）を入れてください。"
                          "（トークンを取得した日 + 60日）")
        return None
    left = (exp - ctx.now()).days
    if left < 0:
        ctx.notifier.send(f"🚨 Threadsトークンが失効しています（{fmt(exp)}）。READMEの「トークンの取り直し」を"
                          "見て新しいトークンを登録してください。投稿・返信は止まっています")
    elif left < warn_days:
        ctx.notifier.send(f"⚠️ Threadsトークンの失効まであと{left}日です（{fmt(exp)}）。"
                          + ("自動更新に失敗している可能性があります。" if ctx.settings.gh_pat else
                             "READMEの「トークンの更新」を見て更新してください。"))
    else:
        log.info("トークン失効まで %d日（%s）", left, fmt(exp))
    return left


def save_expiry(ctx: Context, raw: str) -> None:
    """手動実行で入力された失効日を「システム」シートに保存する（トークンを手動で取り直したとき用）。"""
    exp = parse_sheet_datetime(raw, ctx.tzname)
    if exp is None:
        raise ValueError(f"失効日「{raw}」が読めません。2027-01-22 00:00 の形で入力してください")
    ctx.store.set_system(KEY, fmt(exp), fmt(ctx.now()))
    ctx.notifier.send(f"🔑 Threadsトークンの失効日を {fmt(exp)} として保存しました")


def run(ctx: Context) -> Dict[str, Any]:
    if ctx.settings.token_expires_at_set:
        save_expiry(ctx, ctx.settings.token_expires_at_set)
    left = check_expiry(ctx)
    result: Dict[str, Any] = {"days_left": left, "refreshed": False}

    if ctx.settings.token_expires_at_override:
        return result  # 偽装テスト時はリフレッシュしない
    if not ctx.settings.gh_pat or ctx.gh is None:
        log.info("GH_PAT が無いので自動リフレッシュはしません（失効日の警告のみ）")
        return result
    if ctx.dry_run:
        log.info("[DRY RUN] トークンをリフレッシュして GitHub Secrets を更新するはずだった")
        return result

    new_token, expires_in = ctx.api.refresh_token()
    from ..redact import register

    register(new_token)
    secret_name = ctx.cfg["token"].get("secret_name") or "THREADS_ACCESS_TOKEN"
    try:
        ctx.gh.update_secret(secret_name, new_token)
    except Exception as e:  # noqa: BLE001
        ctx.notifier.error("トークンは更新できましたが、GitHub Secretsへの保存に失敗しました。"
                           "古いトークンは失効日まで使えます。GH_PATの権限を確認してください", e)
        return result
    exp = ctx.now() + timedelta(seconds=expires_in or 60 * 24 * 3600)
    ctx.store.set_system(KEY, fmt(exp), fmt(ctx.now()))
    ctx.notifier.send(f"🔑 Threadsトークンを自動更新しました（次の失効日: {fmt(exp)}）")
    result.update(refreshed=True, expires_at=fmt(exp))
    return result
