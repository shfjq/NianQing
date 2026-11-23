"""Exact, body-free extra inputs for the existing internal activity queue.

This does not grant execution rights. It complements, never replaces, the D2
memory/history/auxiliary receipt. Unknown old tasks are never re-signed.
"""

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from time import monotonic
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

KEY = "_planning_inputs_v1"
MAX_BYTES = 128_000
MAX_SECONDS = 0.5


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class Memory(_Model):
    memory_id: str
    revision_id: str
    source_event: str
    snapshot: list[list[str]] = Field(min_length=1, max_length=128)
    sources: list[list[str]] = Field(min_length=1, max_length=128)
    associations: list[list[str | None]] = Field(max_length=256)

    @model_validator(mode="after")
    def exact_rows(self):
        from .queued_reads import ASSOCIATION_FIELDS

        for group in (self.snapshot, self.sources):
            if any(len(row) != 3 or any(not value for value in row) for row in group):
                raise ValueError("Malformed planning memory versions")
        versions = {row[1] for row in self.sources}
        if any(
            len(row) != len(ASSOCIATION_FIELDS) or not row[0] or row[1] not in versions
            for row in self.associations
        ):
            raise ValueError("Malformed planning association guards")
        return self


class Goal(_Model):
    id: str
    hash: str
    source_event: str
    refs: list[str] = Field(max_length=16)
    history_watermark: int = Field(ge=0)
    memories: list[Memory] = Field(max_length=16)

    @model_validator(mode="after")
    def complete_inputs(self):
        if self.refs != [item.memory_id for item in self.memories]:
            raise ValueError("Missing exact goal input versions")
        return self


class Completed(_Model):
    id: str
    hash: str
    source_event: str
    memory: Memory
    audit_id: int = Field(ge=1)
    audit_hash: str
    basis_scope: Literal["execution_metadata_only"]


class Trigger(_Model):
    event_id: str
    hash: str
    memory: Memory


class Snapshot(_Model):
    projection: str
    observed_at: str
    timezone: str
    trigger_hash: str
    auxiliary_hash: str
    persona_control: str
    social_selection: list[str] = Field(max_length=128)
    goals: list[Goal] = Field(max_length=12)
    completed: list[Completed] = Field(max_length=20)
    triggers: list[Trigger] = Field(max_length=16)


class Envelope(_Model):
    format: int = Field(ge=1, le=1)
    owner: str
    scope: str
    snapshots: list[Snapshot] = Field(min_length=1, max_length=2)


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    ).hexdigest()


def _event(conn, event_id, owner, scope):
    from .memory_support import live_event

    event = conn.execute("SELECT actor,scope,status FROM events WHERE id=?", (event_id,)).fetchone()
    return (
        event is not None
        and tuple(event) == (owner, scope, "generated")
        and live_event(conn, event_id, owner, scope)
    )


def _memory(view, identifier):
    row, head = view.memory(identifier), view.head(identifier)
    snapshot = view.snapshot(identifier)
    if row is None or head is None or not snapshot or not view.visible(identifier):
        raise ValueError("Unverified planning input")
    sources = []
    for mid, revision, _scope in snapshot:
        version = view.revision(revision)
        if version is None or version["memory_id"] != mid:
            raise ValueError("Unknown planning input version")
        sources.append([mid, revision, version["source_event"]])
    from .queued_reads import _association_guards

    associations = _association_guards(
        view.conn,
        [(mid, revision, event, "hard_dependency", "") for mid, revision, event in sources],
    )
    return Memory(
        memory_id=identifier,
        revision_id=head["id"],
        source_event=head["source_event"],
        snapshot=[list(part) for part in snapshot],
        sources=sources,
        associations=associations,
    )


def _trigger_hash(row):
    # processed_at is a genuine control effect, not a historical truth source.
    return digest({key: row[key] for key in ("event_id", "owner", "scope", "topic", "memory_id")})


def _completion_observation(conn, row, owner, scope):
    if (
        row is None
        or row["owner"] != owner
        or row["scope"] != scope
        or row["status"] != "completed"
        or not _event(conn, row["source_event"], owner, scope)
    ):
        return None
    try:
        proposed = json.loads(row["payload"])
        if not isinstance(proposed, dict) or proposed.get("kind") != row["kind"]:
            return None
        instant = datetime.fromisoformat(row["finished_at"])
        if instant.tzinfo is None:
            return None
    except (ValueError, TypeError):
        return None
    observations = conn.execute(
        "SELECT * FROM audit WHERE category='activity_result' AND event_id=? "
        "AND outcome='internal_activity_verified' LIMIT 2",
        (row["source_event"],),
    ).fetchall()
    if len(observations) != 1 or observations[0]["at"] != row["finished_at"]:
        return None
    return observations[0]


