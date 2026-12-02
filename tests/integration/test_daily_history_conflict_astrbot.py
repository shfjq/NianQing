"""Default daily history/conflict context on pinned AstrBot and synthetic QQ/Provider.

The local Provider supplies fixtures after inspecting actual inputs. These checks
verify evidence delivery and safe send behavior, not real-model naturalness.
No author-review case, sealed answer or real account is used.
"""

import asyncio
import importlib
import json

import pytest
from test_astrbot import dialogue_keys, qq_message
from test_daily_memory_acceptance_astrbot import (
    actual_context,
    chat_host,
    preference,
    send,
    trace,
)
from test_dialogue_reads_astrbot import event_key, reads
from test_evidence_query_astrbot import head
from test_memory_fusion_astrbot import watch_prepare

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]

HISTORY = "我的饮品偏好前后有什么变化？"
PENDING = "我的居住地有哪些未确认的说法？"
OLD = "我喜欢喝茉莉花茶"
NEW = "我现在喜欢喝柠檬茶"


@pytest.fixture
def trace_property(request):
    return lambda name, value: request.node.user_properties.append((name, value))


def review_context(plugin, captured, call):
    context = captured[-1][-1]
    assert context.retrieval["status"] == "legacy"
    report = context.retrieval.get("daily_review")
    assert isinstance(report, dict), (
        "Default chat did not deliver the requested history/conflict evidence"
    )
    assert report["coverage"] == "bounded_same_scene" and type(report["truncated"]) is bool
    package = plugin.service.memory.__class__.__module__.rsplit(".", 1)[0]
    header = importlib.import_module(package + ".memory_review").HEADER
    assert header in call["system_prompt"]
    encoded = context.memory_prompt.split(header, 1)[1]
    delivered, _ = json.JSONDecoder().raw_decode(encoded.lstrip())
    assert delivered == report
    assert context.memory_prompt in call["system_prompt"]
    for item in report["items"]:
        assert item["memory_id"] and item["revision_id"] and item["source_event"]
        assert item["supports_current"] is False
        assert item["status"] in {"historical", "corrected", "pending"}
    return context, report


def supplemental_pairs(report):
    return {(r["memory_id"], r["revision_id"], r["source_event"]) for r in report["items"]}


def assert_registered(plugin, event, report):
    recorded = {
        (r["memory_id"], r["revision_id"], r["source_event"])
        for r in reads(plugin, event)["dialogue_memory_reads"]
    }
    assert supplemental_pairs(report) <= recorded


async def changed_drink(runtime, plugin, pipeline, prefix):
    introduced, _, _ = await send(runtime, pipeline, OLD, prefix)
    memory = await preference(plugin, introduced)
    revision = head(plugin, memory["id"])
    await send(runtime, pipeline, NEW, prefix + 1)
    assert head(plugin, memory["id"]) != revision
    return introduced, memory, revision


async def test_daily_review_explicit_history_delivers_old_and_current_exact_versions(
    loaded_plugin, monkeypatch, trace_property
):
    runtime, plugin, provider, pipeline = await chat_host(loaded_plugin, "review-history", turns=0)
    introduced, memory, old_revision = await changed_drink(runtime, plugin, pipeline, 420101)
    captured = watch_prepare(plugin, monkeypatch)
    provider.responder = lambda call: "你以前提过茉莉花茶，后来改说喜欢柠檬茶。"
    event, call, response = await send(runtime, pipeline, HISTORY, 420103)
    _, report = review_context(plugin, captured, call)
    old = next(item for item in report["items"] if item["revision_id"] == old_revision)
    assert old["memory_id"] == memory["id"] and old["text"] == OLD
    assert old["status"] == "historical" and old["revision_status"] == "superseded"
    assert old["source_event"] == event_key(introduced)
    assert NEW in call["system_prompt"] and call["contexts"] == []
    assert_registered(plugin, event, report)
    trace(trace_property, "history", call, response)


