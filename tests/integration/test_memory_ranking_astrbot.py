"""M3-B through real AstrBot; ranking opt-in, Provider and QQ IO stay local.

The test wrapper enables rank=True only for this isolated fixture. Production
settings and service defaults are untouched, and no real QQ/model is contacted.
"""

import asyncio
import json

import pytest
from test_dialogue_reads_astrbot import assert_no_receipt, reads
from test_evidence_query_astrbot import head
from test_memory_candidates_astrbot import provider_calls
from test_memory_fusion_astrbot import fusion_payload
from test_memory_fusion_observation_astrbot import provider_context, say
from test_memory_relevance_astrbot import gardening_note
from test_prepare_safety_astrbot import assert_uncommitted, fail_source, introduce

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


def observe_ranking(plugin, monkeypatch, *, enabled=True, limit=None):
    """Observe the real ranker and explicitly opt the local chat fixture in."""
    reports, contexts = [], []
    original_ranked = plugin.service.memory.ranked_candidates
    original_prepare = plugin.service.memory.prepare

    async def ranked(*args, **kwargs):
        report = await original_ranked(*args, **kwargs)
        reports.append((args, kwargs, report))
        return report

    async def prepare(*args, **kwargs):
        if enabled:
            kwargs["rank"] = True
        if limit is not None:
            # Service passes its recall limit positionally.
            args = (*args[:3], limit, *args[4:]) if len(args) > 3 else args
            if len(args) <= 3:
                kwargs["limit"] = limit
        context = await original_prepare(*args, **kwargs)
        contexts.append((args, kwargs, context))
        return context

    monkeypatch.setattr(plugin.service.memory, "ranked_candidates", ranked)
    monkeypatch.setattr(plugin.service.memory, "prepare", prepare)
    return reports, contexts


def database_rows(plugin):
    """All persisted tables, including audit/reads/FTS, for a read-only query."""
    with plugin.store._connect() as conn:
        names = [
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            if not row[0].startswith("sqlite_")
        ]
        return {
            name: sorted(
                (tuple(row) for row in conn.execute('SELECT * FROM "' + name + '"')), key=repr
            )
            for name in names
        }


async def test_m3b_real_framework_default_rank_disabled_and_explicit_fusion_false(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    assert runtime.version == "4.29.4"
    plugin = await runtime.load({"data_path": "m3b-framework-default"})
    provider, owner, scope, tea = await introduce(runtime, plugin, "m3b-default-source")
    reports, contexts = observe_ranking(plugin, monkeypatch, enabled=False)
    assert plugin.settings.memory_fusion_enabled is False
    await say(runtime, "乌龙茶", "m3b-default-chat")
    context, call = provider_context(provider, contexts)
    assert context.retrieval["status"] == "legacy"
    assert reports == [] and tea["id"] in call["system_prompt"]
    disabled = await plugin.service.memory.prepare(owner, scope, "乌龙茶", rank=True, fuse=False)
    assert disabled.retrieval["status"] == "legacy"
    assert tea["id"] in disabled.memory_prompt and reports == []
    with plugin.store._connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
    assert runtime.qq_bot.calls == []


async def test_m3b_ranked_memory_reaches_real_provider_with_exact_read_receipt(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "m3b-framework-provider", "memory_fusion_enabled": True, "context_turns": 0}
    )
    provider, owner, scope, tea = await introduce(runtime, plugin, "m3b-provider-source")
    revision = head(plugin, tea["id"])
    reports, contexts = observe_ranking(plugin, monkeypatch)
    event = await say(runtime, "乌龙茶", "m3b-provider-query")
    context, call = provider_context(provider, contexts)
    assert len(reports) == 1 and context.retrieval["status"] == "fused"
    args, kwargs, report = reports[0]
    assert args[:2] == (owner, scope)
    assert kwargs["run_id"] == plugin.service.run_id
    assert kwargs["request_event"] == json.dumps([scope, "m3b-provider-query"])
    assert report["status"] == "available" and report["ranking"]
    assert report["read_only"] is True and report["local_only"] is True
    assert tea["content"] in call["system_prompt"] and call["contexts"] == []
    assert any(
        item["id"] == tea["id"] and item["revision_id"] == revision
        for item in fusion_payload(context)["facts"]
    )
    saved = reads(plugin, event)
    direct = [row for row in saved["dialogue_memory_reads"] if row["role"] == "direct"]
    assert {(row["memory_id"], row["revision_id"]) for row in direct} == {(tea["id"], revision)}
    assert saved["dialogue_history_reads"] == []
    assert tea["content"] not in str(saved)
    assert runtime.qq_bot.calls == []


