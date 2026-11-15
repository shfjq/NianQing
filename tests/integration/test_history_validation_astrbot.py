"""D2-B1 history admission through pinned AstrBot with local Provider/QQ doubles."""

import asyncio
import json

import pytest
from test_astrbot import dialogue_keys
from test_dialogue_reads_astrbot import assert_no_receipt, event_key, reads
from test_evidence_query_astrbot import head
from test_memory_candidates_astrbot import provider_calls
from test_memory_fusion_astrbot import watch_prepare
from test_memory_fusion_observation_astrbot import provider_context, say
from test_prepare_safety_astrbot import assert_uncommitted, fail_source, introduce

from nianqing.storage import utc_now

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]

QUOTE = "你喜欢喝乌龙茶。"


def dialogue(plugin, event):
    with plugin.store._connect() as conn:
        row = conn.execute(
            "SELECT * FROM dialogue WHERE event_id=?", (event_key(event),)
        ).fetchone()
        return dict(row) if row else None


async def quote_reply(runtime, provider, identifier):
    provider.responder = lambda call: QUOTE
    event = runtime.event("念晴 请再说一遍我的饮品偏好", message_id=identifier)
    assert await runtime.dispatch(event) == [QUOTE]
    provider.responder = lambda call: "本地正常回复。"
    return event


@pytest.mark.parametrize("enabled", [False, True])
async def test_b1_source_failure_blocks_reference_only_reply_without_erasing_history(
    loaded_plugin, monkeypatch, enabled
):
    runtime = loaded_plugin.runtime
    assert runtime.version == "4.29.4"
    plugin = await runtime.load(
        {"data_path": f"b1-framework-no-new-memory-{enabled}", "memory_fusion_enabled": enabled}
    )
    provider, owner, scope, tea = await introduce(runtime, plugin, "b1-reference-a")
    prepares = watch_prepare(plugin, monkeypatch)
    second = await quote_reply(runtime, provider, "b1-reference-b")
    saved = dialogue(plugin, second)
    assert saved and saved["response"] == QUOTE
    with plugin.store._connect() as conn:
        for table, field in (
            ("memories", "source_event"),
            ("memory_revisions", "source_event"),
            ("memory_write_receipts", "event_id"),
        ):
            assert (
                conn.execute(
                    f"SELECT count(*) FROM {table} WHERE {field}=?", (event_key(second),)
                ).fetchone()[0]
                == 0
            )
        epoch = plugin.service.memory._epoch(conn, owner)
    assert any(
        row["memory_id"] == tea["id"] for row in reads(plugin, second)["dialogue_memory_reads"]
    )

    await say(runtime, "量子纠缠", "b1-reference-positive")
    before, call = provider_context(provider, prepares)
    assert QUOTE in str(call["contexts"]), "A valid reference must genuinely reach AstrBot history"
    assert before.retrieval["status"] == ("fused" if enabled else "legacy")
    # A fused service context is bound to its processing event and becomes
    # unusable when that event finishes. Use a read-only legacy probe to test
    # source/closure invalidation independently of that normal request expiry.
    safety_before = await plugin.service.memory.prepare(owner, scope, "量子纠缠", fuse=False)
    assert await plugin.service.memory.context_valid(owner, scope, safety_before)
    fail_source(plugin, tea)  # Intentionally bypass the owner-epoch invalidation API.
    with plugin.store._connect() as conn:
        assert plugin.service.memory._epoch(conn, owner) == epoch
    await say(runtime, "量子猫今天会瞬移吗", "b1-reference-after-invalidation")
    after, call = provider_context(provider, prepares)
    assert tea["content"] not in call["system_prompt"]
    assert QUOTE not in str(call["contexts"])
    assert tea["content"] not in str(after.history)
    assert dialogue(plugin, second) == saved
    safety_after = await plugin.service.memory.prepare(owner, scope, "量子纠缠", fuse=False)
    assert await plugin.service.memory.context_valid(owner, scope, safety_after)
    assert not await plugin.service.memory.context_valid(owner, scope, safety_before)
    assert runtime.qq_bot.calls == []


@pytest.mark.parametrize("change", ["failed_source", "superseded_version"])
async def test_b1_history_only_model_wait_rechecks_closure_before_commit(
    loaded_plugin, monkeypatch, change
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "b1-framework-model-wait-" + change})
    provider, _, _, tea = await introduce(runtime, plugin, "b1-wait-a")
    prior = await quote_reply(runtime, provider, "b1-wait-b")
    original_row = dialogue(plugin, prior)
    revision = head(plugin, tea["id"])
    returned, release = asyncio.Event(), asyncio.Event()
    original = runtime.context.llm_generate

    async def generate(**kwargs):
        assert QUOTE in str(kwargs["contexts"])
        assert tea["id"] not in kwargs["system_prompt"]
        response = await original(**kwargs)
        returned.set()
        await release.wait()
        return response

    monkeypatch.setattr(runtime.context, "llm_generate", generate)
    event = runtime.event("念晴 量子纠缠", message_id="b1-model-wait-c")
    task = asyncio.create_task(runtime.dispatch(event))
    before = provider_calls(runtime)
    try:
        await asyncio.wait_for(returned.wait(), timeout=10)
        if change == "failed_source":
            fail_source(plugin, tea)
        else:
            with plugin.store._connect() as conn:
                conn.execute(
                    "UPDATE memory_revisions SET status='superseded' WHERE id=?", (revision,)
                )
        release.set()
        response = await asyncio.wait_for(task, timeout=10)
    finally:
        release.set()
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    assert response and "本次结果已撤回" in str(response)
    assert_uncommitted(plugin, event)
    assert_no_receipt(plugin, event)
    assert dialogue(plugin, prior) == original_row
    after = provider_calls(runtime)
    assert after["session-model"]["calls"] == before["session-model"]["calls"] + 1
    after["session-model"]["calls"] -= 1
    assert after == before
    assert await runtime.dispatch(event) == []
    assert runtime.qq_bot.calls == []


