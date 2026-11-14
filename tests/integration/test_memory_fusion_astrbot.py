"""M3-A2-B controlled recall through pinned AstrBot; Provider/QQ IO is captured."""

import asyncio
import json

import pytest
from test_astrbot import dialogue_keys, extraction_rows
from test_episode_memory_astrbot import command, start
from test_event_progress_astrbot import watch_progress
from test_evidence_query_astrbot import confirmed_fact, head
from test_memory_candidates_astrbot import argument, item_for, provider_calls, watch_candidates
from test_prepare_safety_astrbot import assert_uncommitted, introduce

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


def watch_prepare(plugin, monkeypatch):
    captured = []
    original = plugin.service.memory.prepare

    async def inspect(*args, **kwargs):
        context = await original(*args, **kwargs)
        captured.append((args, kwargs, context))
        return context

    monkeypatch.setattr(plugin.service.memory, "prepare", inspect)
    return captured


def fusion_payload(context):
    payload = json.loads(context.memory_prompt[context.memory_prompt.index("{") :])
    assert {"facts", "evidence", "events", "coverage", "truncated"} <= payload.keys()
    assert isinstance(payload["coverage"], str) and payload["coverage"]
    assert type(payload["truncated"]) is bool
    return payload


async def hobby(runtime, plugin, identifier):
    provider = runtime.providers.providers["session-model"]
    provider.extractor = extraction_rows
    provider.responder = lambda call: "本地正常回复。"
    event = runtime.event("念晴 我的爱好是木工", message_id=identifier)
    assert await runtime.dispatch(event) == ["本地正常回复。"]
    owner, scope = dialogue_keys(event)
    memory = next(
        row for row in await plugin.service.memory.list(owner, scope) if row["key"] == "hobby:木工"
    )
    return provider, owner, scope, memory


async def test_m3a2b_default_disabled_preserves_legacy_prepare_and_real_provider(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    assert runtime.version == "4.29.4"
    plugin = await runtime.load({"data_path": "m3a2b-framework-default"})
    assert plugin.settings.memory_fusion_enabled is False
    assert plugin.settings.memory_fusion_max_chars == 4000
    provider, owner, scope, memory = await introduce(runtime, plugin, "m3a2b-default-source")
    captured = watch_candidates(plugin, monkeypatch)
    legacy = await plugin.service.memory.prepare(owner, scope, "乌龙茶")
    explicit = await plugin.service.memory.prepare(owner, scope, "乌龙茶", fuse=False)
    assert legacy.memory_prompt == explicit.memory_prompt
    assert legacy.memories == explicit.memories
    assert legacy.history == explicit.history
    assert memory["id"] in legacy.memory_prompt
    assert await runtime.dispatch(
        runtime.event("念晴 乌龙茶", message_id="m3a2b-default-query")
    ) == ["本地正常回复。"]
    assert legacy.memory_prompt in provider.calls[-1]["system_prompt"]
    assert "我喜欢喝乌龙茶" in str(provider.calls[-1]["contexts"])
    assert captured == [] and runtime.qq_bot.calls == []


async def test_m3a2b_enabled_real_turn_forwards_trusted_routes_and_bounded_prompt(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "m3a2b-framework-routes", "memory_fusion_enabled": True}
    )
    provider, owner, scope, memory = await introduce(runtime, plugin, "m3a2b-routes-source")
    episodes = watch_progress(plugin, monkeypatch)
    first = await start(
        runtime,
        episodes,
        "m3a2b-routes-start",
        topic="英语考试",
        statement="[2026-11-01] 我准备参加英语考试",
    )
    captured = watch_candidates(plugin, monkeypatch)
    prepares = watch_prepare(plugin, monkeypatch)
    prompts = ("乌龙茶", "聊聊事件 " + first["episode_id"], "聊聊 2026-11-01")
    for index, prompt in enumerate(prompts):
        identifier = f"m3a2b-routes-query-{index}"
        event = runtime.event("念晴 " + prompt, message_id=identifier)
        assert await runtime.dispatch(event) == ["本地正常回复。"]
        assert len(captured) == len(prepares) == index + 1
        args, kwargs, request, report = captured[-1]
        assert args[:2] == dialogue_keys(event) == (owner, scope)
        assert kwargs["request_event"] == json.dumps([scope, identifier])
        assert kwargs["run_id"] == plugin.service.run_id
        assert prepares[-1][1]["request_event"] == kwargs["request_event"]
        assert prepares[-1][1]["run_id"] == kwargs["run_id"]
        assert (request["actor"], request["scope"], request["run_id"], request["status"]) == (
            owner,
            scope,
            plugin.service.run_id,
            "processing",
        )
        context = prepares[-1][-1]
        assert context.retrieval["status"] == "fused"
        payload = fusion_payload(context)
        assert all(fact["revision_id"] for fact in payload["facts"])
        assert len(context.memory_prompt) <= plugin.settings.memory_fusion_max_chars
        call = provider.calls[-1]
        assert context.memory_prompt in call["system_prompt"]
        assert "我喜欢喝乌龙茶" in str(call["contexts"])
        if index == 0:
            assert "乌龙茶" in argument(captured, "query").split()
            assert item_for(report, memory["id"])["fact_eligible"] is True
            assert any(fact["id"] == memory["id"] for fact in payload["facts"])
            assert any(fact["id"] == memory["id"] for fact in context.memories)
            assert "我喜欢喝乌龙茶" in call["system_prompt"]
        else:
            assert argument(captured, "query") == ""
            assert any(item["episode_id"] == first["episode_id"] for item in payload["events"])
            assert first["revision_id"] in str(payload["evidence"])
            assert memory["id"] not in context.memory_prompt
            if index == 1:
                assert tuple(kwargs["episode_ids"]) == (first["episode_id"],)
            else:
                assert kwargs["since"] == kwargs["until"] == "2026-11-01"
    assert len(provider.calls) == len(provider.extraction_calls) == 4
    assert runtime.qq_bot.calls == []


