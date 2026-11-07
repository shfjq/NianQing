"""Frozen multimodal source permissions over SQLite, with no real Provider or QQ."""

import json

import pytest

from nianqing.config import Settings
from nianqing.media_provenance import history_content, revision_access, source_access
from nianqing.service import ChatService
from nianqing.speech import SpeechService
from nianqing.storage import Storage
from nianqing.vision import VisionService, VisualGuess

OWNER, SCOPE = "media:owner", "private:media"
DIGEST = "a" * 64
SECRET = "秘密图像或语音内容7319"


class ChatBackend:
    async def local_allowed(self, provider_id, allowed_hosts):
        return provider_id == "local-chat"


@pytest.fixture
async def media_chat(tmp_path):
    settings = Settings.model_validate(
        {
            "automatic_extraction": False,
            "affect_enabled": False,
            "vision": {
                "enabled": True,
                "mode": "Auto",
                "local_provider_id": "local-vision",
                "cloud_provider_id": "cloud-vision",
                "cloud_authorized": True,
                "allow_cloud_fallback": True,
            },
            "speech": {
                "enabled": True,
                "mode": "Auto",
                "local_provider_id": "local-speech",
                "cloud_provider_id": "cloud-speech",
                "cloud_authorized": True,
                "allow_cloud_fallback": True,
            },
            "tools": {
                "enabled": True,
                "allowed_names": ["vision.analyze", "speech.transcribe"],
                "allowed_scopes": [SCOPE],
                "allow_side_effects": True,
            },
        }
    )
    chat = ChatService(settings, Storage(tmp_path / "media.sqlite3"))
    await chat.start()
    yield chat
    await chat.close()


def visual_observation(identifier, local=True):
    return {
        "guess": VisualGuess(summary=SECRET, confidence=0.5),
        "images": [{"sha256": DIGEST, "source": "qq-image:sha256:" + DIGEST}],
        "provider_id": "local-vision" if local else "cloud-vision",
        "local": local,
        "actor": OWNER,
        "scope": SCOPE,
        "event_id": identifier,
    }


def speech_observation(identifier, revision=0, local=True):
    return {
        "text": SECRET,
        "source": "qq-audio:sha256:" + DIGEST,
        "sha256": DIGEST,
        "provider_id": "local-speech" if local else "cloud-speech",
        "confidence": 0.6,
        "local": local,
        "actor": OWNER,
        "scope": SCOPE,
        "event_id": identifier,
        "revision": revision,
    }


async def put_media(chat, identifier, kind="speech", local=True):
    async def generate(context):
        return SECRET

    options = {}
    if kind == "vision":

        async def inspect(context):
            return visual_observation(identifier, local)

        options["inspect_visual"] = inspect
    else:
        context = await chat.memory.prepare(OWNER, SCOPE, "语音")

        async def transcribe():
            return speech_observation(identifier, context.epoch, local)

        options["transcribe_input"] = transcribe
    assert (
        await chat.respond(
            event_id=identifier,
            actor=OWNER,
            scope=SCOPE,
            prompt="图片" if kind == "vision" else "语音",
            generate_contextual=generate,
            **options,
        )
        == SECRET
    )
    return next(
        row["id"]
        for row in await chat.memory.list(OWNER, SCOPE)
        if row["source_event"] == identifier and row["key"].startswith(kind + ":")
    )


def current_revision(chat, memory_id):
    with chat.store._connect() as conn:
        return dict(
            conn.execute(
                "SELECT * FROM memory_revisions WHERE memory_id=? AND status='current'",
                (memory_id,),
            ).fetchone()
        )


async def test_local_visual_reply_cannot_leak_through_next_text_or_autonomous_context(media_chat):
    chat = media_chat
    memory_id = await put_media(chat, "local-image", kind="vision")
    context = await chat.memory.prepare(OWNER, SCOPE, "聊点别的", include_speech=True)
    assert SECRET not in str(context.history) + context.memory_prompt
    seen = []

    async def cloud_generate(context):
        seen.append(context)
        return "普通新回复"

    assert (
        await chat.respond(
            event_id="next-cloud-text",
            actor=OWNER,
            scope=SCOPE,
            prompt="聊点别的",
            generate_contextual=cloud_generate,
        )
        == "普通新回复"
    )
    assert SECRET not in str(seen[0].history) + seen[0].memory_prompt
    revision = current_revision(chat, memory_id)
    assert revision["privacy_caps"] == "local_only" and revision["epistemic"] == "inferred"


