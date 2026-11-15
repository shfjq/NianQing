"""M3-A2-D1 topic precision through pinned AstrBot; Provider/QQ IO stays local."""

import asyncio
import json

import pytest
from test_episode_memory_astrbot import command, start
from test_event_progress_astrbot import watch_progress
from test_evidence_query_astrbot import head
from test_memory_candidates_astrbot import item_for, provider_calls, watch_candidates
from test_memory_fusion_astrbot import fusion_payload, watch_prepare
from test_memory_fusion_observation_astrbot import durable_rows, provider_context, say
from test_prepare_safety_astrbot import assert_uncommitted, fail_source, introduce

from nianqing.memory import MemoryDraft

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


async def gardening_note(plugin, owner, scope, identifier, statement):
    """Seed a few genuine source-backed notes without invoking a model per note."""
    event = json.dumps([scope, identifier])
    assert await plugin.store.claim(event, scope, owner, plugin.service.run_id)
    await plugin.store.finish(event, "generated", "local_precision_fixture")
    context = await plugin.service.memory.prepare(owner, scope, statement, fuse=False)
    await plugin.service.memory.capture_reads(owner, scope, context)
    key = "gardening:" + identifier
    assert await plugin.service.memory.commit_turn(
        owner,
        scope,
        event,
        statement,
        "收到这项园艺记录。",
        [MemoryDraft(key=key, content=statement, evidence=statement)],
        context.epoch,
        context=context,
    )
    return next(row for row in await plugin.service.memory.list(owner, scope) if row["key"] == key)


async def test_m3a2d1_default_and_explicit_false_keep_legacy_without_candidate_calls(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    assert runtime.version == "4.29.4"
    plugin = await runtime.load({"data_path": "m3a2d1-framework-default"})
    assert plugin.settings.memory_fusion_enabled is False
    with plugin.store._connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
    provider, owner, scope, tea = await introduce(runtime, plugin, "m3a2d1-default-source")
    candidates = watch_candidates(plugin, monkeypatch)
    legacy = await plugin.service.memory.prepare(owner, scope, "乌龙茶")
    plugin.settings.memory_fusion_enabled = True
    explicit = await plugin.service.memory.prepare(owner, scope, "乌龙茶", fuse=False)
    assert explicit.retrieval["status"] == legacy.retrieval["status"] == "legacy"
    assert explicit.memory_prompt == legacy.memory_prompt
    assert explicit.memories == legacy.memories and explicit.history == legacy.history
    assert tea["id"] in explicit.memory_prompt
    plugin.settings.memory_fusion_enabled = False
    prepares = watch_prepare(plugin, monkeypatch)
    await say(runtime, "乌龙茶", "m3a2d1-default-recall")
    context, call = provider_context(provider, prepares)
    assert context.retrieval["status"] == "legacy"
    assert tea["id"] in call["system_prompt"]
    assert "我喜欢喝乌龙茶" in str(call["contexts"])
    assert candidates == [] and runtime.qq_bot.calls == []


async def test_m3a2d1_old_tea_question_excludes_generic_gardening_from_system_prompt(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "m3a2d1-framework-correction", "memory_fusion_enabled": True}
    )
    provider, owner, scope, tea = await introduce(runtime, plugin, "m3a2d1-tea-source")
    old_revision = head(plugin, tea["id"])
    await say(runtime, "我现在喜欢喝咖啡", "m3a2d1-coffee-update")
    current_revision = head(plugin, tea["id"])
    assert current_revision != old_revision
    notes = [
        await gardening_note(plugin, owner, scope, f"m3a2d1-garden-{index}", statement)
        for index, statement in enumerate(
            (
                "我记录园艺盆栽的浇水安排",
                "我记录园艺堆肥的温度变化",
                "我记录园艺阳台的日照时段",
            )
        )
    ]
    await say(runtime, "今天午后阳光很好", "m3a2d1-ordinary-continuation")
    candidates = watch_candidates(plugin, monkeypatch)
    prepares = watch_prepare(plugin, monkeypatch)
    await say(
        runtime,
        "以前那条我喜欢喝乌龙茶的记录还有效吗？",
        "m3a2d1-old-tea-question",
    )
    context, call = provider_context(provider, prepares)
    assert len(candidates) == 1 and context.retrieval["status"] == "fused"
    payload = fusion_payload(context)
    assert all(note["id"] not in str(payload) for note in notes)
    assert all(note["content"] not in call["system_prompt"] for note in notes)
    assert old_revision not in str(payload)
    assert "我喜欢喝乌龙茶" not in call["system_prompt"]
    # Valid, source-backed synthetic dialogue remains available under the B1
    # history gate; generic long-term matches still do not enter the system prompt.
    assert "我记录园艺" in str(call["contexts"])
    assert "今天午后阳光很好" in str(call["contexts"])
    assert "本地正常回复。" in str(call["contexts"])
    await say(runtime, "我现在喜欢喝什么饮品？", "m3a2d1-current-slot-question")
    context, call = provider_context(provider, prepares)
    fact = next(item for item in fusion_payload(context)["facts"] if item["id"] == tea["id"])
    assert fact["revision_id"] == current_revision and "咖啡" in fact["content"]
    assert all(note["content"] not in call["system_prompt"] for note in notes)
    assert len(provider.calls) == 5 and len(provider.extraction_calls) == 3
    assert runtime.qq_bot.calls == []


