"""Unconfirmed claim capture and fixed-label cognition audit in the existing store."""

import json
from datetime import UTC, datetime
from uuid import uuid4

from .memory_versions import capture, remember_event


def record_change(conn, memory_id, revision_id, decision):
    conn.execute(
        "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,'memory_change',?,?)",
        (
            datetime.now(UTC).isoformat(),
            revision_id or memory_id,
            json.dumps(
                {
                    "memory_id": memory_id,
                    "revision_id": revision_id,
                    "classification": decision.category,
                    "reason": decision.reason,
                },
                sort_keys=True,
            ),
        ),
    )


def pending_claim(conn, owner, scope, event_id, draft, decision, old_id=None):
    from .memory import tokenize

    content = json.dumps(
        {
            "claim": draft.evidence,
            "classification": decision.category,
            "source_kind": decision.source_kind,
            "requested_kind": draft.kind,
            "requested_key": draft.key,
            "notice": "待核实陈述或意向；不是当事人已确认的当前事实，也不是新的操作许可。",
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    existing = conn.execute(
        "SELECT id FROM memories WHERE owner=? AND scope=? AND kind='context' AND content=?",
        (owner, scope, content),
    ).fetchone()
    if existing:
        remember_event(conn, existing[0], event_id)
        if old_id and old_id != existing[0]:
            conn.execute("INSERT OR IGNORE INTO memory_links VALUES(?,?)", (old_id, existing[0]))
        return existing[0]
    identifier = uuid4().hex
    at = conn.execute("SELECT created_at FROM events WHERE id=?", (event_id,)).fetchone()[0]
    conn.execute(
        "INSERT INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            identifier,
            owner,
            scope,
            scope,
            "context",
            "claim:" + identifier,
            content,
            draft.evidence,
            event_id,
            min(draft.confidence, 0.6),
            "inferred",
            at,
            datetime.now(UTC).isoformat(),
            tokenize(content),
        ),
    )
    if old_id:
        # This records the comparison's invalidation dependency, not identity,
        # factual agreement or a causal link to the person named in the claim.
        conn.execute("INSERT OR IGNORE INTO memory_links VALUES(?,?)", (old_id, identifier))
    revision = capture(
        conn,
        identifier,
        writer="memory.pending_claim",
        source_kind=decision.source_kind,
        change_kind="unresolved_conflict",
    )
    record_change(conn, identifier, revision, decision)
    return identifier
