"""M3-A2-C local observation and rollback through pinned AstrBot; no external IO."""

import asyncio
import json

import pytest
from test_astrbot import dialogue_keys, extraction_rows
from test_memory_candidates_astrbot import provider_calls, watch_candidates
from test_memory_fusion_astrbot import fusion_payload, watch_prepare
from test_prepare_safety_astrbot import assert_uncommitted, introduce

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


def durable_rows(plugin, tables=("memories", "memory_revisions", "dialogue")):
    with plugin.store._connect() as conn:
        return {table: set(map(tuple, conn.execute(f"SELECT * FROM {table}"))) for table in tables}


def local_provider(runtime):
    provider = runtime.providers.providers["session-model"]
    provider.extractor = extraction_rows
    provider.responder = lambda call: "本地正常回复。"
    return provider


async def say(runtime, prompt, identifier, **scene):
    event = runtime.event("念晴 " + prompt, message_id=identifier, **scene)
    assert await runtime.dispatch(event) == ["本地正常回复。"]
    return event


def provider_context(provider, prepares):
    context = prepares[-1][-1]
    call = provider.calls[-1]
    assert context.memory_prompt in call["system_prompt"]
    assert [
        {"role": row.role, "content": row.content} for row in call["contexts"]
    ] == context.history
    return context, call


