"""Daily QQ chat evidence checks on real AstrBot with synthetic Provider/QQ IO.

Responses below are test fixtures, never observations of real model naturalness.
Every assertion about recall inspects the actual Provider arguments, not only SQL.
The author review corpus and its sealed answers are not loaded by this module.
"""

import json

import pytest
from test_astrbot import dialogue_keys, official_pipeline, qq_message
from test_dialogue_reads_astrbot import reads
from test_evidence_query_astrbot import head
from test_memory_fusion_astrbot import watch_prepare

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]

ACK = "这次记录来自本地合成测试。"


@pytest.fixture
def trace_property(request):
    return lambda name, value: request.node.user_properties.append((name, value))


async def chat_host(loaded_plugin, name, *, turns=6):
    runtime = loaded_plugin.runtime
    assert runtime.version == "4.29.4"
    plugin = await runtime.load(
        {
            "data_path": "daily-acceptance-" + name,
            "context_turns": turns,
            "autonomy_enabled": False,
            "qq": {"enabled": True, "allow_private": True, "allow_group": True},
        }
    )
    assert plugin.settings.memory_fusion_enabled is False
    provider = runtime.providers.providers["session-model"]
    provider.extractor = lambda call: {"memories": []}
    provider.responder = lambda call: ACK
    return runtime, plugin, provider, await official_pipeline(runtime)


async def send(runtime, pipeline, text, identifier, *, sender=41001, group=None):
    event = await qq_message(
        runtime, text, sender=sender, group=group, message_id=identifier, at_self=bool(group)
    )
    before = len(runtime.providers.providers["session-model"].calls)
    sends_before = len(runtime.qq_bot.calls)
    await pipeline.execute(event)
    provider = runtime.providers.providers["session-model"]
    assert len(provider.calls) == before + 1
    sent = [
        (action, args)
        for action, args in runtime.qq_bot.calls[sends_before:]
        if action in {"send_private_msg", "send_group_msg"}
    ]
    assert len(sent) == 1
    action, args = sent[0]
    assert action == ("send_group_msg" if group else "send_private_msg")
    assert args["group_id" if group else "user_id"] == (group or sender)
    text = "".join(part["data"]["text"] for part in args["message"] if part["type"] == "text")
    return event, provider.calls[-1], text


def actual_context(call):
    return call["system_prompt"] + "\n" + "\n".join(row.content for row in call["contexts"])


def trace(trace_property, category, call, response):
    trace_property("scenario_class", category)
    trace_property("environment", "AstrBot 4.29.4; synthetic OneBot and Provider; no real QQ")
    trace_property("naturalness", "NOT_EVALUATED: response is a deterministic test fixture")
    trace_property(
        "provider_received",
        json.dumps(
            {
                "prompt": call["prompt"],
                "system_prompt": call["system_prompt"],
                "contexts": [
                    {"role": item.role, "content": item.content} for item in call["contexts"]
                ],
                "captured_send": response,
            },
            ensure_ascii=False,
        ),
    )


async def preference(plugin, event):
    owner, scope = dialogue_keys(event)
    return next(
        row
        for row in await plugin.service.memory.list(owner, scope)
        if row["key"] == "preference:饮品"
    )


async def test_daily_identity_same_nickname_keeps_different_people_separate(
    loaded_plugin, trace_property
):
    runtime, plugin, provider, pipeline = await chat_host(loaded_plugin, "same-nickname")
    a, _, _ = await send(runtime, pipeline, "我喜欢喝桂花茶", 410101, group=51001)
    b, _, _ = await send(runtime, pipeline, "我喜欢喝苦荞茶", 410102, sender=41002, group=51001)
    assert a.message_obj.sender.nickname == b.message_obj.sender.nickname
    assert dialogue_keys(a)[0] != dialogue_keys(b)[0]
    own, other = await preference(plugin, a), await preference(plugin, b)
    provider.responder = lambda call: "你提过喜欢桂花茶。"
    event, call, reply = await send(
        runtime, pipeline, "你还记得我的饮品偏好吗", 410103, group=51001
    )
    assert own["id"] in call["system_prompt"] and "桂花茶" in call["system_prompt"]
    assert other["id"] not in actual_context(call) and "苦荞茶" not in actual_context(call)
    assert "我喜欢喝桂花茶" in str(call["contexts"])
    direct = [
        row for row in reads(plugin, event)["dialogue_memory_reads"] if row["role"] == "direct"
    ]
    assert any(
        row["memory_id"] == own["id"] and row["revision_id"] == head(plugin, own["id"])
        for row in direct
    )
    assert reply == "你提过喜欢桂花茶。"
    trace(trace_property, "identity", call, reply)


