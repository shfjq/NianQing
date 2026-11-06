"""Official QQ event conversion and SDK image send, captured before real network."""

import hashlib
import io
import json

import pytest
from PIL import Image
from test_astrbot import dialogue_keys, official_pipeline, qq_message

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


async def setup_emotes(runtime, event, *, enabled=True, automatic=False):
    actor, scope = dialogue_keys(event)
    suffix = (
        str(event.message_obj.message_id)
        + "-"
        + hashlib.sha256((scope + str(enabled) + str(automatic)).encode()).hexdigest()[:8]
    )
    root = runtime.root / ("p62b-resources-" + suffix)
    root.mkdir(exist_ok=True)
    output = io.BytesIO()
    Image.new("RGB", (3, 3), "red").save(output, format="PNG")
    data = output.getvalue()
    (root / "happy.png").write_bytes(data)
    manifest = root / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "items": [
                    {
                        "id": "happy",
                        "file": "happy.png",
                        "tags": ["开心", "友好"],
                        "aliases": [],
                        "actors": [actor],
                        "scopes": [scope],
                        "source": "authorized capture",
                        "license": "user",
                        "sha256": hashlib.sha256(data).hexdigest(),
                    }
                ],
            }
        )
    )
    plugin = await runtime.load(
        {
            "data_path": "p62b-send-" + suffix,
            "qq": {"enabled": True, "allow_private": True, "allow_group": True},
            "vision": {
                "enabled": True,
                "emote_send_enabled": enabled,
                "auto_emotes": automatic,
                "emote_manifest": str(manifest),
                "emote_root": str(root),
            },
            "tools": {
                "enabled": True,
                "allowed_names": ["emote.send"],
                "allowed_scopes": [scope],
                "allow_side_effects": True,
            },
        }
    )
    runtime.qq_bot.responses["get_friend_list"] = [{"user_id": 10001}]
    return plugin, manifest


def image_calls(runtime):
    return [
        (kind, params)
        for kind, params in runtime.qq_bot.calls
        if kind in {"send_private_msg", "send_group_msg"}
        and any(part.get("type") == "image" for part in params.get("message", []))
    ]


@pytest.mark.parametrize("group", [None, 20001])
async def test_p62b_sdk_sends_authorized_image_once_with_unconfirmed_delivery_receipt(
    loaded_plugin, group
):
    runtime = loaded_plugin.runtime
    event = await qq_message(
        runtime, "/念晴 表情 发送 happy", group=group, message_id=8101, at_self=bool(group)
    )
    plugin, _ = await setup_emotes(runtime, event)
    pipeline = await official_pipeline(runtime)
    await pipeline.execute(event)
    calls = image_calls(runtime)
    assert len(calls) == 1
    assert calls[0][0] == ("send_group_msg" if group else "send_private_msg")
    assert calls[0][1]["group_id" if group else "user_id"] == (group or 10001)
    file = next(p["data"]["file"] for p in calls[0][1]["message"] if p["type"] == "image")
    assert file.startswith("base64://")
    rows = await plugin.service.qq.ledger.db(
        lambda conn: [
            dict(r) for r in conn.execute("SELECT * FROM qq_operations WHERE kind='emote_message'")
        ]
    )
    assert len(rows) == 1 and rows[0]["status"] == "accepted"
    assert "delivery_unconfirmed" in rows[0]["result"] and "base64://" not in str(rows)
    duplicate = await qq_message(
        runtime, "/念晴 表情 发送 happy", group=group, message_id=8101, at_self=bool(group)
    )
    await pipeline.execute(duplicate)
    assert len(image_calls(runtime)) == 1


@pytest.mark.parametrize("enabled,withdraw", [(False, False), (True, True)])
async def test_p62b_denied_or_withdrawn_resource_is_not_submitted(loaded_plugin, enabled, withdraw):
    runtime = loaded_plugin.runtime
    event = await qq_message(runtime, "/念晴 表情 发送 happy", message_id=8201)
    _, manifest = await setup_emotes(runtime, event, enabled=enabled)
    if withdraw:
        manifest.write_text('{"version":1,"items":[]}')
    await (await official_pipeline(runtime)).execute(event)
    assert image_calls(runtime) == []


async def test_p62b_sdk_failure_is_unknown_and_does_not_repeat(loaded_plugin):
    runtime = loaded_plugin.runtime
    event = await qq_message(runtime, "/念晴 表情 发送 happy", message_id=8301)
    plugin, _ = await setup_emotes(runtime, event)

    def reply(parameters):
        if any(p.get("type") == "image" for p in parameters.get("message", [])):
            raise TimeoutError("captured network failure")
        return {"message_id": 99}

    runtime.qq_bot.responses["send_private_msg"] = reply
    pipeline = await official_pipeline(runtime)
    await pipeline.execute(event)
    assert len(image_calls(runtime)) == 1
    row = await plugin.service.qq.ledger.db(
        lambda conn: dict(
            conn.execute("SELECT * FROM qq_operations WHERE kind='emote_message'").fetchone()
        )
    )
    assert row["status"] == "unknown" and "sdk_delivery_unconfirmed" in row["result"]
    await pipeline.execute(await qq_message(runtime, "/念晴 表情 发送 happy", message_id=8301))
    assert len(image_calls(runtime)) == 1


@pytest.mark.parametrize("automatic", [False, True])
async def test_p62b_normal_chat_attaches_emote_only_when_separately_enabled(
    loaded_plugin, automatic
):
    runtime = loaded_plugin.runtime
    event = await qq_message(runtime, "/念晴 今天很开心，谢谢你", message_id=8401)
    await setup_emotes(runtime, event, automatic=automatic)
    await (await official_pipeline(runtime)).execute(event)
    assert len(image_calls(runtime)) == int(automatic)
    assert len(runtime.providers.providers["session-model"].calls) == 1
