"""GitHub Secrets の更新（トークン自動リフレッシュ用）。GH_PAT が必要。"""
from __future__ import annotations

import base64

import requests

from .redact import redact


class GitHubSecretsError(Exception):
    pass


class GitHubSecrets:
    API = "https://api.github.com"

    def __init__(self, pat: str, repository: str, session=None):
        if not pat or not repository:
            raise GitHubSecretsError("GH_PAT または GITHUB_REPOSITORY が未設定です")
        self.repo = repository
        self.s = session or requests.Session()
        self.s.headers.update({
            "Authorization": f"Bearer {pat}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        })

    def update_secret(self, name: str, value: str) -> None:
        from nacl import encoding, public

        r = self.s.get(f"{self.API}/repos/{self.repo}/actions/secrets/public-key", timeout=20)
        if r.status_code >= 300:
            raise GitHubSecretsError(f"公開鍵の取得に失敗: HTTP {r.status_code} {redact(r.text[:200])}")
        key = r.json()
        pk = public.PublicKey(key["key"].encode(), encoding.Base64Encoder())
        sealed = public.SealedBox(pk).encrypt(value.encode())
        body = {"encrypted_value": base64.b64encode(sealed).decode(), "key_id": key["key_id"]}
        r = self.s.put(f"{self.API}/repos/{self.repo}/actions/secrets/{name}", json=body, timeout=20)
        if r.status_code >= 300:
            raise GitHubSecretsError(f"Secretの更新に失敗: HTTP {r.status_code} {redact(r.text[:200])}")