async def test_m3a2c_default_off_opt_in_multiple_turns_and_rollback_keep_durable_state(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    assert runtime.version == "4.29.4"
    plugin = await runtime.load({"data_path": "m3a2c-observe-switch"})
    assert plugin.settings.memory_fusion_enabled is False
    provider = local_provider(runtime)
    source = await say(runtime, "我喜欢喝乌龙茶。我的爱好是木工", "m3a2c-switch-source")
    owner, scope = dialogue_keys(source)
    memories = await plugin.service.memory.list(owner, scope)
    tea = next(row for row in memories if row["key"] == "preference:饮品")
    hobby = next(row for row in memories if row["key"] == "hobby:木工")
    candidates = watch_candidates(plugin, monkeypatch)
    prepares = watch_prepare(plugin, monkeypatch)
    await say(runtime, "我是谁", "m3a2c-switch-default")
    context, call = provider_context(provider, prepares)
    assert context.retrieval["status"] == "legacy" and candidates == []
    assert hobby["id"] not in call["system_prompt"]
    original = durable_rows(plugin)

    plugin.settings.memory_fusion_enabled = True
    assert durable_rows(plugin) == original
    for index, (prompt, memory) in enumerate((("乌龙茶", tea), ("我是谁", hobby))):
        await say(runtime, prompt, f"m3a2c-switch-enabled-{index}")
        context, call = provider_context(provider, prepares)
        assert context.retrieval["status"] == "fused"
        assert any(row["id"] == memory["id"] for row in fusion_payload(context)["facts"])
        assert memory["content"] in call["system_prompt"]
        assert "我喜欢喝乌龙茶" in str(context.history)
        assert len(context.memory_prompt) <= plugin.settings.memory_fusion_max_chars
    assert len(candidates) == 2
    enabled = durable_rows(plugin)
    plugin.settings.memory_fusion_enabled = False
    assert durable_rows(plugin) == enabled
    await say(runtime, "我是谁", "m3a2c-switch-rollback-person")
    context, call = provider_context(provider, prepares)
    assert context.retrieval["status"] == "legacy" and len(candidates) == 2
    assert hobby["id"] not in call["system_prompt"]
    assert "我的爱好是木工" in str(context.history)
    await say(runtime, "乌龙茶", "m3a2c-switch-rollback-fact")
    context, call = provider_context(provider, prepares)
    assert context.retrieval["status"] == "legacy" and len(candidates) == 2
    assert tea["id"] in call["system_prompt"]
    final = durable_rows(plugin)
    assert final["memories"] == original["memories"]
    assert final["memory_revisions"] == original["memory_revisions"]
    assert original["dialogue"] <= final["dialogue"]
    assert len(provider.calls) == len(provider.extraction_calls) == 6
    assert runtime.qq_bot.calls == []


async def test_m3a2c_real_unload_and_reload_read_each_flag_and_never_replay_old_message(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    path = "m3a2c-observe-restart"
    plugin = await runtime.load({"data_path": path, "memory_fusion_enabled": True})
    provider = local_provider(runtime)
    source = await say(runtime, "我的爱好是木工", "m3a2c-restart-source")
    owner, scope = dialogue_keys(source)
    memory = next(
        row for row in await plugin.service.memory.list(owner, scope) if row["kind"] == "person"
    )
    initial = durable_rows(plugin)
    first_run = plugin.service.run_id
    database = plugin.store.path

    # These are the actual unload methods used by this pinned manager's reload;
    # AstrBot 4.29.4 does not expose a public manager.unload method.
    metadata = runtime.star_map[runtime.module_path]
    await runtime.manager._terminate_plugin(metadata)
    await runtime.manager._unbind_plugin(runtime.name, runtime.module_path)
    assert plugin.service.run_id is None
    for enabled in (False, True):
        previous = plugin
        previous_run = first_run if not enabled else plugin.service.run_id
        plugin = await runtime.load({"data_path": path, "memory_fusion_enabled": enabled})
        assert plugin is not previous and previous.service.run_id is None
        assert plugin.settings.memory_fusion_enabled is enabled
        assert plugin.store.path == database and plugin.service.run_id != previous_run
        with plugin.store._connect() as conn:
            assert conn.execute(
                "SELECT stopped_at FROM runs WHERE id=?", (previous_run,)
            ).fetchone()[0]
        persisted = durable_rows(plugin)
        assert persisted["memories"] == initial["memories"]
        assert persisted["memory_revisions"] == initial["memory_revisions"]
        assert initial["dialogue"] <= persisted["dialogue"]
        before = provider_calls(runtime)
        assert await runtime.dispatch(source) == []
        assert provider_calls(runtime) == before
        prepares = watch_prepare(plugin, monkeypatch)
        await say(runtime, "我是谁", f"m3a2c-restart-query-{enabled}")
        context, call = provider_context(provider, prepares)
        assert context.retrieval["status"] == ("fused" if enabled else "legacy")
        assert (memory["id"] in call["system_prompt"]) is enabled
        assert "我的爱好是木工" in str(context.history)
        assert runtime.qq_bot.calls == []
    assert len(provider.calls) == len(provider.extraction_calls) == 3


async def test_m3a2c_correction_shared_fact_and_unshare_respect_people_and_groups(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "m3a2c-observe-boundaries", "memory_fusion_enabled": True}
    )
    provider = local_provider(runtime)
    private = await say(runtime, "我喜欢喝乌龙茶。我家的门禁是734291", "m3a2c-private-source")
    owner, scope = dialogue_keys(private)
    tea = next(
        row
        for row in await plugin.service.memory.list(owner, scope)
        if row["key"] == "preference:饮品"
    )
    await say(runtime, "我的爱好是木工", "m3a2c-other-source", sender="10002", group="20311")
    prepares = watch_prepare(plugin, monkeypatch)
    for group in ("20311", "20312"):
        event = await say(runtime, "我是谁", "m3a2c-private-denied-" + group, group=group)
        assert dialogue_keys(event)[0] == owner and dialogue_keys(event)[1] != scope
        context, call = provider_context(provider, prepares)
        assert all(
            token not in str(call) + str(context.history) for token in ("734291", "乌龙茶", "木工")
        )
    await say(runtime, "我是谁", "m3a2c-other-person", sender="10002", group="20311")
    context, call = provider_context(provider, prepares)
    assert "木工" in call["system_prompt"]
    assert all(token not in str(call) + str(context.history) for token in ("734291", "乌龙茶"))

    assert "已纠正" in str(
        await runtime.dispatch(
            runtime.event(
                f"念晴 记忆 纠正 {tea['id']} 我现在喜欢喝咖啡", message_id="m3a2c-correct"
            )
        )
    )
    await say(runtime, "我喜欢什么饮品", "m3a2c-correct-current")
    context, call = provider_context(provider, prepares)
    assert "咖啡" in call["system_prompt"]
    assert "乌龙茶" not in str(call) + str(context.history)
    assert "已授权" in str(
        await runtime.dispatch(
            runtime.event(f"念晴 记忆 共享 {tea['id']}", message_id="m3a2c-share")
        )
    )
    for group in ("20311", "20312"):
        await say(runtime, "我喜欢什么饮品", "m3a2c-shared-" + group, group=group)
        context, call = provider_context(provider, prepares)
        assert tea["id"] in call["system_prompt"] and "咖啡" in call["system_prompt"]
        assert all(
            token not in str(call) + str(context.history) for token in ("734291", "乌龙茶", "木工")
        )
    await say(runtime, "我喜欢什么饮品", "m3a2c-other-no-shared", sender="10002", group="20311")
    context, call = provider_context(provider, prepares)
    assert all(
        token not in str(call) + str(context.history) for token in ("734291", "乌龙茶", "咖啡")
    )
    assert "已取消" in str(
        await runtime.dispatch(
            runtime.event(f"念晴 记忆 取消共享 {tea['id']}", message_id="m3a2c-unshare")
        )
    )
    for group in ("20311", "20312"):
        await say(runtime, "我喜欢什么饮品", "m3a2c-unshared-" + group, group=group)
        context, call = provider_context(provider, prepares)
        assert tea["id"] not in call["system_prompt"]
        assert all(
            token not in str(call) + str(context.history) for token in ("734291", "乌龙茶", "咖啡")
        )
    assert runtime.qq_bot.calls == []


async def test_m3a2c_source_revocation_during_candidate_await_blocks_upload_and_fresh_retry(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "m3a2c-observe-revoke", "memory_fusion_enabled": True}
    )
    provider, owner, scope, memory = await introduce(runtime, plugin, "m3a2c-revoke-source")
    await say(runtime, "继续聊日常天气", "m3a2c-revoke-ordinary")
    original = plugin.service.memory.candidates
    selected, release = asyncio.Event(), asyncio.Event()

    async def pause(*args, **kwargs):
        report = await original(*args, **kwargs)
        selected.set()
        await release.wait()
        return report

    monkeypatch.setattr(plugin.service.memory, "candidates", pause)
    before = provider_calls(runtime)
    event = runtime.event("念晴 乌龙茶", message_id="m3a2c-revoke-blocked")
    task = asyncio.create_task(runtime.dispatch(event))
    try:
        await asyncio.wait_for(selected.wait(), timeout=10)
        assert await plugin.service.memory.revoke_source(owner, scope, memory["id"])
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
    monkeypatch.setattr(plugin.service.memory, "candidates", original)
    prepares = watch_prepare(plugin, monkeypatch)
    await say(runtime, "乌龙茶", "m3a2c-revoke-fresh-message")
    context, call = provider_context(provider, prepares)
    assert context.memories == []
    assert "我喜欢喝乌龙茶" not in str(call) + str(context.history)
    assert context.history == []  # Source revocation intentionally clears the owner's dialogue.
    assert runtime.qq_bot.calls == []


