"""Pure, deny-by-default authorization for QQ side effects.

The caller supplies trusted database projections, never a model-produced permission
decision. This module stores no second relationship state and performs no I/O.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator

QQId = Annotated[str, Field(min_length=1, max_length=20, pattern=r"^[1-9][0-9]*$")]


class ContactPolicy(BaseModel):
    """An independent contact/group preference; None inherits the global value."""

    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    daily_limit: int | None = Field(default=None, ge=0, le=100)
    unanswered_limit: int | None = Field(default=None, ge=1, le=10)
    dnd: bool = False
    blocked: bool = False
    start_hour: int | None = Field(default=None, ge=0, le=23)
    end_hour: int | None = Field(default=None, ge=0, le=23)


class PolicyState(BaseModel):
    """Trusted current state, including reservations rather than successful sends only.

    The owner of persistent contacts explicitly clears a refusal after an appropriate
    interaction or operator configuration change. An arbitrary newer timestamp does
    not by itself undo a refusal.
    """

    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    halted: bool = False
    private_today: int = Field(default=0, ge=0)
    group_today: int = Field(default=0, ge=0)
    poke_today: int = Field(default=0, ge=0)
    operation_today: int = Field(default=0, ge=0)
    unanswered: int = Field(default=0, ge=0)
    is_friend: bool = False
    known: bool = False
    declined: bool = False
    dnd: bool = False
    blocked: bool = False
    privacy_allowed: bool = True
    last_interaction_at: datetime | None = None
    declined_at: datetime | None = None

    @field_validator("last_interaction_at", "declined_at")
    @classmethod
    def aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("Interaction timestamps must have an explicit timezone")
        return value


class PolicyDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    allowed: bool
    reason: str


ALIASES = {
    "private_message": "private",
    "send_private_msg": "private",
    "group_message": "group",
    "send_group_msg": "group",
    "send_poke": "poke",
    "add_friend": "friend_request",
    "set_friend_add_request_accept": "accept_friend",
    "set_friend_add_request_reject": "reject_friend",
    "set_group_leave": "leave_group",
    "set_self_longnick": "signature",
    "qzone_feeds": "qzone_read",
    "qzone_publish": "qzone_post",
}

SWITCHES = {
    "private": "allow_private",
    "group": "allow_group",
    "poke": "allow_poke",
    "friend_request": "allow_friend_requests",
    "accept_friend": "allow_accept_friend",
    "reject_friend": "allow_reject_friend",
    "delete_friend": "allow_delete_friend",
    "leave_group": "allow_leave_group",
    "signature": "allow_signature",
    "qzone_read": "allow_qzone_read",
    "qzone_like": "allow_qzone_like",
    "qzone_comment": "allow_qzone_comment",
    "qzone_post": "allow_qzone_post",
}
CONTACT_ACTIONS = {"private", "group", "poke", "friend_request", "qzone_like", "qzone_comment"}
MUTATIONS = {
    "friend_request",
    "accept_friend",
    "reject_friend",
    "delete_friend",
    "leave_group",
    "signature",
    "qzone_like",
    "qzone_comment",
    "qzone_post",
}


def valid_qq_id(value: object) -> bool:
    return (
        isinstance(value, str)
        and 1 <= len(value) <= 20
        and value.isascii()
        and value.isdecimal()
        and value[0] != "0"
    )


class QQPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    enabled: bool = False
    allow_private: bool = False
    allow_group: bool = False
    allow_poke: bool = False
    allow_stranger_private: bool = False
    allow_friend_requests: bool = False
    allow_accept_friend: bool = False
    allow_reject_friend: bool = False
    allow_delete_friend: bool = False
    allow_leave_group: bool = False
    allow_signature: bool = False
    allow_qzone_read: bool = False
    allow_qzone_like: bool = False
    allow_qzone_comment: bool = False
    allow_qzone_post: bool = False
    poke_response: Literal["auto", "poke", "text", "both", "none"] = "auto"
    start_hour: int = Field(default=9, ge=0, le=23)
    end_hour: int = Field(default=22, ge=0, le=23)
    private_daily_limit: int = Field(default=1, ge=0, le=100)
    group_daily_limit: int = Field(default=3, ge=0, le=100)
    poke_daily_limit: int = Field(default=1, ge=0, le=100)
    operation_daily_limit: int = Field(default=3, ge=0, le=100)
    unanswered_limit: int = Field(default=2, ge=1, le=10)
    protected_friends: list[QQId] = Field(default_factory=list)
    protected_groups: list[QQId] = Field(default_factory=list)
    allowed_users: list[QQId] = Field(default_factory=list)
    allowed_groups: list[QQId] = Field(default_factory=list)
    per_contact: dict[QQId, ContactPolicy] = Field(default_factory=dict)
    per_group: dict[QQId, ContactPolicy] = Field(default_factory=dict)
    qq_extensions: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(
        default_factory=list, max_length=40
    )

    @staticmethod
    def _decision(reason: str) -> PolicyDecision:
        return PolicyDecision(allowed=False, reason=reason)

    def evaluate(
        self,
        action: str,
        target_id: str,
        *,
        group_id: str | None = None,
        now: datetime,
        timezone: str,
        state: PolicyState | dict | None = None,
        evidence_valid: bool = False,
        explicit_request: bool = False,
    ) -> PolicyDecision:
        """Authorize a proposed action immediately before a durable reservation.

        ``explicit_request`` means an actual incoming interaction, never a model's
        claim. It only exempts proactive send frequency and the contact window.
        Equal start/end hours explicitly mean a full-day contact window. Protected
        deletion/exit checks have no cooling-off or per-action approval requirement.
        """
        if not isinstance(action, str):
            return self._decision("unknown_action")
        if not isinstance(explicit_request, bool):
            return self._decision("invalid_request_flag")
        action = ALIASES.get(action, action)
        if action not in SWITCHES:
            return self._decision("unknown_action")
        if not valid_qq_id(target_id) or (group_id is not None and not valid_qq_id(group_id)):
            return self._decision("invalid_target_id")
        if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
            return self._decision("invalid_time")
        try:
            local = now.astimezone(ZoneInfo(timezone))
        except (ZoneInfoNotFoundError, ValueError, TypeError):
            return self._decision("invalid_timezone")
        try:
            current = (
                state
                if isinstance(state, PolicyState)
                else PolicyState.model_validate({} if state is None else state)
            )
        except ValueError:
            return self._decision("invalid_policy_state")
        if current.halted:
            return self._decision("halted")
        if not self.enabled:
            return self._decision("social_disabled")
        if not getattr(self, SWITCHES[action]):
            return self._decision("action_disabled")
        if not current.privacy_allowed:
            return self._decision("privacy_denied")

        effective_group = group_id or (target_id if action in {"group", "leave_group"} else None)
        group_action = action in {"group", "leave_group"} or (
            action == "poke" and effective_group is not None
        )
        if group_action and self.allowed_groups and effective_group not in self.allowed_groups:
            return self._decision("group_not_allowed")
        if not group_action and self.allowed_users and target_id not in self.allowed_users:
            return self._decision("contact_not_allowed")
        preference = (
            self.per_group.get(effective_group, ContactPolicy())
            if group_action
            else self.per_contact.get(target_id, ContactPolicy())
        )
        if action == "delete_friend":
            if target_id in self.protected_friends:
                return self._decision("protected_friend")
            if evidence_valid is not True:
                return self._decision("evidence_required")
        elif action == "leave_group":
            if effective_group in self.protected_groups:
                return self._decision("protected_group")
            if evidence_valid is not True:
                return self._decision("evidence_required")

        if action in CONTACT_ACTIONS:
            if current.blocked or preference.blocked:
                return self._decision("contact_blocked")
            if current.declined:
                return self._decision("contact_declined")
            if current.dnd or preference.dnd:
                return self._decision("do_not_disturb")
            if not explicit_request:
                start = self.start_hour if preference.start_hour is None else preference.start_hour
                end = self.end_hour if preference.end_hour is None else preference.end_hour
                hour = local.hour
                within = start == end or (
                    start <= hour < end if start < end else hour >= start or hour < end
                )
                if not within:
                    return self._decision("outside_contact_window")
        if action == "private":
            if not current.known:
                return self._decision("unknown_contact")
            if not current.is_friend and not self.allow_stranger_private:
                return self._decision("stranger_private_disabled")
            if not explicit_request:
                unanswered_limit = preference.unanswered_limit or self.unanswered_limit
                if current.unanswered >= unanswered_limit:
                    return self._decision("unanswered_limit")
                limit = (
                    self.private_daily_limit
                    if preference.daily_limit is None
                    else preference.daily_limit
                )
                if current.private_today >= limit:
                    return self._decision("private_daily_limit")
        elif action == "group" and not explicit_request:
            limit = (
                self.group_daily_limit if preference.daily_limit is None else preference.daily_limit
            )
            if current.group_today >= limit:
                return self._decision("group_daily_limit")
        elif action == "poke" and not explicit_request:
            if not current.known:
                return self._decision("unknown_contact")
            if current.poke_today >= self.poke_daily_limit:
                return self._decision("poke_daily_limit")
        if action == "friend_request":
            if not current.known or evidence_valid is not True:
                return self._decision("evidence_required")
            if current.is_friend:
                return self._decision("already_friend")
        if action in MUTATIONS and current.operation_today >= self.operation_daily_limit:
            return self._decision("operation_daily_limit")
        return PolicyDecision(allowed=True, reason="allowed")