async def test_m3a2d1_concrete_topic_and_short_slot_work_with_pending_conflict_metadata(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "m3a2d1-framework-positive", "memory_fusion_enabled": True}
    )
    provider, _, _, tea = await introduce(runtime, plugin, "m3a2d1-positive-source")
    candidates = watch_candidates(plugin, monkeypatch)
    prepares = watch_prepare(plugin, monkeypatch)
    for index, prompt in enumerate(("乌龙茶", "饮品？")):
        await say(runtime, prompt, f"m3a2d1-positive-recall-{index}")
        context, call = provider_context(provider, prepares)
        assert context.retrieval["status"] == "fused"
        assert any(item["id"] == tea["id"] for item in fusion_payload(context)["facts"])
        assert tea["content"] in call["system_prompt"]
        if prompt == "乌龙茶":
            assert item_for(candidates[-1][-1], tea["id"])["fact_eligible"] is True
        else:
            assert item_for(context.retrieval, tea["id"])["fact_eligible"] is True

    episodes = watch_progress(plugin, monkeypatch)
    first = await start(
        runtime,
        episodes,
        "m3a2d1-exam-start",
        topic="英语考试",
        statement="[2026-11-01] 我准备参加英语考试",
    )
    episode_id = first["episode_id"]
    pending_text = "我可能已经通过英语考试了"
    await command(runtime, f"事件 结果 {episode_id} {pending_text}", "m3a2d1-exam-pending")
    pending = episodes["append_episode"][-1][-1]
    scores = []
    for score in (90, 85):
        await command(
            runtime,
            f"事件 结果 {episode_id} [2026-11-10] 我的考试成绩是{score}分",
            f"m3a2d1-exam-score-{score}",
        )
        scores.append(episodes["append_episode"][-1][-1])
    await say(runtime, "帮我看看事件 " + episode_id, "m3a2d1-exam-recall")
    context, call = provider_context(provider, prepares)
    payload = fusion_payload(context)
    uncertain = next(
        item for item in context.retrieval["items"] if item["memory_id"] == pending["step_id"]
    )
    assert uncertain["pending"] is True and uncertain["snippet"] is None
    for result in scores:
        item = next(
            item for item in context.retrieval["items"] if item["memory_id"] == result["step_id"]
        )
        assert item["conflict"] is True and item["snippet"] is None
        assert result["revision_id"] in str(payload["evidence"])
        assert result["step_id"] not in {fact["id"] for fact in payload["facts"]}
    assert pending_text not in call["system_prompt"]
    assert all(f"我的考试成绩是{score}分" not in call["system_prompt"] for score in (90, 85))
    assert any(event["result_status"] == "conflict" for event in payload["events"])
    assert runtime.qq_bot.calls == []


async def test_m3a2d1_person_route_and_concrete_queries_keep_owner_and_group_boundaries(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "m3a2d1-framework-boundaries", "memory_fusion_enabled": True}
    )
    provider, _, _, tea = await introduce(runtime, plugin, "m3a2d1-private-tea")
    await say(runtime, "我的爱好是木工", "m3a2d1-private-person")
    await say(
        runtime,
        "我的爱好是木工",
        "m3a2d1-other-person",
        sender="10002",
        group="20411",
    )
    candidates = watch_candidates(plugin, monkeypatch)
    prepares = watch_prepare(plugin, monkeypatch)
    await say(runtime, "我是谁", "m3a2d1-person-recall")
    context, call = provider_context(provider, prepares)
    assert "木工" in call["system_prompt"]
    assert any("person" in item["relevance_sources"] for item in candidates[-1][-1]["items"])
    for index, scene in enumerate(({"group": "20411"}, {"group": "20412"}, {"sender": "10002"})):
        await say(runtime, "乌龙茶", f"m3a2d1-isolated-tea-{index}", **scene)
        context, call = provider_context(provider, prepares)
        assert tea["id"] not in call["system_prompt"]
        assert "乌龙茶" not in str(call["contexts"]) + call["system_prompt"]
    await say(runtime, "我是谁", "m3a2d1-other-local-person", sender="10002", group="20411")
    context, call = provider_context(provider, prepares)
    assert "木工" in call["system_prompt"] and "乌龙茶" not in call["system_prompt"]
    await say(runtime, "我是谁", "m3a2d1-other-isolated-person", sender="10002", group="20412")
    context, call = provider_context(provider, prepares)
    assert context.memories == [] and "木工" not in str(call["contexts"]) + call["system_prompt"]
    assert runtime.qq_bot.calls == []