async def test_m3b_only_selected_candidates_enter_new_reply_read_ledger(loaded_plugin, monkeypatch):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "m3b-framework-selection", "memory_fusion_enabled": True, "context_turns": 0}
    )
    provider, owner, scope, tea = await introduce(runtime, plugin, "m3b-selection-source")
    notes = [
        await gardening_note(plugin, owner, scope, f"m3b-selection-note-{i}", statement)
        for i, statement in enumerate(
            ("我观察乌龙茶需要温水冲泡", "我观察乌龙茶放在紫砂杯中", "我记录乌龙茶的保存方式")
        )
    ]
    reports, contexts = observe_ranking(plugin, monkeypatch, limit=1)
    event = await say(runtime, "乌龙茶", "m3b-selection-query")
    context, call = provider_context(provider, contexts)
    assert context.retrieval["status"] == "fused"
    assert len(reports) == 1
    candidates = {item["memory_id"] for item in reports[0][-1]["items"]}
    assert len(candidates & {tea["id"], *(note["id"] for note in notes)}) >= 2
    selected = {item["id"] for item in context.memories}
    assert len(selected) == 1 and selected <= candidates
    direct = {
        row["memory_id"]
        for row in reads(plugin, event)["dialogue_memory_reads"]
        if row["role"] == "direct"
    }
    assert direct == selected
    assert direct.isdisjoint(candidates - selected)
    assert call["contexts"] == []
    assert len(context.memory_prompt) <= plugin.settings.memory_fusion_max_chars
    assert runtime.qq_bot.calls == []


@pytest.mark.parametrize("change", ["revoke_source", "failed_source"])
async def test_m3b_d2_rechecks_ranked_dependencies_before_real_provider_call(
    loaded_plugin, monkeypatch, change
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "m3b-framework-race-" + change, "memory_fusion_enabled": True}
    )
    _, owner, scope, tea = await introduce(runtime, plugin, "m3b-race-source")
    reports, contexts = observe_ranking(plugin, monkeypatch)
    selected, release = asyncio.Event(), asyncio.Event()
    original = runtime.context.get_current_chat_provider_id

    async def select_provider(origin):
        selected.set()
        await release.wait()
        return await original(origin)

    monkeypatch.setattr(runtime.context, "get_current_chat_provider_id", select_provider)
    before = provider_calls(runtime)
    event = runtime.event("念晴 乌龙茶", message_id="m3b-race-query")
    task = asyncio.create_task(runtime.dispatch(event))
    try:
        await asyncio.wait_for(selected.wait(), timeout=10)
        assert reports and contexts[-1][-1].retrieval["status"] == "fused"
        assert tea["id"] in contexts[-1][-1].memory_prompt
        if change == "revoke_source":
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


async def test_m3b_ranked_group_input_does_not_consume_private_evidence(loaded_plugin, monkeypatch):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "m3b-framework-private", "memory_fusion_enabled": True}
    )
    provider, _, _, tea = await introduce(runtime, plugin, "m3b-private-source")
    reports, contexts = observe_ranking(plugin, monkeypatch)
    event = await say(runtime, "乌龙茶", "m3b-private-query", group="20889")
    context, call = provider_context(provider, contexts)
    assert reports and reports[-1][-1]["items"] == []
    assert context.memories == [] and call["contexts"] == []
    assert tea["content"] not in call["system_prompt"] and tea["id"] not in context.memory_prompt
    assert not any(row["role"] == "direct" for row in reads(plugin, event)["dialogue_memory_reads"])
    assert runtime.qq_bot.calls == []


async def test_m3b_ranker_failure_uses_existing_empty_fallback_with_safe_history(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "m3b-framework-failure", "memory_fusion_enabled": True}
    )
    provider, _, _, tea = await introduce(runtime, plugin, "m3b-failure-source")
    _, contexts = observe_ranking(plugin, monkeypatch)

    async def fail(*args, **kwargs):
        raise RuntimeError("M3B-UNTRUSTED-DETAIL")

    monkeypatch.setattr(plugin.service.memory, "ranked_candidates", fail)
    await say(runtime, "乌龙茶", "m3b-failure-query")
    context, call = provider_context(provider, contexts)
    assert context.retrieval["status"] == "fallback_empty" and context.memories == []
    assert tea["id"] not in call["system_prompt"] and tea["content"] not in call["system_prompt"]
    assert "我喜欢喝乌龙茶" in str(call["contexts"])
    assert "M3B-UNTRUSTED" not in str(call)
    assert runtime.qq_bot.calls == []


async def test_m3b_rank_query_is_read_only_inside_real_framework_store(loaded_plugin, monkeypatch):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m3b-framework-read-only"})
    _, owner, scope, tea = await introduce(runtime, plugin, "m3b-read-only-source")
    identifier = json.dumps([scope, "m3b-read-only-query"])
    assert await plugin.store.claim(identifier, scope, owner, plugin.service.run_id)
    before, calls = database_rows(plugin), provider_calls(runtime)
    report = await plugin.service.memory.ranked_candidates(
        owner, scope, "乌龙茶", request_event=identifier, run_id=plugin.service.run_id
    )
    assert report["status"] == "available"
    assert any(item["memory_id"] == tea["id"] for item in report["items"])
    assert report["ranking"] and report["read_only"] is True
    assert database_rows(plugin) == before
    assert provider_calls(runtime) == calls and runtime.qq_bot.calls == []
