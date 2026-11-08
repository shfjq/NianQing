"""Version-bound self-report evidence and conservative C2-B reassessment.

No voting, independent truth verification, or replay of social/growth events.
An operation's receipt and the statement supporting its result are distinct.
"""

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .memory_changes import classify_change
from .memory_versions import before_update, capture
from .storage import utc_now

REASSESSMENT_WRITER = "memory.evidence_reassessment"


class ConfirmationEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)
    format: Literal[1] = 1
    statement: str = Field(min_length=1, max_length=1500)
    source_event: str = Field(min_length=1)
    target_revision: str = Field(min_length=1)
    role: Literal["primary", "supplementary"]


def primary(conn, target, evidence_revision, evidence_event):
    """Role belongs to a particular fact version, not to a permanent claim ID."""
    writer = conn.execute(
        "SELECT writer FROM memory_revision_provenance WHERE revision_id=?", (target["id"],)
    ).fetchone()
    if not writer:
        return False
    snapshot = conn.execute(
        "SELECT content FROM memory_revisions WHERE id=?", (evidence_revision,)
    ).fetchone()
    try:
        payload = json.loads(snapshot[0]) if snapshot else None
        if not isinstance(payload, dict):
            return False
        legacy = "confirmation" not in payload
    except (TypeError, ValueError):
        return False
    if (
        legacy
        and writer[0] == "memory.claim_confirmation"
        and target["source_event"] == evidence_event
    ):
        return True  # Read-compatible with the C2-A primary evidence contract.
    return (
        writer[0] in {"memory.claim_confirmation", REASSESSMENT_WRITER}
        and conn.execute(
            """SELECT 1 FROM memory_associations WHERE source_revision=?
        AND relation_type='derived_from' AND target_revision=? AND evidence_revision=?""",
            (target["id"], evidence_revision, evidence_revision),
        ).fetchone()
        is not None
    )


def live_event(conn, event_id, owner, origin_scope):
    return (
        conn.execute(
            """SELECT 1 FROM events e JOIN runs r ON r.id=e.run_id
        WHERE e.id=? AND e.actor=? AND e.scope=? AND (e.status='generated' OR
        (e.status='processing' AND r.stopped_at IS NULL AND NOT EXISTS
          (SELECT 1 FROM runtime_state rt WHERE rt.id=1 AND rt.run_id!=e.run_id)))""",
            (event_id, owner, origin_scope),
        ).fetchone()
        is not None
    )


def proofs(conn, target, *, exclude_claim=None, exclude_events=(), access_scope=None):
    """Only current, exact-version, authenticated original statements qualify.

    Legacy supplementary confirmations lack the original statement; never infer
    or backfill it from a candidate or the fact they once referred to.
    """
    from .memory_evidence import WRITER, _value

    fact = conn.execute(
        """SELECT m.* FROM memories m JOIN memory_v2_meta v ON v.memory_id=m.id
        WHERE m.id=? AND v.current_revision_id=?""",
        (target["memory_id"], target["id"]),
    ).fetchone()
    if (
        not fact
        or target["status"] != "current"
        or not live_event(conn, target["source_event"], fact["owner"], fact["origin_scope"])
    ):
        return []
    writer = conn.execute(
        "SELECT writer FROM memory_revision_provenance WHERE revision_id=?", (target["id"],)
    ).fetchone()[0]
    rows = conn.execute(
        """SELECT s.* FROM memory_associations a
        JOIN memory_revisions s ON s.id=a.source_revision
        JOIN memory_v2_meta v ON v.current_revision_id=s.id AND v.memory_id=s.memory_id
        JOIN memory_revision_provenance p ON p.revision_id=s.id
        WHERE a.target_revision=? AND a.relation_type='supports' AND a.status='active'
          AND a.evidence_revision=s.id AND s.status='current'
          AND p.writer=? AND p.source_kind='user_direct'
        ORDER BY s.recorded_at DESC,s.id LIMIT 64""",
        (target["id"], WRITER),
    ).fetchall()
    # One event is one source. Its real primary binding must win over newer
    # supplementary references to the same event, including on ordinary reads.
    rows = sorted(
        rows, key=lambda r: primary(conn, target, r["id"], r["source_event"]), reverse=True
    )
    accepted, events = [], set(exclude_events)
    for revision in rows:
        if revision["memory_id"] == exclude_claim or revision["source_event"] in events:
            continue
        claim = conn.execute(
            "SELECT * FROM memories WHERE id=?", (revision["memory_id"],)
        ).fetchone()
        try:
            data = json.loads(revision["content"])
            evidence = ConfirmationEvidence.model_validate(data["confirmation"])
        except (KeyError, TypeError, ValueError, ValidationError):
            continue
        admission = conn.execute(
            "SELECT * FROM memory_revisions WHERE id=?",
            (evidence.target_revision,),
        ).fetchone()
        if (
            not claim
            or claim["kind"] != "context"
            or not claim["key"].startswith("claim:")
            or claim["epistemic"] != "inferred"
            or data.get("state") != "confirmed"
            or data.get("independently_verified") is not False
            or data.get("source_kind") != "user_direct"
            or data.get("fact_id") != fact["id"]
            or data.get("requested_kind") != fact["kind"]
            or data.get("requested_key") != fact["key"]
            or data.get("fact_revision") != evidence.target_revision
            or not admission
            or admission["memory_id"] != fact["id"]
            or admission["owner_snapshot"] != fact["owner"]
            or admission["origin_scope_snapshot"] != fact["origin_scope"]
            or evidence.role
            != (
                "primary"
                if primary(conn, admission, revision["id"], evidence.source_event)
                else "supplementary"
            )
            or claim["content"] != revision["content"]
            or claim["evidence"] != evidence.statement
            or revision["evidence"] != evidence.statement
            or claim["source_event"] != evidence.source_event
            or revision["source_event"] != evidence.source_event
            or claim["owner"] != fact["owner"]
            or revision["owner_snapshot"] != fact["owner"]
            or claim["origin_scope"] != fact["origin_scope"]
            or revision["origin_scope_snapshot"] != fact["origin_scope"]
            or claim["scope"] not in (fact["scope"], "@shared")
            or (access_scope is not None and claim["scope"] not in (access_scope, "@shared"))
            or (evidence.target_revision != target["id"] and writer != REASSESSMENT_WRITER)
            or not live_event(conn, evidence.source_event, fact["owner"], fact["origin_scope"])
        ):
            continue
        value = _value(evidence.statement, fact["key"])
        decision = classify_change(
            old=None,
            content=evidence.statement,
            evidence=evidence.statement,
            statement=evidence.statement,
            kind=fact["kind"],
            key=fact["key"],
        )
        if (
            value is None
            or value != _value(target["content"], fact["key"])
            or decision.pending
            or decision.source_kind != "user_direct"
        ):
            continue
        # An evidence record derived from the failing claim or fact is not an
        # independent source, even if somebody gave it a different event ID.
        forbidden = [fact["id"]] + ([exclude_claim] if exclude_claim else [])
        if conn.execute(
            """WITH RECURSIVE sources(id) AS (SELECT ? UNION
            SELECT l.source_id FROM memory_links l JOIN sources s ON l.derived_id=s.id)
            SELECT 1 FROM sources WHERE id IN ("""
            + ",".join("?" for _ in forbidden)
            + ") LIMIT 1",
            [claim["id"], *forbidden],
        ).fetchone():
            continue
        events.add(evidence.source_event)
        accepted.append(
            {
                "claim_id": claim["id"],
                "revision_id": revision["id"],
                "evidence": evidence,
                "role": "primary"
                if primary(conn, target, revision["id"], evidence.source_event)
                else "supplementary",
            }
        )
    return accepted