async def test_m3a2b_person_route_adds_current_person_without_keyword_match(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "m3a2b-framework-person", "memory_fusion_enabled": True}
    )
    provider, owner, scope, memory = await hobby(runtime, plugin, "m3a2b-person-source")
    legacy = await plugin.service.memory.prepare(owner, scope, "我是谁", fuse=False)
    assert memory["id"] not in legacy.memory_prompt
    captured = watch_candidates(plugin, monkeypatch)
    prepares = watch_prepare(plugin, monkeypatch)
    assert await command(runtime, "我是谁", "m3a2b-person-query") == ["本地正常回复。"]
    candidate = item_for(captured[-1][-1], memory["id"])
    assert "person" in candidate["relevance_sources"]
    assert "keyword" not in candidate["relevance_sources"]
    context = prepares[-1][-1]
    assert any(fact["id"] == memory["id"] for fact in context.memories)
    assert memory["content"] in context.memory_prompt
    assert context.memory_prompt in provider.calls[-1]["system_prompt"]
    assert runtime.qq_bot.calls == []


async def test_m3a2b_c3_conflict_reaches_provider_as_metadata_without_fact_text(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "m3a2b-framework-conflict", "memory_fusion_enabled": True}
    )
    provider = runtime.providers.providers["session-model"]
    provider.responder = lambda call: "本地正常回复。"
    episodes = watch_progress(plugin, monkeypatch)
    first = await start(
        runtime,
        episodes,
        "m3a2b-conflict-start",
        topic="英语考试",
        statement="[2026-11-01] 我准备参加英语考试",
    )
    scores = []
    for score in (90, 85):
        await command(
            runtime,
            f"事件 结果 {first['episode_id']} [2026-11-10] 我的考试成绩是{score}分",
            f"m3a2b-conflict-score-{score}",
        )
        scores.append(episodes["append_episode"][-1][-1])
    prepares = watch_prepare(plugin, monkeypatch)
    assert await command(
        runtime, "帮我看看事件 " + first["episode_id"], "m3a2b-conflict-query"
    ) == ["本地正常回复。"]
    context = prepares[-1][-1]
    payload = fusion_payload(context)
    event = next(item for item in payload["events"] if item["episode_id"] == first["episode_id"])
    assert event["current_state"] == "unknown" and event["result_status"] == "conflict"
    assert all(
        score["step_id"] not in {fact["id"] for fact in context.memories} for score in scores
    )
    assert all(score["revision_id"] in str(payload["evidence"]) for score in scores)
    assert "conflict" in str(payload["evidence"])
    assert all(
        statement not in context.memory_prompt
        for statement in ("我的考试成绩是90分", "我的考试成绩是85分")
    )
    assert context.memory_prompt in provider.calls[-1]["system_prompt"]
    assert provider.calls[-1]["contexts"] == []
    assert len(provider.calls) == len(provider.extraction_calls) == 1
    assert runtime.qq_bot.calls == []


