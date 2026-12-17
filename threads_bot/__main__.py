"""実行入口：python -m threads_bot <ジョブ名>

ジョブ名:
  setup     初回セットアップ＆接続チェック
  frequent  15分ごと（投稿 → コメント返信）
  post      自動投稿だけ
  reply     コメント返信だけ
  insights  数値記録＋日次レポート
  weekly    学習ループ＋翌週分の下書き生成
  regenerate これから先の下書きを消して作り直す（承認済み・投稿済みは残す）
  approve   下書きをまとめて承認（予定時刻を過ぎた下書きは却下）
  check     投稿済みの投稿が Threads に残っているか確認
  rewrite   これから投稿する分のうち、今のルールに合わないものだけ書き直す
  refresh   明日以降の未投稿分を今の設定で作り直す（承認済みなら承認のまま）
  token     トークンの失効チェック＆自動更新
  all       上の全部（DRY_RUNでの動作確認用）
"""
from __future__ import annotations

import argparse
import logging
import sys
import traceback
from typing import Callable, Dict, List

from .config import Settings, load_config
from .context import Context
from .notifier import Notifier
from .redact import redact, register

log = logging.getLogger("threads_bot")


class _RedactingFormatter(logging.Formatter):
    def format(self, record):
        return redact(super().format(record))


def _setup_logging() -> None:
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(_RedactingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[h])
    for noisy in ("httpx", "urllib3", "anthropic", "google"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def build_context() -> Context:
    import time

    cfg = load_config()
    s = Settings.from_env(cfg)
    register(*s.secrets())
    notifier = Notifier(s.discord_webhook_url, dry_run=s.dry_run)

    import os

    google_ok = bool(s.google_sa_json or os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"))
    missing = [n for n, v in (("THREADS_ACCESS_TOKEN", s.threads_token), ("SPREADSHEET_ID", s.spreadsheet_id),
                              ("Google認証（変数 GCP_WIF_PROVIDER / GCP_SERVICE_ACCOUNT）", google_ok)) if not v]
    if missing:
        notifier.error("必要なSecretsが未設定です", "、".join(missing))
        raise SystemExit(1)

    from .store import SheetStore
    from .threads_api import ThreadsAPI

    try:
        store = SheetStore(s.spreadsheet_id, s.google_sa_json)
    except Exception as e:  # noqa: BLE001
        notifier.error("スプレッドシートに接続できません（IDの間違い、またはサービスアカウントに共有されていない可能性）",
                       f"{type(e).__name__}: {e}")
        raise SystemExit(1)
    api = ThreadsAPI(s.threads_token, s.threads_user_id, dry_run=s.dry_run)
    llm = None
    if s.anthropic_api_key:
        from .llm import LLM

        llm = LLM(s.anthropic_api_key)
    gh = None
    if s.gh_pat and s.github_repository:
        from .github_secrets import GitHubSecrets

        gh = GitHubSecrets(s.gh_pat, s.github_repository)
    return Context(cfg=cfg, settings=s, store=store, api=api, notifier=notifier, llm=llm, gh=gh,
                   sleep=time.sleep)


def _jobs() -> Dict[str, Callable[[Context], object]]:
    from .jobs import approve, check, insights, post, reply, rewrite, setup, token, weekly

    return {"setup": setup.run, "post": post.run, "reply": reply.run, "insights": insights.run,
            "weekly": weekly.run, "regenerate": weekly.regenerate, "approve": approve.run, "check": check.run, "rewrite": rewrite.run, "refresh": weekly.refresh, "topup": weekly.topup,
            "token": token.run}


GROUPS: Dict[str, List[str]] = {
    "frequent": ["post", "reply"],
    "all": ["setup", "token", "weekly", "post", "reply", "insights"],
}


def run_jobs(ctx: Context, names: List[str]) -> bool:
    """各ジョブを順に実行。1つ失敗しても残りは実行し、エラーはDiscordへ。"""
    jobs = _jobs()
    all_ok = True
    for name in names:
        log.info("===== %s 開始 (DRY_RUN=%s) =====", name, ctx.dry_run)
        try:
            result = jobs[name](ctx)
            log.info("===== %s 完了: %s =====", name, result)
        except Exception as e:  # noqa: BLE001
            all_ok = False
            log.error("%s でエラー: %s\n%s", name, redact(e), redact(traceback.format_exc()))
            ctx.notifier.error(f"ジョブ「{name}」でエラーが発生しました", f"{type(e).__name__}: {e}")
    return all_ok


def main(argv=None) -> int:
    _setup_logging()
    p = argparse.ArgumentParser(prog="threads_bot")
    p.add_argument("job", choices=sorted(list(_jobs().keys()) + list(GROUPS.keys())))
    args = p.parse_args(argv)
    ctx = build_context()
    names = GROUPS.get(args.job, [args.job])
    return 0 if run_jobs(ctx, names) else 1


if __name__ == "__main__":
    sys.exit(main())
