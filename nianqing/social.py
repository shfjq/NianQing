"""One evidence ledger, with deterministic affect and scope-safe social projections.

The SQLite ledger is authoritative. Emotion and relationships are derived value
objects: no second state is cached, and withdrawing a source withdraws its effect.
"""

import asyncio
import hashlib
import json
import math
import re
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .storage import Storage
from .vendor.companion_decay import EmotionState as DecayState
from .vendor.companion_decay import decay

EventKind = Literal[
    "neutral",
    "friendly",
    "understanding",
    "help",
    "preference_disagreement",
    "important_disagreement",
    "disrespect",
    "trust_breach",
    "apology",
    "repair_action",
    "unanswered",
    "activity_success",
]
Emotion = Literal["calm", "joy", "warmth", "sadness", "anger", "worry"]


class SocialModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)


class Assessment(SocialModel):
    """Defense in depth at the transactional service boundary, not an LLM client."""

    kind: EventKind
    emotion: Emotion
    intensity: float = Field(ge=0, le=1, allow_inf_nan=False)
    importance: float = Field(ge=0, le=1, allow_inf_nan=False)
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    evidence: str = Field(max_length=4000)

    @model_validator(mode="after")
    def grounded(self):
        if self.kind != "neutral" and not self.evidence.strip():
            raise ValueError("A social event needs explicit source evidence")
        if self.kind == "neutral" and (self.emotion != "calm" or self.intensity != 0):
            raise ValueError("A neutral event cannot silently carry affect")
        return self


class SocialEvent(SocialModel):
    event_id: str
    actor: str
    scope: str
    kind: EventKind
    emotion: Emotion
    intensity: float = Field(ge=0, le=1, allow_inf_nan=False)
    importance: float = Field(ge=0, le=1, allow_inf_nan=False)
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    occurred_at: datetime
    memory_id: str | None = None


class EmotionState(SocialModel):
    emotion: Emotion = "calm"
    intensity: float = Field(default=0, ge=0, le=1, allow_inf_nan=False)
    components: dict[str, float] = Field(default_factory=dict)
    event_ids: list[str] = Field(default_factory=list)
    started_at: datetime | None = None
    last_event_at: datetime | None = None
    updated_at: datetime


class RelationshipState(SocialModel):
    actor: str
    first_impression: str | None = None
    familiarity: float = Field(default=0, ge=0, le=100)
    affection: float = Field(default=50, ge=0, le=100)
    intimacy: float = Field(default=0, ge=0, le=100)
    trust: float = Field(default=50, ge=0, le=100)
    trust_ceiling: float = Field(default=100, ge=0, le=100)
    relationship_type: Literal["acquaintance", "friend", "close_friend", "special"] = "acquaintance"
    important_events: list[str] = Field(default_factory=list)
    history: list[SocialEvent] = Field(default_factory=list)
    trend: Literal["stable", "growing", "strained", "repairing"] = "stable"
    repair_difficulty: float = Field(default=1, ge=1, allow_inf_nan=False)


def _assessment(value) -> Assessment:
    if isinstance(value, BaseModel):
        value = value.model_dump()
    return Assessment.model_validate(value)


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("An aware real-world timestamp is required")
    return value.astimezone(UTC)


def _event(row) -> SocialEvent:
    return SocialEvent(
        **{
            key: row[key]
            for key in (
                "event_id",
                "actor",
                "scope",
                "kind",
                "emotion",
                "intensity",
                "importance",
                "confidence",
                "memory_id",
            )
        },
        occurred_at=_utc(datetime.fromisoformat(row["occurred_at"])),
    )


def _strength(event: SocialEvent) -> float:
    return event.intensity * (0.25 + 0.75 * event.importance) * event.confidence


