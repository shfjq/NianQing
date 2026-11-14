"""M3-A2-A legacy recall guards through the pinned, installed AstrBot framework."""

import asyncio
import json

import pytest
from test_astrbot import dialogue_keys, extraction_rows
from test_memory_candidates_astrbot import provider_calls, watch_candidates

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


async def introduce(runtime, plugin, identifier):
    provider = runtime.providers.providers["session-model"]
    provider.extractor = extraction_rows
    provider.responder = lambda call: "本地正常回复。"
    event = runtime.event("念晴 我喜欢喝乌龙茶", message_id=identifier)
    assert await runtime.dispatch(event) == ["本地正常回复。"]
    owner, scope = dialogue_keys(event)
    memory = next(
        row
        for row in await plugin.service.memory.list(owner, scope)
        if row["key"] == "preference:饮品"
    )
    return provider, owner, scope, memory


def fail_source(plugin, memory):
    """Simulate a failed source without advancing the owner's privacy epoch."""
    with plugin.store._connect() as conn:
        conn.execute("UPDATE events SET status='failed' WHERE id=?", (memory["source_event"],))


def assert_uncommitted(plugin, event, *, status="interrupted"):
    owner, scope = dialogue_keys(event)
    event_id = json.dumps([scope, str(event.message_obj.message_id)])
    with plugin.store._connect() as conn:
        assert (
            conn.execute("SELECT status FROM events WHERE id=?", (event_id,)).fetchone()[0]
            == status
        )
        assert (
            conn.execute("SELECT 1 FROM dialogue WHERE event_id=?", (event_id,)).fetchone() is None
        )
        assert (
            conn.execute(
                "SELECT 1 FROM memory_turn_receipts WHERE event_id=?", (event_id,)
            ).fetchone()
            is None
        )
        assert (
            conn.execute(
                "SELECT 1 FROM memories WHERE owner=? AND source_event=?", (owner, event_id)
            ).fetchone()
            is None
        )


async def test_m3a2a_valid_legacy_memory_and_shared_scope_reach_real_provider(loaded_plugin):
    runtime = loaded_plugin.runtime
    assert runtime.version == "4.29.4"
    plugin = await runtime.load({"data_path": "m3a2a-framework-valid"})
    provider, _, _, memory = await introduce(runtime, plugin, "m3a2a-valid-source")
    await runtime.dispatch(runtime.event("念晴 乌龙茶", message_id="m3a2a-valid-recall"))
    call = provider.calls[-1]
    assert memory["id"] in call["system_prompt"] and "我喜欢喝乌龙茶" in call["system_prompt"]
    assert "我喜欢喝乌龙茶" in str(call["contexts"])

    await runtime.dispatch(
        runtime.event(f"念晴 记忆 共享 {memory['id']}", message_id="m3a2a-valid-share")
    )
    await runtime.dispatch(
        runtime.event("念晴 乌龙茶", group="20001", message_id="m3a2a-valid-shared-recall")
    )
    shared = provider.calls[-1]
    assert memory["id"] in shared["system_prompt"] and "我喜欢喝乌龙茶" in shared["system_prompt"]
    assert shared["contexts"] == []
    assert runtime.qq_bot.calls == []