async def test_local_speech_stays_local_after_cloud_configuration_is_enabled(media_chat):
    chat = media_chat
    memory_id = await put_media(chat, "local-speech")
    chat.settings.speech.mode = "Cloud"
    await chat.store.claim("history-cloud", SCOPE, OWNER, chat.run_id)
    epoch = (await chat.memory.prepare(OWNER, SCOPE, "继续", include_speech=True)).epoch
    assert not await chat.speech.check_history_route(
        ChatBackend(),
        "cloud-chat",
        actor=OWNER,
        scope=SCOPE,
        event_id="history-cloud",
        revision=epoch,
        source_ids=[memory_id],
    )
    assert await chat.speech.check_history_route(
        ChatBackend(),
        "local-chat",
        actor=OWNER,
        scope=SCOPE,
        event_id="history-cloud",
        revision=epoch,
        source_ids=[memory_id],
    )
    with chat.store._connect() as conn:
        assert not source_access(conn, memory_id, OWNER, SCOPE, cloud=True, settings=chat.settings)


async def test_cloud_capture_requires_current_permission_and_every_parent_allows_cloud(media_chat):
    chat = media_chat
    cloud_id = await put_media(chat, "cloud-source", local=False)
    local_id = await put_media(chat, "local-source", local=True)
    with chat.store._connect() as conn:
        assert source_access(conn, cloud_id, OWNER, SCOPE, cloud=True, settings=chat.settings)
        conn.execute("INSERT INTO memory_links VALUES(?,?)", (local_id, cloud_id))
        assert not source_access(conn, cloud_id, OWNER, SCOPE, cloud=True, settings=chat.settings)
    assert current_revision(chat, cloud_id)["epistemic"] == "inferred"
    assert (await chat.memory.prepare(OWNER, SCOPE, SECRET)).memories == []


async def test_media_history_denied_after_permission_withdrawal_or_source_revoke(media_chat):
    chat = media_chat
    memory_id = await put_media(chat, "speech-history", local=False)
    revision = current_revision(chat, memory_id)
    with chat.store._connect() as conn:
        assert revision_access(conn, revision, OWNER, SCOPE, settings=chat.settings)
    chat.settings.speech.enabled = False
    with chat.store._connect() as conn:
        assert not revision_access(conn, revision, OWNER, SCOPE, settings=chat.settings)
    chat.settings.speech.enabled = True
    assert await chat.memory.revoke_source(OWNER, SCOPE, memory_id)
    with chat.store._connect() as conn:
        assert not revision_access(conn, revision, OWNER, SCOPE, settings=chat.settings)
        assert not conn.execute(
            "SELECT 1 FROM memory_revisions WHERE memory_id=?", (memory_id,)
        ).fetchone()
    assert SECRET not in str(
        (await chat.memory.prepare(OWNER, SCOPE, "继续", include_speech=True)).history
    )


@pytest.mark.parametrize(
    "kind,bad_source",
    [
        ("speech", "/tmp/private.wav"),
        ("speech", "https://example.org/a?api_key=secret"),
        ("vision", "C:\\private\\photo.png"),
    ],
)
async def test_untrusted_media_source_path_or_url_is_not_copied_into_versions(
    media_chat, kind, bad_source
):
    chat = media_chat
    event_id = "invalid-" + kind
    await chat.store.claim(event_id, SCOPE, OWNER, chat.run_id)
    observation = speech_observation(event_id) if kind == "speech" else visual_observation(event_id)
    if kind == "speech":
        observation["source"] = bad_source
    else:
        observation["images"][0]["source"] = bad_source
    with pytest.raises(ValueError, match="source metadata"):
        with chat.store._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO persons VALUES(?,?)", (OWNER, "2026-11-07T00:00:00+00:00")
            )
            (SpeechService.persist if kind == "speech" else VisionService.persist)(
                conn, observation
            )
    with chat.store._connect() as conn:
        assert conn.execute("SELECT count(*) FROM memory_revisions").fetchone()[0] == 0


