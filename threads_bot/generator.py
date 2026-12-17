"""F1. 投稿下書きのAI生成。

Threads に依存しない（文字数上限などを引数で受け取る）ので、X・Instagram にも流用できる。
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import textcheck
from .config import TYPE_LABELS
from .linkutil import PLACEHOLDER

log = logging.getLogger(__name__)

TYPE_GUIDE = {
    "あるある": "現場仕事や仕事探しの『あるある』『本音』を1つ取り上げ、読んだ人が『わかる』と思って"
               "コメントしたくなる短い投稿にする（200文字前後まで）。求人の条件・日給・LINEへの誘導は入れない。"
               "最後は『みなさんはどうですか？』のような、答えやすい問いかけで終える。"
               "特定の会社や職業、人を悪く言わない。事実や数字は作らない。",
    "投票": "仕事選び・働き方・現場の話題で、気軽に答えられる質問を1つ出し、Threadsの投票を付ける。"
           "本文は質問と一言だけ（150文字前後まで）。求人の条件・日給・LINEへの誘導は入れない。"
           "本文の最後（ハッシュタグの直前の行）に『投票：選択肢A／選択肢B／選択肢C』の形で選択肢を2〜4個書く"
           "（各25文字以内、全角スラッシュ『／』区切り）。"
           "例：『仕事を選ぶとき一番気にするのは？』→ 投票：日給の高さ／休みの多さ／人間関係／家からの近さ",
    "募集告知": "求人の募集告知。業務内容・日給・勤務地エリア・時間・契約形態（雇用形態）を必ず全部入れ、"
                "日払い可否・未経験OKなどにも触れる。『日給以外の魅力』からも1つ以上を入れる。"
                "最後にLINEへの誘導を入れる（{link_rule}）。",
    "働く魅力": "『日給以外の魅力』から1つだけ選び、それが働く人の生活や将来にとってどういう意味があるかを、"
               "読み手の悩み（収入が不安定、将来が不安、住む所がない など）に寄り添って伝える。"
               "日給の高さで勝負せず、『長く安心して働ける』『続けるほど上がる』などの価値で興味を持ってもらう。"
               "書かれていない具体的な数字（昇給額・寮費・人数など）は作らず、詳しくはLINEで案内すると書く。"
               "最後にLINEへの誘導を入れる（{link_rule}）。",
    "現場の1日": "現場の1日の流れ（集合時間・作業内容・休憩・終わりの時間など）を具体的に描き、仕事のリアルさを伝える。"
                "求人情報に書かれていない事実（具体的な現場名や人数など）は作らない。",
    "QandA": "よくある質問（例：道具は？服装は？未経験でも大丈夫？いつから？寮はある？社保は？昇給は？）に1つ答える。"
             "答えは求人情報と『その他の事実』に書かれていることだけを使う。書かれていないことは断定せず"
             "「詳しくはLINEで個別にご案内します」とだけ書く。「求人情報に載っていない」など内部の事情は書かない。",
    "働く人の声": "下にある『実際の働く人の声』から1つだけ選び、言葉を変えずに紹介する。架空の体験談は絶対に作らない。",
    "お金の話": "日給×出勤日数の具体例を計算して示す。日給は求人情報の『計算に使う日給の例』があればその金額すべて"
               "（なければ『日給』の最低額）だけを使い、それ以外の金額は使わない。"
               "出勤日数は求人情報の『月の出勤日数の例』に書かれた日数だけを使い、すべての日数を示す"
               "（それ以外の日数や、週1〜4日だけの働き方の例は出さない）。計算は正確にし、誇張しない。"
               "税金・交通費など不明な点は断定しない。",
}

SYSTEM = """あなたは建設会社の採用担当として、建設現場で働く作業員（未経験OK・日払い可）を募集する
Threads投稿の下書きを書きます。読み手は20〜50代の、仕事を探している人です。

