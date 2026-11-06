"""TTS generation-only contracts, budgets, voice grants and privacy revocation."""

import asyncio
import io
import json
import wave

import pytest

from nianqing.config import Settings
from nianqing.service import ChatService
from nianqing.storage import Storage


def wav_bytes():
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(b"\0\0" * 1600)
    return output.getvalue()


class Backend:
    def __init__(self):
        self.calls = []
        self.voice = "authorized-voice"
        self.fail_local = False
        self.output = wav_bytes()
        self.on_call = None

    async def voice_matches(self, provider_id, voice_id):
        return voice_id == self.voice

    async def local_allowed(self, provider_id, allowed_hosts):
        return provider_id == "local-tts"

    async def synthesize(self, provider_id, text, voice_id):
        self.calls.append((provider_id, text, voice_id))
        if self.on_call:
            await self.on_call()
        if self.fail_local and provider_id == "local-tts":
            raise RuntimeError("private-failure-never-log")
        if isinstance(self.output, Exception):
            raise self.output
        return self.output


@pytest.fixture
async def runtime(tmp_path):
    settings = Settings.model_validate(
        {
            "tts": {
                "enabled": True,
                "local_provider_id": "local-tts",
                "cloud_provider_id": "cloud-tts",
                "voice_id": "authorized-voice",
                "voice_authorized": True,
            },
            "tools": {
                "enabled": True,
                "allowed_names": ["speech.synthesize"],
                "allowed_scopes": ["private"],
                "allow_side_effects": True,
            },
        }
    )
    chat = ChatService(settings, Storage(tmp_path / "tts.sqlite3"))
    await chat.start()
    await chat.store.claim("source", "private", "person", chat.run_id)
    yield chat, Backend()
    await chat.close()


async def synthesize(chat, backend, text="今天我们聊聊星空。", **values):
    return await chat.tts.synthesize(
        backend,
        text,
        **{
            "actor": "person",
            "scope": "private",
            "event_id": "source",
            "revision": 0,
            **values,
        },
    )


async def test_authorized_voice_produces_verified_handoff_and_private_metadata(runtime):
    chat, backend = runtime
    text = "这是仅本场景可读的合成正文"
    result = await synthesize(chat, backend, text)
    assert backend.calls == [("local-tts", text, "authorized-voice")]
    assert result.status == "generated" and result.delivery_status == "not_attempted"
    assert result.audio.source == "tts:sha256:" + result.audio.sha256
    assert result.audio.format == "wav" and "RIFF" not in repr(result)
    audio = await chat.tts.prepare_handoff(
        backend, result, actor="person", scope="private", event_id="source"
    )
    assert audio is result.audio and audio.data.startswith(b"RIFF")
    assert (
        await chat.tts.prepare_handoff(
            backend, result, actor="another", scope="private", event_id="source"
        )
        is None
    )
    records = await chat.tools._db(
        lambda conn: [dict(r) for r in conn.execute("SELECT * FROM audit WHERE category='tts'")]
    )
    assert len(records) == 1 and records[0]["event_id"] == "source"
    metadata = json.loads(records[0]["outcome"])
    assert metadata["sha256"] == audio.sha256 and metadata["delivery_status"] == "not_attempted"
    assert text not in str(records) and "RIFF" not in str(records)
    assert await chat.memory.list("person", "private") == []


@pytest.mark.parametrize(
    "mode,authorized,fallback,side_effects,expected",
    [
        ("Local", True, True, True, ["local-tts"]),
        ("Auto", False, True, True, ["local-tts"]),
        ("Auto", True, False, True, ["local-tts"]),
        ("Auto", True, True, False, ["local-tts"]),
        ("Auto", True, True, True, ["local-tts", "cloud-tts"]),
        ("Cloud", False, False, True, []),
        ("Cloud", True, False, False, []),
        ("Cloud", True, False, True, ["cloud-tts"]),
    ],
)
async def test_modes_never_call_cloud_without_all_grants(
    runtime, mode, authorized, fallback, side_effects, expected
):
    chat, backend = runtime
    chat.settings.tts.mode = mode
    chat.settings.tts.cloud_authorized = authorized
    chat.settings.tts.allow_cloud_fallback = fallback
    chat.settings.tools.allow_side_effects = side_effects
    backend.fail_local = True
    result = await synthesize(chat, backend)
    assert [call[0] for call in backend.calls] == expected
    assert (result.status == "generated") == bool(expected and expected[-1] == "cloud-tts")


@pytest.mark.parametrize(
    "change",
    [
        "scope",
        "actor",
        "revision",
        "halt",
        "budget",
        "disabled",
        "voice_grant",
        "voice_id",
        "tool_name",
    ],
)
async def test_rejection_prevents_generation(runtime, change):
    chat, backend = runtime
    values = {}
    if change == "scope":
        values["scope"] = "another-group"
    elif change == "actor":
        values["actor"] = "another-person"
    elif change == "revision":
        values["revision"] = 1
    elif change == "halt":
        await chat.activity.halt()
    elif change == "budget":
        chat.settings.tools.daily_limit = 0
    elif change == "disabled":
        chat.settings.tts.enabled = False
    elif change == "voice_grant":
        chat.settings.tts.voice_authorized = False
    elif change == "voice_id":
        chat.settings.tts.voice_id = "not-the-authorized-voice"
    else:
        chat.settings.tools.allowed_names.clear()
    result = await synthesize(chat, backend, **values)
    assert result.status == "denied" and result.audio is None and backend.calls == []


