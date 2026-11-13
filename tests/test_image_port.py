"""Image-only contract and original durable QQ queue with a non-network driver."""

import asyncio
import base64
import hashlib
import io
import json

import pytest
from PIL import Image
from pydantic import ValidationError
from test_emote_send import rig as rig
from test_qq_social import PLATFORM, SELF, USER

from nianqing.communication import (
    AccountIdentity,
    AdapterError,
    Capability,
    MessagePart,
    MessagePort,
    OperationResult,
    TransportSource,
)
from nianqing.images import ImagePolicy, _verify
from nianqing.qq_port import operation_from_qq


def clean_image():
    content = io.BytesIO()
    Image.new("RGB", (3, 3), "blue").save(content, format="PNG")
    return _verify(content.getvalue(), ImagePolicy(enabled=True))


def image_part():
    safe = clean_image()
    raw = base64.b64decode(safe.data_url.split(",", 1)[1], validate=True)
    return MessagePart(
        kind="image", reference="sha256:" + safe.sha256, media_type="image/png", data=raw
    )


class ImageCapturePort:
    """Same business port; no OneBot methods, host event or platform client."""

    def __init__(self):
        self.binding = TransportSource(
            driver_id="test.image-capture",
            instance_id=PLATFORM,
            account=AccountIdentity(namespace="qq.uin", account_id=SELF),
        )
        self.types = ("image",)
        self.support = "available"
        self.entered = 0
        self.calls = []
        self.before_guard = None
        self.failure = None
        self.result = OperationResult(
            status="accepted", dispatch="attempted", evidence="api_acknowledged"
        )

    def capability_set(self):
        return tuple(
            Capability(
                action=action,
                support=self.support,
                source="driver",
                verification="declared",
                message_types=self.types,
            )
            for action in ("private_message", "group_message")
        )

    async def send(self, operation, *, before_dispatch):
        self.entered += 1
        if self.before_guard is not None:
            await self.before_guard()
        if await before_dispatch() is not True:
            return OperationResult(
                status="denied",
                dispatch="not_dispatched",
                error=AdapterError(code="permission_denied"),
            )
        self.calls.append(operation)
        if self.failure is not None:
            raise self.failure
        return self.result


async def send_image(rig, port, *, route=None):
    runtime, original, _, _ = rig
    return await runtime.chat.emote_sender.send("happy", route=route or original, port=port)


def test_image_contract_keeps_bounded_bytes_out_of_repr_and_serialization():
    part = image_part()
    assert part.data.startswith(b"\x89PNG\r\n\x1a\n")
    assert part.reference == "sha256:" + hashlib.sha256(part.data).hexdigest()
    assert "data" not in part.model_dump()
    assert "data" not in part.model_dump(mode="json")
    assert "PNG" not in repr(part) and "sha256:" not in repr(part)


@pytest.mark.parametrize("change", ["digest", "mime", "text", "oversize", "coercion"])
def test_image_contract_rejects_unbound_or_non_image_bytes(change):
    part = image_part()
    values = {
        "kind": "image",
        "reference": part.reference,
        "media_type": "image/png",
        "data": part.data,
    }
    if change == "digest":
        values["reference"] = "sha256:" + "0" * 64
    elif change == "mime":
        values["media_type"] = "image/jpeg"
    elif change == "text":
        values = {"kind": "text", "text": "hello", "data": part.data}
    elif change == "oversize":
        values["data"] = b"x" * (5 * 1024 * 1024 + 1)
        values["reference"] = "sha256:" + hashlib.sha256(values["data"]).hexdigest()
    else:
        values["data"] = bytearray(part.data)
    with pytest.raises(ValidationError):
        MessagePart(**values)


@pytest.mark.parametrize("group", [None, "77777"])
async def test_minimal_image_driver_uses_same_private_and_group_ledger(rig, group):
    runtime, route, _, manifest = rig
    if group is not None:
        route, _ = await runtime.seed("谢谢你的帮助", group=group)
        content = json.loads(manifest.read_text())
        content["items"][0]["scopes"].append(route["scope"])
        manifest.write_text(json.dumps(content))
        runtime.chat.settings.tools.allowed_scopes.append(route["scope"])
    port = ImageCapturePort()
    assert isinstance(port, MessagePort)
    result = await send_image(rig, port, route=route)
    assert result.status == "returned"
    assert len(port.calls) == 1
    request = port.calls[0]
    assert request.action == ("group_message" if group else "private_message")
    assert request.route.target_id == (group or USER)
    assert request.route.source.account.account_id == SELF
    assert request.privacy.scope_key == route["scope"]
    assert request.privacy.actor_key == route["actor"]
    assert len(request.content) == 1 and request.content[0].kind == "image"
    assert request.content[0].data.startswith(b"\x89PNG")
    rows = await runtime.rows("qq_operations")
    assert len(rows) == 1 and rows[0]["kind"] == "emote_message"
    assert rows[0]["status"] == "accepted"
    assert rows[0]["id"] == request.operation_id
    assert "base64" not in str(rows) and "happy.png" not in str(rows)
    assert runtime.adapter.calls == []  # No fallback to the original non-image driver.


@pytest.mark.parametrize("kind", ["unsupported", "unknown", "no_image_type"])
async def test_image_capability_refusal_never_enters_driver_or_another_channel(rig, kind):
    runtime, _, _, _ = rig
    port = ImageCapturePort()
    if kind == "no_image_type":
        port.types = ("text",)
    else:
        port.support = kind
    result = await send_image(rig, port)
    assert result.status == "unsupported"
    assert port.entered == 0 and port.calls == [] and runtime.adapter.calls == []
    rows = await runtime.rows("qq_operations")
    assert len(rows) == 1 and rows[0]["status"] == "unsupported"


