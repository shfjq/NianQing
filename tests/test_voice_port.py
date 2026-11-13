"""Neutral audio operations through the existing TTS policy and durable QQ ledger."""

import asyncio
import io
import json
import stat
import wave
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError
from test_qq_adapter import Bot
from test_qq_social import PLATFORM, SELF
from test_voice_send import artifact, operations, send
from test_voice_send import rig as rig

from nianqing.communication import (
    AccountIdentity,
    AdapterError,
    Capability,
    MessagePart,
    MessagePort,
    OperationResult,
    TransportSource,
)
from nianqing.qq_adapter import QQAdapter
from nianqing.qq_port import OneBotPort, operation_from_qq


class CaptureAudioPort:
    """No platform SDK, native segment type, protocol method or network client."""

    def __init__(self):
        self.binding = TransportSource(
            driver_id="test.audio-capture",
            instance_id=PLATFORM,
            account=AccountIdentity(namespace="qq.uin", account_id=SELF),
        )
        self.support = "available"
        self.message_types = ("audio",)
        self.entered = 0
        self.calls = []
        self.paths = []
        self.before_guard = None
        self.failure = None
        self.result = OperationResult(
            status="sent",
            dispatch="attempted",
            evidence="object_created",
            external_id="audio-object-1",
        )

    def capability_set(self):
        return tuple(
            Capability(
                action=action,
                support=self.support,
                source="driver",
                verification="declared",
                message_types=self.message_types,
            )
            for action in ("private_message", "group_message")
        )

    async def send(self, operation, *, before_dispatch):
        self.entered += 1
        path = Path(operation.content[0].reference)
        self.paths.append(path)
        assert path.is_absolute() and path.suffix == ".wav"

        def inspect_permissions():
            assert stat.S_IMODE(path.stat().st_mode) == 0o600
            assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700

        await asyncio.to_thread(inspect_permissions)
        if self.before_guard is not None:
            await self.before_guard(operation)
        if await before_dispatch() is not True:
            return OperationResult(
                status="denied",
                dispatch="not_dispatched",
                error=AdapterError(code="permission_denied"),
            )
        with wave.open(str(path), "rb") as audio:
            assert audio.getnchannels() == 1 and audio.getframerate() == 16000
            assert audio.readframes(audio.getnframes())
        self.calls.append(operation)
        if self.failure is not None:
            raise self.failure
        return self.result


def register(runtime):
    port = CaptureAudioPort()
    assert isinstance(port, MessagePort)
    runtime.chat.qq.register(port)
    return port


@pytest.mark.parametrize("group", [None, "70001"])
async def test_neutral_audio_port_preserves_private_group_contract_and_file_lifecycle(rig, group):
    runtime, backend = rig
    route, result = await artifact(runtime, backend, group=group)
    port = register(runtime)
    outcome = await send(runtime, backend, route, result)
    assert outcome.status == "returned"
    assert len(port.calls) == 1 and runtime.adapter.calls == []
    operation = port.calls[0]
    assert operation.action == ("group_message" if group else "private_message")
    assert operation.route.target_id == (group or route["user_id"])
    assert operation.route.source.account.account_id == SELF
    assert operation.privacy.actor_key == route["actor"]
    assert operation.privacy.scope_key == route["scope"]
    assert len(operation.content) == 1
    assert operation.content[0].kind == "audio"
    assert operation.content[0].media_type == "audio/wav"
    assert operation.content[0].sha256 == result.audio.sha256
    assert not port.paths[0].exists() and not port.paths[0].parent.exists()
    rows = await operations(runtime)
    assert len(rows) == 1 and rows[0]["id"] == operation.operation_id
    assert rows[0]["status"] == "sent"
    assert json.loads(rows[0]["result"])["external_id"] == "audio-object-1"
    assert str(port.paths[0]) not in str(rows)
    assert "base64" not in str(rows) and "仅此场景" not in str(rows)
    assert result.delivery_status == "not_attempted"


@pytest.mark.parametrize("invalid", ["digest", "kind"])
def test_audio_handoff_digest_is_validated_and_cannot_be_attached_to_text(invalid):
    values = {
        "kind": "audio",
        "reference": "/not-read.wav",
        "media_type": "audio/wav",
        "sha256": "a" * 64,
    }
    if invalid == "digest":
        values["sha256"] = "not-a-sha256"
    else:
        values = {"kind": "text", "text": "ordinary text", "sha256": "a" * 64}
    with pytest.raises(ValidationError):
        MessagePart(**values)
    assert "sha256" not in MessagePart(kind="text", text="ordinary text").model_dump()


async def test_onebot_refuses_unbound_audio_reference_without_reading_or_sending():
    from test_qq_social import Runtime

    bot = Bot()
    port = OneBotPort(QQAdapter(PLATFORM, SELF, bot))
    route = Runtime(None).route()
    operation = operation_from_qq(
        port.binding,
        route,
        "private_message",
        route["user_id"],
        {"record_path": "/never-read-unbound-audio.wav"},
        "unbound-audio",
    )
    result = await port.send(operation, before_dispatch=AsyncMock(return_value=True))
    assert result.status == "unsupported" and result.dispatch == "not_dispatched"
    assert bot.calls == []


