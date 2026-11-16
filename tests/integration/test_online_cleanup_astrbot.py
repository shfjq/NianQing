"""B2-A online cleanup through pinned AstrBot, with local model/QQ doubles."""

import json

import pytest
from test_dialogue_reads_astrbot import event_key, reads
from test_history_validation_astrbot import QUOTE, dialogue, quote_reply
from test_memory_candidates_astrbot import provider_calls
from test_memory_fusion_observation_astrbot import say
from test_prepare_safety_astrbot import introduce

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


def rows(plugin, table):
    with plugin.store._connect() as conn:
        return [dict(row) for row in conn.execute(f"SELECT * FROM {table}")]


async def test_b2a_host_delete_erases_exact_quote_capsule_and_fts_keeps_unrelated_history(
    loaded_plugin,
):
    runtime = loaded_plugin.runtime
    assert runtime.version == "4.29.4"
    plugin = await runtime.load({"data_path": "b2a-framework-private-cleanup"})
    runtime.providers.providers["session-model"].responder = lambda call: "本地正常回复。"
    # This genuinely earlier, independent group turn must survive the later
    # private deletion; no blanket owner-history deletion can satisfy the test.
    untouched = await say(runtime, "独立群聊问题", "b2a-unrelated", group="20881")
    saved_untouched = dialogue(plugin, untouched)
    provider, owner, scope, tea = await introduce(runtime, plugin, "b2a-source")
    quoted = await quote_reply(runtime, provider, "b2a-quote")
    assert any(r["memory_id"] == tea["id"] for r in reads(plugin, quoted)["dialogue_memory_reads"])
    assert dialogue(plugin, quoted)["response"] == QUOTE
    before_calls = provider_calls(runtime)
    delete = runtime.event(f"念晴 记忆 删除 {tea['id']}", message_id="b2a-delete")

    assert "已删除" in str(await runtime.dispatch(delete))

    assert provider_calls(runtime) == before_calls
    assert dialogue(plugin, untouched) == saved_untouched
    assert dialogue(plugin, quoted) is None
    saved = reads(plugin, quoted)
    assert saved["dialogue_memory_reads"] == saved["dialogue_history_reads"] == []
    assert json.loads(saved["dialogue_read_receipts"][0]["coverage"]) == [
        "long_term_and_history",
        "privacy_erased",
    ]
    assert "auxiliary_v1" not in str(saved)
    assert not any(r["memory_id"] == tea["id"] for r in rows(plugin, "memory_revisions"))
    assert not any(r["memory_id"] == tea["id"] for r in rows(plugin, "memory_fts"))
    with plugin.store._connect() as conn:
        assert (
            conn.execute("SELECT 1 FROM memory_fts WHERE memory_fts MATCH '乌龙茶'").fetchone()
            is None
        )
        assert conn.execute("PRAGMA foreign_key_check").fetchone() is None
        assert conn.execute(
            "SELECT 1 FROM memory_turn_receipts WHERE event_id=?", (event_key(quoted),)
        ).fetchone()
    # Deleted source events cannot be replayed to rebuild the private content.
    assert await runtime.dispatch(quoted) == []
    assert provider_calls(runtime) == before_calls
    await say(runtime, "量子纠缠", "b2a-after-delete")
    assert QUOTE not in str(provider.calls[-1]["contexts"])
    assert "乌龙茶" not in provider.calls[-1]["system_prompt"]
    assert await plugin.service.memory.list(owner, scope) == []
    assert runtime.qq_bot.calls == []
    assert plugin.settings.memory_fusion_enabled is False


async def test_b2a_host_correction_retains_legal_history_but_filters_old_quote(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "b2a-framework-correction"})
    provider, _, _, tea = await introduce(runtime, plugin, "b2a-correction-source")
    quoted = await quote_reply(runtime, provider, "b2a-correction-quote")
    saved = dialogue(plugin, quoted)
    assert saved and saved["response"] == QUOTE
    correction = runtime.event(
        f"念晴 记忆 纠正 {tea['id']} 我现在只喜欢喝咖啡", message_id="b2a-correction"
    )

    assert "已纠正" in str(await runtime.dispatch(correction))

    assert dialogue(plugin, quoted) == saved
    assert (
        "dependency_invalidated" in reads(plugin, quoted)["dialogue_read_receipts"][0]["coverage"]
    )
    with plugin.store._connect() as conn:
        history = conn.execute(
            "SELECT content,status FROM memory_revisions WHERE memory_id=? ORDER BY revision_no",
            (tea["id"],),
        ).fetchall()
        assert [(r["content"], r["status"]) for r in history] == [
            ("我喜欢喝乌龙茶", "corrected"),
            ("我现在只喜欢喝咖啡", "current"),
        ]
    await say(runtime, "饮品 咖啡", "b2a-correction-query")
    assert "我现在只喜欢喝咖啡" in provider.calls[-1]["system_prompt"]
    assert QUOTE not in str(provider.calls[-1]["contexts"])
    assert runtime.qq_bot.calls == []


async def test_b2a_host_shared_permission_revocation_keeps_private_read_valid(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "b2a-framework-share-revocation"})
    provider, owner, scope, tea = await introduce(runtime, plugin, "b2a-share-source")
    assert await plugin.service.memory.share(owner, scope, tea["id"]) == tea["id"]
    private_quote = await quote_reply(runtime, provider, "b2a-share-private")
    provider.responder = lambda call: QUOTE
    group_quote = runtime.event("念晴 乌龙茶", group="20881", message_id="b2a-share-group")
    assert await runtime.dispatch(group_quote) == [QUOTE]
    provider.responder = lambda call: "本地正常回复。"
    saved_group = dialogue(plugin, group_quote)
    assert saved_group and saved_group["response"] == QUOTE

    revoke = runtime.event(f"念晴 记忆 取消共享 {tea['id']}", message_id="b2a-share-revoke")
    assert "已取消跨场景共享" in str(await runtime.dispatch(revoke))

    assert dialogue(plugin, group_quote) == saved_group
    assert (
        "dependency_invalidated"
        in reads(plugin, group_quote)["dialogue_read_receipts"][0]["coverage"]
    )
    assert (
        "dependency_invalidated"
        not in reads(plugin, private_quote)["dialogue_read_receipts"][0]["coverage"]
    )
    await say(runtime, "量子纠缠", "b2a-share-group-after", group="20881")
    assert QUOTE not in str(provider.calls[-1]["contexts"])
    assert "乌龙茶" not in provider.calls[-1]["system_prompt"]
    await say(runtime, "量子纠缠", "b2a-share-private-after")
    assert QUOTE in str(provider.calls[-1]["contexts"])
    assert runtime.qq_bot.calls == []
