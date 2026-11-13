"""Trusted AstrBot ingress for the existing personal-QQ connection.

Host objects and native payloads stay here; business services keep their original
keys and T1-A contracts. Validation is not an identity mapping or a permission
grant. Only the configured host can supply an event/client, never model output.
"""

import asyncio
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime

from astrbot.api.event import AstrMessageEvent
from astrbot.api.message_components import At
from astrbot.core.platform import MessageType

from .communication import (
    AccountIdentity,
    AdapterError,
    IncomingEvent,
    MessagePort,
    OperationResult,
    TransportSource,
)
from .qq import QQInbound
from .qq_adapter import QQAdapter
from .qq_policy import valid_qq_id
from .qq_port import legacy_scope


def _token(value, limit=1000):
    # Raw OneBot numeric IDs are allowed; bool/float/None are never IDs.
    if type(value) is int:
        value = str(value)
    if (
        not isinstance(value, str)
        or not value
        or len(value) > limit
        or any(ord(char) < 32 for char in value)
    ):
        raise ValueError("Unverified host identifier")
    return value


def _uin(value):
    value = _token(value, 20)
    if not valid_qq_id(value):
        raise ValueError("An exact personal QQ UIN is required")
    return value


@dataclass(frozen=True)
class ReplyContext:
    actor: str
    scope: str
    event_id: str
    provider_origin: str
    personal_qq: bool


@dataclass(frozen=True)
class QQIngress:
    legacy: QQInbound
    message: IncomingEvent
    provider_origin: str


class BoundImagePort:
    """Current-event route guard over the same registered port, not another sender."""

    def __init__(self, bridge, event, port, incoming):
        self.bridge, self.event, self.port = bridge, event, port
        self.binding = TransportSource.model_validate(port.binding)
        self.original = incoming.model_dump()
        self.privacy = legacy_scope(self.original, self.binding)

    def capability_set(self):
        return self.port.capability_set()

    def _live(self):
        current = self.bridge.qq_inbound(self.event)
        return (
            self.port.binding == self.binding
            and current is not None
            and current.kind == "message"
            and all(
                getattr(current, key) == self.original[key]
                for key in (
                    "platform_id",
                    "self_id",
                    "user_id",
                    "group_id",
                    "actor",
                    "scope",
                    "event_id",
                )
            )
        )

    async def send(self, operation, *, before_dispatch):
        scene = self.privacy.conversation
        if (
            operation.route.source != self.binding
            or operation.privacy != self.privacy
            or operation.route.conversation != scene
            or operation.route.target_id != scene.conversation_id
            or operation.action != ("group_message" if scene.kind == "group" else "private_message")
            or len(operation.content) != 1
            or operation.content[0].kind != "image"
        ):
            return OperationResult(
                status="denied",
                dispatch="not_dispatched",
                error=AdapterError(code="target_mismatch"),
            )

        async def guarded():
            return (
                self._live()
                and callable(before_dispatch)
                and await before_dispatch() is True
                and self._live()
            )

        if not self._live():
            return OperationResult(
                status="denied", dispatch="not_dispatched", error=AdapterError(code="stale_route")
            )
        return await self.port.send(operation, before_dispatch=guarded)


