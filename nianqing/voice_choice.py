"""Conservative modality choice, one memory authority and the original QQ tick."""

from __future__ import annotations

import asyncio
import json
import re
from datetime import timedelta
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict

from . import queued_reads
from .memory import MemoryStore, ambiguous_statement, tokenize
from .memory_versions import before_update, capture, seen_event
from .qq import QQInbound

PREFERENCE_KEY = "voice:preference"


class VoiceDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    transport: Literal["text", "voice"] = "text"
    reason: str
    event_id: str


def preference_statement(text):
    if ambiguous_statement(text):
        return None
    text = re.sub(r"^/?(?:念晴|nianqing)\s+", "", text).strip()
    if re.search(
        r"(?:不要|别再?|不用|不想接收|不喜欢听|拒绝接收).{0,12}语音|只用文字|只发文字", text
    ):
        return "never"
    if re.search(r"恢复语音|可以发语音了|解除语音拒绝|语音偏好\s*自动", text):
        return "auto"
    if re.search(r"以后.{0,8}(?:优先|尽量|多用).{0,6}语音|我喜欢听语音|语音偏好\s*语音", text):
        return "prefer"
    return None


class VoiceChoiceService:
    def __init__(self, settings, store, memory, qq, activity):
        self.settings, self.store, self.memory, self.qq, self.activity = (
            settings,
            store,
            memory,
            qq,
            activity,
        )

    @staticmethod
    def preference_in(conn, actor):
        row = conn.execute(
            "SELECT content,scope FROM memories WHERE owner=? AND kind='context' AND key=? LIMIT 1",
            (actor, PREFERENCE_KEY),
        ).fetchone()
        if row is None:
            return {"mode": "auto", "scope": None}
        try:
            mode = json.loads(row["content"])["mode"]
            if mode not in {"auto", "never", "prefer"}:
                raise ValueError
        except (ValueError, KeyError, TypeError):
            mode = "never"
        return {"mode": mode, "scope": row["scope"]}

    @classmethod
    def allowed_in(cls, conn, actor):
        return cls.preference_in(conn, actor)["mode"] != "never"

    async def allowed(self, actor):
        return await self.qq.ledger.db(lambda conn: self.allowed_in(conn, actor))

    async def observe_inbound(self, event):
        event = QQInbound.model_validate(event)
        mode = preference_statement(event.text) if event.kind == "message" else None
        if mode is None or event.user_id == event.self_id:
            return
        source_id, at = "voice-preference:" + event.event_id, self.activity.now().isoformat()
        privacy_intents = []

        def record(conn):
            if not self.activity._owns_runtime(conn):
                return
            if not conn.execute(
                "INSERT OR IGNORE INTO events VALUES(?,?,?,'generated',?,?,?)",
                (source_id, event.scope, event.actor, at, at, self.activity.run_id),
            ).rowcount:
                return
            old = conn.execute(
                "SELECT id,scope,content FROM memories WHERE owner=? AND kind='context' AND key=?",
                (event.actor, PREFERENCE_KEY),
            ).fetchone()
            content = json.dumps({"mode": mode})
            if old:
                if seen_event(conn, old["id"], source_id) or (
                    old["scope"] == event.scope and old["content"] == content
                ):
                    return
                before_update(conn, old["id"])
                privacy_intents.append(
                    self.store.record_privacy(
                        conn,
                        MemoryStore._dependent_ids(conn, [old[0]]),
                        event.actor,
                        "voice_preference_changed",
                    )
                )
                MemoryStore._purge(
                    conn, [i for i in MemoryStore._dependent_ids(conn, [old[0]]) if i != old[0]]
                )
                conn.execute(
                    "UPDATE memories SET scope=?,origin_scope=?,content=?,evidence=?,source_event=?,confidence=1.0,epistemic='reported',occurred_at=?,updated_at=?,tokens=? WHERE id=?",
                    (
                        event.scope,
                        event.scope,
                        content,
                        event.text[:1500],
                        source_id,
                        at,
                        at,
                        tokenize(content),
                        old[0],
                    ),
                )
                identifier = old["id"]
            else:
                identifier = uuid4().hex
                conn.execute("INSERT OR IGNORE INTO persons VALUES(?,?)", (event.actor, at))
                conn.execute(
                    "INSERT INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        identifier,
                        event.actor,
                        event.scope,
                        event.scope,
                        "context",
                        PREFERENCE_KEY,
                        content,
                        event.text[:1500],
                        source_id,
                        1.0,
                        "reported",
                        at,
                        at,
                        tokenize(content),
                    ),
                )
            capture(
                conn,
                identifier,
                writer="voice_choice.observe_inbound",
                source_kind="user_direct",
                write_kind="update" if old else "initial",
            )
            if not old and mode == "never":
                privacy_intents.append(
                    self.store.record_privacy(
                        conn,
                        [identifier],
                        event.actor,
                        "voice_refused",
                    )
                )
            MemoryStore._invalidate(conn, event.actor)
            conn.execute(
                "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,'voice_preference',?,?)",
                (at, source_id, "preference_" + mode),
            )

        await self.qq.ledger.db(record)
        await asyncio.to_thread(self.store.complete_privacy, privacy_intents)

    async def text_allowed(self, route, proactive=False, revision=None):
        kind = "group_message" if route.get("group_id") else "private_message"
        return await self.qq.ledger.db(
            lambda conn: (
                self.activity._run_guard(conn)
                and (revision is None or MemoryStore._epoch(conn, route["actor"]) == revision)
                and self.qq._authorize(
                    conn, route, kind, {"explicit_request": not proactive}, []
                ).allowed
            )
        )

    async def _voice_budget(self, route):
        p = self.settings
        if not (
            p.tts.enabled
            and p.tts.send_enabled
            and p.tts.voice_authorized
            and p.tts.voice_id
            and p.tools.enabled
            and p.tools.allow_side_effects
            and {"speech.synthesize", "speech.send"} <= set(p.tools.allowed_names)
            and route["scope"] in p.tools.allowed_scopes
        ):
            return False
        now, (start, end) = self.activity.now(), self.qq._day()

        def available(conn):
            daily = conn.execute(
                "SELECT count(*) FROM tool_calls WHERE created_at>=? AND created_at<?",
                (start.isoformat(), end.isoformat()),
            ).fetchone()[0]
            request = conn.execute(
                "SELECT count(*) FROM tool_calls WHERE event_id=?", (route["event_id"],)
            ).fetchone()[0]
            recent = conn.execute(
                "SELECT 1 FROM qq_operations WHERE kind='voice_message' AND platform_id=? AND self_id=? AND scope=? AND started_at>=?",
                (
                    route["platform_id"],
                    route["self_id"],
                    route["scope"],
                    (now - timedelta(seconds=p.tts.send_interval_seconds)).isoformat(),
                ),
            ).fetchone()
            return (
                daily + 2 <= p.tools.daily_limit
                and request + 2 <= p.tools.request_limit
                and recent is None
            )

        return await self.qq.ledger.db(available)

    async def decide(self, route, statement, reply, *, proactive=False, snapshot=None):
        route = dict(route)

        async def finish(transport, reason):
            result = VoiceDecision(transport=transport, reason=reason, event_id=route["event_id"])
            await self.qq.ledger.audit("voice_choice", transport + ":" + reason, route["event_id"])
            return result

        if not self.settings.tts.auto_select:
            return await finish("text", "selection_disabled")
        pref = await self.qq.ledger.db(lambda conn: self.preference_in(conn, route["actor"]))
        if pref["mode"] == "never":
            return await finish("text", "contact_refused")
        if not await self.text_allowed(route, proactive):
            return await finish("text", "social_permission_denied")
        if not await self._voice_budget(route):
            return await finish("text", "voice_permission_frequency_or_budget")
        snapshot = snapshot or await self.activity.context(
            route["actor"], route["scope"], "voice_choice"
        )
        core = json.dumps(snapshot["persona"]["core"], ensure_ascii=False)
        relation, mood = snapshot["relationship"], snapshot["emotion"]["emotion"]
        if re.search(r"只用文字|不使用语音|不用语音", core):
            return await finish("text", "persona_prefers_text")
        if relation["trust"] < 45 or mood == "anger":
            return await finish("text", "social_state_prefers_text")
        if len(reply) > min(300, self.settings.tts.max_text_chars) or re.search(
            r"https?://|```|代码|命令|密码|密钥|验证码|不方便听|正在开会|正在上课|静音",
            statement + reply,
        ):
            return await finish("text", "content_needs_text")
        requested = not ambiguous_statement(statement) and bool(
            re.search(
                r"(?:请|用|发).{0,5}语音.{0,8}(?:回答|回复|读|说|聊)|发条语音|用语音读给我",
                statement,
            )
        )
        if requested and not proactive:
            return await finish("voice", "explicit_voice_request")
        if (
            pref["mode"] == "prefer"
            and relation["trust"] >= 50
            and relation["familiarity"] >= 1
            and mood in {"calm", "joy", "warmth"}
        ):
            if not route.get("group_id") or (
                pref["scope"] == route["scope"]
                and relation["trust"] >= 60
                and mood in {"joy", "warmth"}
            ):
                return await finish("voice", "contact_preference_and_state")
        return await finish("text", "text_primary")

    async def proactive(self, backend, route, payload, snapshot, identifier, tts, sender):
        source, at = "qq-voice-choice:" + identifier, self.activity.now().isoformat()

        def prepare(conn):
            if not self.activity._run_guard(conn):
                return False
            row = conn.execute("SELECT * FROM qq_operations WHERE id=?", (identifier,)).fetchone()
            if (
                row is None
                or row["status"] != "pending"
                or any(
                    row[key] != (route.get(key) or "")
                    for key in ("platform_id", "self_id", "user_id", "group_id", "actor", "scope")
                )
                or not queued_reads.validate(
                    conn, route["actor"], route["scope"], row["payload"], self.settings
                )
                or queued_reads.body(row["payload"]) != queued_reads.body(payload)
            ):
                return False
            conn.execute(
                "INSERT OR IGNORE INTO events VALUES(?,?,?,'generated',?,?,?)",
                (source, route["scope"], route["actor"], at, at, self.activity.run_id),
            )
            return True

        if not await self.qq.ledger.db(prepare):
            return {"status": "denied"}
        live = {key: value for key, value in route.items() if key in QQInbound.model_fields}
        live.update(
            event_id=source,
            message_id=source,
            kind="message",
            group_id=route.get("group_id") or None,
        )
        decision = await self.decide(
            live, payload["text"], payload["text"], proactive=True, snapshot=snapshot
        )
        if decision.transport == "text":
            return await self.qq.execute(identifier)
        generated = await tts.synthesize(
            backend,
            payload["text"],
            actor=route["actor"],
            scope=route["scope"],
            event_id=source,
            revision=snapshot["privacy_revision"],
        )
        if generated.status != "generated":
            await self.qq.ledger.audit("voice_choice", "text_fallback_before_qq", source)
            return await self.qq.execute(identifier)

        def choose_voice(conn):
            row = conn.execute("SELECT * FROM qq_operations WHERE id=?", (identifier,)).fetchone()
            if (
                not self.activity._run_guard(conn)
                or row is None
                or row["status"] != "pending"
                or any(
                    row[key] != (route.get(key) or "")
                    for key in ("platform_id", "self_id", "user_id", "group_id", "actor", "scope")
                )
                or not queued_reads.validate(
                    conn, route["actor"], route["scope"], row["payload"], self.settings
                )
            ):
                return False
            return conn.execute(
                "UPDATE qq_operations SET status='cancelled',finished_at=?,result=? WHERE id=? AND status='pending'",
                (
                    self.activity.now().isoformat(),
                    '{"status":"cancelled","error":"voice_selected"}',
                    identifier,
                ),
            ).rowcount

        cancelled = await self.qq.ledger.db(choose_voice)
        if not cancelled:
            return {"status": "unknown", "reason": "candidate_already_claimed"}
        outcome = await sender.send(
            backend, generated, route=live, proactive=True, read_operation_id=identifier
        )
        await self.qq.ledger.audit("voice_choice", "voice_attempt_no_second_message", source)
        return {"status": outcome.status, "transport": "voice", "reason": outcome.reason}