async def test_daily_review_current_question_does_not_promote_old_preference(
    loaded_plugin, monkeypatch, trace_property
):
    runtime, plugin, provider, pipeline = await chat_host(loaded_plugin, "review-current", turns=0)
    await changed_drink(runtime, plugin, pipeline, 420111)
    captured = watch_prepare(plugin, monkeypatch)
    provider.responder = lambda call: "你最近说喜欢柠檬茶。"
    _, call, response = await send(runtime, pipeline, "我现在喜欢什么饮品？", 420113)
    context = captured[-1][-1]
    assert not context.retrieval.get("daily_review", {}).get("items")
    assert NEW in call["system_prompt"] and OLD not in actual_context(call)
    trace(trace_property, "history", call, response)


async def test_daily_review_explicit_correction_never_reintroduces_old_error_body(
    loaded_plugin, monkeypatch, trace_property
):
    runtime, plugin, provider, pipeline = await chat_host(
        loaded_plugin, "review-correction", turns=0
    )
    first, _, _ = await send(runtime, pipeline, "我现在住在徐州", 420121)
    actor, scope = dialogue_keys(first)
    memory = next(
        r for r in await plugin.service.memory.list(actor, scope) if r["key"] == "residence"
    )
    old_revision = head(plugin, memory["id"])
    await send(runtime, pipeline, "我从来没在徐州住过，我现在住在南通", 420122)
    captured = watch_prepare(plugin, monkeypatch)
    provider.responder = lambda call: "你纠正过旧记录，后来明确说住在南通。"
    event, call, response = await send(runtime, pipeline, "我之前的居住地记录更正过什么？", 420123)
    _, report = review_context(plugin, captured, call)
    corrected = next(item for item in report["items"] if item["revision_id"] == old_revision)
    assert corrected["status"] == corrected["revision_status"] == "corrected"
    assert corrected["text"] is None
    assert "我现在住在徐州" not in actual_context(call)
    assert "我现在住在南通" in call["system_prompt"]
    assert_registered(plugin, event, report)
    trace(trace_property, "history", call, response)


async def test_daily_review_unknown_event_time_stays_unknown_in_history(
    loaded_plugin, monkeypatch, trace_property
):
    runtime, plugin, provider, pipeline = await chat_host(
        loaded_plugin, "review-unknown-time", turns=0
    )
    await changed_drink(runtime, plugin, pipeline, 420131)
    captured = watch_prepare(plugin, monkeypatch)
    provider.responder = lambda call: "我能看出前后说法的变化，具体改变日期没有记录。"
    _, call, response = await send(runtime, pipeline, HISTORY, 420133)
    _, report = review_context(plugin, captured, call)
    with plugin.store._connect() as conn:
        for item in report["items"]:
            exact = conn.execute(
                "SELECT * FROM memory_revisions WHERE id=?", (item["revision_id"],)
            ).fetchone()
            assert item["event_time_start"] is None and item["event_time_end"] is None
            for field in ("asserted_at", "received_at", "recorded_at", "valid_from", "valid_to"):
                assert item[field] == exact[field]
    trace(trace_property, "history", call, response)


async def test_daily_review_conflicting_third_party_claims_keep_original_qualifiers(
    loaded_plugin, monkeypatch, trace_property
):
    runtime, plugin, provider, pipeline = await chat_host(
        loaded_plugin, "review-conflicts", turns=0
    )
    a = "别人说我住在镇江，这个消息没有确认"
    b = "有人说我住在扬州，我也没有确认"
    first, _, _ = await send(runtime, pipeline, a, 420201)
    await send(runtime, pipeline, b, 420202)
    captured = watch_prepare(plugin, monkeypatch)
    provider.responder = lambda call: "有镇江和扬州两种转述，都还没确认。"
    event, call, response = await send(runtime, pipeline, PENDING, 420203)
    context, report = review_context(plugin, captured, call)
    pending = [r for r in report["items"] if r["status"] == "pending"]
    assert {r["text"] for r in pending} == {a, b}
    assert all(r["source_kind"] == "third_party" and r["epistemic"] == "inferred" for r in pending)
    assert context.memories == [] and call["contexts"] == []
    assert_registered(plugin, event, report)
    assert dialogue_keys(first)[0] == dialogue_keys(event)[0]
    trace(trace_property, "conflict", call, response)


