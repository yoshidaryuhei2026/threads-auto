"""NGワード・文字数・絵文字・ハッシュタグのチェック。"""
from __future__ import annotations

import difflib
import re
import unicodedata
from typing import Iterable, List

MAX_LEN = 500

_EMOJI_BASE = (
    "[\U0001F000-\U0001FAFF"  # 絵文字・記号・顔
    "☀-➿"          # その他記号・装飾記号（☀✨❤ など）
    "⌀-⏿"          # ⌚⏰ など
    "⬀-⯿"          # ⭐⬆ など
    "‼⁉〰〽㊗㊙]"
)
# ZWJで連結された絵文字・肌色修飾・異体字セレクタは1個として数える
_EMOJI_RE = re.compile(
    _EMOJI_BASE + "[️\U0001F3FB-\U0001F3FF]*(?:‍" + _EMOJI_BASE + "[️\U0001F3FB-\U0001F3FF]*)*"
)
_HASHTAG_RE = re.compile(r"(?:^|(?<=\s))[#＃][^\s#＃]+")


def normalize(text: str) -> str:
    """全角/半角・大文字小文字・空白の違いを吸収して比較用にする。"""
    s = unicodedata.normalize("NFKC", text or "").lower()
    return re.sub(r"\s+", "", s)


def find_words(text: str, words: Iterable[str]) -> List[str]:
    n = normalize(text)
    return [w for w in words if w and normalize(w) in n]


def find_ng_words(text: str, ng_words: Iterable[str]) -> List[str]:
    return find_words(text, ng_words)


def count_emoji(text: str) -> int:
    return len(_EMOJI_RE.findall(text or ""))


def hashtags(text: str) -> List[str]:
    return [h.strip() for h in _HASHTAG_RE.findall(text or "")]


def similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, normalize(a), normalize(b)).ratio()


def validate_post(
    rendered: str,
    *,
    ng_words: Iterable[str] = (),
    banned_phrases: Iterable[str] = (),
    max_len: int = MAX_LEN,
    max_emoji: int = 2,
    required_hashtags: int = 1,
) -> List[str]:
    """投稿本文（LINE URL差し込み後）の問題点を日本語で返す。空なら合格。"""
    errors: List[str] = []
    if not rendered or not rendered.strip():
        return ["本文が空です"]
    if len(rendered) > max_len:
        errors.append(f"{max_len}文字を超えています（{len(rendered)}文字）")
    ng = find_ng_words(rendered, ng_words)
    if ng:
        errors.append("NGワードを含みます: " + "、".join(ng))
    bp = find_words(rendered, banned_phrases)
    if bp:
        errors.append("使えない表現（誇大・実態と違う）を含みます: " + "、".join(bp))
    e = count_emoji(rendered)
    if e > max_emoji:
        errors.append(f"絵文字が{max_emoji}個を超えています（{e}個）")
    if required_hashtags is not None:
        h = hashtags(rendered)
        if len(h) != required_hashtags:
            errors.append(f"ハッシュタグは{required_hashtags}個にしてください（{len(h)}個）")
    return errors


_POLL_RE = re.compile(r"^\s*[【\[]?投票[】\]]?\s*[:：]\s*(.+)$")
POLL_MAX_OPTION = 25


def split_poll(text: str):
    """本文中の「投票：A／B／C」の行を取り出す。戻り値: (投票行を除いた本文, 選択肢のリスト or None)"""
    lines, poll = [], None
    for ln in (text or "").splitlines():
        m = _POLL_RE.match(ln)
        if m and poll is None:
            poll = [o.strip() for o in re.split(r"[／/|｜]", m.group(1)) if o.strip()]
            continue
        lines.append(ln)
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return body, poll


def poll_errors(poll) -> List[str]:
    if poll is None:
        return []
    errs = []
    if not 2 <= len(poll) <= 4:
        errs.append(f"投票の選択肢は2〜4個にしてください（{len(poll)}個）")
    long = [o for o in poll if len(o) > POLL_MAX_OPTION]
    if long:
        errs.append(f"投票の選択肢は{POLL_MAX_OPTION}文字以内にしてください: " + "、".join(long))
    return errs
