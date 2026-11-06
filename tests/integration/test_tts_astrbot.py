"""Real AstrBot TTS Provider/pipeline, with synthetic WAV and no QQ audio send."""

import copy
import importlib
import io
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_astrbot import dialogue_keys, official_pipeline

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]
VOICE = "authorized-voice"
REPLY = "这是一段固定授权音色的念晴回复。"


def wav_bytes():
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(b"\0\0" * 1600)
    return output.getvalue()


def install_tts(runtime, monkeypatch):
    from astrbot.core.provider.provider import TTSProvider
    from astrbot.core.utils.astrbot_path import get_astrbot_temp_path

    class TestTTS(TTSProvider):
        def __init__(self, provider_id, local):
            endpoint = "http://127.0.0.1:8182/v1/" if local else "https://tts-cloud.invalid/v1/"
            super().__init__(
                {
                    "id": provider_id,
                    "type": "openai_tts_api",
                    "api_base": endpoint,
                    "openai-tts-voice": VOICE,
                },
                {},
            )
            self.voice = VOICE
            self.client = SimpleNamespace(base_url=endpoint)
            self.calls = []
            self.failure = None
            self.content = wav_bytes()
            self.paths = []

        async def get_audio(self, text):
            self.calls.append((text, self.voice))
            if self.failure:
                raise self.failure
            directory = Path(get_astrbot_temp_path())
            directory.mkdir(parents=True, exist_ok=True)  # noqa: ASYNC240 - tiny fixture directory
            path = directory / f"tts-test-{self.provider_config['id']}-{len(self.calls)}.wav"
            path.write_bytes(self.content)
            self.paths.append(path)
            return str(path)

    local, cloud = TestTTS("local-tts", True), TestTTS("cloud-tts", False)
    monkeypatch.setitem(runtime.providers.providers, "local-tts", local)
    monkeypatch.setitem(runtime.providers.providers, "cloud-tts", cloud)
    return local, cloud


async def load_tts(runtime, event, **overrides):
    _, scope = dialogue_keys(event)
    return await runtime.load(
        {
            "data_path": "p63b1-" + str(event.message_obj.message_id),
            "tts": {
                "enabled": True,
                "chat_enabled": True,
                "local_provider_id": "local-tts",
                "cloud_provider_id": "cloud-tts",
                "voice_id": VOICE,
                "voice_authorized": True,
                **overrides,
            },
            "tools": {
                "enabled": True,
                "allowed_names": ["speech.synthesize"],
                "allowed_scopes": [scope],
                "allow_side_effects": True,
            },
        }
    )


async def pipeline_with_global_tts(runtime):
    from astrbot.core.pipeline.context import PipelineContext
    from astrbot.core.pipeline.process_stage.stage import ProcessStage
    from astrbot.core.pipeline.respond.stage import RespondStage
    from astrbot.core.pipeline.result_decorate.stage import ResultDecorateStage
    from astrbot.core.pipeline.scheduler import PipelineScheduler
    from astrbot.core.pipeline.waking_check.stage import WakingCheckStage

    config = copy.deepcopy(dict(runtime.context.get_config()))
    config["wake_prefix"] = ["/"]
    config["provider_settings"]["enable"] = True
    config["provider_tts_settings"]["enable"] = True
    config["provider_tts_settings"]["trigger_probability"] = 1
    config["platform_settings"]["segmented_reply"]["enable"] = False
    context = PipelineContext(config, runtime.manager, "tts-generation-integration")
    pipeline = PipelineScheduler(context)
    pipeline.stages = [WakingCheckStage(), ProcessStage(), ResultDecorateStage(), RespondStage()]
    for stage in pipeline.stages:
        await stage.initialize(context)
    return pipeline


