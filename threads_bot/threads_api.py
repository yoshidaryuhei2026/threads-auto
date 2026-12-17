"""公式 Threads API（graph.threads.net）クライアント。

・スクレイピングや非公式APIは使わない
・DRY_RUN のときは「書き込み系」（投稿・返信・非表示）を実行せず、ログに出すだけ
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime
from typing import Any, Dict, Iterator, List, Optional, Tuple

import requests

from .redact import redact

log = logging.getLogger(__name__)

# 公式ドキュメントは graph.threads.com 表記もある。必要なら環境変数で切り替え可能
HOST = os.environ.get("THREADS_API_HOST", "https://graph.threads.net").rstrip("/")
BASE = f"{HOST}/v1.0"
REFRESH_URL = f"{HOST}/refresh_access_token"
MEDIA_METRICS = ["views", "likes", "replies", "reposts", "quotes"]


class ThreadsAPIError(Exception):
    def __init__(self, message: str, status: Optional[int] = None, code: Optional[int] = None):
        super().__init__(redact(message))
        self.status = status
        self.code = code

    @property
    def retryable(self) -> bool:
        return self.status is None or self.status == 429 or self.status >= 500


class ThreadsAPI:
    def __init__(self, token: str, user_id: str = "me", *, dry_run: bool = False,
                 session: Optional[requests.Session] = None, sleep=time.sleep):
        self.token = token
        self.user_id = user_id or "me"
        self.dry_run = dry_run
        self.session = session or requests.Session()
        self.sleep = sleep
        self._me: Optional[Dict[str, Any]] = None
        self._dry_seq = 0

    # ------------------------------------------------------------ 共通
    def _request(self, method: str, url: str, params: Optional[Dict[str, Any]] = None,
                 retries: int = 2) -> Dict[str, Any]:
        params = dict(params or {})
        params["access_token"] = self.token
        last: Optional[ThreadsAPIError] = None
        for attempt in range(retries + 1):
            try:
                r = self.session.request(method, url, params=params, timeout=30)
            except requests.RequestException as e:
                last = ThreadsAPIError(f"通信エラー: {e}")
            else:
                if r.status_code < 300:
                    try:
                        return r.json()
                    except ValueError:
                        return {}
                try:
                    err = r.json().get("error", {})
                except ValueError:
                    err = {}
                last = ThreadsAPIError(
                    f"HTTP {r.status_code}: {err.get('message') or r.text[:300]}",
                    status=r.status_code, code=err.get("code"),
                )
            # GETだけ自動リトライ（POSTは二重実行を避けるため呼び出し側で判断）
            if method != "GET" or not last.retryable or attempt == retries:
                break
            self.sleep(2 ** (attempt + 1))
        assert last is not None
        raise last

    def _get(self, path: str, **params) -> Dict[str, Any]:
        return self._request("GET", f"{BASE}/{path.lstrip('/')}", params)

    def _post(self, path: str, **params) -> Dict[str, Any]:
        return self._request("POST", f"{BASE}/{path.lstrip('/')}", params, retries=0)

    def _paginate(self, path: str, params: Dict[str, Any], max_pages: int = 10) -> Iterator[Dict[str, Any]]:
        data = self._get(path, **params)
        for _ in range(max_pages):
            for item in data.get("data", []):
                yield item
            nxt = (data.get("paging") or {}).get("cursors", {}).get("after")
            if not nxt or not data.get("paging", {}).get("next"):
                return
            data = self._get(path, **{**params, "after": nxt})

    def _dry_id(self, kind: str) -> str:
        self._dry_seq += 1
        return f"DRYRUN-{kind}-{self._dry_seq}"

    # ------------------------------------------------------------ アカウント
    def me(self) -> Dict[str, Any]:
        if self._me is None:
            self._me = self._get("me", fields="id,username")
            if self.user_id == "me" and self._me.get("id"):
                self.user_id = str(self._me["id"])
        return self._me

    @property
    def uid(self) -> str:
        if self.user_id == "me":
            self.me()
        return self.user_id

    def publishing_limit(self) -> Dict[str, int]:
        """24時間の残り投稿数・返信数（投稿250件／返信1,000件）。"""
        d = self._get(f"{self.uid}/threads_publishing_limit",
                      fields="quota_usage,config,reply_quota_usage,reply_config")
        row = (d.get("data") or [{}])[0]
        post_total = (row.get("config") or {}).get("quota_total", 250)
        reply_total = (row.get("reply_config") or {}).get("quota_total", 1000)
        return {
            "posts_remaining": int(post_total) - int(row.get("quota_usage") or 0),
            "replies_remaining": int(reply_total) - int(row.get("reply_quota_usage") or 0),
        }

    # ------------------------------------------------------------ 投稿
    def create_container(self, text: str, image_url: Optional[str] = None,
                         reply_to_id: Optional[str] = None, poll: Optional[List[str]] = None) -> str:
        params: Dict[str, Any] = {"text": text}
        if poll and not image_url:  # 投票はテキスト投稿にだけ付けられる
            params["poll_attachment"] = json.dumps(
                {f"option_{c}": o for c, o in zip("abcd", poll)}, ensure_ascii=False)
        if image_url:
            params.update(media_type="IMAGE", image_url=image_url)
        else:
            params["media_type"] = "TEXT"
        if reply_to_id:
            params["reply_to_id"] = reply_to_id
        d = self._post(f"{self.uid}/threads", **params)
        if not d.get("id"):
            raise ThreadsAPIError(f"コンテナIDが返りませんでした: {d}")
        return str(d["id"])

    def wait_container(self, container_id: str, timeout: float = 60) -> None:
        waited = 0.0
        while True:
            d = self._get(container_id, fields="status,error_message")
            status = d.get("status")
            if status in ("FINISHED", None):
                return
            if status in ("ERROR", "EXPIRED"):
                raise ThreadsAPIError(f"コンテナ処理エラー: {status} {d.get('error_message', '')}", status=400)
            if waited >= timeout:
                raise ThreadsAPIError("コンテナ処理がタイムアウトしました")
            self.sleep(3)
            waited += 3

    def publish(self, container_id: str) -> str:
        d = self._post(f"{self.uid}/threads_publish", creation_id=container_id)
        if not d.get("id"):
            raise ThreadsAPIError(f"投稿IDが返りませんでした: {d}")
        return str(d["id"])

    def post(self, text: str, image_url: Optional[str] = None,
             reply_to_id: Optional[str] = None, poll: Optional[List[str]] = None) -> str:
        """コンテナ作成 → 数秒待つ → publish の2ステップ。投稿IDを返す。"""
        kind = "reply" if reply_to_id else "post"
        if self.dry_run:
            log.info("[DRY RUN] %s するはずだった内容 (reply_to=%s, image=%s, poll=%s):\n%s",
                     kind, reply_to_id, image_url, poll, text)
            return self._dry_id(kind)
        cid = self.create_container(text, image_url=image_url, reply_to_id=reply_to_id, poll=poll)
        self.sleep(5 if image_url else 3)
        self.wait_container(cid)
        return self.publish(cid)

    def reply(self, comment_id: str, text: str) -> str:
        return self.post(text, reply_to_id=comment_id)

    def hide_reply(self, reply_id: str, hide: bool = True) -> None:
        if self.dry_run:
            log.info("[DRY RUN] コメント %s を非表示にするはずだった", reply_id)
            return
        self._post(f"{reply_id}/manage_reply", hide="true" if hide else "false")

    # ------------------------------------------------------------ 取得
    def list_my_threads(self, since: datetime, max_items: int = 200) -> List[Dict[str, Any]]:
        params = {
            "fields": "id,text,timestamp,permalink,media_type,is_quote_post",
            "since": int(since.timestamp()),
            "limit": 50,
        }
        out: List[Dict[str, Any]] = []
        for item in self._paginate(f"{self.uid}/threads", params):
            out.append(item)
            if len(out) >= max_items:
                break
        return out

    def list_replies(self, media_id: str) -> List[Dict[str, Any]]:
        """投稿についたコメント（トップレベル）。"""
        params = {"fields": "id,text,username,timestamp,hide_status,is_reply_owned_by_me", "limit": 100}
        return list(self._paginate(f"{media_id}/replies", params))

    def media_insights(self, media_id: str) -> Dict[str, int]:
        d = self._get(f"{media_id}/insights", metric=",".join(MEDIA_METRICS))
        return _parse_metrics(d)

    def followers_count(self) -> int:
        d = self._get(f"{self.uid}/threads_insights", metric="followers_count")
        return int(_parse_metrics(d).get("followers_count", 0))

    def link_clicks(self, since: datetime, until: datetime) -> List[Tuple[str, int]]:
        """アカウント全体のリンククリック数（URL別）。投稿別のクリック数はAPIで取れない。"""
        d = self._get(f"{self.uid}/threads_insights", metric="clicks",
                      since=int(since.timestamp()), until=int(until.timestamp()))
        out: List[Tuple[str, int]] = []
        for row in d.get("data", []):
            for v in row.get("link_total_values") or []:
                out.append((str(v.get("link_url", "")), int(v.get("value") or 0)))
        return out

    # ------------------------------------------------------------ トークン
    def refresh_token(self) -> Tuple[str, int]:
        """長期トークンを更新し (新トークン, 有効秒数) を返す。"""
        d = self._request("GET", REFRESH_URL, {"grant_type": "th_refresh_token"}, retries=1)
        tok = d.get("access_token")
        if not tok:
            raise ThreadsAPIError("トークン更新の応答に access_token がありません")
        return str(tok), int(d.get("expires_in") or 0)


def _parse_metrics(d: Dict[str, Any]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for row in d.get("data", []):
        name = row.get("name")
        if not name:
            continue
        if isinstance(row.get("total_value"), dict):
            out[name] = int(row["total_value"].get("value") or 0)
        elif row.get("values"):
            out[name] = int(row["values"][-1].get("value") or 0)
    return out
