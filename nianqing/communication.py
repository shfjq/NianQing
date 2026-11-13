"""Transport-neutral data contracts. Valid data is never an authorization grant.

Only trusted host code constructs routes and supplies a live dispatch guard.
These types neither map identities nor register tools, queues or connections.
"""

import hashlib
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Namespace = Literal["qq.uin", "qq.bot.openid"]
Action = Literal[
    "private_message",
    "group_message",
    "poke",
    "friend_request",
    "add_friend",
    "delete_friend",
    "leave_group",
    "signature",
    "qzone_feeds",
    "qzone_like",
    "qzone_comment",
    "qzone_reply",
    "qzone_publish",
]
DispatchGuard = Callable[[], Awaitable[bool | None]]


class Contract(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, frozen=True, hide_input_in_errors=True, allow_inf_nan=False
    )


def identifier(value, namespace):
    import re

    if (
        not isinstance(value, str)
        or not value
        or len(value) > 1000
        or any(ord(c) < 32 for c in value)
    ):
        raise ValueError("Invalid endpoint identifier")
    if namespace == "qq.uin" and re.fullmatch(r"[1-9][0-9]{0,19}", value) is None:
        raise ValueError("A personal QQ identity requires an exact UIN")
    return value


class AccountIdentity(Contract):
    namespace: Namespace
    account_id: str
    application_id: str | None = None

    @model_validator(mode="after")
    def namespaced(self):
        identifier(self.account_id, self.namespace)
        if self.namespace == "qq.bot.openid":
            if not self.application_id:
                raise ValueError("Official identities require an application namespace")
            identifier(self.application_id, "qq.bot.openid")
        elif self.application_id is not None:
            raise ValueError("Personal UIN identity cannot carry an application mapping")
        return self


class PersonIdentity(Contract):
    account: AccountIdentity
    subject_id: str
    tenant: str = Field(default="nianqing", min_length=1, max_length=200)

    @model_validator(mode="after")
    def exact_subject(self):
        identifier(self.subject_id, self.account.namespace)
        return self


class ConversationIdentity(Contract):
    account: AccountIdentity
    kind: Literal["private", "group", "temporary", "channel", "public"]
    conversation_id: str
    tenant: str = Field(default="nianqing", min_length=1, max_length=200)

    @model_validator(mode="after")
    def exact_scene(self):
        identifier(self.conversation_id, self.account.namespace)
        return self


class PrivacyScope(Contract):
    owner: PersonIdentity
    conversation: ConversationIdentity
    actor_key: str = Field(min_length=1, max_length=1000)
    scope_key: str = Field(min_length=1, max_length=4000)

    @model_validator(mode="after")
    def same_account(self):
        if (self.owner.account, self.owner.tenant) != (
            self.conversation.account,
            self.conversation.tenant,
        ):
            raise ValueError("Privacy owner and scene belong to different accounts")
        return self


class TransportSource(Contract):
    driver_id: str = Field(min_length=1, max_length=200)
    instance_id: str = Field(min_length=1, max_length=200)
    account: AccountIdentity
    epoch: str = Field(default="legacy", min_length=1, max_length=200)


class TransportRoute(Contract):
    source: TransportSource
    conversation: ConversationIdentity
    target_id: str

    @model_validator(mode="after")
    def exact_target(self):
        identifier(self.target_id, self.source.account.namespace)
        if (
            self.source.account != self.conversation.account
            or self.target_id != self.conversation.conversation_id
        ):
            raise ValueError("Route account or target does not match its scene")
        return self


class MessagePart(Contract):
    kind: Literal["text", "mention", "image", "audio"]
    text: str = Field(default="", max_length=20000)
    reference: str = Field(default="", max_length=4000, repr=False)
    media_type: str = Field(default="", max_length=100)
    # Ephemeral normalized media bytes: never serialized into a queue or log.
    data: bytes = Field(default=b"", max_length=5 * 1024 * 1024, repr=False, exclude=True)
    # Optional metadata for the existing WAV-reference contract. Empty values
    # do not change serialized image/text contracts.
    sha256: str = Field(
        default="", pattern=r"^(?:[a-f0-9]{64})?$", repr=False, exclude_if=lambda value: not value
    )

    @model_validator(mode="after")
    def meaningful(self):
        if self.sha256 and self.kind != "audio":
            raise ValueError("A WAV handoff digest requires an audio part")
        if self.data and (
            self.kind != "image"
            or self.media_type != "image/png"
            or self.reference != "sha256:" + hashlib.sha256(self.data).hexdigest()
            or not self.data.startswith(b"\x89PNG\r\n\x1a\n")
        ):
            raise ValueError("Invalid inline image payload")
        if self.kind == "text":
            valid = bool(self.text) and not self.reference and not self.media_type
        elif self.kind == "mention":
            valid = bool(self.reference) and not self.text and not self.media_type
        else:
            valid = bool(self.reference and self.media_type) and not self.text
        if not valid:
            raise ValueError("Invalid message part")
        return self


