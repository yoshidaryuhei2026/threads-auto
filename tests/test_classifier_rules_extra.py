from threads_bot.classifier import rule_classify
from threads_bot.config import load_config


def test_strength_topics():
    c = load_config()
    f = lambda t: rule_classify(t, c["reply"], c["ng_words"]).topic  # noqa: E731
    assert f("寮ありますか？") == "寮"
    assert f("給料って上がりますか") == "昇給"
    assert f("社保ある？") == "保険"
    assert f("日給いくら？") == "日給"
