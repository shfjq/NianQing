"""C3-D read-only progress through pinned AstrBot, with Provider/QQ IO captured."""

import json
from datetime import datetime

import pytest
from test_astrbot import dialogue_keys
from test_episode_links_astrbot import decide, discover
from test_episode_memory_astrbot import command, revisions, start, state_snapshot
from test_evidence_query_astrbot import model_calls

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


def watch_progress(plugin, monkeypatch):
    captured = {}
    for name in (
        "start_episode",
        "append_episode",
        "correct_episode_step",
        "episode",
        "episode_candidates",
        "decide_episode_link",
    ):
        calls = captured[name] = []
        original = getattr(plugin.service.memory, name)

        def wrapper(function, records):
            async def inspect(*args, **kwargs):
                result = await function(*args, **kwargs)
                records.append((args, kwargs, result))
                return result

            return inspect

        monkeypatch.setattr(plugin.service.memory, name, wrapper(original, calls))
    return captured


def read_only_snapshot(plugin):
    result = state_snapshot(plugin)
    with plugin.store._connect() as conn:
        for table in (
            "memories",
            "memory_revisions",
            "memory_v2_meta",
            "memory_revision_provenance",
            "memory_associations",
            "memory_links",
            "memory_write_receipts",
            "memory_turn_receipts",
            "memory_fts",
        ):
            result[table] = [
                tuple(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")
            ]
    return result


async def inspect_progress(runtime, captured, episode_id, identifier, **scene):
    before = len(captured["episode"])
    response = await command(runtime, "事件 进展查看 " + episode_id, identifier, **scene)
    assert len(captured["episode"]) == before + 1, response
    report = captured["episode"][-1][-1]
    if report["status"] == "available":
        progress = report["progress"]
        assert progress["read_only"] is True
        assert progress["coverage"] == "current_accessible_evidence_only"
        assert type(progress["truncated"]) is bool
        assert type(progress["source_event_count"]) is int
        assert isinstance(progress["timeline"], dict)
        if not progress["truncated"]:
            assert (
                0
                <= progress["source_event_count"]
                <= len(
                    {
                        entry["source_event"]
                        for entry in progress["entries"]
                        if entry["source_event"]
                    }
                )
            )
        assert all(
            not {"statement", "content", "evidence"}.intersection(entry)
            for entry in progress["entries"]
        )
    return response, report


def entry_for(progress, revision_id):
    return next(entry for entry in progress["entries"] if entry["revision_id"] == revision_id)


async def ordinary_source(runtime, plugin, statement, identifier, **scene):
    """Enter through real extraction/turn persistence, replacing only model output."""
    key = "event:" + identifier
    provider = runtime.providers.providers["session-model"]
    before = len(provider.extraction_calls)

    def extract(call):
        original = json.loads(call["prompt"])["statement"]
        return {
            "memories": [
                {
                    "kind": "recent_event",
                    "key": key,
                    "content": statement,
                    "evidence": statement,
                    "confidence": 0.8,
                }
            ]
            if statement in original
            else []
        }

    provider.extractor = extract
    try:
        event = runtime.event("念晴 " + statement, message_id=identifier, **scene)
        await runtime.dispatch(event)
    finally:
        provider.extractor = None
    assert len(provider.extraction_calls) == before + 1
    owner, scope = dialogue_keys(event)
    return next(row for row in await plugin.service.memory.list(owner, scope) if row["key"] == key)


async def test_c3d_real_progress_command_preserves_exact_correction_and_trusted_context(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    assert runtime.version == "4.29.4"
    plugin = await runtime.load({"data_path": "c3d-framework-exact"})
    captured = watch_progress(plugin, monkeypatch)
    first = await start(
        runtime,
        captured,
        "c3d-exact-start",
        topic="英语考试",
        statement="[2026-11-01] 我准备参加英语考试",
    )
    episode_id = first["episode_id"]
    await command(
        runtime, f"事件 结束 {episode_id} [2026-11-05] 我的考试已经结束了", "c3d-exact-old"
    )
    old = captured["append_episode"][-1][-1]
    await command(
        runtime,
        f"事件 更正 {episode_id} {old['step_id']} [2026-11-05] 我之前说错了，我正在参加考试",
        "c3d-exact-correction",
    )
    corrected = captured["correct_episode_step"][-1][-1]
    assert corrected["status"] == "corrected"
    await command(runtime, f"事件 结果 {episode_id} 我可能已经通过考试了", "c3d-exact-pending")
    pending = captured["append_episode"][-1][-1]
    calls, snapshot = model_calls(runtime), read_only_snapshot(plugin)
    response, report = await inspect_progress(runtime, captured, episode_id, "c3d-exact-inspection")
    progress = report["progress"]
    origin = runtime.event("念晴 probe", message_id="identity-probe")
    owner, scope = dialogue_keys(origin)
    args, kwargs, _ = captured["episode"][-1]
    assert args[:3] == (owner, scope, episode_id)
    assert kwargs["request_event"] == json.dumps([scope, "c3d-exact-inspection"])
    assert kwargs["run_id"] == plugin.service.run_id
    assert report["current_state"] == progress["stage_state"] == "in_progress"
    assert progress["current_state"] == "in_progress"
    assert progress["source_event_count"] == 2
    entry = entry_for(progress, corrected["revision_id"])
    assert entry["corrects_revision_id"] == old["revision_id"]
    assert entry["role"] == "correction" and entry["eligible"] is True
    assert entry["event_time"] == {
        "value": "2026-11-05",
        "precision": "day",
        "basis": "reported",
    }
    assert entry["source_event"] == json.dumps([scope, "c3d-exact-correction"])
    assert all(item["revision_id"] != old["revision_id"] for item in progress["entries"])
    uncertain = entry_for(progress, pending["revision_id"])
    assert uncertain["eligible"] is False
    assert uncertain["event_time"] == {
        "value": None,
        "precision": "unknown",
        "basis": "unknown",
    }
    exact = revisions(plugin, corrected["step_id"])[-1]
    assert entry["asserted_at"] is exact["asserted_at"] is None
    for name in ("received_at", "recorded_at"):
        assert datetime.fromisoformat(entry[name]) == datetime.fromisoformat(exact[name])
    assert corrected["revision_id"] in str(response)
    assert model_calls(runtime) == calls and runtime.qq_bot.calls == []
    assert read_only_snapshot(plugin) == snapshot


async def test_c3d_provider_source_needs_membership_and_narrow_first_person_progress(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c3d-framework-source"})
    captured = watch_progress(plugin, monkeypatch)
    first = await start(runtime, captured, "c3d-source-start", topic="英语考试")
    episode_id = first["episode_id"]
    background = await ordinary_source(
        runtime,
        plugin,
        "我还记得那场英语考试的考场安排，备注私密EMBER",
        "c3d-source-background",
    )
    background_link = (
        await discover(runtime, captured, background["id"], "c3d-background-discover")
    )["items"][0]
    _, confirmed_background = await decide(
        runtime, captured, background_link, "confirm", "c3d-background-confirm"
    )
    assert confirmed_background["status"] == "confirmed"
    source = await ordinary_source(
        runtime,
        plugin,
        "我的英语考试已经结束了，备注私密EMBER",
        "c3d-source-direct",
    )
    source_revision = revisions(plugin, source["id"])[-1]
    link = (await discover(runtime, captured, source["id"], "c3d-source-discover"))["items"][0]
    calls, snapshot = model_calls(runtime), read_only_snapshot(plugin)
    response, report = await inspect_progress(
        runtime, captured, episode_id, "c3d-source-before-confirm"
    )
    progress = report["progress"]
    assert progress["current_state"] == "planned"
    assert progress["source_event_count"] == 1
    assert not any(
        item["revision_id"] == source_revision["id"] and item["eligible"]
        for item in progress["entries"]
    )
    background_entry = entry_for(progress, background_link["source_revision_id"])
    assert background_entry["eligible"] is False
    assert background_entry["role"] in {"background", "membership"}
    assert "EMBER" not in str(progress) and "EMBER" not in str(response)
    assert read_only_snapshot(plugin) == snapshot
    _, decision = await decide(runtime, captured, link, "confirm", "c3d-source-confirm")
    assert decision["status"] == "confirmed"
    snapshot = read_only_snapshot(plugin)
    response, report = await inspect_progress(
        runtime, captured, episode_id, "c3d-source-after-confirm"
    )
    progress = report["progress"]
    assert report["current_state"] == progress["stage_state"] == "planned"
    assert progress["current_state"] == "unknown"
    assert progress["state_basis"] == "unordered_reports"
    assert progress["source_event_count"] == 2
    source_entry = entry_for(progress, source_revision["id"])
    assert source_entry["eligible"] is True and source_entry["state"] == "ended"
    assert source_entry["source_event"] == source_revision["source_event"]
    assert source_entry["event_time"]["value"] is None
    assert source_entry["event_time"]["precision"] == "unknown"
    assert "EMBER" not in str(progress) and "EMBER" not in str(response)
    assert source_revision["id"] in str(response)
    assert revisions(plugin, source["id"])[-1] == source_revision
    assert read_only_snapshot(plugin) == snapshot
    assert model_calls(runtime) == calls and runtime.qq_bot.calls == []


async def test_c3d_late_unknown_reports_and_conflicting_results_do_not_choose_latest(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c3d-framework-conflict"})
    captured = watch_progress(plugin, monkeypatch)
    first = await start(
        runtime, captured, "c3d-conflict-start", statement="[2026-11-01] 我准备参加考试"
    )
    episode_id = first["episode_id"]
    await command(
        runtime, f"事件 结果 {episode_id} [2026-11-10] 我的考试成绩是90分", "c3d-score-90"
    )
    score90 = captured["append_episode"][-1][-1]
    await command(
        runtime, f"事件 进展 {episode_id} [2026-11-05] 我正在参加考试", "c3d-late-progress"
    )
    late = captured["append_episode"][-1][-1]
    calls, snapshot = model_calls(runtime), read_only_snapshot(plugin)
    _, report = await inspect_progress(runtime, captured, episode_id, "c3d-late-inspect")
    progress = report["progress"]
    assert progress["current_state"] == "result_reported"
    assert entry_for(progress, late["revision_id"])["late"] is True
    assert progress["timeline"]["late_records"] == [late["step_id"]]
    assert progress["timeline"]["date_order"] == [
        {"date": "2026-11-01", "ids": [first["step_id"]]},
        {"date": "2026-11-05", "ids": [late["step_id"]]},
        {"date": "2026-11-10", "ids": [score90["step_id"]]},
    ]
    assert read_only_snapshot(plugin) == snapshot
    await command(runtime, f"事件 进展 {episode_id} 我正在复习考试", "c3d-unknown-progress")
    unknown = captured["append_episode"][-1][-1]
    snapshot = read_only_snapshot(plugin)
    _, report = await inspect_progress(runtime, captured, episode_id, "c3d-unknown-inspect")
    progress = report["progress"]
    assert progress["current_state"] == "unknown"
    assert progress["state_basis"] == "unordered_reports"
    assert entry_for(progress, unknown["revision_id"])["event_time"] == {
        "value": None,
        "precision": "unknown",
        "basis": "unknown",
    }
    assert unknown["step_id"] in progress["timeline"]["unknown_time"]
    assert read_only_snapshot(plugin) == snapshot
    await command(
        runtime, f"事件 结果 {episode_id} [2026-11-10] 我的考试成绩是85分", "c3d-score-85"
    )
    score85 = captured["append_episode"][-1][-1]
    await command(runtime, f"事件 结果 {episode_id} [2026-11-10] 我通过了考试", "c3d-result-passed")
    passed = captured["append_episode"][-1][-1]
    await command(runtime, f"事件 结果 {episode_id} [2026-11-10] 我没通过考试", "c3d-result-failed")
    failed = captured["append_episode"][-1][-1]
    snapshot = read_only_snapshot(plugin)
    response, report = await inspect_progress(runtime, captured, episode_id, "c3d-conflict-inspect")
    progress = report["progress"]
    assert progress["result_status"] == "conflict"
    assert progress["conflicts"]
    assert score90["revision_id"] in str(progress["conflicts"])
    assert score85["revision_id"] in str(progress["conflicts"])
    assert passed["revision_id"] in str(progress["conflicts"])
    assert failed["revision_id"] in str(progress["conflicts"])
    assert {conflict["slot"] for conflict in progress["conflicts"]} >= {
        "score",
        "assessment_outcome",
    }
    assert (
        entry_for(progress, score90["revision_id"])["outcome"]
        != entry_for(progress, score85["revision_id"])["outcome"]
    )
    assert (
        entry_for(progress, passed["revision_id"])["outcome"]
        != entry_for(progress, failed["revision_id"])["outcome"]
    )
    assert score90["revision_id"] in str(response) and score85["revision_id"] in str(response)
    assert read_only_snapshot(plugin) == snapshot
    assert model_calls(runtime) == calls and runtime.qq_bot.calls == []


async def test_c3d_private_progress_rejects_other_scenes_even_when_root_is_shared(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c3d-framework-privacy"})
    captured = watch_progress(plugin, monkeypatch)
    first = await start(runtime, captured, "c3d-private-start", topic="私密EMBER考试")
    episode_id = first["episode_id"]
    await command(runtime, "记忆 共享 " + episode_id, "c3d-private-share")
    calls, snapshot = model_calls(runtime), read_only_snapshot(plugin)
    for index, scene in enumerate(({"group": "20001"}, {"group": "20002"}, {"sender": "10002"})):
        response, report = await inspect_progress(
            runtime, captured, episode_id, "c3d-private-deny-" + str(index), **scene
        )
        assert report["status"] == "unavailable"
        assert "progress" not in report
        assert "EMBER" not in str(response) and "EMBER" not in str(report)
        assert first["revision_id"] not in str(response)
    assert read_only_snapshot(plugin) == snapshot
    assert model_calls(runtime) == calls and runtime.qq_bot.calls == []


async def test_c3d_source_revision_changes_and_privacy_delete_survive_real_reload(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c3d-framework-restart"})
    captured = watch_progress(plugin, monkeypatch)
    first = await start(runtime, captured, "c3d-restart-start", topic="英语考试")
    episode_id = first["episode_id"]
    source = await ordinary_source(
        runtime,
        plugin,
        "我的英语考试已经结束了，备注私密EMBER",
        "c3d-restart-source",
    )
    link = (await discover(runtime, captured, source["id"], "c3d-restart-discover"))["items"][0]
    await decide(runtime, captured, link, "confirm", "c3d-restart-confirm")
    calls = model_calls(runtime)
    _, report = await inspect_progress(runtime, captured, episode_id, "c3d-restart-before")
    assert entry_for(report["progress"], link["source_revision_id"])["eligible"] is True
    plugin = await runtime.load()
    captured = watch_progress(plugin, monkeypatch)
    snapshot = read_only_snapshot(plugin)
    _, restored = await inspect_progress(runtime, captured, episode_id, "c3d-restart-after")
    assert restored["progress"]["current_state"] == "unknown"
    assert restored["progress"]["state_basis"] == "unordered_reports"
    assert entry_for(restored["progress"], link["source_revision_id"])["eligible"] is True
    assert read_only_snapshot(plugin) == snapshot
    await command(
        runtime,
        f"记忆 纠正 {source['id']} 我之前记错了，参加的是数学考试",
        "c3d-restart-source-correction",
    )
    _, changed = await inspect_progress(runtime, captured, episode_id, "c3d-restart-changed")
    assert changed["progress"]["current_state"] == "planned"
    assert not any(
        entry["revision_id"] == link["source_revision_id"] and entry["eligible"]
        for entry in changed["progress"]["entries"]
    )
    await command(runtime, "记忆 删除 " + source["id"], "c3d-restart-delete-source")
    assert revisions(plugin, source["id"]) == revisions(plugin, link["candidate_id"]) == []
    plugin = await runtime.load()
    captured = watch_progress(plugin, monkeypatch)
    snapshot = read_only_snapshot(plugin)
    response, erased = await inspect_progress(runtime, captured, episode_id, "c3d-restart-erased")
    assert erased["progress"]["current_state"] == "planned"
    assert link["source_revision_id"] not in str(erased["progress"])
    assert "EMBER" not in str(erased["progress"]) and "EMBER" not in str(response)
    assert read_only_snapshot(plugin) == snapshot
    await command(runtime, "记忆 删除 " + episode_id, "c3d-restart-delete-root")
    _, absent = await inspect_progress(runtime, captured, episode_id, "c3d-restart-absent")
    assert absent["status"] == "unavailable"
    with plugin.store._connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 8
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert model_calls(runtime) == calls and runtime.qq_bot.calls == []
