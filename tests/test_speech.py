"""STT budget, authorization, uncertain provenance and failure boundaries."""

import asyncio
from types import SimpleNamespace

import pytest

from nianqing.config import Settings
from nianqing.service import ChatService
from nianqing.speech import SpeechUnavailable
from nianqing.storage import Storage

AUDIO = SimpleNamespace(
    sha256="a" * 64,
    source="qq-audio:sha256:" + "a" * 64,
    format="wav",
    duration_seconds=0.1,
    data=b"not-used-by-test-backend",
)


class Backend:
    def __init__(self):
        self.calls = []
        self.local_failure = False
        self.output = "我喜欢喝茶"
        self.after_call = None

    async def local_allowed(self, provider_id, allowed_hosts):
        return provider_id in {"local-stt", "local-chat"}

    async def transcribe(self, provider_id, audio):
        self.calls.append(provider_id)
        if self.local_failure and provider_id == "local-stt":
            raise RuntimeError("secret-transport-message")
        if self.after_call:
            await self.after_call()
        if isinstance(self.output, Exception):
            raise self.output
        return self.output


@pytest.fixture
async def runtime(tmp_path):
    settings = Settings.model_validate(
        {
            "speech": {
                "enabled": True,
                "local_provider_id": "local-stt",
                "cloud_provider_id": "cloud-stt",
            },
            "tools": {
                "enabled": True,
                "allowed_names": ["speech.transcribe"],
                "allowed_scopes": ["private"],
                "allow_side_effects": True,
            },
        }
    )
    chat = ChatService(settings, Storage(tmp_path / "stt.sqlite3"))
    await chat.start()
    await chat.store.claim("source", "private", "person", chat.run_id)
    yield chat, Backend()
    await chat.close()


async def transcribe(chat, backend, **overrides):
    return await chat.speech.transcribe(
        backend,
        AUDIO,
        **{
            "actor": "person",
            "scope": "private",
            "event_id": "source",
            "revision": 0,
            **overrides,
        },
    )


@pytest.mark.parametrize(
    "mode,authorized,fallback,side_effects,expected",
    [
        ("Local", True, True, True, ["local-stt"]),
        ("Auto", False, True, True, ["local-stt"]),
        ("Auto", True, False, True, ["local-stt"]),
        ("Auto", True, True, False, ["local-stt"]),
        ("Auto", True, True, True, ["local-stt", "cloud-stt"]),
        ("Cloud", False, False, True, []),
        ("Cloud", True, False, False, []),
        ("Cloud", True, False, True, ["cloud-stt"]),
    ],
)
async def test_modes_cannot_upload_without_authorization(
    runtime, mode, authorized, fallback, side_effects, expected
):
    chat, backend = runtime
    chat.settings.speech.mode = mode
    chat.settings.speech.cloud_authorized = authorized
    chat.settings.speech.allow_cloud_fallback = fallback
    chat.settings.tools.allow_side_effects = side_effects
    backend.local_failure = True
    if expected and expected[-1] == "cloud-stt":
        result = await transcribe(chat, backend)
        assert result["text"] == "我喜欢喝茶" and result["confidence"] <= 0.6
    else:
        with pytest.raises(SpeechUnavailable):
            await transcribe(chat, backend)
    assert backend.calls == expected


@pytest.mark.parametrize("failure", ["scope", "actor", "disabled", "budget", "halt", "revision"])
async def test_guard_denies_before_backend(runtime, failure):
    chat, backend = runtime
    values = {}
    if failure == "scope":
        values["scope"] = "group"
    elif failure == "actor":
        values["actor"] = "another-person"
    elif failure == "disabled":
        chat.settings.speech.enabled = False
    elif failure == "budget":
        chat.settings.tools.daily_limit = 0
    elif failure == "halt":
        await chat.activity.halt()
    elif failure == "revision":
        values["revision"] = 1
    with pytest.raises(SpeechUnavailable):
        await transcribe(chat, backend, **values)
    assert backend.calls == []


async def test_fallback_and_repeat_consume_no_unbounded_calls(runtime):
    chat, backend = runtime
    chat.settings.speech.mode = "Auto"
    chat.settings.speech.cloud_authorized = chat.settings.speech.allow_cloud_fallback = True
    chat.settings.tools.request_limit = 1
    backend.local_failure = True
    for _ in range(2):
        with pytest.raises(SpeechUnavailable):
            await transcribe(chat, backend)
    assert backend.calls == ["local-stt"]


