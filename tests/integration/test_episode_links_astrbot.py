"""C3-C trusted commands on installed AstrBot, with model/QQ IO captured."""

import json

import pytest
from test_astrbot import dialogue_keys
from test_episode_memory_astrbot import command, revisions, state_snapshot
from test_evidence_query_astrbot import model_calls

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


def watch_links(plugin, monkeypatch):
    captured = {}
    for name in (
        "start_episode",
        "episode_candidates",
        "decide_episode_link",
        "episode_link",
        "episode",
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


async def start(runtime, captured, identifier, *, topic="英语考试", **scene):
    response = await command(
        runtime, f"事件 新建 {topic} | 我准备参加英语考试", identifier, **scene
    )
    result = captured["start_episode"][-1][-1]
    assert result["status"] == "created", response
    return result


async def source_memory(runtime, plugin, identifier, **scene):
    """Keep extraction at the existing Provider boundary and use the real turn writer."""
    statement = "我之前跟你说的那场英语考试已经结束了，备注私密EMBER"
    key = "event:" + identifier
    provider = runtime.providers.providers["session-model"]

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
    owner, scope = dialogue_keys(event)
    item = next(row for row in await plugin.service.memory.list(owner, scope) if row["key"] == key)
    return item


async def discover(runtime, captured, memory_id, identifier, **scene):
    response = await command(runtime, "事件 候选 " + memory_id, identifier, **scene)
    assert captured["episode_candidates"], response
    return captured["episode_candidates"][-1][-1]


async def inspect_link(runtime, captured, candidate_id, identifier, **scene):
    response = await command(runtime, "事件 关联查看 " + candidate_id, identifier, **scene)
    assert captured["episode_link"], response
    return response, captured["episode_link"][-1][-1]


async def decide(runtime, captured, item, action, identifier, **scene):
    memory_id, episode_id = item["memory_id"], item["episode_id"]
    command_name, statement = {
        "confirm": ("关联确认", f"我确认记忆 {memory_id} 属于事件 {episode_id}"),
        "reject": ("不同事件", f"我确认记忆 {memory_id} 不属于事件 {episode_id}"),
        "withdraw": ("撤销关联", f"我撤销记忆 {memory_id} 与事件 {episode_id} 的关联"),
    }[action]
    response = await command(
        runtime, f"事件 {command_name} {item['candidate_id']} {statement}", identifier, **scene
    )
    assert captured["decide_episode_link"], response
    return response, captured["decide_episode_link"][-1][-1]


async def inspect_episode(runtime, captured, episode_id, identifier, **scene):
    await command(runtime, "事件 查看 " + episode_id, identifier, **scene)
    return captured["episode"][-1][-1]


def confirmed(items):
    return [item for item in items if item["status"] == "confirmed"]


async def test_c3c_real_discovery_and_confirmation_freeze_sources_without_advancing_state(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c3c-framework-confirmation"})
    captured = watch_links(plugin, monkeypatch)
    episode = await start(runtime, captured, "c3c-confirm-root")
    source = await source_memory(runtime, plugin, "c3c-confirm-source")
    original_source = revisions(plugin, source["id"])
    before, states = model_calls(runtime), state_snapshot(plugin)
    report = await discover(runtime, captured, source["id"], "c3c-confirm-discovery")
    assert report["status"] == "available" and len(report["items"]) == 1
    item = report["items"][0]
    assert item["status"] == "possible" and item["episode_id"] == episode["episode_id"]
    assert item["source_revision_id"] == original_source[-1]["id"]
    assert item["memory_id"] == source["id"]
    origin = runtime.event("念晴 probe", message_id="identity-probe")
    owner, scope = dialogue_keys(origin)
    args, kwargs, _ = captured["episode_candidates"][-1]
    assert args[:3] == (owner, scope, source["id"])
    assert kwargs["request_event"] == json.dumps([scope, "c3c-confirm-discovery"])
    assert kwargs["run_id"] == plugin.service.run_id
    assert "EMBER" not in str(report)
    possible = await inspect_episode(runtime, captured, episode["episode_id"], "c3c-before-confirm")
    assert possible["current_state"] == "planned"
    assert confirmed(possible["associations"]["items"]) == []
    _, result = await decide(runtime, captured, item, "confirm", "c3c-confirm-real")
    assert result["status"] == "confirmed"
    _, link = await inspect_link(runtime, captured, item["candidate_id"], "c3c-confirm-query")
    assert link["status"] == "available" and link["item"]["status"] == "confirmed"
    assert link["item"]["source_revision_id"] == original_source[-1]["id"]
    assert link["item"]["decision_event"] == json.dumps([scope, "c3c-confirm-real"])
    progress = await inspect_episode(runtime, captured, episode["episode_id"], "c3c-confirm-event")
    assert len(confirmed(progress["associations"]["items"])) == 1
    assert progress["current_state"] == "planned"  # Membership is not a new reality assertion.
    assert revisions(plugin, source["id"]) == original_source
    assert model_calls(runtime) == before and runtime.qq_bot.calls == []
    assert state_snapshot(plugin) == states


async def test_c3c_two_similar_exams_require_selection_and_repeat_reject_withdraw_are_safe(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c3c-framework-two-exams"})
    captured = watch_links(plugin, monkeypatch)
    first = await start(runtime, captured, "c3c-two-a")
    second = await start(runtime, captured, "c3c-two-b")
    source = await source_memory(runtime, plugin, "c3c-two-source")
    before, states = model_calls(runtime), state_snapshot(plugin)
    report = await discover(runtime, captured, source["id"], "c3c-two-discovery")
    assert len(report["items"]) == 2
    a = next(item for item in report["items"] if item["episode_id"] == first["episode_id"])
    b = next(item for item in report["items"] if item["episode_id"] == second["episode_id"])
    assert a["status"] == b["status"] == "possible"
    _, result = await decide(runtime, captured, a, "confirm", "c3c-two-choose-a")
    assert result["status"] == "confirmed"
    frozen = revisions(plugin, a["candidate_id"])
    _, repeated = await decide(runtime, captured, a, "confirm", "c3c-two-repeat-a")
    assert repeated["status"] == "already_recorded"
    assert revisions(plugin, a["candidate_id"]) == frozen
    _, competing = await decide(runtime, captured, b, "confirm", "c3c-two-competing-b")
    assert competing["status"] in {"denied", "insufficient"}
    _, rejected = await decide(runtime, captured, b, "reject", "c3c-two-reject-b")
    assert rejected["status"] == "different"
    _, withdrawn = await decide(runtime, captured, a, "withdraw", "c3c-two-withdraw-a")
    assert withdrawn["status"] == "withdrawn"
    _, a_view = await inspect_link(runtime, captured, a["candidate_id"], "c3c-two-query-a")
    _, b_view = await inspect_link(runtime, captured, b["candidate_id"], "c3c-two-query-b")
    assert a_view["item"]["status"] == "withdrawn"
    assert b_view["item"]["status"] == "different"
    assert revisions(plugin, source["id"]) and revisions(plugin, first["episode_id"])
    assert revisions(plugin, second["episode_id"])
    assert model_calls(runtime) == before and runtime.qq_bot.calls == []
    assert state_snapshot(plugin) == states


async def test_c3c_private_candidates_and_confirmation_cannot_be_read_or_used_cross_scene(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c3c-framework-privacy"})
    captured = watch_links(plugin, monkeypatch)
    await start(runtime, captured, "c3c-private-root")
    source = await source_memory(runtime, plugin, "c3c-private-source")
    await command(runtime, "记忆 共享 " + source["id"], "c3c-private-share-source")
    before = model_calls(runtime)
    item = (await discover(runtime, captured, source["id"], "c3c-private-discover"))["items"][0]
    for index, scene in enumerate(({"group": "20001"}, {"group": "20002"}, {"sender": "10002"})):
        report = await discover(
            runtime, captured, source["id"], "c3c-private-deny-discovery-" + str(index), **scene
        )
        assert report["status"] in {"unavailable", "denied"} or report.get("items") == []
        response, inaccessible = await inspect_link(
            runtime, captured, item["candidate_id"], "c3c-private-deny-read-" + str(index), **scene
        )
        assert inaccessible["status"] == "unavailable"
        assert "EMBER" not in str(response) and "EMBER" not in str(inaccessible)
        _, denied = await decide(
            runtime, captured, item, "confirm", "c3c-private-deny-confirm-" + str(index), **scene
        )
        assert denied["status"] == "denied"
    assert model_calls(runtime) == before and runtime.qq_bot.calls == []


async def test_c3c_corrected_source_does_not_leave_a_current_confirmed_association(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c3c-framework-source-correction"})
    captured = watch_links(plugin, monkeypatch)
    episode = await start(runtime, captured, "c3c-correct-root")
    source = await source_memory(runtime, plugin, "c3c-correct-source")
    item = (await discover(runtime, captured, source["id"], "c3c-correct-discover"))["items"][0]
    await decide(runtime, captured, item, "confirm", "c3c-correct-confirm")
    before = model_calls(runtime)
    await command(
        runtime,
        f"记忆 纠正 {source['id']} 我之前记错了，参加的是数学考试",
        "c3c-correct-source-command",
    )
    _, link = await inspect_link(runtime, captured, item["candidate_id"], "c3c-correct-query")
    assert link["status"] == "unavailable" or link["item"]["status"] == "invalidated"
    report = await inspect_episode(
        runtime, captured, episode["episode_id"], "c3c-correct-event-query"
    )
    assert confirmed(report["associations"]["items"]) == []
    assert report["current_state"] == "planned"
    assert revisions(plugin, source["id"])[-1]["id"] != item["source_revision_id"]
    assert model_calls(runtime) == before and runtime.qq_bot.calls == []


async def test_c3c_confirmed_membership_survives_reload_but_privacy_delete_erases_it(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c3c-framework-delete-restart"})
    captured = watch_links(plugin, monkeypatch)
    episode = await start(runtime, captured, "c3c-restart-root")
    source = await source_memory(runtime, plugin, "c3c-restart-source")
    item = (await discover(runtime, captured, source["id"], "c3c-restart-discover"))["items"][0]
    await decide(runtime, captured, item, "confirm", "c3c-restart-confirm")
    frozen = revisions(plugin, item["candidate_id"])
    before = model_calls(runtime)
    plugin = await runtime.load()
    captured = watch_links(plugin, monkeypatch)
    _, restored = await inspect_link(runtime, captured, item["candidate_id"], "c3c-restart-query")
    assert restored["status"] == "available" and restored["item"]["status"] == "confirmed"
    assert restored["item"]["source_revision_id"] == item["source_revision_id"]
    assert revisions(plugin, item["candidate_id"]) == frozen
    await command(runtime, "记忆 删除 " + source["id"], "c3c-private-delete-source")
    response, erased = await inspect_link(
        runtime, captured, item["candidate_id"], "c3c-private-delete-query"
    )
    assert erased["status"] == "unavailable"
    assert "EMBER" not in str(response) and "EMBER" not in str(erased)
    assert revisions(plugin, source["id"]) == revisions(plugin, item["candidate_id"]) == []
    report = await inspect_episode(
        runtime, captured, episode["episode_id"], "c3c-private-delete-event-query"
    )
    assert confirmed(report["associations"]["items"]) == []
    with plugin.store._connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 8
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not conn.execute(
            "SELECT 1 FROM memory_fts WHERE memory_id=?", (item["candidate_id"],)
        ).fetchone()
    assert model_calls(runtime) == before and runtime.qq_bot.calls == []
