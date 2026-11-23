"""Evidence-backed, scope-isolated four-level goals in the existing SQLite store."""

import asyncio
import json
import math
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from .storage import Storage

GoalLevel = Literal["long_term", "stage", "short_term", "immediate"]
GoalStatus = Literal["pending", "in_progress", "paused", "completed", "failed", "cancelled"]
GoalCondition = Literal["internal_only", "needs_search", "has_evidence"]
Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
GoalText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
LEVELS = ("long_term", "stage", "short_term", "immediate")
CLOSED = ("completed", "failed", "cancelled")
TRANSITIONS = {
    "pending": {"in_progress", "paused", "completed", "failed", "cancelled"},
    "in_progress": {"in_progress", "paused", "completed", "failed", "cancelled"},
    "paused": {"in_progress", "failed", "cancelled"},
    "completed": set(),
    "failed": set(),
    "cancelled": set(),
}


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Goal timestamps must include a timezone")
    return value.astimezone(UTC)


class GoalDraft(BaseModel):
    """A bounded proposal, never an instruction to bypass an executor's permission checks."""

    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    level: GoalLevel
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    reason: GoalText
    priority: int = Field(default=50, ge=0, le=100)
    interest: str = Field(default="", max_length=200)
    conditions: list[GoalCondition] = Field(default_factory=lambda: ["internal_only"], max_length=3)
    criteria: GoalText
    parent_id: Identifier | None = None
    due_at: datetime | None = None
    evidence_ids: list[Identifier] = Field(default_factory=list, max_length=16)

    @field_validator("due_at")
    @classmethod
    def aware_utc(cls, value: datetime | None) -> datetime | None:
        return None if value is None else _utc(value)

    @field_validator("evidence_ids", "conditions")
    @classmethod
    def unique_items(cls, value: list) -> list:
        return list(dict.fromkeys(value))


class GoalState(GoalDraft):
    id: Identifier
    owner: Identifier
    scope: Identifier
    status: GoalStatus
    progress: float = Field(ge=0, le=1, allow_inf_nan=False)
    created_at: datetime
    updated_at: datetime
    source_event: Identifier

    @field_validator("created_at", "updated_at")
    @classmethod
    def state_utc(cls, value: datetime) -> datetime:
        return _utc(value)