@pytest.mark.parametrize("invalidated", ["failed_source", "superseded_head"])
async def test_m3a2a_invalid_source_or_head_is_excluded_from_legacy_recall(
    loaded_plugin, invalidated
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m3a2a-framework-invalid-" + invalidated})
    provider, _, _, memory = await introduce(runtime, plugin, "m3a2a-invalid-source")
    if invalidated == "failed_source":
        fail_source(plugin, memory)
    else:
        with plugin.store._connect() as conn:
            conn.execute(
                """UPDATE memory_revisions SET status='superseded'
                WHERE id=(SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?)""",
                (memory["id"],),
            )
    response = await runtime.dispatch(
        runtime.event("念晴 乌龙茶", message_id="m3a2a-invalid-recall")
    )
    assert response == ["本地正常回复。"]
    assert memory["id"] not in provider.calls[-1]["system_prompt"]
    assert "我喜欢喝乌龙茶" not in provider.calls[-1]["system_prompt"]
    if invalidated == "failed_source":
        assert "我喜欢喝乌龙茶" not in str(provider.calls[-1]["contexts"])


async def test_m3a2a_unmatched_query_has_no_recent_fill_and_preserves_normal_history(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m3a2a-framework-no-fill"})
    provider, _, _, memory = await introduce(runtime, plugin, "m3a2a-no-fill-source")
    await runtime.dispatch(runtime.event("念晴 量子纠缠", message_id="m3a2a-no-fill-query"))
    call = provider.calls[-1]
    assert memory["id"] not in call["system_prompt"]
    assert "我喜欢喝乌龙茶" not in call["system_prompt"]
    assert "我喜欢喝乌龙茶" in str(call["contexts"])
    assert "本地正常回复。" in str(call["contexts"])


@pytest.mark.parametrize("invalidated", ["revoke_source", "failed_source"])
async def test_m3a2a_provider_selection_await_rechecks_before_real_llm_call(
    loaded_plugin, monkeypatch, invalidated
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m3a2a-framework-before-" + invalidated})
    provider, owner, scope, memory = await introduce(runtime, plugin, "m3a2a-before-source")
    selected, release = asyncio.Event(), asyncio.Event()
    original = runtime.context.get_current_chat_provider_id

    async def select_provider(origin):
        selected.set()
        await release.wait()
        return await original(origin)

    monkeypatch.setattr(runtime.context, "get_current_chat_provider_id", select_provider)
    before = provider_calls(runtime)
    event = runtime.event("念晴 乌龙茶", message_id="m3a2a-before-query")
    task = asyncio.create_task(runtime.dispatch(event))
    try:
        await asyncio.wait_for(selected.wait(), timeout=10)
        if invalidated == "revoke_source":
            assert await plugin.service.memory.revoke_source(owner, scope, memory["id"])
        else:
            fail_source(plugin, memory)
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
    assert len(provider.calls) == 1


async def test_m3a2a_model_await_invalidation_skips_extraction_and_commit(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m3a2a-framework-after-model"})
    provider, owner, _, memory = await introduce(runtime, plugin, "m3a2a-after-source")
    returned, release = asyncio.Event(), asyncio.Event()
    original = runtime.context.llm_generate

    async def generate(**kwargs):
        response = await original(**kwargs)
        returned.set()
        await release.wait()
        return response

    monkeypatch.setattr(runtime.context, "llm_generate", generate)
    before = provider_calls(runtime)
    with plugin.store._connect() as conn:
        epoch = plugin.service.memory._epoch(conn, owner)
    event = runtime.event("念晴 乌龙茶", message_id="m3a2a-after-query")
    task = asyncio.create_task(runtime.dispatch(event))
    try:
        await asyncio.wait_for(returned.wait(), timeout=10)
        fail_source(plugin, memory)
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
    after = provider_calls(runtime)
    assert after["session-model"]["calls"] == before["session-model"]["calls"] + 1
    after["session-model"]["calls"] -= 1
    assert after == before
    assert_uncommitted(plugin, event)


async def test_m3a2a_candidate_command_remains_independent_of_legacy_prepare(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m3a2a-framework-candidates"})
    _, _, _, memory = await introduce(runtime, plugin, "m3a2a-candidate-source")
    captured = watch_candidates(plugin, monkeypatch)

    async def forbidden_prepare(*args, **kwargs):
        raise AssertionError("Candidate inspection must not enter legacy automatic recall")

    monkeypatch.setattr(plugin.service.memory, "prepare", forbidden_prepare)
    before = provider_calls(runtime)
    response = await runtime.dispatch(
        runtime.event("念晴 记忆 检索 乌龙茶", message_id="m3a2a-candidate-query")
    )
    assert len(captured) == 1, response
    report = captured[0][-1]
    assert report["status"] == "available"
    item = next(item for item in report["items"] if item["memory_id"] == memory["id"])
    assert item["status"] == "current_fact" and item["fact_eligible"] is True
    assert item["role"] == "background" and item["eligible"] is False
    assert memory["id"] in str(response)
    assert provider_calls(runtime) == before and runtime.qq_bot.calls == []
