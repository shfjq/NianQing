"""D2-A read receipts through real AstrBot; model and QQ IO remain local doubles."""

import asyncio
import json

import pytest
from test_astrbot import dialogue_keys
from test_evidence_query_astrbot import head
from test_memory_candidates_astrbot import provider_calls, watch_candidates
from test_memory_fusion_astrbot import watch_prepare
from test_memory_fusion_observation_astrbot import provider_context, say
from test_prepare_safety_astrbot import assert_uncommitted, fail_source, introduce

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


TABLES = ("dialogue_read_receipts", "dialogue_memory_reads", "dialogue_history_reads")


def event_key(event):
    _, scope = dialogue_keys(event)
    return json.dumps([scope, str(event.message_obj.message_id)])


def reads(plugin, event):
    identifier = event if isinstance(event, str) else event_key(event)
    with plugin.store._connect() as conn:
        return {
            table: [
                dict(row)
                for row in conn.execute(f"SELECT * FROM {table} WHERE event_id=?", (identifier,))
            ]
            for table in TABLES
        }


def assert_no_receipt(plugin, event):
    assert all(not rows for rows in reads(plugin, event).values())


@pytest.mark.parametrize("enabled", [False, True])
async def test_d2a_actual_astrbot_prompt_records_selected_exact_revision_and_duplicate_once(
    loaded_plugin, monkeypatch, enabled
):
    runtime = loaded_plugin.runtime
    assert runtime.version == "4.29.4"
    plugin = await runtime.load(
        {"data_path": f"d2a-framework-selected-{enabled}", "memory_fusion_enabled": enabled}
    )
    provider, owner, scope, tea = await introduce(runtime, plugin, "d2a-selected-source")
    revision = head(plugin, tea["id"])
    candidates = watch_candidates(plugin, monkeypatch)
    prepares = watch_prepare(plugin, monkeypatch)
    event = await say(runtime, "乌龙茶", "d2a-selected-query")
    context, call = provider_context(provider, prepares)
    assert context.retrieval["status"] == ("fused" if enabled else "legacy")
    assert tea["id"] in call["system_prompt"] and tea["content"] in call["system_prompt"]
    if not enabled:
        assert candidates == [] and plugin.settings.memory_fusion_enabled is False
    saved = reads(plugin, event)
    (receipt,) = saved["dialogue_read_receipts"]
    assert (receipt["owner"], receipt["scope"]) == (owner, scope)
    # B1 certifies the actual new auxiliary inputs; old partial receipts are
    # never retroactively promoted.
    assert receipt["status"] == "recorded"
    assert any(
        isinstance(item, dict) and "auxiliary_v1" in item
        for item in json.loads(receipt["coverage"])
    )
    selected = [row for row in saved["dialogue_memory_reads"] if row["role"] == "direct"]
    assert len(selected) == 1
    assert (selected[0]["memory_id"], selected[0]["revision_id"], selected[0]["source_event"]) == (
        tea["id"],
        revision,
        tea["source_event"],
    )
    assert tea["content"] not in str(saved)
    before = provider_calls(runtime)
    assert await runtime.dispatch(event) == []
    assert reads(plugin, event) == saved and provider_calls(runtime) == before
    assert runtime.qq_bot.calls == []


async def test_d2a_history_inherits_known_prior_prompt_dependencies_without_new_facts(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "d2a-framework-inherited"})
    provider, _, _, tea = await introduce(runtime, plugin, "d2a-inherited-source")
    revision = head(plugin, tea["id"])
    first = await say(runtime, "乌龙茶", "d2a-inherited-first")
    first_reads = reads(plugin, first)
    prepares = watch_prepare(plugin, monkeypatch)
    second = await say(runtime, "量子纠缠", "d2a-inherited-second")
    context, call = provider_context(provider, prepares)
    assert context.memories == [] and tea["content"] not in call["system_prompt"]
    assert "本地正常回复。" in str(call["contexts"])
    saved = reads(plugin, second)
    assert all(row["role"] != "direct" for row in saved["dialogue_memory_reads"])
    inherited = [
        row
        for row in saved["dialogue_memory_reads"]
        if row["role"] == "inherited" and row["via_event"] == event_key(first)
    ]
    assert any(
        row["memory_id"] == tea["id"] and row["revision_id"] == revision for row in inherited
    )
    assert any(
        row["history_event_id"] == event_key(first) for row in saved["dialogue_history_reads"]
    )
    assert saved["dialogue_read_receipts"][0]["status"] == "recorded"
    assert reads(plugin, first) == first_reads
    with plugin.store._connect() as conn:
        assert (
            conn.execute(
                "SELECT 1 FROM memories WHERE source_event=?", (event_key(second),)
            ).fetchone()
            is None
        )
    assert runtime.qq_bot.calls == []


