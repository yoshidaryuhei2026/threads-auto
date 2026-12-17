from collections import Counter
from datetime import date

from threads_bot import generator, learning
from threads_bot.jobs import insights, token, weekly
from threads_bot.linkutil import build_line_url
from threads_bot.store import ACCOUNT, DAILY, QUEUE, SYSTEM
from threads_bot.timeutil import parse_sheet_datetime

from .conftest import JST, FakeLLM, make_ctx

GOOD = "未経験OKの軽作業です。日給12,000円〜、日払いOK。\n詳しくはLINEから\n{line_url}\n#建設求人"


def test_build_slots_ratio():
    ratio = {"募集告知": 3, "現場の1日": 2, "QandA": 2, "働く人の声": 1, "お金の話": 1}
    slots = generator.build_slots(date(2026, 11, 30), 7, ["07:00", "12:15", "20:30"], ratio, False, JST)
    assert len(slots) == 21
    cnt = Counter(t for _, t in slots)
    assert "働く人の声" not in cnt
    assert cnt["募集告知"] > cnt["お金の話"]
    assert slots[0][0].hour == 7 and slots[1][0].minute == 15


def test_build_slots_with_voices():
    slots = generator.build_slots(date(2026, 11, 30), 7, ["07:00", "12:15", "20:30"],
                                  {"募集告知": 3, "働く人の声": 1}, True, JST)
    assert "働く人の声" in {t for _, t in slots}


WORDS = ["朝", "昼", "夕方", "雨の日", "初日", "道具", "服装", "休憩", "集合", "片付け", "先輩", "週末",
         "平日", "資材", "足場", "清掃", "搬入", "解体", "内装", "外構", "現場"]


def _body(i):
    w = WORDS[i % len(WORDS)]
    return f"{w}{i}について。" + w * 20 + f"。\n詳しくはLINEから\n{{line_url}}\n#建設求人"


def _posts(n):
    return {"posts": [{"index": i, "body": _body(i)} for i in range(n)]}


def test_weekly_generates_21_drafts_without_ng(cfg):
    llm = FakeLLM(responses=[_posts(21)])
    ctx = make_ctx(cfg, llm=llm)
    r = weekly.run(ctx)
    rows = ctx.store.read(QUEUE)
    assert r["created"] == 21 and len(rows) == 21
    assert all(row["status"] == "下書き" for row in rows)
    assert all(not any(w in row["本文"] for w in cfg["ng_words"]) for row in rows)
    assert rows[0]["予定日時"] == "2026-11-24 07:00"
    assert len({row["id"] for row in rows}) == 21


def test_bad_drafts_are_regenerated(cfg):
    bad = {"posts": [{"index": 0, "body": "書類なしでOK！\n#建設"}, {"index": 1, "body": GOOD}]}
    fixed = {"posts": [{"index": 0, "body": _body(5)}]}
    llm = FakeLLM(responses=[bad, fixed])
    slots = generator.build_slots(date(2026, 11, 30), 1, ["07:00", "12:15"], {"現場の1日": 1}, False, JST)
    drafts, failed = generator.generate(llm, cfg, slots, [], [], "https://lin.ee/post")
    assert len(drafts) == 2 and not failed
    assert "NGワード" in llm.calls[1]["user"]


def test_recruit_post_gets_line_url_appended(cfg):
    body, errs = generator.check_draft("日給12,000円〜の募集です\n#建設求人", "募集告知", cfg,
                                       "https://lin.ee/post", [])
    assert "{line_url}" in body and body.strip().endswith("#建設求人") and not errs


def test_day_labor_wording_rejected(cfg):
    _, errs = generator.check_draft("日雇いOK！日払いもできます\n#建設求人", "現場の1日", cfg,
                                    "https://lin.ee/post", [])
    assert any("日雇い" in e for e in errs)


def test_generation_skips_when_queue_full(cfg):
    ctx = make_ctx(cfg, llm=FakeLLM())
    ctx.store.append(QUEUE, [{"id": "x", "予定日時": "2026-12-20 07:00", "本文": "a", "status": "下書き"}])
    assert weekly.run(ctx)["created"] == 0


def test_tracking_params():
    assert build_line_url("https://lin.ee/abc", add_tracking=False, pid="1") == "https://lin.ee/abc"
    assert build_line_url("https://x.jp/r?a=1", add_tracking=True, pid="99") == \
        "https://x.jp/r?a=1&src=threads&pid=99"


def test_parse_datetime_variants():
    assert parse_sheet_datetime("2026/11/30 7:00:00", "Asia/Tokyo").hour == 7
    assert parse_sheet_datetime("２０２６-１１-３０ ０７:００", "Asia/Tokyo").day == 30
    assert parse_sheet_datetime("あした", "Asia/Tokyo") is None


def test_token_warning_with_fake_expiry(cfg):
    ctx = make_ctx(cfg)
    ctx.settings.token_expires_at_override = "2026-12-01 00:00"
    r = token.run(ctx)
    assert r["days_left"] == 7
    assert any("失効まであと7日" in m for m in ctx.notifier.sent)


def test_token_save_expiry(cfg):
    ctx = make_ctx(cfg)
    ctx.settings.token_expires_at_set = "2027-01-22 00:00"
    r = token.run(ctx)
    assert ctx.store.get_system("token_expires_at") == "2027-01-22 00:00"
    assert r["days_left"] == 59


def test_token_no_warning_when_far(cfg):
    ctx = make_ctx(cfg)
    ctx.store.append(SYSTEM, [{"key": "token_expires_at", "value": "2027-01-20 00:00"}])
    token.run(ctx)
    assert ctx.notifier.sent == []


