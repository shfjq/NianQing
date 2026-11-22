"""Only test observers of real copied AstrBot modules; no new production gate."""

import gc
import json
import sys
from pathlib import Path

import pytest
from history_diagnostics import HistoryDiagnostics, follow_plugin_reloads
from test_astrbot import dialogue_keys
from test_history_validation_astrbot import QUOTE, quote_reply
from test_prepare_safety_astrbot import fail_source, introduce

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


async def test_m4b3_observer_targets_copied_plugin_and_restores_originals(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m4b3-diagnostics-valid"})
    observer = HistoryDiagnostics.for_plugin(plugin)
    original_rejection = observer.history.RejectedHistory
    original_validate = observer.memory.MemoryStore._context_valid
    with observer:
        provider, owner, scope, _ = await introduce(runtime, plugin, "m4b3-diag-source")
        await quote_reply(runtime, provider, "m4b3-diag-reply")
        context = await plugin.service.memory.prepare(owner, scope, "量子纠缠", fuse=False)
        assert QUOTE in str(context.history)
        assert await plugin.service.memory.context_valid(owner, scope, context)
    report = observer.report()
    assert report["copied_astrbot_modules"] is True
    assert report["records"] == []
    assert report["signature_computations"] > 0
    assert report["accepted_validations"] > 0
    assert report["limits"]["seconds"] == 0.25
    assert observer.history.RejectedHistory is original_rejection
    assert observer.memory.MemoryStore._context_valid is original_validate
    assert runtime.qq_bot.calls == []


async def test_m4b3_observer_follows_real_plugin_reload_without_duplicate_wrappers(loaded_plugin):
    runtime = loaded_plugin.runtime
    config = {"data_path": "m4b3-diagnostics-follow-reload"}
    plugin = await runtime.load(config)
    original_load = runtime.load
    with follow_plugin_reloads(runtime, plugin) as observer:
        provider, _, _, tea = await introduce(runtime, plugin, "m4b3-follow-source")
        await quote_reply(runtime, provider, "m4b3-follow-reply")
        plugin = await runtime.load(config)
        # The runtime loader must observe whichever module/class objects the
        # framework really returned, not a stale object with the same name.
        before = observer.report()
        assert before["plugin_loads_observed"] == 2
        assert before["attribute_installations"] > 0
        observer.observe_plugin(plugin)
        observer.observe_plugin(plugin)
        assert observer.report()["attribute_installations"] == before["attribute_installations"]
        owner, scope = tea["owner"], tea["scope"]
        context = await plugin.service.memory.prepare(owner, scope, "量子纠缠", fuse=False)
        assert QUOTE in str(context.history)
        fail_source(plugin, tea)
        assert not await plugin.service.memory.context_valid(owner, scope, context)
    report = observer.report()
    assert report["accepted_validations"] > 0
    assert report["rejected_validations"] > 0
    assert any(row["kind"] == "history_rejection" for row in report["records"])
    assert report["patched_attributes"] == 0
    assert runtime.load is original_load
    assert tea["id"] not in json.dumps(report)


async def test_m4b3_invalid_source_rejection_is_located_without_private_logging(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m4b3-diagnostics-invalid"})
    with HistoryDiagnostics.for_plugin(plugin) as observer:
        provider, owner, scope, tea = await introduce(runtime, plugin, "m4b3-diag-private-source")
        await quote_reply(runtime, provider, "m4b3-diag-private-reply")
        context = await plugin.service.memory.prepare(owner, scope, "量子纠缠", fuse=False)
        assert QUOTE in str(context.history)
        fail_source(plugin, tea)
        assert not await plugin.service.memory.context_valid(owner, scope, context)
    report = observer.report()
    rejected = [r for r in report["records"] if r["kind"] == "history_rejection"]
    assert rejected and all(r["method"] in {"_visit", "_memory", "budget"} for r in rejected)
    assert all(type(r["line"]) is int and r["line"] > 0 for r in rejected)
    assert any(
        r["kind"] == "context_fixed_rejection" and r["reason"] == "history_dependency"
        for r in report["records"]
    )
    encoded = json.dumps(report, ensure_ascii=False)
    assert tea["id"] not in encoded and tea["content"] not in encoded
    assert owner not in encoded and scope not in encoded
    assert "m4b3-diag-private-source" not in encoded
    assert runtime.qq_bot.calls == []


async def test_m4b3_budget_diagnostic_keeps_the_original_250ms_limit(loaded_plugin, monkeypatch):
    plugin = loaded_plugin.plugin
    observer = HistoryDiagnostics.for_plugin(plugin)
    clock = [100.0]
    monkeypatch.setattr(observer.history, "monotonic", lambda: clock[0])
    with observer, plugin.store._connect() as conn:
        conn.execute("BEGIN")
        view = observer.recall.RecallView(
            conn, "synthetic-owner", "synthetic-scope", plugin.settings
        )
        gate = observer.history.HistoryValidator(view)
        clock[0] = 100.251
        assert gate.validate("not-a-real-event") is None
    report = observer.report()
    (failure,) = [r for r in report["records"] if r["kind"] == "history_rejection"]
    assert failure["reason"] == "time_budget"
    assert failure["elapsed_ms"] == pytest.approx(251)
    assert report["limits"]["seconds"] == 0.25
    assert "not-a-real-event" not in json.dumps(report)


async def test_m4b3_module_collection_only_occurs_at_ready_host_boundary(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    original_collect = gc.collect
    original_threshold = gc.get_threshold()
    enabled = gc.isenabled()
    collected = []

    def collect(generation=2):
        caller = sys._getframe(1)
        assert caller.f_code.co_name == "load"
        assert Path(caller.f_code.co_filename) == Path(__file__).with_name("conftest.py")
        metadata = runtime.star_map[runtime.module_path]
        assert metadata.activated and metadata.star_cls is not None
        assert metadata.star_cls.service.memory is not None
        collected.append(generation)
        return original_collect(generation)

    monkeypatch.setattr(gc, "collect", collect)
    plugin = await runtime.load({"data_path": "m4b3-ready-host-gc"})
    assert collected == [2]
    _, owner, scope, _ = await introduce(runtime, plugin, "m4b3-ready-host-source")
    context = await plugin.service.memory.prepare(owner, scope, "乌龙茶", fuse=False)
    assert await plugin.service.memory.context_valid(owner, scope, context)
    assert collected == [2]  # Neither prepare nor a gate schedules a collection.
    assert gc.isenabled() is enabled and gc.get_threshold() == original_threshold
    assert runtime.qq_bot.calls == []


async def test_m4b3_ready_host_collection_preserves_data_and_history_gates(loaded_plugin):
    runtime = loaded_plugin.runtime
    config = {"data_path": "m4b3-host-gc-restart"}
    plugin = await runtime.load(config)
    provider, owner, scope, tea = await introduce(runtime, plugin, "m4b3-host-gc-source")
    await quote_reply(runtime, provider, "m4b3-host-gc-reply")
    with plugin.store._connect() as conn:
        before = {
            table: [tuple(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]
            for table in ("memories", "memory_revisions", "dialogue", "dialogue_read_receipts")
        }
    plugin = await runtime.load(config)
    assert runtime.star_map[runtime.module_path].star_cls is plugin
    with plugin.store._connect() as conn:
        after = {
            table: [tuple(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]
            for table in before
        }
    assert after == before
    with HistoryDiagnostics.for_plugin(plugin) as observer:
        context = await plugin.service.memory.prepare(owner, scope, "量子纠缠", fuse=False)
        assert QUOTE in str(context.history)
        assert await plugin.service.memory.context_valid(owner, scope, context)
        fail_source(plugin, tea)
        assert not await plugin.service.memory.context_valid(owner, scope, context)
        assert observer.report()["limits"] == {
            "seconds": 0.25,
            "nodes": 64,
            "depth": 16,
            "reads": 1024,
        }
    assert runtime.qq_bot.calls == []


async def test_m4b3_real_framework_multisource_history_ignores_sql_scan_order(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m4b3-multisource-order"})
    provider = runtime.providers.providers["session-model"]
    provider.responder = lambda call: "真实框架本地替身收到两项信息。"
    event = runtime.event("念晴 我叫小夏。我喜欢喝乌龙茶", message_id="m4b3-order-source")
    with HistoryDiagnostics.for_plugin(plugin) as observer:
        assert await runtime.dispatch(event) == ["真实框架本地替身收到两项信息。"]
        owner, scope = dialogue_keys(event)
        with plugin.store._connect() as conn:
            before = conn.execute("SELECT count(*) FROM memory_revisions").fetchone()[0]
            assert conn.execute("SELECT count(*) FROM memories").fetchone()[0] == 2
        context = await plugin.service.memory.prepare(owner, scope, "量子纠缠", fuse=False)
        connect = plugin.store._connect

        def reversed_connect():
            conn = connect()
            conn.execute("PRAGMA reverse_unordered_selects=ON")
            return conn

        plugin.store._connect = reversed_connect
        try:
            assert await plugin.service.memory.context_valid(owner, scope, context)
            after = await plugin.service.memory.prepare(owner, scope, "量子纠缠", fuse=False)
            assert after.history == context.history
            assert await runtime.dispatch(event) == []
            with plugin.store._connect() as conn:
                assert conn.execute("SELECT count(*) FROM memory_revisions").fetchone()[0] == before
        finally:
            plugin.store._connect = connect
    assert observer.report()["records"] == []
    assert runtime.qq_bot.calls == []


@pytest.mark.parametrize("round_index", range(10))
async def test_m4b3_original_ci_history_restart_scenario_repeated(
    loaded_plugin, monkeypatch, round_index
):
    """Replay every original assertion; isolate only its fixture data directory."""
    from test_history_validation_astrbot import (
        test_b1_valid_history_survives_restart_and_duplicate_never_replays as original_scenario,
    )

    runtime = loaded_plugin.runtime
    original_load = runtime.load

    async def isolated_load(config=None):
        if isinstance(config, dict) and config.get("data_path") == "b1-framework-restart":
            config = {**config, "data_path": f"b1-framework-restart-m4b3-round-{round_index}"}
        return await original_load(config)

    # Restore inside the test call, before an optional outer diagnostic plugin
    # closes. Deferring this to fixture teardown could reattach a closed observer.
    runtime.load = isolated_load
    try:
        await original_scenario(loaded_plugin, monkeypatch)
    finally:
        runtime.load = original_load
