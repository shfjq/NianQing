"""M3-A1 local candidate inspection through pinned AstrBot, with Provider/QQ IO captured."""

import json
from copy import deepcopy

import pytest
from test_astrbot import dialogue_keys, extraction_rows
from test_episode_links_astrbot import decide, discover
from test_episode_memory_astrbot import command, revisions, start
from test_event_progress_astrbot import inspect_progress, ordinary_source, watch_progress
from test_evidence_query_astrbot import confirmed_fact

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


def provider_calls(runtime):
    return {
        identifier: {
            name: len(getattr(provider, name))
            for name in (
                "calls",
                "extraction_calls",
                "appraisal_calls",
                "planning_calls",
                "vision_calls",
            )
        }
        for identifier, provider in runtime.providers.providers.items()
    }


def state_snapshot(plugin, request_event=None):
    """Only the outer message receipt and inspection audit may change on a query."""
    with plugin.store._connect() as conn:
        tables = [
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            if not row[0].startswith("sqlite_") and row[0] not in {"events", "audit"}
        ]
        snapshot = {
            table: sorted(
                (tuple(row) for row in conn.execute(f'SELECT * FROM "{table}"')), key=repr
            )
            for table in tables
        }
        snapshot["events"] = [
            tuple(row)
            for row in conn.execute(
                "SELECT * FROM events WHERE ? IS NULL OR id!=? ORDER BY id",
                (request_event, request_event),
            )
        ]
        return snapshot


def watch_candidates(plugin, monkeypatch):
    captured = []
    original = plugin.service.memory.candidates

    async def inspect(*args, **kwargs):
        with plugin.store._connect() as conn:
            event = conn.execute(
                "SELECT * FROM events WHERE id=?", (kwargs["request_event"],)
            ).fetchone()
        result = await original(*args, **kwargs)
        captured.append((args, kwargs, dict(event) if event is not None else None, result))
        return result

    monkeypatch.setattr(plugin.service.memory, "candidates", inspect)
    return captured


async def query(runtime, plugin, captured, text, identifier, **scene):
    calls = provider_calls(runtime)
    qq_calls = deepcopy(runtime.qq_bot.calls)
    event = runtime.event("念晴 " + text, message_id=identifier, **scene)
    owner, scope = dialogue_keys(event)
    request_event = json.dumps([scope, identifier])
    snapshot = state_snapshot(plugin, request_event)
    before = len(captured)
    response = await runtime.dispatch(event)
    assert len(captured) == before + 1, response
    args, kwargs, request, report = captured[-1]
    assert args[:2] == (owner, scope)
    assert kwargs["request_event"] == request_event
    assert kwargs["run_id"] == plugin.service.run_id
    assert request is not None
    assert (request["actor"], request["scope"], request["run_id"], request["status"]) == (
        owner,
        scope,
        plugin.service.run_id,
        "processing",
    )
    assert report["read_only"] is True and report["local_only"] is True
    assert type(report["epoch"]) is int
    assert isinstance(report["coverage"], str) and report["coverage"]
    assert type(report["truncated"]) is bool
    assert isinstance(report["metrics"], dict)
    assert len(report["items"]) <= 10 and len(report["events"]) <= 20
    for item in report["items"]:
        assert item["memory_id"] and item["revision_id"]
        assert item["status"] in {
            "current_fact",
            "background_event",
            "pending",
            "conflict",
            "invalidated",
            "historical",
            "corrected",
        }
        assert set(item["relevance_sources"]) <= {
            "keyword",
            "person",
            "event",
            "time",
            "history_keyword",
        }
        assert item["relevance_sources"]
        assert isinstance(item["role"], str) and item["role"]
        assert isinstance(item["coverage"], str) and item["coverage"]
        assert all(
            type(item[name]) is bool
            for name in ("eligible", "supports_current", "conflict", "pending", "gap", "truncated")
        )
        snippet = item["snippet"]
        assert snippet is None or (
            isinstance(snippet, str)
            and len(snippet) <= 240
            and all(ord(character) >= 32 for character in snippet)
        )
    assert state_snapshot(plugin, request_event) == snapshot
    assert provider_calls(runtime) == calls and runtime.qq_bot.calls == qq_calls
    with plugin.store._connect() as conn:
        assert (
            conn.execute("SELECT status FROM events WHERE id=?", (request_event,)).fetchone()[0]
            == "generated"
        )
    return response, report


