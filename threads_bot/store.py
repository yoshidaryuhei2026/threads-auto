"""データの保存先（Googleスプレッドシート）。

テスト用に同じ形のメモリ版（MemoryStore）も用意している。
"""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

log = logging.getLogger(__name__)

QUEUE = "投稿キュー"
REPLY_LOG = "返信ログ"
DAILY = "日次数値"
ACCOUNT = "アカウント数値"
SYSTEM = "システム"

TABS: Dict[str, List[str]] = {
    QUEUE: ["id", "予定日時", "タイプ", "本文", "画像URL(任意)", "status", "投稿ID", "投稿日時", "エラー"],
    REPLY_LOG: ["記録日時", "投稿ID", "コメントID", "ユーザー名", "コメント本文", "判定", "判定方法", "対応", "返信内容", "返信ID"],
    DAILY: ["記録日", "投稿ID", "投稿日時", "タイプ", "本文冒頭", "views", "likes", "replies", "reposts", "quotes", "エンゲージメント率"],
    ACCOUNT: ["記録日", "フォロワー数", "LINEリンククリック数", "全リンククリック数"],
    SYSTEM: ["key", "value", "更新日時"],
}

STATUS_DRAFT = "下書き"
STATUS_APPROVED = "承認"
STATUS_POSTED = "投稿済み"
STATUS_FAILED = "失敗"
STATUS_REJECTED = "却下"
STATUSES = [STATUS_DRAFT, STATUS_APPROVED, STATUS_POSTED, STATUS_FAILED, STATUS_REJECTED]


class BaseStore:
    def read(self, tab: str) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def append(self, tab: str, rows: List[Dict[str, Any]]) -> None:
        raise NotImplementedError

    def update(self, tab: str, row_num: int, fields: Dict[str, Any]) -> None:
        raise NotImplementedError

    def delete_rows(self, tab: str, row_nums: List[int]) -> None:
        raise NotImplementedError

    def get_system(self, key: str) -> Optional[str]:
        for r in self.read(SYSTEM):
            if r.get("key") == key:
                return r.get("value") or None
        return None

    def set_system(self, key: str, value: str, now_str: str = "") -> None:
        for r in self.read(SYSTEM):
            if r.get("key") == key:
                self.update(SYSTEM, r["_row"], {"value": value, "更新日時": now_str})
                return
        self.append(SYSTEM, [{"key": key, "value": value, "更新日時": now_str}])

    def ensure_tabs(self) -> List[str]:
        return []


class MemoryStore(BaseStore):
    def __init__(self):
        self.tabs: Dict[str, List[Dict[str, Any]]] = {t: [] for t in TABS}

    def read(self, tab):
        return [{**r, "_row": i + 2} for i, r in enumerate(self.tabs[tab])]

    def append(self, tab, rows):
        for r in rows:
            self.tabs[tab].append({h: str(r.get(h, "")) for h in TABS[tab]})

    def delete_rows(self, tab, row_nums):
        for n in sorted(set(row_nums), reverse=True):
            del self.tabs[tab][n - 2]

    def update(self, tab, row_num, fields):
        row = self.tabs[tab][row_num - 2]
        for k, v in fields.items():
            row[k] = "" if v is None else str(v)


class SheetStore(BaseStore):
    def __init__(self, spreadsheet_id: str, service_account_json: str):
        import gspread  # 遅延import（テストでは不要）

        if service_account_json.strip():
            # 方式A：サービスアカウントの鍵（JSON）を Secrets に入れている場合
            try:
                info = json.loads(service_account_json)
            except json.JSONDecodeError as e:
                raise RuntimeError("GOOGLE_SERVICE_ACCOUNT_JSON がJSONとして読めません。"
                                   "ダウンロードしたJSONファイルの中身を丸ごと貼ってください") from e
            self.gc = gspread.service_account_from_dict(info)
        else:
            # 方式B（標準）：鍵なし。GitHub Actions の Workload Identity 連携で
            # google-github-actions/auth が用意した一時的な認証情報を使う
            import google.auth

            creds, _ = google.auth.default(scopes=[
                "https://www.googleapis.com/auth/spreadsheets",
                "https://www.googleapis.com/auth/drive",
            ])
            self.gc = gspread.authorize(creds)
        self.sh = self.gc.open_by_key(spreadsheet_id)
        self._ws: Dict[str, Any] = {}
        self._headers: Dict[str, List[str]] = {}

    def _sheet(self, tab: str):
        if tab not in self._ws:
            import gspread

            try:
                self._ws[tab] = self.sh.worksheet(tab)
            except gspread.WorksheetNotFound:
                self.ensure_tabs()
                self._ws[tab] = self.sh.worksheet(tab)
        return self._ws[tab]

    def _header(self, tab: str) -> List[str]:
        if tab not in self._headers:
            hdr = self._sheet(tab).row_values(1)
            self._headers[tab] = hdr or TABS[tab]
        return self._headers[tab]

    def read(self, tab):
        values = self._sheet(tab).get_all_values()
        if not values:
            return []
        hdr = values[0]
        self._headers[tab] = hdr
        out = []
        for i, row in enumerate(values[1:]):
            if not any(c.strip() for c in row):
                continue
            d = {h: (row[j] if j < len(row) else "") for j, h in enumerate(hdr) if h}
            d["_row"] = i + 2
            out.append(d)
        return out

    def append(self, tab, rows):
        if not rows:
            return
        hdr = self._header(tab)
        values = [["" if r.get(h) is None else str(r.get(h, "")) for h in hdr] for r in rows]
        self._sheet(tab).append_rows(values, value_input_option="RAW", table_range="A1")

    def update(self, tab, row_num, fields):
        from gspread.utils import rowcol_to_a1

        hdr = self._header(tab)
        data = []
        for k, v in fields.items():
            if k not in hdr:
                log.warning("シート「%s」に列「%s」がありません", tab, k)
                continue
            data.append({"range": rowcol_to_a1(row_num, hdr.index(k) + 1),
                         "values": [["" if v is None else str(v)]]})
        if data:
            self._sheet(tab).batch_update(data, value_input_option="RAW")

    def delete_rows(self, tab, row_nums):
        ws = self._sheet(tab)
        for n in sorted(set(row_nums), reverse=True):  # 下から消すと行番号がずれない
            ws.delete_rows(n)

    def ensure_tabs(self) -> List[str]:
        """足りないシート（タブ）と見出しを作る。statusにはプルダウンを付ける。"""
        created = []
        existing = {ws.title: ws for ws in self.sh.worksheets()}
        for tab, hdr in TABS.items():
            ws = existing.get(tab)
            if ws is None:
                ws = self.sh.add_worksheet(title=tab, rows=1000, cols=max(len(hdr), 10))
                created.append(tab)
            if not ws.row_values(1):
                ws.update(range_name="A1", values=[hdr])
                ws.freeze(rows=1)
            self._ws[tab] = ws
        q = self._ws[QUEUE]
        col = TABS[QUEUE].index("status")
        self.sh.batch_update({"requests": [{
            "setDataValidation": {
                "range": {"sheetId": q.id, "startRowIndex": 1, "endRowIndex": 5000,
                          "startColumnIndex": col, "endColumnIndex": col + 1},
                "rule": {"condition": {"type": "ONE_OF_LIST",
                                       "values": [{"userEnteredValue": s} for s in STATUSES]},
                         "showCustomUi": True, "strict": False},
            }
        }]})
        return created