async def test_wrong_account_binding_cannot_send_an_authorized_image(rig):
    _, route, _, _ = rig
    port = ImageCapturePort()
    port.binding = port.binding.model_copy(
        update={"account": AccountIdentity(namespace="qq.uin", account_id="88888")}
    )
    assert (await send_image(rig, port)).status in {"denied", "failed", "unsupported"}
    assert port.entered == 0 and port.calls == []
    with pytest.raises(ValueError):
        operation_from_qq(
            ImageCapturePort().binding,
            route,
            "private_message",
            "23456",
            {"image": clean_image()},
            "wrong-target",
        )


@pytest.mark.parametrize("resource", ["https://gchat.qpic.cn/test.png", "/tmp/private.png"])
def test_image_operation_does_not_turn_paths_or_urls_into_send_capabilities(resource):
    from test_qq_social import Runtime

    route = Runtime(None).route()
    with pytest.raises((ValueError, TypeError, AttributeError)):
        operation_from_qq(
            ImageCapturePort().binding,
            route,
            "private_message",
            USER,
            {"image": resource},
            "not-an-authorized-image",
        )


@pytest.mark.parametrize(
    "withdrawal", ["manifest", "config", "file", "permission", "halt", "source"]
)
async def test_final_image_guard_rechecks_resources_permissions_halt_and_source(rig, withdrawal):
    runtime, route, _, manifest = rig
    port = ImageCapturePort()

    async def withdraw():
        if withdrawal == "manifest":
            manifest.write_text('{"version":1,"items":[]}')
        elif withdrawal == "config":
            runtime.chat.settings.vision.emote_root = ""
        elif withdrawal == "file":
            (manifest.parent / "happy.png").write_bytes(b"damaged-after-selection")
        elif withdrawal == "permission":
            runtime.chat.settings.vision.emote_send_enabled = False
        elif withdrawal == "halt":
            await runtime.chat.activity.halt()
        else:
            memories = await runtime.chat.memory.list(route["actor"], route["scope"])
            memory = next(row for row in memories if row["source_event"] == route["event_id"])
            assert await runtime.chat.memory.revoke_source(
                route["actor"], route["scope"], memory["id"]
            )

    port.before_guard = withdraw
    assert (await send_image(rig, port)).status in {"denied", "unknown"}
    assert port.entered == 1 and port.calls == [] and runtime.adapter.calls == []
    row = (await runtime.rows("qq_operations"))[0]
    # Source invalidation may conservatively mark an already claimed operation
    # unknown, even though this capture driver has not performed a native write.
    assert row["status"] in {"cancelled", "denied", "unknown"}


@pytest.mark.parametrize("mode", ["timeout", "unknown", "malformed"])
async def test_image_uncertain_receipts_are_terminal_and_do_not_switch_channels(rig, mode):
    runtime, _, _, _ = rig
    port = ImageCapturePort()
    if mode == "timeout":
        port.failure = TimeoutError("private-path-and-api-secret-must-not-be-logged")
    elif mode == "unknown":
        port.result = OperationResult(status="unknown", dispatch="attempted")
    else:
        port.result = None
    assert (await send_image(rig, port)).status == "unknown"
    assert (await send_image(rig, port)).reason == "duplicate_no_replay"
    assert len(port.calls) == 1 and runtime.adapter.calls == []
    rows = await runtime.rows("qq_operations")
    assert rows[0]["status"] == "unknown"
    assert "api-secret" not in str(rows)
    old = runtime.chat
    vision, tools = old.settings.vision, old.settings.tools
    await old.close()
    new = await runtime.start()
    new.settings.vision, new.settings.tools = vision, tools
    assert (await send_image(rig, port)).reason == "duplicate_no_replay"
    assert len(port.calls) == 1 and runtime.adapter.calls == []


@pytest.mark.parametrize("receipt", ["accepted", "sent", "verified", "failed"])
async def test_image_driver_receipt_is_not_replaced_with_unconditional_acceptance(rig, receipt):
    runtime, _, _, _ = rig
    port = ImageCapturePort()
    port.result = OperationResult(
        status=receipt,
        dispatch="attempted",
        evidence={
            "accepted": "api_acknowledged",
            "sent": "object_created",
            "verified": "state_checked",
        }.get(receipt, "none"),
        external_id="capture-object-1" if receipt == "sent" else None,
    )
    result = await send_image(rig, port)
    assert result.status == ("failed" if receipt == "failed" else "returned")
    assert len(port.calls) == 1
    rows = await runtime.rows("qq_operations")
    assert rows[0]["status"] == receipt


async def test_image_budget_and_same_event_concurrency_do_not_bypass_shared_ledger(rig):
    runtime, _, _, _ = rig
    port = ImageCapturePort()
    results = await asyncio.gather(*(send_image(rig, port) for _ in range(4)))
    assert sum(result.status == "returned" for result in results) == 1
    assert len(port.calls) == 1 and len(await runtime.rows("qq_operations")) == 1
    another, _ = await runtime.seed("另一次对话")
    runtime.chat.settings.tools.daily_limit = 0
    denied = await send_image(rig, port, route=another)
    assert denied.status == "denied"
    assert len(port.calls) == 1
