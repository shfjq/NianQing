"""Version-bound proof metadata for new trusted persona writes, in existing audit.

Persona remains authoritative; this receipt contains no state values or source
text. Missing receipts are unknown, never reconstructed from today's heads.
Generic persona use deliberately excludes media until destination-aware writers
can prove their authorization. No receipt grants permissions.
"""

from time import monotonic
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .config import Settings
from .storage import utc_now

CATEGORY = "persona_sources_v1"
MAX_BYTES = 128_000


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class _Source(_Model):
    memory_id: str
    revision_id: str
    source_event: str
    origin_scope: str
    source_kind: Literal[
        "user_direct", "system_observation", "third_party", "ai_inference", "unconfirmed"
    ]
    epistemic: Literal["reported", "observed", "inferred"]
    writer: str


class _Input(_Source):
    snapshot: list[list[str]] = Field(min_length=1, max_length=128)
    basis: list[_Source] = Field(min_length=1, max_length=128)


class _Receipt(_Model):
    format: Literal[1] = 1
    writer: Literal["persona.change"] = "persona.change"
    purpose: str
    owner: str
    scope: str
    inputs: list[_Input] = Field(min_length=1, max_length=16)


def inputs(conn, ids, owner, scope):
    # Reuse the existing exact-version, dependency and permission gate. The
    # import is lazy because the auxiliary renderer also consumes these proofs.
    from .dialogue_auxiliary import InvalidAuxiliary, UnavailableAuxiliary, _Read
    from .memory_evidence import WRITER
    from .memory_support import REASSESSMENT_WRITER

    if not ids or len(ids) > 16 or len(set(ids)) != len(ids):
        return None
    if conn.execute("PRAGMA user_version").fetchone()[0] < 8:
        return None  # Old fixtures/unknown histories have no precise proof.
    reader = _Read(conn, owner, scope, Settings())
    records = []
    try:
        for identifier in ids:
            binding = reader.memory(identifier)
            row, head = reader.view.memory(identifier), reader.view.head(identifier)
            if head["source_kind"] in {"ai_inference", "third_party"}:
                return None
            basis = []
            # C2 proof machinery, not its inferred admission container, is the
            # authority for an explicitly confirmed fact. Keep that exact root;
            # historical C2 reconstruction remains outside this small stage.
            parts = [] if head["writer"] in {WRITER, REASSESSMENT_WRITER} else binding["snapshot"]
            for mid, revision, _scope in parts:
                if not conn.execute(
                    "SELECT 1 FROM memory_links WHERE derived_id=? LIMIT 1", (mid,)
                ).fetchone():
                    source, version = reader.view.memory(mid), reader.view.head(mid)
                    # A structural episode identity can be inferred without
                    # being a truth source for its reported progress. Retain
                    # its uncertainty as an ACL dependency, never promote it.
                    if version["id"] != revision:
                        return None
                    basis.append(_source(source, version))
            if not parts:
                basis = [_source(row, head)]
            records.append(
                _Input(
                    **binding,
                    origin_scope=row["origin_scope"],
                    source_kind=head["source_kind"],
                    epistemic=row["epistemic"],
                    writer=head["writer"],
                    basis=basis,
                ).model_dump(mode="json")
            )
    except (InvalidAuxiliary, UnavailableAuxiliary, ValidationError):
        return None
    return records


def _source(row, revision):
    return {
        "memory_id": row["id"],
        "revision_id": revision["id"],
        "source_event": revision["source_event"],
        "origin_scope": row["origin_scope"],
        "source_kind": revision["source_kind"],
        "epistemic": revision["epistemic"],
        "writer": revision["writer"],
    }


def _historical(conn, receipt, ids, owner, scope):
    """Keep legitimate past experiences, not erroneous or unauthorized facts.

    Existing natural-change retirement can remove a summary and rebind its
    deletion anchors to original leaf IDs. Those exact leaves were frozen here
    at write time; neither their versions nor their history are reconstructed.
    """
    from .dialogue_auxiliary import MAX_REFS, MAX_SECONDS
    from .memory_evidence import WRITER
    from .memory_recall import RecallView
    from .memory_support import REASSESSMENT_WRITER

    view = RecallView(conn, owner, scope, Settings())
    started = monotonic()
    bases = {part.memory_id: part for item in receipt.inputs for part in item.basis}
    if len(bases) > MAX_REFS:
        return False
    if set(ids) not in ({item.memory_id for item in receipt.inputs}, set(bases)):
        return False
    retired = False
    for item in receipt.inputs:
        if monotonic() - started > MAX_SECONDS:
            return False
        old = view.revision(item.revision_id)
        if old is None:
            if item.writer != "memory.summarize" or view.memory(item.memory_id) is not None:
                return False
            retired = True
        else:
            row = view.memory(item.memory_id)
            if old["status"] not in {"current", "superseded"} or not view.allowed(row, old):
                return False
            retired |= old["status"] == "superseded"
    if not retired:
        return False
    for part in bases.values():
        if monotonic() - started > MAX_SECONDS:
            return False
        row, old = view.memory(part.memory_id), view.revision(part.revision_id)
        if (
            row is None
            or old is None
            or part.epistemic not in {"reported", "observed"}
            or part.source_kind in {"ai_inference", "third_party"}
            or old["status"] not in {"current", "superseded"}
            or old["writer"] in {WRITER, REASSESSMENT_WRITER}
            or not view.snapshot(part.memory_id)
            or not view.allowed(row, old)
            or _source(row, old) != part.model_dump(mode="json")
        ):
            return False
    return monotonic() - started <= MAX_SECONDS


def record(conn, history_id, layer, field, owner, scope, records):
    receipt = _Receipt(purpose=f"{layer}.{field}", owner=owner, scope=scope, inputs=records)
    payload = receipt.model_dump_json()
    if len(payload.encode()) > MAX_BYTES:
        raise ValueError("persona_source_budget_exceeded")
    conn.execute(
        "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
        (utc_now(), CATEGORY, history_id, payload),
    )


def valid(conn, change, ids, owner, scope):
    rows = conn.execute(
        "SELECT outcome FROM audit WHERE category=? AND event_id=? LIMIT 2",
        (CATEGORY, change["id"]),
    ).fetchall()
    if len(rows) != 1 or len(rows[0][0].encode()) > MAX_BYTES:
        return False
    try:
        receipt = _Receipt.model_validate_json(rows[0][0])
    except (ValidationError, ValueError):
        return False
    if (
        receipt.owner != owner
        or not receipt.scope
        or receipt.purpose != f"{change['layer']}.{change['field']}"
    ):
        return False
    # Current scene authorization is checked afresh; write scope is provenance,
    # not an ACL grant. An ID cannot silently rebind to a replacement revision.
    if [item.memory_id for item in receipt.inputs] == ids and [
        item.model_dump(mode="json") for item in receipt.inputs
    ] == inputs(conn, ids, owner, scope):
        return True
    return _historical(conn, receipt, ids, owner, scope)


def forget_field(conn, layer, field):
    conn.execute(
        "DELETE FROM audit WHERE category=? AND event_id IN "
        "(SELECT id FROM persona_history WHERE layer=? AND field=?)",
        (CATEGORY, layer, field),
    )