class TrustedMessageBridge:
    """One synchronous normalization entry; no queue, listener or identity cache."""

    @staticmethod
    def is_personal_qq(event):
        if not isinstance(event, AstrMessageEvent):
            return False
        try:
            return event.get_platform_name() == "aiocqhttp"
        except (AttributeError, TypeError, ValueError):
            return False

    @staticmethod
    def is_command(event):
        text = event.get_message_str()
        if not isinstance(text, str):
            return False
        text = text.lstrip("/").strip()
        return bool(text and text.split(maxsplit=1)[0] in {"念晴", "nianqing"})

    @staticmethod
    def _host_keys(event, *, personal_qq):
        if not isinstance(event, AstrMessageEvent):
            raise ValueError("A trusted AstrBot event is required")
        platform = _token(event.get_platform_name(), 200)
        instance = _token(event.get_platform_id(), 200)
        convert = _uin if personal_qq else _token
        bot, sender = convert(event.get_self_id()), convert(event.get_sender_id())
        if bot == sender:
            raise ValueError("Ignore account echo")
        group = event.get_group_id()
        group = None if group in (None, "") else convert(group)
        message_id = _token(event.message_obj.message_id)
        session = event.session
        if session.platform_id != instance or session.platform_name != instance:
            raise ValueError("Host instance and session disagree")
        message_type = event.get_message_type()
        if personal_qq and event.message_obj.type not in (
            MessageType.FRIEND_MESSAGE,
            MessageType.GROUP_MESSAGE,
        ):
            raise ValueError("Unsupported native host scene")
        if message_type not in (MessageType.FRIEND_MESSAGE, MessageType.GROUP_MESSAGE):
            raise ValueError("Unsupported host message scene")
        if session.message_type != message_type:
            raise ValueError("Host message and session scene disagree")
        if bool(group) != (message_type == MessageType.GROUP_MESSAGE):
            raise ValueError("Host group and scene disagree")
        if personal_qq:
            expected = group or sender
            if group and event.get_extra("_session_isolated", False) is True:
                expected = f"{sender}_{group}"
            if session.session_id != expected:
                raise ValueError("Unverified QQ session target")
            if event.message_obj.session_id != (group or sender):
                raise ValueError("Native QQ scene and target disagree")
        origin = _token(event.unified_msg_origin, 3000)
        scope = json.dumps([instance, bot, origin], ensure_ascii=False)
        actor = json.dumps([platform, bot, sender], ensure_ascii=False)
        return instance, bot, sender, group, message_id, origin, actor, scope

    def qq_event(self, event, text=None):
        """Reject ambiguous native identities; never fall back from bad QQ to generic."""
        if not self.is_personal_qq(event):
            return None
        try:
            instance, bot, user, group, native_id, origin, actor, scope = self._host_keys(
                event, personal_qq=True
            )
            raw = getattr(event.message_obj, "raw_message", None)
            kind, flag, subtype = "message", "", ""
            event_id = json.dumps([scope, native_id])
            if raw is not None:
                if not isinstance(raw, dict):
                    raise ValueError("Unsupported native payload")
                if _uin(raw.get("self_id")) != bot or _uin(raw.get("user_id")) != user:
                    raise ValueError("Native account or sender disagrees")
                post_type = raw.get("post_type")
                if post_type not in {"message", "notice", "request"}:
                    raise ValueError("Unsupported native event")
                raw_group = raw.get("group_id")
                raw_group = None if raw_group in (None, "") else _uin(raw_group)
                # A private temporary message can carry a group as context. The
                # SDK deliberately leaves its actual scene private; never promote it.
                temporary = post_type == "message" and raw.get("message_type") == "private"
                if raw_group != group and not (temporary and group is None):
                    raise ValueError("Native group and scene disagree")
                if "sender" in raw:
                    sender = raw["sender"]
                    if not isinstance(sender, dict) or _uin(sender.get("user_id")) != user:
                        raise ValueError("Native sender disagrees")
                if post_type == "message":
                    expected_type = "group" if group else "private"
                    if raw.get("message_type") != expected_type or "sender" not in raw:
                        raise ValueError("Unsupported message scene or missing sender")
                    if _token(raw.get("message_id")) != native_id:
                        raise ValueError("Native message ID disagrees")
                elif post_type == "request":
                    if raw.get("request_type") != "friend" or group is not None:
                        raise ValueError("Unsupported request")
                    kind, flag = "friend_request", _token(raw.get("flag"), 2000)
                    event_id = json.dumps(["qq-request", instance, bot, flag])
                else:
                    if (
                        raw.get("notice_type") != "notify"
                        or raw.get("sub_type") != "poke"
                        or _uin(raw.get("target_id")) != bot
                    ):
                        raise ValueError("Unsupported notice or target")
                    if not raw.get("time") and not raw.get("seq"):
                        raise ValueError("No stable notice discriminator")
                    for key in ("time", "seq"):
                        if raw.get(key) is not None:
                            _token(raw[key])
                    kind = "poke"
                    # Preserve the exact old fingerprint, including raw int/str.
                    key = {
                        name: raw.get(name)
                        for name in ("time", "seq", "user_id", "target_id", "group_id")
                    }
                    fingerprint = hashlib.sha256(
                        json.dumps(key, sort_keys=True).encode()
                    ).hexdigest()
                    event_id = json.dumps(["qq-poke", instance, bot, fingerprint])
                subtype = raw.get("sub_type", "")
            content = (
                raw.get("comment", "")
                if kind == "friend_request"
                else event.get_message_str()
                if text is None
                else text
            )
            legacy = QQInbound(
                platform_id=instance,
                self_id=bot,
                user_id=user,
                group_id=group,
                message_id=native_id,
                kind=kind,
                text=content,
                at_self=any(
                    isinstance(part, At) and str(part.qq) == bot for part in event.get_messages()
                ),
                request_flag=flag,
                sub_type=subtype,
                actor=actor,
                scope=scope,
                event_id=event_id,
            )
            source = TransportSource(
                driver_id="astrbot.onebot11",
                instance_id=instance,
                account=AccountIdentity(namespace="qq.uin", account_id=bot),
            )
            return QQIngress(
                legacy=legacy,
                message=legacy.communication_event(source, received_at=datetime.now(UTC)),
                provider_origin=origin,
            )
        except (ValueError, TypeError, AttributeError, KeyError):
            # Only fixed refusal; no payload, private path or credential in logs.
            return None

    def qq_inbound(self, event, text=None):
        converted = self.qq_event(event, text)
        return converted.legacy if converted is not None else None

    def bind_qq_port(self, event, port):
        incoming = self.qq_inbound(event)
        if incoming is None or incoming.kind != "message" or not isinstance(port, MessagePort):
            return None
        try:
            return BoundImagePort(self, event, port, incoming)
        except (ValueError, TypeError, AttributeError, KeyError):
            return None

    def reply_context(self, event):
        if self.is_personal_qq(event):
            converted = self.qq_event(event)
            if converted is None or converted.legacy.kind != "message":
                return None
            row = converted.legacy
            return ReplyContext(row.actor, row.scope, row.event_id, converted.provider_origin, True)
        # Preserve existing explicit host commands on other platforms without
        # interpreting their IDs as personal QQ UINs or binding a QQ transport.
        try:
            _, _, _, _, message_id, origin, actor, scope = self._host_keys(event, personal_qq=False)
            return ReplyContext(actor, scope, json.dumps([scope, message_id]), origin, False)
        except (ValueError, TypeError, AttributeError, KeyError):
            return None

    def event_adapter(self, event, context, *, extensions):
        incoming = self.qq_inbound(event)
        if incoming is None:
            return None
        bot = getattr(event, "bot", None)
        if bot is None:
            platform = context.get_platform_inst(incoming.platform_id)
            if (
                platform is None
                or platform.meta().name != "aiocqhttp"
                or platform.meta().id != incoming.platform_id
            ):
                return None
            bot = getattr(platform, "bot", None)
        if bot is None or not callable(getattr(bot, "call_action", None)):
            return None
        return QQAdapter(incoming.platform_id, incoming.self_id, bot, extensions=set(extensions))

    async def platform_adapters(self, context, *, extensions, logger):
        """Read-only discovery of existing host clients, not a login connection."""
        for platform in context.platform_manager.get_insts():
            if platform.meta().name != "aiocqhttp" or not getattr(platform, "bot", None):
                continue
            try:
                instance = _token(platform.meta().id, 200)
                async with asyncio.timeout(2):
                    info = await platform.bot.call_action("get_login_info")
                if not isinstance(info, dict):
                    raise ValueError("No configured QQ account identity")
                bot = _uin(info.get("user_id"))
                yield QQAdapter(instance, bot, platform.bot, extensions=set(extensions))
            except Exception:
                logger.warning("NianQing QQ transport identity is not currently available.")
