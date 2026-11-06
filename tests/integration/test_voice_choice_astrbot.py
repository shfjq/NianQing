"""Real AstrBot choice/TTS/QQ flow; only TTS output and QQ network are captured."""

from datetime import timedelta

import pytest
from test_astrbot import dialogue_keys, official_pipeline, qq_message
from test_tts_astrbot import REPLY, VOICE, install_tts
from test_voice_send_astrbot import voice_calls, voice_operations

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


def text_calls(runtime):
    return [
        (action, params)
        for action, params in runtime.qq_bot.calls
        if action in {"send_private_msg", "send_group_msg"}
        and any(part.get("type") == "text" for part in params.get("message", []))
    ]


async def load_choice(runtime, event):
    _, scope = dialogue_keys(event)
    plugin = await runtime.load(
        {
            "data_path": "p63b3-" + str(event.message_obj.message_id),
            "qq": {"enabled": True, "allow_private": True, "allow_group": True},
            "tts": {
                "enabled": True,
                "chat_enabled": True,
                "send_enabled": True,
                "auto_select": True,
                "local_provider_id": "local-tts",
                "cloud_provider_id": "cloud-tts",
                "voice_id": VOICE,
                "voice_authorized": True,
            },
            "tools": {
                "enabled": True,
                "allowed_names": ["speech.synthesize", "speech.send"],
                "allowed_scopes": [scope],
                "allow_side_effects": True,
            },
        }
    )
    runtime.qq_bot.responses["get_friend_list"] = [{"user_id": 10001}, {"user_id": 10002}]
    runtime.providers.providers["session-model"].responder = lambda call: REPLY
    return plugin


def allow_scope(plugin, event):
    _, scope = dialogue_keys(event)
    plugin.settings.tools.allowed_scopes = list(
        dict.fromkeys([*plugin.settings.tools.allowed_scopes, scope])
    )


def advance(plugin):
    now = plugin.service.activity.now() + timedelta(minutes=2)
    plugin.service.activity.clock = lambda: now


async def build_real_familiarity(runtime, pipeline, first_message_id):
    # P3 intentionally grants only a small familiar increment for one light event.
    # Ordinary independent interactions establish the threshold without DB writes.
    for index in range(3):
        await pipeline.execute(
            await qq_message(runtime, "/念晴 继续聊聊", message_id=first_message_id + index)
        )


async def test_auto_choice_defaults_to_text_without_spending_tts_budget(loaded_plugin, monkeypatch):
    runtime = loaded_plugin.runtime
    local, cloud = install_tts(runtime, monkeypatch)
    event = await qq_message(runtime, "/念晴 你好", message_id=93001)
    plugin = await load_choice(runtime, event)
    await (await official_pipeline(runtime)).execute(event)
    assert event.get_extra("nianqing_voice_choice").transport == "text"
    assert local.calls == cloud.calls == [] and voice_calls(runtime) == []
    assert len(text_calls(runtime)) == 1
    assert await voice_operations(plugin) == []


@pytest.mark.parametrize("group", [None, 20001])
async def test_explicit_private_or_group_voice_request_uses_one_transport(
    loaded_plugin, monkeypatch, group
):
    runtime = loaded_plugin.runtime
    local, _ = install_tts(runtime, monkeypatch)
    event = await qq_message(
        runtime,
        "/念晴 请用语音回答",
        group=group,
        at_self=bool(group),
        message_id=93010 + int(bool(group)),
    )
    await load_choice(runtime, event)
    await (await official_pipeline(runtime)).execute(event)
    assert event.get_extra("nianqing_voice_choice").transport == "voice"
    assert local.calls == [(REPLY, VOICE)]
    assert len(voice_calls(runtime)) == 1 and text_calls(runtime) == []
    action, params = voice_calls(runtime)[0]
    assert action == ("send_group_msg" if group else "send_private_msg")
    assert str(params["group_id" if group else "user_id"]) == str(group or 10001)


