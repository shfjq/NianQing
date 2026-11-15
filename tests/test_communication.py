"""T1-A contracts and original SQLite queue with two non-network drivers."""

import asyncio
import json
from datetime import UTC, datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError
from test_qq_adapter import Bot
from test_qq_social import PLATFORM, SELF, USER, Runtime

from nianqing.communication import (
    AccountIdentity,
    AdapterError,
    Capability,
    ConversationIdentity,
    IncomingEvent,
    MessagePart,
    MessagePort,
    OperationResult,
    PersonIdentity,
    PrivacyScope,
    TransportSource,
)
from nianqing.qq_adapter import QQAdapter
from nianqing.qq_policy import ContactPolicy
from nianqing.qq_port import (
    OneBotPort,
    QQPortView,
    dispatch_qq,
    operation_from_qq,
    register_port,
    to_legacy_result,
)


def binding():
    return TransportSource(
        driver_id="test.capture",
        instance_id=PLATFORM,
        account=AccountIdentity(namespace="qq.uin", account_id=SELF),
    )


def route(*, group=None):
    return Runtime(None).route(group=group)


def operation(port, *, group=None, **options):
    return operation_from_qq(
        port.binding,
        route(group=group),
        "group_message" if group else "private_message",
        group or USER,
        options or {"text": "真实的授权文字"},
        "operation-1",
    )


class CapturePort:
    """Test-only stable port; knows no OneBot action or native client."""

    def __init__(self):
        self.binding = binding()
        self.calls = []
        self.support = "available"
        self.result = OperationResult(
            status="sent", dispatch="attempted", evidence="object_created", external_id="test-1"
        )

    def capability_set(self):
        return tuple(
            Capability(
                action=action,
                support=self.support,
                source="driver",
                verification="declared",
                message_types=("text",),
            )
            for action in ("private_message", "group_message")
        )

    async def is_friend(self, _user):
        return True

    async def is_group_member(self, _group, _user):
        return True

    async def send(self, request, *, before_dispatch):
        if await before_dispatch() is not True:
            return OperationResult(
                status="denied",
                dispatch="not_dispatched",
                error=AdapterError(code="permission_denied"),
            )
        self.calls.append(request)
        if getattr(self, "failure_after_dispatch", None) is not None:
            raise self.failure_after_dispatch
        return self.result


@pytest.fixture
async def runtime(tmp_path):
    rig = Runtime(tmp_path / "communication.sqlite3")
    await rig.start()
    rig.port = CapturePort()
    rig.chat.qq.register(rig.port)
    yield rig
    for chat in reversed(rig.services):
        if chat.run_id is not None:
            await chat.close()


def test_uin_and_application_openid_are_distinct_even_when_text_matches():
    uin = AccountIdentity(namespace="qq.uin", account_id=SELF)
    first = AccountIdentity(namespace="qq.bot.openid", account_id=SELF, application_id="app-a")
    other = AccountIdentity(namespace="qq.bot.openid", account_id=SELF, application_id="app-b")
    assert uin != first != other
    assert PersonIdentity(account=uin, subject_id=USER) != PersonIdentity(
        account=first, subject_id=USER
    )
    assert PersonIdentity(account=uin, subject_id=USER, tenant="one") != PersonIdentity(
        account=uin, subject_id=USER, tenant="two"
    )


@pytest.mark.parametrize("value", ["0123", 123, True, "1.0"])
def test_personal_qq_identity_rejects_coercion_or_noncanonical_identifiers(value):
    with pytest.raises(ValidationError):
        AccountIdentity(namespace="qq.uin", account_id=value)


def test_official_openid_requires_application_and_cannot_enter_legacy_registry():
    with pytest.raises(ValidationError):
        AccountIdentity(namespace="qq.bot.openid", account_id="openid")
    port = CapturePort()
    port.binding = TransportSource(
        driver_id="test.official",
        instance_id=PLATFORM,
        account=AccountIdentity(
            namespace="qq.bot.openid", account_id="opaque", application_id="app"
        ),
    )
    with pytest.raises(ValueError):
        register_port(port)


def test_person_scene_account_and_tenant_cannot_be_implicitly_merged():
    account = binding().account
    owner = PersonIdentity(account=account, subject_id=USER)
    scene = ConversationIdentity(
        account=account, kind="private", conversation_id=USER, tenant="other"
    )
    with pytest.raises(ValidationError):
        PrivacyScope(owner=owner, conversation=scene, actor_key="actor", scope_key="scope")