async def test_daily_review_possible_plan_does_not_replace_current_fact(
    loaded_plugin, monkeypatch, trace_property
):
    runtime, plugin, provider, pipeline = await chat_host(loaded_plugin, "review-plan", turns=0)
    await send(runtime, pipeline, "我现在住在常州", 420211)
    plan = "我可能明年搬到福州，还没定"
    await send(runtime, pipeline, plan, 420212)
    captured = watch_prepare(plugin, monkeypatch)
    provider.responder = lambda call: "你说现在住常州，去福州只是未定的计划。"
    event, call, response = await send(runtime, pipeline, PENDING, 420213)
    context, report = review_context(plugin, captured, call)
    assert any(r["status"] == "pending" and r["text"] == plan for r in report["items"])
    assert any("常州" in r["content"] for r in context.memories)
    assert not any("福州" in r["content"] for r in context.memories)
    assert_registered(plugin, event, report)
    trace(trace_property, "conflict", call, response)


async def test_daily_review_repeated_claim_never_becomes_independent_confirmed_fact(
    loaded_plugin, monkeypatch, trace_property
):
    runtime, plugin, provider, pipeline = await chat_host(
        loaded_plugin, "review-duplicate", turns=0
    )
    statement = "别人说我住在淮安，但还没有确认"
    first, _, _ = await send(runtime, pipeline, statement, 420221)
    actor, scope = dialogue_keys(first)
    claim = next(
        r for r in await plugin.service.memory.list(actor, scope) if r["key"].startswith("claim:")
    )
    original_head = head(plugin, claim["id"])
    await send(runtime, pipeline, statement, 420222)
    claims = [
        r for r in await plugin.service.memory.list(actor, scope) if r["key"].startswith("claim:")
    ]
    assert len(claims) == 1 and claims[0]["confidence"] == claim["confidence"]
    assert head(plugin, claim["id"]) == original_head
    captured = watch_prepare(plugin, monkeypatch)
    provider.responder = lambda call: "这只是重复出现的未确认转述。"
    _, call, response = await send(runtime, pipeline, PENDING, 420223)
    context, report = review_context(plugin, captured, call)
    assert len(report["items"]) == 1 and report["items"][0]["revision_id"] == original_head
    assert context.memories == []
    trace(trace_property, "conflict", call, response)


@pytest.mark.parametrize(
    "variant,question",
    [
        ("unrelated-slot", "我之前的器乐练习有什么变化？"),
        ("unresolved-third-person", "小赵的饮品偏好前后有什么变化？"),
        ("possessive-third-person", "我的朋友的居住地有哪些未确认的说法？"),
        ("multiple-slots", "我的饮品和居住地以前有哪些变化？"),
    ],
    ids=lambda value: value if value.isascii() else None,
)
async def test_daily_review_unmatched_or_ambiguous_scope_has_no_supplement(
    loaded_plugin, monkeypatch, variant, question
):
    runtime, plugin, _provider, pipeline = await chat_host(
        loaded_plugin, "review-noneligible-" + variant, turns=0
    )
    await changed_drink(runtime, plugin, pipeline, 420231)
    await send(runtime, pipeline, "别人说我住在宣城，我还没确认", 420234)
    captured = watch_prepare(plugin, monkeypatch)
    _, call, _ = await send(runtime, pipeline, question, 420233)
    assert not captured[-1][-1].retrieval.get("daily_review", {}).get("items")
    assert OLD not in actual_context(call)


async def test_daily_review_shared_current_does_not_grant_private_historical_access(
    loaded_plugin, monkeypatch, trace_property
):
    runtime, plugin, provider, pipeline = await chat_host(loaded_plugin, "review-shared", turns=0)
    first, memory, _ = await changed_drink(runtime, plugin, pipeline, 420301)
    actor, private_scope = dialogue_keys(first)
    assert await plugin.service.memory.share(actor, private_scope, memory["id"])
    captured = watch_prepare(plugin, monkeypatch)
    provider.responder = lambda call: "我在这里能使用的是你最近分享的饮品偏好。"
    _, call, response = await send(runtime, pipeline, HISTORY, 420303, group=52031)
    context = captured[-1][-1]
    assert NEW in call["system_prompt"] and OLD not in actual_context(call)
    assert not context.retrieval.get("daily_review", {}).get("items")
    trace(trace_property, "privacy", call, response)


