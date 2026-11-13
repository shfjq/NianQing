"""Real AstrBot image conversion with only platform delivery captured."""

from unittest.mock import AsyncMock

import pytest
from test_astrbot import official_pipeline, qq_message
from test_emote_astrbot import image_calls, setup_emotes

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


async def image_rows(plugin):
    return await plugin.service.qq.ledger.db(
        lambda conn: [
            dict(row)
            for row in conn.execute("SELECT * FROM qq_operations WHERE kind='emote_message'")
        ]
    )


@pytest.mark.parametrize("change", ["manifest", "permission", "halt", "file", "config"])
async def test_image_final_guard_runs_after_official_component_conversion(
    loaded_plugin, monkeypatch, change
):
    from astrbot.api.message_components import Image
    from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
        AiocqhttpMessageEvent,
    )

    runtime = loaded_plugin.runtime
    event = await qq_message(
        runtime,
        "/念晴 表情 发送 happy",
        message_id=20100 + ["manifest", "permission", "halt", "file", "config"].index(change),
    )
    plugin, manifest = await setup_emotes(runtime, event)
    original = AiocqhttpMessageEvent._from_segment_to_dict
    converted_images = []

    async def convert_then_withdraw(segment):
        result = await original(segment)
        if isinstance(segment, Image):
            converted_images.append(result)
            if change == "manifest":
                manifest.write_text('{"version":1,"items":[]}')
            elif change == "permission":
                plugin.settings.qq.enabled = False
            elif change == "halt":
                await plugin.service.activity.halt()
            elif change == "config":
                plugin.settings.vision.emote_manifest = ""
            else:
                (manifest.parent / "happy.png").write_bytes(b"invalid replacement")
        return result

    monkeypatch.setattr(
        AiocqhttpMessageEvent, "_from_segment_to_dict", staticmethod(convert_then_withdraw)
    )
    await (await official_pipeline(runtime)).execute(event)
    assert len(converted_images) == 1
    assert converted_images[0]["data"]["file"].startswith("base64://")
    assert image_calls(runtime) == []
    rows = await image_rows(plugin)
    assert len(rows) == 1
    # Existing halt conservatively freezes running receipts as unknown.
    assert rows[0]["status"] == ("unknown" if change == "halt" else "cancelled")
    assert "base64://" not in str(rows) and "happy.png" not in str(rows)


@pytest.mark.parametrize("change", ["account", "group"])
async def test_image_final_guard_keeps_original_host_account_and_group(
    loaded_plugin, monkeypatch, change
):
    from astrbot.api.message_components import Image
    from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
        AiocqhttpMessageEvent,
    )

    runtime = loaded_plugin.runtime
    event = await qq_message(
        runtime,
        "/念晴 表情 发送 happy",
        group=20001,
        at_self=True,
        message_id=20200 + len(change),
    )
    plugin, _ = await setup_emotes(runtime, event)
    original_route = plugin._qq_inbound(event)
    original = AiocqhttpMessageEvent._from_segment_to_dict
    converted = []

    async def convert_then_change_route(segment):
        result = await original(segment)
        if isinstance(segment, Image):
            converted.append(result)
            if change == "account":
                event.message_obj.self_id = "99998"
                event.message_obj.raw_message["self_id"] = 99998
            else:
                event.message_obj.group_id = "20002"
                event.message_obj.session_id = "20002"
                event.message_obj.raw_message["group_id"] = 20002
                event.session_id = "20002"
        return result

    monkeypatch.setattr(
        AiocqhttpMessageEvent, "_from_segment_to_dict", staticmethod(convert_then_change_route)
    )
    await (await official_pipeline(runtime)).execute(event)
    assert len(converted) == 1
    assert image_calls(runtime) == []
    # The changed event is internally valid; it still cannot replace the bound route.
    changed_route = plugin._qq_inbound(event)
    assert changed_route is not None and changed_route.scope != original_route.scope
    rows = await image_rows(plugin)
    assert len(rows) == 1 and rows[0]["status"] == "cancelled"
    assert rows[0]["scope"] == original_route.scope


@pytest.mark.parametrize(
    "failure",
    [None, ValueError, NotImplementedError],
    ids=["missing_id", "value_error", "unavailable"],
)
async def test_image_uncertain_native_outcome_is_not_replayed_after_restart(loaded_plugin, failure):
    runtime = loaded_plugin.runtime
    message_id = 20301 + [None, ValueError, NotImplementedError].index(failure)
    event = await qq_message(runtime, "/念晴 表情 发送 happy", message_id=message_id)
    plugin, _ = await setup_emotes(runtime, event)

    def missing_image_id(parameters):
        if any(part.get("type") == "image" for part in parameters.get("message", [])):
            # The client has already recorded entry into its native write. An
            # exception class cannot prove that this operation did not execute.
            if failure is not None:
                raise failure("sensitive-captured-error-must-not-be-persisted")
            return {}
        return {"message_id": 501}

    runtime.qq_bot.responses["send_private_msg"] = missing_image_id
    await (await official_pipeline(runtime)).execute(event)
    assert len(image_calls(runtime)) == 1
    rows = await image_rows(plugin)
    assert len(rows) == 1 and rows[0]["status"] == "unknown"
    assert "sensitive-captured-error" not in str(rows)
    await (await official_pipeline(runtime)).execute(
        await qq_message(runtime, "/念晴 表情 发送 happy", message_id=message_id)
    )
    plugin = await runtime.load()
    await (await official_pipeline(runtime)).execute(
        await qq_message(runtime, "/念晴 表情 发送 happy", message_id=message_id)
    )
    assert len(image_calls(runtime)) == 1
    assert (await image_rows(plugin))[0]["status"] == "unknown"


async def test_image_registered_port_uses_official_client_without_event_send(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    event = await qq_message(runtime, "/念晴 表情 发送 happy", message_id=20401)
    plugin, _ = await setup_emotes(runtime, event)
    plugin._register_qq_transport(event)
    await plugin.service.qq.observe(plugin._qq_inbound(event), explicit_reply=True)
    old_sender = AsyncMock(side_effect=AssertionError("event.send image fallback is forbidden"))
    monkeypatch.setattr(event, "send", old_sender)

    results = [result async for result in plugin._reply(event, "表情 发送 happy")]
    assert "已提交" in str([part.text for result in results for part in result.chain])
    old_sender.assert_not_awaited()
    calls = image_calls(runtime)
    assert len(calls) == 1 and calls[0][0] == "send_private_msg"
    assert calls[0][1]["user_id"] == 10001
    rows = await image_rows(plugin)
    assert len(rows) == 1 and rows[0]["status"] == "accepted"
    assert "delivery_unconfirmed" in rows[0]["result"]
    assert runtime.providers.providers["session-model"].calls == []
