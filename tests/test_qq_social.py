"""P5 services use real SQLite/core state and a captured, non-network QQ boundary."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from nianqing.config import Settings
from nianqing.qq import QQInbound
from nianqing.qq_adapter import QQResult
from nianqing.service import ChatService
from nianqing.storage import Storage

PLATFORM = "onebot-test"
SELF = "99999"
USER = "12345"


class CapturedAdapter:
    platform_id = PLATFORM
    self_id = SELF

    def __init__(self):
        self.calls = []
        self.result = QQResult(status="sent", external_id="receipt-1")
        self.member_started = None
        self.member_continue = None

    async def is_friend(self, user_id):
        return True

    async def is_group_member(self, group_id, user_id):
        if self.member_started is not None:
            self.member_started.set()
            await self.member_continue.wait()
        return True

    async def execute(self, kind, target_id, *, before_dispatch=None, **kwargs):
        if before_dispatch is not None and not await before_dispatch():
            return QQResult(status="failed", error="dispatch_permission_withdrawn")
        self.calls.append((kind, target_id, kwargs))
        return self.result


class Runtime:
    def __init__(self, path):
        self.path = path
        self.now = datetime(2026, 11, 6, 2, tzinfo=UTC)
        self.services = []
        self.counter = 0
        self.adapter = CapturedAdapter()

    async def start(self, **permissions):
        settings = Settings.model_validate(
            {
                "activity_interval_minutes": 1,
                "activity_daily_limit": 100,
                "qq": {
                    "enabled": True,
                    "allow_private": True,
                    "allow_group": True,
                    "allow_poke": True,
                    **permissions,
                },
            }
        )
        chat = ChatService(settings, Storage(self.path))
        chat.activity.clock = lambda: self.now
        chat.social.clock = lambda: self.now
        await chat.start()
        chat.qq.register(self.adapter)
        self.services.append(chat)
        self.chat = chat
        return chat

    def advance(self, *, days=0, minutes=2):
        self.now += timedelta(days=days, minutes=minutes)

    def route(self, user=USER, group=None):
        return {
            "platform_id": PLATFORM,
            "self_id": SELF,
            "user_id": user,
            "group_id": group,
            "actor": json.dumps(["aiocqhttp", SELF, user]),
            "scope": json.dumps([PLATFORM, SELF, f"group:{group}" if group else f"private:{user}"]),
        }

    def event(self, text="你好", *, user=USER, group=None, kind="message", **fields):
        self.counter += 1
        return QQInbound.model_validate(
            {
                **self.route(user, group),
                "message_id": str(self.counter),
                "event_id": "qq-test:" + str(self.counter),
                "text": text,
                "kind": kind,
                **fields,
            }
        )

    async def seed(self, text="谢谢你，我对天文学感兴趣", *, user=USER, group=None):
        event = self.event(text, user=user, group=group, at_self=bool(group))
        await self.chat.qq.observe(event)
        assert (
            await self.chat.respond(
                event_id=event.event_id,
                actor=event.actor,
                scope=event.scope,
                prompt=event.text,
                generate_contextual=AsyncMock(return_value="我会尊重你的想法。"),
            )
            == "我会尊重你的想法。"
        )
        memories = await self.chat.memory.list(event.actor, event.scope)
        return event.model_dump(), [
            m["id"] for m in memories if m["source_event"] == event.event_id
        ]

    async def operation(self, route=None, kind="private_message", **kwargs):
        return await self.chat.qq.enqueue(
            route or self.route(),
            kind,
            payload=kwargs.pop("payload", {"text": "最近还好吗？"}),
            **kwargs,
        )

    async def rows(self, table):
        assert table in {"qq_operations", "qq_inbound", "audit", "qq_requests", "activities"}
        return await self.chat.qq.ledger.db(
            lambda conn: [dict(row) for row in conn.execute(f"SELECT * FROM {table}")]
        )


@pytest.fixture
async def runtime(tmp_path):
    rig = Runtime(tmp_path / "qq.sqlite3")
    await rig.start()
    yield rig
    for chat in reversed(rig.services):
        if chat.run_id is not None:
            await chat.close()


async def test_private_and_addressed_group_replies_are_selected_but_unaddressed_group_can_be_silent(
    runtime,
):
    assert (await runtime.chat.qq.observe(runtime.event()))["reply"] is True
    addressed = runtime.event(group="77777", at_self=True)
    assert (await runtime.chat.qq.observe(addressed))["reply"] is True
    silent = runtime.event("谢谢你", group="77777")
    assert (await runtime.chat.qq.observe(silent))["reply"] is False
    assert (await runtime.chat.social.relationship(silent.actor, silent.scope)).familiarity > 0


async def test_same_user_across_groups_keeps_identity_but_private_memories_stay_private(runtime):
    private, evidence = await runtime.seed("我喜欢保密的蓝色茶杯")
    group, _ = await runtime.seed(group="77777")
    another = runtime.route(group="88888")
    assert private["actor"] == group["actor"] == another["actor"]
    assert private["scope"] != group["scope"] != another["scope"]
    context = await runtime.chat.activity.context(group["actor"], group["scope"])
    assert not set(evidence) & {m["id"] for m in context["memories"]}
    assert "蓝色茶杯" not in json.dumps(context, ensure_ascii=False)


async def test_duplicate_inbound_event_does_not_repeat_relationship_or_event_receipts(runtime):
    event = runtime.event("谢谢你", group="77777")
    await runtime.chat.qq.observe(event)
    before = await runtime.chat.social.relationship(event.actor, event.scope)
    assert (await runtime.chat.qq.observe(event))["reason"] == "duplicate"
    assert await runtime.chat.social.relationship(event.actor, event.scope) == before
    assert len(await runtime.rows("qq_inbound")) == 1


async def test_state_driven_tick_sends_once_with_actual_authorized_context(runtime):
    route, evidence = await runtime.seed()
    captured = []

    async def generate(snapshot):
        captured.append(snapshot)
        return "上次聊到天文学，你最近还有新的想法吗？"

    runtime.chat.qq.generate = generate
    result = await runtime.chat.qq.tick()
    assert result["status"] == "sent"
    assert runtime.adapter.calls == [
        (
            "private_message",
            USER,
            {"group_id": None, "text": "上次聊到天文学，你最近还有新的想法吗？"},
        )
    ]
    assert captured[0]["persona"]["core"]["name"] == "念晴"
    assert captured[0]["relationship"]["actor"] == route["actor"]
    assert captured[0]["emotion"] and captured[0]["history"]
    assert set(evidence) & {m["id"] for m in captured[0]["memories"]}
    runtime.advance()
    await runtime.chat.qq.tick()
    assert len(runtime.adapter.calls) == 1


async def test_core_personality_can_choose_no_proactive_social_action(runtime):
    await runtime.seed()
    runtime.chat.settings.core_principles = "不主动社交"
    await runtime.chat.persona.ensure(runtime.chat.settings)
    result = await runtime.chat.qq.tick()
    assert result["status"] != "sent"
    assert runtime.adapter.calls == []


async def test_dnd_denial_is_audited_and_terminal_instead_of_starving_queue(runtime):
    route, _ = await runtime.seed()
    await runtime.chat.qq.ledger.set_contact(PLATFORM, SELF, USER, dnd=True)
    identifier = await runtime.operation(route)
    result = await runtime.chat.qq.execute(identifier)
    assert result["status"] == "denied"
    assert (await runtime.chat.qq.ledger.operation(identifier))["status"] == "denied"
    assert await runtime.chat.qq.ledger.pending() == []
    assert any(row["outcome"] == "do_not_disturb" for row in await runtime.rows("audit"))
    assert runtime.adapter.calls == []


async def test_private_daily_limit_and_two_unanswered_stop_without_relationship_punishment(runtime):
    route, _ = await runtime.seed()
    before = await runtime.chat.social.relationship(route["actor"], route["scope"])
    for day in range(2):
        identifier = await runtime.operation(route, dedup_key=f"day-{day}")
        assert (await runtime.chat.qq.execute(identifier))["status"] == "sent"
        if day == 0:
            again = await runtime.operation(route, dedup_key="same-day")
            assert (await runtime.chat.qq.execute(again))["status"] == "denied"
        runtime.advance(days=1)
    third = await runtime.operation(route, dedup_key="third-day")
    assert (await runtime.chat.qq.execute(third))["status"] == "denied"
    assert (await runtime.chat.qq.ledger.contact(PLATFORM, SELF, USER))["unanswered"] == 2
    after = await runtime.chat.social.relationship(route["actor"], route["scope"])
    assert after.trust == before.trust and after.affection == before.affection
    await runtime.chat.qq.observe(runtime.event("我们继续聊聊上次的话题"))
    resumed = await runtime.operation(route, dedup_key="new-interaction")
    assert (await runtime.chat.qq.execute(resumed))["status"] == "sent"


async def test_explicit_refusal_stops_proactive_contact_until_explicit_restore(runtime):
    route, _ = await runtime.seed()
    await runtime.chat.qq.observe(runtime.event("不要再联系我"))
    assert (await runtime.chat.qq.execute(await runtime.operation(route)))["status"] == "denied"
    await runtime.chat.qq.observe(runtime.event("今天下雨了"))
    assert (await runtime.chat.qq.ledger.contact(PLATFORM, SELF, USER))["declined"] is True
    await runtime.chat.qq.observe(runtime.event("可以继续联系我"))
    identifier = await runtime.operation(route, dedup_key="restored")
    assert (await runtime.chat.qq.execute(identifier))["status"] == "sent"


@pytest.mark.parametrize(
    "statement", ["假设可以继续联系我", "他说可以继续联系我", "可以继续联系我吗？"]
)
async def test_refusal_cannot_be_cleared_by_hypothesis_quotation_or_question(runtime, statement):
    await runtime.seed()
    await runtime.chat.qq.observe(runtime.event("不要再联系我"))
    await runtime.chat.qq.observe(runtime.event(statement))
    assert (await runtime.chat.qq.ledger.contact(PLATFORM, SELF, USER))["declined"] is True
    assert runtime.adapter.calls == []


async def test_group_origin_private_contact_also_stops_after_two_unanswered_messages(runtime):
    runtime.chat.settings.qq.allow_stranger_private = True
    route, _ = await runtime.seed(group="77777")
    for day in range(2):
        identifier = await runtime.operation(route, dedup_key=f"temporary-private-{day}")
        assert (await runtime.chat.qq.execute(identifier))["status"] == "sent"
        runtime.advance(days=1)
    third = await runtime.operation(route, dedup_key="temporary-private-third")
    assert (await runtime.chat.qq.execute(third))["status"] == "denied"
    assert len(runtime.adapter.calls) == 2


async def test_same_person_cannot_bypass_private_daily_limit_by_switching_group_route(runtime):
    runtime.chat.settings.qq.allow_stranger_private = True
    first, _ = await runtime.seed(group="77777")
    second, _ = await runtime.seed(group="88888")
    assert (await runtime.chat.qq.execute(await runtime.operation(first)))["status"] == "sent"
    other_route = await runtime.operation(second, dedup_key="same-person-second-group")
    assert (await runtime.chat.qq.execute(other_route))["status"] == "denied"
    assert len(runtime.adapter.calls) == 1


async def test_group_message_uses_exact_group_target_and_group_budget_is_shared_across_members(
    runtime,
):
    runtime.chat.settings.qq.group_daily_limit = 1
    first, _ = await runtime.seed(group="77777")
    second, _ = await runtime.seed(user="23456", group="77777")
    identifier = await runtime.operation(
        first, "group_message", payload={"text": "大家好", "at_id": USER}
    )
    assert (await runtime.chat.qq.execute(identifier))["status"] == "sent"
    assert runtime.adapter.calls[0][1] == "77777"
    assert runtime.adapter.calls[0][2]["at_id"] == USER
    another = await runtime.operation(second, "group_message")
    assert (await runtime.chat.qq.execute(another))["status"] == "denied"
    assert len(runtime.adapter.calls) == 1


async def test_text_only_poke_response_has_loop_cooldown_and_does_not_bypass_caps(runtime):
    runtime.chat.settings.qq.poke_response = "text"
    first = await runtime.chat.qq.observe(runtime.event(kind="poke"))
    assert len(first["operation_ids"]) == 1
    await runtime.chat.qq.ledger.set_contact(PLATFORM, SELF, USER, is_friend=True)
    assert (await runtime.chat.qq.execute(first["operation_ids"][0]))["status"] == "sent"
    second = await runtime.chat.qq.observe(runtime.event(kind="poke"))
    assert second.get("operation_ids", []) == []
    assert len(runtime.adapter.calls) == 1


async def test_poke_echo_and_repeated_notice_do_not_create_unbounded_operations(runtime):
    self_echo = runtime.event(kind="poke", user=SELF)
    assert (await runtime.chat.qq.observe(self_echo))["reason"] == "self_echo"
    first = runtime.event(kind="poke")
    reply = await runtime.chat.qq.observe(first)
    assert len(reply["operation_ids"]) == 1
    await runtime.chat.qq.execute(reply["operation_ids"][0])
    assert (await runtime.chat.qq.observe(first))["reason"] == "duplicate"
    assert (await runtime.chat.qq.observe(runtime.event(kind="poke"))).get(
        "operation_ids", []
    ) == []


async def test_friend_request_can_defer_then_use_real_flag_for_authorized_accept(runtime):
    runtime.chat.settings.qq.allow_accept_friend = True
    request = runtime.event(kind="friend_request", request_flag="real-flag-1")
    assert (await runtime.chat.qq.observe(request))["status"] == "deferred"
    await runtime.seed()
    another = runtime.event(kind="friend_request", request_flag="real-flag-2")
    result = await runtime.chat.qq.observe(another)
    runtime.adapter.result = QQResult(status="accepted")
    assert (await runtime.chat.qq.execute(result["operation_id"]))["status"] == "accepted"
    assert runtime.adapter.calls[-1][2]["request_flag"] == "real-flag-2"
    assert runtime.adapter.calls[-1][2]["approve"] is True
    assert (await runtime.chat.qq.ledger.request("real-flag-2", PLATFORM, SELF))[
        "status"
    ] == "accepted"


async def test_friend_request_flag_cannot_be_used_for_another_person(runtime):
    runtime.chat.settings.qq.allow_accept_friend = True
    event = runtime.event(kind="friend_request", request_flag="belongs-to-first-user")
    await runtime.chat.qq.observe(event)
    other, _ = await runtime.seed(user="23456")
    identifier = await runtime.operation(
        other, "friend_request", payload={"request_flag": event.request_flag, "approve": True}
    )
    assert (await runtime.chat.qq.execute(identifier))["status"] == "denied"
    assert runtime.adapter.calls == []


async def test_friend_deletion_requires_severe_event_and_protected_list_even_with_permission(
    runtime,
):
    runtime.chat.settings.qq.allow_delete_friend = True
    route, ordinary = await runtime.seed()
    invalid = await runtime.operation(route, "delete_friend", evidence=ordinary)
    assert (await runtime.chat.qq.execute(invalid))["status"] == "denied"
    route, severe = await runtime.seed("我曾经故意泄露你的秘密")
    runtime.chat.settings.qq.protected_friends = [USER]
    protected = await runtime.operation(
        route, "delete_friend", evidence=severe, dedup_key="protected"
    )
    assert (await runtime.chat.qq.execute(protected))["status"] == "denied"
    runtime.chat.settings.qq.protected_friends = []
    runtime.adapter.result = QQResult(status="verified")
    allowed = await runtime.operation(route, "delete_friend", evidence=severe, dedup_key="allowed")
    assert (await runtime.chat.qq.execute(allowed))["status"] == "verified"
    assert runtime.adapter.calls[-1][1] == USER


async def test_verified_leave_cancels_group_tasks_but_protection_prevents_dispatch(runtime):
    runtime.chat.settings.qq.allow_leave_group = True
    route, evidence = await runtime.seed("我曾经故意泄露你的秘密", group="77777")
    future = await runtime.operation(
        route, "group_message", due_at=runtime.now + timedelta(hours=1)
    )
    runtime.chat.settings.qq.protected_groups = ["77777"]
    protected = await runtime.operation(route, "leave_group", evidence=evidence)
    assert (await runtime.chat.qq.execute(protected))["status"] == "denied"
    runtime.chat.settings.qq.protected_groups = []
    runtime.adapter.result = QQResult(status="verified")
    allowed = await runtime.operation(
        route, "leave_group", evidence=evidence, dedup_key="leave-allowed"
    )
    assert (await runtime.chat.qq.execute(allowed))["status"] == "verified"
    assert runtime.adapter.calls[-1][1] == "77777"
    assert (await runtime.chat.qq.ledger.operation(future))["status"] == "cancelled"


@pytest.mark.parametrize("kind", ["signature", "qzone_publish", "qzone_comment"])
async def test_public_operations_cannot_publish_private_memory_even_when_public_switch_enabled(
    runtime, kind
):
    runtime.chat.settings.qq.allow_signature = True
    runtime.chat.settings.qq.allow_qzone_post = True
    runtime.chat.settings.qq.allow_qzone_comment = True
    route, evidence = await runtime.seed("我喜欢仅在私聊分享的隐秘茶杯")
    if kind in {"signature", "qzone_publish"}:
        route["user_id"] = SELF
    identifier = await runtime.operation(
        route,
        kind,
        evidence=evidence,
        payload={"text": "仅在私聊分享的隐秘茶杯", "item_id": "some-real-post"},
    )
    assert (await runtime.chat.qq.execute(identifier))["status"] == "denied"
    assert runtime.adapter.calls == []


async def test_source_deleted_before_dispatch_redacts_task_and_prevents_send(runtime):
    route, evidence = await runtime.seed()
    assert evidence
    identifier = await runtime.operation(route, evidence=evidence)
    assert await runtime.chat.memory.delete(route["actor"], route["scope"], evidence[0])
    assert (await runtime.chat.qq.execute(identifier))["status"] in {"cancelled", "denied"}
    row = await runtime.chat.qq.ledger.operation(identifier)
    assert row["payload"] == {} and row["evidence"] == []
    assert runtime.adapter.calls == []


async def test_source_withdrawal_during_generation_cannot_be_resigned_with_new_epoch(runtime):
    route, evidence = await runtime.seed()
    entered, proceed = asyncio.Event(), asyncio.Event()

    async def generate(snapshot):
        entered.set()
        await proceed.wait()
        return "我仍然想聊已经撤回的私密资料。"

    runtime.chat.qq.generate = generate
    task = asyncio.create_task(runtime.chat.qq.tick())
    await asyncio.wait_for(entered.wait(), timeout=3)
    assert await runtime.chat.memory.delete(route["actor"], route["scope"], evidence[0])
    proceed.set()
    result = await asyncio.wait_for(task, timeout=3)
    assert result["status"] not in {"sent", "accepted", "verified"}
    assert runtime.adapter.calls == []


async def test_model_failure_is_audited_without_secret_error_or_corrupting_core_state(runtime):
    route, evidence = await runtime.seed("谢谢你，今天一起聊得很开心")
    before = await runtime.chat.persona.get()
    memories = await runtime.chat.memory.list(route["actor"], route["scope"])
    runtime.chat.qq.generate = AsyncMock(side_effect=RuntimeError("credential-and-private-error"))
    result = await runtime.chat.qq.tick()
    assert result["status"] != "sent" and runtime.adapter.calls == []
    assert await runtime.chat.persona.get() == before
    remaining = await runtime.chat.memory.list(route["actor"], route["scope"])
    assert {m["id"] for m in remaining} >= set(evidence)
    assert all(m in remaining for m in memories)
    audit = await runtime.rows("audit")
    assert any(row["outcome"] == "generation_failed" for row in audit)
    assert "credential-and-private-error" not in json.dumps(audit)


@pytest.mark.parametrize(
    "withdrawal",
    [
        "halt",
        "cancel",
        "delete_source",
        "new_run",
        "qq_disabled",
        "private_disabled",
        "contact_declined",
    ],
)
async def test_pre_dispatch_member_lookup_cannot_send_after_authorization_withdrawal(
    runtime, withdrawal
):
    route, evidence = await runtime.seed(group="77777")
    runtime.chat.settings.qq.allow_stranger_private = True
    runtime.adapter.member_started = asyncio.Event()
    runtime.adapter.member_continue = asyncio.Event()
    identifier = await runtime.operation(route, evidence=evidence)
    original = runtime.chat
    task = asyncio.create_task(original.qq.execute(identifier))
    await asyncio.wait_for(runtime.adapter.member_started.wait(), timeout=3)
    if withdrawal == "halt":
        await original.activity.halt()
    elif withdrawal == "cancel":
        assert await original.qq.cancel(identifier, route["actor"], route["scope"])
    elif withdrawal == "delete_source":
        assert await original.memory.delete(route["actor"], route["scope"], evidence[0])
    elif withdrawal == "qq_disabled":
        original.settings.qq.enabled = False
    elif withdrawal == "private_disabled":
        original.settings.qq.allow_private = False
    elif withdrawal == "contact_declined":
        await original.qq.ledger.set_contact(PLATFORM, SELF, USER, "77777", declined=True)
    else:
        await runtime.start(allow_stranger_private=True)
    runtime.adapter.member_continue.set()
    result = await asyncio.wait_for(task, timeout=3)
    assert result["status"] not in {"sent", "verified", "accepted"}
    assert runtime.adapter.calls == []


async def test_transport_unknown_is_terminal_and_never_retried_as_success(runtime):
    route, _ = await runtime.seed()
    runtime.adapter.result = QQResult(status="unknown", error="transport_timeout")
    identifier = await runtime.operation(route)
    assert (await runtime.chat.qq.execute(identifier))["status"] == "unknown"
    assert (await runtime.chat.qq.execute(identifier))["status"] == "unknown"
    assert len(runtime.adapter.calls) == 1
    assert await runtime.chat.qq.ledger.pending() == []


async def test_concurrent_execution_does_not_turn_another_claim_into_denial(runtime, monkeypatch):
    route, _ = await runtime.seed(group="77777")
    identifier = await runtime.operation(route)
    ledger = runtime.chat.qq.ledger
    original_operation, original_claim = ledger.operation, ledger.claim
    both_read_pending = asyncio.Event()
    runtime.adapter.member_started = asyncio.Event()
    runtime.adapter.member_continue = asyncio.Event()
    readers = 0

    async def operation(task_id):
        nonlocal readers
        row = await original_operation(task_id)
        if task_id == identifier and row["status"] == "pending" and readers < 2:
            readers += 1
            if readers == 2:
                both_read_pending.set()
            await both_read_pending.wait()
        return row

    async def claim(task_id, guard=None):
        result = await original_claim(task_id, guard)
        if result is None:
            await runtime.adapter.member_started.wait()
        return result

    monkeypatch.setattr(ledger, "operation", operation)
    monkeypatch.setattr(ledger, "claim", claim)
    tasks = [asyncio.create_task(runtime.chat.qq.execute(identifier)) for _ in range(2)]
    try:
        await asyncio.wait_for(runtime.adapter.member_started.wait(), timeout=3)
        done, _ = await asyncio.wait(tasks, timeout=3, return_when=asyncio.FIRST_COMPLETED)
        assert done
    finally:
        runtime.adapter.member_continue.set()
    results = await asyncio.wait_for(asyncio.gather(*tasks), timeout=3)
    assert any(result["status"] == "sent" for result in results)
    assert len(runtime.adapter.calls) == 1
    assert (await original_operation(identifier))["status"] == "sent"


async def test_offline_overdue_operations_do_not_burst_after_restart(runtime):
    route, _ = await runtime.seed()
    due = runtime.now + timedelta(hours=1)
    identifier = await runtime.operation(route, due_at=due, expires_at=due + timedelta(days=5))
    await runtime.chat.close()
    runtime.advance(days=3)
    await runtime.start()
    assert (await runtime.chat.qq.ledger.operation(identifier))["status"] == "expired"
    assert await runtime.chat.qq.ledger.pending() == []
    await runtime.chat.qq.tick()
    assert all(call[2].get("text") != "最近还好吗？" for call in runtime.adapter.calls)


async def test_emergency_stop_prevents_new_social_operations_and_is_audited(runtime):
    route, _ = await runtime.seed()
    identifier = await runtime.operation(route)
    await runtime.chat.activity.halt()
    assert (await runtime.chat.qq.execute(identifier))["status"] not in {
        "sent",
        "accepted",
        "verified",
    }
    assert runtime.adapter.calls == []
    assert any(
        "halt" in row["outcome"] or row["outcome"] == "runtime_or_source_withdrawn"
        for row in await runtime.rows("audit")
    )
