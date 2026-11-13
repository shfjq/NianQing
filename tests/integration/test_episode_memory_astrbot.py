"""C3-B episode commands on real AstrBot; model and QQ IO remain captured."""

import json

import pytest
from test_astrbot import dialogue_keys
from test_evidence_query_astrbot import model_calls

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


def watch_episode_calls(plugin, monkeypatch):
    captured = {}
    for name in ("start_episode", "append_episode", "correct_episode_step", "episode", "evidence"):
        calls = captured[name] = []
        original = getattr(plugin.service.memory, name)

        def wrapper(function, records):
            async def inspect(*args, **kwargs):
                try:
                    result = await function(*args, **kwargs)
                except Exception as exc:
                    records.append(
                        (args, kwargs, {"exception": type(exc).__name__, "detail": str(exc)})
                    )
                    raise
                records.append((args, kwargs, result))
                return result

            return inspect

        monkeypatch.setattr(plugin.service.memory, name, wrapper(original, calls))
    return captured


async def command(runtime, text, identifier, **scene):
    return await runtime.dispatch(runtime.event("念晴 " + text, message_id=identifier, **scene))


async def start(
    runtime, captured, identifier, *, topic="考试", statement="我准备参加考试", **scene
):
    response = await command(runtime, f"事件 新建 {topic} | {statement}", identifier, **scene)
    assert captured["start_episode"], response
    result = captured["start_episode"][-1][-1]
    assert "status" in result, result
    assert result["status"] == "created"
    assert result["episode_id"] in str(response) and result["step_id"] in str(response)
    return result


async def inspect(runtime, captured, episode_id, identifier, **scene):
    response = await command(runtime, "事件 查看 " + episode_id, identifier, **scene)
    return response, captured["episode"][-1][-1]


def revisions(plugin, memory_id):
    with plugin.store._connect() as conn:
        return [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM memory_revisions WHERE memory_id=? ORDER BY revision_no",
                (memory_id,),
            )
        ]