async def test_m3a2c_failure_and_timeout_empty_facts_keep_history_and_retry_new_message(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "m3a2c-observe-failure", "memory_fusion_enabled": True}
    )
    provider, _, _, memory = await introduce(runtime, plugin, "m3a2c-failure-source")
    prepares = watch_prepare(plugin, monkeypatch)
    original = plugin.service.memory.candidates
    for index, failure in enumerate((RuntimeError, TimeoutError)):

        async def broken(*args, _failure=failure, **kwargs):
            raise _failure("M3A2C-PRIVATE-FAILURE")

        monkeypatch.setattr(plugin.service.memory, "candidates", broken)
        event = await say(runtime, "乌龙茶", f"m3a2c-failure-{index}")
        context, call = provider_context(provider, prepares)
        assert context.retrieval["status"] == "fallback_empty" and context.memories == []
        payload = fusion_payload(context)
        assert payload["facts"] == payload["evidence"] == payload["events"] == []
        assert payload["coverage"] == "unavailable" and payload["truncated"] is True
        assert memory["id"] not in call["system_prompt"]
        assert "乌龙茶" not in context.memory_prompt
        assert "M3A2C-PRIVATE-FAILURE" not in str(call)
        assert "我喜欢喝乌龙茶" in str(context.history)
        assert "本地正常回复。" in str(context.history)
        before = provider_calls(runtime)
        assert await runtime.dispatch(event) == []
        assert provider_calls(runtime) == before
        monkeypatch.setattr(plugin.service.memory, "candidates", original)
        await say(runtime, "乌龙茶", f"m3a2c-retry-new-message-{index}")
        context, call = provider_context(provider, prepares)
        assert context.retrieval["status"] == "fused"
        assert memory["id"] in call["system_prompt"]
    assert len(provider.calls) == len(provider.extraction_calls) == 5
    assert runtime.qq_bot.calls == []


async def test_m3a2c_repeated_capture_prepare_never_accumulates_real_social_effects(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "m3a2c-observe-social", "memory_fusion_enabled": True}
    )
    provider = local_provider(runtime)
    source = runtime.event("念晴 谢谢你", message_id="m3a2c-social-source")
    owner, scope = dialogue_keys(source)
    baseline = await plugin.service.social.relationship(owner, scope)
    assert await runtime.dispatch(source) == ["本地正常回复。"]
    history = await plugin.service.social.history(owner, scope)
    relation = await plugin.service.social.relationship(owner, scope)
    emotion = await plugin.service.social.emotion(owner=owner, scope=scope)
    assert len(history) == 1 and history[0].kind == "friendly"
    assert relation.affection > baseline.affection and relation.familiarity > baseline.familiarity
    assert emotion.emotion == "warmth" and emotion.intensity > 0
    assert emotion.event_ids == [history[0].event_id]
    before = provider_calls(runtime)
    assert await runtime.dispatch(source) == []
    request = json.dumps([scope, "m3a2c-social-inspection"])
    assert await plugin.store.claim(request, scope, owner, plugin.service.run_id)
    prepares = watch_prepare(plugin, monkeypatch)
    tables = ("memories", "memory_revisions", "dialogue", "social_events")
    persisted = durable_rows(plugin, tables)
    for _ in range(3):
        context = await plugin.service.memory.prepare(
            owner, scope, "我是谁", request_event=request, run_id=plugin.service.run_id
        )
        assert context.retrieval["status"] == "fused"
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
    assert len(prepares) == 3 and len(provider.calls) == 1
    assert provider_calls(runtime) == before
    await plugin.store.finish(request, "interrupted", "local_observation_finished")
    assert runtime.qq_bot.calls == []