async def test_explicit_refusal_survives_reload_and_does_not_become_another_persons_preference(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    local, _ = install_tts(runtime, monkeypatch)
    refusal = await qq_message(runtime, "/念晴 不要给我发语音", message_id=93020)
    await load_choice(runtime, refusal)
    pipeline = await official_pipeline(runtime)
    await pipeline.execute(refusal)
    assert refusal.get_extra("nianqing_voice_choice").transport == "text"
    plugin = await runtime.load()
    followup = await qq_message(runtime, "/念晴 请用语音回答", message_id=93021)
    await pipeline.execute(followup)
    assert followup.get_extra("nianqing_voice_choice").transport == "text"
    assert local.calls == []
    group = await qq_message(
        runtime, "/念晴 请用语音回答", group=20002, at_self=True, message_id=93022
    )
    allow_scope(plugin, group)
    await pipeline.execute(group)
    assert group.get_extra("nianqing_voice_choice").transport == "text"
    assert "不要给我发语音" not in str(runtime.providers.providers["session-model"].calls[-1])
    independent = await qq_message(runtime, "/念晴 请用语音回答", sender=10002, message_id=93023)
    allow_scope(plugin, independent)
    await pipeline.execute(independent)
    assert independent.get_extra("nianqing_voice_choice").transport == "voice"
    assert len(local.calls) == 1
    assert len(voice_calls(runtime)) == 1
    assert str(voice_calls(runtime)[0][1]["user_id"]) == "10002"


async def test_persistent_preference_positive_state_and_persona_affect_real_choice(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    local, _ = install_tts(runtime, monkeypatch)
    seed = await qq_message(runtime, "/念晴 谢谢你，我喜欢听语音", message_id=93030)
    plugin = await load_choice(runtime, seed)
    pipeline = await official_pipeline(runtime)
    await pipeline.execute(seed)
    await build_real_familiarity(runtime, pipeline, 93100)
    advance(plugin)
    followup = await qq_message(runtime, "/念晴 我们继续聊星空", message_id=93031)
    await pipeline.execute(followup)
    assert followup.get_extra("nianqing_voice_choice").transport == "voice"
    assert voice_calls(runtime) and local.calls
    previous = len(voice_calls(runtime))
    plugin.settings.character_traits = "只用文字交流，保持友善。"
    await plugin.service.persona.ensure(plugin.settings)
    advance(plugin)
    text = await qq_message(runtime, "/念晴 请用语音回答", message_id=93032)
    await pipeline.execute(text)
    assert text.get_extra("nianqing_voice_choice").transport == "text"
    assert len(voice_calls(runtime)) == previous


async def test_real_trust_event_reduces_voice_willingness(loaded_plugin, monkeypatch):
    runtime = loaded_plugin.runtime
    local, _ = install_tts(runtime, monkeypatch)
    breach = await qq_message(runtime, "/念晴 我故意欺骗了你，把秘密告诉了别人", message_id=93040)
    plugin = await load_choice(runtime, breach)
    pipeline = await official_pipeline(runtime)
    await pipeline.execute(breach)
    actor, scope = dialogue_keys(breach)
    relation = await plugin.service.social.relationship(actor, scope)
    assert relation.trust < 45
    followup = await qq_message(runtime, "/念晴 请用语音回答", message_id=93041)
    await pipeline.execute(followup)
    assert followup.get_extra("nianqing_voice_choice").transport == "text"
    assert local.calls == [] and voice_calls(runtime) == []


async def test_unknown_voice_result_does_not_append_text_or_repeat(loaded_plugin, monkeypatch):
    runtime = loaded_plugin.runtime
    local, _ = install_tts(runtime, monkeypatch)
    event = await qq_message(runtime, "/念晴 请用语音回答", message_id=93050)
    await load_choice(runtime, event)

    def response(params):
        if any(part.get("type") == "record" for part in params.get("message", [])):
            raise TimeoutError("private-choice-transport-never-log")
        return {"message_id": 12}

    runtime.qq_bot.responses["send_private_msg"] = response
    pipeline = await official_pipeline(runtime)
    await pipeline.execute(event)
    assert event.get_extra("nianqing_voice_send_result").status == "unknown"
    assert len(voice_calls(runtime)) == 1 and text_calls(runtime) == []
    await pipeline.execute(await qq_message(runtime, "/念晴 请用语音回答", message_id=93050))
    assert len(voice_calls(runtime)) == len(local.calls) == 1 and text_calls(runtime) == []


@pytest.mark.parametrize("guard", ["dnd", "halt"])
async def test_choice_respects_existing_contact_boundary_and_emergency_stop(
    loaded_plugin, monkeypatch, guard
):
    runtime = loaded_plugin.runtime
    local, _ = install_tts(runtime, monkeypatch)
    event = await qq_message(runtime, "/念晴 请用语音回答", message_id=93060 + int(guard == "halt"))
    plugin = await load_choice(runtime, event)
    if guard == "dnd":
        plugin.settings.qq = type(plugin.settings.qq).model_validate(
            {**plugin.settings.qq.model_dump(), "per_contact": {"10001": {"dnd": True}}}
        )
    else:
        await plugin.service.activity.halt()
    await (await official_pipeline(runtime)).execute(event)
    assert voice_calls(runtime) == [] and local.calls == []


async def test_existing_social_tick_can_select_one_voice_without_parallel_text_send(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    local, _ = install_tts(runtime, monkeypatch)
    seed = await qq_message(runtime, "/念晴 谢谢你，我喜欢听语音", message_id=93070)
    plugin = await load_choice(runtime, seed)
    pipeline = await official_pipeline(runtime)
    await pipeline.execute(seed)
    await build_real_familiarity(runtime, pipeline, 93110)
    plugin.settings.qq.start_hour = plugin.settings.qq.end_hour = 0
    advance(plugin)
    runtime.qq_bot.calls.clear()
    local.calls.clear()
    outcome = await plugin.service.qq.tick()
    assert len(voice_calls(runtime)) == 1 and text_calls(runtime) == [], outcome
    assert len(local.calls) == 1
    await plugin.service.qq.tick()
    assert len(voice_calls(runtime)) == 1 and len(local.calls) == 1
    rows = await voice_operations(plugin)
    assert any(row["status"] == "sent" for row in rows)
