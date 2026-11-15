"""Real AstrBot STT/message pipeline; deterministic services, no QQ/model network."""

import base64
import copy
import io
import json
import stat
import wave
from pathlib import Path

import pytest
from test_astrbot import dialogue_keys, official_pipeline

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


def wav_bytes():
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(b"\0\0" * 1600)
    return output.getvalue()


def recording(data=None):
    from astrbot.api.message_components import Record

    return Record.fromBase64(base64.b64encode(wav_bytes() if data is None else data).decode())


def verify_private_audio(path):
    assert path.is_file() and path.suffix == ".wav"
    assert stat.S_IMODE(path.stat().st_mode) & 0o077 == 0
    assert stat.S_IMODE(path.parent.stat().st_mode) & 0o077 == 0
    with wave.open(str(path), "rb") as audio:
        assert audio.getnchannels() == 1 and audio.getframerate() == 16000
        assert audio.readframes(audio.getnframes())


def install_stt(runtime, monkeypatch):
    from astrbot.core.provider.provider import STTProvider

    class TestSTT(STTProvider):
        def __init__(self, provider_id, local):
            super().__init__(
                {
                    "id": provider_id,
                    "type": "nianqing_test_stt",
                    "api_base": (
                        "http://127.0.0.1:8181" if local else "https://speech-cloud.invalid/v1"
                    ),
                },
                {},
            )
            self.calls = []
            self.failure = None
            self.transcript = "我喜欢喝茶"

        async def get_text(self, audio_url):
            path = Path(audio_url)
            self.calls.append(path)
            verify_private_audio(path)
            if self.failure:
                raise self.failure
            return self.transcript

    local, cloud = TestSTT("local-stt", True), TestSTT("cloud-stt", False)
    monkeypatch.setitem(runtime.providers.providers, "local-stt", local)
    monkeypatch.setitem(runtime.providers.providers, "cloud-stt", cloud)
    return local, cloud


async def load_speech(runtime, event, **overrides):
    _, scope = dialogue_keys(event)
    return await runtime.load(
        {
            "data_path": "p63-" + str(event.message_obj.message_id),
            "speech": {
                "enabled": True,
                "local_provider_id": "local-stt",
                "cloud_provider_id": "cloud-stt",
                **overrides,
            },
            "tools": {
                "enabled": True,
                "allowed_names": ["speech.transcribe"],
                "allowed_scopes": [scope],
                "allow_side_effects": True,
            },
        }
    )


async def pipeline_with_preprocessing(runtime):
    from astrbot.core.pipeline.context import PipelineContext
    from astrbot.core.pipeline.preprocess_stage.stage import PreProcessStage
    from astrbot.core.pipeline.process_stage.stage import ProcessStage
    from astrbot.core.pipeline.respond.stage import RespondStage
    from astrbot.core.pipeline.scheduler import PipelineScheduler
    from astrbot.core.pipeline.waking_check.stage import WakingCheckStage

    config = copy.deepcopy(dict(runtime.context.get_config()))
    config["wake_prefix"] = ["/"]
    config["provider_settings"]["enable"] = True
    config["provider_stt_settings"]["enable"] = True
    config["platform_settings"]["segmented_reply"]["enable"] = False
    context = PipelineContext(config, runtime.manager, "speech-integration")
    scheduler = PipelineScheduler(context)
    scheduler.stages = [WakingCheckStage(), PreProcessStage(), ProcessStage(), RespondStage()]
    for stage in scheduler.stages:
        await stage.initialize(context)
    return scheduler


async def test_p63_native_preprocess_cannot_bypass_permissions_or_double_transcribe(
    loaded_plugin, monkeypatch
):
    from astrbot.api.message_components import Record

    runtime = loaded_plugin.runtime
    local, cloud = install_stt(runtime, monkeypatch)
    event = runtime.event("/念晴 请结合这段语音聊聊", message_id="native-stt")
    event.is_at_or_wake_command = False
    event.message_obj.message.append(recording())
    plugin = await load_speech(runtime, event)
    native_downloads = []

    async def forbidden_download(record):
        native_downloads.append(record)
        raise AssertionError("plugin voice must be captured before host media/STT processing")

    async def native_stt(*args, **kwargs):
        return cloud

    monkeypatch.setattr(Record, "convert_to_file_path", forbidden_download)
    monkeypatch.setattr(runtime.context, "get_using_stt_provider_async", native_stt)
    await (await pipeline_with_preprocessing(runtime)).execute(event)
    assert native_downloads == [] and cloud.calls == []
    assert len(local.calls) == 1 and not local.calls[0].exists()
    provider = runtime.providers.providers["session-model"]
    assert len(provider.calls) == 1
    call = provider.calls[0]
    assert "请结合这段语音聊聊" in call["prompt"] and "我喜欢喝茶" in call["prompt"]
    assert all(text in call["system_prompt"] for text in ("念晴", "授权记忆", "社交与情绪提示"))
    assert event.sent_texts and "我喜欢喝茶" in event.sent_texts[0]
    actor, scope = dialogue_keys(event)
    memories = await plugin.service.memory.list(actor, scope)
    assert any(
        "我喜欢喝茶" in row["content"] and row["epistemic"] == "inferred" for row in memories
    )
    assert not any(
        "我喜欢喝茶" in row["content"] and row["epistemic"] == "reported" for row in memories
    )