def test_token_refresh_updates_secret(cfg):
    class GH:
        def __init__(self):
            self.saved = None

        def update_secret(self, name, value):
            self.saved = (name, value)

    ctx = make_ctx(cfg)
    ctx.settings.gh_pat = "pat_xxxxxx"
    ctx.gh = GH()
    ctx.api.refresh_token = lambda: ("NEWTOKEN123", 5184000)
    ctx.store.append(SYSTEM, [{"key": "token_expires_at", "value": "2026-12-01 00:00"}])
    r = token.run(ctx)
    assert r["refreshed"] and ctx.gh.saved == ("THREADS_ACCESS_TOKEN", "NEWTOKEN123")
    assert ctx.store.get_system("token_expires_at").startswith("2027-01-22")
    assert not any("NEWTOKEN123" in m for m in ctx.notifier.sent)


def test_insights_and_report(cfg):
    ctx = make_ctx(cfg)
    ctx.api.posts.append({"id": "M9", "text": "テスト投稿です", "timestamp": "2026-11-23T03:00:00+0000"})
    ctx.store.append(QUEUE, [{"id": "q", "投稿ID": "M9", "タイプ": "募集告知", "本文": "テスト投稿です"}])
    ctx.store.append(ACCOUNT, [{"記録日": "2026-11-22", "フォロワー数": "112"}])
    insights.run(ctx)
    d = ctx.store.read(DAILY)
    assert d[0]["タイプ"] == "募集告知" and d[0]["views"] == "100"
    report = ctx.notifier.sent[-1]
    assert "日次レポート" in report and "+8" in report and "募集告知" in report


def test_learning_top_posts():
    daily = [
        {"記録日": "2026-11-20", "投稿ID": "A", "投稿日時": "2026-11-18 07:00", "タイプ": "Q&A",
         "views": "100", "likes": "10", "replies": "0", "reposts": "0", "quotes": "0"},
        {"記録日": "2026-11-21", "投稿ID": "A", "投稿日時": "2026-11-18 07:00", "タイプ": "Q&A",
         "views": "200", "likes": "10", "replies": "0", "reposts": "0", "quotes": "0"},
        {"記録日": "2026-11-21", "投稿ID": "B", "投稿日時": "2026-11-18 12:15", "タイプ": "募集告知",
         "views": "100", "likes": "20", "replies": "0", "reposts": "0", "quotes": "0"},
        {"記録日": "2026-11-21", "投稿ID": "C", "投稿日時": "2026-11-18 20:30", "タイプ": "募集告知",
         "views": "5", "likes": "5", "replies": "0", "reposts": "0", "quotes": "0"},
    ]
    since = parse_sheet_datetime("2026-10-26", "Asia/Tokyo")
    top = learning.top_posts(daily, [], since=since, tzname="Asia/Tokyo", n=5, min_views=30)
    assert [t["post_id"] for t in top] == ["B", "A"]  # Cは表示が少ないので除外、Aは最新記録で計算
    assert abs(top[1]["er"] - 0.05) < 1e-9


def test_regenerate_keeps_approved(cfg):
    llm = FakeLLM(responses=[_posts(21), _posts(21)])
    ctx = make_ctx(cfg, llm=llm)
    weekly.run(ctx)
    rows = ctx.store.read(QUEUE)
    ctx.store.update(QUEUE, rows[0]["_row"], {"status": "承認"})
    r = weekly.regenerate(ctx)
    rows = ctx.store.read(QUEUE)
    assert rows[0]["status"] == "承認"
    assert len([x for x in rows if x["status"] == "下書き"]) == r["created"]


def test_fulltime_wording_rejected(cfg):
    _, errs = generator.check_draft("週3日勤務で月144,000円\n#建設求人", "お金の話", cfg, "https://lin.ee/x", [])
    assert any("使えない表現" in e for e in errs)


def test_job_details_in_prompt(cfg):
    slots = generator.build_slots(date(2026, 11, 30), 1, ["07:00"], {"QandA": 1}, False, JST)
    _, user = generator.build_prompt(slots, cfg, [], [], 30)
    assert "道具は基本的に現場で用意しています" in user


def test_refresh_keeps_approval_and_today(cfg):
    llm = FakeLLM(responses=[_posts(21), _posts(21)])
    ctx = make_ctx(cfg, llm=llm)
    ctx.store.append(QUEUE, [{"id": "today", "予定日時": "2026-11-23 20:30", "タイプ": "募集告知",
                              "本文": "今日の分\n#建設求人", "status": "承認"}])
    weekly.run(ctx)
    for r in ctx.store.read(QUEUE):
        ctx.store.update(QUEUE, r["_row"], {"status": "承認"})
    r = weekly.refresh(ctx)
    rows = ctx.store.read(QUEUE)
    assert rows[0]["id"] == "today"
    assert r["created"] == 21 and len(rows) == 22
    assert all(x["status"] == "承認" for x in rows)
    assert rows[1]["予定日時"].startswith("2026-11-24")


def test_strengths_in_prompt(cfg):
    slots = generator.build_slots(date(2026, 11, 30), 1, ["07:00"], {"働く魅力": 1}, False, JST)
    _, user = generator.build_prompt(slots, cfg, [], [], 30)
    assert "寮・住まいの相談ができる" in user and "働く魅力" in user


def test_topup_only_when_short(cfg):
    llm = FakeLLM(responses=[_posts(21)])
    ctx = make_ctx(cfg, llm=llm)
    assert weekly.topup(ctx)["created"] == 21          # 空なら作る
    assert weekly.topup(ctx)["created"] == 0           # 7日分あれば作らない
