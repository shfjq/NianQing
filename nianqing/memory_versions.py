"""Atomic capture of legacy memory writes; historical content is never a recall API.

Schema 8 adds provenance without changing the published schema-7 migration or
legacy row contracts. Capture intent is mechanical, not semantic conflict analysis.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from .memory_v2 import ChangeKind, MemoryRevision

SourceKind = Literal[
    "user_direct", "system_observation", "third_party", "ai_inference", "unconfirmed"
]
WriteKind = Literal["initial", "update", "correction", "legacy_capture"]


class RevisionProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)
    revision_id: str = Field(min_length=1)
    source_kind: SourceKind
    write_kind: WriteKind
    writer: str = Field(min_length=1, max_length=100)


def install(conn: sqlite3.Connection) -> None:
    """Append schema 8, preserving existing snapshots and all unknown times."""
    if not conn.in_transaction:
        raise RuntimeError("Memory provenance migration requires a caller transaction")
    conn.execute("""CREATE TABLE memory_revision_provenance (
        revision_id TEXT PRIMARY KEY REFERENCES memory_revisions(id) ON DELETE CASCADE,
        source_kind TEXT NOT NULL CHECK(source_kind IN
            ('user_direct','system_observation','third_party','ai_inference','unconfirmed')),
        write_kind TEXT NOT NULL CHECK(write_kind IN ('initial','update','correction','legacy_capture')),
        writer TEXT NOT NULL CHECK(length(writer)>0 AND length(writer)<=100)
    )""")
    conn.execute("""INSERT INTO memory_revision_provenance
        SELECT id,CASE WHEN epistemic='inferred' THEN 'ai_inference' ELSE 'unconfirmed' END,
               'legacy_capture','schema8_legacy_snapshot'
        FROM memory_revisions""")
    conn.execute("""CREATE TABLE memory_write_receipts (
        memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
        event_id TEXT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
        PRIMARY KEY(memory_id,event_id)
    )""")
    conn.execute("CREATE INDEX memory_write_receipt_event ON memory_write_receipts(event_id)")
    conn.execute("""CREATE TABLE memory_turn_receipts (
        event_id TEXT PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE
    )""")


def classify_statement(text: str) -> SourceKind:
    """Conservative source label, never a truth score or model-controlled authority."""
    if re.search(r"他说|她说|他们说|别人说|有人说|听说|据说|转述|引用|[“”‘’「」\"]", text):
        return "third_party"
    if re.search(
        r"可能|也许|假如|如果|假设|虚构|扮演|设定|编造|不确定|猜测|是否|吗|呢|[？?]", text
    ):
        return "unconfirmed"
    # Only first-person explicit typed assertions are classified as direct reports.
    if re.search(r"(?:^|[。！!，,；;\n])\s*我", text):
        return "user_direct"
    return "unconfirmed"


def seen_event(conn: sqlite3.Connection, memory_id: str, event_id: str) -> bool:
    if conn.execute("PRAGMA user_version").fetchone()[0] < 8:
        return False
    return (
        conn.execute(
            """SELECT 1 FROM memory_revisions WHERE memory_id=? AND source_event=?
            UNION ALL SELECT 1 FROM memory_write_receipts WHERE memory_id=? AND event_id=? LIMIT 1""",
            (memory_id, event_id, memory_id, event_id),
        ).fetchone()
        is not None
    )


def remember_event(conn: sqlite3.Connection, memory_id: str, event_id: str) -> None:
    """No content copy or confidence boost for an accepted repeated statement."""
    if conn.execute("PRAGMA user_version").fetchone()[0] >= 8:
        conn.execute(
            "INSERT OR IGNORE INTO memory_write_receipts VALUES(?,?)", (memory_id, event_id)
        )


def turn_seen(conn: sqlite3.Connection, event_id: str) -> bool:
    return (
        conn.execute("PRAGMA user_version").fetchone()[0] >= 8
        and conn.execute(
            """SELECT 1 FROM memory_turn_receipts WHERE event_id=?
        UNION ALL SELECT 1 FROM memory_revisions WHERE source_event=?
        UNION ALL SELECT 1 FROM memory_write_receipts WHERE event_id=? LIMIT 1""",
            (event_id, event_id, event_id),
        ).fetchone()
        is not None
    )


def remember_turn(conn: sqlite3.Connection, event_id: str) -> None:
    if conn.execute("PRAGMA user_version").fetchone()[0] >= 8:
        conn.execute("INSERT OR IGNORE INTO memory_turn_receipts VALUES(?)", (event_id,))


def _row(conn: sqlite3.Connection, memory_id: str):
    row = conn.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
    if row is None:
        raise ValueError("Memory to capture does not exist")
    return row


def _matches(revision, row) -> bool:
    # scope_at_capture is frozen provenance, not a mutable authorization grant.
    return all(
        revision[revision_key] == row[row_key]
        for revision_key, row_key in (
            ("owner_snapshot", "owner"),
            ("origin_scope_snapshot", "origin_scope"),
            ("content", "content"),
            ("evidence", "evidence"),
            ("source_event", "source_event"),
            ("epistemic", "epistemic"),
            ("confidence", "confidence"),
        )
    )


def _privacy_caps(row) -> str:
    if row["kind"] == "context" and row["key"].startswith(("vision:", "speech:")):
        try:
            policy = json.loads(row["content"])["media_policy"]
            if (
                not isinstance(policy, dict)
                or set(policy) != {"version", "cloud_allowed"}
                or type(policy.get("version")) is not int
                or policy["version"] != 1
                or type(policy.get("cloud_allowed")) is not bool
            ):
                return "legacy_unknown_restrictive"
            return "explicit_policy_required" if policy["cloud_allowed"] else "local_only"
        except (TypeError, ValueError, KeyError, AttributeError):
            return "legacy_unknown_restrictive"
    return "explicit_policy_required"


def before_update(conn: sqlite3.Connection, memory_id: str) -> str | None:
    """Capture a still-live untracked row before overwriting; never invent lost past."""
    if not conn.in_transaction:
        raise RuntimeError("Memory capture requires a caller transaction")
    if conn.execute("PRAGMA user_version").fetchone()[0] < 8:
        return None
    row = _row(conn, memory_id)
    head = conn.execute(
        "SELECT r.* FROM memory_v2_meta v JOIN memory_revisions r ON r.id=v.current_revision_id WHERE v.memory_id=?",
        (memory_id,),
    ).fetchone()
    if head is not None:
        if head["status"] != "current" or not _matches(head, row):
            raise RuntimeError("Current memory revision is inconsistent")
        return head["id"]
    return capture(
        conn,
        memory_id,
        writer="legacy_live_snapshot",
        source_kind="unconfirmed",
        write_kind="legacy_capture",
    )


def capture(
    conn: sqlite3.Connection,
    memory_id: str,
    *,
    writer: str,
    source_kind: SourceKind,
    write_kind: WriteKind = "initial",
    change_kind: ChangeKind | None = None,
) -> str | None:
    """Capture a successful SQL write in its caller's transaction; does not commit.

    Unknown real-world, assertion and validity times stay NULL. events.created_at
    is only a local receipt/processing record, never the reported event time.
    Neutral snapshots retain the CHECK-compatible legacy marker. C1 writers
    supply only rule-checked semantic change kinds; write_kind stays mechanical.
    """
    if not conn.in_transaction:
        raise RuntimeError("Memory capture requires a caller transaction")
    # Compatibility with legacy repositories used by migration fixtures. Normal
    # Storage.initialize upgrades before any runtime writer is enabled.
    if conn.execute("PRAGMA user_version").fetchone()[0] < 8:
        return None
    row = _row(conn, memory_id)
    latest = conn.execute(
        "SELECT * FROM memory_revisions WHERE memory_id=? ORDER BY revision_no DESC LIMIT 1",
        (memory_id,),
    ).fetchone()
    if latest and latest["status"] == "current" and _matches(latest, row):
        return latest["id"]
    if (
        latest
        and write_kind != "legacy_capture"
        and seen_event(conn, memory_id, row["source_event"])
    ):
        raise ValueError("Memory source event was already captured")
    event = conn.execute(
        "SELECT created_at FROM events WHERE id=?", (row["source_event"],)
    ).fetchone()
    if event is None:
        raise ValueError("Memory source event does not exist")
    if row["epistemic"] == "inferred":
        allowed = {"third_party", "unconfirmed", "ai_inference"}
        if writer in {
            "memory.pending_claim",
            "memory.claim_confirmation",
            "memory.claim_lifecycle",
        }:
            allowed.add("user_direct")
        if source_kind not in allowed:
            source_kind = "ai_inference"
    elif source_kind == "ai_inference":
        raise ValueError("Inferred source must retain inferred epistemic status")
    now = datetime.now(UTC)
    identifier = uuid4().hex
    provenance = RevisionProvenance(
        revision_id=identifier, source_kind=source_kind, write_kind=write_kind, writer=writer
    )
    legacy = write_kind == "legacy_capture"
    revision = MemoryRevision(
        id=identifier,
        memory_id=memory_id,
        revision_no=latest["revision_no"] + 1 if latest else 1,
        previous_revision_id=latest["id"] if latest else None,
        change_kind=change_kind
        or ("fact_correction" if write_kind == "correction" else "legacy_current_snapshot"),
        source_event=row["source_event"],
        owner_snapshot=row["owner"],
        origin_scope_snapshot=row["origin_scope"],
        scope_at_capture=row["scope"],
        grant_basis="current_row_only_no_history_grant",
        content=row["content"],
        evidence=row["evidence"],
        epistemic=row["epistemic"],
        confidence=float(row["confidence"]),
        legacy_occurred_at=row["occurred_at"],
        legacy_updated_at=row["updated_at"],
        legacy_processing_at=event[0],
        received_at=None if legacy else datetime.fromisoformat(event[0]),
        recorded_at=None if legacy else now,
        revised_at=now if latest and not legacy else None,
        captured_at=now,
        privacy_caps=_privacy_caps(row),
    )
    if latest:
        # The schema-7 safety trigger has just invalidated the former head.
        # Preserve genuinely older status; only close the immediate predecessor.
        if latest["status"] in {"current", "legacy_invalidated"}:
            conn.execute(
                "UPDATE memory_revisions SET status=? WHERE id=?",
                ("corrected" if write_kind == "correction" else "superseded", latest["id"]),
            )
    data = revision.model_dump(mode="json")
    columns = ",".join(data)
    placeholders = ",".join("?" for _ in data)
    conn.execute(
        f"INSERT INTO memory_revisions({columns}) VALUES({placeholders})", tuple(data.values())
    )
    conn.execute(
        "INSERT INTO memory_revision_provenance VALUES(?,?,?,?)",
        tuple(provenance.model_dump().values()),
    )
    conn.execute(
        "UPDATE memory_v2_meta SET current_revision_id=?,capture_state='versioned' WHERE memory_id=?",
        (identifier, memory_id),
    )
    remember_event(conn, memory_id, row["source_event"])
    return identifier


def restore_acl_head(conn: sqlite3.Connection, memory_id: str, revision_id: str | None) -> None:
    """ACL-only updates are not new facts and never authorize historical content."""
    if revision_id is None:
        return
    row = _row(conn, memory_id)
    head = conn.execute(
        "SELECT * FROM memory_revisions WHERE id=? AND memory_id=?", (revision_id, memory_id)
    ).fetchone()
    if head is None or not _matches(head, row):
        raise RuntimeError("ACL update changed memory content")
    conn.execute("UPDATE memory_revisions SET status='current' WHERE id=?", (revision_id,))
    conn.execute(
        "UPDATE memory_v2_meta SET current_revision_id=?,capture_state='versioned' WHERE memory_id=?",
        (revision_id, memory_id),
    )


def integrity_check(conn: sqlite3.Connection) -> None:
    if conn.execute("""SELECT 1 FROM memory_revisions r
        LEFT JOIN memory_revision_provenance p ON p.revision_id=r.id
        WHERE p.revision_id IS NULL OR (r.epistemic='inferred'
          AND p.source_kind NOT IN ('ai_inference','third_party','unconfirmed')
          AND NOT (p.source_kind='user_direct' AND p.writer IN
            ('memory.pending_claim','memory.claim_confirmation','memory.claim_lifecycle')))
        LIMIT 1""").fetchone():
        raise RuntimeError("Inconsistent memory revision provenance")
