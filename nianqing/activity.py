"""Bounded internal autonomy, driven only by the host's existing scheduler.

SQLite owns plans, budgets and outcomes. The model can propose one candidate;
it cannot select identities, execute tools or declare that an action succeeded.
"""

import asyncio
import hashlib
import json
import re
from collections.abc import Awaitable, Callable
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import planning_sources, queued_reads
from .goals import CLOSED, LEVELS, GoalDraft, GoalService, GoalState
from .memory import MemoryContextChanged, MemoryStore, ambiguous_statement, tokenize
from .memory_versions import capture, classify_statement
from .timeline import Timeline, to_utc

INTERNAL_OWNER = "@nianqing"
INTERNAL_SCOPE = "@internal"
ALLOWED = {
    "review",
    "consolidate",
    "reflect",
    "advance_goal",
    "develop_interest",
    "plan_research",
    "plan_social",
    "pause_goal",
    "cancel_goal",
    "replan_goal",
    "rest",
}
TOPICS = {
    "天文": "天文学",
    "星系": "天文学",
    "宇宙": "天文学",
    "绘画": "绘画",
    "编程": "编程",
    "音乐": "音乐",
    "植物": "植物学",
    "历史": "历史",
}


class ActivityProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    kind: str = Field(min_length=1, max_length=60)
    reason: str = Field(min_length=1, max_length=300)
    goal_id: str | None = Field(default=None, max_length=200)
    topic: str = Field(default="", max_length=100)
    title: str = Field(default="", max_length=200)
    priority: int = Field(default=50, ge=0, le=100)
    evidence_ids: list[str] = Field(default_factory=list, max_length=16)

    @field_validator("evidence_ids")
    @classmethod
    def unique(cls, values):
        return list(dict.fromkeys(values))


class ActivityContext(dict):
    """Planner data plus a RAM-only read guard excluded from JSON serialization."""

    def __init__(self, values, recalled):
        super().__init__(values)
        self.recalled = recalled