def test_contracts_do_not_accept_model_selected_authority_or_routes():
    with pytest.raises(ValidationError):
        TransportSource.model_validate({**binding().model_dump(), "verified": True})
    with pytest.raises(ValidationError):
        operation(CapturePort()).model_validate(
            {**operation(CapturePort()).model_dump(), "allow_send": True}
        )
    with pytest.raises(ValidationError):
        binding().instance_id = "changed"


def test_incoming_contract_preserves_native_event_privacy_keys_and_unknown_real_time():
    rig = Runtime(None)
    private, group = rig.event("你好"), rig.event("群消息", group="77777")
    received = datetime(2026, 11, 12, 2, tzinfo=UTC)
    first = private.communication_event(binding(), received_at=received)
    second = group.communication_event(binding(), received_at=received)
    assert first.sender == second.sender
    assert first.conversation != second.conversation
    assert first.privacy.actor_key == private.actor and first.privacy.scope_key == private.scope
    assert second.privacy.scope_key == group.scope
    assert first.event_id == private.event_id and first.native_id == private.message_id
    assert first.occurred_at is None and first.received_at == received
    assert first.content == (MessagePart(kind="text", text="你好"),)


def test_incoming_contract_rejects_unzoned_processing_time():
    incoming = Runtime(None).event()
    with pytest.raises(ValidationError):
        incoming.communication_event(binding(), received_at=datetime(2026, 11, 12))
    model = incoming.communication_event(binding(), received_at=datetime.now(UTC)).model_dump()
    model["sender"]["subject_id"] = "23456"
    with pytest.raises(ValidationError):
        IncomingEvent.model_validate(model)


@pytest.mark.parametrize("support", ["available", "partial", "unknown", "unsupported"])
def test_capability_contract_preserves_source_and_verification_level(support):
    capability = Capability(
        action="private_message", support=support, source="deployment", verification="declared"
    )
    assert capability.support == support
    assert capability.source == "deployment" and capability.verification == "declared"
    assert capability.checked_at is None


@pytest.mark.parametrize(
    ("status", "evidence", "external"),
    [
        ("accepted", "api_acknowledged", None),
        ("sent", "object_created", "id-1"),
        ("verified", "state_checked", None),
    ],
)
def test_execution_evidence_does_not_confuse_ack_object_creation_and_verification(
    status, evidence, external
):
    result = OperationResult(
        status=status, dispatch="attempted", evidence=evidence, external_id=external
    )
    legacy = to_legacy_result(result)
    assert legacy.status == status and legacy.external_id == external
    assert "delivered" not in result.model_dump_json() and "read" not in result.model_dump()


def test_success_without_the_required_object_or_verification_evidence_is_rejected():
    for values in (
        {"status": "sent", "evidence": "object_created"},
        {"status": "verified", "evidence": "api_acknowledged"},
        {"status": "accepted", "evidence": "state_checked"},
    ):
        with pytest.raises(ValidationError):
            OperationResult(dispatch="attempted", **values)


def test_unexecuted_and_denied_are_distinct_from_unknown_after_dispatch():
    for status in ("not_executed", "denied"):
        with pytest.raises(ValidationError):
            OperationResult(status=status, dispatch="attempted")
        assert (
            to_legacy_result(OperationResult(status=status, dispatch="not_dispatched")).status
            == "cancelled"
        )
    unknown = OperationResult(
        status="unknown", dispatch="unknown", error=AdapterError(code="unknown_after_dispatch")
    )
    assert to_legacy_result(unknown).status == "unknown"


@pytest.mark.parametrize("group", [None, "98765"])
async def test_existing_onebot_adapter_executes_a_typed_private_or_group_operation(group):
    bot = Bot()
    raw = QQAdapter(PLATFORM, SELF, bot)
    port = register_port(raw)
    assert isinstance(port, OneBotPort) and isinstance(port, MessagePort)
    guard = AsyncMock(return_value=True)
    result = await port.send(operation(port, group=group), before_dispatch=guard)
    assert result.status == "sent" and result.evidence == "object_created"
    assert result.dispatch == "attempted"
    assert bot.calls[0][0] == ("send_group_msg" if group else "send_private_msg")
    assert bot.calls[0][1]["group_id" if group else "user_id"] == (group or USER)
    guard.assert_awaited_once()