async def test_d2a_no_match_and_other_scenes_do_not_register_private_candidates(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "d2a-framework-boundaries", "memory_fusion_enabled": True}
    )
    provider, _, _, tea = await introduce(runtime, plugin, "d2a-boundaries-source")
    prepares = watch_prepare(plugin, monkeypatch)
    for index, scene in enumerate(({}, {"group": "20881"}, {"sender": "10002"})):
        event = await say(runtime, "量子纠缠", f"d2a-boundaries-query-{index}", **scene)
        context, call = provider_context(provider, prepares)
        assert context.memories == [] and tea["content"] not in call["system_prompt"]
        saved = reads(plugin, event)
        assert not any(row["role"] == "direct" for row in saved["dialogue_memory_reads"])
        if scene:
            assert tea["id"] not in str(saved)
            assert saved["dialogue_history_reads"] == []
            assert tea["content"] not in str(call["contexts"])
        assert saved["dialogue_read_receipts"][0]["owner"] == dialogue_keys(event)[0]
        assert saved["dialogue_read_receipts"][0]["scope"] == dialogue_keys(event)[1]
    assert runtime.qq_bot.calls == []


async def test_d2a_failed_provider_has_no_successful_read_receipt(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "d2a-framework-model-failure"})
    provider, _, _, _ = await introduce(runtime, plugin, "d2a-model-failure-source")
    provider.failure = RuntimeError("local synthetic failure")
    event = runtime.event("念晴 乌龙茶", message_id="d2a-model-failure-query")
    response = await runtime.dispatch(event)
    assert response and "本地正常回复。" not in str(response)
    assert_uncommitted(plugin, event, status="failed")
    assert_no_receipt(plugin, event)
    assert runtime.qq_bot.calls == []


@pytest.mark.parametrize("change", ["revoke", "failed_source"])
async def test_d2a_provider_selection_wait_cannot_commit_receipt_after_source_change(
    loaded_plugin, monkeypatch, change
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "d2a-framework-wait-" + change, "memory_fusion_enabled": True}
    )
    _, owner, scope, tea = await introduce(runtime, plugin, "d2a-wait-source")
    selected, release = asyncio.Event(), asyncio.Event()
    original = runtime.context.get_current_chat_provider_id

    async def select_provider(origin):
        selected.set()
        await release.wait()
        return await original(origin)

    monkeypatch.setattr(runtime.context, "get_current_chat_provider_id", select_provider)
    before = provider_calls(runtime)
    event = runtime.event("念晴 乌龙茶", message_id="d2a-wait-query")
    task = asyncio.create_task(runtime.dispatch(event))
    try:
        await asyncio.wait_for(selected.wait(), timeout=10)
        if change == "revoke":
            assert await plugin.service.memory.revoke_source(owner, scope, tea["id"])
        else:
            fail_source(plugin, tea)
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
    assert_no_receipt(plugin, event)
    assert runtime.qq_bot.calls == []


async def test_d2a_zero_retained_turns_still_registers_new_successful_reply(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "d2a-framework-zero-turns", "context_turns": 0})
    _, _, _, tea = await introduce(runtime, plugin, "d2a-zero-source")
    event = await say(runtime, "乌龙茶", "d2a-zero-query")
    saved = reads(plugin, event)
    assert len(saved["dialogue_read_receipts"]) == 1
    assert any(
        row["memory_id"] == tea["id"] and row["role"] == "direct"
        for row in saved["dialogue_memory_reads"]
    )
    assert saved["dialogue_history_reads"] == []
    with plugin.store._connect() as conn:
        assert (
            conn.execute("SELECT 1 FROM dialogue WHERE event_id=?", (event_key(event),)).fetchone()
            is None
        )
    assert runtime.qq_bot.calls == []
