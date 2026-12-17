"""あるある・投票タイプ、トピックタグ。"""
from threads_bot import generator, textcheck
from threads_bot.jobs import post
from threads_bot.store import QUEUE

from .conftest import make_ctx


def _cfg(cfg):
    cfg["posting"]["link_in_post"] = False
    cfg["posting"]["topic_tags"] = ["建設業", "仕事探し"]
    return cfg


def test_split_poll():
    body, poll = textcheck.split_poll("仕事選びで大事なのは？\n\n投票：日給／休み／人間関係\n#仕事探し")
    assert poll == ["日給", "休み", "人間関係"] and "投票" not in body and body.endswith("#仕事探し")
    assert textcheck.split_poll("ふつうの投稿\n#建設業") == ("ふつうの投稿\n#建設業", None)
    assert textcheck.poll_errors(["a"]) and textcheck.poll_errors(["a" * 26, "b"])


def test_check_draft_poll_and_tags(cfg):
    _cfg(cfg)
    ok = "仕事選びで大事なのは？\n投票：日給／休み\n#仕事探し"
    assert generator.check_draft(ok, "投票", cfg, "u", [])[1] == []
    assert generator.check_draft("質問だけ\n#仕事探し", "投票", cfg, "u", [])[1]
    assert generator.check_draft(ok, "あるある", cfg, "u", [])[1]
    assert any("ハッシュタグ" in e for e in generator.check_draft("わかる？\n#適当タグ", "あるある", cfg, "u", [])[1])


def test_prompt_lists_tags_and_new_types(cfg):
    _cfg(cfg)
    _, user = generator.build_prompt([], cfg, [], [], 30)
    assert "#建設業" in user and "あるある" in user and "投票：" in user


def test_post_sends_poll(cfg):
    ctx = make_ctx(_cfg(cfg))
    ctx.store.append(QUEUE, [{"id": "1", "予定日時": "2026-11-23 12:15", "タイプ": "投票",
                              "本文": "大事なのは？\n投票：日給／休み\n#仕事探し", "status": "承認"}])
    assert post.run(ctx)["posted"] == 1
    assert ctx.api.last_poll == ["日給", "休み"]
    assert "投票" not in ctx.api.calls[0][1]


def test_chat_reply_filters(cfg):
    from threads_bot import classifier as C
    from .conftest import FakeLLM
    assert C.chat_reply("わかる！", cfg, FakeLLM(responses=[{"reply": "ですよね！冬の朝は特にきついです"}])) \
        == "ですよね！冬の朝は特にきついです"
    assert C.chat_reply("わかる", cfg, FakeLLM(responses=[{"reply": "LINEで話しましょう https://lin.ee/x"}])) == ""
    assert C.chat_reply("わかる", cfg, None) == ""
