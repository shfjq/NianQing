"""Retire current conclusions after a real change without declaring past events false."""

import json
from datetime import UTC, datetime

MAX_RETIRE_SCAN_ROWS = 16384
MAX_RETIRE_EVIDENCE_CHARS = 1024 * 1024


def _retirement_plan(conn, memory_id):
    """Prove the complete bounded plan before cancelling or deleting anything.

    No guessed evidence repair: an unreadable ledger or a cross-person edge
    aborts the caller's transaction. Completed real experiences remain anchors
    for later privacy deletion rather than becoming newly generated events.
    """
    from .memory import MemoryStore

    root = conn.execute("SELECT owner FROM memories WHERE id=?", (memory_id,)).fetchone()
    if root is None:
        raise RuntimeError("retirement_source_missing")
    owner = root[0]
    affected = set(MemoryStore._dependent_ids(conn, [memory_id]))
    stale = set()
    for identifier in affected - {memory_id}:
        row = conn.execute(
            "SELECT owner,kind,epistemic FROM memories WHERE id=?", (identifier,)
        ).fetchone()
        if not row or row["owner"] != owner:
            raise RuntimeError("retirement_owner_mismatch")
        if not (row["kind"] == "self_experience" and row["epistemic"] == "observed"):
            stale.add(identifier)

    # The legacy evidence columns are JSON arrays and cannot be indexed by
    # source. Bound these scans explicitly and validate before the first write.
    snapshots = {}
    remaining = MAX_RETIRE_SCAN_ROWS
    evidence_chars = MAX_RETIRE_EVIDENCE_CHARS
    columns = {
        "goals": "id,owner,parent_id,evidence,status",
        "activities": "id,owner,status,goal_id,evidence",
        "activity_decisions": "id,owner,executed,evidence",
        "qq_operations": "id,actor,status,evidence",
        "persona_history": "id,layer,field,evidence",
    }
    for table, fields in columns.items():
        rows = conn.execute(f"SELECT {fields} FROM {table} LIMIT ?", (remaining + 1,)).fetchall()
        remaining -= len(rows)
        if remaining < 0:
            raise RuntimeError("retirement_budget_exceeded")
        for row in rows:
            if not isinstance(row["evidence"], str):
                raise RuntimeError("retirement_evidence_unverifiable")
            evidence_chars -= len(row["evidence"])
            if evidence_chars < 0:
                raise RuntimeError("retirement_budget_exceeded")
            try:
                ids = json.loads(row["evidence"])
            except (TypeError, ValueError) as exc:
                raise RuntimeError("retirement_evidence_unverifiable") from exc
            if (
                table == "persona_history"
                and row["layer"] == "core"
                and row["field"] == "configuration"
                and ids == {"source": "configuration"}
            ):
                # Administrator configuration has an explicit non-memory
                # provenance contract; it is not a missing dependency ledger.
                continue
            if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
                raise RuntimeError("retirement_evidence_unverifiable")
            if affected.intersection(ids):
                field = "actor" if table == "qq_operations" else "owner"
                if field in row.keys() and row[field] != owner:
                    raise RuntimeError("retirement_owner_mismatch")
        snapshots[table] = rows

    goals = {
        row["id"]
        for row in snapshots["goals"]
        if affected.intersection(json.loads(row["evidence"]))
    }
    while True:
        children = {row["id"] for row in snapshots["goals"] if row["parent_id"] in goals}
        if children <= goals:
            break
        goals |= children
    if any(row["owner"] != owner for row in snapshots["goals"] if row["id"] in goals):
        raise RuntimeError("retirement_owner_mismatch")
    if any(row["owner"] != owner for row in snapshots["activities"] if row["goal_id"] in goals):
        raise RuntimeError("retirement_owner_mismatch")

    # Compute all evidence rebinding before destructive SQL, without recursive
    # Python calls or inventing a source when a damaged graph has no anchor.
    replacements = {}
    for identifier in stale:
        pending, inspected, anchors = {identifier}, set(), set()
        while pending:
            current = pending.pop()
            if current not in stale:
                anchors.add(current)
                continue
            if current in inspected:
                continue
            inspected.add(current)
            parents = conn.execute(
                "SELECT source_id FROM memory_links WHERE derived_id=? LIMIT ?",
                (current, remaining + 1),
            ).fetchall()
            remaining -= len(parents)
            if remaining < 0:
                raise RuntimeError("retirement_budget_exceeded")
            for parent in parents:
                source = conn.execute(
                    "SELECT owner FROM memories WHERE id=?", (parent[0],)
                ).fetchone()
                if not source or source[0] != owner:
                    raise RuntimeError("retirement_owner_mismatch")
                pending.add(parent[0])
        if not anchors:
            raise RuntimeError("retirement_evidence_unverifiable")
        replacements[identifier] = anchors
    return affected, stale, goals, snapshots, replacements


