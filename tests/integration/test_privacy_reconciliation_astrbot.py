"""Online pending intents through real AstrBot, with local Provider/QQ doubles."""

import pytest
from test_online_cleanup_astrbot import rows
from test_prepare_safety_astrbot import introduce

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


@pytest.mark.parametrize("committed", [False, True])
async def test_native_source_pending_reconciliation_does_not_replay_provider_or_qq(
    loaded_plugin, monkeypatch, committed
):
    runtime = loaded_plugin.runtime
    assert runtime.version == "4.29.4"
    plugin = await runtime.load({"data_path": f"online-pending-{committed}"})
    provider, owner, scope, tea = await introduce(runtime, plugin, "pending-source")
    provider_calls = len(provider.calls)
    with monkeypatch.context() as patch:
        if committed:

            def fail(*args):
                raise OSError("synthetic completion interruption")

            patch.setattr(type(plugin.store.privacy_journal), "complete", fail)
            response = await runtime.dispatch(
                runtime.event(f"念晴 记忆 删除 {tea['id']}", message_id="pending-delete-request")
            )
            assert "已删除" in str(response)
        else:

            def fail(*args):
                raise RuntimeError("synthetic before-commit interruption")

            patch.setattr(type(plugin.service.memory), "_purge", staticmethod(fail))
            response = await runtime.dispatch(
                runtime.event(f"念晴 记忆 删除 {tea['id']}", message_id="pending-delete-request")
            )
            assert "未完成" in str(response)
    record = next(r for r in plugin.store.privacy_journal.load() if r["kind"] == "intent")
    assert "online_v1" in record["details"]
    epoch = rows(plugin, "memory_epochs")
    report = await plugin.store.reconcile_privacy(
        record["event_id"], trusted_checkpoint=plugin.store.privacy_journal.checkpoint()
    )
    assert report["previous_state"] == (
        "committed_pending_completion" if committed else "verified_uncommitted_replayed"
    )
    assert not {tea["id"]} & {r["id"] for r in rows(plugin, "memories")}
    assert not {tea["id"]} & {r["memory_id"] for r in rows(plugin, "memory_fts")}
    assert len(provider.calls) == provider_calls and runtime.qq_bot.calls == []
    if committed:
        assert rows(plugin, "memory_epochs") == epoch
    stable = {
        table: rows(plugin, table)
        for table in ("social_events", "persona", "goals", "memory_epochs")
    }
    await plugin.store.reconcile_privacy(
        record["event_id"], trusted_checkpoint=plugin.store.privacy_journal.checkpoint()
    )
    assert {table: rows(plugin, table) for table in stable} == stable
    assert plugin.settings.memory_fusion_enabled is False
