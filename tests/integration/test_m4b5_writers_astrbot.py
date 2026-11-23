"""Pinned AstrBot + local Provider/QQ doubles; no real account or paid API."""

import pytest
from test_astrbot import dialogue_keys
from test_prepare_safety_astrbot import introduce

from nianqing.goals import GoalDraft

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


async def test_exact_writer_versions_and_invalid_source_through_real_framework(loaded_plugin):
    runtime = loaded_plugin.runtime
    assert runtime.version == "4.29.4"
    plugin = await runtime.load({"data_path": "m4b5-framework-sources"})
    provider, owner, scope, tea = await introduce(runtime, plugin, "m4b5-tea")
    assert await runtime.dispatch(runtime.event("念晴 我的爱好是木工", message_id="m4b5-hobby"))
    second = next(
        r for r in await plugin.service.memory.list(owner, scope) if r["key"] == "hobby:木工"
    )
    goal = await plugin.service.goals.create(
        owner,
        scope,
        GoalDraft(
            level="short_term",
            title="受信回顾",
            reason="用户陈述",
            criteria="完成回顾",
            evidence_ids=[tea["id"]],
        ),
        tea["source_event"],
    )
    assert await plugin.service.goals.get(goal.id, owner, scope) == goal
    summary = await plugin.service.memory.summarize(owner, scope, [tea["id"], second["id"]])
    assert summary == await plugin.service.memory.summarize(owner, scope, [second["id"], tea["id"]])
    with plugin.store._connect() as c:
        before = c.execute("SELECT count(*) FROM memory_revisions").fetchone()[0]
        c.execute(
            "UPDATE memory_revisions SET status='retracted' WHERE id=(SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?)",
            (tea["id"],),
        )
    assert await plugin.service.goals.get(goal.id, owner, scope) is None
    with pytest.raises(ValueError):
        await plugin.service.memory.summarize(owner, scope, [tea["id"], second["id"]])
    with plugin.store._connect() as c:
        assert c.execute("SELECT count(*) FROM memory_revisions").fetchone()[0] == before
        assert c.execute("SELECT count(*) FROM goals").fetchone()[0] == 1
    assert await runtime.dispatch(runtime.event("念晴 安全问候", message_id="m4b5-followup"))
    assert tea["content"] not in provider.calls[-1]["system_prompt"]
    assert runtime.qq_bot.calls == []


async def test_social_exact_input_does_not_survive_untracked_mutation(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m4b5-framework-social"})
    provider = runtime.providers.providers["session-model"]
    provider.responder = lambda call: "本地正常回复。"
    provider.appraiser = lambda call: dict(
        kind="friendly",
        emotion="warmth",
        intensity=0.4,
        importance=0.3,
        confidence=0.7,
        evidence="谢谢你",
    )
    event = runtime.event("念晴 谢谢你", message_id="m4b5-social")
    assert await runtime.dispatch(event) == ["本地正常回复。"]
    owner, scope = dialogue_keys(event)
    history = await plugin.service.social.history(owner, scope)
    assert len(history) == 1 and history[0].kind == "friendly"
    with plugin.store._connect() as c:
        c.execute("UPDATE memories SET content='未跟踪变更' WHERE id=?", (history[0].memory_id,))
        assert c.execute("SELECT count(*) FROM social_events").fetchone()[0] == 1
    assert await plugin.service.social.history(owner, scope) == []
    assert (await plugin.service.social.relationship(owner, scope)).affection == 50
    assert await runtime.dispatch(event) == []
    with plugin.store._connect() as c:
        assert c.execute("SELECT count(*) FROM social_events").fetchone()[0] == 1
    assert runtime.qq_bot.calls == []
