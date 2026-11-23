"""Body-free exact input proofs for goal/social writers in Schema 9 audit.

These are transactional receipts, not permissions or a new authority. Missing
old receipts stay unknown. Current validation never replaces frozen versions.
"""

import hashlib
import json

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import persona_sources
from .storage import utc_now

GOAL = "goal_sources_v1"
SOCIAL = "social_sources_v1"
MAX_BYTES = 128_000


class Proof(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    format: int = Field(default=1, ge=1, le=1)
    owner: str
    scope: str
    source_event: str
    target_hash: str
    inputs: list[persona_sources._Input] = Field(max_length=16)
    supports: list[dict[str, str]] = Field(default_factory=list, max_length=128)
    operation_event: str | None = None
    history_hash: str | None = None
    rationale_redacted: bool = False


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    ).hexdigest()


def inputs(conn, ids, owner, scope):
    if not conn.in_transaction:
        raise RuntimeError("Writer proofs require a caller transaction")
    if not ids:
        return []  # An explicit event-backed plan/neutral interaction, not a fact.
    records = persona_sources.inputs(conn, ids, owner, scope)
    from .dependency_impact import INPUT_WRITERS

    def permitted(part):
        if part["writer"] not in INPUT_WRITERS or part["source_kind"] in {
            "third_party",
            "ai_inference",
        }:
            return False
        if part["epistemic"] == "inferred":
            # Structural/confirmation containers are ACL dependencies, not
            # newly promoted factual assertions. Root inferred items already
            # fail the shared factual-read gate.
            return part["writer"] in {"memory.episode_identity", "memory.claim_confirmation"}
        return part["source_kind"] in {"user_direct", "system_observation"} or (
            part["source_kind"] == "unconfirmed"
            and part["writer"]
            in {
                "memory.summarize",
                "memory.commit_turn",
                "memory.evidence_reassessment",
                "qq.observe_experience",
            }
        )

    if records is None or any(
        not permitted(r) or any(not permitted(p) for p in r["basis"]) for r in records
    ):
        return None
    return records


def record(conn, category, identifier, row, ids, owner, scope, source_event, *, history=None):
    records = inputs(conn, ids, owner, scope)
    if records is None:
        raise ValueError("Writer evidence is unavailable or unverified")
    proof = Proof(
        owner=owner,
        scope=scope,
        source_event=source_event,
        target_hash=digest(row),
        inputs=records,
        supports=confirmed_supports(conn, records, owner, scope) if category == GOAL else [],
        operation_event=history["event_id"] if history is not None else None,
        history_hash=digest(dict(history)) if history is not None else None,
    )
    payload = proof.model_dump_json()
    if len(payload.encode()) > MAX_BYTES:
        raise ValueError("Writer evidence budget exceeded")
    conn.execute(
        "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
        (utc_now(), category, identifier, payload),
    )


def valid(
    conn,
    category,
    identifier,
    row,
    ids,
    owner,
    scope,
    source_event,
    *,
    historical=False,
    history=None,
):
    found = conn.execute(
        "SELECT outcome FROM audit WHERE category=? AND event_id=? LIMIT 2",
        (category, identifier),
    ).fetchall()
    if len(found) != 1 or len(found[0][0].encode()) > MAX_BYTES:
        return False
    try:
        proof = Proof.model_validate_json(found[0][0])
    except (ValidationError, ValueError):
        return False
    if (proof.owner, proof.scope, proof.source_event, proof.target_hash) != (
        owner,
        row["scope"],
        source_event,
        digest(row),
    ):
        return False
    if [p.memory_id for p in proof.inputs] != ids:
        return False
    if category == GOAL:
        if (
            history is None
            or proof.history_hash != digest(dict(history))
            or proof.operation_event != history["event_id"]
        ):
            return False
        if proof.operation_event is not None:
            event = conn.execute(
                "SELECT actor,scope,status FROM events WHERE id=?", (proof.operation_event,)
            ).fetchone()
            if event is None or tuple(event) != (owner, row["scope"], "generated"):
                return False
        else:
            try:
                policy = json.loads(history["change"])
                if (
                    policy.get("reason") != "restart_overdue"
                    or not conn.execute(
                        "SELECT 1 FROM runs WHERE id=?", (policy.get("run_id"),)
                    ).fetchone()
                ):
                    return False
            except (ValueError, TypeError, AttributeError):
                return False

    actual = inputs(conn, ids, owner, scope)

    def identity(records):
        # A captured scene is provenance, not an ACL grant. Recompute today's
        # ACL above, but compare the frozen exact IDs/versions, never replace
        # them. Explicit share/revoke must remain usable in the origin scene.
        return [dict(item, snapshot=[part[:2] for part in item["snapshot"]]) for item in records]

    if actual is not None and identity(
        [p.model_dump(mode="json") for p in proof.inputs]
    ) == identity(actual):
        return True
    if category == GOAL and actual is not None:
        try:
            if retained_by_frozen_supports(conn, proof, actual, owner, scope):
                return True
        except (KeyError, TypeError, ValueError):
            return False
    return bool(
        historical and proof.inputs and persona_sources._historical(conn, proof, ids, owner, scope)
    )


