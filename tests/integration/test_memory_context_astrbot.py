"""M3-C actual pinned AstrBot, local Provider/QQ stand-ins; explicit opt-in only."""

import asyncio
import json

import pytest
from test_dialogue_reads_astrbot import assert_no_receipt, reads
from test_memory_candidates_astrbot import provider_calls
from test_memory_fusion_observation_astrbot import provider_context, say
from test_prepare_safety_astrbot import assert_uncommitted, fail_source, introduce

from nianqing.context_codec import decode
from nianqing.memory_context import HEADER

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


def enable_context(plugin, monkeypatch, *, rank=False):
    original, contexts = plugin.service.memory.prepare, []

    async def prepare(*args, **kwargs):
        context = await original(*args, **kwargs, compact=True, rank=rank)
        contexts.append((args, kwargs, context))
        return context

    monkeypatch.setattr(plugin.service.memory, "prepare", prepare)
    return contexts


async def test_m3c_default_path_does_not_enable_compilation(loaded_plugin, monkeypatch):
    import nianqing.memory_context as compiler

    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m3c-default"})
    provider, _, _, tea = await introduce(runtime, plugin, "m3c-default-source")

    def forbidden(*args, **kwargs):
        pytest.fail("Production context compilation was enabled")

    monkeypatch.setattr(compiler, "assemble", forbidden)
    await say(runtime, "乌龙茶", "m3c-default-query")
    assert provider.calls and plugin.settings.memory_fusion_enabled is False
    assert runtime.qq_bot.calls == []
    assert tea["content"] in provider.calls[-1]["system_prompt"]


@pytest.mark.parametrize("rank", [False, True])
async def test_m3c_exact_context_and_metadata_receipt_reach_real_framework(
    loaded_plugin, monkeypatch, rank
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {
            "data_path": "m3c-provider-" + str(rank),
            "memory_fusion_enabled": True,
            "context_turns": 0,
        }
    )
    provider, _, _, tea = await introduce(runtime, plugin, "m3c-provider-source")
    contexts = enable_context(plugin, monkeypatch, rank=rank)
    event = await say(runtime, "乌龙茶", "m3c-provider-query")
    context, call = provider_context(provider, contexts)
    assert runtime.version == "4.29.4"
    assert context.retrieval["assembly"] == "m3c_v1"
    data = decode(json.loads(context.memory_prompt[len(HEADER) :]))
    assert tea["content"] in str(data)
    assert context.memory_prompt in call["system_prompt"]
    assert len(context.memory_prompt) <= plugin.settings.memory_fusion_max_chars
    saved = reads(plugin, event)
    actual = {
        (r["memory_id"], r["revision_id"])
        for r in saved["dialogue_memory_reads"]
        if r["role"] != "inherited"
    }
    assert actual == {(r["memory_id"], r["revision_id"]) for r in data["sources"]}
    receipt = saved["dialogue_read_receipts"][0]
    assert receipt["status"] == "recorded"
    assert "context_v1" in receipt["coverage"]
    assert tea["content"] not in receipt["coverage"]
    assert runtime.qq_bot.calls == []


async def test_m3c_group_does_not_receive_private_compressed_fact(loaded_plugin, monkeypatch):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m3c-group", "memory_fusion_enabled": True})
    provider, _, _, tea = await introduce(runtime, plugin, "m3c-group-source")
    contexts = enable_context(plugin, monkeypatch)
    event = await say(runtime, "乌龙茶", "m3c-group-query", group="20889")
    context, call = provider_context(provider, contexts)
    assert tea["content"] not in call["system_prompt"] and tea["id"] not in context.memory_prompt
    assert all(r["memory_id"] != tea["id"] for r in reads(plugin, event)["dialogue_memory_reads"])
    assert runtime.qq_bot.calls == []


