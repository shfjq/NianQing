"""Body-free, exact dialogue evidence for explicit bilateral consent.

The existing Schema 9 audit is a receipt, not a new permission authority. Old
active rows without a receipt remain unknown; no historical source is backfilled.
"""

import json

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .config import Settings
from .history_validation import MAX_NODES, MAX_READS, HistoryValidator, digest
from .memory_recall import RecallView
from .storage import utc_now

CATEGORY = "consent_sources_v1"
END_CATEGORY = "consent_ended_v1"
HISTORY_CATEGORY = "consent_state_history_v1"
MAX_BYTES = 128_000


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class _Source(_Model):
    event_id: str
    origin_hash: str
    history_signature: str


class _Origin(_Model):
    event_id: str
    hash: str


class _Read(_Model):
    memory_id: str
    revision_id: str
    source_event: str


class Proof(_Model):
    format: int = Field(default=1, ge=1, le=1)
    actor: str
    scope: str
    user_event: str
    character_event: str
    row_hash: str
    sources: list[_Source] = Field(min_length=2, max_length=2)
    reads: list[_Read] = Field(max_length=MAX_READS)
    events: list[str] = Field(max_length=MAX_READS)
    origins: list[_Origin] = Field(max_length=MAX_NODES)


def identifier(row):
    return digest([row["actor"], row["scope"], row["user_event"], row["character_event"]])


def _inputs(conn, actor, scope, events, settings=None, *, require_dialogue=False):
    if not conn.in_transaction:
        raise RuntimeError("Consent sources require a caller transaction")
    view = RecallView(conn, actor, scope, settings or Settings())
    validator = HistoryValidator(view)
    from .dialogue_origin import read as original

    roots = []
    for event in events:
        dialogue = conn.execute(
            "SELECT * FROM dialogue WHERE event_id=? AND owner=? AND scope=?",
            (event, actor, scope),
        ).fetchone()
        origin = original(conn, event, actor, scope)
        signature = validator.validate(event)
        if (require_dialogue and dialogue is None) or origin is None or signature is None:
            raise ValueError("Consent dialogue source is unavailable or unverified")
        roots.append(
            {
                "event_id": event,
                "origin_hash": digest(origin),
                "history_signature": signature,
            }
        )
    reads, source_events, origins = {}, set(validator.cache), []
    if len(source_events) > MAX_NODES:
        raise ValueError("Consent source budget exceeded")

    def add(revision_id):
        r = view.revision(revision_id)
        if r is None or r["owner_snapshot"] != actor:
            raise ValueError("Consent evidence version unavailable")
        reads[(r["memory_id"], r["id"], r["source_event"])] = {
            "memory_id": r["memory_id"],
            "revision_id": r["id"],
            "source_event": r["source_event"],
        }
        source_events.add(r["source_event"])
        if len(reads) > MAX_READS or len(source_events) > MAX_READS:
            raise ValueError("Consent evidence budget exceeded")

    # These are the exact rows already validated by D2, not all candidates or
    # today's guesses about an old utterance. Copy no prompt/response bodies.
    for event in sorted(validator.cache):
        origin = original(conn, event, actor, scope)
        if origin is None:
            raise ValueError("Consent upstream has no original generation proof")
        origins.append({"event_id": event, "hash": digest(origin)})
        entries = conn.execute(
            "SELECT revision_id FROM dialogue_memory_reads WHERE event_id=? LIMIT ?",
            (event, MAX_READS + 1),
        ).fetchall()
        if len(entries) > MAX_READS:
            raise ValueError("Consent evidence budget exceeded")
        for entry in entries:
            add(entry[0])
        own = conn.execute(
            "SELECT id FROM memories WHERE owner=? AND source_event=? LIMIT ?",
            (actor, event, MAX_READS + 1),
        ).fetchall()
        if len(own) > MAX_READS:
            raise ValueError("Consent canonical source budget exceeded")
        for memory in own:
            head = view.head(memory[0])
            if head is None:
                raise ValueError("Consent canonical source unavailable")
            add(head["id"])
        receipt = conn.execute(
            "SELECT coverage FROM dialogue_read_receipts WHERE event_id=?", (event,)
        ).fetchone()
        for flag in json.loads(receipt[0]):
            if not isinstance(flag, dict) or "auxiliary_v1" not in flag:
                continue
            auxiliary = flag["auxiliary_v1"]
            # A grant cannot justify itself through an older/active grant.
            # The independent current user may always request ending instead.
            if auxiliary.get("consent") is not None:
                raise ValueError("Consent cannot be derived from relationship authority")
            from .dependency_impact import _capsule

            _memories, revisions, events_used, complete = _capsule(auxiliary, actor, scope)
            if not complete:
                raise ValueError("Consent auxiliary source is incomplete")
            for revision in revisions:
                add(revision)
            source_events.update(events_used)
            if len(source_events) > MAX_READS:
                raise ValueError("Consent event budget exceeded")
    return roots, [reads[k] for k in sorted(reads)], sorted(source_events), origins