async def test_visual_extra_sensitive_metadata_rejected_and_history_view_strips_labels(media_chat):
    chat = media_chat
    event_id = "extra-visual"
    await chat.store.claim(event_id, SCOPE, OWNER, chat.run_id)
    observation = visual_observation(event_id)
    observation["images"][0]["path"] = "/tmp/private.png"
    with pytest.raises(ValueError, match="source metadata"):
        with chat.store._connect() as conn:
            VisionService.persist(conn, observation)
    memory_id = await put_media(chat, "valid-visual", kind="vision", local=False)
    revision = current_revision(chat, memory_id)
    view = history_content(revision)
    assert SECRET in view and "provider_id" not in view and "sha256" not in view
    assert json.loads(revision["content"])["media_policy"] == {"version": 1, "cloud_allowed": True}


def authorize_tts(chat, *, cloud):
    policy = chat.settings.tts
    policy.enabled = policy.chat_enabled = policy.voice_authorized = True
    policy.voice_id = "authorized-voice"
    policy.local_provider_id = "local-tts"
    policy.cloud_provider_id = "cloud-tts"
    policy.cloud_authorized = True
    policy.mode = "Cloud" if cloud else "Local"
    chat.settings.tools.allowed_names.append("speech.synthesize")


async def test_local_history_cannot_be_uploaded_to_cloud_tts_after_configuration_change(media_chat):
    from test_tts import Backend

    chat = media_chat
    source_id = await put_media(chat, "speech-local-for-tts", local=True)
    chat.settings.speech.mode = "Cloud"
    authorize_tts(chat, cloud=True)
    await chat.store.claim("tts-cloud", SCOPE, OWNER, chat.run_id)
    context = await chat.memory.prepare(OWNER, SCOPE, "继续", include_speech=True)
    backend = Backend()
    result = await chat.tts.synthesize(
        backend,
        SECRET,
        actor=OWNER,
        scope=SCOPE,
        event_id="tts-cloud",
        revision=context.epoch,
        source_kind="chat_reply",
        privacy_sources=("speech",),
        privacy_memory_ids=(source_id,),
    )
    assert result.status == "denied" and backend.calls == []


async def test_local_tts_handoff_keeps_frozen_source_binding_and_rechecks_revocation(media_chat):
    from test_tts import Backend

    chat = media_chat
    source_id = await put_media(chat, "speech-local-for-local-tts", local=True)
    authorize_tts(chat, cloud=False)
    await chat.store.claim("tts-local", SCOPE, OWNER, chat.run_id)
    context = await chat.memory.prepare(OWNER, SCOPE, "继续", include_speech=True)
    backend = Backend()
    result = await chat.tts.synthesize(
        backend,
        SECRET,
        actor=OWNER,
        scope=SCOPE,
        event_id="tts-local",
        revision=context.epoch,
        source_kind="chat_reply",
        privacy_sources=("speech",),
        privacy_memory_ids=(source_id,),
    )
    assert result.status == "generated" and len(backend.calls) == 1
    assert (
        await chat.tts.prepare_handoff(
            backend, result, actor=OWNER, scope=SCOPE, event_id="tts-local"
        )
        is result.audio
    )
    # Stripping the source cannot re-sign a generated artifact as plain text.
    forged = result.model_copy(update={"privacy_memory_ids": ()})
    assert (
        await chat.tts.prepare_handoff(
            backend, forged, actor=OWNER, scope=SCOPE, event_id="tts-local"
        )
        is None
    )
    assert await chat.memory.revoke_source(OWNER, SCOPE, source_id)
    assert (
        await chat.tts.prepare_handoff(
            backend, result, actor=OWNER, scope=SCOPE, event_id="tts-local"
        )
        is None
    )
