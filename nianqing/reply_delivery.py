"""Transient change detection between a validated reply commit and host handoff.

This does not grant access, repair old read receipts or certify model claims.
The original D2 receipt stays unchanged. A same-turn correction may legitimately
supersede an input; only the reply transaction can freeze its resulting state.
"""

import json
from dataclasses import dataclass

from .dialogue_origin import _reads
from .dialogue_origin import read as origin
from .dialogue_reads import MAX_READS, ReadReceipt
from .memory_recall import RecallView, policy, read_time_valid
from .queued_reads import _association_guards
from .writer_sources import digest


@dataclass(frozen=True)
class DeliveryReceipt:
    owner: str
    scope: str
    event_id: str
    body_hash: str
    epoch: int
    policy_hash: str
    inputs: ReadReceipt
    state_hash: str


def _state(conn, settings, owner, scope, event_id, inputs):
    from .dependency_impact import _capsule
    from .dialogue_auxiliary import validate

    view = RecallView(conn, owner, scope, settings)
    if len(inputs.memories) > MAX_READS or len(inputs.history) > 64:
        raise ValueError("Reply delivery input budget exceeded")
    versions = {r[1] for r in inputs.memories}
    identifiers = {r[0] for r in inputs.memories}
    events = {event_id} | {r[2] for r in inputs.memories}
    for mid, revision, _, role, _ in inputs.memories:
        if not read_time_valid(view.memory(mid), view.revision(revision), role):
            raise ValueError("Reply delivery fact validity changed")
    capsules = [json.loads(inputs.auxiliary)] if inputs.auxiliary else []
    # Use the original history graph, including auxiliary-only inputs in each node.
    pending = [r[0] for r in inputs.history]
    histories = {}
    while pending:
        identifier = pending.pop()
        if identifier in histories:
            continue
        if len(histories) >= 64:
            raise ValueError("Reply delivery history budget exceeded")
        events.add(identifier)
        row = conn.execute("SELECT * FROM dialogue WHERE event_id=?", (identifier,)).fetchone()
        upstream = conn.execute(
            "SELECT history_event_id,status FROM dialogue_history_reads WHERE event_id=? "
            "ORDER BY history_event_id LIMIT 65",
            (identifier,),
        ).fetchall()
        inherited = conn.execute(
            "SELECT memory_id,revision_id,source_event,role FROM dialogue_memory_reads "
            "WHERE event_id=? LIMIT ?",
            (identifier, MAX_READS + 1),
        ).fetchall()
        if len(upstream) > 64 or len(inherited) > MAX_READS:
            raise ValueError("Reply delivery history budget exceeded")
        for entry in inherited:
            if not read_time_valid(view.memory(entry[0]), view.revision(entry[1]), entry[3]):
                raise ValueError("Reply delivery history fact validity changed")
            identifiers.add(entry[0])
            versions.add(entry[1])
            events.add(entry[2])
        receipt = conn.execute(
            "SELECT coverage FROM dialogue_read_receipts WHERE event_id=?",
            (identifier,),
        ).fetchone()
        if receipt is not None:
            capsules.extend(
                value["auxiliary_v1"]
                for value in json.loads(receipt[0])
                if isinstance(value, dict) and "auxiliary_v1" in value
            )
        histories[identifier] = [
            dict(row) if row else None,
            _reads(conn, identifier, owner, scope),
            origin(conn, identifier, owner, scope),
            list(map(tuple, upstream)),
        ]
        pending.extend(r[0] for r in upstream)
    controls = []
    for auxiliary in capsules:
        mids, rids, eids, complete = _capsule(auxiliary, owner, scope)
        if not complete:
            raise ValueError("Reply delivery auxiliary input unavailable")
        identifiers.update(mids)
        versions.update(rids)
        events.update(eids)
        controls.append(validate(conn, owner, scope, settings, auxiliary))
        persona = conn.execute("SELECT value FROM persona WHERE id=1").fetchone()
        controls.append(tuple(persona) if persona else None)
        for section, table in (
            (auxiliary["persona"]["changes"], "persona_history"),
            (auxiliary["social"], "social_events"),
            (auxiliary["goals"], "goals"),
        ):
            for entry in section:
                row = conn.execute(f"SELECT * FROM {table} WHERE id=?", (entry["id"],)).fetchone()
                controls.append(dict(row) if row else None)
        if len(controls) > MAX_READS:
            raise ValueError("Reply delivery control budget exceeded")
        consent = auxiliary["consent"]
        if consent is not None:
            from .consent_sources import CATEGORY
            from .consent_sources import identifier as consent_key

            row = conn.execute(
                "SELECT * FROM relationship_consents WHERE actor=? AND scope=? "
                "AND user_event=? AND character_event=?",
                (owner, scope, consent["user_event"], consent["character_event"]),
            ).fetchone()
            proof = conn.execute(
                "SELECT outcome FROM audit WHERE category=? AND event_id=? LIMIT 2",
                (CATEGORY, consent_key(consent)),
            ).fetchall()
            controls.append([dict(row) if row else None, list(map(tuple, proof))])
    if len(identifiers) > MAX_READS or len(versions) > MAX_READS or len(events) > MAX_READS:
        raise ValueError("Reply delivery source budget exceeded")
    memories = []
    for mid in sorted(identifiers):
        row, head = view.memory(mid), view.head(mid)
        # Only this event may transition from processing to generated after commit.
        snapshot = (
            "written_in_this_reply"
            if head is not None and head["source_event"] == event_id
            else view.snapshot(mid, media=True)
        )
        if head is not None:
            events.add(head["source_event"])
            versions.add(head["id"])
        links = conn.execute(
            "SELECT source_id,derived_id FROM memory_links WHERE derived_id=? ORDER BY source_id",
            (mid,),
        ).fetchmany(MAX_READS + 1)
        if len(links) > MAX_READS:
            raise ValueError("Reply delivery source budget exceeded")
        memories.append(
            [
                dict(row) if row else None,
                dict(head) if head else None,
                snapshot,
                list(map(tuple, links)),
            ]
        )
    if len(versions) > MAX_READS or len(events) > MAX_READS:
        raise ValueError("Reply delivery source budget exceeded")
    revisions = []
    for version in sorted(versions):
        revision = view.revision(version)
        if revision is not None:
            events.add(revision["source_event"])
        revisions.append(dict(revision) if revision else [version, None])
    if len(events) > MAX_READS:
        raise ValueError("Reply delivery source event budget exceeded")
    event_rows = []
    for identifier in sorted(events):
        row = conn.execute(
            "SELECT actor,scope,status,run_id FROM events WHERE id=?",
            (identifier,),
        ).fetchone()
        event_rows.append(
            [identifier, tuple(row) if row else None]
            if identifier != event_id
            else [identifier, (row[0], row[1], row[3]) if row else None]
        )
    association_reads = [("", version, "", "direct", "") for version in sorted(versions)]
    return digest(
        [
            memories,
            revisions,
            histories,
            event_rows,
            controls,
            _association_guards(conn, association_reads),
            _reads(conn, event_id, owner, scope),
        ]
    )


