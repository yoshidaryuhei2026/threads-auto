import random

from threads_bot.jobs import reply
from threads_bot.store import REPLY_LOG

from .conftest import FakeAPI, FakeLLM, make_ctx


def _setup(api):
    api.posts.append({"id": "P1", "text": "募集です", "timestamp": "2026-11-23T00:00:00+0000"})


def _c(cid, user, text, ts="2026-11-23T03:00:00+0000"):
    return {"id": cid, "username": user, "text": text, "timestamp": ts}


def test_interest_reply_once_per_user(cfg):
    api = FakeAPI()
    _setup(api)
    api.replies["P1"] = [_c("C1", "taro", "興味あります"), _c("C2", "taro", "応募したいです")]
    ctx = make_ctx(cfg, api=api, llm=FakeLLM())
    stats = reply.run(ctx, rng=random.Random(0))
    replies = [c for c in api.calls if c[0] == "post"]
    assert len(replies) == 1
    assert replies[0][3] == "C1" and "https://lin.ee/reply" in replies[0][1]
    assert stats["replied"] == 1
    log = ctx.store.read(REPLY_LOG)
    assert [r["対応"] for r in log][0] == "返信済み"
    assert "自動返信済み" in log[1]["対応"]

    # 次の回：同じ人が別のコメント → 返信しない／処理済みは再処理しない
    api.replies["P1"].append(_c("C3", "Taro", "詳しく知りたい"))
    reply.run(ctx, rng=random.Random(0))
    assert len([c for c in api.calls if c[0] == "post"]) == 1
    assert len(ctx.store.read(REPLY_LOG)) == 3


def test_ng_hidden_and_logged(cfg):
    api = FakeAPI()
    _setup(api)
    api.replies["P1"] = [_c("C1", "x", "身分証不要って本当？")]
    ctx = make_ctx(cfg, api=api, llm=FakeLLM())
    reply.run(ctx)
    assert ("hide", "C1") in api.calls
    assert not [c for c in api.calls if c[0] == "post"]
    log = ctx.store.read(REPLY_LOG)
    assert log[0]["判定"] == "NG語" and log[0]["対応"] == "非表示"


def test_chat_notifies_discord(cfg):
    api = FakeAPI()
    _setup(api)
    api.replies["P1"] = [_c("C1", "hana", "いつも見てます！")]
    ctx = make_ctx(cfg, api=api, llm=FakeLLM(label="雑談"))
    reply.run(ctx)
    assert not [c for c in api.calls if c[0] == "post"]
    assert any("要確認" in m and "hana" in m for m in ctx.notifier.sent)


def test_own_comments_and_old_comments_ignored(cfg):
    api = FakeAPI()
    _setup(api)
    api.replies["P1"] = [_c("C1", "meimon_official", "ありがとうございます"),
                         _c("C2", "jiro", "興味あります", ts="2026-11-15T00:00:00+0000")]
    ctx = make_ctx(cfg, api=api, llm=FakeLLM())
    reply.run(ctx)
    assert not [c for c in api.calls if c[0] == "post"]
    log = ctx.store.read(REPLY_LOG)
    assert len(log) == 1 and "古い" in log[0]["対応"]


def test_max_per_run(cfg):
    cfg["reply"]["max_per_run"] = 2
    api = FakeAPI()
    _setup(api)
    api.replies["P1"] = [_c(f"C{i}", f"user{i}", "興味あります") for i in range(5)]
    ctx = make_ctx(cfg, api=api, llm=FakeLLM())
    reply.run(ctx)
    assert len([c for c in api.calls if c[0] == "post"]) == 2
    reply.run(ctx)
    assert len([c for c in api.calls if c[0] == "post"]) == 4


def test_dry_run_does_nothing(cfg):
    api = FakeAPI(dry_run=True)
    _setup(api)
    api.replies["P1"] = [_c("C1", "taro", "興味あります"), _c("C2", "x", "闇バイト？")]
    ctx = make_ctx(cfg, api=api, llm=FakeLLM(), dry_run=True)
    stats = reply.run(ctx)
    assert api.calls == []
    assert ctx.store.read(REPLY_LOG) == []
    assert stats["replied"] == 1 and stats["hidden"] == 1
