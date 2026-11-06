"""Real QQ Record/TTS framework flow, captured before any QQ network operation."""

import base64
import io
import stat
import wave
from pathlib import Path

import pytest
from test_astrbot import dialogue_keys, official_pipeline, qq_message
from test_tts_astrbot import REPLY, VOICE, install_tts

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


def private_path(record):
    path = Path(record.path)
    assert path.exists() and path.suffix == ".wav"
    assert stat.S_IMODE(path.stat().st_mode) & 0o077 == 0
    assert stat.S_IMODE(path.parent.stat().st_mode) & 0o077 == 0
    return path


async def load_voice(runtime, event, **tts_overrides):
    _, scope = dialogue_keys(event)
    plugin = await runtime.load(
        {
            "data_path": "p63b2-" + str(event.message_obj.message_id),
            "qq": {"enabled": True, "allow_private": True, "allow_group": True},
            "tts": {
                "enabled": True,
                "chat_enabled": True,
                "send_enabled": True,
                "local_provider_id": "local-tts",
                "cloud_provider_id": "cloud-tts",
                "voice_id": VOICE,
                "voice_authorized": True,
                **tts_overrides,
            },
            "tools": {
                "enabled": True,
                "allowed_names": ["speech.synthesize", "speech.send"],
                "allowed_scopes": [scope],
                "allow_side_effects": True,
            },
        }
    )
    runtime.qq_bot.responses["get_friend_list"] = [{"user_id": 10001}]
    runtime.providers.providers["session-model"].responder = lambda call: REPLY
    return plugin


def voice_calls(runtime):
    return [
        (action, params)
        for action, params in runtime.qq_bot.calls
        if action in {"send_private_msg", "send_group_msg"}
        and any(part.get("type") == "record" for part in params.get("message", []))
    ]


async def voice_operations(plugin):
    return await plugin.service.qq.ledger.db(
        lambda conn: [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM qq_operations WHERE kind='voice_message' ORDER BY created_at,id"
            )
        ]
    )


@pytest.mark.parametrize("group", [None, 20001])
async def test_tts_to_real_record_private_or_group_route_and_private_file_cleanup(
    loaded_plugin, monkeypatch, group
):
    from astrbot.api.message_components import Record

    runtime = loaded_plugin.runtime
    local, cloud = install_tts(runtime, monkeypatch)
    event = await qq_message(
        runtime,
        "/念晴 你好",
        group=group,
        message_id=92001 if group is None else 92011,
        at_self=bool(group),
    )
    plugin = await load_voice(runtime, event)
    paths = []
    original = Record.convert_to_base64

    async def inspect_record(record):
        path = private_path(record)
        paths.append(path)
        return await original(record)

    def platform_response(parameters):
        if any(part.get("type") == "record" for part in parameters.get("message", [])):
            assert paths and paths[-1].exists(), (
                "file must survive until SDK/network await completes"
            )
        return {"message_id": 77991}

    monkeypatch.setattr(Record, "convert_to_base64", inspect_record)
    runtime.qq_bot.responses["send_group_msg" if group else "send_private_msg"] = platform_response
    pipeline = await official_pipeline(runtime)
    await pipeline.execute(event)
    calls = voice_calls(runtime)
    assert len(calls) == 1 and local.calls == [(REPLY, VOICE)] and cloud.calls == []
    assert calls[0][0] == ("send_group_msg" if group else "send_private_msg")
    assert str(calls[0][1]["group_id" if group else "user_id"]) == str(group or 10001)
    segment = next(part for part in calls[0][1]["message"] if part["type"] == "record")
    assert segment["data"]["file"].startswith("base64://")
    data = base64.b64decode(segment["data"]["file"].removeprefix("base64://"))
    with wave.open(io.BytesIO(data), "rb") as wav:
        assert wav.getnchannels() == 1 and wav.getframerate() == 16000
        assert wav.readframes(wav.getnframes())
    assert paths and all(not path.exists() and not path.parent.exists() for path in paths)
    rows = await voice_operations(plugin)
    assert len(rows) == 1 and rows[0]["status"] == "sent"
    assert "77991" in rows[0]["result"]
    assert REPLY not in str(rows) and "base64://" not in str(rows)
    assert event.get_extra("nianqing_tts_result").status == "generated"
    assert event.get_extra("nianqing_tts_result").delivery_status == "not_attempted"
    assert event.get_extra("nianqing_voice_send_result").status == "returned"
    duplicate = await qq_message(
        runtime,
        "/念晴 你好",
        group=group,
        message_id=92001 if group is None else 92011,
        at_self=bool(group),
    )
    await pipeline.execute(duplicate)
    assert len(voice_calls(runtime)) == 1 and len(local.calls) == 1