def freeze(conn, memory, owner, scope, event_id, prompt, response, context):
    if not conn.in_transaction or not isinstance(context.read_receipt, ReadReceipt):
        raise ValueError("Reply delivery requires its original input transaction")
    inputs = context.read_receipt
    if (inputs.owner, inputs.scope) != (owner, scope):
        raise ValueError("Reply delivery input identity mismatch")
    return DeliveryReceipt(
        owner,
        scope,
        event_id,
        digest({"prompt": prompt, "response": response}),
        memory._epoch(conn, owner),
        digest(policy(memory.settings)),
        inputs,
        _state(conn, memory.settings, owner, scope, event_id, inputs),
    )


def valid(conn, memory, receipt, owner, scope, event_id, prompt, response):
    if not isinstance(receipt, DeliveryReceipt):
        return False
    if (
        (receipt.owner, receipt.scope, receipt.event_id) != (owner, scope, event_id)
        or receipt.body_hash != digest({"prompt": prompt, "response": response})
        or receipt.epoch != memory._epoch(conn, owner)
        or receipt.policy_hash != digest(policy(memory.settings))
    ):
        return False
    proof = origin(conn, event_id, owner, scope)
    return bool(
        proof
        and proof["body_hash"] == receipt.body_hash
        and _state(conn, memory.settings, owner, scope, event_id, receipt.inputs)
        == receipt.state_hash
    )