def test_onebot_standard_capability_is_partial_and_not_claimed_as_real_acceptance():
    port = OneBotPort(QQAdapter(PLATFORM, SELF, Bot(), extensions={"send_poke"}))
    caps = {c.action: c for c in port.capability_set()}
    assert caps["private_message"].support == "partial"
    assert caps["private_message"].source == "specification"
    assert caps["private_message"].verification == "unverified"
    assert caps["poke"].source == "deployment" and caps["poke"].verification == "declared"
    assert caps["add_friend"].support == "unsupported"


async def test_image_contract_is_preserved_without_rewriting_existing_image_sender():
    bot = Bot()
    port = OneBotPort(QQAdapter(PLATFORM, SELF, bot))
    request = operation(port).model_copy(
        update={
            "content": (
                MessagePart(kind="image", reference="authorized-image", media_type="image/png"),
            )
        }
    )
    result = await port.send(request, before_dispatch=AsyncMock(return_value=True))
    assert result.status == "unsupported" and result.dispatch == "not_dispatched"
    assert bot.calls == []


async def test_mismatched_target_and_withdrawn_permission_never_reach_onebot():
    bot = Bot()
    port = OneBotPort(QQAdapter(PLATFORM, SELF, bot))
    with pytest.raises(ValueError):
        operation_from_qq(
            port.binding, route(), "private_message", "23456", {"text": "wrong"}, "id"
        )
    result = await port.send(operation(port), before_dispatch=AsyncMock(return_value=False))
    assert result.status == "cancelled" and result.dispatch == "not_dispatched"
    assert bot.calls == []


async def test_final_onebot_permission_guard_survives_awaited_temporary_member_query():
    bot = Bot()
    entered, release = asyncio.Event(), asyncio.Event()
    allowed = True

    async def member_lookup():
        entered.set()
        await release.wait()
        return {"group_id": 98765, "user_id": int(USER)}

    async def guard():
        return allowed

    bot.responses["get_group_member_info"] = member_lookup
    port = OneBotPort(QQAdapter(PLATFORM, SELF, bot))
    row = route(group="98765")
    task = asyncio.create_task(
        dispatch_qq(port, row, "private_message", USER, {"text": "private"}, "id", guard)
    )
    await asyncio.wait_for(entered.wait(), timeout=3)
    allowed = False
    release.set()
    assert (await asyncio.wait_for(task, timeout=3)).status == "cancelled"
    assert [name for name, _ in bot.calls] == ["get_group_member_info"]


@pytest.mark.parametrize("group", [None, "77777"])
async def test_alternative_port_runs_through_the_original_business_queue(runtime, group):
    original, _ = await runtime.seed(group=group)
    identifier = await runtime.operation(original, "group_message" if group else "private_message")
    result = await runtime.chat.qq.execute(identifier)
    assert result["status"] == "sent"
    assert isinstance(runtime.chat.qq.adapters[(PLATFORM, SELF)], QQPortView)
    (request,) = runtime.port.calls
    assert request.privacy.actor_key == original["actor"]
    assert request.privacy.scope_key == original["scope"]
    assert request.operation_id == identifier
    assert request.route.target_id == (group or USER)
    assert (await runtime.chat.qq.ledger.operation(identifier))["status"] == "sent"


async def test_unsupported_driver_capability_is_explicit_and_has_no_side_effect(runtime):
    original, _ = await runtime.seed()
    runtime.port.support = "unsupported"
    identifier = await runtime.operation(original)
    assert (await runtime.chat.qq.execute(identifier))["status"] == "unsupported"
    assert runtime.port.calls == []
    assert (await runtime.chat.qq.ledger.operation(identifier))["status"] == "unsupported"


async def test_supported_text_action_does_not_authorize_an_undeclared_audio_type(runtime):
    original, _ = await runtime.seed()
    result = await dispatch_qq(
        runtime.chat.qq.adapters[(PLATFORM, SELF)],
        original,
        "private_message",
        USER,
        {"record_path": "/not-read-by-text-driver.wav"},
        "typed-audio",
        AsyncMock(return_value=True),
    )
    assert result.status == "unsupported" and runtime.port.calls == []


