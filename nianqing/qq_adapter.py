"""QQ capabilities over AstrBot's existing OneBot client, without a protocol client.

Successful submission is distinct from delivery or reading.  ``accepted`` is only
an API acknowledgement; ``sent`` requires an external message/object identifier.
Extensions are opt-in deployment capabilities, never inferred from a model request.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import math
import re
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class QQResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    status: Literal["sent", "verified", "accepted", "unsupported", "failed", "unknown", "cancelled"]
    external_id: str | None = None
    error: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)

    @property
    def success(self) -> bool:
        return self.status in {"sent", "verified", "accepted"}


class _Rejected(Exception):
    pass


class _Uncertain(Exception):
    pass


class _Withdrawn(Exception):
    pass


_DispatchGuard = Callable[[], Awaitable[bool | None]]
_BEFORE_DISPATCH: ContextVar[_DispatchGuard | None] = ContextVar(
    "nianqing_qq_before_dispatch", default=None
)
_WRITES = {
    "send_private_msg",
    "send_group_msg",
    "set_friend_add_request",
    "delete_friend",
    "set_group_leave",
    "send_poke",
    "friend_poke",
    "group_poke",
    "set_self_longnick",
    "like_qzone",
    "comment_qzone",
    "send_qzone_msg",
}


def qq_id(value: str) -> str:
    """Preserve exact positive decimal IDs; never coerce floats, booleans or names."""
    if not isinstance(value, str) or re.fullmatch(r"[1-9][0-9]{0,19}", value) is None:
        raise ValueError("Invalid QQ identifier")
    return value


_APIS = {
    "private_message": "send_private_msg",
    "group_message": "send_group_msg",
    "friend_request": "set_friend_add_request",
    "delete_friend": "delete_friend",
    "leave_group": "set_group_leave",
    "poke": "send_poke",
    "signature": "set_self_longnick",
    "qzone_feeds": "get_qzone_feeds",
    "qzone_like": "like_qzone",
    "qzone_comment": "comment_qzone",
    "qzone_reply": "comment_qzone",
    "qzone_publish": "send_qzone_msg",
    "add_friend": "",
}
_STANDARD = {"private_message", "group_message", "friend_request", "leave_group"}


class QQAdapter:
    """Use an exact platform/account's official ``bot.call_action`` transport.

    ``extensions`` contains API names explicitly enabled for the deployment.  It
    declares support, not permission to operate: all authorization stays in the
    caller's durable policy/task service.  No connection, scheduler or retry is
    created here.  The adapter deliberately does not accept arbitrary API names.
    """

    def __init__(
        self,
        platform_id: str,
        self_id: str,
        bot: Any,
        *,
        extensions: set[str] | None = None,
        timeout_seconds: float = 15,
    ):
        if not isinstance(platform_id, str) or not platform_id.strip():
            raise ValueError("Missing platform identifier")
        if (
            isinstance(timeout_seconds, bool)
            or not isinstance(timeout_seconds, int | float)
            or not math.isfinite(timeout_seconds)
            or not 0 < timeout_seconds <= 180
        ):
            raise ValueError("Invalid adapter timeout")
        if not callable(getattr(bot, "call_action", None)):
            raise ValueError("An existing official OneBot client is required")
        if extensions is not None and (
            not isinstance(extensions, set) or not all(isinstance(x, str) for x in extensions)
        ):
            raise ValueError("Extension capabilities must be API names")
        self.platform_id = platform_id
        self.self_id = qq_id(self_id)
        self.bot = bot
        self.extensions = frozenset(extensions or ())
        self.timeout_seconds = timeout_seconds

    def capabilities(self) -> dict[str, dict[str, Any]]:
        result = {}
        for action, api in _APIS.items():
            standard = action in _STANDARD
            enabled = standard or api in self.extensions
            if action == "poke":
                enabled = bool({"send_poke", "friend_poke", "group_poke"} & self.extensions)
            result[action] = {
                "support": "standard" if standard else "extension" if api else "unavailable",
                "available": bool(api) and enabled,
                "api": api,
                "notes": (
                    "No confirmed outgoing friend-application API; no emulation."
                    if action == "add_friend"
                    else "Temporary private sessions depend on platform/account permissions."
                    if action == "private_message"
                    else "Acknowledgement does not prove recipient delivery or reading."
                ),
            }
        return result

    async def is_friend(self, user_id: str) -> bool | None:
        """Only an actual, valid friend-list response establishes membership."""
        try:
            target = qq_id(user_id)
            rows = await self._call("get_friend_list")
            if not isinstance(rows, list) or any(
                not isinstance(row, dict)
                or isinstance(row.get("user_id"), bool)
                or not isinstance(row.get("user_id"), str | int)
                or re.fullmatch(r"[1-9][0-9]{0,19}", str(row["user_id"])) is None
                for row in rows
            ):
                return None
            return any(str(row["user_id"]) == target for row in rows)
        except asyncio.CancelledError:
            raise
        except Exception:
            return None

    async def is_group_member(self, group_id: str, user_id: str) -> bool | None:
        """Do not treat an API error or an unrelated member as negative proof."""
        try:
            group, target = qq_id(group_id), qq_id(user_id)
            member = await self._call(
                "get_group_member_info", group_id=group, user_id=target, no_cache=True
            )
            if not isinstance(member, dict):
                return None
            if str(member.get("group_id", "")) != group:
                return None
            if str(member.get("user_id", "")) != target:
                return None
            return True
        except asyncio.CancelledError:
            raise
        except Exception:
            return None

    @staticmethod
    def _unwrap(raw: Any) -> Any:
        # aiocqhttp normally returns only data, but captured/other official clients
        # can return the full OneBot envelope.  Validate both representations.
        if isinstance(raw, dict) and ("status" in raw or "retcode" in raw):
            status, code = raw.get("status", "ok"), raw.get("retcode", 0)
            if status == "failed" or code not in (0, "0", None):
                raise _Rejected
            if status not in ("ok", None):
                raise _Uncertain
            raw = raw.get("data")
        if raw is False:
            raise _Rejected
        if isinstance(raw, str) or raw is True:
            raise _Uncertain
        if isinstance(raw, int | float) and raw != 0:
            raise _Rejected
        if isinstance(raw, dict):
            if raw.get("valid") is False or raw.get("success") is False:
                raise _Rejected
            for key in ("retCode", "code", "result", "errorCode"):
                if key in raw and isinstance(raw[key], int | float | str):
                    if raw[key] not in (0, "0", "", None):
                        raise _Rejected
            if isinstance(raw.get("data"), dict):
                QQAdapter._unwrap(raw["data"])
        return raw

    @staticmethod
    def _acknowledged(raw: Any) -> None:
        if raw is not None and not isinstance(raw, dict) and raw != 0:
            raise _Uncertain

    async def _call(self, api: str, **params):
        async with asyncio.timeout(self.timeout_seconds):
            callback = _BEFORE_DISPATCH.get()
            if api in _WRITES and callback is not None:
                try:
                    allowed = await callback()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    raise _Withdrawn from None
                if allowed is not True and allowed is not None:
                    raise _Withdrawn
            # No other await between the final permission check and the existing
            # client invocation. Result verification deliberately stays readable
            # after a halt, so an already dispatched operation is recorded truly.
            return self._unwrap(await self.bot.call_action(api, **params))

    @staticmethod
    def _text(value: str, maximum: int = 4000) -> str:
        if not isinstance(value, str) or not value.strip() or len(value) > maximum:
            raise ValueError("Invalid text")
        return value

    @staticmethod
    def _item(value: str) -> str:
        if (
            not isinstance(value, str)
            or not value
            or len(value) > 512
            or any(ord(c) < 32 for c in value)
        ):
            raise ValueError("Invalid external object identifier")
        return value

    @staticmethod
    def _external(data: Any, field: str) -> str | None:
        value = data.get(field) if isinstance(data, dict) else None
        if isinstance(value, bool) or not isinstance(value, str | int) or str(value) in ("", "0"):
            return None
        identifier = str(value)
        if len(identifier) > 512 or any(ord(char) < 32 for char in identifier):
            return None
        if field == "message_id" and re.fullmatch(r"-?[1-9][0-9]{0,19}", identifier) is None:
            return None
        return identifier

    async def _confirm_absent(self, api: str, field: str, target: str) -> QQResult:
        try:
            members = await self._call(api)
        except asyncio.CancelledError:
            raise
        except Exception:
            return QQResult(status="unknown", error="verification_unavailable")
        if not isinstance(members, list) or any(
            not isinstance(row, dict)
            or isinstance(row.get(field), bool)
            or not isinstance(row.get(field), str | int)
            or re.fullmatch(r"[1-9][0-9]{0,19}", str(row[field])) is None
            for row in members
        ):
            return QQResult(status="unknown", error="invalid_verification_response")
        if any(str(row[field]) == target for row in members):
            return QQResult(status="unknown", error="operation_not_confirmed")
        return QQResult(status="verified", data={"absent_from_platform_list": True})

    async def execute(
        self,
        action: str,
        target_id: str = "",
        *,
        group_id: str | None = None,
        text: str = "",
        record_path: str = "",
        image_data: bytes = b"",
        at_id: str | None = None,
        request_flag: str = "",
        approve: bool | None = None,
        item_id: str = "",
        comment: str = "",
        comment_id: str = "",
        comment_user_id: str = "",
        visibility: int = 4,
        before_dispatch: _DispatchGuard | None = None,
    ) -> QQResult:
        if not isinstance(action, str):
            return QQResult(status="failed", error="invalid_parameters")
        if action not in _APIS or not self.capabilities()[action]["available"]:
            return QQResult(status="unsupported", error="capability_unavailable")
        token = _BEFORE_DISPATCH.set(before_dispatch)
        try:
            return await self._execute(
                action,
                target_id,
                group_id=group_id,
                text=text,
                record_path=record_path,
                image_data=image_data,
                at_id=at_id,
                request_flag=request_flag,
                approve=approve,
                item_id=item_id,
                comment=comment,
                comment_id=comment_id,
                comment_user_id=comment_user_id,
                visibility=visibility,
            )
        except asyncio.CancelledError:
            raise
        except TimeoutError:
            return QQResult(status="unknown", error="transport_timeout")
        except ValueError:
            return QQResult(status="failed", error="invalid_parameters")
        except _Withdrawn:
            return QQResult(status="cancelled", error="dispatch_permission_withdrawn")
        except _Rejected:
            return QQResult(status="failed", error="platform_rejected")
        except _Uncertain:
            return QQResult(status="unknown", error="invalid_platform_response")
        except Exception as error:
            # Inspect only exception classes, never persist messages which can
            # contain text, transport credentials or response bodies.
            name = type(error).__name__
            if name in {"ApiNotAvailable", "NotImplementedError"}:
                return QQResult(status="unsupported", error="platform_api_unavailable")
            if name == "ActionFailed":
                return QQResult(status="failed", error="platform_rejected")
            return QQResult(status="unknown", error="transport_error")
        finally:
            _BEFORE_DISPATCH.reset(token)

    async def _execute(self, action: str, target_id: str, **options) -> QQResult:
        if options["image_data"] and action not in {"private_message", "group_message"}:
            raise ValueError("Images require a message action")
        if options["record_path"] and action not in {"private_message", "group_message"}:
            raise ValueError("Voice requires a message action")
        group = options["group_id"]
        if group is not None:
            group = qq_id(group)
        at_id = options["at_id"]
        if at_id is not None and action != "group_message":
            raise ValueError("Mentions require a group message")
        if action in {"private_message", "group_message"}:
            target = qq_id(target_id)
            parts = []
            if at_id is not None:
                parts.append({"type": "at", "data": {"qq": qq_id(at_id)}})
            if options["image_data"]:
                from astrbot.api.message_components import Image
                from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
                    AiocqhttpMessageEvent,
                )

                from .images import ImagePolicy, _verify

                data = options["image_data"]
                if (
                    not isinstance(data, bytes)
                    or len(data) > 5 * 1024 * 1024
                    or options["record_path"]
                    or options["text"]
                    or at_id is not None
                ):
                    raise ValueError("Invalid inline image")
                clean = await asyncio.to_thread(
                    _verify, data, ImagePolicy(enabled=True, max_bytes=5 * 1024 * 1024)
                )
                if clean.sha256 != hashlib.sha256(data).hexdigest():
                    raise ValueError("Image must be a normalized PNG")
                parts.append(
                    await AiocqhttpMessageEvent._from_segment_to_dict(
                        Image.fromBase64(base64.b64encode(data).decode("ascii"))
                    )
                )
            elif options["record_path"]:
                from astrbot.api.message_components import Record
                from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
                    AiocqhttpMessageEvent,
                )

                path = options["record_path"]
                if (
                    not isinstance(path, str)
                    or not Path(path).is_absolute()
                    or Path(path).suffix.lower() != ".wav"
                    or options["text"]
                    or at_id is not None
                    or not await asyncio.to_thread(Path(path).is_file)
                ):
                    raise ValueError("Invalid voice file")
                parts.append(
                    await AiocqhttpMessageEvent._from_segment_to_dict(Record.fromFileSystem(path))
                )
            else:
                parts.append({"type": "text", "data": {"text": self._text(options["text"])}})
            payload = {"message": parts}
            if action == "group_message":
                if group is not None and group != target:
                    raise ValueError("Ambiguous group identifier")
                payload["group_id"] = int(target) if options["image_data"] else target
            else:
                payload["user_id"] = int(target) if options["image_data"] else target
                if group is not None:
                    if await self.is_group_member(group, target) is not True:
                        return QQResult(status="failed", error="unverified_group_member")
                    # NapCat's current createContext can fall back to a GROUP
                    # peer if UID lookup fails when both IDs are supplied.  Use
                    # group only as evidence; never pass it to a private send.
                    # Existing temporary sessions may work; no group fallback.
            response = await self._call(_APIS[action], **payload)
            external = self._external(response, "message_id")
            if options["image_data"] and external:
                # Preserve the old image submission receipt. An object ID still
                # proves neither recipient delivery nor that it has been viewed.
                return QQResult(
                    status="accepted",
                    external_id=external,
                )
            return (
                QQResult(status="sent", external_id=external)
                if external
                else QQResult(status="unknown", error="missing_message_id")
            )
        if action == "poke":
            target = qq_id(target_id)
            api = "send_poke"
            if api not in self.extensions:
                api = "group_poke" if group is not None else "friend_poke"
                if api not in self.extensions:
                    return QQResult(status="unsupported", error="capability_unavailable")
            payload = {"user_id": target}
            if group is not None:
                payload["group_id"] = group
            self._acknowledged(await self._call(api, **payload))
            return QQResult(status="accepted")
        if action == "friend_request":
            qq_id(target_id)
            if not isinstance(options["approve"], bool):
                raise ValueError("An explicit request decision is required")
            self._acknowledged(
                await self._call(
                    "set_friend_add_request",
                    flag=self._item(options["request_flag"]),
                    approve=options["approve"],
                    remark="",
                )
            )
            return QQResult(status="accepted")
        if action == "delete_friend":
            target = qq_id(target_id)
            if group is not None or target == self.self_id:
                raise ValueError("Invalid friend deletion target")
            self._acknowledged(
                await self._call(
                    "delete_friend", user_id=target, temp_block=False, temp_both_del=False
                )
            )
            return await self._confirm_absent("get_friend_list", "user_id", target)
        if action == "leave_group":
            target = qq_id(target_id)
            if group is not None and target != group:
                raise ValueError("Ambiguous group identifier")
            self._acknowledged(
                await self._call("set_group_leave", group_id=target, is_dismiss=False)
            )
            return await self._confirm_absent("get_group_list", "group_id", target)
        if action == "signature":
            if group is not None or target_id not in ("", self.self_id):
                raise ValueError("Signature is only for this account")
            self._acknowledged(
                await self._call("set_self_longnick", longNick=self._text(options["text"], 120))
            )
            return QQResult(status="accepted")
        if action == "qzone_feeds":
            if group is not None or target_id not in ("", self.self_id):
                raise ValueError("Feeds are for the current account")
            response = await self._call("get_qzone_feeds", page_num=1, count=10)
            if not isinstance(response, dict) or not isinstance(response.get("feeds"), list):
                return QQResult(status="unknown", error="invalid_feed_response")
            feeds = []
            for feed in response["feeds"][:10]:
                if not isinstance(feed, dict):
                    return QQResult(status="unknown", error="invalid_feed_response")
                feeds.append(
                    {
                        key: (value[:4000] if isinstance(value, str) else value)
                        for key, value in feed.items()
                        if key in {"uin", "tid", "content", "time", "content_complete"}
                        and isinstance(value, str | int | bool | type(None))
                    }
                )
            return QQResult(status="verified", data={"feeds": feeds})
        if action in {"qzone_like", "qzone_comment", "qzone_reply"}:
            target = qq_id(target_id)
            if group is not None:
                raise ValueError("Qzone is not a group operation")
            payload = {"tid": self._item(options["item_id"]), "target_uin": target}
            if action == "qzone_like":
                self._acknowledged(await self._call("like_qzone", **payload, abstime=0))
                return QQResult(status="accepted")
            payload["content"] = self._text(options["text"] or options["comment"], 1000)
            if action == "qzone_reply":
                payload["comment_id"] = self._item(options["comment_id"])
                payload["comment_uin"] = qq_id(options["comment_user_id"])
            elif options["comment_id"] or options["comment_user_id"]:
                raise ValueError("Replies require the reply action")
            response = await self._call("comment_qzone", **payload)
            external = self._external(response, "comment_id")
            return (
                QQResult(status="sent", external_id=external)
                if external
                else QQResult(status="unknown", error="missing_comment_id")
            )
        if action == "qzone_publish":
            if group is not None or target_id not in ("", self.self_id):
                raise ValueError("Publishing is only for this account")
            visibility = options["visibility"]
            if isinstance(visibility, bool) or visibility not in (1, 4, 64):
                raise ValueError("Unsupported visibility")
            response = await self._call(
                "send_qzone_msg", content=self._text(options["text"], 2000), ugc_right=visibility
            )
            external = self._external(response, "tid")
            return (
                QQResult(status="sent", external_id=external)
                if external
                else QQResult(status="unknown", error="missing_publication_id")
            )
        return QQResult(status="unsupported", error="capability_unavailable")
