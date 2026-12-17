from threads_bot.jobs import approve
from threads_bot.store import QUEUE


def test_approve_future_reject_past(ctx):
    ctx.store.append(QUEUE, [
        {"id": "past", "予定日時": "2026-11-22 07:00", "本文": "a", "status": "下書き"},
        {"id": "future", "予定日時": "2026-11-30 07:00", "本文": "b", "status": "下書き"},
        {"id": "keep", "予定日時": "2026-11-30 12:15", "本文": "c", "status": "却下"},
    ])
    assert approve.run(ctx) == {"approved": 1, "rejected": 1}
    st = {r["id"]: r["status"] for r in ctx.store.read(QUEUE)}
    assert st == {"past": "却下", "future": "承認", "keep": "却下"}
