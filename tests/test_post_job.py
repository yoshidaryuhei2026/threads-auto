from threads_bot.jobs import post
from threads_bot.store import QUEUE

from .conftest import FakeAPI, make_ctx


def _row(store, **kw):
    base = {"id": "20261123-01", "予定日時": "2026-11-23 12:15", "タイプ": "募集告知",
            "本文": "未経験OK！日給12,000円〜\n{line_url}\n#建設求人", "status": "承認"}
    base.update(kw)
    store.append(QUEUE, [base])


def test_posts_approved_due(ctx):
    _row(ctx.store)
    r = post.run(ctx)
    assert r["posted"] == 1
    row = ctx.store.read(QUEUE)[0]
    assert row["status"] == "投稿済み" and row["投稿ID"] == "M1" and row["投稿日時"]
    assert "https://lin.ee/post" in ctx.api.calls[0][1]
    # 2回目は投稿IDがあるのでスキップ（冪等）
    assert post.run(ctx)["posted"] == 0
    assert len(ctx.api.calls) == 1


def test_skips_draft_future_and_rejected(ctx):
    _row(ctx.store, status="下書き")
    _row(ctx.store, id="b", 予定日時="2026-11-23 20:30")
    _row(ctx.store, id="c", status="却下")
    assert post.run(ctx)["posted"] == 0


def test_auto_approve(cfg):
    cfg["posting"]["auto_approve"] = True
    ctx = make_ctx(cfg)
    _row(ctx.store, status="下書き")
    assert post.run(ctx)["posted"] == 1


def test_oldest_first_and_one_per_run(ctx):
    _row(ctx.store, id="new", 予定日時="2026-11-23 12:00", 本文="新しい\n#建設")
    _row(ctx.store, id="old", 予定日時="2026/11/23 11:30:00", 本文="古い\n#建設")
    post.run(ctx)
    assert ctx.api.calls[0][1].startswith("古い")
    assert len(ctx.api.calls) == 1


def test_retry_then_success(ctx):
    ctx.api.fail_post_times = 2
    _row(ctx.store)
    assert post.run(ctx)["posted"] == 1


def test_retry_exhausted_marks_failed(ctx):
    ctx.api.fail_post_times = 3
    _row(ctx.store)
    assert post.run(ctx)["failed"] == 1
    row = ctx.store.read(QUEUE)[0]
    assert row["status"] == "失敗" and "boom" in row["エラー"]
    assert any("投稿に失敗" in m for m in ctx.notifier.sent)


def test_missing_line_url_fails(cfg):
    cfg["line"]["line_url_post"] = ""
    ctx = make_ctx(cfg)
    _row(ctx.store)
    assert post.run(ctx)["failed"] == 1
    assert "line_url_post" in ctx.store.read(QUEUE)[0]["エラー"]


def test_ng_word_blocks_post(ctx):
    _row(ctx.store, 本文="書類なしでOK\n#建設")
    assert post.run(ctx)["failed"] == 1
    assert ctx.api.calls == []


def test_duplicate_text_not_reposted(ctx):
    ctx.api.posts.append({"id": "EXIST", "text": "同じ本文\n#建設"})
    _row(ctx.store, 本文="同じ本文\n#建設")
    post.run(ctx)
    assert ctx.api.calls == []
    assert ctx.store.read(QUEUE)[0]["投稿ID"] == "EXIST"


def test_dry_run_keeps_sheet(cfg):
    ctx = make_ctx(cfg, dry_run=True, api=FakeAPI(dry_run=True))
    _row(ctx.store)
    assert post.run(ctx)["posted"] == 1
    assert ctx.store.read(QUEUE)[0]["status"] == "承認"
    assert ctx.api.calls == []


def test_too_late_is_skipped(ctx):
    _row(ctx.store, 予定日時="2026-11-22 20:30")
    r = post.run(ctx)
    assert r["posted"] == 0 and ctx.api.calls == []
    row = ctx.store.read(QUEUE)[0]
    assert row["status"] == "却下" and "見送り" in row["エラー"]


def test_flexible_window(cfg):
    cfg["posting"].update(early_minutes=90, min_interval_minutes=150, active_hours=[7, 23])
    ctx = make_ctx(cfg)
    _row(ctx.store, id="a", 予定日時="2026-11-23 13:30")   # 70分後 → 前倒しで出す
    _row(ctx.store, id="b", 予定日時="2026-11-23 13:40")   # 間隔が空いていないので出さない
    _row(ctx.store, id="c", 予定日時="2026-11-23 14:30")   # 90分より先 → まだ
    assert post.run(ctx)["posted"] == 1
    assert post.run(ctx)["posted"] == 0
    rows = {r["id"]: r for r in ctx.store.read(QUEUE)}
    assert rows["a"]["status"] == "投稿済み" and rows["b"]["status"] == "承認"


def test_outside_active_hours(cfg):
    cfg["posting"].update(active_hours=[7, 12])
    ctx = make_ctx(cfg)
    _row(ctx.store)
    assert post.run(ctx)["posted"] == 0 and ctx.api.calls == []