class GoalService:
    """One transactional source of truth; changes always reference completed real events."""

    def __init__(self, store: Storage, clock: Callable[[], datetime] | None = None):
        self.store = store
        self.clock = clock or (lambda: datetime.now(UTC))

    def _now(self) -> str:
        return _utc(self.clock()).isoformat()

    @staticmethod
    def _context(owner: str, scope: str) -> None:
        if (
            not isinstance(owner, str)
            or not owner.strip()
            or not isinstance(scope, str)
            or not scope.strip()
        ):
            raise ValueError("A goal requires an explicit owner and scope")

    @staticmethod
    def _source(conn: sqlite3.Connection, event_id: str, owner: str, scope: str) -> bool:
        row = conn.execute(
            "SELECT actor,scope,status FROM events WHERE id=?", (event_id,)
        ).fetchone()
        return (
            row is not None
            and row["actor"] == owner
            and row["scope"] == scope
            and row["status"] == "generated"
        )

    @staticmethod
    def _evidence(conn: sqlite3.Connection, ids: list[str], owner: str, scope: str) -> bool:
        from .writer_sources import inputs

        own = not conn.in_transaction
        if own:
            conn.execute("BEGIN")
        try:
            if inputs(conn, ids, owner, scope) is None:
                return False
            return all(
                conn.execute(
                    "SELECT e.status FROM memories m JOIN events e ON e.id=m.source_event WHERE m.id=?",
                    (mid,),
                ).fetchone()[0]
                == "generated"
                for mid in ids
            )
        finally:
            if own:
                conn.rollback()

    @staticmethod
    def _state(row: sqlite3.Row) -> GoalState:
        fields = dict(row)
        fields["conditions"] = json.loads(fields["conditions"])
        fields["evidence_ids"] = json.loads(fields.pop("evidence"))
        for key in ("due_at", "created_at", "updated_at"):
            fields[key] = datetime.fromisoformat(fields[key]) if fields[key] else None
        return GoalState.model_validate(fields)

    @staticmethod
    def _history(
        conn: sqlite3.Connection,
        goal_id: str,
        event_id: str,
        at: str,
        change: dict,
        *,
        require_sources=True,
    ) -> None:
        from .writer_sources import record_goal

        history_id = uuid4().hex
        conn.execute(
            "INSERT INTO goal_history(id,goal_id,event_id,at,change) VALUES(?,?,?,?,?)",
            (history_id, goal_id, event_id, at, json.dumps(change, ensure_ascii=False)),
        )
        row = conn.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone()
        if require_sources or (
            GoalService._source(conn, row["source_event"], row["owner"], row["scope"])
            and GoalService._evidence(conn, json.loads(row["evidence"]), row["owner"], row["scope"])
        ):
            record_goal(conn, goal_id, history_id)

    @staticmethod
    def _visible(conn: sqlite3.Connection, row: sqlite3.Row) -> bool:
        from .activity_sources import current as activity_current
        from .writer_sources import goal_valid

        owner, scope = row["owner"], row["scope"]
        seen = set()
        for _ in LEVELS:
            if (
                row["id"] in seen
                or row["owner"] != owner
                or row["scope"] != scope
                or not GoalService._source(conn, row["source_event"], owner, scope)
                or not activity_current(conn, row["source_event"], owner, scope)
                or not goal_valid(conn, row)
            ):
                return False
            seen.add(row["id"])
            if row["parent_id"] is None:
                return True
            row = conn.execute("SELECT * FROM goals WHERE id=?", (row["parent_id"],)).fetchone()
            if row is None:
                return False
        return False

    def _create(
        self, owner: str, scope: str, draft: GoalDraft, source_event: str, guard=None
    ) -> GoalState:
        self._context(owner, scope)
        # Revalidate even a caller-mutated model before entering the transaction.
        draft = GoalDraft.model_validate(draft.model_dump())
        conn = self.store._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            if guard is not None and not guard(conn):
                raise ValueError("Activity write permission was withdrawn")
            if not self._source(conn, source_event, owner, scope):
                raise ValueError("A goal requires a completed event in its owner and scope")
            if not self._evidence(conn, draft.evidence_ids, owner, scope):
                raise ValueError(
                    "Goal evidence is missing, fictional, or outside its privacy scope"
                )
            if "has_evidence" in draft.conditions and not draft.evidence_ids:
                raise ValueError("The has_evidence condition requires verified evidence")
            if draft.parent_id is not None:
                parent = conn.execute(
                    "SELECT * FROM goals WHERE id=? AND owner=? AND scope=?",
                    (draft.parent_id, owner, scope),
                ).fetchone()
                if (
                    parent is None
                    or not self._visible(conn, parent)
                    or LEVELS.index(draft.level) != LEVELS.index(parent["level"]) + 1
                    or parent["status"] in (*CLOSED, "paused")
                ):
                    raise ValueError(
                        "A parent must be an available adjacent-level goal in the same scope"
                    )
            # Case folding is deliberate: repeated plans differ only in presentation.
            for row in conn.execute(
                "SELECT * FROM goals WHERE owner=? AND scope=? AND level=?",
                (owner, scope, draft.level),
            ).fetchall():
                if (
                    row["title"].casefold() == draft.title.casefold()
                    and row["parent_id"] == draft.parent_id
                    and (row["status"] not in CLOSED or row["source_event"] == source_event)
                    and self._visible(conn, row)
                ):
                    conn.commit()
                    return self._state(row)
            now = self._now()
            identifier = uuid4().hex
            conn.execute(
                "INSERT INTO goals(id,owner,scope,level,parent_id,title,reason,priority,interest,"
                "conditions,criteria,status,progress,created_at,updated_at,due_at,source_event,evidence) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,'pending',0,?,?,?,?,?)",
                (
                    identifier,
                    owner,
                    scope,
                    draft.level,
                    draft.parent_id,
                    draft.title,
                    draft.reason,
                    draft.priority,
                    draft.interest,
                    json.dumps(draft.conditions),
                    draft.criteria,
                    now,
                    now,
                    draft.due_at.isoformat() if draft.due_at else None,
                    source_event,
                    json.dumps(draft.evidence_ids),
                ),
            )
            self._history(
                conn, identifier, source_event, now, {"action": "created", "status": "pending"}
            )
            row = conn.execute("SELECT * FROM goals WHERE id=?", (identifier,)).fetchone()
            if (guard is not None and not guard(conn)) or not self._visible(conn, row):
                raise ValueError("Goal source or permission changed before commit")
            conn.commit()
            return self._state(row)
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    async def create(
        self, owner: str, scope: str, draft: GoalDraft, source_event: str, *, guard=None
    ) -> GoalState:
        return await asyncio.to_thread(self._create, owner, scope, draft, source_event, guard)

    def _get(self, goal_id: str, owner: str, scope: str) -> GoalState | None:
        self._context(owner, scope)
        conn = self.store._connect()
        try:
            conn.execute("BEGIN")
            row = conn.execute(
                "SELECT * FROM goals WHERE id=? AND owner=? AND scope=?", (goal_id, owner, scope)
            ).fetchone()
            return self._state(row) if row is not None and self._visible(conn, row) else None
        finally:
            conn.close()

    async def get(self, goal_id: str, owner: str, scope: str) -> GoalState | None:
        return await asyncio.to_thread(self._get, goal_id, owner, scope)

    def _list(self, owner: str, scope: str, include_closed: bool) -> list[GoalState]:
        self._context(owner, scope)
        conn = self.store._connect()
        try:
            conn.execute("BEGIN")
            rows = conn.execute(
                "SELECT * FROM goals WHERE owner=? AND scope=? ORDER BY priority DESC,created_at,id",
                (owner, scope),
            ).fetchall()
            return [
                self._state(row)
                for row in rows
                if (include_closed or row["status"] not in CLOSED) and self._visible(conn, row)
            ]
        finally:
            conn.close()

    async def list(self, owner: str, scope: str, include_closed: bool = False) -> list[GoalState]:
        return await asyncio.to_thread(self._list, owner, scope, include_closed)

    def _transition(
        self,
        goal_id: str,
        owner: str,
        scope: str,
        status: GoalStatus,
        source_event: str,
        progress: float | None,
        reason: str,
        verified: bool,
        guard=None,
    ) -> bool:
        self._context(owner, scope)
        if (
            not isinstance(status, str)
            or status not in TRANSITIONS
            or not isinstance(reason, str)
            or len(reason) > 1000
        ):
            return False
        if progress is not None and (
            isinstance(progress, bool)
            or not isinstance(progress, (float, int))
            or not math.isfinite(progress)
            or not 0 <= progress <= 1
        ):
            return False
        conn = self.store._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            if guard is not None and not guard(conn):
                conn.rollback()
                return False
            row = conn.execute(
                "SELECT * FROM goals WHERE id=? AND owner=? AND scope=?", (goal_id, owner, scope)
            ).fetchone()
            if (
                row is None
                or not self._source(conn, source_event, owner, scope)
                or not self._visible(conn, row)
            ):
                conn.rollback()
                return False
            new_progress = row["progress"] if progress is None else float(progress)
            if (
                status not in TRANSITIONS[row["status"]]
                or new_progress < row["progress"]
                or (status == "completed" and (verified is not True or new_progress != 1))
                or (status == row["status"] and new_progress == row["progress"])
            ):
                conn.rollback()
                return False
            if row["status"] == "paused" and status == "in_progress":
                history = conn.execute(
                    "SELECT change FROM goal_history WHERE goal_id=? AND event_id=?",
                    (goal_id, source_event),
                ).fetchall()
                if any(json.loads(item["change"]).get("to") == "paused" for item in history):
                    conn.rollback()
                    return False
            if status in ("in_progress", "completed") and row["parent_id"] is not None:
                parent = conn.execute(
                    "SELECT status FROM goals WHERE id=?", (row["parent_id"],)
                ).fetchone()
                if parent is None or parent["status"] in (*CLOSED, "paused"):
                    conn.rollback()
                    return False
            now = self._now()
            conn.execute(
                "UPDATE goals SET status=?,progress=?,updated_at=? WHERE id=?",
                (status, new_progress, now, goal_id),
            )
            self._history(
                conn,
                goal_id,
                source_event,
                now,
                {
                    "action": "transition",
                    "from": row["status"],
                    "to": status,
                    "progress": new_progress,
                    "reason": reason,
                    "verified_completion": status == "completed",
                },
            )
            if status in ("paused", "cancelled"):
                # Descendants never outlive an explicit stop of their parent plan.
                descendants = conn.execute(
                    "WITH RECURSIVE children(id) AS (SELECT id FROM goals WHERE parent_id=? "
                    "UNION ALL SELECT g.id FROM goals g JOIN children c ON g.parent_id=c.id) "
                    "SELECT g.id,g.status FROM goals g JOIN children c ON g.id=c.id "
                    "WHERE g.status NOT IN ('completed','failed','cancelled')",
                    (goal_id,),
                ).fetchall()
                for child in descendants:
                    if child["status"] == status:
                        continue
                    conn.execute(
                        "UPDATE goals SET status=?,updated_at=? WHERE id=?",
                        (status, now, child["id"]),
                    )
                    self._history(
                        conn,
                        child["id"],
                        source_event,
                        now,
                        {
                            "action": "parent_transition",
                            "parent_id": goal_id,
                            "from": child["status"],
                            "to": status,
                        },
                        require_sources=False,
                    )
            current = conn.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone()
            if (guard is not None and not guard(conn)) or not self._visible(conn, current):
                conn.rollback()
                return False
            conn.commit()
            return True
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    async def transition(
        self,
        goal_id: str,
        owner: str,
        scope: str,
        status: GoalStatus,
        source_event: str,
        progress: float | None = None,
        reason: str = "",
        *,
        verified: bool = False,
        guard=None,
    ) -> bool:
        """Only trusted executors may supply verified=True after checking completion criteria."""
        return await asyncio.to_thread(
            self._transition,
            goal_id,
            owner,
            scope,
            status,
            source_event,
            progress,
            reason,
            verified,
            guard,
        )

    def _revise(
        self, goal_id: str, owner: str, scope: str, source_event: str, changes: dict, guard=None
    ) -> bool:
        self._context(owner, scope)
        allowed = {"title", "priority", "conditions", "due_at", "reason"}
        if not isinstance(changes, dict) or not changes or not set(changes) <= allowed:
            return False
        conn = self.store._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            if guard is not None and not guard(conn):
                conn.rollback()
                return False
            row = conn.execute(
                "SELECT * FROM goals WHERE id=? AND owner=? AND scope=?", (goal_id, owner, scope)
            ).fetchone()
            if (
                row is None
                or row["status"] in CLOSED
                or not self._source(conn, source_event, owner, scope)
                or not self._visible(conn, row)
            ):
                conn.rollback()
                return False
            before = GoalDraft.model_validate(
                self._state(row).model_dump(include=set(GoalDraft.model_fields))
            )
            draft = GoalDraft.model_validate(before.model_dump() | changes)
            if "has_evidence" in draft.conditions and not draft.evidence_ids:
                conn.rollback()
                return False
            changed = {
                key: value
                for key, value in draft.model_dump(mode="json").items()
                if key in changes and value != before.model_dump(mode="json")[key]
            }
            if not changed:
                conn.rollback()
                return False
            # A rename cannot silently introduce an active duplicate.
            if "title" in changed and any(
                other["title"].casefold() == draft.title.casefold()
                for other in conn.execute(
                    "SELECT title FROM goals WHERE owner=? AND scope=? AND level=? AND id<>? AND parent_id IS ? "
                    "AND status NOT IN ('completed','failed','cancelled')",
                    (owner, scope, row["level"], goal_id, row["parent_id"]),
                ).fetchall()
            ):
                conn.rollback()
                return False
            now = self._now()
            conn.execute(
                "UPDATE goals SET title=?,priority=?,conditions=?,due_at=?,reason=?,updated_at=? WHERE id=?",
                (
                    draft.title,
                    draft.priority,
                    json.dumps(draft.conditions),
                    draft.due_at.isoformat() if draft.due_at else None,
                    draft.reason,
                    now,
                    goal_id,
                ),
            )
            self._history(
                conn, goal_id, source_event, now, {"action": "revised", "fields": sorted(changed)}
            )
            current = conn.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone()
            if (guard is not None and not guard(conn)) or not self._visible(conn, current):
                conn.rollback()
                return False
            conn.commit()
            return True
        except ValueError:
            conn.rollback()
            return False
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    async def revise(
        self, goal_id: str, owner: str, scope: str, source_event: str, changes: dict, *, guard=None
    ) -> bool:
        return await asyncio.to_thread(
            self._revise, goal_id, owner, scope, source_event, changes, guard
        )
