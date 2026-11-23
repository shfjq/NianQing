"""Generation-time body-free dialogue origin receipts; never legacy backfill.

This is not an independent freshness root. Reuse D2 to verify current sources.
Normal bounded history trimming may remove dialogue text without revoking its
original receipt; authorized privacy removal erases this metadata as well.
"""

import json

from .storage import utc_now
from .writer_sources import digest

CATEGORY = "dialogue_origin_v1"
MAX_ROWS = 1024


def _reads(conn, event_id, owner, scope):
    receipt = conn.execute(
        "SELECT * FROM dialogue_read_receipts WHERE event_id=? AND owner=? AND scope=?",
        (event_id, owner, scope),
    ).fetchone()
    if receipt is None:
        return None
    memories = conn.execute(
        "SELECT * FROM dialogue_memory_reads WHERE event_id=? ORDER BY memory_id,revision_id,role,via_event LIMIT ?",
        (event_id, MAX_ROWS + 1),
    ).fetchall()
    history = conn.execute(
        "SELECT * FROM dialogue_history_reads WHERE event_id=? ORDER BY history_event_id LIMIT ?",
        (event_id, MAX_ROWS + 1),
    ).fetchall()
    if len(memories) > MAX_ROWS or len(history) > MAX_ROWS:
        return None
    return digest([dict(receipt), [dict(r) for r in memories], [dict(r) for r in history]])


def record(conn, event_id, owner, scope, prompt, response):
    """Only the real reply writer calls this inside its reply transaction."""
    if not conn.in_transaction:
        raise RuntimeError("Dialogue origin requires the reply transaction")
    if conn.execute("PRAGMA user_version").fetchone()[0] < 9:
        return  # Frozen old-schema migration fixtures cannot manufacture this proof.
    reads_hash = _reads(conn, event_id, owner, scope)
    if reads_hash is None:
        raise ValueError("Dialogue origin input budget or receipt unavailable")
    payload = {
        "format": 1,
        "event_id": event_id,
        "owner": owner,
        "scope": scope,
        "body_hash": digest({"prompt": prompt, "response": response}),
        "reads_hash": reads_hash,
    }
    row = conn.execute("SELECT * FROM dialogue WHERE event_id=?", (event_id,)).fetchone()
    if row is not None and (
        (row["owner"], row["scope"]) != (owner, scope)
        or digest({"prompt": row["prompt"], "response": row["response"]}) != payload["body_hash"]
    ):
        raise ValueError("Dialogue body changed before origin commit")
    if conn.execute(
        "SELECT 1 FROM audit WHERE category=? AND event_id=?", (CATEGORY, event_id)
    ).fetchone():
        raise ValueError("Dialogue origin cannot be re-signed")
    conn.execute(
        "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
        (utc_now(), CATEGORY, event_id, json.dumps(payload, sort_keys=True)),
    )


def read(conn, event_id, owner, scope):
    rows = conn.execute(
        "SELECT outcome FROM audit WHERE category=? AND event_id=? LIMIT 2", (CATEGORY, event_id)
    ).fetchall()
    if len(rows) != 1 or len(rows[0][0]) > 4096:
        return None
    try:
        value = json.loads(rows[0][0])
        if set(value) != {"format", "event_id", "owner", "scope", "body_hash", "reads_hash"}:
            return None
        if (
            type(value["format"]) is not int
            or value["format"] != 1
            or (value["event_id"], value["owner"], value["scope"]) != (event_id, owner, scope)
            or value["reads_hash"] != _reads(conn, event_id, owner, scope)
        ):
            return None
        event = conn.execute(
            "SELECT actor,scope,status FROM events WHERE id=?", (event_id,)
        ).fetchone()
        if event is None or tuple(event) != (owner, scope, "generated"):
            return None
        row = conn.execute("SELECT * FROM dialogue WHERE event_id=?", (event_id,)).fetchone()
        if row is not None and (
            (row["owner"], row["scope"]) != (owner, scope)
            or digest({"prompt": row["prompt"], "response": row["response"]}) != value["body_hash"]
        ):
            return None
        return value
    except (TypeError, ValueError, KeyError):
        return None


def forget(conn, event_id):
    conn.execute("DELETE FROM audit WHERE category=? AND event_id=?", (CATEGORY, event_id))