def extras(conn, owner, scope, event_ids, settings):
    """Read bounded, verified extra metadata and its exact source IDs together."""
    from .memory_recall import RecallView

    view = RecallView(conn, owner, scope, settings)
    completed, completed_refs, triggers, trigger_ids = [], [], [], []
    for row in conn.execute(
        "SELECT * FROM activities WHERE owner=? AND scope=? AND status='completed' "
        "ORDER BY finished_at DESC,rowid DESC LIMIT 20",
        (owner, scope),
    ):
        memory = conn.execute(
            "SELECT id FROM memories WHERE owner=? AND scope=? AND key=?",
            (owner, scope, "activity:" + row["id"]),
        ).fetchone()
        observation = _completion_observation(conn, row, owner, scope)
        if memory is None or observation is None:
            continue
        try:
            proof = _memory(view, memory["id"])
            head = view.head(memory["id"])
            if head["writer"] != "activity.complete" or head["source_event"] != row["source_event"]:
                continue
        except (ValueError, TypeError):
            continue
        completed.append(
            {
                "kind": row["kind"],
                "finished_at": row["finished_at"],
                "basis_scope": "execution_metadata_only",
            }
        )
        completed_refs.append(
            Completed(
                id=row["id"],
                hash=digest(dict(row)),
                source_event=row["source_event"],
                memory=proof,
                audit_id=observation["id"],
                audit_hash=digest(dict(observation)),
                basis_scope="execution_metadata_only",
            )
        )
    for event_id in event_ids:
        row = conn.execute(
            "SELECT * FROM activity_triggers WHERE event_id=? AND owner=? AND scope=?",
            (event_id, owner, scope),
        ).fetchone()
        if row is None or not row["memory_id"] or not _event(conn, event_id, owner, scope):
            continue
        try:
            proof = _memory(view, row["memory_id"])
        except (ValueError, TypeError):
            continue
        trigger_ids.append(event_id)
        triggers.append(Trigger(event_id=event_id, hash=_trigger_hash(row), memory=proof))
    return completed, trigger_ids, completed_refs, triggers


def freeze(conn, owner, scope, values, recalled, extras_proof, settings):
    """Freeze only a newly observed context, never fill a missing old receipt."""
    from .goals import GoalService
    from .memory_recall import RecallView
    from .social import SocialService

    if not conn.in_transaction:
        raise ValueError("Planning proof requires its observation transaction")
    auxiliary = recalled.auxiliary_receipt
    if not auxiliary or not isinstance(auxiliary.get("manifest"), dict):
        raise ValueError("Unknown planning auxiliary inputs")
    manifest = auxiliary["manifest"]
    if manifest["mode"] != "normal":
        raise ValueError("Incomplete planning auxiliary inputs")
    for field, text in (
        ("persona", recalled.persona_prompt),
        ("goals", recalled.activity_prompt),
    ):
        if values[field] != json.loads(text):
            raise ValueError("Planner input differs from bound rendering")
    if [values["emotion"], values["relationship"]] != json.loads(recalled.social_prompt):
        raise ValueError("Planner social input differs from bound rendering")
    if values["memories"] != recalled.memories or values["history"] != recalled.history:
        raise ValueError("Planner memory/history differs from original inputs")
    if values["interests"] != values["persona"].get("evolving", {}).get("interests", []) + values[
        "persona"
    ].get("short_term", {}).get("temporary_interests", []):
        raise ValueError("Unknown planner interest inputs")
    view = RecallView(conn, owner, scope, settings)
    goals = []
    for supplied in values["goals"]:
        row = conn.execute("SELECT * FROM goals WHERE id=?", (supplied["id"],)).fetchone()
        if (
            row is None
            or row["owner"] != owner
            or row["scope"] != scope
            or not GoalService._visible(conn, row)
            or GoalService._state(row).model_dump(mode="json") != supplied
        ):
            raise ValueError("Planning goal changed")
        ids = json.loads(row["evidence"])
        goals.append(
            Goal(
                id=row["id"],
                hash=digest(dict(row)),
                source_event=row["source_event"],
                refs=ids,
                history_watermark=conn.execute(
                    "SELECT COALESCE(MAX(rowid),0) FROM goal_history WHERE goal_id=?", (row["id"],)
                ).fetchone()[0],
                memories=[_memory(view, mid) for mid in ids],
            )
        )
    selection = (
        [event.event_id for event in SocialService._events(conn, owner, scope)]
        if settings.affect_enabled
        else []
    )
    if set(selection) != {item["event_id"] for item in manifest["social"]}:
        raise ValueError("Planning relationship input changed")
    completed, triggers = extras_proof
    proof = Snapshot(
        projection=digest(values),
        observed_at=values["time"]["utc"],
        timezone=values["time"]["timezone"],
        trigger_hash=digest(values["trigger"]),
        auxiliary_hash=digest(manifest),
        persona_control=digest(values["persona"]),
        social_selection=selection,
        goals=goals,
        completed=completed,
        triggers=triggers,
    )
    encoded = proof.model_dump_json()
    if len(encoded.encode()) > MAX_BYTES:
        raise ValueError("Planning input budget exhausted")
    # These are actual observations, not new permission grants or task outcomes.
    observed = datetime.fromisoformat(proof.observed_at)
    if (
        observed.tzinfo is None
        or values["time"]["local"] != observed.astimezone(ZoneInfo(proof.timezone)).isoformat()
    ):
        raise ValueError("Invalid planning time observation")
    return proof.model_dump(mode="json")


