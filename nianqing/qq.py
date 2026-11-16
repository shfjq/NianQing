"""QQ social decisions on the existing memory, social and activity services.

Only an injected AstrBot platform adapter performs side effects. Planning is data;
the durable claim and independent policy check are mandatory for every operation.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from datetime import UTC, timedelta
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import queued_reads
from .appraisal import rule_appraise
from .goals import GoalService
from .memory import MemoryContextChanged, MemoryStore, ambiguous_statement, tokenize
from .memory_versions import capture, classify_statement
from .qq_adapter import QQAdapter
from .qq_ledger import QQLedger
from .qq_policy import PolicyState, valid_qq_id
from .qq_port import dispatch_qq, register_port


class QQInbound(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    platform_id: str = Field(min_length=1, max_length=200)
    self_id: str
    user_id: str
    group_id: str | None = None
    message_id: str = Field(min_length=1, max_length=1000)
    kind: Literal["message", "poke", "friend_request"] = "message"
    text: str = Field(default="", max_length=20000)
    at_self: bool = False
    request_flag: str = Field(default="", max_length=2000)
    sub_type: str = Field(default="", max_length=80)
    scope: str = Field(min_length=1, max_length=4000)
    actor: str = Field(min_length=1, max_length=1000)
    event_id: str = Field(min_length=1, max_length=8000)

    @field_validator("self_id", "user_id", "group_id")
    @classmethod
    def identifier(cls, value):
        if value is not None and not valid_qq_id(value):
            raise ValueError("An exact numeric QQ identity is required")
        return value

    def communication_event(self, binding, *, received_at):
        from .qq_port import incoming_from_qq

        return incoming_from_qq(self, binding, received_at=received_at)


class QQSocialService:
    def __init__(self, settings, store, memory, persona, social, activity):
        self.settings, self.store = settings, store
        self.memory, self.persona, self.social, self.activity = memory, persona, social, activity
        self.ledger = QQLedger(store, clock=lambda: activity.now(), settings=settings)
        self.adapters: dict[tuple[str, str], QQAdapter] = {}
        self.generate = None
        self.voice_choice = None
        self.voice_dispatch = None
        self._lock = asyncio.Lock()

    def register(self, adapter):
        adapter = register_port(adapter)
        self.adapters[(adapter.platform_id, adapter.self_id)] = adapter

    async def start(self):
        await self.ledger.recover()

    def _day(self):
        local = self.activity.timeline.local_time(self.activity.now())
        start = local.replace(hour=0, minute=0, second=0, microsecond=0)
        return start.astimezone(UTC), (start + timedelta(days=1)).astimezone(UTC)

    def _state(self, conn, route):
        start, end = self._day()
        counts = self.ledger.counts_in(
            conn,
            route["platform_id"],
            route["self_id"],
            route["user_id"],
            route.get("group_id"),
            start,
            end,
        )
        contact = conn.execute(
            "SELECT * FROM qq_contacts WHERE platform_id=? AND self_id=? AND user_id=? AND group_id=?",
            (route["platform_id"], route["self_id"], route["user_id"], route.get("group_id") or ""),
        ).fetchone()
        data = dict(contact) if contact else {}
        boundary = conn.execute(
            "SELECT MAX(declined),MAX(CASE WHEN group_id='' THEN dnd ELSE 0 END),MAX(CASE WHEN group_id='' THEN blocked ELSE 0 END) FROM qq_contacts WHERE platform_id=? AND self_id=? AND user_id=?",
            (route["platform_id"], route["self_id"], route["user_id"]),
        ).fetchone()
        for key, value in zip(("declined", "dnd", "blocked"), boundary, strict=True):
            data[key] = bool(data.get(key) or value)
        preference = self.settings.qq.per_contact.get(route["user_id"])
        if preference:
            data["dnd"] = bool(data.get("dnd") or preference.dnd)
            data["blocked"] = bool(data.get("blocked") or preference.blocked)
        return PolicyState(
            **counts,
            **{
                k: bool(data.get(k, False))
                for k in ("known", "is_friend", "declined", "dnd", "blocked")
            },
            unanswered=data.get("unanswered", 0),
            halted=not self.activity._run_guard(conn),
        )

    def _authorize(self, conn, route, kind, payload, evidence, reserved=False):
        action = "accept_friend" if payload.get("approve") else "reject_friend"
        action = action if kind == "friend_request" else kind
        target = route.get("group_id") if kind == "leave_group" else route["user_id"]
        grounded = bool(evidence) and GoalService._evidence(
            conn, evidence, route["actor"], route["scope"]
        )
        if kind in {"delete_friend", "leave_group"} and grounded:
            marks = ",".join("?" for _ in evidence)
            grounded = (
                conn.execute(
                    f"SELECT 1 FROM social_events s JOIN events e ON e.id=s.event_id WHERE s.actor=? AND s.scope=? AND s.active=1 AND e.status='generated' AND s.kind IN ('trust_breach','disrespect','important_disagreement') AND s.importance>=0.7 AND s.memory_id IN ({marks}) LIMIT 1",
                    (route["actor"], route["scope"], *evidence),
                ).fetchone()
                is not None
            )
        public = kind in {"signature", "qzone_publish", "qzone_comment", "qzone_reply"}
        private_sources = bool(evidence) and public
        state = self._state(conn, route)
        if reserved:
            if not payload.get("explicit_request", False):
                field = {
                    "private_message": "private_today",
                    "group_message": "group_today",
                    "poke": "poke_today",
                }.get(kind)
                if field:
                    setattr(state, field, max(0, getattr(state, field) - 1))
                if kind == "private_message":
                    state.unanswered = max(0, state.unanswered - 1)
            if kind not in {"private_message", "group_message", "poke", "qzone_feeds"}:
                state.operation_today = max(0, state.operation_today - 1)
        if private_sources:
            # @shared authorizes only this person's other conversations, never public posting.
            state.privacy_allowed = False
        if kind == "qzone_reply":
            action = "qzone_comment"
        if kind in {"qzone_like", "qzone_comment", "qzone_reply"} and not private_sources:
            receipt = conn.execute(
                "SELECT platform_id,self_id,kind,status,payload FROM qq_operations WHERE id=?",
                (payload.get("feed_receipt", ""),),
            ).fetchone()
            if (
                receipt is None
                or receipt["platform_id"] != route["platform_id"]
                or receipt["self_id"] != route["self_id"]
                or receipt["kind"] != "qzone_feeds"
                or receipt["status"] != "verified"
                or [route["user_id"], payload.get("item_id")]
                not in json.loads(receipt["payload"]).get("observed_items", [])
            ):
                state.privacy_allowed = False
        return self.settings.qq.evaluate(
            action,
            target,
            group_id=route.get("group_id") or None,
            now=self.activity.now(),
            timezone=self.settings.timezone,
            state=state,
            evidence_valid=grounded,
            explicit_request=payload.get("explicit_request") is True,
        )

    async def observe(self, event, explicit_reply=False):
        event = QQInbound.model_validate(event)
        if event.user_id == event.self_id:
            return {"reply": False, "reason": "self_echo"}
        data = event.model_dump()
        data["appropriate"] = (
            event.kind == "message"
            and (not event.group_id or event.at_self or explicit_reply)
            and not ambiguous_statement(event.text)
        )
        data["declined"] = not ambiguous_statement(event.text) and bool(
            re.search(r"别再?联系|不要.*联系|别.*打扰|不要.*打扰|别再?拍|免打扰", event.text)
        )
        data["restore_contact"] = not ambiguous_statement(event.text) and bool(
            re.search(r"可以.*联系我|恢复.*联系|解除免打扰", event.text)
        )
        if not await self.ledger.inbound(data):
            return {"reply": False, "reason": "duplicate"}
        if self.voice_choice is not None and event.kind == "message":
            await self.voice_choice.observe_inbound(event)
        if data["declined"] or data["restore_contact"]:
            await self.ledger.db(
                lambda conn: (
                    conn.execute(
                        "UPDATE qq_contacts SET declined=? WHERE platform_id=? AND self_id=? AND user_id=?",
                        (
                            int(not data["restore_contact"]),
                            event.platform_id,
                            event.self_id,
                            event.user_id,
                        ),
                    ).rowcount
                )
            )
        if not self.settings.enabled or not self.settings.qq.enabled:
            return {"reply": False, "reason": "disabled"}
        contact = await self.ledger.contact(
            event.platform_id, event.self_id, event.user_id, event.group_id
        )
        adapter = self.adapters.get((event.platform_id, event.self_id))
        if (
            adapter is not None
            and not contact["is_friend"]
            and hasattr(adapter, "is_friend")
            and event.kind != "friend_request"
            and (
                self.settings.qq.allow_private
                or self.settings.qq.allow_group
                or self.settings.qq.allow_poke
                or (event.kind == "message" and self.settings.qq.allow_qzone_read)
                or (event.kind == "message" and self.settings.qq.allow_qzone_like)
                or (event.kind == "message" and self.settings.qq.allow_qzone_comment)
            )
        ):
            friend = await adapter.is_friend(event.user_id)
            if friend is True:
                await self.ledger.set_contact(
                    event.platform_id, event.self_id, event.user_id, event.group_id, is_friend=True
                )
        if event.kind != "message":
            return await self.handle_notice(event, observed=True)
        preference = (
            self.settings.qq.per_group.get(event.group_id)
            if event.group_id
            else self.settings.qq.per_contact.get(event.user_id)
        )
        refused = (
            contact["declined"]
            or contact["blocked"]
            or contact["dnd"]
            or (preference and (preference.blocked or preference.dnd))
            or (
                event.group_id
                and self.settings.qq.allowed_groups
                and event.group_id not in self.settings.qq.allowed_groups
            )
            or (
                not event.group_id
                and self.settings.qq.allowed_users
                and event.user_id not in self.settings.qq.allowed_users
            )
        )
        boundary = await self.ledger.db(lambda conn: self._state(conn, data))
        refused = bool(refused or boundary.declined or boundary.dnd or boundary.blocked)
        reply = bool(
            not refused
            and (self.settings.qq.allow_group if event.group_id else self.settings.qq.allow_private)
            and (not event.group_id or event.at_self)
        )
        if not explicit_reply and not reply and event.text.strip():
            await self._observe_experience(event)
        await self.ledger.audit(
            "inbound", "reply_selected" if reply else "silence_selected", event.event_id
        )
        return {"reply": reply, "event_id": event.event_id}

    async def _observe_experience(self, event):
        """Record a real received statement without inventing an assistant reply."""
        identifier = "qq-observe:" + event.event_id
        if not await self.store.claim(identifier, event.scope, event.actor, self.activity.run_id):
            return
        appraisal = rule_appraise(event.text[:4000])
        now = self.activity.now().isoformat()

        def record(conn):
            if not self.activity._owns_runtime(conn):
                raise ValueError("Stale observation")
            conn.execute("INSERT OR IGNORE INTO persons VALUES(?,?)", (event.actor, now))
            mid = uuid4().hex
            quote = appraisal.evidence if appraisal.kind != "neutral" else event.text[:4000]
            conn.execute(
                "INSERT INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    mid,
                    event.actor,
                    event.scope,
                    event.scope,
                    "recent_event",
                    identifier,
                    quote,
                    quote,
                    identifier,
                    0.85,
                    "reported",
                    now,
                    now,
                    tokenize(quote),
                ),
            )
            capture(
                conn,
                mid,
                writer="qq.observe_experience",
                source_kind=classify_statement(event.text),
            )
            if self.settings.affect_enabled:
                self.social.apply(
                    conn,
                    identifier,
                    event.actor,
                    event.scope,
                    appraisal,
                    memory_id=mid if appraisal.kind != "neutral" else None,
                )
            conn.execute(
                "UPDATE events SET status='generated',updated_at=? WHERE id=?", (now, identifier)
            )

        await self.ledger.db(record)
        await self.activity.observe_chat(identifier, event.actor, event.scope, event.text[:4000])

    async def handle_notice(self, event, observed=False):
        event = QQInbound.model_validate(event)
        if not observed:
            return await self.observe(event)
        route = event.model_dump()
        if event.kind == "friend_request":
            relation = await self.social.relationship(event.actor, event.scope)
            if (
                relation.trend == "strained"
                and relation.trust < 35
                and self.settings.qq.allow_reject_friend
            ):
                approve = False
            elif (
                relation.familiarity > 0
                and relation.trust >= 50
                and self.settings.qq.allow_accept_friend
            ):
                approve = True
            else:
                await self.ledger.set_request(
                    event.request_flag, event.platform_id, event.self_id, "deferred"
                )
                await self.ledger.audit(
                    "friend_request", "deferred_without_sufficient_basis", event.event_id
                )
                return {"reply": False, "status": "deferred"}
            identifier = await self.enqueue(
                route,
                "friend_request",
                payload={"request_flag": event.request_flag, "approve": approve},
                dedup_key="request:" + event.event_id,
            )
            return {"reply": False, "operation_id": identifier}
        if event.kind == "poke":
            # All pokes, including response pokes, share a non-exempt per-target cap.
            now = self.activity.now()
            recent = await self.ledger.db(
                lambda conn: (
                    conn.execute(
                        "SELECT 1 FROM qq_operations WHERE platform_id=? AND self_id=? AND user_id=? AND (kind='poke' OR json_extract(payload,'$.poke_response')=1) AND created_at>=? AND status NOT IN ('denied','failed','unsupported','expired','cancelled') LIMIT 1",
                        (
                            event.platform_id,
                            event.self_id,
                            event.user_id,
                            (now - timedelta(minutes=30)).isoformat(),
                        ),
                    ).fetchone()
                    is not None
                )
            )
            relation = await self.social.relationship(event.actor, event.scope)
            mood = await self.social.emotion(owner=event.actor, scope=event.scope)
            mode = self.settings.qq.poke_response
            if (
                recent
                or mode == "none"
                or (
                    mode == "auto" and (relation.trust < 45 or mood.emotion in ("anger", "sadness"))
                )
            ):
                await self.ledger.audit("poke", "silence_or_loop_suppressed", event.event_id)
                return {"reply": False, "status": "rest"}
            identifiers = []
            if mode in ("auto", "poke", "both"):
                identifiers.append(
                    await self.enqueue(
                        route,
                        "poke",
                        payload={"poke_response": True},
                        dedup_key="poke:" + event.event_id,
                    )
                )
            if mode in ("text", "both"):
                identifiers.append(
                    await self.enqueue(
                        route,
                        "group_message" if event.group_id else "private_message",
                        payload={
                            "text": "我在，慢慢说就好。",
                            "explicit_request": True,
                            "poke_response": True,
                        },
                        dedup_key="poke-text:" + event.event_id,
                    )
                )
            return {"reply": False, "operation_ids": identifiers}
        return {"reply": False}

    async def enqueue(
        self,
        route,
        kind,
        *,
        payload=None,
        evidence=(),
        dedup_key=None,
        due_at=None,
        expires_at=None,
        read_context=None,
    ):
        """Trusted candidate API; no permission is granted merely by queueing."""
        route = dict(route)
        payload = dict(payload or {})
        if (
            not valid_qq_id(route.get("user_id"))
            or not valid_qq_id(route.get("self_id"))
            or (route.get("group_id") and not valid_qq_id(route["group_id"]))
        ):
            raise ValueError("Invalid QQ target")
        if payload.get("at_id") and (
            not route.get("group_id") or not valid_qq_id(payload["at_id"])
        ):
            raise ValueError("Invalid mention")
        epoch = await self.ledger.db(lambda conn: MemoryStore._epoch(conn, route["actor"]))
        payload.setdefault("privacy_revision", epoch)
        day = self.activity.timeline.local_time(self.activity.now()).date().isoformat()
        key = (
            dedup_key
            or hashlib.sha256(
                json.dumps(
                    [
                        route["platform_id"],
                        route["self_id"],
                        route["user_id"],
                        route.get("group_id"),
                        kind,
                        day,
                    ],
                    ensure_ascii=False,
                ).encode()
            ).hexdigest()
        )
        if dedup_key is None and kind in {"delete_friend", "leave_group"}:
            episodes = await self.ledger.db(
                lambda conn: [
                    r[0]
                    for r in conn.execute(
                        "SELECT s.event_id FROM social_events s WHERE s.actor=? AND s.scope=? AND s.active=1 AND s.kind IN ('trust_breach','disrespect','important_disagreement') AND s.importance>=0.7 ORDER BY s.occurred_at DESC LIMIT 1",
                        (route["actor"], route["scope"]),
                    )
                ]
            )
            key = hashlib.sha256(
                json.dumps(
                    [
                        route["platform_id"],
                        route["self_id"],
                        route["user_id"],
                        route.get("group_id"),
                        kind,
                        episodes,
                    ],
                    ensure_ascii=False,
                ).encode()
            ).hexdigest()

        def read_guard(conn):
            return self.memory._context_valid(conn, route["actor"], route["scope"], read_context)

        read_guard.read_context = read_context

        return await self.ledger.enqueue(
            {
                **route,
                "kind": kind,
                "payload": payload,
                "evidence": list(evidence),
                "dedup_key": key,
                "due_at": due_at,
                "expires_at": expires_at,
            },
            guard=read_guard if read_context is not None else None,
        )

    async def execute(self, identifier):
        """Execute at most once. A timeout after dispatch is terminal unknown."""
        row = await self.ledger.operation(identifier)
        if row is None or row["status"] != "pending":
            return {"status": row["status"] if row else "missing"}
        if row["kind"] == "voice_message":
            # Audio is an ephemeral authorized artifact, not a durable queue payload.
            # Only VoiceSendService may claim it while holding the live TTS result.
            return {"status": "deferred", "reason": "live_voice_artifact_required"}
        adapter = self.adapters.get((row["platform_id"], row["self_id"]))
        if adapter is None:
            await self.ledger.audit(row["kind"], "platform_unavailable", row.get("event_id"))
            return {"status": "deferred", "reason": "platform_unavailable"}
        decision = None
        expected_run = self.activity.run_id

        def guard(conn):
            nonlocal decision
            if not self.activity._run_guard(conn, expected_run):
                return False
            current = conn.execute(
                "SELECT * FROM qq_operations WHERE id=?", (identifier,)
            ).fetchone()
            if current is None or current["status"] != "pending":
                return False
            if not queued_reads.validate(
                conn, row["actor"], row["scope"], current["payload"], self.settings
            ):
                return False
            if MemoryStore._epoch(conn, row["actor"]) != row["payload"].get("privacy_revision"):
                return False
            if row["evidence"] and not GoalService._evidence(
                conn, row["evidence"], row["actor"], row["scope"]
            ):
                return False
            if row["kind"] == "friend_request":
                request = conn.execute(
                    "SELECT * FROM qq_requests WHERE platform_id=? AND self_id=? AND flag=?",
                    (row["platform_id"], row["self_id"], row["payload"].get("request_flag", "")),
                ).fetchone()
                if (
                    request is None
                    or any(request[k] != row[k] for k in ("user_id", "actor", "scope"))
                    or request["status"] not in ("pending", "deferred")
                ):
                    return False
            decision = self._authorize(conn, row, row["kind"], row["payload"], row["evidence"])
            if decision.allowed and row["kind"] == "friend_request":
                conn.execute(
                    "UPDATE qq_requests SET status='processing' WHERE platform_id=? AND self_id=? AND flag=?",
                    (row["platform_id"], row["self_id"], row["payload"]["request_flag"]),
                )
            return decision.allowed

        claimed = await self.ledger.claim(identifier, guard=guard)
        if claimed is None:
            reason = decision.reason if decision else "runtime_or_source_withdrawn"
            await self.ledger.audit(row["kind"], reason, row.get("event_id"))

            def deny_pending(conn):
                conn.execute(
                    "UPDATE qq_operations SET status='denied',finished_at=?,result=? WHERE id=? AND status='pending'",
                    (
                        self.activity.now().isoformat(),
                        json.dumps({"status": "denied", "error": reason}),
                        identifier,
                    ),
                )
                current = conn.execute(
                    "SELECT status,payload FROM qq_operations WHERE id=?", (identifier,)
                ).fetchone()
                return current[0] if current else "missing"

            return {"status": await self.ledger.db(deny_pending), "reason": reason}
        payload = row["payload"]
        # No free-form model arguments reach the platform adapter.
        args = {
            k: payload[k]
            for k in (
                "text",
                "at_id",
                "request_flag",
                "approve",
                "item_id",
                "comment",
                "comment_id",
                "comment_user_id",
                "visibility",
            )
            if k in payload
        }
        try:
            if not await self.activity._permitted():
                await self.ledger.finish(
                    identifier, {"status": "cancelled", "error": "halted_before_dispatch"}
                )
                return {"status": "cancelled"}
            current = await self.ledger.operation(identifier)
            if current is None or current["status"] != "running":
                return {"status": "cancelled"}
            if row["kind"] == "private_message" and row["group_id"]:
                if (
                    not hasattr(adapter, "is_group_member")
                    or await adapter.is_group_member(row["group_id"], row["user_id"]) is not True
                ):
                    raise ValueError("Unverified group member")

            # Final synchronous transaction after every pre-dispatch await. No model/tool
            # await sits between this permission fence and the transport invocation.
            def dispatch_guard(conn):
                operation = conn.execute(
                    "SELECT status,payload FROM qq_operations WHERE id=?", (identifier,)
                ).fetchone()
                valid = (
                    self.activity._run_guard(conn, expected_run)
                    and operation is not None
                    and operation[0] == "running"
                    and queued_reads.validate(
                        conn, row["actor"], row["scope"], operation["payload"], self.settings
                    )
                    and MemoryStore._epoch(conn, row["actor"]) == payload.get("privacy_revision")
                    and (
                        not row["evidence"]
                        or GoalService._evidence(conn, row["evidence"], row["actor"], row["scope"])
                    )
                )
                if not valid:
                    return False
                if row["kind"] == "friend_request":
                    request = conn.execute(
                        "SELECT status FROM qq_requests WHERE platform_id=? AND self_id=? AND flag=?",
                        (row["platform_id"], row["self_id"], payload.get("request_flag", "")),
                    ).fetchone()
                    if request is None or request[0] != "processing":
                        return False
                return self._authorize(
                    conn, row, row["kind"], payload, row["evidence"], reserved=True
                ).allowed

            async def before_dispatch():
                return await self.ledger.db(dispatch_guard)

            if not await before_dispatch():
                await self.ledger.finish(
                    identifier, {"status": "cancelled", "error": "withdrawn_before_dispatch"}
                )
                return {"status": "cancelled"}
            target = (
                row["group_id"]
                if row["kind"] in {"leave_group", "group_message"}
                else row["user_id"]
            )
            result = await dispatch_qq(
                adapter,
                row,
                row["kind"],
                target,
                args,
                identifier,
                before_dispatch,
            )
        except asyncio.CancelledError:
            await self.ledger.finish(
                identifier, {"status": "unknown", "error": "cancelled_after_reservation"}
            )
            raise
        except Exception:
            result = {"status": "unknown", "error": "transport_unconfirmed"}
        result = result.model_dump(mode="json") if hasattr(result, "model_dump") else result
        finished = await self.ledger.finish(identifier, result)
        await self.ledger.audit(row["kind"], result["status"], row.get("event_id"))
        if finished and result["status"] in {"sent", "verified", "accepted"}:
            await self._receipt(row, result, expected_run)
        if finished and row["kind"] == "qzone_feeds" and result["status"] == "verified":
            await self._space_followup(row, result.get("data", {}).get("feeds", []))
        if row["kind"] == "leave_group" and result["status"] == "verified":
            await self.ledger.cancel_group(row["platform_id"], row["self_id"], row["group_id"])
            await self.ledger.db(
                lambda conn: (
                    conn.execute(
                        "UPDATE activities SET status='cancelled',finished_at=? WHERE scope=? AND status IN ('pending','running')",
                        (self.activity.now().isoformat(), row["scope"]),
                    ).rowcount
                )
            )
            await self.ledger.db(
                lambda conn: (
                    conn.execute(
                        "UPDATE qq_contacts SET blocked=1 WHERE platform_id=? AND self_id=? AND group_id=?",
                        (row["platform_id"], row["self_id"], row["group_id"]),
                    ).rowcount
                )
            )
        if row["kind"] == "delete_friend" and result["status"] == "verified":
            await self.ledger.db(
                lambda conn: (
                    conn.execute(
                        "UPDATE qq_contacts SET is_friend=0 WHERE platform_id=? AND self_id=? AND user_id=?",
                        (row["platform_id"], row["self_id"], row["user_id"]),
                    ).rowcount
                )
            )
        return result

    async def _receipt(self, row, result, run_id):
        """Store only a confirmed transport fact, never a fabricated social response."""
        now = self.activity.now().isoformat()
        identifier = "qq-operation:" + row["id"]
        text = f"QQ 适配器确认 {row['kind']}，结果 {result['status']}；不代表对方已读或回应。"

        def record(conn):
            # A private deletion can commit after finish() and before this write.
            # The earlier transport result cannot authorize a new experience.
            current = conn.execute(
                "SELECT * FROM qq_operations WHERE id=?", (row["id"],)
            ).fetchone()
            if (
                not self.activity._run_guard(conn, run_id)
                or current is None
                or current["status"] not in {"sent", "verified", "accepted"}
                or current["status"] != result["status"]
                or any(
                    current[key] != row[key]
                    for key in (
                        "platform_id",
                        "self_id",
                        "user_id",
                        "group_id",
                        "actor",
                        "scope",
                        "kind",
                    )
                )
                or not queued_reads.validate(
                    conn, current["actor"], current["scope"], current["payload"], self.settings
                )
            ):
                return
            try:
                payload, receipt = json.loads(current["payload"]), json.loads(current["result"])
                evidence = json.loads(current["evidence"])
                if (
                    not isinstance(payload, dict)
                    or not isinstance(receipt, dict)
                    or receipt.get("status") != current["status"]
                    or MemoryStore._epoch(conn, current["actor"]) != payload.get("privacy_revision")
                    or not isinstance(evidence, list)
                    or not all(isinstance(source, str) for source in evidence)
                    or not GoalService._evidence(conn, evidence, current["actor"], current["scope"])
                ):
                    return
            except (TypeError, ValueError):
                return
            conn.execute(
                "INSERT OR IGNORE INTO events VALUES(?,?,?,'generated',?,?,?)",
                (identifier, row["scope"], row["actor"], now, now, run_id),
            )
            conn.execute("INSERT OR IGNORE INTO persons VALUES(?,?)", (row["actor"], now))
            mid = uuid4().hex
            conn.execute(
                "INSERT OR IGNORE INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    mid,
                    row["actor"],
                    row["scope"],
                    row["scope"],
                    "self_experience",
                    identifier,
                    text,
                    identifier,
                    identifier,
                    1.0,
                    "observed",
                    now,
                    now,
                    tokenize(text),
                ),
            )
            # INSERT OR IGNORE may retain a previous receipt and its stable ID.
            mid = conn.execute(
                "SELECT id FROM memories WHERE owner=? AND scope=? AND kind='self_experience' AND key=?",
                (row["actor"], row["scope"], identifier),
            ).fetchone()[0]
            for source in evidence:
                if MemoryStore._visible(conn, row["actor"], row["scope"], source):
                    conn.execute("INSERT OR IGNORE INTO memory_links VALUES(?,?)", (source, mid))
            capture(conn, mid, writer="qq.receipt", source_kind="system_observation")

        await self.ledger.db(record)

    async def _candidate(self, route):
        if route["blocked"]:
            return None
        snapshot = await self.activity.context(route["actor"], route["scope"], "qq_social")
        if not await self.activity._context_current(route["actor"], route["scope"], snapshot):
            await self.ledger.audit("decision", "source_revision_changed")
            return None
        relation, mood = snapshot["relationship"], snapshot["emotion"]
        severe = [
            e for e in relation["history"] if e["kind"] == "trust_breach" and e["importance"] >= 0.7
        ]
        evidence = [m["id"] for m in snapshot["memories"]]
        if severe and relation["trust"] < 35:
            kind = "leave_group" if route["group_id"] else "delete_friend"
            if getattr(self.settings.qq, "allow_" + kind):
                return kind, {}, evidence, snapshot
        if (
            route["declined"]
            or route["dnd"]
            or route["blocked"]
            or mood["emotion"] == "anger"
            or relation["trust"] < 45
        ):
            return None
        # A stable core principle can lower social willingness without changing core state.
        core = json.dumps(snapshot["persona"]["core"], ensure_ascii=False)
        if "不主动社交" in core:
            return None
        kind = "group_message" if route["group_id"] else "private_message"
        if route["group_id"] and not self.settings.qq.allow_group:
            return None
        if not route["group_id"] and not self.settings.qq.allow_private:
            return None
        if not snapshot["memories"] or not (
            relation["familiarity"] > 0 or snapshot["interests"] or snapshot["goals"]
        ):
            return None
        text = "最近在慢慢整理感兴趣的事情。如果你也想聊，我们可以接着上次的话题。"
        payload = {"text": text}
        decision = await self.ledger.db(
            lambda conn: self._authorize(conn, route, kind, payload, evidence)
        )
        if not decision.allowed:
            await self.ledger.audit(kind, decision.reason)
            return None
        if route["group_id"]:
            payload["at_id"] = route["user_id"]
        if self.generate is not None:
            if not await self.activity._reserve(model=True):
                await self.ledger.audit(kind, "model_budget_exhausted")
                return None
            try:
                if not await self.activity._context_current(
                    route["actor"], route["scope"], snapshot
                ):
                    raise MemoryContextChanged
                async with asyncio.timeout(self.settings.model_timeout_seconds):
                    text = await self.generate(snapshot)
                if not await self.activity._context_current(
                    route["actor"], route["scope"], snapshot
                ):
                    raise MemoryContextChanged
                if isinstance(text, str) and not text.strip():
                    await self.ledger.audit(kind, "chosen_silence")
                    return None
                if (
                    not isinstance(text, str)
                    or len(text) > 2000
                    or re.search(r"不理我|不回我|愧疚|报复|必须回复|为什么.*不回", text)
                ):
                    raise ValueError("Invalid social text")
                payload["text"] = text.strip()
            except asyncio.CancelledError:
                raise
            except MemoryContextChanged:
                await self.ledger.audit(kind, "source_revision_changed")
                return None
            except Exception:
                await self.ledger.audit(kind, "generation_failed")
                return None
        payload["privacy_revision"] = snapshot["privacy_revision"]
        return kind, payload, evidence, snapshot

    async def _space_followup(self, row, feeds):
        """Use only actually fetched feed text, never private chat, for a small reaction."""
        items = []
        for feed in feeds[:10]:
            user = str(feed.get("uin", ""))
            tid = str(feed.get("tid", ""))
            if valid_qq_id(user) and tid and len(tid) <= 200:
                items.append([user, tid])
        await self.ledger.db(
            lambda conn: (
                conn.execute(
                    "UPDATE qq_operations SET payload=json_set(payload,'$.observed_items',json(?)) WHERE id=?",
                    (json.dumps(items), row["id"]),
                ).rowcount
            )
        )
        for feed in feeds[:10]:
            user, tid, text = (
                str(feed.get("uin", "")),
                str(feed.get("tid", "")),
                str(feed.get("content", "")),
            )
            if [user, tid] not in items or user == row["self_id"]:
                continue
            # Minimal conservative understanding, not a claim to broad web research.
            positive = (
                feed.get("content_complete") is True
                and bool(re.search(r"开心|完成|成功|祝贺|好消息", text))
                and not re.search(r"不开心|没成功|失败|去世|难过", text)
            )
            if not positive:
                continue
            route = {**row, "user_id": user, "group_id": ""}
            contact = await self.ledger.contact(row["platform_id"], row["self_id"], user)
            if (
                not contact
                or not contact["known"]
                or not contact["is_friend"]
                or contact["declined"]
                or contact["blocked"]
                or contact["dnd"]
            ):
                continue
            route.update(actor=contact["actor"], scope=contact["scope"])
            payload = {"item_id": tid, "feed_receipt": row["id"]}
            if self.settings.qq.allow_qzone_comment:
                kind, payload = (
                    "qzone_comment",
                    {**payload, "comment": "为你的好消息感到高兴，祝接下来也顺利。"},
                )
            elif self.settings.qq.allow_qzone_like:
                kind = "qzone_like"
            else:
                continue
            await self.enqueue(
                route,
                kind,
                payload=payload,
                dedup_key=f"space:{row['platform_id']}:{row['self_id']}:{user}:{tid}:{kind}",
            )
            break

    async def _self_candidate(self):
        for adapter in self.adapters.values():
            route = {
                "platform_id": adapter.platform_id,
                "self_id": adapter.self_id,
                "user_id": adapter.self_id,
                "group_id": "",
                "actor": json.dumps(["aiocqhttp", adapter.self_id, adapter.self_id]),
                "scope": "@qq-public:" + json.dumps([adapter.platform_id, adapter.self_id]),
            }
            mood = await self.social.emotion()
            # Public drafts contain only this character's generic current feeling.
            text = (
                "今天想慢慢整理思绪，认真对待身边的事。"
                if mood.emotion in ("sadness", "worry", "anger")
                else "保持好奇，认真生活，也给彼此留一点从容。"
            )
            for kind, enabled, payload in (
                ("qzone_feeds", self.settings.qq.allow_qzone_read, {}),
                ("signature", self.settings.qq.allow_signature, {"text": text}),
                (
                    "qzone_publish",
                    self.settings.qq.allow_qzone_post,
                    {"text": text, "visibility": 4},
                ),
            ):
                if not enabled:
                    continue
                day = self.activity.timeline.local_time(self.activity.now()).date().isoformat()
                key = f"self:{adapter.platform_id}:{adapter.self_id}:{kind}:{day}"
                exists = await self.ledger.db(
                    lambda conn, k=key: (
                        conn.execute(
                            "SELECT 1 FROM qq_operations WHERE dedup_key=?", (k,)
                        ).fetchone()
                        is not None
                    )
                )
                if not exists:
                    return route, kind, payload, key
        return None

    async def tick(self):
        async with self._lock:
            if not self.settings.qq.enabled:
                return await self.activity.wake(trigger="timer")
            if not await self.activity._permitted():
                await self.ledger.audit("decision", "disabled_or_halted")
                return {"status": "deferred"}
            pending = [row for row in await self.ledger.pending() if row["kind"] != "voice_message"]
            if pending:
                if not await self.activity._reserve():
                    await self.ledger.audit("decision", "frequency_or_daily_budget")
                    return {"status": "deferred"}
                row = pending[0]
                if (
                    self.settings.tts.auto_select
                    and self.voice_dispatch is not None
                    and row["kind"] in {"private_message", "group_message"}
                ):
                    snapshot = await self.activity.context(
                        row["actor"], row["scope"], "pending_voice_choice"
                    )
                    # A current state snapshot cannot re-authorize an old queued draft.
                    snapshot["privacy_revision"] = row["payload"].get("privacy_revision", -1)
                    return await self.voice_dispatch(row, row["payload"], snapshot, row["id"])
                return await self.execute(pending[0]["id"])
            for route in await self.ledger.targets():
                if (route["platform_id"], route["self_id"]) not in self.adapters:
                    continue
                candidate = await self._candidate(route)
                if candidate is None:
                    continue
                kind, payload, evidence, snapshot = candidate
                decision = await self.ledger.db(
                    lambda conn, r=route, k=kind, p=payload, e=evidence: self._authorize(
                        conn, r, k, p, e
                    )
                )
                if not decision.allowed:
                    await self.ledger.audit(kind, decision.reason)
                    continue
                if (
                    await self.ledger.db(lambda conn, r=route: MemoryStore._epoch(conn, r["actor"]))
                    != snapshot["privacy_revision"]
                ) or not await self.activity._context_current(
                    route["actor"], route["scope"], snapshot
                ):
                    await self.ledger.audit(kind, "source_revision_changed")
                    return {"status": "denied"}
                try:
                    identifier = await self.enqueue(
                        route,
                        kind,
                        payload=payload,
                        evidence=evidence,
                        read_context=snapshot.recalled,
                    )
                except MemoryContextChanged:
                    await self.ledger.audit(kind, "source_revision_changed")
                    return {"status": "denied"}
                operation = await self.ledger.operation(identifier)
                if operation is None or operation["status"] != "pending":
                    await self.ledger.audit(kind, "terminal_candidate_skipped")
                    continue
                if not await self.activity._reserve():
                    await self.ledger.audit("decision", "frequency_or_daily_budget")
                    return {"status": "deferred"}
                if (
                    self.settings.tts.auto_select
                    and self.voice_dispatch is not None
                    and kind in {"private_message", "group_message"}
                ):
                    return await self.voice_dispatch(route, payload, snapshot, identifier)
                return await self.execute(identifier)
            own = await self._self_candidate()
            if own is not None:
                route, kind, payload, key = own
                if await self.activity._reserve():
                    identifier = await self.enqueue(route, kind, payload=payload, dedup_key=key)
                    return await self.execute(identifier)
                await self.ledger.audit("decision", "frequency_or_daily_budget")
                return {"status": "deferred"}
            return await self.activity.wake(trigger="timer")

    async def cancel(self, identifier, actor, scope):
        return bool(
            await self.ledger.db(
                lambda conn: (
                    conn.execute(
                        "UPDATE qq_operations SET status='cancelled',finished_at=? WHERE id=? AND actor=? AND scope=? AND status IN ('pending','running')",
                        (self.activity.now().isoformat(), identifier, actor, scope),
                    ).rowcount
                )
            )
        )