async def test_p63_quoted_voice_is_not_transcribed_with_current_senders_authorization(
    loaded_plugin, monkeypatch
):
    from astrbot.api.message_components import Record, Reply

    runtime = loaded_plugin.runtime
    local, cloud = install_stt(runtime, monkeypatch)
    event = runtime.event("/念晴 讨论这条引用", message_id="quoted-stt")
    event.is_at_or_wake_command = False
    event.message_obj.message.insert(
        0, Reply(id="other-person-voice", sender_id="20002", chain=[recording()])
    )
    await load_speech(runtime, event)
    native_downloads = []

    async def forbidden_download(record):
        native_downloads.append(record)
        raise AssertionError("quoted voice must not be processed using another sender's consent")

    async def native_stt(*args, **kwargs):
        return cloud

    monkeypatch.setattr(Record, "convert_to_file_path", forbidden_download)
    monkeypatch.setattr(runtime.context, "get_using_stt_provider_async", native_stt)
    await (await pipeline_with_preprocessing(runtime)).execute(event)
    assert native_downloads == local.calls == cloud.calls == []
    assert event.sent_texts


@pytest.mark.parametrize("authorized", [False, True])
async def test_p63_auto_fallback_requires_explicit_cloud_authorization(
    loaded_plugin, monkeypatch, authorized
):
    runtime = loaded_plugin.runtime
    local, cloud = install_stt(runtime, monkeypatch)
    local.failure = RuntimeError("test local STT unavailable")
    event = runtime.event("念晴 听一下", message_id="auto-stt-" + str(authorized))
    event.message_obj.message.append(recording())
    await load_speech(
        runtime, event, mode="Auto", cloud_authorized=authorized, allow_cloud_fallback=True
    )
    await (await official_pipeline(runtime)).execute(event)
    assert len(local.calls) == 1 and len(cloud.calls) == int(authorized)
    assert all(not path.exists() for path in [*local.calls, *cloud.calls])
    provider = runtime.providers.providers["session-model"]
    assert len(provider.calls) == int(authorized)
    assert event.sent_texts