def _valid_snapshot(conn, owner, scope, item, settings, *, goal_updates=None):
    from .goals import GoalService
    from .memory_recall import RecallView
    from .social import SocialService

    if item.timezone != settings.timezone:
        return False
    observed = datetime.fromisoformat(item.observed_at)
    if observed.tzinfo is None or observed.utcoffset() is None:
        return False
    # Actual elapsed time does not rewrite this historical observation. Expiry,
    # current time windows, halt, budget and execution rights remain separate.
    observed.astimezone(UTC)
    view = RecallView(conn, owner, scope, settings)
    current_selection = (
        [event.event_id for event in SocialService._events(conn, owner, scope)]
        if settings.affect_enabled
        else []
    )
    if current_selection != item.social_selection:
        return False
    started = monotonic()
    for goal in item.goals:
        if monotonic() - started > MAX_SECONDS:
            return False
        row = conn.execute("SELECT * FROM goals WHERE id=?", (goal.id,)).fetchone()
        if (
            row is None
            or row["owner"] != owner
            or row["scope"] != scope
            or not GoalService._visible(conn, row)
        ):
            return False
        if digest(dict(row)) != goal.hash:
            event_id = (goal_updates or {}).get(goal.id)
            changes = conn.execute(
                "SELECT event_id FROM goal_history WHERE goal_id=? AND rowid>? ORDER BY rowid LIMIT 129",
                (goal.id, goal.history_watermark),
            ).fetchall()
            if (
                not event_id
                or not _event(conn, event_id, owner, scope)
                or not changes
                or len(changes) > 128
                or any(change["event_id"] != event_id for change in changes)
                or row["source_event"] != goal.source_event
                or json.loads(row["evidence"]) != goal.refs
            ):
                return False
        for binding in goal.memories:
            if _memory(view, binding.memory_id) != binding:
                return False
    for item_type, records in ((Completed, item.completed), (Trigger, item.triggers)):
        for record in records:
            if monotonic() - started > MAX_SECONDS:
                return False
            if item_type is Completed:
                row = conn.execute("SELECT * FROM activities WHERE id=?", (record.id,)).fetchone()
                observation = _completion_observation(conn, row, owner, scope)
                if (
                    row is None
                    or row["owner"] != owner
                    or row["scope"] != scope
                    or row["status"] != "completed"
                    or observation is None
                    or observation["id"] != record.audit_id
                    or digest(dict(observation)) != record.audit_hash
                    or digest(dict(row)) != record.hash
                    or not _event(conn, record.source_event, owner, scope)
                    or record.memory.source_event != record.source_event
                    or view.memory(record.memory.memory_id) is None
                    or view.memory(record.memory.memory_id)["key"] != "activity:" + record.id
                ):
                    return False
            else:
                row = conn.execute(
                    "SELECT * FROM activity_triggers WHERE event_id=?", (record.event_id,)
                ).fetchone()
                if (
                    row is None
                    or row["owner"] != owner
                    or row["scope"] != scope
                    or _trigger_hash(row) != record.hash
                    or not _event(conn, record.event_id, owner, scope)
                    or row["memory_id"] != record.memory.memory_id
                ):
                    return False
            if _memory(view, record.memory.memory_id) != record.memory:
                return False
    return monotonic() - started <= MAX_SECONDS