def confirmed_supports(conn, records, owner, scope):
    from .config import Settings
    from .memory_evidence import WRITER
    from .memory_recall import RecallView
    from .memory_support import REASSESSMENT_WRITER, proofs

    view = RecallView(conn, owner, scope, Settings())
    result = []
    for item in records:
        head = view.head(item["memory_id"])
        if head is None or head["writer"] not in {WRITER, REASSESSMENT_WRITER}:
            continue
        for part in proofs(conn, head, access_scope=scope):
            result.append(
                {
                    "memory_id": item["memory_id"],
                    "fact_revision": head["id"],
                    "claim_id": part["claim_id"],
                    "revision_id": part["revision_id"],
                    "source_event": part["evidence"].source_event,
                }
            )
    if len(result) > 128:
        raise ValueError("Writer independent support budget exceeded")
    return result


def retained_by_frozen_supports(conn, proof, actual, owner, scope):
    """C2-B may retain a slot using an independent statement already seen at
    write time. Never substitute a later statement or rewrite the old receipt.
    This is not permission to keep a privacy-deleted target (which is purged).
    """
    from .memory_evidence import WRITER, _value
    from .memory_support import REASSESSMENT_WRITER

    current = confirmed_supports(conn, actual, owner, scope)
    for old, new in zip(proof.inputs, actual, strict=True):
        old_data = old.model_dump(mode="json")
        if old_data == new:
            continue
        before = conn.execute(
            "SELECT * FROM memory_revisions WHERE id=?", (old.revision_id,)
        ).fetchone()
        now = conn.execute(
            "SELECT r.*,p.writer,m.key FROM memory_revisions r JOIN memory_revision_provenance p ON p.revision_id=r.id JOIN memories m ON m.id=r.memory_id WHERE r.id=?",
            (new["revision_id"],),
        ).fetchone()
        if (
            before is None
            or now is None
            or old.writer not in {WRITER, REASSESSMENT_WRITER}
            or now["writer"] != REASSESSMENT_WRITER
            or before["status"] not in {"retracted", "superseded"}
            or before["memory_id"] != now["memory_id"]
            or before["owner_snapshot"] != owner
            or before["origin_scope_snapshot"] != old.origin_scope
            or before["source_event"] != old.source_event
            or _value(before["content"], now["key"]) is None
            or _value(before["content"], now["key"]) != _value(now["content"], now["key"])
        ):
            return False
        frozen = {
            (s["claim_id"], s["revision_id"], s["source_event"])
            for s in proof.supports
            if s["memory_id"] == old.memory_id and s["fact_revision"] == old.revision_id
        }
        remaining = {
            (s["claim_id"], s["revision_id"], s["source_event"])
            for s in current
            if s["memory_id"] == old.memory_id and s["fact_revision"] == new["revision_id"]
        }
        if not frozen.intersection(remaining):
            return False
    return True


def goal_basis(row):
    return dict(row)