async def test_unknown_result_is_terminal_and_old_schema_and_task_survive_restart(runtime):
    original, _ = await runtime.seed()
    runtime.port.result = OperationResult(
        status="unknown", dispatch="attempted", error=AdapterError(code="timeout")
    )
    with runtime.chat.store._connect() as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    identifier = await runtime.operation(original)
    assert (await runtime.chat.qq.execute(identifier))["status"] == "unknown"
    assert (await runtime.chat.qq.execute(identifier))["status"] == "unknown"
    assert len(runtime.port.calls) == 1
    await runtime.chat.close()
    await runtime.start()
    runtime.chat.qq.register(runtime.port)
    assert (await runtime.chat.qq.execute(identifier))["status"] == "unknown"
    assert len(runtime.port.calls) == 1
    with runtime.chat.store._connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
        assert tables == {
            r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }


@pytest.mark.parametrize("withdrawal", ["halt", "dnd", "source"])
async def test_new_port_cannot_bypass_old_halt_contact_or_source_permission(runtime, withdrawal):
    original, evidence = await runtime.seed()
    identifier = await runtime.operation(original, evidence=evidence)
    if withdrawal == "halt":
        await runtime.chat.activity.halt()
    elif withdrawal == "dnd":
        runtime.chat.settings.qq.per_contact[USER] = ContactPolicy(dnd=True)
    else:
        assert await runtime.chat.memory.delete(original["actor"], original["scope"], evidence[0])
    assert (await runtime.chat.qq.execute(identifier))["status"] in {"denied", "cancelled"}
    assert runtime.port.calls == []


async def test_exception_or_invalid_receipt_after_dispatch_is_unknown_and_never_repeated(tmp_path):
    for mode in ("exception", "invalid-result"):
        rig = Runtime(tmp_path / f"communication-{mode}.sqlite3")
        try:
            await rig.start()
            port = CapturePort()
            rig.chat.qq.register(port)
            source, _ = await rig.seed()
            if mode == "exception":
                port.failure_after_dispatch = ValueError("private transport payload and secret")
            else:
                port.result = {"status": "sent", "dispatch": "attempted"}
            identifier = await rig.operation(source)
            assert (await rig.chat.qq.execute(identifier))["status"] == "unknown"
            assert (await rig.chat.qq.execute(identifier))["status"] == "unknown"
            assert len(port.calls) == 1
            recorded = await rig.chat.qq.ledger.operation(identifier)
            assert recorded["status"] == "unknown"
            assert "secret" not in str(recorded["result"])
        finally:
            for chat in reversed(rig.services):
                if chat.run_id is not None:
                    await chat.close()


def test_success_unknown_and_cancellation_cannot_claim_the_wrong_dispatch_stage():
    for status, evidence, external in (
        ("accepted", "api_acknowledged", None),
        ("sent", "object_created", "receipt"),
        ("verified", "state_checked", None),
        ("unknown", "none", None),
    ):
        with pytest.raises(ValidationError):
            OperationResult(
                status=status,
                dispatch="not_dispatched",
                evidence=evidence,
                external_id=external,
            )
    with pytest.raises(ValidationError):
        OperationResult(status="cancelled", dispatch="attempted")


def test_capability_verification_timestamp_rejects_naive_time_and_normalizes_utc():
    values = {
        "action": "private_message",
        "support": "available",
        "source": "probe",
        "verification": "probed",
    }
    with pytest.raises(ValidationError):
        Capability(**values, checked_at=datetime(2026, 11, 12, 10))
    model = Capability(
        **values,
        checked_at=datetime(2026, 11, 12, 10, tzinfo=timezone(timedelta(hours=8))),
    )
    assert model.checked_at == datetime(2026, 11, 12, 2, tzinfo=UTC)
    assert model.checked_at.tzinfo is UTC


async def test_new_read_operation_requires_permission_without_native_write():
    bot = Bot()
    port = OneBotPort(QQAdapter(PLATFORM, SELF, bot, extensions={"get_qzone_feeds"}))
    public = {
        "platform_id": PLATFORM,
        "self_id": SELF,
        "user_id": SELF,
        "group_id": None,
        "actor": json.dumps(["aiocqhttp", SELF, SELF]),
        "scope": "@qq-public:" + json.dumps([PLATFORM, SELF]),
    }
    request = operation_from_qq(port.binding, public, "qzone_feeds", SELF, {}, "read-1")
    result = await port.send(request, before_dispatch=AsyncMock(return_value=False))
    assert result.status == "denied" and result.dispatch == "not_dispatched"
    assert bot.calls == []