async def test_m3a2d1_repeated_prepare_is_read_only_and_rollback_keeps_memory_and_social(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "m3a2d1-framework-read-only", "memory_fusion_enabled": True}
    )
    provider, owner, scope, tea = await introduce(runtime, plugin, "m3a2d1-read-only-source")
    await say(runtime, "谢谢你", "m3a2d1-social-source")
    history = await plugin.service.social.history(owner, scope)
    relation = await plugin.service.social.relationship(owner, scope)
    emotion = await plugin.service.social.emotion(owner=owner, scope=scope)
    assert any(row.kind == "friendly" for row in history)
    request = json.dumps([scope, "m3a2d1-read-only-inspection"])
    assert await plugin.store.claim(request, scope, owner, plugin.service.run_id)
    candidates = watch_candidates(plugin, monkeypatch)
    prepares = watch_prepare(plugin, monkeypatch)
    tables = ("memories", "memory_revisions", "dialogue", "social_events")
    persisted = durable_rows(plugin, tables)
    before = provider_calls(runtime)
    for _ in range(3):
        context = await plugin.service.memory.prepare(
            owner, scope, "乌龙茶", request_event=request, run_id=plugin.service.run_id
        )
        assert tea["id"] in context.memory_prompt and context.retrieval["status"] == "fused"
        assert durable_rows(plugin, tables) == persisted
        assert (
            await plugin.service.social.relationship(owner, scope)
        ).model_dump() == relation.model_dump()
        assert (
            await plugin.service.social.emotion(now=emotion.updated_at, owner=owner, scope=scope)
        ).model_dump() == emotion.model_dump()
        assert [row.model_dump() for row in await plugin.service.social.history(owner, scope)] == [
            row.model_dump() for row in history
        ]
    assert len(candidates) == len(prepares) == 3 and provider_calls(runtime) == before
    await plugin.store.finish(request, "interrupted", "local_precision_observation_finished")
    plugin.settings.memory_fusion_enabled = False
    assert durable_rows(plugin, tables) == persisted
    await say(runtime, "乌龙茶", "m3a2d1-rollback-recall")
    context, call = provider_context(provider, prepares)
    assert context.retrieval["status"] == "legacy" and len(candidates) == 3
    assert tea["id"] in call["system_prompt"] and "谢谢你" in str(call["contexts"])
    after = durable_rows(plugin, tables)
    assert after["memories"] == persisted["memories"]
    assert after["memory_revisions"] == persisted["memory_revisions"]
    assert persisted["social_events"] <= after["social_events"]
    assert persisted["dialogue"] <= after["dialogue"]
    assert runtime.qq_bot.calls == []


async def test_m3a2d1_provider_wait_rechecks_revocation_source_and_exact_head(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    for invalidated in ("revoke_source", "failed_source", "superseded_head"):
        plugin = await runtime.load(
            {
                "data_path": "m3a2d1-framework-wait-" + invalidated,
                "memory_fusion_enabled": True,
            }
        )
        _, owner, scope, tea = await introduce(runtime, plugin, "m3a2d1-wait-source")
        with monkeypatch.context() as patch:
            prepares = watch_prepare(plugin, patch)
            selected, release = asyncio.Event(), asyncio.Event()
            original = runtime.context.get_current_chat_provider_id

            async def select_provider(
                origin, _selected=selected, _release=release, _original=original
            ):
                _selected.set()
                await _release.wait()
                return await _original(origin)

            patch.setattr(runtime.context, "get_current_chat_provider_id", select_provider)
            before = provider_calls(runtime)
            event = runtime.event("念晴 乌龙茶", message_id="m3a2d1-wait-query")
            with plugin.store._connect() as conn:
                epoch = plugin.service.memory._epoch(conn, owner)
            task = asyncio.create_task(runtime.dispatch(event))
            try:
                await asyncio.wait_for(selected.wait(), timeout=10)
                context = prepares[-1][-1]
                fact = next(
                    item for item in fusion_payload(context)["facts"] if item["id"] == tea["id"]
                )
                assert fact["revision_id"] == head(plugin, tea["id"])
                assert fact["source_event"] == tea["source_event"]
                if invalidated == "revoke_source":
                    assert await plugin.service.memory.revoke_source(owner, scope, tea["id"])
                elif invalidated == "failed_source":
                    fail_source(plugin, tea)
                else:
                    with plugin.store._connect() as conn:
                        changed = conn.execute(
                            "UPDATE memory_revisions SET status='superseded' WHERE id=?",
                            (fact["revision_id"],),
                        )
                        assert changed.rowcount == 1
                if invalidated != "revoke_source":
                    with plugin.store._connect() as conn:
                        assert plugin.service.memory._epoch(conn, owner) == epoch
                release.set()
                response = await asyncio.wait_for(task, timeout=10)
            finally:
                release.set()
                if not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
            assert response and "本地正常回复。" not in str(response)
            assert provider_calls(runtime) == before
            assert_uncommitted(plugin, event)
            assert await runtime.dispatch(event) == []
            assert provider_calls(runtime) == before
    assert runtime.qq_bot.calls == []
