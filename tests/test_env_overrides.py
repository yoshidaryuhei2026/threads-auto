from threads_bot.config import load_config


def test_env_fills_line_url_and_banned(monkeypatch):
    monkeypatch.setenv("LINE_URL", "https://lin.ee/test")
    monkeypatch.setenv("EXTRA_BANNED_PHRASES", "ACME, アクメ")
    c = load_config()
    assert c["line"]["line_url_post"] == c["line"]["line_url_reply"] == "https://lin.ee/test"
    assert c["banned_phrases"][:2] == ["ACME", "アクメ"]


def test_repo_config_has_no_private_values(monkeypatch):
    monkeypatch.delenv("LINE_URL", raising=False)
    monkeypatch.delenv("EXTRA_BANNED_PHRASES", raising=False)
    c = load_config()
    assert c["line"]["line_url_post"] == ""
