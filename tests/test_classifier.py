import random

from threads_bot import classifier as C

from .conftest import FakeLLM


def rc(cfg, text):
    return C.rule_classify(text, cfg["reply"], cfg["ng_words"])


def test_interest(cfg):
    r = rc(cfg, "興味あります！")
    assert r.label == C.INTEREST and r.method == "ルール"
    assert rc(cfg, "働きたいです").label == C.INTEREST
    assert rc(cfg, "dmしてもいいですか").label == C.INTEREST  # 大文字小文字を無視


def test_question_with_topic(cfg):
    r = rc(cfg, "日給はいくらですか？")
    assert r.label == C.QUESTION and r.topic == "日給"
    assert rc(cfg, "場所はどこですか").topic == "場所"
    assert rc(cfg, "服装は自由？").topic == "持ち物"


def test_question_beats_interest(cfg):
    r = rc(cfg, "応募したいけど、未経験でも大丈夫？")
    assert r.label == C.QUESTION and r.topic == "未経験"


def test_negative_goes_to_ai(cfg):
    assert rc(cfg, "興味ないです") is None


def test_ng_first(cfg):
    r = rc(cfg, "これ闇バイトでしょ？日給いくら")
    assert r.label == C.NG


def test_no_rule_match(cfg):
    assert rc(cfg, "おつかれさまです！") is None


def test_llm_fallback(cfg):
    llm = FakeLLM(responses=[{"label": "批判・荒らし", "topic": "なし"}])
    r = C.classify("怪しすぎる", cfg, llm)
    assert r.label == C.ABUSE and r.method == "AI"
    assert llm.calls[0]["model"] == cfg["ai"]["classify_model"]


def test_llm_error_is_other(cfg):
    class Boom:
        def json(self, **kw):
            raise RuntimeError("down")

    r = C.classify("うーん", cfg, Boom())
    assert r.label == C.OTHER and r.method == "AI失敗"


def test_no_llm_is_other(cfg):
    assert C.classify("こんにちは", cfg, None).label == C.OTHER


def test_decide_reply_contains_line_url(cfg):
    c = C.Classification(C.INTEREST, "ルール")
    a = C.decide_action(c, cfg, already_replied=False, line_url="https://lin.ee/reply")
    assert a.kind == "reply" and "https://lin.ee/reply" in a.text


def test_decide_question_answer(cfg):
    c = C.Classification(C.QUESTION, "ルール", topic="日給")
    a = C.decide_action(c, cfg, already_replied=False, line_url="https://lin.ee/reply")
    assert a.kind == "reply"
    assert cfg["job"]["daily_wage"] in a.text and "https://lin.ee/reply" in a.text


def test_decide_once_per_user(cfg):
    c = C.Classification(C.INTEREST, "ルール")
    assert C.decide_action(c, cfg, already_replied=True, line_url="u").kind == "skip"


def test_decide_ng_hide_and_toggle(cfg):
    c = C.Classification(C.NG, "NG語")
    assert C.decide_action(c, cfg, already_replied=False, line_url="u").kind == "hide"
    cfg["reply"]["hide_ng_replies"] = False
    assert C.decide_action(c, cfg, already_replied=False, line_url="u").kind == "skip"


def test_decide_abuse_and_chat(cfg):
    assert C.decide_action(C.Classification(C.ABUSE, "AI"), cfg, already_replied=False, line_url="u").kind == "skip"
    assert C.decide_action(C.Classification(C.CHAT, "AI"), cfg, already_replied=False, line_url="u").kind == "notify"
    assert C.decide_action(C.Classification(C.OTHER, "AI"), cfg, already_replied=False, line_url="u").kind == "notify"


def test_no_line_url_means_notify(cfg):
    c = C.Classification(C.INTEREST, "ルール")
    assert C.decide_action(c, cfg, already_replied=False, line_url="").kind == "notify"


def test_templates_vary(cfg):
    rng = random.Random(1)
    c = C.Classification(C.INTEREST, "ルール")
    texts = {C.decide_action(c, cfg, already_replied=False, line_url="u", rng=rng).text for _ in range(30)}
    assert len(texts) >= 3


def test_avoid_recent_text(cfg):
    c = C.Classification(C.INTEREST, "ルール")
    first = C.build_reply_text(c, cfg, "u", rng=random.Random(0))
    for seed in range(20):
        a = C.decide_action(c, cfg, already_replied=False, line_url="u", recent_texts=[first],
                            rng=random.Random(seed))
        assert a.text != first


def test_day_labor_question_answered(cfg):
    r = rc(cfg, "日雇いですか？1日だけでも大丈夫？")
    assert r.label == C.QUESTION and r.topic == "働き方"
    a = C.decide_action(r, cfg, already_replied=False, line_url="https://lin.ee/reply")
    assert "日雇い" in a.text and "募集は行っていません" in a.text


def test_day_pay_is_wage_topic(cfg):
    assert rc(cfg, "日払いできますか").topic == "日給"
