"""本文にURLを入れない方式（posting.link_in_post: false）。"""
from threads_bot import generator
from threads_bot.jobs import post
from threads_bot.store import QUEUE

from .conftest import make_ctx


def _cfg(cfg):
    cfg["posting"]["link_in_post"] = False
    cfg["posting"]["topic_tags"] = []
    return cfg


def test_prompt_forbids_url_and_points_to_profile(cfg):
    _cfg(cfg)
    system, user = generator.build_prompt([], cfg, [], [], 30)
    assert "プロフィールのリンク" in system and "{link_rule" not in system + user
    assert "{line_url} という文字をそのまま入れる" not in system
    assert "{link_rule}" not in user and "プロフィールのリンク" in user


def test_check_draft_rejects_url_and_does_not_append(cfg):
    _cfg(cfg)
    body, errs = generator.check_draft("募集中です\nプロフィールのリンクからLINEへ\n#建設求人", "募集告知", cfg, "https://lin.ee/x", [])
    assert errs == [] and "{line_url}" not in body
    for bad in ["詳しくは {line_url}\n#建設求人", "詳しくは https://lin.ee/abcdefg\n#建設求人"]:
        _, errs = generator.check_draft(bad, "募集告知", cfg, "https://lin.ee/x", [])
        assert any("URL" in e for e in errs)


def test_post_job_refuses_body_with_url(cfg):
    ctx = make_ctx(_cfg(cfg))
    ctx.store.append(QUEUE, [{"id": "1", "予定日時": "2026-11-23 12:15", "タイプ": "募集告知",
                              "本文": "募集中\n{line_url}\n#建設求人", "status": "承認"}])
    assert post.run(ctx)["failed"] == 1 and ctx.api.calls == []


def test_post_job_posts_link_free_body(cfg):
    ctx = make_ctx(_cfg(cfg))
    ctx.store.append(QUEUE, [{"id": "1", "予定日時": "2026-11-23 12:15", "タイプ": "募集告知",
                              "本文": "募集中\nプロフィールのリンクからLINEへ\n#建設求人", "status": "承認"}])
    assert post.run(ctx)["posted"] == 1
    assert "http" not in ctx.api.calls[0][1]