class IncomingEvent(Contract):
    source: TransportSource
    sender: PersonIdentity
    conversation: ConversationIdentity
    privacy: PrivacyScope
    event_id: str = Field(min_length=1, max_length=8000)
    native_id: str = Field(min_length=1, max_length=2000)
    kind: Literal["message", "poke", "friend_request"]
    content: tuple[MessagePart, ...] = ()
    received_at: datetime
    occurred_at: datetime | None = None
    request_handle: str | None = Field(default=None, repr=False)

    @field_validator("received_at", "occurred_at")
    @classmethod
    def actual_time(cls, value):
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("Communication timestamps require a timezone")
        return value.astimezone(UTC) if value is not None else None

    @model_validator(mode="after")
    def source_boundary(self):
        if (
            self.sender != self.privacy.owner
            or self.conversation != self.privacy.conversation
            or self.source.account != self.sender.account
        ):
            raise ValueError("Event identity and privacy boundary disagree")
        return self


class OperationOptions(Contract):
    request_flag: str = Field(default="", max_length=2000, repr=False)
    approve: bool | None = None
    item_id: str = Field(default="", max_length=512)
    comment: str = Field(default="", max_length=4000, repr=False)
    comment_id: str = Field(default="", max_length=512)
    comment_user_id: str = Field(default="", max_length=1000)
    visibility: int = 4


class OutgoingOperation(Contract):
    operation_id: str = Field(min_length=1, max_length=8000)
    action: Action
    route: TransportRoute
    privacy: PrivacyScope
    content: tuple[MessagePart, ...] = ()
    options: OperationOptions = Field(default_factory=OperationOptions)

    @model_validator(mode="after")
    def scoped(self):
        if (self.route.conversation.account, self.route.conversation.tenant) != (
            self.privacy.conversation.account,
            self.privacy.conversation.tenant,
        ):
            raise ValueError("Outgoing route and source scope use different accounts")
        # A temporary private reply can originate in an authorized group scene.
        # Crossing scenes still requires the existing live policy guard.
        return self


class Capability(Contract):
    action: Action
    support: Literal["available", "partial", "unknown", "unsupported"]
    source: Literal["specification", "deployment", "driver", "probe", "acceptance_test"]
    verification: Literal["unverified", "declared", "probed", "tested"]
    message_types: tuple[Literal["text", "mention", "image", "audio"], ...] = ()
    checked_at: datetime | None = None

    @field_validator("checked_at")
    @classmethod
    def utc_check(cls, value):
        return IncomingEvent.actual_time(value)


ErrorCode = Literal[
    "unsupported",
    "permission_denied",
    "identity_unverified",
    "target_mismatch",
    "stale_route",
    "invalid_payload",
    "invalid_media",
    "rate_limited",
    "auth_unavailable",
    "transport_unavailable",
    "remote_rejected",
    "timeout",
    "cancelled",
    "invalid_response",
    "unknown_after_dispatch",
]


class AdapterError(Contract):
    code: ErrorCode
    retry_after: float | None = Field(default=None, ge=0)


class OperationResult(Contract):
    status: Literal[
        "not_executed",
        "denied",
        "unsupported",
        "failed",
        "accepted",
        "sent",
        "verified",
        "unknown",
        "cancelled",
    ]
    dispatch: Literal["not_dispatched", "attempted", "unknown"]
    evidence: Literal["none", "api_acknowledged", "object_created", "state_checked"] = "none"
    external_id: str | None = None
    error: AdapterError | None = None
    legacy_error: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]{0,99}$")
    data: dict = Field(default_factory=dict, repr=False)

    @model_validator(mode="after")
    def no_false_delivery(self):
        if self.status in {"sent", "verified", "accepted"} and self.dispatch != "attempted":
            raise ValueError("A successful receipt requires an attempted operation")
        if self.status == "unknown" and self.dispatch == "not_dispatched":
            raise ValueError("An unknown result cannot assert that no dispatch occurred")
        if self.status == "cancelled" and self.dispatch != "not_dispatched":
            raise ValueError("Cancellation after dispatch has an unknown result")
        if self.status == "sent" and (not self.external_id or self.evidence != "object_created"):
            raise ValueError("Sent requires an external object identifier")
        if self.status == "verified" and self.evidence != "state_checked":
            raise ValueError("Verified requires state-check evidence")
        if self.status == "accepted" and self.evidence != "api_acknowledged":
            raise ValueError("Accepted is only an API acknowledgement")
        if self.status in {"not_executed", "denied"} and self.dispatch != "not_dispatched":
            raise ValueError("An attempted operation cannot be reported as unexecuted")
        return self


@runtime_checkable
class MessagePort(Protocol):
    binding: TransportSource

    def capability_set(self) -> tuple[Capability, ...]: ...

    async def send(
        self, operation: OutgoingOperation, *, before_dispatch: DispatchGuard
    ) -> OperationResult:
        """Trusted driver must call guard immediately before each native write.

        No retries/failover. A parsed route is data, not permission to dispatch.
        """
        ...