@pytest.mark.parametrize("denial", ["unsupported", "unknown", "no_audio"])
async def test_voice_capability_refusal_never_enters_driver_or_legacy_fallback(rig, denial):
    runtime, backend = rig
    route, result = await artifact(runtime, backend)
    port = register(runtime)
    if denial == "no_audio":
        port.message_types = ("text",)
    else:
        port.support = denial
    outcome = await send(runtime, backend, route, result)
    assert outcome.status == "unsupported"
    assert port.entered == 0 and port.calls == [] and runtime.adapter.calls == []
    assert (await operations(runtime))[0]["status"] == "unsupported"


@pytest.mark.parametrize(
    "withdrawal", ["permission", "halt", "source", "file", "binding", "account", "expiry"]
)
async def test_final_audio_guard_rechecks_source_content_account_and_fixed_expiry(rig, withdrawal):
    runtime, backend = rig
    route, result = await artifact(runtime, backend)
    port = register(runtime)

    async def withdraw(operation):
        if withdrawal == "permission":
            runtime.chat.settings.tts.send_enabled = False
        elif withdrawal == "halt":
            await runtime.chat.activity.halt()
        elif withdrawal == "source":
            await runtime.chat.tools._db(
                lambda conn: runtime.chat.memory._invalidate(conn, route["actor"])
            )
        elif withdrawal == "file":
            output = io.BytesIO()
            with wave.open(output, "wb") as audio:
                audio.setnchannels(1)
                audio.setsampwidth(2)
                audio.setframerate(16000)
                audio.writeframes(b"\x01\0" * 1600)
            replacement = output.getvalue()
            assert replacement != result.audio.data
            await asyncio.to_thread(Path(operation.content[0].reference).write_bytes, replacement)
        elif withdrawal == "binding":
            port.binding = port.binding.model_copy(
                update={"account": AccountIdentity(namespace="qq.uin", account_id="88888")}
            )
        elif withdrawal == "account":
            runtime.chat.qq.adapters[(PLATFORM, SELF)].self_id = "88888"
        else:
            runtime.advance(minutes=6)
            # Increasing a live setting must not extend the already queued task.
            runtime.chat.settings.tts.send_ttl_seconds = 3600

    port.before_guard = withdraw
    outcome = await send(runtime, backend, route, result)
    assert outcome.status in {"denied", "unknown"}
    assert port.entered == 1 and port.calls == [] and runtime.adapter.calls == []
    assert all(not p.exists() and not p.parent.exists() for p in port.paths)
    row = (await operations(runtime))[0]
    assert row["status"] in {"cancelled", "denied", "unknown", "expired"}


@pytest.mark.parametrize("failure", ["timeout", "unknown", "malformed"])
async def test_voice_unknown_receipts_survive_restart_without_replay_or_channel_switch(
    rig, failure
):
    runtime, backend = rig
    route, result = await artifact(runtime, backend)
    port = register(runtime)
    if failure == "timeout":
        port.failure = TimeoutError("private-voice-endpoint-and-key-must-not-be-logged")
    elif failure == "unknown":
        port.result = OperationResult(status="unknown", dispatch="attempted")
    else:
        port.result = None
    assert (await send(runtime, backend, route, result)).status == "unknown"
    assert (await send(runtime, backend, route, result)).status == "denied"
    assert len(port.calls) == 1 and runtime.adapter.calls == []
    assert all(not p.exists() for p in port.paths)
    rows = await operations(runtime)
    assert rows[0]["status"] == "unknown" and "endpoint-and-key" not in str(rows)
    old = runtime.chat
    tts, tools = old.settings.tts, old.settings.tools
    await old.close()
    new = await runtime.start()
    new.settings.tts, new.settings.tools = tts, tools
    new.qq.register(port)
    runtime.advance(minutes=6)
    await new.qq.ledger.recover()
    assert (await send(runtime, backend, route, result)).status == "denied"
    assert len(port.calls) == 1 and runtime.adapter.calls == []
    assert (await operations(runtime))[0]["status"] == "unknown"


async def test_voice_cancellation_keeps_unknown_receipt_and_releases_private_handoff(rig):
    runtime, backend = rig
    route, result = await artifact(runtime, backend)
    port = register(runtime)
    entered = asyncio.Event()

    async def waiting(_operation):
        entered.set()
        await asyncio.Event().wait()

    port.before_guard = waiting
    task = asyncio.create_task(send(runtime, backend, route, result))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert port.calls == []
    assert all(not p.exists() and not p.parent.exists() for p in port.paths)
    assert (await operations(runtime))[0]["status"] == "unknown"
    assert (await send(runtime, backend, route, result)).status == "denied"


async def test_final_wav_validation_await_cannot_hide_withdrawn_voice_authorization(
    rig, monkeypatch
):
    import nianqing.voice_send as voice_send

    runtime, backend = rig
    route, result = await artifact(runtime, backend)
    port = register(runtime)
    original = voice_send.validate_wav
    withdrawn = False

    async def revoke_after_validate(data, policy):
        nonlocal withdrawn
        verified = await original(data, policy)
        if port.entered:
            runtime.chat.settings.tts.voice_authorized = False
            withdrawn = True
        return verified

    monkeypatch.setattr(voice_send, "validate_wav", revoke_after_validate)
    outcome = await send(runtime, backend, route, result)
    assert withdrawn and outcome.status in {"denied", "unknown"}
    assert port.entered == 1 and port.calls == [] and runtime.adapter.calls == []
    assert all(not path.exists() for path in port.paths)