@pytest.mark.parametrize(
    "response",
    [
        None,
        "",
        "\x00secret",
        "长" * 2001,
        RuntimeError("secret-error"),
        NotImplementedError(),
        TimeoutError(),
    ],
)
async def test_bad_response_is_not_saved_or_exposed(runtime, response):
    chat, backend = runtime
    backend.output = response
    with pytest.raises(SpeechUnavailable) as error:
        await transcribe(chat, backend)
    assert "secret" not in str(error.value)
    assert await chat.memory.list("person", "private") == []
    audit = await chat.tools._db(
        lambda conn: str([tuple(r) for r in conn.execute("SELECT * FROM audit")])
    )
    assert "secret" not in audit
    with pytest.raises(SpeechUnavailable):
        await transcribe(chat, backend)
    assert len(backend.calls) == 1


@pytest.mark.parametrize("revoke", ["permission", "halt", "revision"])
async def test_permission_withdrawal_discards_provider_output(runtime, revoke):
    chat, backend = runtime

    async def withdraw():
        if revoke == "permission":
            chat.settings.tools.allowed_scopes.clear()
        elif revoke == "halt":
            await chat.activity.halt()
        else:
            await chat.tools._db(lambda conn: chat.memory._invalidate(conn, "person"))

    backend.after_call = withdraw
    with pytest.raises(SpeechUnavailable):
        await transcribe(chat, backend)
    assert await chat.memory.list("person", "private") == []


async def test_local_transcript_cannot_be_sent_to_default_cloud_reply(runtime):
    chat, backend = runtime
    observation = await transcribe(chat, backend)
    assert await chat.speech.check_chat_route(backend, backend, "local-chat", observation)
    assert not await chat.speech.check_chat_route(backend, backend, "cloud-chat", observation)
    chat.settings.speech.mode = "Auto"
    chat.settings.speech.cloud_authorized = True
    assert not await chat.speech.check_chat_route(backend, backend, "cloud-chat", observation)
    chat.settings.speech.allow_cloud_fallback = True
    assert await chat.speech.check_chat_route(backend, backend, "cloud-chat", observation)
    chat.settings.tools.allow_side_effects = False
    assert not await chat.speech.check_chat_route(backend, backend, "cloud-chat", observation)


async def test_cancelled_recognition_does_not_replay_or_save(runtime):
    chat, backend = runtime
    started = asyncio.Event()

    async def wait_forever():
        started.set()
        await asyncio.Event().wait()

    backend.after_call = wait_forever
    task = asyncio.create_task(transcribe(chat, backend))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    with pytest.raises(SpeechUnavailable):
        await transcribe(chat, backend)
    assert len(backend.calls) == 1
    assert await chat.memory.list("person", "private") == []


async def test_transcript_persists_uncertain_and_can_be_deleted_without_recall(tmp_path):
    settings = Settings.model_validate(
        {
            "speech": {"enabled": True, "local_provider_id": "local-stt"},
            "tools": {
                "enabled": True,
                "allowed_names": ["speech.transcribe"],
                "allowed_scopes": ["private"],
            },
        }
    )
    path = tmp_path / "persistent.sqlite3"
    chat = ChatService(settings, Storage(path))
    await chat.start()
    backend = Backend()

    async def recognize():
        return await chat.speech.transcribe(
            backend, AUDIO, actor="person", scope="private", event_id="voice", revision=0
        )

    seen = []

    async def generate(context):
        seen.append(context)
        return "你提到了喝茶，识别不清楚时我会确认。"

    assert await chat.respond(
        event_id="voice",
        scope="private",
        actor="person",
        prompt="[语音]",
        transcribe_input=recognize,
        generate_contextual=generate,
    )
    assert "我喜欢喝茶" in seen[0].input_prompt
    assert all((seen[0].persona_prompt, seen[0].social_prompt, seen[0].memory_prompt))
    row = (await chat.memory.list("person", "private"))[0]
    assert row["epistemic"] == "inferred" and row["scope"] == "private"
    await chat.close()
    chat = ChatService(settings, Storage(path))
    await chat.start()
    context = await chat.memory.prepare("person", "private", "茶", include_speech=True)
    # Media routing permission does not fill a missing reply read ledger.
    assert not context.history and not context.memories
    assert await chat.memory.list("person", "private")  # Filter, not deletion.
    other = await chat.memory.prepare("person", "group", "茶")
    assert not other.history and not other.memories
    assert await chat.memory.delete("person", "private", row["id"])
    context = await chat.memory.prepare("person", "private", "茶")
    assert not context.history and not context.memories
    assert await chat.memory.list("person", "private") == []
    await chat.close()