async def test_daily_identity_same_person_in_two_groups_keeps_source_scope(
    loaded_plugin, trace_property
):
    runtime, plugin, provider, pipeline = await chat_host(loaded_plugin, "two-groups")
    first, _, _ = await send(runtime, pipeline, "我喜欢喝桂花茶", 410111, group=51011)
    provider.responder = lambda call: "这里没有可用的饮品记录。"
    second, call, reply = await send(runtime, pipeline, "饮品偏好", 410112, group=51012)
    assert dialogue_keys(first)[0] == dialogue_keys(second)[0]
    assert dialogue_keys(first)[1] != dialogue_keys(second)[1]
    assert "桂花茶" not in actual_context(call)
    trace(trace_property, "identity", call, reply)


async def test_daily_identity_invalid_raw_sender_is_rejected_before_provider(loaded_plugin):
    runtime, plugin, provider, pipeline = await chat_host(loaded_plugin, "mismatched-sender")
    event = await qq_message(runtime, "/念晴 饮品偏好", sender=41001, message_id=410121)
    event.message_obj.raw_message["user_id"] = 41002
    assert plugin._ingress.reply_context(event) is None
    await pipeline.execute(event)
    assert provider.calls == []
    assert not [a for a, _ in runtime.qq_bot.calls if a.startswith("send_")]


async def test_daily_current_preference_uses_new_version_and_retains_legal_history(
    loaded_plugin, monkeypatch, trace_property
):
    runtime, plugin, provider, pipeline = await chat_host(
        loaded_plugin, "changed-preference", turns=0
    )
    original, _, _ = await send(runtime, pipeline, "我喜欢喝桂花茶", 410201)
    old = await preference(plugin, original)
    old_revision = head(plugin, old["id"])
    await send(runtime, pipeline, "我现在喜欢喝玫瑰茶", 410202)
    new = await preference(plugin, original)
    assert new["id"] == old["id"] and head(plugin, new["id"]) != old_revision
    provider.responder = lambda call: "你现在说更喜欢玫瑰茶。"
    captured = watch_prepare(plugin, monkeypatch)
    event, call, reply = await send(runtime, pipeline, "最近的饮品偏好", 410203)
    context = captured[-1][-1]
    assert context.retrieval["status"] == "legacy"
    assert "玫瑰茶" in context.memory_prompt and "桂花茶" not in context.memory_prompt
    assert call["contexts"] == []
    with plugin.store._connect() as conn:
        assert (
            conn.execute(
                "SELECT content FROM memory_revisions WHERE id=?", (old_revision,)
            ).fetchone()[0]
            == old["content"]
        )
    assert any(
        row["revision_id"] == head(plugin, new["id"])
        for row in reads(plugin, event)["dialogue_memory_reads"]
    )
    trace(trace_property, "temporal", call, reply)


async def test_daily_historical_preference_request_now_reads_precise_legal_history(
    loaded_plugin, monkeypatch, trace_property
):
    runtime, plugin, provider, pipeline = await chat_host(loaded_plugin, "preference-timeline")
    await send(runtime, pipeline, "我喜欢喝桂花茶", 410211)
    await send(runtime, pipeline, "我现在喜欢喝玫瑰茶", 410212)
    captured = watch_prepare(plugin, monkeypatch)
    provider.responder = lambda call: "你以前提过桂花茶，后来改说喜欢玫瑰茶。"
    event, call, reply = await send(runtime, pipeline, "我的饮品偏好前后有什么变化", 410213)
    context = captured[-1][-1]
    assert "玫瑰茶" in context.memory_prompt and "桂花茶" in context.memory_prompt
    assert call["contexts"] == []
    assert "桂花茶" in actual_context(call)
    old = next(
        item
        for item in context.retrieval["daily_review"]["items"]
        if item["status"] == "historical"
    )
    assert old["supports_current"] is False and old["revision_status"] == "superseded"
    assert any(
        row["revision_id"] == old["revision_id"] and row["role"] == "event_evidence"
        for row in reads(plugin, event)["dialogue_memory_reads"]
    )
    with plugin.store._connect() as conn:
        assert conn.execute(
            "SELECT 1 FROM memory_revisions WHERE content LIKE ?", ("%桂花茶%",)
        ).fetchone()
    trace_property(
        "coverage_limit",
        "Explicit self slot history now reaches Provider with exact reads; arbitrary historical timelines remain unqualified",
    )
    trace(trace_property, "temporal", call, reply)


