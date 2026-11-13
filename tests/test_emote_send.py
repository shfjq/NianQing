"""Real core services/SQLite, with only the outbound sender replaced."""

import asyncio
import base64
import hashlib
import io
import json
from unittest.mock import AsyncMock

import pytest
from PIL import Image
from test_qq_social import Runtime

from nianqing.communication import (
    AccountIdentity,
    Capability,
    OperationResult,
    TransportSource,
)
from nianqing.images import SafeImage


class CaptureImagePort:
    """Only the network is captured; use the same guarded message contract."""

    def __init__(self, route, sender):
        self.binding = TransportSource(
            driver_id="test.emote",
            instance_id=route["platform_id"],
            account=AccountIdentity(namespace="qq.uin", account_id=route["self_id"]),
        )
        self.sender = sender

    def capability_set(self):
        return tuple(
            Capability(
                action=action,
                support="available",
                source="driver",
                verification="declared",
                message_types=("image",),
            )
            for action in ("private_message", "group_message")
        )

    async def send(self, operation, *, before_dispatch):
        if await before_dispatch() is not True:
            return OperationResult(status="denied", dispatch="not_dispatched")
        part = operation.content[0]
        await self.sender(
            SafeImage(
                media_type=part.media_type,
                sha256=part.reference.removeprefix("sha256:"),
                data_url="data:image/png;base64," + base64.b64encode(part.data).decode("ascii"),
                source="test-captured-image",
            )
        )
        return OperationResult(status="accepted", dispatch="attempted", evidence="api_acknowledged")


@pytest.fixture
async def rig(tmp_path):
    runtime = Runtime(tmp_path / "emotes.sqlite3")
    await runtime.start()
    route, _ = await runtime.seed("今天很开心，谢谢你")
    output = io.BytesIO()
    Image.new("RGB", (3, 3), "red").save(output, format="PNG")
    data = output.getvalue()
    (tmp_path / "happy.png").write_bytes(data)
    manifest = tmp_path / "manifest.json"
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
                        "actors": [route["actor"]],
                        "scopes": [route["scope"]],
                        "source": "authorized test",
                        "license": "user",
                        "sha256": hashlib.sha256(data).hexdigest(),
                    }
                ],
            }
        )
    )
    policy = runtime.chat.settings.vision
    policy.enabled = policy.emote_send_enabled = True
    policy.emote_manifest, policy.emote_root = str(manifest), str(tmp_path)
    tools = runtime.chat.settings.tools
    tools.enabled = tools.allow_side_effects = True
    tools.allowed_names, tools.allowed_scopes = ["emote.send"], [route["scope"]]
    sender = AsyncMock(return_value=None)
    yield runtime, route, sender, manifest
    for chat in reversed(runtime.services):
        if chat.run_id:
            await chat.close()


async def send(rig, query="happy", **kwargs):
    runtime, route, sender, _ = rig
    return await runtime.chat.emote_sender.send(
        query, route=route, port=CaptureImagePort(route, sender), **kwargs
    )


async def test_emote_uses_clean_bytes_and_records_submission_not_verified_delivery(rig):
    runtime, _, sender, _ = rig
    result = await send(rig)
    assert result.status == "returned" and result.reason == "sdk_submission_only"
    assert sender.call_args.args[0].data_url.startswith("data:image/png;base64,")
    rows = await runtime.rows("qq_operations")
    assert len(rows) == 1 and rows[0]["kind"] == "emote_message"
    assert rows[0]["status"] == "accepted" and "delivery_unconfirmed" in rows[0]["result"]
    assert "data:image" not in str(rows) and "happy.png" not in str(rows)


@pytest.mark.parametrize(
    "change", ["vision", "send", "tools", "effects", "qq", "private", "scope", "dnd", "halt"]
)
async def test_emote_send_requires_all_independent_permissions(rig, change):
    runtime, route, sender, _ = rig
    chat = runtime.chat
    if change == "vision":
        chat.settings.vision.enabled = False
    elif change == "send":
        chat.settings.vision.emote_send_enabled = False
    elif change == "tools":
        chat.settings.tools.enabled = False
    elif change == "effects":
        chat.settings.tools.allow_side_effects = False
    elif change == "qq":
        chat.settings.qq.enabled = False
    elif change == "private":
        chat.settings.qq.allow_private = False
    elif change == "scope":
        chat.settings.tools.allowed_scopes = []
    elif change == "dnd":
        await chat.qq.ledger.set_contact(
            route["platform_id"], route["self_id"], route["user_id"], dnd=True
        )
    elif change == "halt":
        await chat.activity.halt()
    assert (await send(rig)).status in {"denied", "unknown"}
    sender.assert_not_awaited()


async def test_same_event_concurrency_never_submits_twice(rig):
    _, _, sender, _ = rig
    results = await asyncio.gather(*(send(rig) for _ in range(4)))
    assert sum(result.status == "returned" for result in results) == 1
    assert sender.await_count == 1


@pytest.mark.parametrize("mode", ["withdraw", "corrupt", "missing"])
async def test_resource_withdrawal_or_damage_blocks_dispatch(rig, mode):
    runtime, _, sender, manifest = rig
    if mode == "withdraw":
        manifest.write_text('{"version":1,"items":[]}')
    elif mode == "corrupt":
        (manifest.parent / "happy.png").write_bytes(b"broken")
    elif mode == "missing":
        (manifest.parent / "happy.png").unlink()
    assert (await send(rig)).status == "denied"
    sender.assert_not_awaited()
    assert await runtime.rows("qq_operations") == []


async def test_sender_failure_is_unknown_and_never_retried(rig):
    runtime, _, sender, _ = rig
    sender.side_effect = TimeoutError("private token must not be logged")
    assert (await send(rig)).status == "unknown"
    assert (await send(rig)).reason == "duplicate_no_replay"
    assert sender.await_count == 1
    row = (await runtime.rows("qq_operations"))[0]
    assert row["status"] == "unknown" and "private token" not in row["result"]


async def test_new_events_still_obey_persistent_send_interval(rig):
    runtime, route, sender, _ = rig
    assert (await send(rig)).status == "returned"
    new_route, _ = await runtime.seed("继续开心地聊")
    assert (
        await runtime.chat.emote_sender.send(
            "happy", route=new_route, port=CaptureImagePort(new_route, sender)
        )
    ).status == "denied"
    assert sender.await_count == 1


async def test_automatic_choice_reads_actual_personality_and_mood(rig):
    runtime, _, sender, _ = rig
    runtime.chat.settings.vision.auto_emotes = True
    assert (await send(rig, "今天开心", automatic=True)).status == "returned"
    assert sender.await_count == 1


async def test_core_preference_can_choose_not_to_send(rig):
    runtime, _, sender, _ = rig
    runtime.chat.settings.core_principles = "不使用表情，保持文字交流。"
    await runtime.chat.persona.ensure(runtime.chat.settings)
    assert (await send(rig)).reason == "chosen_silence"
    sender.assert_not_awaited()


async def test_permission_revoked_during_final_resource_read_prevents_send(rig, monkeypatch):
    from nianqing.emotes import EmoteCatalog

    runtime, _, sender, _ = rig
    original, count = EmoteCatalog.resolve, 0

    async def resolve(self, *args, **kwargs):
        nonlocal count
        count += 1
        result = await original(self, *args, **kwargs)
        if count == 2:
            runtime.chat.settings.qq.enabled = False
        return result

    monkeypatch.setattr(EmoteCatalog, "resolve", resolve)
    assert (await send(rig)).status == "denied"
    sender.assert_not_awaited()