@pytest.mark.parametrize("text", [None, "", "  ", "长" * 2001, "bad\x00text"])
async def test_invalid_text_is_not_silently_truncated_or_synthesized(runtime, text):
    chat, backend = runtime
    result = await synthesize(chat, backend, text)
    assert result.reason == "tts_invalid_text" and backend.calls == []


@pytest.mark.parametrize(
    "output,status",
    [
        (b"ID3-not-wav", "failed"),
        ("https://untrusted.invalid/voice.wav", "failed"),
        (RuntimeError("private-failure-never-log"), "failed"),
        (NotImplementedError(), "unsupported"),
        (TimeoutError("private-failure-never-log"), "unknown"),
    ],
)
async def test_invalid_output_failure_and_timeout_are_never_delivery_success(
    runtime, output, status
):
    chat, backend = runtime
    backend.output = output
    result = await synthesize(chat, backend)
    assert result.status == status and result.audio is None
    assert result.delivery_status == "not_attempted"
    audit = await chat.tools._db(
        lambda conn: str([dict(r) for r in conn.execute("SELECT * FROM audit")])
    )
    assert "private-failure-never-log" not in audit and "untrusted.invalid" not in audit
    assert await chat.memory.list("person", "private") == []
    assert (await synthesize(chat, backend)).status == "denied"
    assert len(backend.calls) == 1


async def test_fallback_has_separate_budget_and_unknown_work_is_not_repeated(runtime):
    chat, backend = runtime
    chat.settings.tts.mode = "Auto"
    chat.settings.tts.cloud_authorized = chat.settings.tts.allow_cloud_fallback = True
    chat.settings.tools.request_limit = 1
    backend.fail_local = True
    assert (await synthesize(chat, backend)).audio is None
    assert [c[0] for c in backend.calls] == ["local-tts"]


@pytest.mark.parametrize("change", ["voice", "scope", "revision", "halt"])
async def test_revocation_during_generation_discards_output(runtime, change):
    chat, backend = runtime

    async def revoke():
        if change == "voice":
            chat.settings.tts.voice_authorized = False
        elif change == "scope":
            chat.settings.tools.allowed_scopes.clear()
        elif change == "revision":
            await chat.tools._db(lambda conn: chat.memory._invalidate(conn, "person"))
        else:
            await chat.activity.halt()

    backend.on_call = revoke
    result = await synthesize(chat, backend)
    assert result.status != "generated" and result.audio is None
    assert len(backend.calls) == 1


async def test_cancelled_call_is_recorded_unknown_and_never_replayed(runtime):
    chat, backend = runtime
    started = asyncio.Event()

    async def pause():
        started.set()
        await asyncio.Event().wait()

    backend.on_call = pause
    task = asyncio.create_task(synthesize(chat, backend))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert (await synthesize(chat, backend)).status == "denied"
    assert len(backend.calls) == 1
    calls = await chat.tools._db(
        lambda conn: [dict(r) for r in conn.execute("SELECT * FROM tool_calls")]
    )
    assert calls[0]["status"] == "unknown"


async def test_handoff_after_permission_change_or_restart_is_denied(runtime):
    chat, backend = runtime
    result = await synthesize(chat, backend)
    chat.settings.tts.voice_authorized = False
    assert (
        await chat.tts.prepare_handoff(
            backend, result, actor="person", scope="private", event_id="source"
        )
        is None
    )
    chat.settings.tts.voice_authorized = True
    await chat.close()
    await chat.start()
    assert (
        await chat.tts.prepare_handoff(
            backend, result, actor="person", scope="private", event_id="source"
        )
        is None
    )
    assert (await synthesize(chat, backend)).status == "denied"
    records = await chat.tools._db(
        lambda conn: [dict(r) for r in conn.execute("SELECT * FROM audit WHERE category='tts'")]
    )
    assert any(json.loads(row["outcome"])["status"] == "generated" for row in records)
    assert len(backend.calls) == 1


async def test_chat_correction_handoff_uses_committed_revision_and_preserves_reply(runtime):
    chat, backend = runtime
    chat.settings.tts.chat_enabled = True

    async def answer():
        return "我记住了你的新偏好。"

    assert await chat.respond(
        event_id="first", scope="private", actor="person", prompt="我喜欢喝茶", generate=answer
    )
    captured = []

    async def hook(text, revision):
        result = await chat.tts.synthesize(
            backend,
            text,
            actor="person",
            scope="private",
            event_id="correction",
            revision=revision,
            source_kind="chat_reply",
        )
        captured.append(result)

    reply = await chat.respond(
        event_id="correction",
        scope="private",
        actor="person",
        prompt="我喜欢咖啡",
        generate=answer,
        synthesize_reply=hook,
    )
    assert reply == "我记住了你的新偏好。"
    assert captured[0].status == "generated" and captured[0].revision > 0


@pytest.mark.parametrize("source", ["speech", "vision"])
async def test_origin_local_mode_blocks_cloud_tts_for_derived_reply(runtime, source):
    chat, backend = runtime
    origin = getattr(chat.settings, source)
    origin.enabled = True
    chat.settings.tools.allowed_names.append(
        "speech.transcribe" if source == "speech" else "vision.analyze"
    )
    chat.settings.tts.mode = "Cloud"
    chat.settings.tts.cloud_authorized = True
    result = await synthesize(chat, backend, privacy_sources=(source,))
    assert result.status == "denied" and backend.calls == []
    origin.mode = "Auto"
    origin.cloud_authorized = origin.allow_cloud_fallback = True
    assert (await synthesize(chat, backend, privacy_sources=(source,))).status == "generated"