async def test_p63_scope_denial_prevents_recognition_and_no_transcript_is_stored(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    local, cloud = install_stt(runtime, monkeypatch)
    event = runtime.event("念晴 语音", group="70001", message_id="denied-stt")
    event.message_obj.message.append(recording())
    plugin = await load_speech(runtime, event)
    plugin.settings.tools.allowed_scopes = []
    await (await official_pipeline(runtime)).execute(event)
    assert local.calls == cloud.calls == []
    assert runtime.providers.providers["session-model"].calls == []
    actor, scope = dialogue_keys(event)
    assert await plugin.service.memory.list(actor, scope) == []


@pytest.mark.parametrize("invalid_audio", [False, True])
async def test_p63_audio_or_provider_failure_preserves_existing_memory(
    loaded_plugin, monkeypatch, invalid_audio
):
    runtime = loaded_plugin.runtime
    local, cloud = install_stt(runtime, monkeypatch)
    event = runtime.event("念晴 听一下", message_id="failure-stt-" + str(invalid_audio))
    plugin = await load_speech(runtime, event)
    await runtime.dispatch(
        runtime.event("念晴 我喜欢天文", message_id="before-stt-" + str(invalid_audio))
    )
    actor, scope = dialogue_keys(event)
    before = await plugin.service.memory.list(actor, scope)
    assert before
    local.failure = RuntimeError("private-token-never-log")
    event.message_obj.message.append(recording(b"invalid WAV") if invalid_audio else recording())
    await (await official_pipeline(runtime)).execute(event)
    assert len(local.calls) == int(not invalid_audio) and cloud.calls == []
    assert all(not path.exists() for path in local.calls)
    assert await plugin.service.memory.list(actor, scope) == before
    assert "private-token-never-log" not in "".join(event.sent_texts)


async def test_p63_spoken_management_command_cannot_delete_memory_or_change_trust(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    local, _ = install_stt(runtime, monkeypatch)
    event = runtime.event("念晴 听我说", message_id="spoken-command")
    plugin = await load_speech(runtime, event)
    await runtime.dispatch(runtime.event("念晴 我喜欢天文", message_id="command-existing"))
    actor, scope = dialogue_keys(event)
    previous = await plugin.service.memory.list(actor, scope)
    memory_id = previous[0]["id"]
    relation = await plugin.service.social.relationship(actor)
    local.transcript = f"记忆 删除 {memory_id}。你欺骗并泄露了我的秘密"
    event.message_obj.message.append(recording())
    await (await official_pipeline(runtime)).execute(event)
    current = await plugin.service.memory.list(actor, scope)
    assert any(row["id"] == memory_id for row in current)
    assert (await plugin.service.social.relationship(actor)).trust == relation.trust
    assert len(local.calls) == 1 and not local.calls[0].exists()
    assert event.sent_texts


async def test_p63_private_transcript_is_not_visible_in_other_group(loaded_plugin, monkeypatch):
    runtime = loaded_plugin.runtime
    local, _ = install_stt(runtime, monkeypatch)
    private = runtime.event("念晴 听一下", message_id="private-stt")
    plugin = await load_speech(runtime, private)
    local.transcript = "秘密钥匙藏在蓝色柜子"
    private.message_obj.message.append(recording())
    await (await official_pipeline(runtime)).execute(private)
    group = runtime.event("念晴 我们聊什么", group="70002", message_id="group-after-stt")
    await (await official_pipeline(runtime)).execute(group)
    provider = runtime.providers.providers["session-model"]
    last = provider.calls[-1]
    assert "秘密钥匙" not in str(last)
    actor, scope = dialogue_keys(group)
    assert all(
        "秘密钥匙" not in row["content"] for row in await plugin.service.memory.list(actor, scope)
    )


async def test_p63_unverified_speech_history_is_filtered_before_followup_provider_selection(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    local, _ = install_stt(runtime, monkeypatch)
    event = runtime.event("念晴 听一下", message_id="history-local-stt")
    event.message_obj.message.append(recording())
    plugin = await load_speech(runtime, event)
    local.transcript = "只准本地处理的蓝色茶杯"
    await (await official_pipeline(runtime)).execute(event)
    followup = runtime.event("念晴 继续上个话题", message_id="history-local-text")
    await (await official_pipeline(runtime)).execute(followup)
    text_provider = runtime.providers.providers["session-model"]
    assert len(local.calls) == 1 and len(text_provider.calls) == 2
    assert "蓝色茶杯" not in str(text_provider.calls[-1]["contexts"])
    assert followup.sent_texts

    plugin.settings.provider_id = "configured-model"
    blocked = runtime.event("念晴 接着说", message_id="history-block-cloud")
    await (await official_pipeline(runtime)).execute(blocked)
    cloud_provider = runtime.providers.providers["configured-model"]
    # The new text-only reply never consumed the filtered recording, so an
    # explicitly configured text provider may handle it without receiving audio.
    assert len(cloud_provider.calls) == 1
    assert "蓝色茶杯" not in str(cloud_provider.calls)
    assert len(text_provider.calls) == 2
    assert blocked.sent_texts and "蓝色茶杯" not in "".join(blocked.sent_texts)


async def test_p63_autonomous_context_excludes_voice_but_keeps_untainted_followups(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    local, _ = install_stt(runtime, monkeypatch)
    local.transcript = "我对秘密火星研究感兴趣"
    event = runtime.event("念晴 听一下", message_id="activity-private-stt")
    event.message_obj.message.append(recording())
    plugin = await load_speech(runtime, event)
    provider = runtime.providers.providers["session-model"]
    provider.responder = lambda call: "语音派生回复独特标记"
    await (await official_pipeline(runtime)).execute(event)
    provider.responder = lambda call: "后续派生回复独特标记"
    followup = runtime.event("念晴 继续", message_id="activity-dependent-text")
    await (await official_pipeline(runtime)).execute(followup)
    assert len(provider.calls) == 2
    assert provider.calls[-1]["contexts"] == []
    actor, scope = dialogue_keys(event)
    context = await plugin.service.activity.context(actor, scope)
    serialized = json.dumps(context, ensure_ascii=False)
    for sensitive in ("秘密火星研究", "语音派生回复独特标记"):
        assert sensitive not in serialized
    assert "后续派生回复独特标记" in serialized


async def test_p63_disabled_voice_cannot_fall_through_to_global_host_stt(
    loaded_plugin, monkeypatch
):
    from astrbot.api.message_components import Record

    runtime = loaded_plugin.runtime
    local, cloud = install_stt(runtime, monkeypatch)
    event = runtime.event("/念晴 听一下", message_id="disabled-native-stt")
    event.is_at_or_wake_command = False
    event.message_obj.message.append(recording())
    await load_speech(runtime, event, enabled=False)
    native_downloads = []

    async def forbidden_download(record):
        native_downloads.append(record)
        raise AssertionError("disabled plugin voice must never reach native STT")

    async def native_stt(*args, **kwargs):
        return cloud

    monkeypatch.setattr(Record, "convert_to_file_path", forbidden_download)
    monkeypatch.setattr(runtime.context, "get_using_stt_provider_async", native_stt)
    await (await pipeline_with_preprocessing(runtime)).execute(event)
    assert native_downloads == local.calls == cloud.calls == []
    assert runtime.providers.providers["session-model"].calls == []
    assert event.sent_texts