class ActivityEngine:
    def __init__(self, settings, store, memory, persona, social, goals=None, clock=None):
        self.settings, self.store = settings, store
        self.memory, self.persona, self.social = memory, persona, social
        self.clock = clock or (lambda: datetime.now(UTC))
        self.goals = goals or GoalService(store, clock=lambda: self.clock())
        self.timeline = Timeline(store, settings.timezone, clock=lambda: self.clock())
        self.planner: Callable[[str], Awaitable[str]] | None = None
        self.run_id: str | None = None
        self._lock = asyncio.Lock()
        self._execution_lock = asyncio.Lock()
        self._closing = False
        self._current_activity_id = None
        self._current_activity_event_id = None
        self._execution_persona = None
        self._execution_child_domains = {}

    def now(self):
        return to_utc(self.clock())

    async def _db(self, operation):
        def run():
            conn = self.store._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                result = operation(conn)
                conn.commit()
                return result
            except BaseException:
                conn.rollback()
                raise
            finally:
                conn.close()

        return await asyncio.to_thread(run)

    async def start(self, run_id):
        self.run_id, self._closing = run_id, False
        return await self.timeline.recover(run_id)

    async def close(self):
        self._closing = True
        async with self._lock:
            if self.run_id is not None:
                if await self._db(lambda conn: self._owns_runtime(conn)):
                    try:
                        await self.timeline.stop(self.run_id)
                    except ValueError:
                        pass
                self.run_id = None

    def _owns_runtime(self, conn, expected=None):
        row = conn.execute("SELECT run_id,stopped_at FROM runtime_state WHERE id=1").fetchone()
        return (
            row is not None
            and row["run_id"] == (expected or self.run_id)
            and row["stopped_at"] is None
        )

    def _run_guard(self, conn, expected=None):
        return (
            not self._closing
            and self.settings.enabled
            and self.settings.autonomy_enabled
            and self._owns_runtime(conn, expected)
            and not conn.execute("SELECT halted FROM runtime_state WHERE id=1").fetchone()[0]
        )

    def _transaction_guard(self, *, child_domains=None):
        activity_id, run_id = self._current_activity_id, self.run_id
        event_id = self._current_activity_event_id

        def guard(conn):
            row = conn.execute("SELECT * FROM activities WHERE id=?", (activity_id,)).fetchone()
            return (
                self._run_guard(conn, run_id)
                and row is not None
                and row["status"] == "running"
                and self._execution_controls_valid(conn, row, child_domains)
                and self._queued_valid(
                    conn,
                    row["owner"],
                    row["scope"],
                    row["payload"],
                    goal_updates={row["goal_id"]: event_id}
                    if row["goal_id"] and event_id
                    else None,
                )
            )

        return guard

    def _execution_controls_valid(self, conn, row, child_domains=None):
        # This runs inside the actual writer's BEGIN IMMEDIATE transaction,
        # closing the read/check/write window without re-signing old sources.
        if self._execution_persona is not None:
            from .persona import PersonaService

            current = PersonaService.project_in_connection(conn, row["owner"], row["scope"])
            if planning_sources.digest(current) != planning_sources.digest(self._execution_persona):
                return False
        for parent, expected in (
            child_domains if child_domains is not None else self._execution_child_domains
        ).items():
            current = {
                item["id"]
                for item in conn.execute(
                    "SELECT id FROM goals WHERE parent_id=? AND owner=? AND scope=? LIMIT 129",
                    (parent, row["owner"], row["scope"]),
                )
            }
            if len(current) > 128 or current != expected:
                return False
        return True

    def _queued_valid(self, conn, owner, scope, payload, *, goal_updates=None):
        # Only new internal activities carry the complete planning input proof.
        # Literal P5 message receipts keep their separate, unchanged semantics.
        try:
            value = json.loads(payload) if isinstance(payload, str) else payload
            if not isinstance(value, dict) or planning_sources.KEY not in value:
                return False
        except (ValueError, TypeError):
            return False
        return queued_reads.validate(
            conn, owner, scope, value, self.settings, goal_updates=goal_updates
        )

    async def _guarded(self, operation, *args, **kwargs):
        guard = self._transaction_guard()
        target = getattr(operation, "__self__", None)
        name = getattr(operation, "__name__", None)
        child_parent = None
        if (
            target is self.goals
            and name == "create"
            and args[2].parent_id in self._execution_child_domains
        ):
            owner, scope, draft, event_id = args
            child_parent = draft.parent_id
            expected = set(self._execution_child_domains[child_parent])
            first = True
            strict = guard

            def guard(conn):
                nonlocal first
                if first:
                    first = False
                    return strict(conn)
                rows = conn.execute(
                    "SELECT * FROM goals WHERE parent_id=? AND owner=? AND scope=? LIMIT 129",
                    (child_parent, owner, scope),
                ).fetchall()
                actual = {row["id"] for row in rows}
                new_ids = actual - expected
                if not expected <= actual or len(new_ids) != 1:
                    return False
                row = next(row for row in rows if row["id"] in new_ids)
                state = GoalService._state(row)
                if (
                    state.source_event != event_id
                    or state.status != "pending"
                    or state.progress != 0
                    or any(
                        getattr(state, field) != getattr(draft, field)
                        for field in GoalDraft.model_fields
                    )
                    or not GoalService._visible(conn, row)
                ):
                    return False
                domains = {**self._execution_child_domains, child_parent: actual}
                return self._transaction_guard(child_domains=domains)(conn)

        result = await operation(*args, **kwargs, guard=guard)
        if (
            result
            and target is self.persona
            and name == "change"
            and self._execution_persona is not None
        ):
            from .persona import EvolvingPersona, ShortTermPersona

            layer, field, values = args[:3]
            model = {"evolving": EvolvingPersona, "short_term": ShortTermPersona}[layer]
            normalized = getattr(model.model_validate({field: values}), field)
            self._execution_persona[layer][field] = list(normalized)
        if child_parent and result:
            self._execution_child_domains[child_parent].add(result.id)
        return result

    async def _permitted(self):
        if (
            self._closing
            or not self.run_id
            or not self.settings.enabled
            or not self.settings.autonomy_enabled
        ):
            return False
        return await self._db(self._run_guard)

    async def halt(self):
        now = self.now().isoformat()

        def stop(conn):
            conn.execute("UPDATE runtime_state SET halted=1 WHERE id=1")
            conn.execute(
                "UPDATE activities SET status='cancelled',finished_at=?,result=? WHERE status IN ('pending','running')",
                (now, json.dumps({"status": "cancelled", "reason": "emergency_stop"})),
            )
            conn.execute(
                "UPDATE qq_requests SET status='unknown',updated_at=? WHERE status='processing'",
                (now,),
            )
            conn.execute(
                "UPDATE qq_operations SET status='unknown',finished_at=?,result=? WHERE status='running'",
                (now, '{"status":"unknown","error":"emergency_stop_delivery_unconfirmed"}'),
            )
            conn.execute(
                "UPDATE qq_operations SET status='cancelled',finished_at=?,result=? WHERE status='pending'",
                (now, '{"status":"cancelled","error":"emergency_stop"}'),
            )
            conn.execute(
                "INSERT INTO audit(at,category,outcome) VALUES(?,?,?)",
                (now, "autonomy", "emergency_stop"),
            )
            conn.execute(
                "INSERT INTO audit(at,category,outcome) VALUES(?,?,?)",
                (now, "qq:decision", "halted_pending_operations_cancelled"),
            )

        await self._db(stop)

    async def resume(self):
        await self._db(
            lambda conn: conn.execute("UPDATE runtime_state SET halted=0 WHERE id=1").rowcount
        )

    async def cancel(self, activity_id, owner, scope):
        now = self.now().isoformat()
        return bool(
            await self._db(
                lambda conn: (
                    conn.execute(
                        "UPDATE activities SET status='cancelled',finished_at=?,result=? WHERE id=? AND owner=? AND scope=? AND status IN ('pending','running')",
                        (
                            now,
                            '{"status":"cancelled","reason":"user_cancelled"}',
                            activity_id,
                            owner,
                            scope,
                        ),
                    ).rowcount
                )
            )
        )

    async def observe_chat(self, event_id, owner, scope, statement):
        if not self.settings.autonomy_enabled:
            return
        # An initial curiosity is temporary; a stable interest still needs repeated evidence.
        if (
            ambiguous_statement(statement)
            or not re.search(r"我(?:对|想学习|想研究|想了解|喜欢)|我的目标", statement)
            or re.search(
                r"假设|扮演|虚构|他说|她说|不感兴趣|没兴趣|不喜欢|讨厌|不想学|[“”？?]", statement
            )
        ):
            return
        topic = next((value for word, value in TOPICS.items() if word in statement), None)
        if topic is None:
            match = re.search(
                r"我对([^，。！？\n]{1,30}?)感兴趣|我想(?:学习|研究|了解)([^，。！？\n]{1,30})|我喜欢([^，。！？\n]{1,25})",
                statement,
            )
            topic = (
                next((value.strip() for value in match.groups() if value), None) if match else None
            )
        if topic is None:
            return

        def record(conn):
            if not self._owns_runtime(conn):
                return
            source = conn.execute(
                "SELECT * FROM events WHERE id=? AND actor=? AND scope=? AND status='generated'",
                (event_id, owner, scope),
            ).fetchone()
            if source is None:
                return
            memory = next(
                (
                    row
                    for row in conn.execute(
                        "SELECT id,content,source_event FROM memories WHERE owner=? AND scope=? AND epistemic IN ('reported','observed') ORDER BY (source_event=?) DESC,updated_at DESC",
                        (owner, scope, event_id),
                    )
                    if (
                        row["source_event"] == event_id
                        or row["content"].strip(" 。！!\n") == statement.strip(" 。！!\n")
                    )
                    and (
                        topic in row["content"]
                        or any(
                            word in row["content"] and value == topic
                            for word, value in TOPICS.items()
                        )
                    )
                ),
                None,
            )
            if memory is None:
                memory_id = uuid4().hex
                text = statement[:1500]
                conn.execute(
                    "INSERT OR IGNORE INTO persons VALUES(?,?)", (owner, source["created_at"])
                )
                conn.execute(
                    "INSERT INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        memory_id,
                        owner,
                        scope,
                        scope,
                        "recent_event",
                        "interest:" + hashlib.sha256(event_id.encode()).hexdigest(),
                        text,
                        text,
                        event_id,
                        0.8,
                        "reported",
                        source["created_at"],
                        self.now().isoformat(),
                        tokenize(text),
                    ),
                )
                capture(
                    conn,
                    memory_id,
                    writer="activity.observe_chat",
                    source_kind=classify_statement(text),
                )
            else:
                memory_id = memory[0]
            conn.execute(
                "INSERT OR IGNORE INTO activity_triggers VALUES(?,?,?,?,?,NULL)",
                (event_id, owner, scope, topic, memory_id),
            )

        await self._db(record)

    async def context(self, owner, scope, trigger="timer"):
        auxiliary = await self.memory.auxiliary_snapshot(owner, scope)
        recalled = await self.memory.prepare(
            owner,
            scope,
            "兴趣 目标 近期经历 研究",
            limit=12,
            turns=self.settings.context_turns,
            chars=self.settings.context_max_chars,
        )
        persona = await self.persona.project(owner, scope)
        if self.settings.affect_enabled:
            emotion = await self.social.emotion(now=self.now(), owner=owner, scope=scope)
            relation = await self.social.relationship(owner, scope)
        else:
            from .social import _affect, _relationship

            emotion, relation = _affect([], self.now()), _relationship(owner, [], False)
        goals = sorted(
            await self.goals.list(owner, scope, include_closed=True),
            key=lambda g: (g.status in CLOSED, -g.priority, -LEVELS.index(g.level)),
        )[:12]
        seeds = await self._db(
            lambda conn: [
                r[0]
                for r in conn.execute(
                    "SELECT memory_id FROM activity_triggers WHERE owner=? AND scope=? ORDER BY rowid DESC LIMIT 16",
                    (owner, scope),
                )
                if r[0]
            ]
        )
        seen_events = await self._db(
            lambda conn: [
                r[0]
                for r in conn.execute(
                    "SELECT event_id FROM activity_triggers WHERE owner=? AND scope=? AND processed_at IS NULL ORDER BY rowid DESC LIMIT 16",
                    (owner, scope),
                )
            ]
        )

        def current_source(conn, identifier):
            from .memory_recall import RecallView

            view = RecallView(conn, owner, scope, self.settings)
            if not view.visible(identifier):
                return None
            return dict(view.memory(identifier)), view.snapshot(identifier)

        for mid in seeds:
            if mid not in {m["id"] for m in recalled.memories}:
                checked = await self._db(
                    lambda conn, identifier=mid: current_source(conn, identifier)
                )
                if checked is not None:
                    source, binding = checked
                    recalled.recall_state["memories"][mid] = binding
                    recalled.memories.append(
                        {
                            key: source[key]
                            for key in (
                                "id",
                                "kind",
                                "key",
                                "content",
                                "source_event",
                                "confidence",
                                "epistemic",
                                "occurred_at",
                            )
                        }
                    )
        for goal in goals:
            for memory_id in goal.evidence_ids:
                if memory_id not in {m["id"] for m in recalled.memories}:
                    checked = await self._db(lambda conn, mid=memory_id: current_source(conn, mid))
                    if checked is not None:
                        extra, binding = checked
                        recalled.recall_state["memories"][memory_id] = binding
                        recalled.memories.append(
                            {
                                k: extra[k]
                                for k in (
                                    "id",
                                    "kind",
                                    "key",
                                    "content",
                                    "source_event",
                                    "confidence",
                                    "epistemic",
                                    "occurred_at",
                                )
                            }
                        )
        required = [*seeds, *[mid for goal in goals for mid in goal.evidence_ids]]
        recalled.memories = sorted(
            recalled.memories,
            key=lambda m: (
                m["id"] not in required,
                required.index(m["id"]) if m["id"] in required else 0,
            ),
        )[:16]
        recalled.recall_state["memories"] = {
            mid: binding
            for mid, binding in recalled.recall_state["memories"].items()
            if mid in {row["id"] for row in recalled.memories}
        }
        completed, seen_events, completed_proofs, trigger_proofs = await self._db(
            lambda conn: planning_sources.extras(conn, owner, scope, seen_events, self.settings)
        )
        now = self.now()
        emotion_data = emotion.model_dump(mode="json")
        emotion_data["event_ids"] = emotion_data["event_ids"][-16:]
        relationship_data = relation.model_dump(mode="json")
        relationship_data["history"] = relationship_data["history"][-12:]
        relationship_data["important_events"] = relationship_data["important_events"][-12:]
        # Planner/social consumers use these same sources, but JSON receives
        # only the original public snapshot, never this RAM read certificate.
        recalled.persona_prompt = json.dumps(persona, ensure_ascii=False)
        recalled.social_prompt = json.dumps([emotion_data, relationship_data], ensure_ascii=False)
        recalled.activity_prompt = json.dumps(
            [g.model_dump(mode="json") for g in goals], ensure_ascii=False
        )
        try:
            if auxiliary is None or auxiliary["mode"] != "normal":
                raise MemoryContextChanged
            await self.memory.bind_auxiliary(owner, scope, recalled, auxiliary)
        except MemoryContextChanged:
            from .dialogue_reads import auxiliary_projection

            # Retain raw state for trusted inspection, but no model/queue may
            # consume an unverified derived projection, including old goals.
            recalled.auxiliary_receipt = {
                "manifest": None,
                "projection": auxiliary_projection(recalled),
            }
        snapshot = ActivityContext(
            {
                "persona": persona,
                "memories": recalled.memories,
                "history": recalled.history,
                "emotion": emotion_data,
                "relationship": relationship_data,
                "goals": [g.model_dump(mode="json") for g in goals],
                "interests": persona.get("evolving", {}).get("interests", [])
                + persona.get("short_term", {}).get("temporary_interests", []),
                "time": {
                    "utc": now.isoformat(),
                    "local": self.timeline.local_time(now).isoformat(),
                    "timezone": self.settings.timezone,
                },
                "trigger": trigger,
                "activity_history": completed,
                "privacy_revision": recalled.epoch,
                "event_ids": seen_events,
            },
            recalled,
        )
        try:
            recalled.planning_inputs = await self._db(
                lambda conn: planning_sources.freeze(
                    conn,
                    owner,
                    scope,
                    snapshot,
                    recalled,
                    (completed_proofs, trigger_proofs),
                    self.settings,
                )
            )
        except ValueError:
            # Public state may still be inspected, but cannot become model or
            # queued input without a complete, newly observed source receipt.
            recalled.planning_inputs = None
        return snapshot

    async def _context_current(self, owner, scope, snapshot):
        recalled = getattr(snapshot, "recalled", None)
        return recalled is not None and await self._db(
            lambda conn: (
                self.memory._context_valid(conn, owner, scope, recalled)
                and planning_sources.context_valid(conn, owner, scope, snapshot, self.settings)
            )
        )

    async def render(self, owner, scope):
        goals = await self.goals.list(owner, scope)
        if not goals:
            return ""
        return "当前场景的真实内部目标（计划不是已执行知识或外部操作）：\n" + json.dumps(
            [
                {"title": g.title, "level": g.level, "status": g.status, "progress": g.progress}
                for g in goals[:6]
            ],
            ensure_ascii=False,
        )

    async def _choose_scope(self, event_id):
        def choose(conn):
            if not self._owns_runtime(conn):
                return {"owner": INTERNAL_OWNER, "scope": INTERNAL_SCOPE, "topic": ""}
            row = None
            now = self.now().isoformat()
            conn.execute(
                "UPDATE activities SET status='expired',finished_at=?,result=? WHERE status='pending' AND expires_at<=?",
                (now, '{"status":"not_executed","reason":"expired"}', now),
            )
            conn.execute(
                "UPDATE activities SET status='cancelled',finished_at=? WHERE status='pending' AND goal_id IN (SELECT id FROM goals WHERE status IN ('paused','cancelled','failed','completed'))",
                (now,),
            )
            queued = conn.execute(
                "SELECT id,owner,scope FROM activities WHERE status='pending' AND due_at<=? ORDER BY due_at,rowid LIMIT 1",
                (now,),
            ).fetchone()
            if queued:
                return {**dict(queued), "topic": "", "activity_id": queued["id"]}
            if event_id:
                row = conn.execute(
                    "SELECT event_id,owner,scope,topic,memory_id FROM activity_triggers WHERE event_id=? AND processed_at IS NULL",
                    (event_id,),
                ).fetchone()
                if row is None:
                    row = conn.execute(
                        "SELECT actor AS owner,scope,'' AS topic FROM events WHERE id=? AND status='generated'",
                        (event_id,),
                    ).fetchone()
                if row is not None:
                    return dict(row)
            if row is None:
                row = conn.execute(
                    "SELECT event_id,owner,scope,topic,memory_id FROM activity_triggers WHERE processed_at IS NULL ORDER BY rowid LIMIT 1"
                ).fetchone()
            if row is not None:
                return dict(row)
            goal = conn.execute(
                "SELECT owner,scope,interest AS topic FROM goals WHERE status IN ('pending','in_progress','paused') ORDER BY (status='paused'),priority DESC,created_at LIMIT 1"
            ).fetchone()
            return (
                dict(goal)
                if goal
                else {"owner": INTERNAL_OWNER, "scope": INTERNAL_SCOPE, "topic": ""}
            )

        return await self._db(choose)

    async def _decision(
        self, owner, scope, trigger, proposal, reason, executed=False, activity_id=None, evidence=()
    ):
        now = self.now().isoformat()

        def record(conn):
            if not self._owns_runtime(conn):
                return
            if evidence and not GoalService._evidence(conn, list(evidence), owner, scope):
                conn.execute(
                    "INSERT INTO audit(at,category,outcome) VALUES(?,?,?)",
                    (now, "activity_decision", "source_withdrawn"),
                )
                return
            conn.execute(
                "INSERT INTO activity_decisions VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    uuid4().hex,
                    now,
                    owner,
                    scope,
                    trigger,
                    proposal.kind,
                    reason[:300],
                    int(executed),
                    activity_id,
                    None,
                    json.dumps(list(evidence)),
                ),
            )
            conn.execute(
                "INSERT INTO audit(at,category,outcome) VALUES(?,?,?)",
                (now, "activity_decision", reason[:300]),
            )

        await self._db(record)

    async def _reserve(self, model=False):
        now = self.now()
        day = self.timeline.local_time(now).date().isoformat()

        def reserve(conn):
            if not self._run_guard(conn):
                return False
            conn.execute("INSERT OR IGNORE INTO activity_budget(day) VALUES(?)", (day,))
            row = conn.execute("SELECT * FROM activity_budget WHERE day=?", (day,)).fetchone()
            if model:
                if row["model_calls"] >= self.settings.activity_model_daily_limit:
                    return False
                conn.execute(
                    "UPDATE activity_budget SET model_calls=model_calls+1 WHERE day=?", (day,)
                )
                return True
            latest = conn.execute("SELECT MAX(last_wake_at) FROM activity_budget").fetchone()[0]
            if (
                latest
                and (now - to_utc(datetime.fromisoformat(latest))).total_seconds()
                < self.settings.activity_interval_minutes * 60
            ):
                return False
            if row["actions"] >= self.settings.activity_daily_limit:
                return False
            conn.execute(
                "UPDATE activity_budget SET actions=actions+1,last_wake_at=? WHERE day=?",
                (now.isoformat(), day),
            )
            return True

        return await self._db(reserve)

    def _default(self, snapshot, topic):
        goals = snapshot["goals"]
        meaningful = [
            m for m in snapshot["memories"] if m["kind"] not in ("self_experience", "summary")
        ]
        ids = [
            m["id"]
            for m in snapshot["memories"]
            if topic
            and (
                topic in m["content"]
                or any(value == topic and word in m["content"] for word, value in TOPICS.items())
            )
        ][:16]
        today = self.timeline.local_time(self.now()).date()
        done = {
            a["kind"]
            for a in snapshot.get("activity_history", [])
            if self.timeline.local_time(datetime.fromisoformat(a["finished_at"])).date() == today
        }
        mood = snapshot["emotion"]
        relation = snapshot["relationship"]
        if (
            (mood["emotion"] in ("sadness", "anger", "worry") and mood["intensity"] > 0.15)
            or relation["trust"] < 45
        ) and "reflect" not in done:
            return ActivityProposal(
                kind="reflect",
                reason="重要情绪或关系经历尚未缓和，先检查依据和自身判断。",
                evidence_ids=[m["id"] for m in snapshot["memories"][:8]],
            )
        if (
            topic
            and ids
            and (
                not any(g["status"] not in CLOSED for g in goals)
                or (
                    len({m["source_event"] for m in snapshot["memories"] if m["id"] in ids}) >= 3
                    and topic not in snapshot["persona"]["evolving"].get("interests", [])
                )
            )
            and "develop_interest" not in done
        ):
            return ActivityProposal(
                kind="develop_interest",
                reason="真实交流引起初步好奇，先形成有来源的研究计划。",
                topic=topic,
                evidence_ids=ids,
            )
        active = [g for g in goals if g["status"] in ("pending", "in_progress")]
        if active:
            # Expand a single next level, then verify only internal planning work.
            target = max(active, key=lambda g: LEVELS.index(g["level"]))
            return ActivityProposal(
                kind="advance_goal",
                reason="依据现有目标和资料推进一个可验证的内部步骤。",
                goal_id=target["id"],
                topic=target["interest"],
                evidence_ids=target["evidence_ids"],
            )
        replannable = [
            g for g in goals if g["status"] == "paused" and "needs_search" not in g["conditions"]
        ]
        if replannable:
            return ActivityProposal(
                kind="replan_goal",
                reason="恢复后目标仍有效，明确重新安排而不重放旧活动。",
                goal_id=replannable[0]["id"],
                evidence_ids=replannable[0]["evidence_ids"],
            )
        kind = "rest"
        if not meaningful and not goals and snapshot.get("activity_history"):
            return ActivityProposal(
                kind="rest", reason="没有新的外部经历或可推进目标，不重复整理自身的活动回执。"
            )
        if (
            relation["relationship_type"] in ("friend", "close_friend", "special")
            and mood["emotion"] in ("joy", "warmth")
            and "plan_social" not in done
        ):
            kind = "plan_social"
        elif snapshot["persona"]["short_term"].get("focus") and "plan_research" not in done:
            kind = "plan_research"
        elif len(meaningful) >= 2 and "consolidate" not in done:
            kind = "consolidate"
        elif "review" not in done:
            kind = "review"
        return ActivityProposal(
            kind=kind,
            reason="根据真实近期经历、当前状态与资源选择一次内部整理。",
            evidence_ids=[
                m["id"] for m in (meaningful if kind == "consolidate" else snapshot["memories"])[:8]
            ],
        )

    async def enqueue(
        self,
        owner,
        scope,
        proposal,
        source_event=None,
        due_at=None,
        expires_at=None,
        *,
        read_context=None,
    ):
        proposal = ActivityProposal.model_validate(
            proposal.model_dump() if isinstance(proposal, ActivityProposal) else proposal
        )
        if proposal.kind not in ALLOWED or proposal.kind == "rest":
            raise ValueError("Unsupported internal activity")
        now = self.now()
        due = to_utc(due_at or now)
        expires = to_utc(expires_at or due + timedelta(hours=2))
        if expires <= due:
            raise ValueError("Expiry must follow the due time")
        snapshot = await self.context(owner, scope)
        if not set(proposal.evidence_ids) <= set(m["id"] for m in snapshot["memories"]):
            raise ValueError("Activity evidence is not visible")
        if proposal.goal_id and proposal.goal_id not in {goal["id"] for goal in snapshot["goals"]}:
            raise ValueError("Goal was not part of this activity's verified inputs")
        # All materials read by a planner/executor become deletion dependencies,
        # even when a model omitted them from its own citations.
        proposal = ActivityProposal.model_validate(
            {
                **proposal.model_dump(),
                "evidence_ids": list(
                    dict.fromkeys(
                        [*proposal.evidence_ids, *[m["id"] for m in snapshot["memories"]]]
                    )
                )[:16],
            }
        )
        key = hashlib.sha256(
            json.dumps(
                [
                    owner,
                    scope,
                    self.timeline.local_time(due).date().isoformat(),
                    proposal.kind,
                    proposal.goal_id,
                    proposal.topic,
                ],
                ensure_ascii=False,
            ).encode()
        ).hexdigest()

        def insert(conn):
            if not self._run_guard(conn):
                raise ValueError("Runtime cannot accept new activities")
            for recalled in (snapshot.recalled, read_context):
                if recalled is not None and not self.memory._context_valid(
                    conn, owner, scope, recalled
                ):
                    raise MemoryContextChanged
            old = conn.execute("SELECT id FROM activities WHERE dedup_key=?", (key,)).fetchone()
            if old:
                return old[0]
            payload = proposal.model_dump()
            payload[queued_reads.KEY] = queued_reads.bind(
                conn,
                owner,
                scope,
                contexts=(snapshot.recalled, read_context),
                evidence=proposal.evidence_ids,
                settings=self.settings,
            )
            payload[planning_sources.KEY] = planning_sources.bind(
                conn, owner, scope, (snapshot.recalled, read_context), self.settings
            )
            if not self._queued_valid(conn, owner, scope, payload):
                raise MemoryContextChanged
            if (
                conn.execute("SELECT count(*) FROM activities WHERE status='pending'").fetchone()[0]
                >= 24
            ):
                raise ValueError("Pending activity limit")
            activity_id = uuid4().hex
            conn.execute(
                "INSERT INTO activities VALUES(?,?,?,?,?,'pending',?,?,?,NULL,NULL,?,?,?,?,?,?)",
                (
                    activity_id,
                    owner,
                    scope,
                    proposal.kind,
                    proposal.goal_id,
                    now.isoformat(),
                    due.isoformat(),
                    expires.isoformat(),
                    source_event,
                    json.dumps(proposal.evidence_ids),
                    json.dumps(payload, ensure_ascii=False),
                    "{}",
                    proposal.reason,
                    key,
                ),
            )
            return activity_id

        return await self._db(insert)

    async def _ack_event(self, event_id):
        if event_id is None:
            return

        def acknowledge(conn):
            if self._run_guard(conn):
                conn.execute(
                    "UPDATE activity_triggers SET processed_at=? WHERE event_id=? AND processed_at IS NULL",
                    (self.now().isoformat(), event_id),
                )

        await self._db(acknowledge)

    async def wake(self, trigger="timer", event_id=None):
        async with self._lock:
            target = await self._choose_scope(event_id)
            owner, scope = target["owner"], target["scope"]
            blank = ActivityProposal(kind="rest", reason="等待合适条件。")
            if not await self._permitted():
                await self._decision(owner, scope, trigger, blank, "disabled_or_halted")
                return {"status": "deferred", "reason": "disabled_or_halted"}
            await self.timeline.touch(self.run_id)
            if not await self._reserve():
                await self._decision(owner, scope, trigger, blank, "frequency_or_daily_budget")
                return {"status": "deferred", "reason": "frequency_or_daily_budget"}
            snapshot = await self.context(owner, scope, trigger)
            if target.get("activity_id"):
                result = await self._execute(target["activity_id"])
                await self._decision(
                    owner,
                    scope,
                    trigger,
                    blank,
                    result["status"],
                    result["status"] == "completed",
                    target["activity_id"],
                    [m["id"] for m in snapshot["memories"]],
                )
                return result
            proposal = self._default(snapshot, target.get("topic", ""))
            if not await self._context_current(owner, scope, snapshot):
                await self._decision(owner, scope, trigger, blank, "source_revision_changed")
                return {"status": "deferred", "reason": "source_revision_changed"}
            if self.settings.llm_activity_planning:
                if self.planner is None or not await self._reserve(model=True):
                    await self._decision(
                        owner, scope, trigger, blank, "model_budget_or_provider_unavailable"
                    )
                    return {"status": "deferred", "reason": "model_budget_or_provider_unavailable"}
                try:
                    async with asyncio.timeout(self.settings.activity_max_runtime_seconds):
                        raw = await self.planner(json.dumps(snapshot, ensure_ascii=False))
                    if not isinstance(raw, str) or len(raw) > 10000:
                        raise ValueError("Invalid planner size")
                    proposal = ActivityProposal.model_validate_json(raw)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    await self._decision(owner, scope, trigger, blank, "planner_failed_or_invalid")
                    return {"status": "deferred", "reason": "planner_failed_or_invalid"}
            evidence = [m["id"] for m in snapshot["memories"]]
            if not await self._permitted():
                await self._decision(
                    owner, scope, trigger, proposal, "halted_during_planning", evidence=evidence
                )
                return {"status": "deferred", "reason": "halted_during_planning"}
            if (
                await self._db(lambda conn: MemoryStore._epoch(conn, owner))
                != snapshot["privacy_revision"]
            ) or not await self._context_current(owner, scope, snapshot):
                await self._decision(owner, scope, trigger, blank, "source_revision_changed")
                return {"status": "deferred", "reason": "source_revision_changed"}
            if proposal.kind not in ALLOWED or not set(proposal.evidence_ids) <= set(evidence):
                await self._decision(
                    owner, scope, trigger, proposal, "permission_denied", evidence=evidence
                )
                return {"status": "denied", "reason": "permission_denied"}
            if proposal.kind == "rest":
                await self._decision(
                    owner, scope, trigger, proposal, "chosen_rest", evidence=evidence
                )
                await self._ack_event(target.get("event_id"))
                return {"status": "rest", "reason": "chosen_rest"}
            try:
                activity_id = await self.enqueue(
                    owner, scope, proposal, read_context=snapshot.recalled
                )
                result = await self._execute(activity_id)
            except asyncio.CancelledError:
                raise
            except MemoryContextChanged:
                await self._decision(owner, scope, trigger, blank, "source_revision_changed")
                return {"status": "deferred", "reason": "source_revision_changed"}
            except Exception:
                await self._decision(
                    owner, scope, trigger, proposal, "execution_failed", evidence=evidence
                )
                return {"status": "failed", "reason": "execution_failed"}
            await self._decision(
                owner,
                scope,
                trigger,
                proposal,
                result["status"],
                result["status"] == "completed",
                activity_id,
                evidence,
            )
            if result["status"] == "completed":
                await self._ack_event(target.get("event_id"))
            return result

    async def _event(self, owner, scope):
        event_id = "activity:" + uuid4().hex
        now = self.now().isoformat()

        def insert(conn):
            from .activity_sources import record

            if not self._transaction_guard()(conn):
                raise ValueError("Activity no longer owns runtime")
            conn.execute(
                "INSERT INTO events VALUES(?,?,?,'generated',?,?,?)",
                (event_id, scope, owner, now, now, self.run_id),
            )
            conn.execute(
                "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
                (now, "autonomy", event_id, "internal_decision_accepted"),
            )
            # Accepted execution may already produce a real control effect
            # before _complete. Freeze the exact original queue relation now;
            # this is not a claim that the activity finished successfully.
            record(conn, self._current_activity_id, event_id, owner, scope)

        await self._db(insert)
        return event_id

    async def _execute(self, activity_id):
        # One engine cannot share RAM execution guards between simultaneous
        # direct consumers. SQLite still owns the cross-process claim/queue.
        async with self._execution_lock:
            return await self._execute_once(activity_id)

    async def _execute_once(self, activity_id):
        now = self.now()

        def claim(conn):
            if not self._run_guard(conn):
                return None
            row = conn.execute("SELECT * FROM activities WHERE id=?", (activity_id,)).fetchone()
            if row is None or row["status"] != "pending":
                return None
            if not self._queued_valid(conn, row["owner"], row["scope"], row["payload"]):
                conn.execute(
                    "UPDATE activities SET status='cancelled',finished_at=?,result=? WHERE id=?",
                    (
                        now.isoformat(),
                        '{"status":"cancelled","reason":"queued_dependency_unavailable"}',
                        activity_id,
                    ),
                )
                conn.execute(
                    "INSERT INTO audit(at,category,outcome) VALUES(?,?,?)",
                    (now.isoformat(), "queue_dependency", "queued_dependency_unavailable"),
                )
                return None
            if to_utc(datetime.fromisoformat(row["expires_at"])) <= now:
                conn.execute(
                    "UPDATE activities SET status='expired',finished_at=? WHERE id=?",
                    (now.isoformat(), activity_id),
                )
                return None
            if to_utc(datetime.fromisoformat(row["due_at"])) > now:
                return None
            conn.execute(
                "UPDATE activities SET status='running',started_at=? WHERE id=?",
                (now.isoformat(), activity_id),
            )
            return dict(row)

        row = await self._db(claim)
        if row is None:
            return {
                "status": "deferred",
                "activity_id": activity_id,
                "reason": "not_due_or_already_processed",
            }
        owner, scope = row["owner"], row["scope"]
        self._current_activity_id = activity_id
        self._current_activity_event_id = None
        self._execution_persona = None
        self._execution_child_domains = {}
        try:
            proposal = ActivityProposal.model_validate(queued_reads.body(row["payload"]))
            event_id = await self._event(owner, scope)
            self._current_activity_event_id = event_id
            async with asyncio.timeout(self.settings.activity_max_runtime_seconds):
                if not await self._permitted():
                    raise RuntimeError("Stopped")
                snapshot = await self._execution_context(row, proposal)
                if not set(proposal.evidence_ids) <= set(m["id"] for m in snapshot["memories"]):
                    raise ValueError("Source withdrawn")
                outcome = await self._perform(owner, scope, proposal, event_id, snapshot)
                if not await self._permitted():
                    raise RuntimeError("Stopped")
                return await self._complete(row, event_id, outcome)
        except asyncio.CancelledError:
            await self._fail(activity_id, "interrupted")
            raise
        except Exception:
            await self._fail(activity_id, "failed")
            return {"status": "failed", "activity_id": activity_id, "reason": "activity_incomplete"}
        finally:
            self._current_activity_id = None
            self._current_activity_event_id = None
            self._execution_persona = None
            self._execution_child_domains = {}

    async def _execution_context(self, row, plan):
        """Consume only original, still-valid inputs, never discover new ones.

        Current time changes naturally. A new unrelated conversation/goal does
        not replace this task's frozen basis; changed persona values or a new
        child needed for progress require a newly planned operation instead.
        """
        await self._guard_activity()
        owner, scope = row["owner"], row["scope"]
        _payload, proof = planning_sources._parse(row["payload"])
        persona = await self.persona.project(owner, scope)
        if planning_sources.digest(persona) not in {
            item.persona_control for item in proof.snapshots
        }:
            raise ValueError("Persona control inputs changed after planning")
        self._execution_persona = deepcopy(persona)
        goal_ids = list(dict.fromkeys(goal.id for item in proof.snapshots for goal in item.goals))
        goals = []
        for identifier in goal_ids:
            goal = await self.goals.get(identifier, owner, scope)
            if goal is None:
                raise ValueError("An original planning goal became unavailable")
            goals.append(goal.model_dump(mode="json"))
        if plan.goal_id and plan.goal_id not in goal_ids:
            raise ValueError("Task target was never part of the original goal inputs")

        def originals(conn):
            from .memory_recall import RecallView

            view = RecallView(conn, owner, scope, self.settings)
            values = []
            for identifier in plan.evidence_ids:
                if not view.visible(identifier):
                    raise ValueError("Original activity evidence is unavailable")
                memory = view.memory(identifier)
                values.append(
                    {
                        key: memory[key]
                        for key in (
                            "id",
                            "kind",
                            "key",
                            "content",
                            "source_event",
                            "confidence",
                            "epistemic",
                            "occurred_at",
                        )
                    }
                )
            return values

        memories = await self._db(originals)
        now = self.now()
        if self.settings.affect_enabled:
            emotion = (await self.social.emotion(now=now, owner=owner, scope=scope)).model_dump(
                mode="json"
            )
            relationship = (await self.social.relationship(owner, scope)).model_dump(mode="json")
        else:
            from .social import _affect, _relationship

            emotion = _affect([], now).model_dump(mode="json")
            relationship = _relationship(owner, [], False).model_dump(mode="json")
        await self._guard_activity()
        return {
            "persona": persona,
            "memories": memories,
            "history": [],
            "goals": goals,
            "emotion": emotion,
            "relationship": relationship,
            "event_ids": list(
                dict.fromkeys(
                    trigger.event_id for item in proof.snapshots for trigger in item.triggers
                )
            ),
            "time": {
                "utc": now.isoformat(),
                "local": self.timeline.local_time(now).isoformat(),
                "timezone": self.settings.timezone,
            },
            "activity_history": [],
        }

    async def _fail(self, activity_id, status):
        now = self.now().isoformat()
        await self._db(
            lambda conn: (
                conn.execute(
                    "UPDATE activities SET status=?,finished_at=?,result=? WHERE id=? AND status='running'",
                    (
                        status,
                        now,
                        json.dumps({"status": status, "reason": "internal_step_incomplete"}),
                        activity_id,
                    ),
                ).rowcount
                if self._owns_runtime(conn)
                else 0
            )
        )

    async def _perform(self, owner, scope, plan, event_id, snapshot):
        await self._guard_activity()
        ids = plan.evidence_ids
        if plan.kind == "develop_interest":
            ids = [
                m["id"]
                for m in snapshot["memories"]
                if m["id"] in ids
                and (
                    plan.topic in m["content"]
                    or any(
                        value == plan.topic and word in m["content"]
                        for word, value in TOPICS.items()
                    )
                )
            ]
            if not plan.topic or not ids:
                raise ValueError("An interest needs real topic evidence")
            visible = snapshot["persona"]
            existing = visible["short_term"].get("temporary_interests", [])
            await self._guarded(
                self.persona.change,
                "short_term",
                "temporary_interests",
                list(dict.fromkeys([*existing, plan.topic]))[-16:],
                ids,
                owner=owner,
                scope=scope,
            )
            await self._guard_activity()
            events = {m["source_event"] for m in snapshot["memories"] if m["id"] in ids}
            if len(events) >= 3:
                values = visible["evolving"].get("interests", [])
                await self._guarded(
                    self.persona.change,
                    "evolving",
                    "interests",
                    list(dict.fromkeys([*values, plan.topic]))[-16:],
                    ids,
                    owner=owner,
                    scope=scope,
                )
            goal = await self._guarded(
                self.goals.create,
                owner,
                scope,
                GoalDraft(
                    level="long_term",
                    title=f"持续研究{plan.topic}",
                    reason="真实交流形成初步兴趣，后续只按已授权资料推进。",
                    interest=plan.topic,
                    conditions=["internal_only", "has_evidence"],
                    criteria="持续积累可核验来源和研究问题",
                    evidence_ids=ids,
                ),
                event_id,
            )
            guard = self._transaction_guard()

            def acknowledge_interest(conn):
                if not guard(conn):
                    raise ValueError("Activity is no longer permitted")
                conn.executemany(
                    "UPDATE activity_triggers SET processed_at=? WHERE event_id=? AND topic=?",
                    [
                        (self.now().isoformat(), source, plan.topic)
                        for source in snapshot["event_ids"]
                    ],
                )

            await self._db(acknowledge_interest)
            return {"summary": "已依据真实交流形成初步兴趣和长期研究目标。", "goal_id": goal.id}
        if plan.kind in {"advance_goal", "pause_goal", "cancel_goal", "replan_goal"}:
            goal_data = next((g for g in snapshot["goals"] if g["id"] == plan.goal_id), None)
            goal = GoalState.model_validate_json(json.dumps(goal_data)) if goal_data else None
            if (
                goal is None
                or goal.status in ("completed", "failed", "cancelled")
                or (goal.status == "paused" and plan.kind not in ("replan_goal", "cancel_goal"))
            ):
                raise ValueError("Goal unavailable")
            if plan.kind in {"pause_goal", "cancel_goal"}:
                status = "paused" if plan.kind == "pause_goal" else "cancelled"
                if not await self._guarded(
                    self.goals.transition,
                    goal.id,
                    owner,
                    scope,
                    status,
                    event_id,
                    reason="根据当前可用条件调整内部目标。",
                ):
                    raise ValueError("Rejected goal transition")
                return {"summary": "已依据当前状态调整目标。", "goal_id": goal.id}
            if plan.kind == "replan_goal":
                if not await self._guarded(
                    self.goals.revise,
                    goal.id,
                    owner,
                    scope,
                    event_id,
                    {
                        "due_at": self.now() + timedelta(days=1),
                        "reason": "已核对目标与当前时间，明确重排期限。",
                    },
                ):
                    raise ValueError("Rejected replanning")
                if goal.status == "paused":
                    await self._guarded(
                        self.goals.transition,
                        goal.id,
                        owner,
                        scope,
                        "in_progress",
                        event_id,
                        reason="已明确重新安排未来工作。",
                    )
                return {"summary": "已重新规划目标期限。", "goal_id": goal.id}
            if "needs_search" in goal.conditions:
                await self._guarded(
                    self.goals.transition,
                    goal.id,
                    owner,
                    scope,
                    "paused",
                    event_id,
                    reason="外部搜索尚未授权或接入。",
                )
                return {"summary": "目标需要外部资料，已暂停等待P6授权能力。", "goal_id": goal.id}
            index = LEVELS.index(goal.level)
            if index < 3:
                children = [
                    GoalState.model_validate_json(json.dumps(g))
                    for g in snapshot["goals"]
                    if g["parent_id"] == goal.id
                ]
                # No newly discovered child may influence progress without a
                # corresponding source receipt. Unknown/over-budget children
                # are not silently mistaken for an empty domain.
                expected = {child.id for child in children}
                self._execution_child_domains[goal.id] = set(expected)
                actual = await self._db(
                    lambda conn: {
                        row["id"]
                        for row in conn.execute(
                            "SELECT id FROM goals WHERE parent_id=? AND owner=? AND scope=? LIMIT 129",
                            (goal.id, owner, scope),
                        )
                    }
                )
                if len(actual) > 128 or actual != expected:
                    raise ValueError("Goal child domain changed after planning")
                if children:
                    progress = sum(g.progress for g in children) / len(children)
                    verified = (
                        all(g.status == "completed" for g in children)
                        and goal.criteria == "完成子目标并复核结果"
                    )
                    if verified:
                        await self._guarded(
                            self.goals.transition,
                            goal.id,
                            owner,
                            scope,
                            "completed",
                            event_id,
                            progress=1,
                            verified=True,
                            reason="全部实际子步骤已验证完成。",
                        )
                    elif all(g.status == "completed" for g in children):
                        await self._guarded(
                            self.goals.revise,
                            goal.id,
                            owner,
                            scope,
                            event_id,
                            {
                                "conditions": ["needs_search", "has_evidence"],
                                "reason": "内部计划已完成，后续需真实外部来源。",
                            },
                        )
                        await self._guarded(
                            self.goals.transition,
                            goal.id,
                            owner,
                            scope,
                            "paused",
                            event_id,
                            reason="等待P6授权来源，不虚构研究完成。",
                        )
                    else:
                        await self._guarded(
                            self.goals.transition,
                            goal.id,
                            owner,
                            scope,
                            "in_progress",
                            event_id,
                            progress=max(goal.progress, min(0.9, progress)),
                        )
                    return {
                        "summary": "已核对实际子目标进度，未重复生成相同子目标。",
                        "goal_id": goal.id,
                        "goal_completed": verified,
                    }
                child = await self._guarded(
                    self.goals.create,
                    owner,
                    scope,
                    GoalDraft(
                        level=LEVELS[index + 1],
                        parent_id=goal.id,
                        title=f"{goal.interest or goal.title}的{['阶段计划', '短期整理', '即时研究提纲'][index]}",
                        reason="将较长期目标拆分为可验证的下一步内部工作。",
                        interest=goal.interest,
                        criteria="基于现有来源形成研究提纲"
                        if index == 2
                        else "完成子目标并复核结果",
                        evidence_ids=goal.evidence_ids,
                    ),
                    event_id,
                )
                await self._guarded(
                    self.goals.transition,
                    goal.id,
                    owner,
                    scope,
                    "in_progress",
                    event_id,
                    progress=max(goal.progress, 0.1),
                )
                return {"summary": "已建立相邻层级子目标。", "goal_id": child.id}
            verified = bool(goal.evidence_ids) and goal.criteria == "基于现有来源形成研究提纲"
            progress = 1 if verified else min(0.75, goal.progress + 0.25)
            changed = await self._guarded(
                self.goals.transition,
                goal.id,
                owner,
                scope,
                "completed" if verified else "in_progress",
                event_id,
                progress=progress,
                verified=verified,
                reason="只验证了现有资料的内部整理，不宣称已完成网络学习。",
            )
            if not changed:
                raise ValueError("Goal progress update was rejected")
            return {
                "summary": "已整理现有来源并提出后续研究问题，未获取新的网络知识。",
                "goal_id": goal.id,
                "goal_completed": verified,
                "questions": [f"关于{goal.interest or goal.title}还需要哪些可核验来源？"],
                "outline": [
                    {"source": m["id"], "excerpt": m["content"][:200]}
                    for m in snapshot["memories"]
                    if m["id"] in goal.evidence_ids
                ],
            }
        if plan.kind == "consolidate" and len(ids) >= 2:
            summary = await self._guarded(self.memory.summarize, owner, scope, ids[:8])
            return {"summary": "已合并可见来源并保留删除依赖。", "memory_id": summary}
        if plan.kind == "plan_research":
            return {
                "summary": "已列出后续研究所需来源和问题，尚未执行搜索。",
                "questions": [f"{plan.topic or '当前主题'}需要哪些可靠来源？"],
            }
        if plan.kind == "plan_social":
            willing = (
                snapshot["relationship"]["trend"] != "strained"
                and snapshot["relationship"]["trust"] >= 45
                and snapshot["emotion"]["emotion"] not in ("anger", "sadness")
                and 9 <= self.timeline.local_time(self.now()).hour < 22
            )
            return {
                "summary": "已结合当前心情与关系考虑未来联系；本阶段仅保留计划，未发送消息。",
                "social_intention": "可在将来授权后考虑联系，仍尊重拒绝。"
                if willing
                else "当前状态或时间不适合主动联系，选择暂不行动。",
            }
        return {
            "summary": f"已完成一次{'重要事件反思' if plan.kind == 'reflect' else '当前授权资料回顾'}。",
            "memory_count": len(snapshot["memories"]),
            "goal_count": len(snapshot["goals"]),
            "external_operations": 0,
        }

    async def _guard_activity(self):
        if not await self._permitted():
            raise RuntimeError("Autonomy stopped")
        if not await self._db(self._transaction_guard()):
            raise RuntimeError("Activity cancelled or source withdrawn")

    async def _complete(self, row, event_id, outcome):
        now = self.now().isoformat()
        owner, scope = row["owner"], row["scope"]

        def complete(conn):
            current = conn.execute("SELECT * FROM activities WHERE id=?", (row["id"],)).fetchone()
            if (
                not self._run_guard(conn)
                or current is None
                or current["status"] != "running"
                or not self._execution_controls_valid(conn, current)
                or not self._queued_valid(
                    conn,
                    owner,
                    scope,
                    current["payload"],
                    goal_updates={current["goal_id"]: event_id} if current["goal_id"] else None,
                )
            ):
                if (
                    current is not None
                    and current["status"] == "running"
                    and self._owns_runtime(conn)
                ):
                    conn.execute(
                        "UPDATE activities SET status='cancelled',finished_at=?,result=? WHERE id=? AND status='running'",
                        (
                            now,
                            '{"status":"cancelled","reason":"execution_inputs_changed"}',
                            row["id"],
                        ),
                    )
                return {"status": "cancelled", "activity_id": row["id"]}
            evidence = json.loads(row["evidence"])
            if not GoalService._evidence(conn, evidence, owner, scope):
                raise ValueError("Activity source no longer authorized")
            memory_id = uuid4().hex
            summary = outcome["summary"]
            conn.execute("INSERT OR IGNORE INTO persons VALUES(?,?)", (owner, now))
            conn.execute(
                "INSERT INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    memory_id,
                    owner,
                    scope,
                    scope,
                    "self_experience",
                    "activity:" + row["id"],
                    summary,
                    summary,
                    event_id,
                    1.0,
                    "observed",
                    now,
                    now,
                    tokenize(summary),
                ),
            )
            conn.executemany(
                "INSERT INTO memory_links VALUES(?,?)", [(i, memory_id) for i in evidence]
            )
            capture(
                conn,
                memory_id,
                writer="activity.complete",
                source_kind="system_observation",
            )
            conn.execute(
                "UPDATE activities SET status='completed',source_event=?,finished_at=?,result=? WHERE id=?",
                (event_id, now, json.dumps(outcome, ensure_ascii=False), row["id"]),
            )
            conn.execute(
                "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
                (now, "activity_result", event_id, "internal_activity_verified"),
            )
            if (
                outcome.get("goal_completed")
                and conn.execute(
                    "SELECT 1 FROM goals WHERE id=? AND owner=? AND scope=? AND status='completed'",
                    (outcome.get("goal_id"), owner, scope),
                ).fetchone()
            ):
                self.social.apply(
                    conn,
                    event_id,
                    owner,
                    scope,
                    {
                        "kind": "activity_success",
                        "emotion": "joy",
                        "intensity": 0.12,
                        "importance": 0.25,
                        "confidence": 1.0,
                        "evidence": summary,
                    },
                    memory_id,
                )
            return {"status": "completed", "activity_id": row["id"], "result": outcome}

        return await self._db(complete)