def record(conn, row, settings=None):
    roots, reads, events, origins = _inputs(
        conn,
        row["actor"],
        row["scope"],
        (row["user_event"], row["character_event"]),
        settings,
        require_dialogue=True,
    )
    proof = Proof(
        actor=row["actor"],
        scope=row["scope"],
        user_event=row["user_event"],
        character_event=row["character_event"],
        row_hash=digest(dict(row)),
        sources=roots,
        reads=reads,
        events=events,
        origins=origins,
    )
    payload = proof.model_dump_json()
    if len(payload.encode()) > MAX_BYTES:
        raise ValueError("Consent proof budget exceeded")
    key = identifier(row)
    if conn.execute(
        "SELECT 1 FROM audit WHERE category=? AND event_id=? LIMIT 1", (CATEGORY, key)
    ).fetchone():
        raise ValueError("Consent operation already registered")
    conn.execute(
        "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
        (utc_now(), CATEGORY, key, payload),
    )
    return proof.model_dump(mode="json")


def registered(conn, row):
    return (
        conn.execute(
            "SELECT 1 FROM audit WHERE category=? AND event_id=? LIMIT 1",
            (CATEGORY, identifier(row)),
        ).fetchone()
        is not None
    )


def preserve(conn, row, replaced_by_event):
    """Retain the actual old control row, never certify its historical truth."""
    if not conn.in_transaction:
        raise RuntimeError("Consent history requires the control transaction")
    payload = {
        "format": 1,
        "actor": row["actor"],
        "scope": row["scope"],
        "classification": "historical_metadata",
        "authorizing": False,
        "original_proof_present": registered(conn, row),
        "state": dict(row),
        "replaced_by_event": replaced_by_event,
    }
    key = digest([identifier(row), dict(row)])
    found = conn.execute(
        "SELECT outcome FROM audit WHERE category=? AND event_id=? LIMIT 2",
        (HISTORY_CATEGORY, key),
    ).fetchall()
    if len(found) > 1:
        raise ValueError("Ambiguous consent state history")
    if not found:
        conn.execute(
            "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
            (utc_now(), HISTORY_CATEGORY, key, json.dumps(payload, sort_keys=True)),
        )


def _proof(conn, row):
    found = conn.execute(
        "SELECT outcome FROM audit WHERE category=? AND event_id=? LIMIT 2",
        (CATEGORY, identifier(row)),
    ).fetchall()
    if len(found) != 1 or len(found[0][0].encode()) > MAX_BYTES:
        return None
    try:
        return Proof.model_validate_json(found[0][0])
    except (ValidationError, ValueError):
        return None


def valid(conn, row, scope=None, settings=None):
    if not conn.in_transaction:
        raise RuntimeError("Consent verification requires a transaction")
    if row is None or not row["active"] or (scope is not None and row["scope"] != scope):
        return False
    proof = _proof(conn, row)
    if proof is None or (
        proof.actor,
        proof.scope,
        proof.user_event,
        proof.character_event,
        proof.row_hash,
    ) != (
        row["actor"],
        row["scope"],
        row["user_event"],
        row["character_event"],
        digest(dict(row)),
    ):
        return False
    try:
        sources, reads, events, origins = _inputs(
            conn, row["actor"], row["scope"], (row["user_event"], row["character_event"]), settings
        )
        return (
            [r.model_dump(mode="json") for r in proof.sources] == sources
            and [r.model_dump(mode="json") for r in proof.reads] == reads
            and proof.events == events
            and [r.model_dump(mode="json") for r in proof.origins] == origins
        )
    except (ValueError, TypeError, KeyError, RecursionError):
        return False


