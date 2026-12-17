from threads_bot.jobs import check
from threads_bot.store import QUEUE


def test_detects_missing_post(ctx):
    ctx.api.posts.append({"id": "LIVE", "text": "a", "timestamp": "2026-11-23T03:00:00+0000"})
    ctx.store.append(QUEUE, [
        {"id": "1", "予定日時": "2026-11-23 07:00", "タイプ": "募集告知", "本文": "残ってる", "status": "投稿済み", "投稿ID": "LIVE"},
        {"id": "2", "予定日時": "2026-11-23 12:15", "タイプ": "QandA", "本文": "消えた", "status": "投稿済み", "投稿ID": "GONE"},
    ])
    r = check.run(ctx)
    assert r == {"posted": 2, "live": 1, "missing": 1}
    assert "消えた" in ctx.notifier.sent[-1] and "残ってる" not in ctx.notifier.sent[-1]