def context_valid(conn, owner, scope, context, settings):
    try:
        proof = Snapshot.model_validate(getattr(context.recalled, "planning_inputs", None))
        return (
            proof.projection == digest(context)
            and proof.auxiliary_hash == digest(context.recalled.auxiliary_receipt["manifest"])
            and _valid_snapshot(conn, owner, scope, proof, settings)
        )
    except (ValidationError, TypeError, ValueError, KeyError, AttributeError, sqlite3.Error):
        return False


def bind(conn, owner, scope, contexts, settings):
    snapshots = []
    for context in contexts:
        value = getattr(context, "planning_inputs", None)
        if value is None:
            continue  # A trusted memory-only reader has no extra planner fields.
        item = Snapshot.model_validate(value)
        if not _valid_snapshot(conn, owner, scope, item, settings):
            raise ValueError("Planning input changed before enqueue")
        if item not in snapshots:
            snapshots.append(item)
    if not snapshots:
        raise ValueError("Missing current planning receipt")
    proof = Envelope(format=1, owner=owner, scope=scope, snapshots=snapshots).model_dump(
        mode="json"
    )
    if len(json.dumps(proof).encode()) > MAX_BYTES:
        raise ValueError("Planning input budget exceeded")
    return proof


def _parse(payload):
    value = json.loads(payload) if isinstance(payload, str) else payload
    if not isinstance(value, dict):
        raise ValueError("Invalid task payload")
    proof = value.get(KEY)
    if proof is None or len(json.dumps(proof).encode()) > MAX_BYTES:
        raise ValueError("Missing planning receipt")
    return value, Envelope.model_validate(proof)


def validate(conn, owner, scope, payload, settings, *, goal_updates=None, required=False):
    try:
        value = json.loads(payload) if isinstance(payload, str) else payload
        if isinstance(value, dict) and KEY not in value:
            return not required
        value, proof = _parse(value)
        if (proof.owner, proof.scope) != (owner, scope):
            return False
        standard = value.get("_read_dependencies_v1", {})
        hashes = {digest(manifest) for manifest in standard.get("auxiliary", [])}
        return all(
            item.auxiliary_hash in hashes
            and _valid_snapshot(conn, owner, scope, item, settings, goal_updates=goal_updates)
            for item in proof.snapshots
        )
    except (
        ValidationError,
        ValueError,
        TypeError,
        KeyError,
        RuntimeError,
        AttributeError,
        sqlite3.Error,
    ):
        return False


def refs(payload):
    result = {
        "known": False,
        "owner": None,
        "scope": None,
        "memory_ids": set(),
        "revision_ids": set(),
        "event_ids": set(),
        "history_ids": set(),
        "auxiliary_ids": set(),
        "association_ids": set(),
    }
    try:
        _, proof = _parse(payload)
        result.update(known=True, owner=proof.owner, scope=proof.scope)
        count = 0
        for item in proof.snapshots:
            bindings = []
            for goal in item.goals:
                result["auxiliary_ids"].add(goal.id)
                result["event_ids"].add(goal.source_event)
                bindings.extend(goal.memories)
            for record in item.completed:
                result["auxiliary_ids"].add(record.id)
                result["event_ids"].add(record.source_event)
                bindings.append(record.memory)
            for record in item.triggers:
                result["event_ids"].add(record.event_id)
                bindings.append(record.memory)
            for binding in bindings:
                result["association_ids"].update(edge[0] for edge in binding.associations)
                for mid, revision, source_event in binding.sources:
                    count += 1
                    if count > 1024:
                        raise ValueError("Planning dependency budget exceeded")
                    result["memory_ids"].add(mid)
                    result["revision_ids"].add(revision)
                    result["event_ids"].add(source_event)
        return result
    except (ValidationError, ValueError, TypeError, KeyError, AttributeError):
        result["known"] = False
        return result