def argument(captured, name, default=None):
    args, kwargs, _, _ = captured[-1]
    return args[2] if name == "query" and len(args) > 2 else kwargs.get(name, default)


def item_for(report, memory_id, revision_id=None):
    return next(
        item
        for item in report["items"]
        if item["memory_id"] == memory_id
        and (revision_id is None or item["revision_id"] == revision_id)
    )


async def test_m3a1_keyword_uses_real_extraction_and_processing_context_without_model_or_replay(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    assert runtime.version == "4.29.4"
    plugin = await runtime.load({"data_path": "m3a1-framework-keyword"})
    prepare = plugin.service.memory.prepare.__func__
    captured = watch_candidates(plugin, monkeypatch)
    provider = runtime.providers.providers["session-model"]
    provider.extractor = extraction_rows
    introduced = runtime.event("念晴 我喜欢喝乌龙茶", message_id="m3a1-keyword-source")
    await runtime.dispatch(introduced)
    owner, scope = dialogue_keys(introduced)
    memory = next(
        row
        for row in await plugin.service.memory.list(owner, scope)
        if row["key"] == "preference:饮品"
    )
    assert len(provider.calls) == len(provider.extraction_calls) == 1
    assert captured == []  # The existing automatic recall path does not call candidates.
    response, report = await query(
        runtime, plugin, captured, "记忆 检索 乌龙茶", "m3a1-keyword-inspect"
    )
    assert report["status"] == "available"
    item = item_for(report, memory["id"], revisions(plugin, memory["id"])[-1]["id"])
    assert item["status"] == "current_fact" and "乌龙茶" in item["snippet"]
    assert "keyword" in item["relevance_sources"]
    assert item["episode_ids"] == item["event_context_ids"] == []
    assert report["events"] == [] and memory["id"] in str(response)
    assert argument(captured, "query") == "乌龙茶"
    assert plugin.service.memory.prepare.__func__ is prepare
    before = len(captured)
    calls, snapshot = provider_calls(runtime), state_snapshot(plugin)
    assert await command(runtime, "记忆 检索 乌龙茶", "m3a1-keyword-inspect") == []
    assert len(captured) == before and provider_calls(runtime) == calls
    assert state_snapshot(plugin) == snapshot and runtime.qq_bot.calls == []


async def test_m3a1_person_event_and_inclusive_time_commands_forward_only_trusted_filters(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m3a1-framework-filters"})
    provider = runtime.providers.providers["session-model"]
    provider.extractor = extraction_rows
    introduced = runtime.event("念晴 我的爱好是木工", message_id="m3a1-filter-person")
    await runtime.dispatch(introduced)
    owner, scope = dialogue_keys(introduced)
    fact = next(
        row for row in await plugin.service.memory.list(owner, scope) if row["key"] == "hobby:木工"
    )
    episodes = watch_progress(plugin, monkeypatch)
    first = await start(
        runtime,
        episodes,
        "m3a1-filter-day",
        topic="英语考试",
        statement="[2026-11-01] 我准备参加英语考试",
    )
    episode_id = first["episode_id"]
    instant = "2026-11-05T10:00:00+08:00"
    await command(
        runtime,
        f"事件 进展 {episode_id} [{instant}] 我正在参加考试",
        "m3a1-filter-instant",
    )
    second = episodes["append_episode"][-1][-1]
    captured = watch_candidates(plugin, monkeypatch)
    _, report = await query(
        runtime, plugin, captured, "记忆 检索人物 木工", "m3a1-filter-person-inspect"
    )
    assert argument(captured, "person_id") == owner
    assert argument(captured, "query") == "木工"
    assert "person" in item_for(report, fact["id"])["relevance_sources"]
    _, report = await query(
        runtime,
        plugin,
        captured,
        "记忆 检索事件 " + episode_id + " 英语 考试",
        "m3a1-filter-event-inspect",
    )
    assert tuple(argument(captured, "episode_ids")) == (episode_id,)
    assert argument(captured, "query") == "英语 考试"
    assert "event" in item_for(report, first["step_id"])["relevance_sources"]
    assert episode_id in item_for(report, second["step_id"])["episode_ids"]
    _, day = await query(
        runtime,
        plugin,
        captured,
        "记忆 检索时间 2026-11-01 2026-11-01",
        "m3a1-filter-day-inspect",
    )
    assert argument(captured, "since") == argument(captured, "until") == "2026-11-01"
    assert "time" in item_for(day, first["step_id"])["relevance_sources"]
    assert all(item["memory_id"] != second["step_id"] for item in day["items"])
    _, exact = await query(
        runtime,
        plugin,
        captured,
        f"记忆 检索时间 {instant} {instant}",
        "m3a1-filter-instant-inspect",
    )
    assert argument(captured, "since") == argument(captured, "until") == instant
    timed = item_for(exact, second["step_id"])
    assert "time" in timed["relevance_sources"] and timed["event_time"]["precision"] == "instant"
    assert all(item["memory_id"] != first["step_id"] for item in exact["items"])


async def test_m3a1_event_candidates_preserve_c3_conflicts_unknown_time_and_confirmed_membership(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m3a1-framework-progress"})
    episodes = watch_progress(plugin, monkeypatch)
    first = await start(
        runtime,
        episodes,
        "m3a1-progress-start",
        topic="英语考试",
        statement="[2026-11-01] 我准备参加英语考试",
    )
    episode_id = first["episode_id"]
    scores = []
    for score in (90, 85):
        await command(
            runtime,
            f"事件 结果 {episode_id} [2026-11-10] 我的考试成绩是{score}分",
            "m3a1-progress-score-" + str(score),
        )
        scores.append(episodes["append_episode"][-1][-1])
    await command(runtime, f"事件 进展 {episode_id} 我正在复习考试", "m3a1-progress-unknown")
    unknown = episodes["append_episode"][-1][-1]
    source = await ordinary_source(
        runtime,
        plugin,
        "我的英语考试已经结束了，备注私密EMBER",
        "m3a1-progress-source",
    )
    link = (await discover(runtime, episodes, source["id"], "m3a1-progress-discover"))["items"][0]
    _, decision = await decide(runtime, episodes, link, "confirm", "m3a1-progress-confirm")
    assert decision["status"] == "confirmed"
    _, expected = await inspect_progress(
        runtime, episodes, episode_id, "m3a1-progress-direct-inspection"
    )
    captured = watch_candidates(plugin, monkeypatch)
    _, report = await query(
        runtime, plugin, captured, "记忆 检索事件 " + episode_id, "m3a1-progress-inspection"
    )
    event = next(item for item in report["events"] if item["episode_id"] == episode_id)
    progress = event["progress"]
    assert progress == expected["progress"]
    assert progress["result_status"] == "conflict" and progress["current_state"] == "unknown"
    assert all(item["revision_id"] in str(progress["conflicts"]) for item in scores)
    assert unknown["step_id"] in progress["timeline"]["unknown_time"]
    assert "EMBER" not in str(progress)
    assert link["source_revision_id"] in str(progress["entries"])
    source_item = item_for(report, source["id"], link["source_revision_id"])
    assert episode_id in source_item["episode_ids"]
    assert "event" in source_item["relevance_sources"]


async def test_m3a1_history_is_metadata_only_scene_bound_and_erased_after_real_reload(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m3a1-framework-history"})
    provider = runtime.providers.providers["session-model"]
    provider.extractor = extraction_rows
    introduced = runtime.event("念晴 我喜欢喝乌龙茶", message_id="m3a1-history-before")
    await runtime.dispatch(introduced)
    owner, scope = dialogue_keys(introduced)
    memory = next(
        row
        for row in await plugin.service.memory.list(owner, scope)
        if row["key"] == "preference:饮品"
    )
    old_revision = revisions(plugin, memory["id"])[-1]["id"]
    await command(runtime, "我现在喜欢喝咖啡", "m3a1-history-after")
    current_revision = revisions(plugin, memory["id"])[-1]["id"]
    await command(runtime, "记忆 共享 " + memory["id"], "m3a1-history-share")
    captured = watch_candidates(plugin, monkeypatch)
    _, current = await query(
        runtime, plugin, captured, "记忆 检索 乌龙茶", "m3a1-history-current-only"
    )
    assert all(item["revision_id"] != old_revision for item in current["items"])
    response, history = await query(
        runtime, plugin, captured, "记忆 检索历史 乌龙茶", "m3a1-history-inspect"
    )
    assert argument(captured, "include_history") is True
    historical = item_for(history, memory["id"], old_revision)
    assert historical["status"] == "historical" and historical["snippet"] is None
    assert "history_keyword" in historical["relevance_sources"]
    assert "我喜欢喝乌龙茶" not in str(history) and "我喜欢喝乌龙茶" not in str(response)
    for index, scene in enumerate(({"group": "20001"}, {"group": "20002"}, {"sender": "10002"})):
        for mode, topic in (("检索", "咖啡"), ("检索历史", "乌龙茶")):
            response, denied = await query(
                runtime,
                plugin,
                captured,
                f"记忆 {mode} {topic}",
                f"m3a1-history-deny-{index}-{mode}",
                **scene,
            )
            assert denied["items"] == denied["events"] == []
            assert all(
                marker not in str(denied) and marker not in str(response)
                for marker in ("我喜欢喝乌龙茶", "我现在喜欢喝咖啡", old_revision, current_revision)
            )
    calls = provider_calls(runtime)
    plugin = await runtime.load()
    captured = watch_candidates(plugin, monkeypatch)
    _, restored = await query(
        runtime, plugin, captured, "记忆 检索历史 乌龙茶", "m3a1-history-restored"
    )
    assert item_for(restored, memory["id"], old_revision)["snippet"] is None
    await command(runtime, "记忆 删除 " + memory["id"], "m3a1-history-delete")
    assert revisions(plugin, memory["id"]) == []
    plugin = await runtime.load()
    captured = watch_candidates(plugin, monkeypatch)
    response, erased = await query(
        runtime, plugin, captured, "记忆 检索历史 乌龙茶", "m3a1-history-erased"
    )
    assert erased["items"] == erased["events"] == []
    assert old_revision not in str(erased) and old_revision not in str(response)
    assert provider_calls(runtime) == calls and runtime.qq_bot.calls == []


async def test_m3a1_source_withdrawal_removes_hard_dependencies_and_does_not_replay_them(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m3a1-framework-withdrawal"})
    _, _, claim, fact = await confirmed_fact(runtime, plugin, "m3a1-withdrawal")
    fact_revision = revisions(plugin, fact)[-1]["id"]
    captured = watch_candidates(plugin, monkeypatch)
    _, before = await query(runtime, plugin, captured, "记忆 检索 上海", "m3a1-withdrawal-before")
    assert item_for(before, fact, fact_revision)["status"] == "current_fact"
    calls = provider_calls(runtime)
    await command(runtime, "记忆 撤销来源 " + claim, "m3a1-withdrawal-source")
    assert revisions(plugin, claim) == revisions(plugin, fact) == []
    for mode in ("检索", "检索历史"):
        response, report = await query(
            runtime,
            plugin,
            captured,
            f"记忆 {mode} 上海",
            "m3a1-withdrawal-after-" + mode,
        )
        assert report["items"] == report["events"] == []
        assert all(
            marker not in str(report) and marker not in str(response)
            for marker in (fact, claim, fact_revision, "我现在住在上海")
        )
    snapshot = state_snapshot(plugin)
    assert await command(runtime, "我可能准备搬到上海", "m3a1-withdrawal-candidate") == []
    assert provider_calls(runtime) == calls and state_snapshot(plugin) == snapshot
    assert runtime.qq_bot.calls == []
