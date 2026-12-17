"""初回セットアップ＆接続チェック。

・スプレッドシートに必要なシート（タブ）と見出し、statusのプルダウンを作る
・Threads / Claude / Discord がつながるか確認して結果を Discord に送る
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List

from ..context import Context
from .weekly import config_warnings

log = logging.getLogger(__name__)


def run(ctx: Context) -> Dict[str, Any]:
    ok: List[str] = []
    ng: List[str] = []

    created = ctx.store.ensure_tabs()
    ok.append("スプレッドシート: 接続OK" + (f"（シート作成: {', '.join(created)}）" if created else ""))

    try:
        me = ctx.api.me()
        lim = ctx.api.publishing_limit()
        ok.append(f"Threads: @{me.get('username')} に接続OK（残り投稿 {lim['posts_remaining']}／返信 {lim['replies_remaining']}）")
    except Exception as e:  # noqa: BLE001
        ng.append(f"Threads: 接続できません → {e}")

    if ctx.llm is None:
        ng.append("Claude: ANTHROPIC_API_KEY が未設定です")
    else:
        try:
            ctx.llm.json(model=ctx.cfg["ai"]["classify_model"], system="接続テストです。",
                         user="ok とだけ返してください", max_tokens=200,
                         schema={"type": "object", "properties": {"ok": {"type": "string"}},
                                 "required": ["ok"], "additionalProperties": False})
            ok.append(f"Claude: 接続OK（{ctx.cfg['ai']['classify_model']}）")
        except Exception as e:  # noqa: BLE001
            ng.append(f"Claude: 呼び出しに失敗 → {e}")

    ok.append("GitHub Secrets自動更新: " + ("GH_PAT あり（トークンを自動更新します）" if ctx.settings.gh_pat
                                          else "GH_PAT なし（失効前に通知だけします）"))
    warnings = config_warnings(ctx.cfg)
    lines = ["🛠 セットアップ確認", *("✅ " + s for s in ok), *("❌ " + s for s in ng),
             *("📝 " + w for w in warnings),
             f"モード: {'DRY RUN（投稿・返信はしません）' if ctx.dry_run else '本番'}"]
    ctx.notifier.send("\n".join(lines))
    if ng:
        raise RuntimeError("接続できないサービスがあります: " + " / ".join(ng))
    return {"ok": len(ok), "ng": len(ng)}
