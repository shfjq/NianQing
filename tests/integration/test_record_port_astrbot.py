"""Official Record conversion with synthetic WAV and captured platform writes."""

import asyncio
import base64
import importlib
import io
import wave
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from test_astrbot import extraction_rows, official_pipeline, qq_message
from test_tts_astrbot import install_tts
from test_voice_send_astrbot import load_voice, private_path, voice_calls, voice_operations

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


def different_wav():
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(b"\x01\0" * 1600)
    return output.getvalue()


@pytest.mark.parametrize("change", ["permission", "voice", "halt", "source"])
async def test_record_final_guard_rechecks_authorization_after_sdk_conversion(
    loaded_plugin, monkeypatch, change
):
    from astrbot.api.message_components import Record

    runtime = loaded_plugin.runtime
    install_tts(runtime, monkeypatch)
    event = await qq_message(runtime, "/念晴 我喜欢喝乌龙茶", message_id=22100 + len(change))
    plugin = await load_voice(runtime, event)
    runtime.providers.providers["session-model"].extractor = extraction_rows
    original = Record.convert_to_base64
    paths = []

    async def convert_then_withdraw(record):
        paths.append(private_path(record))
        encoded = await original(record)
        if change == "permission":
            plugin.settings.tts.send_enabled = False
        elif change == "voice":
            plugin.settings.tts.voice_authorized = False
        elif change == "halt":
            await plugin.service.activity.halt()
        else:
            result = event.get_extra("nianqing_tts_result")
            memories = await plugin.service.memory.list(result.actor, result.scope)
            memory = next(row for row in memories if row["source_event"] == result.event_id)
            assert await plugin.service.memory.revoke_source(
                result.actor, result.scope, memory["id"]
            )
        return encoded

    monkeypatch.setattr(Record, "convert_to_base64", convert_then_withdraw)
    await (await official_pipeline(runtime)).execute(event)
    assert len(paths) == 1 and voice_calls(runtime) == []
    assert all(not path.exists() and not path.parent.exists() for path in paths)
    rows = await voice_operations(plugin)
    assert len(rows) == 1 and rows[0]["status"] in {"cancelled", "unknown"}
    assert "base64://" not in str(rows) and str(paths[0]) not in str(rows)


@pytest.mark.parametrize("change", ["account", "client", "binding"])
async def test_record_conversion_cannot_replace_the_bound_account_or_client(
    loaded_plugin, monkeypatch, change
):
    from astrbot.api.message_components import Record

    runtime = loaded_plugin.runtime
    install_tts(runtime, monkeypatch)
    event = await qq_message(
        runtime, "/念晴 你好", message_id=22200 + ["account", "client", "binding"].index(change)
    )
    plugin = await load_voice(runtime, event)
    original = Record.convert_to_base64
    conversions, replacements = [], []

    async def convert_then_change_binding(record):
        encoded = await original(record)
        conversions.append(encoded)
        port = plugin.service.qq.adapters[("qq-test", "99999")]
        if change == "account":
            port.adapter.self_id = "99998"
        elif change == "client":
            replacement = type(runtime.qq_bot)()
            replacements.append(replacement)
            port.adapter.bot = replacement
        else:
            port.binding = port.binding.model_copy(update={"instance_id": "another-qq-instance"})
        return encoded

    monkeypatch.setattr(Record, "convert_to_base64", convert_then_change_binding)
    await (await official_pipeline(runtime)).execute(event)
    assert len(conversions) == 1 and voice_calls(runtime) == []
    assert all(bot.calls == [] for bot in replacements)
    rows = await voice_operations(plugin)
    assert len(rows) == 1 and rows[0]["status"] == "cancelled"


@pytest.mark.parametrize("tamper", ["file", "encoded_audio", "url"])
async def test_record_converter_rejects_changed_file_or_unbound_sdk_audio(
    loaded_plugin, monkeypatch, tamper
):
    from astrbot.api.message_components import Record

    runtime = loaded_plugin.runtime
    install_tts(runtime, monkeypatch)
    event = await qq_message(runtime, "/念晴 你好", message_id=22300 + len(tamper))
    plugin = await load_voice(runtime, event)
    original = Record.convert_to_base64
    paths = []

    async def change_converted_audio(record):
        path = private_path(record)
        paths.append(path)
        encoded = await original(record)
        if tamper == "file":
            path.write_bytes(different_wav())
            return encoded
        if tamper == "encoded_audio":
            return base64.b64encode(different_wav()).decode("ascii")
        return "https://example.invalid/private-audio.wav"

    monkeypatch.setattr(Record, "convert_to_base64", change_converted_audio)
    await (await official_pipeline(runtime)).execute(event)
    assert len(paths) == 1 and voice_calls(runtime) == []
    assert all(not path.exists() and not path.parent.exists() for path in paths)
    rows = await voice_operations(plugin)
    assert len(rows) == 1 and rows[0]["status"] in {"failed", "cancelled", "unknown"}
    assert "https://" not in str(rows) and "base64://" not in str(rows)