def retire_current(conn, memory_id, event_id):
    now = datetime.now(UTC).isoformat()
    affected, stale_set, goals, snapshots, replacements = _retirement_plan(conn, memory_id)
    for identifier in goals:
        goal = conn.execute("SELECT status FROM goals WHERE id=?", (identifier,)).fetchone()
        if goal["status"] in {"completed", "failed", "cancelled"}:
            continue
        conn.execute(
            "UPDATE goals SET status='cancelled',updated_at=? WHERE id=?", (now, identifier)
        )
        # Progress is unchanged; cancellation is not a newly executed activity.
        conn.execute(
            "INSERT INTO goal_history VALUES(lower(hex(randomblob(16))),?,?,?,?)",
            (
                identifier,
                event_id,
                now,
                json.dumps(
                    {
                        "from": goal["status"],
                        "to": "cancelled",
                        "reason": "current_evidence_changed",
                    }
                ),
            ),
        )
    for row in snapshots["activities"]:
        if row["status"] in {"pending", "running"} and (
            row["goal_id"] in goals or affected.intersection(json.loads(row["evidence"]))
        ):
            conn.execute(
                "UPDATE activities SET status='cancelled',finished_at=?,payload='{}',decision='current_evidence_changed',result='current_evidence_changed' WHERE id=?",
                (now, row["id"]),
            )
    for row in snapshots["activity_decisions"]:
        if not row["executed"] and affected.intersection(json.loads(row["evidence"])):
            conn.execute("DELETE FROM activity_decisions WHERE id=?", (row["id"],))
    for row in snapshots["qq_operations"]:
        if row["status"] in {"pending", "running"} and affected.intersection(
            json.loads(row["evidence"])
        ):
            conn.execute(
                "UPDATE qq_operations SET status=?,payload='{}',evidence='[]',result=? WHERE id=?",
                (
                    "unknown" if row["status"] == "running" else "cancelled",
                    '{"error":"current_evidence_changed"}',
                    row["id"],
                ),
            )
    for identifier in affected:
        conn.execute(
            "DELETE FROM activity_triggers WHERE memory_id=? AND processed_at IS NULL",
            (identifier,),
        )
    # Retained completed records must not lose their privacy deletion path when
    # a current summary is removed. Rebind its hard evidence to surviving source
    # IDs, without changing progress, results, event times or personality values.
    for table in ("goals", "activities", "activity_decisions", "qq_operations", "persona_history"):
        for row in snapshots[table]:
            retained = conn.execute(
                f"SELECT evidence FROM {table} WHERE id=?", (row["id"],)
            ).fetchone()
            if retained is None:
                continue
            ids = json.loads(retained[0])
            if not isinstance(ids, list):
                continue
            if not stale_set.intersection(ids):
                continue
            new_ids = set()
            for identifier in ids:
                new_ids |= replacements.get(identifier, {identifier})
            conn.execute(
                f"UPDATE {table} SET evidence=? WHERE id=?",
                (json.dumps(sorted(new_ids)), row["id"]),
            )
    # Current summaries are no longer a reliable description of the current slot.
    # Root personality/social evidence and completed ledgers are left intact.
    # Deleting a stale summary cascades its own social references. Its first
    # source event may also be a still-valid root consent: do not revoke that
    # independent consent merely because a current summary was retired.
    from .writer_sources import forget_social

    forget_social(conn, list(stale_set))
    conn.executemany("DELETE FROM memories WHERE id=?", [(identifier,) for identifier in stale_set])