async def test_native_tts_receives_chat_text_and_fixed_voice_without_host_auto_send(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    local, cloud = install_tts(runtime, monkeypatch)
    event = runtime.event("/念晴 你好", message_id="tts-native")
    event.is_at_or_wake_command = False
    plugin = await load_tts(runtime, event)
    runtime.providers.providers["session-model"].responder = lambda call: REPLY

    async def global_cloud(*args, **kwargs):
        return cloud

    monkeypatch.setattr(runtime.context, "get_using_tts_provider_async", global_cloud)
    await (await pipeline_with_global_tts(runtime)).execute(event)
    result = event.get_extra("nianqing_tts_result")
    assert result is not None and result.status == "generated"
    assert result.delivery_status == "not_attempted"
    assert local.calls == [(REPLY, VOICE)] and cloud.calls == []
    assert event.sent_texts and REPLY in event.sent_texts[0]
    assert result.audio.data.startswith(b"RIFF") and result.voice_id == VOICE
    assert local.paths[0].exists(), "shared Provider output lifecycle belongs to AstrBot"
    actor, scope = dialogue_keys(event)
    assert result.actor == actor and result.scope == scope
    module = importlib.import_module(runtime.module_path.rsplit(".", 1)[0] + ".nianqing.tts")
    backend = module.AstrBotTTSBackend(runtime.context)
    audio = await plugin.service.tts.prepare_handoff(
        backend, result, actor=actor, scope=scope, event_id=result.event_id
    )
    assert audio is not None and audio.data == result.audio.data
    plugin.settings.tools.allowed_scopes.clear()
    assert (
        await plugin.service.tts.prepare_handoff(
            backend, result, actor=actor, scope=scope, event_id=result.event_id
        )
        is None
    )
    assert runtime.qq_bot.calls == []
    audit = await plugin.service.tools._db(
        lambda conn: str([tuple(row) for row in conn.execute("SELECT * FROM audit")])
    )
    assert REPLY not in audit and str(local.paths[0]) not in audit


@pytest.mark.parametrize("authorized", [False, True])
async def test_native_auto_fallback_requires_explicit_cloud_authorization(
    loaded_plugin, monkeypatch, authorized
):
    runtime = loaded_plugin.runtime
    local, cloud = install_tts(runtime, monkeypatch)
    local.failure = RuntimeError("local-test-unavailable")
    event = runtime.event("念晴 你好", message_id="tts-auto-" + str(authorized))
    await load_tts(
        runtime, event, mode="Auto", cloud_authorized=authorized, allow_cloud_fallback=True
    )
    await (await official_pipeline(runtime)).execute(event)
    result = event.get_extra("nianqing_tts_result")
    assert len(local.calls) == 1 and len(cloud.calls) == int(authorized)
    assert (result.status == "generated") == authorized
    assert result.delivery_status == "not_attempted" and event.sent_texts
    assert runtime.qq_bot.calls == []


async def test_loaded_fixed_voice_drift_is_denied_before_synthesis(loaded_plugin, monkeypatch):
    runtime = loaded_plugin.runtime
    local, cloud = install_tts(runtime, monkeypatch)
    event = runtime.event("念晴 你好", message_id="tts-voice-drift")
    await load_tts(runtime, event)
    local.voice = "different-not-authorized-voice"
    await (await official_pipeline(runtime)).execute(event)
    result = event.get_extra("nianqing_tts_result")
    assert result.status != "generated" and result.audio is None
    assert local.calls == cloud.calls == []
    assert event.sent_texts and runtime.qq_bot.calls == []


@pytest.mark.parametrize("invalid", [False, True])
async def test_invalid_audio_or_failure_keeps_chat_reply_and_existing_memory(
    loaded_plugin, monkeypatch, invalid
):
    runtime = loaded_plugin.runtime
    local, cloud = install_tts(runtime, monkeypatch)
    event = runtime.event("念晴 你好", message_id="tts-bad-" + str(invalid))
    plugin = await load_tts(runtime, event)
    plugin.settings.tts.chat_enabled = False
    await runtime.dispatch(
        runtime.event("念晴 我喜欢天文", message_id="tts-memory-" + str(invalid))
    )
    actor, scope = dialogue_keys(event)
    existing = await plugin.service.memory.list(actor, scope)
    assert existing
    plugin.settings.tts.chat_enabled = True
    if invalid:
        local.content = b"this is not a WAV even though its suffix is wav"
    else:
        local.failure = RuntimeError("private-tts-token-never-log")
    runtime.providers.providers["session-model"].responder = lambda call: REPLY
    await (await official_pipeline(runtime)).execute(event)
    result = event.get_extra("nianqing_tts_result")
    assert result is not None and result.status != "generated" and result.audio is None
    assert local.calls == [(REPLY, VOICE)] and cloud.calls == []
    assert REPLY in event.sent_texts[0]
    assert await plugin.service.memory.list(actor, scope) == existing
    audit = await plugin.service.tools._db(
        lambda conn: str([tuple(row) for row in conn.execute("SELECT * FROM audit")])
    )
    assert "private-tts-token-never-log" not in audit


@pytest.mark.parametrize("guard", ["scope", "halt"])
async def test_scope_or_emergency_stop_prevents_tts_but_keeps_text(
    loaded_plugin, monkeypatch, guard
):
    runtime = loaded_plugin.runtime
    local, cloud = install_tts(runtime, monkeypatch)
    event = runtime.event("念晴 你好", message_id="tts-guard-" + guard)
    plugin = await load_tts(runtime, event)
    if guard == "scope":
        plugin.settings.tools.allowed_scopes.clear()
    else:
        await plugin.service.activity.halt()
    runtime.providers.providers["session-model"].responder = lambda call: REPLY
    await (await official_pipeline(runtime)).execute(event)
    result = event.get_extra("nianqing_tts_result")
    assert result is not None and result.status != "generated" and result.audio is None
    assert local.calls == cloud.calls == []
    assert event.sent_texts and REPLY in event.sent_texts[0]
    assert runtime.qq_bot.calls == []


async def test_local_stt_source_cannot_be_uploaded_to_authorized_cloud_tts(
    loaded_plugin, monkeypatch
):
    from test_speech_astrbot import install_stt, recording

    runtime = loaded_plugin.runtime
    local_tts, cloud_tts = install_tts(runtime, monkeypatch)
    local_stt, cloud_stt = install_stt(runtime, monkeypatch)
    local_stt.transcript = "这段私密转写只授权本地处理"
    event = runtime.event("念晴 听一下", message_id="tts-local-stt-egress")
    event.message_obj.message.append(recording())
    plugin = await load_tts(runtime, event, mode="Cloud", cloud_authorized=True)
    plugin.settings.speech.enabled = True
    plugin.settings.speech.local_provider_id = "local-stt"
    plugin.settings.tools.allowed_names.append("speech.transcribe")
    await (await official_pipeline(runtime)).execute(event)
    result = event.get_extra("nianqing_tts_result")
    assert len(local_stt.calls) == 1 and cloud_stt.calls == []
    assert result is not None and result.status != "generated" and result.audio is None
    assert local_tts.calls == cloud_tts.calls == []
    assert result.delivery_status == "not_attempted" and event.sent_texts
    assert runtime.qq_bot.calls == []


async def test_initialized_local_tts_client_endpoint_drift_is_denied(loaded_plugin, monkeypatch):
    runtime = loaded_plugin.runtime
    local, cloud = install_tts(runtime, monkeypatch)
    event = runtime.event("念晴 你好", message_id="tts-local-client-drift")
    await load_tts(runtime, event)
    local.client.base_url = "https://unauthorized-remote.invalid/v1/"
    await (await official_pipeline(runtime)).execute(event)
    result = event.get_extra("nianqing_tts_result")
    assert result is not None and result.status != "generated" and result.audio is None
    assert local.calls == cloud.calls == []
    assert result.delivery_status == "not_attempted" and event.sent_texts
    assert runtime.qq_bot.calls == []
