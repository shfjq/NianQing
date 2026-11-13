"""T1-A compatibility boundary; reuse the old client and the single QQ ledger.

No account discovery/mapping, raw event parsing, codecs, retries or persistence.
"""

import asyncio
import json
from datetime import datetime

from .communication import (
    AccountIdentity,
    AdapterError,
    Capability,
    ConversationIdentity,
    IncomingEvent,
    MessagePart,
    MessagePort,
    OperationOptions,
    OperationResult,
    OutgoingOperation,
    PersonIdentity,
    PrivacyScope,
    TransportRoute,
    TransportSource,
)
from .qq_adapter import QQAdapter, QQResult


def legacy_scope(route, binding):
    """Describe existing keys without replacing or granting access to them."""
    account = binding.account
    if (
        account.namespace != "qq.uin"
        or route["platform_id"] != binding.instance_id
        or route["self_id"] != account.account_id
    ):
        raise ValueError("Unverified legacy account binding")
    owner = PersonIdentity(account=account, subject_id=route["user_id"])
    if json.loads(route["actor"]) != ["aiocqhttp", route["self_id"], route["user_id"]]:
        raise ValueError("Legacy actor does not match its route")
    public = route["scope"].startswith("@qq-public:")
    if public:
        if (
            json.loads(route["scope"][11:]) != [binding.instance_id, account.account_id]
            or route["user_id"] != account.account_id
            or route.get("group_id")
        ):
            raise ValueError("Invalid public account scope")
    else:
        scope = json.loads(route["scope"])
        if (
            not isinstance(scope, list)
            or len(scope) != 3
            or scope[:2] != [binding.instance_id, account.account_id]
        ):
            raise ValueError("Invalid legacy scene binding")
    scene = ConversationIdentity(
        account=account,
        kind="public" if public else "group" if route.get("group_id") else "private",
        conversation_id=route.get("group_id") or route["user_id"],
    )
    return PrivacyScope(
        owner=owner, conversation=scene, actor_key=route["actor"], scope_key=route["scope"]
    )


def incoming_from_qq(event, binding, *, received_at: datetime):
    """T1-A conversion reused by the trusted host_bridge ingress; no native parsing."""
    row = event.model_dump()
    privacy = legacy_scope(row, binding)
    return IncomingEvent(
        source=binding,
        sender=privacy.owner,
        conversation=privacy.conversation,
        privacy=privacy,
        event_id=event.event_id,
        native_id=event.message_id,
        kind=event.kind,
        content=((MessagePart(kind="text", text=event.text),) if event.text else ())
        + (
            (MessagePart(kind="mention", reference=binding.account.account_id),)
            if event.at_self
            else ()
        ),
        received_at=received_at,
        request_handle=event.request_flag or None,
    )


def operation_from_qq(binding, row, action, target_id, options, operation_id):
    privacy = legacy_scope(row, binding)
    target_id = target_id or binding.account.account_id
    expected = row.get("group_id") if action in {"group_message", "leave_group"} else row["user_id"]
    if target_id != expected:
        raise ValueError("Operation target does not match the existing ledger route")
    kind = (
        "group"
        if action in {"group_message", "leave_group"}
        else "public"
        if action.startswith("qzone_") or action == "signature"
        else "temporary"
        if action == "private_message" and row.get("group_id")
        else "private"
    )
    scene = ConversationIdentity(account=binding.account, kind=kind, conversation_id=target_id)
    parts = []
    if options.get("at_id"):
        parts.append(MessagePart(kind="mention", reference=options["at_id"]))
    if options.get("text"):
        parts.append(MessagePart(kind="text", text=options["text"]))
    if options.get("record_path"):
        parts.append(
            MessagePart(
                kind="audio",
                reference=options["record_path"],
                media_type="audio/wav",
                sha256=options.get("record_sha256", ""),
            )
        )
    if options.get("image") is not None:
        from .images import SafeImage, _decode

        image = SafeImage.model_validate(options["image"])
        parts.append(
            MessagePart(
                kind="image",
                reference="sha256:" + image.sha256,
                media_type=image.media_type,
                data=_decode(image.data_url, 5 * 1024 * 1024),
            )
        )
    fields = OperationOptions.model_fields
    return OutgoingOperation(
        operation_id=operation_id,
        action=action,
        route=TransportRoute(source=binding, conversation=scene, target_id=target_id),
        privacy=privacy,
        content=tuple(parts),
        options=OperationOptions(**{k: v for k, v in options.items() if k in fields}),
    )


_ERRORS = {
    "capability_unavailable": "unsupported",
    "platform_api_unavailable": "unsupported",
    "dispatch_permission_withdrawn": "permission_denied",
    "invalid_parameters": "invalid_payload",
    "unverified_group_member": "identity_unverified",
    "platform_rejected": "remote_rejected",
    "transport_timeout": "timeout",
    "transport_error": "unknown_after_dispatch",
}