def state_snapshot(plugin):
    with plugin.store._connect() as conn:
        return {
            table: [tuple(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]
            for table in (
                "persona",
                "persona_history",
                "social_events",
                "goals",
                "goal_history",
                "activities",
                "activity_decisions",
            )
        }


async def test_c3b_real_commands_link_exam_progress_dates_and_exact_sources_without_model(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c3b-framework-exam"})
    captured = watch_episode_calls(plugin, monkeypatch)
    before, states = model_calls(runtime), state_snapshot(plugin)
    first = await start(
        runtime, captured, "c3b-exam-start", statement="[2026-11-01] 我准备参加考试"
    )
    episode_id = first["episode_id"]
    await command(
        runtime, f"事件 进展 {episode_id} [2026-11-05] 我的考试已经结束", "c3b-exam-ended"
    )
    second = captured["append_episode"][-1][-1]
    await command(
        runtime, f"事件 结果 {episode_id} [2026-11-10] 我的考试成绩公布了", "c3b-exam-result"
    )
    third = captured["append_episode"][-1][-1]
    response, report = await inspect(runtime, captured, episode_id, "c3b-exam-query")
    origin = runtime.event("念晴 查看", message_id="identity-probe")
    owner, scope = dialogue_keys(origin)
    assert captured["start_episode"][0][0][:2] == (owner, scope)
    assert captured["start_episode"][0][1]["request_event"] == json.dumps([scope, "c3b-exam-start"])
    assert captured["start_episode"][0][1]["run_id"] == plugin.service.run_id
    assert report["status"] == "available" and report["participants"] == [owner]
    assert report["current_state"] == "result_reported"
    expected = [first, second, third]
    assert {step["step_id"] for step in report["confirmed"]} == {
        item["step_id"] for item in expected
    }
    assert {step["revision_id"] for step in report["confirmed"]} == {
        item["revision_id"] for item in expected
    }
    assert [step["when"] for step in report["confirmed"]] == [
        "2026-11-01",
        "2026-11-05",
        "2026-11-10",
    ]
    assert all(step["precision"] == "day" for step in report["confirmed"])
    assert report["reported_order"] == [item["step_id"] for item in expected]
    assert [bucket["date"] for bucket in report["date_order"]] == [
        "2026-11-01",
        "2026-11-05",
        "2026-11-10",
    ]
    assert report["unknown_time"] == [] and report["uncertain"] == []
    assert episode_id in str(response)
    await command(runtime, "记忆 依据 " + third["step_id"], "c3b-exam-exact-evidence")
    evidence = captured["evidence"][-1][-1]
    assert evidence["status"] == "available"
    assert evidence["current_revision_id"] == third["revision_id"]
    assert model_calls(runtime) == before and runtime.qq_bot.calls == []
    assert state_snapshot(plugin) == states


async def test_c3b_same_topic_creates_separate_events_and_only_explicit_id_gets_progress(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c3b-framework-distinct"})
    captured = watch_episode_calls(plugin, monkeypatch)
    before = model_calls(runtime)
    first = await start(runtime, captured, "c3b-distinct-first")
    second = await start(runtime, captured, "c3b-distinct-second", statement="我准备参加下次考试")
    other = await start(runtime, captured, "c3b-distinct-other", sender="10002")
    assert len({item["episode_id"] for item in (first, second, other)}) == 3
    await command(
        runtime, f"事件 进展 {first['episode_id']} 我正在复习数学", "c3b-distinct-progress"
    )
    _, a = await inspect(runtime, captured, first["episode_id"], "c3b-distinct-query-first")
    _, b = await inspect(runtime, captured, second["episode_id"], "c3b-distinct-query-second")
    _, c = await inspect(
        runtime, captured, other["episode_id"], "c3b-distinct-query-other", sender="10002"
    )
    assert len(a["confirmed"]) == 2 and len(b["confirmed"]) == len(c["confirmed"]) == 1
    assert a["participants"] == b["participants"] != c["participants"]
    assert a["topic"] == b["topic"] == c["topic"] == "考试"
    assert b["unknown_time"] == [second["step_id"]]
    assert model_calls(runtime) == before and runtime.qq_bot.calls == []


async def test_c3b_original_scene_and_owner_are_required_even_when_root_is_shared(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c3b-framework-privacy"})
    captured = watch_episode_calls(plugin, monkeypatch)
    before = model_calls(runtime)
    created = await start(runtime, captured, "c3b-private-start", topic="私密EMBER考试")
    episode_id = created["episode_id"]
    shared = await command(runtime, "记忆 共享 " + episode_id, "c3b-private-share")
    assert "已授权" in str(shared)
    for index, scene in enumerate(({"group": "20001"}, {"group": "20002"}, {"sender": "10002"})):
        response, report = await inspect(
            runtime, captured, episode_id, "c3b-private-deny-" + str(index), **scene
        )
        assert report["status"] == "unavailable"
        assert "EMBER" not in str(report) and "EMBER" not in str(response)
        await command(
            runtime,
            f"事件 进展 {episode_id} 我正在复习",
            "c3b-private-write-deny-" + str(index),
            **scene,
        )
        assert captured["append_episode"][-1][-1]["status"] == "denied"
    assert model_calls(runtime) == before and runtime.qq_bot.calls == []


async def test_c3b_correcting_a_step_preserves_its_id_and_pending_result_does_not_win(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c3b-framework-correction"})
    captured = watch_episode_calls(plugin, monkeypatch)
    before, states = model_calls(runtime), state_snapshot(plugin)
    created = await start(runtime, captured, "c3b-correction-start")
    episode_id = created["episode_id"]
    await command(runtime, f"事件 进展 {episode_id} 我的考试已经结束", "c3b-correction-old")
    old = captured["append_episode"][-1][-1]
    await command(
        runtime,
        f"事件 更正 {episode_id} {old['step_id']} 我之前说错了，我正在参加考试",
        "c3b-correction-fix",
    )
    corrected = captured["correct_episode_step"][-1][-1]
    assert corrected["step_id"] == old["step_id"]
    assert corrected["revision_id"] != old["revision_id"]
    versions = revisions(plugin, old["step_id"])
    assert len(versions) == 2 and versions[0]["status"] == "corrected"
    assert versions[1]["previous_revision_id"] == old["revision_id"]
    await command(
        runtime, f"事件 结果 {episode_id} 我可能已经通过考试了", "c3b-correction-speculation"
    )
    pending = captured["append_episode"][-1][-1]
    _, report = await inspect(runtime, captured, episode_id, "c3b-correction-query")
    assert report["current_state"] == "in_progress"
    assert any(step["step_id"] == pending["step_id"] for step in report["uncertain"])
    assert any(step["revision_id"] == corrected["revision_id"] for step in report["confirmed"])
    assert all(step["revision_id"] != old["revision_id"] for step in report["confirmed"])
    assert model_calls(runtime) == before and state_snapshot(plugin) == states


async def test_c3b_deleted_result_stays_unknown_after_restart_and_root_delete_cleans_chain(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c3b-framework-delete-restart"})
    captured = watch_episode_calls(plugin, monkeypatch)
    before = model_calls(runtime)
    created = await start(runtime, captured, "c3b-delete-start")
    episode_id = created["episode_id"]
    await command(
        runtime, f"事件 结果 {episode_id} 我的考试成绩公布了，分数是79", "c3b-delete-result"
    )
    result = captured["append_episode"][-1][-1]
    await command(runtime, "记忆 删除 " + result["step_id"], "c3b-delete-result-private")
    _, report = await inspect(runtime, captured, episode_id, "c3b-delete-query")
    assert report["status"] == "available" and report["current_state"] == "unknown"
    assert any(item["step_id"] == result["step_id"] for item in report["invalidated"])
    assert "分数是79" not in str(report)
    assert revisions(plugin, result["step_id"]) == []
    plugin = await runtime.load()
    captured = watch_episode_calls(plugin, monkeypatch)
    _, restored = await inspect(runtime, captured, episode_id, "c3b-delete-query-restart")
    assert restored["current_state"] == "unknown" and "分数是79" not in str(restored)
    await command(runtime, "记忆 删除 " + episode_id, "c3b-delete-all")
    _, absent = await inspect(runtime, captured, episode_id, "c3b-delete-query-absent")
    assert absent["status"] == "unavailable"
    assert revisions(plugin, created["step_id"]) == revisions(plugin, episode_id) == []
    assert model_calls(runtime) == before and runtime.qq_bot.calls == []