# 守るルール
- 会社名は本文に書かない（「当社」「うち」などで表す）
- 他社と比べたり悪く言ったりしない。「業界最高」「どこよりも高い」など比較・最上級の表現は使わない
- 口調は親しみやすく、上から目線にしない。です・ます調を基本に、少しくだけてもよい
- 絵文字は1投稿2個まで（0個でもよい）
- ハッシュタグは各投稿の最後の行に1つだけ。半角#で始める。Threadsではこれが「トピック」になり、
  そのトピックを見ている人に届くので、下の『使うハッシュタグ』の中から投稿内容に合うものを選ぶ（それ以外は作らない）
- 本文は{max_len}文字以内
- 「誰でも月50万」「楽して稼げる」「絶対稼げる」のような誇大表現は禁止
- 求人情報に書かれていない条件・金額・実績・体験談を作らない
- これは日雇い（1日単位の仕事）の募集ではない。「日雇い」「単発」「1日だけOK」のような表現は使わない。
  「日払い」は給料の受け取り方として書く（日払い＝日雇いと誤解されないようにする）
- 雇用形態に合わない言葉を使わない。正社員の募集なら「バイト」「アルバイト」「パート」「週◯日だけ」
  「スキマ時間」のような短時間・非正規を思わせる表現やハッシュタグは使わない
