from threads_bot import textcheck as T

NG = ["闇バイト", "即日100万", "書類なし", "身分証不要"]


def test_ng_word_detected():
    assert T.find_ng_words("これは闇バイトではありません", NG) == ["闇バイト"]


def test_ng_word_ignores_spaces_and_width():
    assert T.find_ng_words("即日１００万 稼げる", NG) == ["即日100万"]
    assert T.find_ng_words("闇 バイト", NG) == ["闇バイト"]
    assert T.find_ng_words("身分証 不要です", NG) == ["身分証不要"]


def test_ng_word_none():
    assert T.find_ng_words("日給12,000円〜、未経験OKです", NG) == []


def test_emoji_count():
    assert T.count_emoji("こんにちは") == 0
    assert T.count_emoji("お疲れさまです👷‍♂️✨") == 2  # ZWJ連結は1個
    assert T.count_emoji("👍🏻👍👇") == 3               # 肌色修飾は1個として数える


def test_hashtags():
    assert T.hashtags("本文\n#建設求人") == ["#建設求人"]
    assert T.hashtags("本文 #建設 #日払い") == ["#建設", "#日払い"]
    assert T.hashtags("URL https://x.com/a#frag") == []


def test_validate_post_ok():
    body = "未経験OKの現場です。日給12,000円〜👷\n詳しくはLINEから\nhttps://lin.ee/abc\n#建設求人"
    assert T.validate_post(body, ng_words=NG) == []


def test_validate_post_errors():
    body = "誰でも月50万！闇バイトじゃない😀😀😀\n#a #b"
    errs = T.validate_post(body, ng_words=NG, banned_phrases=["誰でも月50万"])
    joined = " ".join(errs)
    assert "NGワード" in joined
    assert "使えない表現" in joined
    assert "絵文字" in joined
    assert "ハッシュタグ" in joined


def test_validate_post_length():
    body = "あ" * 501 + "\n#建設"
    assert any("500文字" in e for e in T.validate_post(body))