def _affect(events: list[SocialEvent], now: datetime) -> EmotionState:
    contributions: dict[str, float] = {}
    affecting = []
    for event in events:
        if event.emotion == "calm" or event.intensity == 0:
            continue
        # Hours for light events, several days for serious experiences. The MIT
        # component supplies only pure exponential decay; this ledger owns state.
        lifetime = 1 + 95 * event.importance**3 * event.intensity
        lifetime *= {"joy": 0.55, "warmth": 0.7, "anger": 0.75, "worry": 0.85}.get(
            event.emotion, 1.0
        )
        contribution = decay(
            DecayState(_strength(event), 0.0, event.occurred_at.timestamp()),
            now=now.timestamp(),
            rate=math.log(2) / lifetime,
            base_valence=0.0,
            base_arousal=0.0,
        ).valence
        if contribution > 1e-6:
            contributions[event.emotion] = contributions.get(event.emotion, 0) + contribution
            affecting.append(event)
    components = {name: -math.expm1(-value) for name, value in contributions.items()}
    emotion = max(components, key=components.get) if components else "calm"
    intensity = components.get(emotion, 0)
    if intensity < 0.03:
        emotion, intensity = "calm", 0.0
    return EmotionState(
        emotion=emotion,
        intensity=intensity,
        components=components,
        event_ids=[event.event_id for event in affecting],
        started_at=min((event.occurred_at for event in affecting), default=None),
        last_event_at=max((event.occurred_at for event in affecting), default=None),
        updated_at=now,
    )


_DELTAS = {
    "neutral": (0.35, 0, 0, 0),
    "friendly": (1.5, 1.0, 0.3, 0.4),
    "understanding": (1.2, 1.1, 0.7, 1.2),
    "help": (1.5, 1.5, 0.8, 2.0),
    "preference_disagreement": (0.5, 0, 0, 0),
    "important_disagreement": (0.5, -0.6, 0, -0.2),
    "disrespect": (0.3, -2.0, -0.5, -1.5),
    "trust_breach": (0.4, -5.0, -2.0, -12.0),
    "apology": (0.4, 0.3, 0.1, 0.1),
    "repair_action": (1.0, 1.0, 0.5, 3.0),
    "unanswered": (0, 0, 0, 0),
}
_IMPRESSIONS = {
    "neutral": "初次真实交流，还需要相互了解",
    "friendly": "初次交流友好",
    "understanding": "初次交流愿意理解彼此",
    "help": "初次交流提供了帮助",
    "preference_disagreement": "初次交流有普通偏好差异",
    "important_disagreement": "初次交流存在值得认真讨论的分歧",
    "disrespect": "初次交流出现不尊重，需要进一步了解",
    "trust_breach": "初次交流发生有证据的信任问题，允许以后纠正判断",
    "apology": "初次交流表达了歉意，仍需通过实际相处了解",
    "repair_action": "初次交流有实际修复行动",
    "unanswered": "尚无足够互动形成印象",
}


def _bound(value: float) -> float:
    return max(0.0, min(100.0, value))


def _relationship(actor: str, events: list[SocialEvent], special: bool) -> RelationshipState:
    # A real internal success can affect mood without inventing a new social interaction.
    events = [event for event in events if event.kind != "activity_success"]
    familiarity, affection, intimacy, trust = 0.0, 50.0, 0.0, 50.0
    scar = total_scar = 0.0
    changes = []
    first = next((event for event in events if event.kind != "unanswered"), None)
    for event in events:
        weight = 1.0 if event.kind == "neutral" else _strength(event)
        df, da, di, dt = _DELTAS[event.kind]
        if event.kind == "important_disagreement":
            foundation = min(1.0, max(familiarity / 50, intimacy / 30, (trust - 50) / 30))
            da *= 1 - 0.75 * foundation
            dt *= 1 - 0.75 * foundation
        if event.kind == "trust_breach":
            damage = (18 if event.importance >= 0.7 and event.intensity >= 0.6 else 5) * weight
            scar += damage
            total_scar += damage
        difficulty = 1 + scar / 12
        if event.kind == "repair_action":
            dt /= difficulty
            # Repeated real actions can ease a scar; neither time nor an apology
            # erases it. Withdrawing mistaken evidence recomputes it entirely.
            scar = max(total_scar * 0.15, scar - 0.35 * weight)
        familiarity = _bound(familiarity + df * weight)
        affection = _bound(affection + da * weight)
        intimacy = _bound(intimacy + di * weight)
        trust = min(_bound(trust + dt * weight), max(25.0, 100 - scar))
        changes.append((event.kind, (da + dt) * weight))
    ceiling = max(25.0, 100 - scar)
    relationship_type = "acquaintance"
    if familiarity >= 15 and affection >= 55 and trust >= 52:
        relationship_type = "friend"
    if familiarity >= 40 and intimacy >= 18 and trust >= 65 and affection >= 65:
        relationship_type = "close_friend"
    if special:
        relationship_type = "special"
    recent = changes[-6:]
    trend = "stable"
    if any(kind == "repair_action" for kind, _ in recent) and scar:
        trend = "repairing"
    elif sum(delta for _, delta in recent) < -0.5:
        trend = "strained"
    elif sum(delta for _, delta in recent) > 0.5:
        trend = "growing"
    return RelationshipState(
        actor=actor,
        first_impression=_IMPRESSIONS[first.kind] if first else None,
        familiarity=familiarity,
        affection=affection,
        intimacy=intimacy,
        trust=trust,
        trust_ceiling=ceiling,
        relationship_type=relationship_type,
        important_events=[event.event_id for event in events if event.importance >= 0.7],
        history=events,
        trend=trend,
        repair_difficulty=1 + scar / 12,
    )