- 投稿の中に「求人情報に書いていない」「ルール上」のような、作成の裏側の事情を書かない
- {link_rule_full}
- 書き出しの1文は毎回ちがう形にする（「〜な方へ」「〜を考えている方へ」のような呼びかけで始めるのは週1回まで）
- 求人の宣伝っぽい定型文を繰り返さない。同じ条件の羅列（仕事・日給・時間…）は募集告知だけにする
- 「直近の投稿」と書き出し・言い回し・構成が似ないようにする。同じ週の投稿同士も被らせない
- 投稿タイプごとの指示に従う
"""


def link_in_post(cfg: Dict[str, Any]) -> bool:
    """投稿本文にLINEのURLを入れるか。false ならプロフィールのリンクへ誘導する（スパム判定対策）。"""
    return bool((cfg.get("posting") or {}).get("link_in_post", False))


_URL_RE = re.compile(r"https?://|lin\.ee|line\.me", re.I)


def has_link(text: str) -> bool:
    return PLACEHOLDER in (text or "") or bool(_URL_RE.search(text or ""))


def extra_checks(body: str, post_type: str, cfg: Dict[str, Any]) -> List[str]:
    errs: List[str] = []
    _, poll = textcheck.split_poll(body)
    if post_type == "投票" and poll is None:
        errs.append("『投票：A／B／C』の行がありません")
    if post_type != "投票" and poll is not None:
        errs.append("投票タイプ以外に投票の行を入れない")
    errs += textcheck.poll_errors(poll)
    tags = [t.lstrip("#") for t in ((cfg.get("posting") or {}).get("topic_tags") or [])]
    if tags:
        used = [h.lstrip("#＃") for h in textcheck.hashtags(body)]
        if used and used[0] not in tags:
            errs.append(f"ハッシュタグ #{used[0]} は『使うハッシュタグ』にありません")
    return errs


def build_slots(start: date, days: int, times: Sequence[str], ratio: Dict[str, int],
                has_voices: bool, tzinfo) -> List[Tuple[datetime, str]]:
    """日付×時刻の枠に、比率どおり投稿タイプを割り当てる（なめらかな重み付きラウンドロビン）。"""
    weights = {k: int(v) for k, v in ratio.items() if int(v or 0) > 0}
    if not has_voices:
        weights.pop("働く人の声", None)
    if not weights:
        weights = {"募集告知": 1}
    current = {k: 0 for k in weights}
    total = sum(weights.values())
    slots: List[Tuple[datetime, str]] = []
    for d in range(days):
        day = start + timedelta(days=d)
        for t in times:
            hh, mm = (int(x) for x in str(t).split(":"))
            for k in current:
                current[k] += weights[k]
            pick = max(current, key=lambda k: current[k])
            current[pick] -= total
            slots.append((datetime.combine(day, time(hh, mm), tzinfo=tzinfo), pick))
    return slots


def _job_block(job: Dict[str, Any]) -> str:
    lines = [
        f"- 業務内容: {job.get('work', '')}",
        f"- 日給: {job.get('daily_wage', '')}",
        f"- 支払い: {job.get('payment', '')}",
        f"- 勤務地エリア: {job.get('area', '')}",
        f"- 時間: {job.get('hours', '')}",
        f"- 契約形態（雇用形態）: {job.get('contract_type', '')}",
        f"- 応募条件: {job.get('requirements', '')}",
    ]
    days = [int(d) for d in (job.get("monthly_work_days") or []) if str(d).strip()]
    wages = [int(w) for w in (job.get("wage_examples") or []) if str(w).strip()]
    if wages:
        lines.append("- 計算に使う日給の例: " + "、".join(f"日給{w:,}円" for w in wages))
    if days:
        lines.append("- 月の出勤日数の例: " + "、".join(f"月{d}日" for d in days))
        if wages:
            lines.append("- 月の目安（計算済み。この数字をそのまま使う）:")
            lines += [f"  - 日給{w:,}円×月{d}日＝{w * d:,}円" for w in wages for d in days]
    strengths = [d for d in (job.get("strengths") or []) if str(d).strip()]
    if strengths:
        lines.append("- 日給以外の魅力:")
        lines += [f"  - {d}" for d in strengths]
    details = [d for d in (job.get("details") or []) if str(d).strip()]
    if details:
        lines.append("- その他の事実:")
        lines += [f"  - {d}" for d in details]
    return "\n".join(lines)


def build_prompt(slots: List[Tuple[datetime, str]], cfg: Dict[str, Any], recent: List[str],
                 top: List[Dict[str, Any]], url_len: int, fixes: Optional[Dict[int, str]] = None
                 ) -> Tuple[str, str]:
    system = SYSTEM.replace("{max_len}", str(textcheck.MAX_LEN))
    if link_in_post(cfg):
        system = system.replace("{link_rule_full}", "LINEに誘導するときは、URLを直接書かず必ず {line_url} という文字をそのまま入れる"
                                f"（{{line_url}}は約{url_len}文字に置き換わる前提で文字数を数える）")
        rule = "誘導文のあとに {line_url} を入れる"
    else:
        system = system.replace("{link_rule_full}", "本文にURL（http〜、lin.ee など）や {line_url} を絶対に書かない。"
                                "LINEへの誘導は『プロフィールのリンクからLINEで相談できます』のように、プロフィールのリンクを案内する形にする"
                                "（言い回しは毎回変えてよい）")
        rule = "URLは書かず、プロフィールのリンクからLINEへ、と案内する"
    job = cfg["job"]
    parts = ["# 求人情報（事実はここに書かれたことだけを使う）", _job_block(job)]
    voices = job.get("voices") or []
    if voices:
        parts.append("# 実際の働く人の声（『働く人の声』タイプはここから選ぶ）")
        parts += [f"- {v}" for v in voices]
    tags = (cfg.get("posting") or {}).get("topic_tags") or []
    if tags:
        parts.append("# 使うハッシュタグ（この中から1つ）")
        parts.append("、".join(f"#{t}" for t in tags))
    parts.append("# 投稿タイプごとの指示")
    parts += [f"- {TYPE_LABELS.get(k, k)}: {v.replace('{link_rule}', rule)}" for k, v in TYPE_GUIDE.items()
              if k != "働く人の声" or voices]
    if top:
        parts.append("# 参考にする投稿（反応が良かったもの。雰囲気は参考にし、文章はコピーしない）")
        for t in top:
            parts.append(f"<post type=\"{t['type']}\" engagement=\"{t['er']:.1%}\">\n{t['body'][:500]}\n</post>")
    if recent:
        parts.append("# 直近の投稿（これらと似せない）")
        parts += [f"<recent>\n{b[:300]}\n</recent>" for b in recent[-30:]]
    parts.append("# 作ってほしい投稿")
    for i, (when, t) in enumerate(slots):
        wd = "月火水木金土日"[when.weekday()]
        line = f"{i}. {when.month}/{when.day}({wd}) {when:%H:%M} / タイプ: {TYPE_LABELS.get(t, t)}"
        if fixes and i in fixes:
            line += f" / 前回の下書きの問題: {fixes[i]} → 直して書き直す"
        parts.append(line)
    parts.append("各投稿を index（上の番号）と body（本文）の組で、全件返してください。")
    return system, "\n".join(parts)


SCHEMA = {
    "type": "object",
    "properties": {
        "posts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"index": {"type": "integer"}, "body": {"type": "string"}},
                "required": ["index", "body"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["posts"],
    "additionalProperties": False,
}


def check_draft(body: str, post_type: str, cfg: Dict[str, Any], sample_url: str,
                others: List[str]) -> Tuple[str, List[str]]:
    """下書きを検査し（必要なら軽く補修して）、(本文, 問題点) を返す。"""
    body = (body or "").strip()
    if not link_in_post(cfg):
        rendered = body.replace(PLACEHOLDER, sample_url)
        errors = textcheck.validate_post(rendered, ng_words=cfg.get("ng_words") or [],
                                         banned_phrases=cfg.get("banned_phrases") or [])
        if has_link(body):
            errors.append("本文にURLが入っています（URLは書かず、プロフィールのリンクへ案内する）")
        errors += extra_checks(body, post_type, cfg)
        for o in others:
            if o and textcheck.similarity(body, o) > 0.8:
                errors.append("直近の投稿と内容が似すぎています")
                break
        return body, errors
    if post_type == "募集告知" and PLACEHOLDER not in body:
        tag_lines = [ln for ln in body.splitlines() if textcheck.hashtags(ln)]
        main = "\n".join(ln for ln in body.splitlines() if ln not in tag_lines).rstrip()
        body = main + "\n\n詳しくはLINEから\n" + PLACEHOLDER + ("\n" + tag_lines[-1] if tag_lines else "")
    rendered = body.replace(PLACEHOLDER, sample_url)
    errors = textcheck.validate_post(rendered, ng_words=cfg.get("ng_words") or [],
                                     banned_phrases=cfg.get("banned_phrases") or [])
    for o in others:
        if o and textcheck.similarity(body, o) > 0.8:
            errors.append("直近の投稿と内容が似すぎています")
            break
    return body, errors


def generate(llm: Any, cfg: Dict[str, Any], slots: List[Tuple[datetime, str]], recent: List[str],
             top: List[Dict[str, Any]], sample_url: str, max_rounds: int = 3
             ) -> Tuple[List[Dict[str, Any]], List[str]]:
    """slots ぶんの下書きを作る。戻り値: (合格した下書き, 作れなかった理由)"""
    results: Dict[int, str] = {}
    fixes: Dict[int, str] = {}
    pending = list(range(len(slots)))
    for rnd in range(max_rounds):
        if not pending:
            break
        sub = [slots[i] for i in pending]
        sub_fixes = {j: fixes[i] for j, i in enumerate(pending) if i in fixes}
        system, user = build_prompt(sub, cfg, recent, top, len(sample_url), sub_fixes)
        data = llm.json(model=cfg["ai"]["generate_model"], system=system, user=user, schema=SCHEMA,
                        max_tokens=32000, effort="medium")
        got = {int(p["index"]): p["body"] for p in data.get("posts", []) if isinstance(p.get("index"), int)}
        still: List[int] = []
        for j, i in enumerate(pending):
            body = got.get(j)
            if body is None:
                fixes[i] = "出力されていませんでした"
                still.append(i)
                continue
            others = recent + [results[k] for k in results]
            body, errs = check_draft(body, slots[i][1], cfg, sample_url, others)
            if errs:
                fixes[i] = "／".join(errs)
                still.append(i)
                log.info("下書き%d を作り直します: %s", i, fixes[i])
            else:
                results[i] = body
        pending = still
    drafts = [{"when": slots[i][0], "type": slots[i][1], "body": results[i]} for i in sorted(results)]
    failed = [f"{slots[i][0].strftime('%m/%d %H:%M')} {TYPE_LABELS.get(slots[i][1])}: {fixes.get(i)}"
              for i in pending]
    return drafts, failed
