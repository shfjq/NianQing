"""Published M1-A schema foundation; runtime capture lives in memory_versions.

Legacy current rows retain their 14-column contract. Companion snapshots are
invalidated when an unversioned writer changes them, rather than pretending a
stale snapshot is still authoritative. Full writer capture belongs to M1-B.
"""

from __future__ import annotations

import math
import sqlite3
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

LogicalClass = Literal[
    "working", "episodic", "semantic", "relational", "self_persona", "procedural", "core_event"
]
RevisionStatus = Literal["current", "superseded", "corrected", "retracted", "legacy_invalidated"]
ChangeKind = Literal[
    "legacy_current_snapshot",
    "fact_correction",
    "preference_change",
    "opinion_change",
    "relationship_change",
    "temporal_update",
    "unresolved_conflict",
    "revocation",
]
AssociationType = Literal[
    "about_person",
    "describes_event",
    "before",
    "after",
    "co_occurs",
    "supports",
    "contradicts",
    "revises",
    "derived_from",
]


class MemoryRevision(BaseModel):
    """Storage contract, not permission to publish or retrieve historical content."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)
    id: str = Field(min_length=1)
    memory_id: str = Field(min_length=1)
    revision_no: int = Field(ge=1)
    previous_revision_id: str | None = None
    status: RevisionStatus = "current"
    change_kind: ChangeKind = "legacy_current_snapshot"
    source_event: str = Field(min_length=1)
    owner_snapshot: str = Field(min_length=1)
    origin_scope_snapshot: str = Field(min_length=1)
    scope_at_capture: str = Field(min_length=1)
    grant_basis: str = "legacy_snapshot_no_history_grant"
    content: str
    evidence: str
    epistemic: Literal["reported", "observed", "inferred"]
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    legacy_occurred_at: str | None = None
    legacy_updated_at: str | None = None
    legacy_processing_at: str | None = None
    event_time_start: datetime | None = None
    event_time_end: datetime | None = None
    event_time_precision: Literal["unknown", "instant", "day", "month", "year", "range"] = "unknown"
    event_time_basis: Literal["unknown", "reported", "observed"] = "unknown"
    asserted_at: datetime | None = None
    received_at: datetime | None = None
    recorded_at: datetime | None = None
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    revised_at: datetime | None = None
    captured_at: datetime
    privacy_caps: Literal[
        "legacy_unknown_restrictive", "local_only", "explicit_policy_required"
    ] = "legacy_unknown_restrictive"

    @field_validator(
        "event_time_start",
        "event_time_end",
        "asserted_at",
        "received_at",
        "recorded_at",
        "valid_from",
        "valid_to",
        "revised_at",
        "captured_at",
    )
    @classmethod
    def utc_timestamp(cls, value):
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Timestamps must have a timezone")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def ordered_ranges(self):
        if (
            self.event_time_start
            and self.event_time_end
            and self.event_time_end < self.event_time_start
        ):
            raise ValueError("Event time range is reversed")
        if self.valid_from and self.valid_to and self.valid_to <= self.valid_from:
            raise ValueError("Validity range must be a nonempty half-open interval")
        if (self.event_time_start or self.event_time_end) and self.event_time_basis == "unknown":
            raise ValueError("Known event times require a declared source basis")
        return self


class MemoryMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)
    memory_id: str = Field(min_length=1)
    current_revision_id: str | None = None
    primary_class: LogicalClass | None = None
    capture_state: Literal["baseline", "versioned", "untracked", "legacy_changed"] = "untracked"
    metadata_version: Literal[1] = 1

    @model_validator(mode="after")
    def consistent_head(self):
        has_head = self.current_revision_id is not None and bool(self.current_revision_id)
        if has_head != (self.capture_state in {"baseline", "versioned"}):
            raise ValueError("Capture state and current head disagree")
        return self


class MemoryAssociation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)
    id: str = Field(min_length=1)
    source_revision: str = Field(min_length=1)
    relation_type: AssociationType
    target_revision: str | None = None
    target_person: str | None = None
    target_event: str | None = None
    target_social_event: str | None = None
    evidence_revision: str | None = None
    status: Literal["active", "withdrawn"] = "active"

    @model_validator(mode="after")
    def typed_target(self):
        targets = (
            self.target_revision,
            self.target_person,
            self.target_event,
            self.target_social_event,
        )
        if sum(item is not None for item in targets) != 1 or any(item == "" for item in targets):
            raise ValueError("An association requires exactly one typed target")
        if self.relation_type == "about_person" and self.target_person is None:
            raise ValueError("about_person requires a person target")
        if self.relation_type == "describes_event" and self.target_event is None:
            raise ValueError("describes_event requires an event target")
        return self


_STATEMENTS = (
    """CREATE TABLE memory_revisions (
        id TEXT PRIMARY KEY,
        memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
        revision_no INTEGER NOT NULL CHECK(revision_no>=1),
        previous_revision_id TEXT,
        status TEXT NOT NULL CHECK(status IN ('current','superseded','corrected','retracted','legacy_invalidated')),
        change_kind TEXT NOT NULL CHECK(change_kind IN ('legacy_current_snapshot','fact_correction','preference_change','opinion_change','relationship_change','temporal_update','unresolved_conflict','revocation')),
        source_event TEXT NOT NULL REFERENCES events(id),
        owner_snapshot TEXT NOT NULL,
        origin_scope_snapshot TEXT NOT NULL,
        scope_at_capture TEXT NOT NULL,
        grant_basis TEXT NOT NULL,
        content TEXT NOT NULL,
        evidence TEXT NOT NULL,
        epistemic TEXT NOT NULL CHECK(epistemic IN ('reported','observed','inferred')),
        confidence REAL NOT NULL CHECK(confidence>=0 AND confidence<=1),
        legacy_occurred_at TEXT,
        legacy_updated_at TEXT,
        legacy_processing_at TEXT,
        event_time_start TEXT,
        event_time_end TEXT,
        event_time_precision TEXT NOT NULL DEFAULT 'unknown' CHECK(event_time_precision IN ('unknown','instant','day','month','year','range')),
        event_time_basis TEXT NOT NULL DEFAULT 'unknown' CHECK(event_time_basis IN ('unknown','reported','observed')),
        asserted_at TEXT,
        received_at TEXT,
        recorded_at TEXT,
        valid_from TEXT,
        valid_to TEXT,
        revised_at TEXT,
        captured_at TEXT NOT NULL,
        privacy_caps TEXT NOT NULL DEFAULT 'legacy_unknown_restrictive' CHECK(privacy_caps IN ('legacy_unknown_restrictive','local_only','explicit_policy_required')),
        UNIQUE(memory_id,revision_no),
        UNIQUE(memory_id,id),
        FOREIGN KEY(memory_id,previous_revision_id) REFERENCES memory_revisions(memory_id,id)
            DEFERRABLE INITIALLY DEFERRED,
        CHECK(event_time_start IS NULL OR event_time_end IS NULL OR julianday(event_time_end)>=julianday(event_time_start)),
        CHECK(valid_from IS NULL OR valid_to IS NULL OR julianday(valid_to)>julianday(valid_from)),
        CHECK((event_time_start IS NULL AND event_time_end IS NULL) OR event_time_basis!='unknown')
    )""",
    "CREATE UNIQUE INDEX memory_revision_current ON memory_revisions(memory_id) WHERE status='current'",
    "CREATE INDEX memory_revision_source ON memory_revisions(source_event,memory_id)",
    """CREATE TABLE memory_v2_meta (
        memory_id TEXT PRIMARY KEY REFERENCES memories(id) ON DELETE CASCADE,
        current_revision_id TEXT,
        primary_class TEXT CHECK(primary_class IS NULL OR primary_class IN ('working','episodic','semantic','relational','self_persona','procedural','core_event')),
        capture_state TEXT NOT NULL CHECK(capture_state IN ('baseline','versioned','untracked','legacy_changed')),
        metadata_version INTEGER NOT NULL DEFAULT 1 CHECK(metadata_version=1),
        FOREIGN KEY(memory_id,current_revision_id) REFERENCES memory_revisions(memory_id,id)
            DEFERRABLE INITIALLY DEFERRED,
        CHECK((capture_state IN ('baseline','versioned') AND current_revision_id IS NOT NULL)
           OR (capture_state IN ('untracked','legacy_changed') AND current_revision_id IS NULL))
    )""",
    """CREATE TABLE memory_associations (
        id TEXT PRIMARY KEY,
        source_revision TEXT NOT NULL REFERENCES memory_revisions(id) ON DELETE CASCADE,
        relation_type TEXT NOT NULL CHECK(relation_type IN ('about_person','describes_event','before','after','co_occurs','supports','contradicts','revises','derived_from')),
        target_revision TEXT REFERENCES memory_revisions(id) ON DELETE CASCADE,
        target_person TEXT REFERENCES persons(id) ON DELETE CASCADE,
        target_event TEXT REFERENCES events(id) ON DELETE CASCADE,
        target_social_event TEXT REFERENCES social_events(id) ON DELETE CASCADE,
        evidence_revision TEXT REFERENCES memory_revisions(id) ON DELETE CASCADE,
        status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','withdrawn')),
        CHECK((target_revision IS NOT NULL)+(target_person IS NOT NULL)+(target_event IS NOT NULL)+(target_social_event IS NOT NULL)=1),
        CHECK(relation_type!='about_person' OR target_person IS NOT NULL),
        CHECK(relation_type!='describes_event' OR target_event IS NOT NULL)
    )""",
    "CREATE INDEX memory_association_source ON memory_associations(source_revision,relation_type)",
    "CREATE INDEX memory_association_target ON memory_associations(target_revision)",
)


def install(conn: sqlite3.Connection) -> None:
    """Append schema-7 objects inside the caller's existing migration transaction.

    Does not commit, back up, set user_version, rewrite legacy rows or replay events.
    A caller must back up and verify before invoking this on a populated database.
    """
    if not conn.in_transaction:
        raise RuntimeError("Memory V2 migration requires a caller transaction")
    for statement in _STATEMENTS:
        conn.execute(statement)
    captured_at = datetime.now(UTC).isoformat()
    cursor = conn.execute(
        "SELECT m.*,e.created_at AS processing_at FROM memories m JOIN events e ON e.id=m.source_event ORDER BY m.id"
    )
    names = [column[0] for column in cursor.description]
    for values in cursor:
        row = dict(zip(names, values, strict=True))
        confidence = row["confidence"]
        if (
            not isinstance(confidence, int | float)
            or not math.isfinite(confidence)
            or not 0 <= confidence <= 1
        ):
            raise ValueError("Legacy memory confidence is invalid")
        identifier = uuid4().hex
        conn.execute(
            """INSERT INTO memory_revisions
            (id,memory_id,revision_no,status,change_kind,source_event,owner_snapshot,
             origin_scope_snapshot,scope_at_capture,grant_basis,content,evidence,
             epistemic,confidence,legacy_occurred_at,legacy_updated_at,legacy_processing_at,
             event_time_precision,event_time_basis,captured_at,privacy_caps)
            VALUES(?,?,1,'current','legacy_current_snapshot',?,?,?,?,?,?,?,?,?,?,?,?,'unknown','unknown',?,'legacy_unknown_restrictive')""",
            (
                identifier,
                row["id"],
                row["source_event"],
                row["owner"],
                row["origin_scope"],
                row["scope"],
                "legacy_snapshot_no_history_grant",
                row["content"],
                row["evidence"],
                row["epistemic"],
                confidence,
                row["occurred_at"],
                row["updated_at"],
                row["processing_at"],
                captured_at,
            ),
        )
        conn.execute(
            "INSERT INTO memory_v2_meta(memory_id,current_revision_id,capture_state) VALUES(?,?,'baseline')",
            (row["id"], identifier),
        )
    # These are invalidation fences only, not hidden automatic history capture.
    conn.execute("""CREATE TRIGGER memory_v2_legacy_insert AFTER INSERT ON memories BEGIN
        INSERT INTO memory_v2_meta(memory_id,current_revision_id,capture_state)
        VALUES(new.id,NULL,'untracked');
    END""")
    conn.execute("""CREATE TRIGGER memory_v2_legacy_update AFTER UPDATE ON memories BEGIN
        UPDATE memory_revisions SET status='legacy_invalidated'
          WHERE memory_id=old.id AND status='current';
        UPDATE memory_v2_meta SET current_revision_id=NULL,capture_state='legacy_changed'
          WHERE memory_id=old.id;
        UPDATE memory_associations SET status='withdrawn'
          WHERE source_revision IN (SELECT id FROM memory_revisions WHERE memory_id=old.id)
             OR target_revision IN (SELECT id FROM memory_revisions WHERE memory_id=old.id)
             OR evidence_revision IN (SELECT id FROM memory_revisions WHERE memory_id=old.id);
    END""")


def integrity_check(
    conn: sqlite3.Connection, *, require_v2: bool = True, check_capture_scope: bool | None = None
) -> None:
    """Fail closed on SQLite/FK/head inconsistency without exposing private rows."""
    if [row[0] for row in conn.execute("PRAGMA integrity_check")] != ["ok"]:
        raise RuntimeError("SQLite integrity check failed")
    if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise RuntimeError("SQLite foreign-key check failed")
    if not require_v2:
        return
    if check_capture_scope is None:
        check_capture_scope = conn.execute("PRAGMA user_version").fetchone()[0] < 8
    # Unintegrated SQL retains the registration/invalidation fence.
    if conn.execute(
        "SELECT 1 FROM memories m LEFT JOIN memory_v2_meta v ON v.memory_id=m.id WHERE v.memory_id IS NULL LIMIT 1"
    ).fetchone():
        raise RuntimeError("Unregistered memory in V2 foundation")
    if conn.execute("""SELECT 1 FROM memory_v2_meta v
        LEFT JOIN memory_revisions r ON r.id=v.current_revision_id AND r.memory_id=v.memory_id
        WHERE (v.current_revision_id IS NOT NULL AND (r.id IS NULL OR r.status!='current'))
           OR (v.current_revision_id IS NULL AND EXISTS(
               SELECT 1 FROM memory_revisions x WHERE x.memory_id=v.memory_id AND x.status='current'))
        LIMIT 1""").fetchone():
        raise RuntimeError("Inconsistent memory revision head")
    if conn.execute(
        """SELECT 1 FROM memory_v2_meta v JOIN memory_revisions r ON r.id=v.current_revision_id
        JOIN memories m ON m.id=v.memory_id
        WHERE r.owner_snapshot!=m.owner OR r.origin_scope_snapshot!=m.origin_scope
           OR (? AND r.scope_at_capture!=m.scope) OR r.source_event!=m.source_event
           OR r.content!=m.content OR r.evidence!=m.evidence OR r.epistemic!=m.epistemic
           OR r.confidence!=m.confidence LIMIT 1""",
        (check_capture_scope,),
    ).fetchone():
        raise RuntimeError("Stale current memory snapshot")