@pytest.mark.parametrize("denial", ["switch", "tool_permission", "side_effects"])
async def test_independent_voice_permission_denies_send_without_losing_text_or_tts(
    loaded_plugin, monkeypatch, denial
):
    runtime = loaded_plugin.runtime
    local, _ = install_tts(runtime, monkeypatch)
    event = await qq_message(
        runtime,
        "/念晴 你好",
        message_id=92020 + {"switch": 0, "tool_permission": 1, "side_effects": 2}[denial],
    )
    plugin = await load_voice(runtime, event, send_enabled=denial != "switch")
    if denial == "tool_permission":
        plugin.settings.tools.allowed_names.remove("speech.send")
    elif denial == "side_effects":
        plugin.settings.tools.allow_side_effects = False
    await (await official_pipeline(runtime)).execute(event)
    assert local.calls == [(REPLY, VOICE)] and voice_calls(runtime) == []
    assert event.get_extra("nianqing_tts_result").status == "generated"
    assert any(
        REPLY in str(params.get("message"))
        for action, params in runtime.qq_bot.calls
        if action == "send_private_msg"
    )


@pytest.mark.parametrize("failure", ["network", "missing_id"])
async def test_unknown_voice_outcome_does_not_repeat_and_cleans_temp_file(
    loaded_plugin, monkeypatch, failure
):
    from astrbot.api.message_components import Record

    runtime = loaded_plugin.runtime
    install_tts(runtime, monkeypatch)
    event = await qq_message(runtime, "/念晴 你好", message_id=92030 + int(failure == "missing_id"))
    plugin = await load_voice(runtime, event)
    paths = []
    original = Record.convert_to_base64

    async def capture(record):
        paths.append(Path(record.path))
        return await original(record)

    def response(parameters):
        if any(part.get("type") == "record" for part in parameters.get("message", [])):
            if failure == "network":
                raise TimeoutError("private-voice-transport-secret")
            return {}
        return {"message_id": 11}

    monkeypatch.setattr(Record, "convert_to_base64", capture)
    runtime.qq_bot.responses["send_private_msg"] = response
    pipeline = await official_pipeline(runtime)
    await pipeline.execute(event)
    assert len(voice_calls(runtime)) == 1
    assert all(not path.exists() and not path.parent.exists() for path in paths)
    rows = await voice_operations(plugin)
    assert len(rows) == 1 and rows[0]["status"] == "unknown"
    assert "private-voice-transport-secret" not in str(rows)
    await pipeline.execute(
        await qq_message(runtime, "/念晴 你好", message_id=92030 + int(failure == "missing_id"))
    )
    assert len(voice_calls(runtime)) == 1


@pytest.mark.parametrize("denial", ["dnd", "halt"])
async def test_dnd_or_halt_prevents_voice_submission(loaded_plugin, monkeypatch, denial):
    runtime = loaded_plugin.runtime
    install_tts(runtime, monkeypatch)
    event = await qq_message(runtime, "/念晴 你好", message_id=92040 + int(denial == "halt"))
    plugin = await load_voice(runtime, event)
    if denial == "dnd":
        plugin.settings.qq = type(plugin.settings.qq).model_validate(
            {**plugin.settings.qq.model_dump(), "per_contact": {"10001": {"dnd": True}}}
        )
    else:
        await plugin.service.activity.halt()
    await (await official_pipeline(runtime)).execute(event)
    assert voice_calls(runtime) == []


async def test_public_send_api_cannot_redirect_private_tts_to_another_group(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    install_tts(runtime, monkeypatch)
    event = await qq_message(runtime, "/念晴 你好", message_id=92050)
    plugin = await load_voice(runtime, event, send_enabled=False)
    await (await official_pipeline(runtime)).execute(event)
    result = event.get_extra("nianqing_tts_result")
    assert result.status == "generated"
    plugin.settings.tts.send_enabled = True
    route = plugin._qq_inbound(event, "你好").model_dump()
    route["group_id"] = "29999"
    from importlib import import_module

    backend_module = import_module(runtime.module_path.rsplit(".", 1)[0] + ".nianqing.tts")
    sent = await plugin.service.voice_sender.send(
        backend_module.AstrBotTTSBackend(runtime.context), result, route=route
    )
    assert sent.status != "returned" and voice_calls(runtime) == []


async def test_send_permission_revoked_after_record_read_blocks_final_network_write(
    loaded_plugin, monkeypatch
):
    from astrbot.api.message_components import Record

    runtime = loaded_plugin.runtime
    install_tts(runtime, monkeypatch)
    event = await qq_message(runtime, "/念晴 你好", message_id=92060)
    plugin = await load_voice(runtime, event)
    paths = []
    original = Record.convert_to_base64

    async def revoke_after_read(record):
        path = private_path(record)
        paths.append(path)
        encoded = await original(record)
        assert encoded
        plugin.settings.tts.send_enabled = False
        return encoded

    monkeypatch.setattr(Record, "convert_to_base64", revoke_after_read)
    await (await official_pipeline(runtime)).execute(event)
    assert paths and voice_calls(runtime) == []
    assert all(not path.exists() and not path.parent.exists() for path in paths)
    rows = await voice_operations(plugin)
    assert len(rows) == 1 and rows[0]["status"] == "cancelled"
    assert event.get_extra("nianqing_tts_result").status == "generated"
    assert event.get_extra("nianqing_voice_send_result").status != "returned"