def from_legacy_result(result, *, attempted=False):
    return OperationResult(
        status=result.status,
        dispatch="attempted"
        if attempted
        else "unknown"
        if result.status == "unknown"
        else "not_dispatched",
        evidence={
            "sent": "object_created",
            "verified": "state_checked",
            "accepted": "api_acknowledged",
        }.get(result.status, "none"),
        external_id=result.external_id,
        error=AdapterError(code=_ERRORS.get(result.error, "invalid_response"))
        if result.error
        else None,
        legacy_error=result.error,
        data=result.data,
    )


def to_legacy_result(result):
    return QQResult(
        status="cancelled" if result.status in {"not_executed", "denied"} else result.status,
        external_id=result.external_id,
        error=result.legacy_error or (result.error.code if result.error else None),
        data=result.data,
    )


class QQPortView:
    """Read-only legacy account/query surface over a registered trusted port."""

    def __init__(self, port: MessagePort):
        self.port = port
        self.binding = TransportSource.model_validate(port.binding)
        if self.binding.account.namespace != "qq.uin":
            raise ValueError("Official openid cannot be registered as a legacy QQ UIN")
        self.platform_id = self.binding.instance_id
        self.self_id = self.binding.account.account_id

    def capability_set(self):
        return self.port.capability_set()

    def capabilities(self):
        return {
            c.action: {
                "available": c.support in {"available", "partial"},
                "support": c.support,
                "source": c.source,
                "verification": c.verification,
            }
            for c in self.capability_set()
        }

    async def is_friend(self, user_id):
        method = getattr(self.port, "is_friend", None)
        return await method(user_id) if method is not None else None

    async def is_group_member(self, group_id, user_id):
        method = getattr(self.port, "is_group_member", None)
        return await method(group_id, user_id) if method is not None else None

    async def send(self, operation, *, before_dispatch):
        return await self.port.send(operation, before_dispatch=before_dispatch)


class OneBotPort:
    """Only a facade: native parameters and Record conversion stay in QQAdapter."""

    def __init__(self, adapter: QQAdapter):
        self.adapter = adapter
        self._client = adapter.bot  # Existing connection; a voice operation cannot rebind it.
        self.binding = TransportSource(
            driver_id="astrbot.onebot11",
            instance_id=adapter.platform_id,
            account=AccountIdentity(namespace="qq.uin", account_id=adapter.self_id),
        )
        self.platform_id, self.self_id = adapter.platform_id, adapter.self_id

    def capabilities(self):
        return self.adapter.capabilities()  # Preserve the existing management response.

    def capability_set(self):
        return tuple(
            Capability(
                action=action,
                support="partial" if values["available"] else "unsupported",
                source="specification" if values["support"] == "standard" else "deployment",
                verification="unverified" if values["support"] == "standard" else "declared",
                message_types=(
                    ("text", "audio", "mention", "image")
                    if action == "group_message"
                    else ("text", "audio", "image")
                    if action == "private_message"
                    else ()
                ),
            )
            for action, values in self.adapter.capabilities().items()
        )

    async def is_friend(self, user_id):
        return await self.adapter.is_friend(user_id)

    async def is_group_member(self, group_id, user_id):
        return await self.adapter.is_group_member(group_id, user_id)

    async def send(self, operation, *, before_dispatch):
        if (
            operation.route.source != self.binding
            or operation.privacy.owner.account != self.binding.account
        ):
            return OperationResult(
                status="denied",
                dispatch="not_dispatched",
                error=AdapterError(code="target_mismatch"),
            )
        if not callable(before_dispatch):
            return OperationResult(
                status="denied",
                dispatch="not_dispatched",
                error=AdapterError(code="permission_denied"),
            )
        if not self.adapter.capabilities()[operation.action]["available"]:
            return OperationResult(
                status="unsupported",
                dispatch="not_dispatched",
                error=AdapterError(code="unsupported"),
                legacy_error="capability_unavailable",
            )
        if operation.action == "qzone_feeds" and await before_dispatch() is not True:
            # A new read operation also needs permission. Keep the old adapter's
            # post-write verification reads unrestricted so results stay truthful.
            return OperationResult(
                status="denied",
                dispatch="not_dispatched",
                error=AdapterError(code="permission_denied"),
            )
        images = [p for p in operation.content if p.kind == "image"]
        if images and any(not p.data for p in images):
            return OperationResult(
                status="unsupported",
                dispatch="not_dispatched",
                error=AdapterError(code="unsupported"),
            )
        try:
            for part in images:
                MessagePart(
                    kind=part.kind,
                    text=part.text,
                    reference=part.reference,
                    media_type=part.media_type,
                    data=part.data,
                )
        except (ValueError, TypeError):
            return OperationResult(
                status="failed", dispatch="not_dispatched", error=AdapterError(code="invalid_media")
            )
        text = "".join(p.text for p in operation.content if p.kind == "text")
        mentions = [p.reference for p in operation.content if p.kind == "mention"]
        audio = [p for p in operation.content if p.kind == "audio"]
        if audio and not audio[0].sha256:
            return OperationResult(
                status="unsupported",
                dispatch="not_dispatched",
                error=AdapterError(code="invalid_media"),
            )
        if (
            len(mentions) > 1
            or len(audio) > 1
            or len(images) > 1
            or (images and (text or mentions or audio))
            or (audio and (text or mentions or audio[0].media_type != "audio/wav"))
        ):
            return OperationResult(
                status="failed", dispatch="not_dispatched", error=AdapterError(code="invalid_media")
            )
        attempted = False

        async def guard():
            nonlocal attempted
            account_route = {
                "platform_id": operation.route.source.instance_id,
                "self_id": operation.route.source.account.account_id,
            }
            if audio and not binding_current(self, account_route):
                return False
            allowed = await before_dispatch()
            if audio and (
                self.binding != operation.route.source or not binding_current(self, account_route)
            ):
                return False
            if allowed is True:
                attempted = True
                return True
            return False

        result = await self.adapter.execute(
            operation.action,
            operation.route.target_id,
            group_id=operation.privacy.conversation.conversation_id
            if operation.privacy.conversation.kind == "group"
            else None,
            text=text,
            at_id=mentions[0] if mentions else None,
            record_path=audio[0].reference if audio else "",
            record_sha256=audio[0].sha256 if audio else "",
            image_data=images[0].data if images else b"",
            before_dispatch=guard,
            **operation.options.model_dump(),
        )
        if (
            (images or audio)
            and attempted
            and result.error in {"invalid_parameters", "platform_api_unavailable"}
        ):
            # An exception from inside the native write is not proof that the
            # media was never submitted. Keep pre-dispatch validation definite.
            result = QQResult(status="unknown", error="transport_unconfirmed")
        return from_legacy_result(result, attempted=attempted or operation.action == "qzone_feeds")


