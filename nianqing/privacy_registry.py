"""Bind a database to an independent, body-free privacy journal.

The journal is not a memory database or an independently fresh trust anchor.
Restore callers must supply an externally retained latest checkpoint.
"""

import json
from datetime import UTC, datetime

from .privacy_journal import JournalError


def binding(conn):
    row = conn.execute(
        "SELECT outcome FROM audit WHERE category='privacy_registry' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return None
    try:
        data = json.loads(row[0])
        if set(data) != {"ledger_id", "format"} or data["format"] != 1:
            raise ValueError
        return data["ledger_id"]
    except (TypeError, ValueError, KeyError):
        raise JournalError("privacy_binding_invalid") from None


def ensure(conn, journal):
    identifier = binding(conn)
    if identifier is None:
        if journal.path.exists():
            raise JournalError("privacy_unbound_journal_requires_review")
        identifier = journal.create()
        conn.execute(
            "INSERT INTO audit(at,category,outcome) VALUES(?,'privacy_registry',?)",
            (datetime.now(UTC).isoformat(), json.dumps({"ledger_id": identifier, "format": 1})),
        )
    records = journal.load()
    if journal.checkpoint()["ledger_id"] != identifier:
        raise JournalError("privacy_lineage_mismatch")
    # A stale database with the current journal cannot quietly start. An intent
    # without an applied marker is uncertain even if it was never completed.
    for record in records:
        if (
            record["kind"] == "intent"
            and not conn.execute(
                "SELECT 1 FROM audit WHERE category='privacy_applied' AND event_id=?",
                (record["event_id"],),
            ).fetchone()
        ):
            raise JournalError("privacy_reconciliation_required")
    return identifier


def intent(conn, journal, ids, owner, action):
    if not conn.in_transaction:
        raise JournalError("privacy_intent_requires_transaction")
    schema = conn.execute("PRAGMA user_version").fetchone()[0]
    if schema not in {8, 9}:
        raise JournalError("privacy_schema_unsupported")
    # Acquire the writer reservation even if a trusted caller used BEGIN rather
    # than BEGIN IMMEDIATE. Application journal writers share this DB lock.
    conn.execute("UPDATE audit SET outcome=outcome WHERE 0")
    ensure(conn, journal)
    targets = []
    for identifier in sorted(set(ids)):
        row = conn.execute("SELECT owner FROM memories WHERE id=?", (identifier,)).fetchone()
        if row:
            targets.append({"memory_id": identifier, "owner": row[0]})
    if not targets:
        return None
    from .privacy_proof import BOUND, bound, capture

    proof = capture(conn, [t["memory_id"] for t in targets], owner, action)
    event_id = journal.intent(owner, targets, action, schema=schema, proof=proof)
    if proof is not None:
        record = next(r for r in journal.load() if r["event_id"] == event_id)
        conn.execute(
            "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
            (
                datetime.now(UTC).isoformat(),
                BOUND,
                event_id,
                bound(record, journal.checkpoint()["ledger_id"]),
            ),
        )
    # This marker commits atomically with the existing deletion/state withdrawal.
    conn.execute(
        "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,'privacy_applied',?,?)",
        (datetime.now(UTC).isoformat(), event_id, action),
    )
    return event_id