@pytest.mark.parametrize("ledger_status", ["missing", "legacy_unknown", "partial"])
async def test_b1_unknown_legacy_or_untracked_partial_history_is_filtered_not_deleted(
    loaded_plugin, monkeypatch, ledger_status
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "b1-framework-unknown-" + ledger_status})
    provider, owner, scope, _ = await introduce(runtime, plugin, "b1-unknown-source")
    legacy_id = json.dumps([scope, "b1-unverifiable-turn"])
    assert await plugin.store.claim(legacy_id, scope, owner, plugin.service.run_id)
    await plugin.store.finish(legacy_id, "generated", "synthetic_unknown_history")
    now = utc_now()
    marker = "未知历史中独有的合成私密标记紫鹭731"
    with plugin.store._connect() as conn:
        conn.execute(
            "INSERT INTO dialogue VALUES(?,?,?,?,?,?)",
            (legacy_id, owner, scope, "旧问", marker, now),
        )
        if ledger_status != "missing":
            flag = (
                "legacy_no_read_ledger"
                if ledger_status == "legacy_unknown"
                else "auxiliary_inputs_untracked"
            )
            conn.execute(
                "INSERT INTO dialogue_read_receipts VALUES(?,?,?,?,?,?)",
                (legacy_id, owner, scope, ledger_status, now, json.dumps([flag])),
            )
    prepares = watch_prepare(plugin, monkeypatch)
    await say(runtime, "量子纠缠", "b1-unknown-query")
    context, call = provider_context(provider, prepares)
    assert marker not in str(call) + str(context.history)
    with plugin.store._connect() as conn:
        assert (
            conn.execute("SELECT response FROM dialogue WHERE event_id=?", (legacy_id,)).fetchone()[
                0
            ]
            == marker
        )
        receipt = conn.execute(
            "SELECT status FROM dialogue_read_receipts WHERE event_id=?", (legacy_id,)
        ).fetchone()
        assert (receipt[0] if receipt else "missing") == ledger_status
    assert runtime.qq_bot.calls == []


async def test_b1_valid_private_history_never_crosses_person_or_group(loaded_plugin, monkeypatch):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "b1-framework-history-privacy"})
    provider, owner, private, _ = await introduce(runtime, plugin, "b1-private-a")
    await quote_reply(runtime, provider, "b1-private-b")
    prepares = watch_prepare(plugin, monkeypatch)
    own = await say(runtime, "量子纠缠", "b1-private-positive")
    _, call = provider_context(provider, prepares)
    assert QUOTE in str(call["contexts"])
    assert dialogue_keys(own) == (owner, private)
    for index, scene in enumerate(({"group": "20881"}, {"group": "20882"}, {"sender": "10002"})):
        event = await say(runtime, "量子纠缠", f"b1-cross-scene-{index}", **scene)
        context, call = provider_context(provider, prepares)
        assert dialogue_keys(event) != (owner, private)
        assert QUOTE not in str(call) + str(context.history)
        assert context.history == []
    assert runtime.qq_bot.calls == []


async def test_b1_valid_history_survives_restart_and_duplicate_never_replays(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    data_path = "b1-framework-restart"
    plugin = await runtime.load({"data_path": data_path})
    provider, _, _, _ = await introduce(runtime, plugin, "b1-restart-a")
    second = await quote_reply(runtime, provider, "b1-restart-b")
    saved = dialogue(plugin, second)
    previous_run = plugin.service.run_id
    metadata = runtime.star_map[runtime.module_path]
    await runtime.manager._terminate_plugin(metadata)
    await runtime.manager._unbind_plugin(runtime.name, runtime.module_path)
    plugin = await runtime.load({"data_path": data_path})
    assert plugin.service.run_id != previous_run
    assert dialogue(plugin, second) == saved
    before = provider_calls(runtime)
    assert await runtime.dispatch(second) == []
    assert provider_calls(runtime) == before
    prepares = watch_prepare(plugin, monkeypatch)
    provider.responder = lambda call: "本地正常回复。"
    await say(runtime, "量子纠缠", "b1-restart-c")
    context, call = provider_context(provider, prepares)
    assert QUOTE in str(call["contexts"]) and context.history
    assert plugin.settings.memory_fusion_enabled is False
    assert runtime.qq_bot.calls == []