@pytest.mark.parametrize(
    "failure", [None, ValueError, NotImplementedError], ids=["missing_id", "value_error", "api"]
)
async def test_record_native_uncertainty_is_terminal_across_restart(
    loaded_plugin, monkeypatch, failure
):
    runtime = loaded_plugin.runtime
    install_tts(runtime, monkeypatch)
    message_id = 22400 + [None, ValueError, NotImplementedError].index(failure)
    event = await qq_message(runtime, "/念晴 你好", message_id=message_id)
    plugin = await load_voice(runtime, event)

    def native_response(parameters):
        if any(part.get("type") == "record" for part in parameters.get("message", [])):
            if failure is not None:
                raise failure("private-record-error-must-not-be-stored")
            return {}
        return {"message_id": 22499}

    runtime.qq_bot.responses["send_private_msg"] = native_response
    await (await official_pipeline(runtime)).execute(event)
    assert len(voice_calls(runtime)) == 1
    rows = await voice_operations(plugin)
    assert len(rows) == 1 and rows[0]["status"] == "unknown"
    assert "private-record-error" not in str(rows)
    await (await official_pipeline(runtime)).execute(
        await qq_message(runtime, "/念晴 你好", message_id=message_id)
    )
    plugin = await runtime.load()
    await (await official_pipeline(runtime)).execute(
        await qq_message(runtime, "/念晴 你好", message_id=message_id)
    )
    assert len(voice_calls(runtime)) == 1
    assert (await voice_operations(plugin))[0]["status"] == "unknown"


async def test_record_fixed_operation_expiry_is_not_extended_by_live_ttl_config(
    loaded_plugin, monkeypatch
):
    from astrbot.api.message_components import Record

    runtime = loaded_plugin.runtime
    install_tts(runtime, monkeypatch)
    event = await qq_message(runtime, "/念晴 你好", message_id=22501)
    plugin = await load_voice(runtime, event)
    original = Record.convert_to_base64
    conversions = []

    async def convert_then_expire(record):
        encoded = await original(record)
        conversions.append(encoded)
        row = (await voice_operations(plugin))[0]
        later = datetime.fromisoformat(row["expires_at"]) + timedelta(seconds=1)
        plugin.settings.tts.send_ttl_seconds += 3600
        monkeypatch.setattr(plugin.service.activity, "clock", lambda: later)
        return encoded

    monkeypatch.setattr(Record, "convert_to_base64", convert_then_expire)
    await (await official_pipeline(runtime)).execute(event)
    assert len(conversions) == 1 and voice_calls(runtime) == []
    rows = await voice_operations(plugin)
    assert len(rows) == 1 and rows[0]["status"] in {"cancelled", "expired"}


async def test_record_source_digest_rejects_converted_substitute_even_when_file_is_restored(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    install_tts(runtime, monkeypatch)
    event = await qq_message(runtime, "/念晴 你好", message_id=22601)
    plugin = await load_voice(runtime, event)
    package = runtime.module_path.rsplit(".", 1)[0]
    module = importlib.import_module(package + ".nianqing.onebot_record")
    original = module.record_to_segment
    paths, expected_digests = [], []

    async def substitute_during_conversion(path, *, expected_sha256=""):
        source = Path(path)
        old = await asyncio.to_thread(source.read_bytes)
        paths.append(source)
        expected_digests.append(expected_sha256)
        await asyncio.to_thread(source.write_bytes, different_wav())
        try:
            return await original(path, expected_sha256=expected_sha256)
        finally:
            # A final file-only comparison would see the original A here, even
            # though the converter could already have captured different B.
            await asyncio.to_thread(source.write_bytes, old)

    monkeypatch.setattr(module, "record_to_segment", substitute_during_conversion)
    await (await official_pipeline(runtime)).execute(event)
    result = event.get_extra("nianqing_tts_result")
    assert expected_digests == [result.audio.sha256]
    assert len(paths) == 1 and voice_calls(runtime) == []
    assert all(not path.exists() and not path.parent.exists() for path in paths)
    rows = await voice_operations(plugin)
    assert len(rows) == 1 and rows[0]["status"] == "failed"


async def test_record_voice_authorization_revoked_during_final_wav_validation_blocks_write(
    loaded_plugin, monkeypatch
):
    from astrbot.api.message_components import Record

    runtime = loaded_plugin.runtime
    install_tts(runtime, monkeypatch)
    event = await qq_message(runtime, "/念晴 你好", message_id=22602)
    plugin = await load_voice(runtime, event)
    package = runtime.module_path.rsplit(".", 1)[0]
    module = importlib.import_module(package + ".nianqing.voice_send")
    original_convert = Record.convert_to_base64
    original_validate = module.validate_wav
    converted, withdrawn = [], []

    async def convert(record):
        encoded = await original_convert(record)
        converted.append(encoded)
        return encoded

    async def validate_then_withdraw(*args, **kwargs):
        audio = await original_validate(*args, **kwargs)
        if converted:
            plugin.settings.tts.voice_authorized = False
            withdrawn.append(True)
        return audio

    monkeypatch.setattr(Record, "convert_to_base64", convert)
    monkeypatch.setattr(module, "validate_wav", validate_then_withdraw)
    await (await official_pipeline(runtime)).execute(event)
    assert len(converted) == 1 and withdrawn == [True]
    assert voice_calls(runtime) == []
    rows = await voice_operations(plugin)
    assert len(rows) == 1 and rows[0]["status"] == "cancelled"