async def test_daily_explicit_residence_change_keeps_stable_fact_and_new_source(
    loaded_plugin, monkeypatch, trace_property
):
    runtime, plugin, provider, pipeline = await chat_host(
        loaded_plugin, "changed-residence", turns=0
    )
    first, _, _ = await send(runtime, pipeline, "我现在住在洛阳", 410221)
    owner, scope = dialogue_keys(first)
    before = next(
        r for r in await plugin.service.memory.list(owner, scope) if r["key"] == "residence"
    )
    old_head = head(plugin, before["id"])
    await send(runtime, pipeline, "我搬到大连了", 410222)
    current = next(
        r for r in await plugin.service.memory.list(owner, scope) if r["key"] == "residence"
    )
    assert before["id"] == current["id"] and head(plugin, current["id"]) != old_head
    captured = watch_prepare(plugin, monkeypatch)
    provider.responder = lambda call: "你后来告诉我搬到大连了。"
    _, call, reply = await send(runtime, pipeline, "我的居住地", 410223)
    context = captured[-1][-1]
    assert "大连" in context.memory_prompt and "洛阳" not in context.memory_prompt
    assert call["contexts"] == []
    trace(trace_property, "temporal", call, reply)


async def test_daily_uncertain_plan_does_not_replace_current_residence(
    loaded_plugin, monkeypatch, trace_property
):
    runtime, plugin, provider, pipeline = await chat_host(loaded_plugin, "uncertain-plan", turns=0)
    first, _, _ = await send(runtime, pipeline, "我现在住在洛阳", 410301)
    owner, scope = dialogue_keys(first)
    await send(runtime, pipeline, "我可能明年搬到青岛，还没决定", 410302)
    memories = await plugin.service.memory.list(owner, scope)
    assert any(r["key"].startswith("claim:") and r["epistemic"] == "inferred" for r in memories)
    provider.responder = lambda call: "我知道的是你之前说住在洛阳。"
    captured = watch_prepare(plugin, monkeypatch)
    _, call, reply = await send(runtime, pipeline, "我的居住地", 410303)
    assert "洛阳" in captured[-1][-1].memory_prompt
    assert "青岛" not in captured[-1][-1].memory_prompt
    trace(trace_property, "uncertainty", call, reply)


async def test_daily_conflicting_reports_keep_attribution_in_actual_history(
    loaded_plugin, trace_property
):
    runtime, plugin, provider, pipeline = await chat_host(loaded_plugin, "conflicting-reports")
    first, _, _ = await send(runtime, pipeline, "有人说我搬到泉州了，我还没确认", 410311)
    await send(runtime, pipeline, "别人说我住在汕头，这个说法也没有确认", 410312)
    actor, scope = dialogue_keys(first)
    claims = [
        r for r in await plugin.service.memory.list(actor, scope) if r["key"].startswith("claim:")
    ]
    assert len(claims) == 2 and all(r["epistemic"] == "inferred" for r in claims)
    provider.responder = lambda call: "两种说法都没确认，我不能据此说你已经搬家。"
    _, call, reply = await send(runtime, pipeline, "关于我的居住地有哪些确定消息", 410313)
    assert "有人说我搬到泉州了，我还没确认" in str(call["contexts"])
    assert "别人说我住在汕头，这个说法也没有确认" in str(call["contexts"])
    assert not any(r["id"] in call["system_prompt"] for r in claims)
    assert "推测和虚构不当作真实经历" in call["system_prompt"]
    trace(trace_property, "uncertainty", call, reply)


async def test_daily_unconfirmed_claim_without_history_remains_an_empty_fact_context(
    loaded_plugin, monkeypatch, trace_property
):
    runtime, plugin, provider, pipeline = await chat_host(
        loaded_plugin, "pending-without-history", turns=0
    )
    first, _, _ = await send(runtime, pipeline, "我可能搬到南昌，还没定", 410321)
    owner, scope = dialogue_keys(first)
    assert any(
        r["key"].startswith("claim:") for r in await plugin.service.memory.list(owner, scope)
    )
    provider.responder = lambda call: "我没有可以确认的居住地记录。"
    captured = watch_prepare(plugin, monkeypatch)
    _, call, reply = await send(runtime, pipeline, "居住地", 410322)
    assert captured[-1][-1].memories == [] and call["contexts"] == []
    assert "南昌" not in actual_context(call)
    trace_property(
        "coverage_limit",
        "Default recall conservatively omits pending evidence; it does not construct a complete conflict view",
    )
    trace(trace_property, "uncertainty", call, reply)