class SocialService:
    def __init__(self, store: Storage, clock: Callable[[], datetime] | None = None):
        self.store = store
        self.clock = clock or (lambda: datetime.now(UTC))

    @staticmethod
    def _source(conn, event_id: str, actor: str, scope: str):
        source = conn.execute(
            "SELECT rowid AS source_order,* FROM events WHERE id=?", (event_id,)
        ).fetchone()
        if (
            source is None
            or source["actor"] != actor
            or source["scope"] != scope
            or source["status"] not in ("processing", "generated")
        ):
            raise ValueError("Social evidence must reference the matching real event")
        _utc(datetime.fromisoformat(source["created_at"]))
        return source

    def apply(
        self,
        conn: sqlite3.Connection,
        event_id: str,
        actor: str,
        scope: str,
        appraisal,
        memory_id: str | None = None,
    ) -> bool:
        """Append inside the caller's successful memory/reply transaction, once."""
        from .writer_sources import SOCIAL, inputs, record, social_basis

        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        assessment = _assessment(appraisal)
        source = self._source(conn, event_id, actor, scope)
        if assessment.kind != "neutral" and memory_id is None:
            raise ValueError("A non-neutral event requires its canonical source memory")
        if memory_id is not None:
            memory = conn.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
            if (
                memory is None
                or memory["owner"] != actor
                or memory["scope"] not in (scope, "@shared")
                or memory["origin_scope"] != scope
                or memory["source_event"] != event_id
                or memory["epistemic"] not in ("observed", "reported")
                or memory["evidence"] != assessment.evidence
                or (assessment.kind == "activity_success" and memory["epistemic"] != "observed")
            ):
                raise ValueError("Social evidence must match its canonical real source")
        ids = [memory_id] if memory_id else []
        if inputs(conn, ids, actor, scope) is None:
            raise ValueError("Social evidence has no trusted exact version")
        conn.execute("SAVEPOINT social_source_write")
        try:
            result = conn.execute(
                "INSERT OR IGNORE INTO social_events "
                "(id,event_id,actor,scope,kind,emotion,intensity,importance,confidence,occurred_at,memory_id) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    uuid4().hex,
                    event_id,
                    actor,
                    scope,
                    assessment.kind,
                    assessment.emotion,
                    assessment.intensity,
                    assessment.importance,
                    assessment.confidence,
                    source["created_at"],
                    memory_id,
                ),
            )
            if result.rowcount == 1:
                row = conn.execute(
                    "SELECT * FROM social_events WHERE event_id=?", (event_id,)
                ).fetchone()
                record(conn, SOCIAL, row["id"], social_basis(row), ids, actor, scope, event_id)
            return result.rowcount == 1
        except BaseException:
            conn.execute("ROLLBACK TO social_source_write")
            raise
        finally:
            conn.execute("RELEASE social_source_write")

    @staticmethod
    def _events(conn, actor: str | None = None, scope: str | None = None) -> list[SocialEvent]:
        clauses = [
            "s.active=1",
            "e.status='generated'",
            "e.actor=s.actor",
            "e.scope=s.scope",
            "(s.memory_id IS NULL OR (m.owner=s.actor AND m.epistemic IN ('reported','observed')))",
        ]
        parameters = []
        if actor is not None:
            clauses.append("s.actor=?")
            parameters.append(actor)
        if scope is not None:
            clauses.append("(s.scope=? OR m.scope='@shared')")
            parameters.append(scope)
        rows = conn.execute(
            "SELECT s.* FROM social_events s JOIN events e ON e.id=s.event_id "
            "LEFT JOIN memories m ON m.id=s.memory_id WHERE "
            + " AND ".join(clauses)
            + " ORDER BY s.occurred_at,s.rowid",
            parameters,
        ).fetchall()
        from .writer_sources import social_valid

        return [_event(row) for row in rows if social_valid(conn, row, scope or row["scope"])]

    @staticmethod
    def _special(conn, actor: str, scope: str | None) -> bool:
        from .consent_sources import valid

        consent = conn.execute(
            "SELECT * FROM relationship_consents WHERE actor=? AND active=1", (actor,)
        ).fetchone()
        return valid(conn, consent, scope)

    def _read(self, actor: str | None, scope: str | None):
        conn = self.store._connect()
        try:
            conn.execute("BEGIN")
            events = self._events(conn, actor, scope)
            special = self._special(conn, actor, scope) if actor is not None else False
            return events, special
        finally:
            conn.close()

    async def emotion(
        self,
        now: datetime | None = None,
        owner: str | None = None,
        scope: str | None = None,
    ) -> EmotionState:
        """An unscoped call is trusted administration; replies must provide both."""
        if (owner is None) != (scope is None):
            raise ValueError("An authorized affect projection needs both owner and scope")
        events, _ = await asyncio.to_thread(self._read, owner, scope)
        return _affect(events, _utc(now or self.clock()))

    async def relationship(self, actor: str, scope: str | None = None) -> RelationshipState:
        events, special = await asyncio.to_thread(self._read, actor, scope)
        return _relationship(actor, events, special)

    async def history(self, actor: str, scope: str) -> list[SocialEvent]:
        events, _ = await asyncio.to_thread(self._read, actor, scope)
        return events

    @staticmethod
    def _render(affect: EmotionState, relationship: RelationshipState) -> str:
        tones = {
            "calm": "当前心情平稳，可以自然交流。",
            "joy": "真实互动留下愉快心情，语气可以轻快一些。",
            "warmth": "真实互动带来温暖与亲近感，回应可以更柔和。",
            "sadness": "真实经历留下尚未完全缓和的难过，语气可以稍沉静，仍尊重对方。",
            "anger": "真实经历带来的不悦仍在缓和，平静说明立场和边界，不攻击或惩罚对方。",
            "worry": "真实经历留下担忧，谨慎表达关心，避免把猜测说成事实。",
        }
        relation = {
            "acquaintance": "彼此仍在了解，保持友善并尊重边界。",
            "friend": "已有真实互动形成朋友关系，可以自然熟络。",
            "close_friend": "有长期真实互动支持的亲近关系，可以表达有分寸的关心。",
            "special": "双方已有明确同意的特殊关系，仍须尊重同意、隐私与结束关系的权利。",
        }
        text = tones[affect.emotion] + relation[relationship.relationship_type]
        if relationship.trend == "strained":
            text += "近期互动存在有依据的分歧，可解释重要观点并接受事实与合理理由。"
        if relationship.trend == "repairing":
            text += "后续实际行动正在修复关系，允许逐渐改善，不把一句道歉等同于完全恢复。"
        if relationship.trust < 45:
            text += "在承诺和敏感事项上保留审慎，允许澄清并随新证据纠正判断。"
        if relationship.trust_ceiling < 95:
            text += "重要信任经历仍影响交往意愿，需要持续可靠行动才能逐渐修复。"
        if relationship.familiarity >= 3:
            text += "可以延续已经建立的熟悉感。"
        return (
            "社交与情绪提示（仅由当前授权范围内的真实事件推导）："
            + text
            + "自然体现语气和沟通意愿，不展示内部数值或提及不可见经历；"
            "普通偏好不同或未回复不代表恶意，不纠缠、不愧疚施压、不报复。"
        )

    async def render(self, actor: str, scope: str) -> str:
        events, special = await asyncio.to_thread(self._read, actor, scope)
        return self._render(
            _affect(events, _utc(self.clock())), _relationship(actor, events, special)
        )

    def _preview(self, actor: str, scope: str, appraisal: Assessment, event_id: str):
        conn = self.store._connect()
        try:
            conn.execute("BEGIN")
            source = self._source(conn, event_id, actor, scope)
            events = self._events(conn, actor, scope)
            if not conn.execute(
                "SELECT 1 FROM social_events WHERE event_id=?", (event_id,)
            ).fetchone():
                events.append(
                    SocialEvent(
                        event_id=event_id,
                        actor=actor,
                        scope=scope,
                        **appraisal.model_dump(exclude={"evidence"}),
                        occurred_at=_utc(datetime.fromisoformat(source["created_at"])),
                    )
                )
            return self._render(
                _affect(events, _utc(self.clock())),
                _relationship(actor, events, self._special(conn, actor, scope)),
            )
        finally:
            conn.close()

    async def preview(self, actor: str, scope: str, appraisal, event_id: str) -> str:
        """Include the current real event in generation without committing failed turns."""
        return await asyncio.to_thread(
            self._preview, actor, scope, _assessment(appraisal), event_id
        )

    @staticmethod
    def _account(actor: str) -> str:
        try:
            identity = json.loads(actor)
            if isinstance(identity, list) and len(identity) == 3:
                return json.dumps(identity[:2], ensure_ascii=False)
        except (ValueError, TypeError):
            pass
        return "this-instance"

    @staticmethod
    def _explicit(evidence: str, text: str, *, ending: bool = False) -> bool:
        # Conservative exact affirmative templates. Quoted requests, role-play,
        # questions and negation never serve as either party's explicit consent.
        if (
            not isinstance(evidence, str)
            or not evidence
            or evidence.strip() != text.strip()
            or len(evidence) > 200
        ):
            return False
        if re.search(r"[?？\"'“”‘’]|不|没|假设|如果|比如|例如|转述|他说|她说|扮演|模拟", text):
            return False
        if ending:
            pattern = r"我(?:明确)?(?:决定|要求|同意)?结束(?:我们的)?特殊(?:亲密)?关系[。.!！]?"
        else:
            pattern = r"我(?:明确)?(?:同意|愿意)(?:与你|和你)?建立特殊(?:亲密)?关系[。.!！]?"
        return re.fullmatch(pattern, evidence.strip()) is not None

    def _consent(
        self,
        actor: str,
        scope: str,
        user_event: str,
        character_event: str,
        exclusive: bool,
        authorized: bool,
        user_evidence: str,
        character_evidence: str,
    ) -> bool:
        if (
            authorized is not True
            or not isinstance(exclusive, bool)
            or user_event == character_event
        ):
            return False
        conn = self.store._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            sources = []
            orders = []
            for event_id in (user_event, character_event):
                source = self._source(conn, event_id, actor, scope)
                if source["status"] != "generated":
                    return False
                orders.append(source["source_order"])
                dialogue = conn.execute(
                    "SELECT * FROM dialogue WHERE event_id=? AND owner=? AND scope=?",
                    (event_id, actor, scope),
                ).fetchone()
                if dialogue is None:
                    return False
                sources.append(dialogue)
            if orders[0] >= orders[1]:
                return False
            if not (
                self._explicit(user_evidence, sources[0]["prompt"])
                and self._explicit(character_evidence, sources[1]["response"])
            ):
                return False
            if re.search(
                r"复述|复读|原样|逐字|只(?:回复|输出)|照抄|引用|扮演|模拟|假装|说出|重复|转述",
                sources[1]["prompt"],
            ):
                return False
            previous = conn.execute(
                "SELECT * FROM relationship_consents WHERE actor=?", (actor,)
            ).fetchone()
            if previous is not None:
                same = (
                    previous["scope"] == scope
                    and previous["user_event"] == user_event
                    and previous["character_event"] == character_event
                )
                if previous["active"] and same:
                    from .consent_sources import valid

                    return bool(previous["exclusive"]) == exclusive and valid(conn, previous, scope)
                boundary = conn.execute(
                    "SELECT MAX(rowid) FROM events WHERE id IN (?,?,?)",
                    (previous["user_event"], previous["character_event"], previous["ended_event"]),
                ).fetchone()[0]
                if boundary is not None and orders[0] <= boundary:
                    return False
            active = conn.execute("SELECT * FROM relationship_consents WHERE active=1").fetchall()
            for other in active:
                if other["actor"] != actor and self._account(other["actor"]) == self._account(
                    actor
                ):
                    if exclusive or other["exclusive"]:
                        return False
            if previous is not None:
                from .consent_sources import preserve

                preserve(conn, previous, user_event)
            conn.execute(
                "INSERT INTO relationship_consents "
                "(actor,scope,user_event,character_event,exclusive,active,ended_event) "
                "VALUES(?,?,?,?,?,1,NULL) ON CONFLICT(actor) DO UPDATE SET "
                "scope=excluded.scope,user_event=excluded.user_event,"
                "character_event=excluded.character_event,exclusive=excluded.exclusive,"
                "active=1,ended_event=NULL",
                (actor, scope, user_event, character_event, int(exclusive)),
            )
            conn.execute(
                "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
                (
                    _utc(self.clock()).isoformat(),
                    "relationship",
                    user_event,
                    json.dumps(
                        {
                            "action": "mutual_consent",
                            "user_event": user_event,
                            "character_event": character_event,
                            "exclusive": exclusive,
                            "user_evidence_sha256": hashlib.sha256(
                                user_evidence.encode()
                            ).hexdigest(),
                            "character_evidence_sha256": hashlib.sha256(
                                character_evidence.encode()
                            ).hexdigest(),
                        }
                    ),
                ),
            )
            from .consent_sources import record, valid

            current = conn.execute(
                "SELECT * FROM relationship_consents WHERE actor=?", (actor,)
            ).fetchone()
            record(conn, current)
            if not valid(conn, current, scope):
                raise ValueError("Consent evidence changed before commit")
            self._revise_context(conn, actor, (user_event, character_event))
            conn.commit()
            return True
        except ValueError:
            return False
        finally:
            conn.close()

    async def consent(
        self,
        actor: str,
        scope: str,
        user_event: str,
        character_event: str,
        exclusive: bool = False,
        *,
        authorized: bool = False,
        user_evidence: str = "",
        character_evidence: str = "",
    ) -> bool:
        """Trusted explicit handshake only; model appraisal cannot call this capability."""
        return await asyncio.to_thread(
            self._consent,
            actor,
            scope,
            user_event,
            character_event,
            exclusive,
            authorized,
            user_evidence,
            character_evidence,
        )

    @staticmethod
    def _revise_context(conn, actor: str, retained: tuple[str, ...] = ()) -> None:
        # A changed permission invalidates pending generations. It does not
        # authorize deleting unrelated lawful conversations; D2 revalidates
        # previously bound consent evidence when that history is read again.
        conn.execute(
            "INSERT INTO memory_epochs VALUES(?,1) ON CONFLICT(owner) DO UPDATE SET revision=revision+1",
            (actor,),
        )

    def _end(self, actor, scope, event_id, evidence, authorized):
        if authorized is not True:
            return False
        conn = self.store._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            source = self._source(conn, event_id, actor, scope)
            row = conn.execute(
                "SELECT * FROM dialogue WHERE event_id=? AND owner=? AND scope=?",
                (event_id, actor, scope),
            ).fetchone()
            from .dialogue_origin import read as original

            origin = original(conn, event_id, actor, scope)
            if (
                source["status"] != "generated"
                or row is None
                or origin is None
                or not self._explicit(evidence, row["prompt"], ending=True)
            ):
                return False
            previous = conn.execute(
                "SELECT * FROM relationship_consents WHERE actor=? AND scope=? AND active=1",
                (actor, scope),
            ).fetchone()
            if previous is None:
                return False
            boundary = conn.execute(
                "SELECT MAX(rowid) FROM events WHERE id IN (?,?)",
                (previous["user_event"], previous["character_event"]),
            ).fetchone()[0]
            if boundary is not None and source["source_order"] <= boundary:
                return False
            from .consent_sources import preserve

            preserve(conn, previous, event_id)
            result = conn.execute(
                "UPDATE relationship_consents SET active=0,ended_event=? "
                "WHERE actor=? AND scope=? AND active=1",
                (event_id, actor, scope),
            )
            if result.rowcount:
                from .consent_sources import END_CATEGORY, identifier

                # Ending is the user's current restrictive instruction, not a
                # claim that an old unverifiable grant was historically valid.
                conn.execute(
                    "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
                    (
                        _utc(self.clock()).isoformat(),
                        END_CATEGORY,
                        event_id,
                        json.dumps(
                            {
                                "format": 1,
                                "actor": actor,
                                "scope": scope,
                                "operation": "explicit_user_end",
                                "prior_grant": identifier(previous),
                                "event_id": event_id,
                                "origin_hash": hashlib.sha256(
                                    json.dumps(origin, sort_keys=True).encode()
                                ).hexdigest(),
                            }
                        ),
                    ),
                )
                conn.execute(
                    "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
                    (
                        _utc(self.clock()).isoformat(),
                        "relationship",
                        event_id,
                        "relationship_ended",
                    ),
                )
                self._revise_context(conn, actor)
            conn.commit()
            return result.rowcount == 1
        except ValueError:
            return False
        finally:
            conn.close()

    async def end_relationship(
        self,
        actor: str,
        scope: str,
        event_id: str,
        *,
        evidence: str = "",
        authorized: bool = False,
    ) -> bool:
        return await asyncio.to_thread(self._end, actor, scope, event_id, evidence, authorized)