def restore_acl_bindings(conn, revision_id):
    """ACL-only updates keep the same head; restore only current endpoint links.

    Lifecycle changes move a head and cannot pass this check. Access is still
    independently checked against the actual source ACL, never this status bit.
    """
    if revision_id is None or conn.execute("PRAGMA user_version").fetchone()[0] < 8:
        return
    conn.execute(
        """UPDATE memory_associations SET status='active'
        WHERE (source_revision=? OR target_revision=?)
          AND relation_type IN ('supports','derived_from')
          AND source_revision IN (SELECT current_revision_id FROM memory_v2_meta)
          AND target_revision IN (SELECT current_revision_id FROM memory_v2_meta)
          AND evidence_revision IN (SELECT current_revision_id FROM memory_v2_meta)
          AND (source_revision IN (SELECT revision_id FROM memory_revision_provenance
                 WHERE writer='memory.claim_confirmation')
            OR target_revision IN (SELECT revision_id FROM memory_revision_provenance
                 WHERE writer='memory.claim_confirmation'))""",
        (revision_id, revision_id),
    )


def reproject(store, conn, target, candidates, event_id, withdrawn_event):
    """Retain the same supported slot, not the old evidence or old side effects."""
    from .memory import tokenize
    from .memory_evidence import _link

    selected = candidates[0]
    root = target["memory_id"]
    # Current summaries may quote predicates not warranted by the replacement
    # (e.g. moved vs currently lives). Keep root-based valid cognition/goal
    # progress, conservatively discard old derived excerpts instead of guessing.
    store._purge(conn, [i for i in store._dependent_ids(conn, [root]) if i != root])
    store._withdraw_social(conn, [root], event_id, [withdrawn_event])
    conn.execute(
        """DELETE FROM memory_links WHERE derived_id=? AND source_id IN
        (SELECT id FROM memories WHERE kind='context' AND key LIKE 'claim:%')""",
        (root,),
    )
    before_update(conn, root)
    text = selected["evidence"].statement
    conn.execute(
        """UPDATE memories SET content=?,evidence=?,source_event=?,confidence=min(confidence,0.8),
        epistemic='reported',updated_at=?,tokens=? WHERE id=?""",
        (text, text, event_id, utc_now(), tokenize(text), root),
    )
    revision = capture(
        conn,
        root,
        writer=REASSESSMENT_WRITER,
        source_kind="unconfirmed",
        write_kind="update",
        change_kind="revocation",
    )
    for candidate in candidates:
        _link(
            conn, candidate["revision_id"], "supports", revision, evidence=candidate["revision_id"]
        )
    _link(conn, revision, "derived_from", selected["revision_id"], evidence=selected["revision_id"])
    conn.execute("INSERT OR IGNORE INTO memory_links VALUES(?,?)", (selected["claim_id"], root))
    conn.execute(
        "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,'memory_evidence',?,?)",
        (utc_now(), event_id, "cognition_retained_with_valid_independent_self_report"),
    )
    return revision