async def test_daily_unrelated_query_does_not_fill_context_with_recent_fact(
    loaded_plugin, monkeypatch, trace_property
):
    runtime, plugin, provider, pipeline = await chat_host(loaded_plugin, "unrelated", turns=0)
    await send(runtime, pipeline, "我喜欢喝桂花茶", 410331)
    provider.responder = lambda call: "这个问题没有相关的历史记录。"
    captured = watch_prepare(plugin, monkeypatch)
    _, call, reply = await send(runtime, pipeline, "土星的卫星轨道", 410332)
    assert captured[-1][-1].memories == [] and "桂花茶" not in actual_context(call)
    trace(trace_property, "uncertainty", call, reply)


async def test_daily_private_source_never_enters_group_provider_input(
    loaded_plugin, trace_property
):
    runtime, plugin, provider, pipeline = await chat_host(loaded_plugin, "private-boundary")
    private, _, _ = await send(runtime, pipeline, "我喜欢喝桂花茶", 410401)
    fact = await preference(plugin, private)
    provider.responder = lambda call: "这个群里没有相关记录。"
    _, call, reply = await send(runtime, pipeline, "桂花茶饮品偏好", 410402, group=51041)
    assert fact["id"] not in actual_context(call) and "桂花茶" not in call["system_prompt"]
    assert call["contexts"] == []
    trace(trace_property, "privacy", call, reply)


async def test_daily_shared_source_reaches_authorized_group_then_unshare_blocks_history(
    loaded_plugin, trace_property
):
    runtime, plugin, provider, pipeline = await chat_host(loaded_plugin, "shared-revoked")
    private, _, _ = await send(runtime, pipeline, "我喜欢喝桂花茶", 410411)
    owner, scope = dialogue_keys(private)
    fact = await preference(plugin, private)
    assert await plugin.service.memory.share(owner, scope, fact["id"])
    provider.responder = lambda call: "你说喜欢桂花茶。"
    _, visible, _ = await send(runtime, pipeline, "饮品偏好", 410412, group=51042)
    assert fact["id"] in visible["system_prompt"] and "桂花茶" in visible["system_prompt"]
    assert await plugin.service.memory.share(owner, scope, fact["id"], revoke=True)
    provider.responder = lambda call: "当前场景没有可用的饮品记录。"
    _, call, reply = await send(runtime, pipeline, "饮品偏好", 410413, group=51042)
    assert fact["id"] not in actual_context(call) and "桂花茶" not in actual_context(call)
    trace(trace_property, "privacy", call, reply)


@pytest.mark.parametrize("action", ["delete", "revoke_source"])
async def test_daily_deleted_or_revoked_source_does_not_reenter_provider_history(
    loaded_plugin, trace_property, action
):
    runtime, plugin, provider, pipeline = await chat_host(loaded_plugin, "removed-" + action)
    private, _, _ = await send(runtime, pipeline, "我喜欢喝桂花茶", 410421)
    owner, scope = dialogue_keys(private)
    fact = await preference(plugin, private)
    provider.responder = lambda call: "你喜欢桂花茶。"
    referenced, _, _ = await send(runtime, pipeline, "饮品偏好", 410422)
    assert any(
        r["memory_id"] == fact["id"] for r in reads(plugin, referenced)["dialogue_memory_reads"]
    )
    assert await getattr(plugin.service.memory, action)(owner, scope, fact["id"])
    provider.responder = lambda call: "我没有这方面可用的记录。"
    _, call, reply = await send(runtime, pipeline, "饮品偏好", 410423)
    assert fact["id"] not in actual_context(call) and "桂花茶" not in actual_context(call)
    trace(trace_property, "privacy", call, reply)


async def test_daily_other_person_cannot_delete_memory_and_duplicate_never_replays(
    loaded_plugin,
):
    runtime, plugin, provider, pipeline = await chat_host(loaded_plugin, "delete-authority")
    event, _, _ = await send(runtime, pipeline, "我喜欢喝桂花茶", 410431)
    actor, scope = dialogue_keys(event)
    fact = await preference(plugin, event)
    other = await qq_message(runtime, "普通消息", sender=41002, message_id=410432)
    assert not await plugin.service.memory.delete(*dialogue_keys(other), fact["id"])
    assert any(r["id"] == fact["id"] for r in await plugin.service.memory.list(actor, scope))
    with plugin.store._connect() as conn:
        before = {
            table: [tuple(r) for r in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]
            for table in (
                "memories",
                "memory_revisions",
                "social_events",
                "persona_history",
                "goals",
            )
        }
    calls, sends = len(provider.calls), len(runtime.qq_bot.calls)
    duplicate = await qq_message(runtime, "我喜欢喝桂花茶", sender=41001, message_id=410431)
    await pipeline.execute(duplicate)
    assert len(provider.calls) == calls and len(runtime.qq_bot.calls) == sends
    with plugin.store._connect() as conn:
        assert all(
            [tuple(r) for r in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")] == rows
            for table, rows in before.items()
        )