@pytest.mark.parametrize("action", ["delete", "revoke_source"])
async def test_daily_review_removed_source_has_no_historical_or_pending_recall(
    loaded_plugin, monkeypatch, action
):
    runtime, plugin, _provider, pipeline = await chat_host(
        loaded_plugin, "review-removed-" + action, turns=0
    )
    first, memory, _ = await changed_drink(runtime, plugin, pipeline, 420311)
    actor, scope = dialogue_keys(first)
    assert await getattr(plugin.service.memory, action)(actor, scope, memory["id"])
    captured = watch_prepare(plugin, monkeypatch)
    _, call, _ = await send(runtime, pipeline, HISTORY, 420313)
    assert not captured[-1][-1].retrieval.get("daily_review", {}).get("items")
    assert OLD not in actual_context(call) and NEW not in actual_context(call)
    with plugin.store._connect() as conn:
        assert (
            conn.execute(
                "SELECT 1 FROM memory_revisions WHERE memory_id=?", (memory["id"],)
            ).fetchone()
            is None
        )


async def test_daily_review_source_change_during_generation_blocks_the_old_result(
    loaded_plugin, monkeypatch
):
    runtime, plugin, provider, pipeline = await chat_host(
        loaded_plugin, "review-midflight", turns=0
    )
    first, memory, _ = await changed_drink(runtime, plugin, pipeline, 420321)
    actor, scope = dialogue_keys(first)
    generated, release = asyncio.Event(), asyncio.Event()
    actual_generate = runtime.context.llm_generate
    provider.responder = lambda call: "含历史依据的回复不应在撤权后发送。"
    captured = watch_prepare(plugin, monkeypatch)

    async def waiting(**kwargs):
        result = await actual_generate(**kwargs)
        generated.set()
        await release.wait()
        return result

    monkeypatch.setattr(runtime.context, "llm_generate", waiting)
    event = await qq_message(runtime, HISTORY, sender=41001, message_id=420323)
    before_sends = len(runtime.qq_bot.calls)
    task = asyncio.create_task(pipeline.execute(event))
    try:
        await asyncio.wait_for(generated.wait(), timeout=10)
        assert captured[-1][-1].retrieval.get("daily_review", {}).get("items")
        assert await plugin.service.memory.revoke_source(actor, scope, memory["id"])
        release.set()
        await asyncio.wait_for(task, timeout=10)
    finally:
        release.set()
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    sent = str(runtime.qq_bot.calls[before_sends:])
    assert "含历史依据的回复不应在撤权后发送" not in sent
    with plugin.store._connect() as conn:
        assert (
            conn.execute("SELECT 1 FROM dialogue WHERE event_id=?", (event_key(event),)).fetchone()
            is None
        )


async def test_daily_review_restart_retains_exact_inputs_and_source_delete_blocks_downstream_history(
    loaded_plugin, monkeypatch, trace_property
):
    runtime, plugin, provider, pipeline = await chat_host(loaded_plugin, "review-restart")
    first, memory, _ = await changed_drink(runtime, plugin, pipeline, 420331)
    actor, scope = dialogue_keys(first)
    captured = watch_prepare(plugin, monkeypatch)
    quote = "你以前说茉莉花茶，后来提到柠檬茶。"
    provider.responder = lambda call: quote
    used, call, response = await send(runtime, pipeline, HISTORY, 420333)
    _, report = review_context(plugin, captured, call)
    assert_registered(plugin, used, report)
    exact = supplemental_pairs(report)
    path = plugin.store.path
    plugin = await runtime.load()
    assert plugin.store.path == path
    assert exact <= {
        (r["memory_id"], r["revision_id"], r["source_event"])
        for r in reads(plugin, used)["dialogue_memory_reads"]
    }
    provider.responder = lambda call: "继续聊。"
    _, later, _ = await send(runtime, pipeline, "我们再聊聊近况", 420334)
    assert quote in str(later["contexts"])
    assert await plugin.service.memory.delete(actor, scope, memory["id"])
    _, after, _ = await send(runtime, pipeline, "我们再聊聊近况", 420335)
    assert quote not in str(after["contexts"])
    assert OLD not in actual_context(after) and NEW not in actual_context(after)
    trace(trace_property, "history", call, response)
