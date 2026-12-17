from threads_bot.jobs import rewrite
from threads_bot.store import QUEUE

from .conftest import FakeLLM, make_ctx

NEW = "未経験OKの建築現場で、正社員の仲間を探しています。日給12,000円〜\n詳しくはLINEから\n{line_url}\n#建設求人"


def test_rewrites_only_rule_breaking_future_rows(cfg):
    ctx = make_ctx(cfg, llm=FakeLLM([{"posts": [{"index": 0, "body": NEW}]}]))
    ctx.store.append(QUEUE, [
        {"id": "a", "予定日時": "2026-11-30 12:15", "タイプ": "募集告知", "status": "承認",
         "本文": "ACMEでは正社員を募集中です\n{line_url}\n#建設求人"},
        {"id": "b", "予定日時": "2026-11-30 20:30", "タイプ": "募集告知", "status": "承認",
         "本文": "現場で働く仲間を募集中です。日給12,000円〜\n{line_url}\n#未経験歓迎"},
        {"id": "past", "予定日時": "2026-11-22 12:15", "タイプ": "募集告知", "status": "承認",
         "本文": "ACMEです\n{line_url}\n#建設求人"},
    ])
    assert rewrite.run(ctx) == {"rewritten": 1, "failed": 0}
    rows = {r["id"]: r for r in ctx.store.read(QUEUE)}
    assert rows["a"]["本文"] == NEW and rows["a"]["status"] == "承認"
    assert "ACME" not in rows["b"]["本文"] and rows["b"]["本文"].startswith("現場で")
    assert "ACME" in rows["past"]["本文"]
    assert len(ctx.llm.calls) == 1


def test_nothing_to_rewrite(cfg):
    ctx = make_ctx(cfg, llm=FakeLLM())
    assert rewrite.run(ctx)["rewritten"] == 0
    assert ctx.llm.calls == []