def record_goal(conn, goal_id, history_id):
    row = conn.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone()
    record(
        conn,
        GOAL,
        history_id,
        goal_basis(row),
        json.loads(row["evidence"]),
        row["owner"],
        row["scope"],
        row["source_event"],
        history=conn.execute("SELECT * FROM goal_history WHERE id=?", (history_id,)).fetchone(),
    )


def goal_registered(conn, goal_id):
    return (
        conn.execute(
            "SELECT 1 FROM goal_history h JOIN audit a ON a.event_id=h.id WHERE h.goal_id=? AND a.category=? LIMIT 1",
            (goal_id, GOAL),
        ).fetchone()
        is not None
    )


def social_registered(conn, identifier):
    return (
        conn.execute(
            "SELECT 1 FROM audit WHERE category=? AND event_id=? LIMIT 1", (SOCIAL, identifier)
        ).fetchone()
        is not None
    )


def goal_valid(conn, row):
    if not conn.in_transaction:
        raise RuntimeError("Goal validation requires a read/write transaction")
    receipt = conn.execute(
        "SELECT * FROM goal_history WHERE goal_id=? ORDER BY rowid DESC LIMIT 1", (row["id"],)
    ).fetchone()
    if receipt is None:
        return False
    return valid(
        conn,
        GOAL,
        receipt["id"],
        goal_basis(row),
        json.loads(row["evidence"]),
        row["owner"],
        row["scope"],
        row["source_event"],
        history=receipt,
    )


def social_basis(row):
    return dict(row)


def social_valid(conn, row, scope):
    ids = [row["memory_id"]] if row["memory_id"] else []
    return valid(
        conn,
        SOCIAL,
        row["id"],
        social_basis(row),
        ids,
        row["actor"],
        scope,
        row["event_id"],
        historical=True,
    )


def forget_social(conn, ids):
    if ids:
        marks = ",".join("?" for _ in ids)
        conn.execute(
            f"DELETE FROM audit WHERE category=? AND event_id IN "
            f"(SELECT id FROM social_events WHERE memory_id IN ({marks}))",
            [SOCIAL, *ids],
        )


def forget_goals(conn, ids):
    if ids:
        marks = ",".join("?" for _ in ids)
        conn.execute(
            f"DELETE FROM audit WHERE category=? AND event_id IN "
            f"(SELECT id FROM goal_history WHERE goal_id IN ({marks}))",
            [GOAL, *ids],
        )


def redact_goal_history(conn, identifier):
    """Erase a withdrawn planner rationale, retaining only a proven independent
    goal's real control effect. Copy ORIGINAL certificates, never new heads.
    Missing/unverifiable old receipts are removed, not reconstructed.
    """
    history = conn.execute("SELECT * FROM goal_history WHERE id=?", (identifier,)).fetchone()
    row = conn.execute("SELECT * FROM goals WHERE id=?", (history["goal_id"],)).fetchone()
    saved = None
    if row is not None and valid(
        conn,
        GOAL,
        identifier,
        goal_basis(row),
        json.loads(row["evidence"]),
        row["owner"],
        row["scope"],
        row["source_event"],
        history=history,
    ):
        payload = conn.execute(
            "SELECT outcome FROM audit WHERE category=? AND event_id=?", (GOAL, identifier)
        ).fetchone()[0]
        saved = Proof.model_validate_json(payload)
    conn.execute(
        "UPDATE goal_history SET change=? WHERE id=?", ('{"action":"source_removed"}', identifier)
    )
    if saved is None:
        conn.execute("DELETE FROM audit WHERE category=? AND event_id=?", (GOAL, identifier))
    else:
        redacted = conn.execute("SELECT * FROM goal_history WHERE id=?", (identifier,)).fetchone()
        saved = saved.model_copy(
            update={"history_hash": digest(dict(redacted)), "rationale_redacted": True}
        )
        conn.execute(
            "UPDATE audit SET outcome=? WHERE category=? AND event_id=?",
            (saved.model_dump_json(), GOAL, identifier),
        )
