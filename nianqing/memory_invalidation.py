"""Retire current conclusions after a real change without declaring past events false."""

import json
from datetime import UTC, datetime


def retire_current(conn, memory_id, event_id):
    from .memory import MemoryStore

    now = datetime.now(UTC).isoformat()
    affected = set(MemoryStore._dependent_ids(conn, [memory_id]))
    stale = []
    for identifier in affected - {memory_id}:
        row = conn.execute(
            "SELECT kind,epistemic FROM memories WHERE id=?", (identifier,)
        ).fetchone()
        # A completed observed experience is still real after its context changes.
        if row and not (row["kind"] == "self_experience" and row["epistemic"] == "observed"):
            stale.append(identifier)
    goals = {
        row["id"]
        for row in conn.execute("SELECT id,evidence FROM goals")
        if affected.intersection(json.loads(row["evidence"]))
    }
    while True:
        children = {
            row["id"]
            for row in conn.execute("SELECT id,parent_id FROM goals")
            if row["parent_id"] in goals
        }
        if children <= goals:
            break
        goals |= children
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
    for row in conn.execute("SELECT id,status,goal_id,evidence FROM activities").fetchall():
        if row["status"] in {"pending", "running"} and (
            row["goal_id"] in goals or affected.intersection(json.loads(row["evidence"]))
        ):
            conn.execute(
                "UPDATE activities SET status='cancelled',finished_at=?,payload='{}',result='current_evidence_changed' WHERE id=?",
                (now, row["id"]),
            )
    for row in conn.execute("SELECT id,executed,evidence FROM activity_decisions").fetchall():
        if not row["executed"] and affected.intersection(json.loads(row["evidence"])):
            conn.execute("DELETE FROM activity_decisions WHERE id=?", (row["id"],))
    for row in conn.execute("SELECT id,status,evidence FROM qq_operations").fetchall():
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
    stale_set = set(stale)

    def anchors(identifier, visited):
        if identifier not in stale_set:
            return {identifier}
        if identifier in visited:
            return set()
        result = set()
        for source in conn.execute(
            "SELECT source_id FROM memory_links WHERE derived_id=?", (identifier,)
        ):
            result |= anchors(source[0], visited | {identifier})
        return result or {memory_id}

    replacements = {identifier: anchors(identifier, set()) for identifier in stale}
    for table in ("goals", "activities", "activity_decisions", "qq_operations", "persona_history"):
        for row in conn.execute(f"SELECT id,evidence FROM {table}").fetchall():
            ids = json.loads(row["evidence"])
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
    conn.executemany("DELETE FROM memories WHERE id=?", [(identifier,) for identifier in stale])
