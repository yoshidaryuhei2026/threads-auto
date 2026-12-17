"""Threads の長期アクセストークンを取得する補助スクリプト（初回だけ使う）。

使い方（Macのターミナルで）:
    python3 tools/get_token.py

追加のインストールは不要（Python標準機能だけで動きます）。
表示されたトークンは GitHub Secrets にだけ貼り、他人に見せないでください。
"""
from __future__ import annotations

import getpass
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

AUTH_URL = "https://threads.com/oauth/authorize"
GRAPH = "https://graph.threads.net"
SCOPES = "threads_basic,threads_content_publish,threads_read_replies,threads_manage_replies,threads_manage_insights"


def _call(url: str, data: dict | None = None) -> dict:
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method="POST" if body else "GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace")
        sys.exit(f"\nエラー（HTTP {e.code}）: {msg}")


def main() -> None:
    print("=== Threads 長期アクセストークン取得 ===\n")
    app_id = input("① Threads アプリID（Threads app ID）: ").strip()
    secret = getpass.getpass("② Threads アプリシークレット（入力しても表示されません）: ").strip()
    redirect = input("③ アプリに登録したリダイレクトURL（例 https://localhost/）: ").strip()

    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": app_id, "redirect_uri": redirect, "scope": SCOPES, "response_type": "code",
    })
    print("\n④ 次のURLをブラウザで開き、Threadsアカウントでログインして「許可」してください:\n")
    print(url)
    print("\n⑤ 許可するとリダイレクトURLに移動します（ページが表示できなくても大丈夫）。")
    back = input("   そのときのアドレスバーのURLを丸ごと貼り付けてください: ").strip()

    q = urllib.parse.parse_qs(urllib.parse.urlparse(back).query)
    code = (q.get("code") or [back])[0].split("#")[0]
    if not code or "error" in q:
        sys.exit(f"コードを取得できませんでした: {q}")

    short = _call(f"{GRAPH}/oauth/access_token", {
        "client_id": app_id, "client_secret": secret, "code": code,
        "grant_type": "authorization_code", "redirect_uri": redirect,
    })
    long = _call(f"{GRAPH}/access_token?" + urllib.parse.urlencode({
        "grant_type": "th_exchange_token", "client_secret": secret, "access_token": short["access_token"],
    }))
    expires = datetime.now() + timedelta(seconds=int(long.get("expires_in") or 60 * 24 * 3600))

    print("\n=== 取得できました（GitHub Secrets に登録してください）===")
    print(f"THREADS_ACCESS_TOKEN = {long['access_token']}")
    print(f"THREADS_USER_ID      = {short.get('user_id', '')}")
    print(f"\n失効日（スプレッドシート「システム」シートの token_expires_at に入れる）: "
          f"{expires:%Y-%m-%d %H:%M}")
    print("\n※この画面は閉じる前にトークンを控え、控えたメモは登録後に削除してください")


if __name__ == "__main__":
    main()