@pytest.mark.parametrize("invalidated", ["new_c3_conflict", "withdrawn_c2_support"])
async def test_m3a2b_provider_selection_await_rechecks_evidence_without_epoch_change(
    loaded_plugin, monkeypatch, invalidated
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "m3a2b-framework-race-" + invalidated, "memory_fusion_enabled": True}
    )
    provider = runtime.providers.providers["session-model"]
    provider.responder = lambda call: "本地正常回复。"
    if invalidated == "new_c3_conflict":
        episodes = watch_progress(plugin, monkeypatch)
        first = await start(runtime, episodes, "m3a2b-race-start", topic="英语考试")
        episode_id = first["episode_id"]
        await command(
            runtime,
            f"事件 结果 {episode_id} [2026-11-10] 我的考试成绩是90分",
            "m3a2b-race-score-90",
        )
        owner, scope = dialogue_keys(runtime.event("念晴 probe"))
        query = "帮我看看事件 " + episode_id
    else:
        owner, scope, _, fact = await confirmed_fact(runtime, plugin, "m3a2b-race-c2")
        revision = head(plugin, fact)
        query = "上海"
    with plugin.store._connect() as conn:
        epoch = plugin.service.memory._epoch(conn, owner)
    prepares = watch_prepare(plugin, monkeypatch)
    selected, release = asyncio.Event(), asyncio.Event()
    original = runtime.context.get_current_chat_provider_id

    async def select_provider(origin):
        selected.set()
        await release.wait()
        return await original(origin)

    monkeypatch.setattr(runtime.context, "get_current_chat_provider_id", select_provider)
    before = provider_calls(runtime)
    event = runtime.event("念晴 " + query, message_id="m3a2b-race-query")
    task = asyncio.create_task(runtime.dispatch(event))
    try:
        await asyncio.wait_for(selected.wait(), timeout=10)
        assert prepares[-1][-1].retrieval["status"] == "fused"
        if invalidated == "new_c3_conflict":
            mutation = "m3a2b-race-score-85"
            assert await plugin.store.claim(mutation, scope, owner, plugin.service.run_id)
            result = await plugin.service.memory.append_episode(
                owner,
                scope,
                episode_id,
                "我的考试成绩是85分",
                request_event=mutation,
                run_id=plugin.service.run_id,
                kind="result",
                when="2026-11-10",
            )
            assert result["status"] == "recorded"
            await plugin.store.finish(mutation, "generated", "integration_race_source")
        else:
            assert any(row["id"] == fact for row in prepares[-1][-1].memories)
            with plugin.store._connect() as conn:
                changed = conn.execute(
                    "UPDATE memory_associations SET status='withdrawn' "
                    "WHERE target_revision=? AND relation_type='supports' AND status='active'",
                    (revision,),
                )
                assert changed.rowcount > 0
        with plugin.store._connect() as conn:
            assert plugin.service.memory._epoch(conn, owner) == epoch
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
    assert runtime.qq_bot.calls == []


@pytest.mark.parametrize("failure", ["budget", "exception", "malformed"])
async def test_m3a2b_candidate_failure_empties_long_term_context_and_keeps_history(
    loaded_plugin, monkeypatch, failure
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "m3a2b-framework-fallback-" + failure, "memory_fusion_enabled": True}
    )
    provider, _, _, memory = await introduce(runtime, plugin, "m3a2b-fallback-source")
    original = plugin.service.memory.candidates
    calls = []

    async def broken(*args, **kwargs):
        calls.append((args, kwargs))
        if failure == "exception":
            raise RuntimeError("FUSION-UNTRUSTED-ERROR")
        if failure == "malformed":
            return {"status": "available", "items": [{"snippet": "FUSION-UNTRUSTED-TEXT"}]}
        report = await original(*args, **kwargs)
        return {
            **report,
            "status": "budget_exhausted",
            "items": [],
            "events": [],
            "truncated": True,
        }

    monkeypatch.setattr(plugin.service.memory, "candidates", broken)
    prepares = watch_prepare(plugin, monkeypatch)
    assert await command(runtime, "乌龙茶", "m3a2b-fallback-query") == ["本地正常回复。"]
    assert len(calls) == 1
    context = prepares[-1][-1]
    assert context.retrieval["status"] == "fallback_empty"
    assert context.memories == []
    assert memory["id"] not in context.memory_prompt
    assert "乌龙茶" not in context.memory_prompt
    assert "FUSION-UNTRUSTED" not in str(provider.calls[-1])
    assert "我喜欢喝乌龙茶" in str(provider.calls[-1]["contexts"])
    assert "本地正常回复。" in str(provider.calls[-1]["contexts"])
    assert len(provider.calls) == len(provider.extraction_calls) == 2
    assert runtime.qq_bot.calls == []


async def test_m3a2b_disabling_switch_restores_keyword_only_legacy_turn(loaded_plugin, monkeypatch):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "m3a2b-framework-switch", "memory_fusion_enabled": True}
    )
    provider, _, _, memory = await hobby(runtime, plugin, "m3a2b-switch-source")
    captured = watch_candidates(plugin, monkeypatch)
    prepares = watch_prepare(plugin, monkeypatch)
    assert await command(runtime, "我是谁", "m3a2b-switch-enabled") == ["本地正常回复。"]
    assert len(captured) == 1
    assert memory["id"] in provider.calls[-1]["system_prompt"]
    plugin.settings.memory_fusion_enabled = False
    assert await command(runtime, "我是谁", "m3a2b-switch-disabled") == ["本地正常回复。"]
    assert len(captured) == 1
    context = prepares[-1][-1]
    assert context.retrieval["status"] == "legacy"
    assert context.memories == []
    assert memory["id"] not in provider.calls[-1]["system_prompt"]
    assert memory["content"] not in provider.calls[-1]["system_prompt"]
    assert "我的爱好是木工" in str(provider.calls[-1]["contexts"])
    assert runtime.qq_bot.calls == []