def register_port(adapter):
    if isinstance(adapter, QQAdapter):
        return OneBotPort(adapter)
    if isinstance(adapter, MessagePort):
        return adapter if isinstance(adapter, (OneBotPort, QQPortView)) else QQPortView(adapter)
    return adapter  # Existing trusted legacy test/host injections retain their contract.


def binding_current(adapter, route):
    """Check an existing voice binding; never discover, migrate or authorize it."""
    try:
        if (adapter.platform_id, adapter.self_id) != (route["platform_id"], route["self_id"]):
            return False
        if not isinstance(adapter, MessagePort):
            return True  # Original trusted legacy injections have no namespace mapping.
        binding = TransportSource.model_validate(adapter.binding)
        if (
            binding.instance_id != route["platform_id"]
            or binding.account.namespace != "qq.uin"
            or binding.account.account_id != route["self_id"]
        ):
            return False
        if isinstance(adapter, QQPortView):
            return adapter.port.binding == binding
        if isinstance(adapter, OneBotPort):
            return (
                adapter.adapter.platform_id == binding.instance_id
                and adapter.adapter.self_id == binding.account.account_id
                and adapter.adapter.bot is adapter._client
            )
        return True
    except (ValueError, TypeError, AttributeError, KeyError):
        return False


async def dispatch_qq(adapter, row, action, target_id, options, operation_id, before_dispatch):
    """Called after the original ledger claim. Never a model tool or a new queue."""
    if not isinstance(adapter, MessagePort):
        if options.get("image") is not None:
            return QQResult(status="unsupported", error="message_type_unavailable")
        return await adapter.execute(
            action,
            target_id,
            group_id=row.get("group_id") or None,
            before_dispatch=before_dispatch,
            **options,
        )
    try:
        operation = operation_from_qq(
            adapter.binding, row, action, target_id, options, operation_id
        )
        if not callable(before_dispatch) or await before_dispatch() is not True:
            return QQResult(status="cancelled", error="dispatch_permission_withdrawn")
        capabilities = {c.action: c for c in adapter.capability_set()}
        capability = capabilities.get(action)
        if capability is None or capability.support in {"unsupported", "unknown"}:
            return QQResult(status="unsupported", error="capability_unavailable")
        if action in {"private_message", "group_message"} and any(
            part.kind not in capability.message_types for part in operation.content
        ):
            return QQResult(status="unsupported", error="message_type_unavailable")
    except asyncio.CancelledError:
        raise
    except (ValueError, TypeError, KeyError):
        return QQResult(status="failed", error="invalid_parameters")
    except Exception:
        return QQResult(status="unknown", error="transport_unconfirmed")
    # Entering send may already cause a real side effect. A malformed result or
    # ValueError after that boundary is unknown, not a definite payload failure.
    try:
        result = await adapter.send(operation, before_dispatch=before_dispatch)
        return to_legacy_result(OperationResult.model_validate(result))
    except asyncio.CancelledError:
        raise
    except Exception:
        return QQResult(status="unknown", error="transport_unconfirmed")