def snapshot(conn, actor, scope, settings=None):
    row = conn.execute(
        "SELECT * FROM relationship_consents WHERE actor=? AND scope=? AND active=1",
        (actor, scope),
    ).fetchone()
    if not valid(conn, row, scope, settings):
        return None
    return _proof(conn, row).model_dump(mode="json")


def validate(conn, actor, scope, manifest, settings=None):
    try:
        proof = Proof.model_validate(manifest)
        if (proof.actor, proof.scope) != (actor, scope):
            return False
        return snapshot(conn, actor, scope, settings) == manifest
    except (ValidationError, ValueError, TypeError):
        return False


def refs(manifest):
    try:
        proof = Proof.model_validate(manifest)
        return (
            {r.memory_id for r in proof.reads},
            {r.revision_id for r in proof.reads},
            set(proof.events) | {proof.user_event, proof.character_event},
            True,
        )
    except (ValidationError, ValueError, TypeError):
        return set(), set(), set(), False


def forget(conn, owner, ids=(), events=()):
    """Privacy propagation for known metadata; caller owns the original delete.

    Unknown old metadata cannot be reconstructed. Remove exact known receipts,
    deactivate the affected grant and keep only the existing minimal audit.
    """
    if not conn.in_transaction:
        raise RuntimeError("Consent deletion requires the original transaction")
    rows = conn.execute(
        "SELECT rowid AS proof_rowid,event_id,outcome FROM audit WHERE category=? "
        "AND CASE WHEN json_valid(outcome) THEN json_extract(outcome,'$.actor') ELSE NULL END=? LIMIT 513",
        (CATEGORY, owner),
    ).fetchall()
    if len(rows) > 512:
        raise ValueError("Consent privacy audit budget exceeded")
    wanted_ids, wanted_events = set(ids), set(events)
    affected_grants = set()
    for row in rows:
        try:
            proof = Proof.model_validate_json(row["outcome"])
        except (ValidationError, ValueError):
            continue  # A corrupt proof never grants access.
        if proof.actor != owner:
            continue
        memories, _revisions, source_events, complete = refs(proof.model_dump(mode="json"))
        if complete and (
            memories.intersection(wanted_ids) or source_events.intersection(wanted_events)
        ):
            affected_grants.add(identifier(proof.model_dump(mode="json")))
            conn.execute("DELETE FROM audit WHERE rowid=?", (row["proof_rowid"],))
            conn.execute(
                "UPDATE relationship_consents SET active=0 WHERE actor=? AND user_event=? AND character_event=?",
                (owner, proof.user_event, proof.character_event),
            )
    historical = conn.execute(
        "SELECT rowid AS proof_rowid,outcome FROM audit WHERE category=? "
        "AND CASE WHEN json_valid(outcome) THEN json_extract(outcome,'$.actor') ELSE NULL END=? LIMIT 513",
        (HISTORY_CATEGORY, owner),
    ).fetchall()
    if len(historical) > 512:
        raise ValueError("Consent history privacy budget exceeded")
    for row in historical:
        try:
            item = json.loads(row["outcome"])
            state = item["state"]
            direct = {state["user_event"], state["character_event"], state["ended_event"]}
            direct.add(item["replaced_by_event"])
            match = bool(direct.intersection(wanted_events)) or identifier(state) in affected_grants
            # An unknown row has no complete transitive proof. Clear only
            # this owner's original-scene metadata conservatively, not all
            # conversations or a guessed exact chain.
            if wanted_ids and not item["original_proof_present"]:
                marks = ",".join("?" for _ in wanted_ids)
                match |= (
                    conn.execute(
                        f"SELECT 1 FROM memories WHERE owner=? AND origin_scope=? AND id IN ({marks}) LIMIT 1",
                        [owner, item["scope"], *wanted_ids],
                    ).fetchone()
                    is not None
                )
            if match:
                conn.execute("DELETE FROM audit WHERE rowid=?", (row["proof_rowid"],))
        except (ValueError, TypeError, KeyError):
            continue  # Never consumed as authority; no historical backfill.