@pytest.mark.parametrize("change", ["source", "delete"])
async def test_m3c_revoke_during_provider_resolution_aborts_before_model(
    loaded_plugin, monkeypatch, change
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m3c-race-" + change, "memory_fusion_enabled": True})
    _, owner, scope, tea = await introduce(runtime, plugin, "m3c-race-source")
    contexts = enable_context(plugin, monkeypatch)
    selected, release = asyncio.Event(), asyncio.Event()
    original = runtime.context.get_current_chat_provider_id

    async def choose(origin):
        selected.set()
        await release.wait()
        return await original(origin)

    monkeypatch.setattr(runtime.context, "get_current_chat_provider_id", choose)
    before = provider_calls(runtime)
    event = runtime.event("念晴 乌龙茶", message_id="m3c-race-query")
    task = asyncio.create_task(runtime.dispatch(event))
    try:
        await asyncio.wait_for(selected.wait(), 10)
        assert contexts[-1][-1].retrieval["assembly"] == "m3c_v1"
        if change == "delete":
            assert await plugin.service.memory.delete(owner, scope, tea["id"])
        else:
            fail_source(plugin, tea)
        release.set()
        await asyncio.wait_for(task, 10)
    finally:
        release.set()
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    assert provider_calls(runtime) == before
    assert_uncommitted(plugin, event)
    assert_no_receipt(plugin, event)
    assert runtime.qq_bot.calls == []


async def test_m3c_revocation_after_model_prevents_reply_commit(loaded_plugin, monkeypatch):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m3c-after", "memory_fusion_enabled": True})
    provider, _, _, tea = await introduce(runtime, plugin, "m3c-after-source")
    enable_context(plugin, monkeypatch)
    original = provider.text_chat

    async def respond(*args, **kwargs):
        result = await original(*args, **kwargs)
        fail_source(plugin, tea)
        return result

    monkeypatch.setattr(provider, "text_chat", respond)
    event = runtime.event("念晴 乌龙茶", message_id="m3c-after-query")
    response = await runtime.dispatch(event)
    assert "已撤回" in str(response)
    assert_uncommitted(plugin, event)
    assert_no_receipt(plugin, event)
    assert runtime.qq_bot.calls == []


async def test_m3c_rank_failure_remains_safe_inside_real_framework(loaded_plugin, monkeypatch):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m3c-failure", "memory_fusion_enabled": True})
    provider, _, _, tea = await introduce(runtime, plugin, "m3c-failure-source")
    contexts = enable_context(plugin, monkeypatch, rank=True)

    async def fail(*args, **kwargs):
        raise RuntimeError("synthetic untrusted error")

    monkeypatch.setattr(plugin.service.memory, "ranked_candidates", fail)
    await say(runtime, "乌龙茶", "m3c-failure-query")
    context, call = provider_context(provider, contexts)
    assert context.retrieval["status"] == "fallback_empty"
    assert tea["content"] not in call["system_prompt"]
    assert "synthetic untrusted error" not in str(call)
    assert runtime.qq_bot.calls == []


@pytest.mark.parametrize("rank", [False, True])
async def test_m3c_compressed_reference_reply_cannot_bypass_d2_history_gate(
    loaded_plugin, monkeypatch, rank
):
    from test_history_validation_astrbot import QUOTE, dialogue, quote_reply

    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "m3c-reference-" + str(rank), "memory_fusion_enabled": True}
    )
    provider, _, _, tea = await introduce(runtime, plugin, "m3c-reference-source")
    contexts = enable_context(plugin, monkeypatch, rank=rank)
    reply = await quote_reply(runtime, provider, "m3c-reference-reply")
    assert dialogue(plugin, reply)["response"] == QUOTE
    await say(runtime, "继续聊聊", "m3c-reference-before")
    _, before = provider_context(provider, contexts)
    assert QUOTE in str(before["contexts"])
    fail_source(plugin, tea)
    await say(runtime, "继续聊聊", "m3c-reference-after")
    _, after = provider_context(provider, contexts)
    assert QUOTE not in str(after["contexts"])
    assert dialogue(plugin, reply)["response"] == QUOTE
    assert runtime.qq_bot.calls == []
