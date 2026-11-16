"""Body-free, server-issued read bindings for the existing durable queues.

These are provenance receipts, never an execution permission. Missing receipts
are unknown; they are not reconstructed from today's memory head after restart.
"""

import json
from datetime import UTC, datetime

from .dialogue_reads import COVERAGE, MAX_READS, freeze
from .history_validation import RESOLVABLE, HistoryValidator, RejectedHistory
from .memory_recall import RecallView

KEY = "_read_dependencies_v1"
MAX_BYTES = 256_000
MAX_QUEUE_SCAN = 1024


def body(payload):
    """Strip the server-only envelope before strict business-model parsing."""
    value = json.loads(payload) if isinstance(payload, str) else dict(payload)
    value.pop(KEY, None)
    return value


def bind(conn, owner, scope, *, contexts=(), evidence=(), settings=None):
    """Issue inside the insertion transaction, never from model payload fields.

    A literal receipt attests only to the server-supplied literal operation and
    explicit evidence; it does not retroactively certify unknown model inputs.
    """
    if not conn.in_transaction:
        raise ValueError("Queued reads require the enqueue transaction")
    contexts = [context for context in contexts if context is not None]
    if len(contexts) > 2:
        raise ValueError("Queued context budget exceeded")
    memories, history, auxiliary, flags = set(), set(), [], {COVERAGE}
    for context in contexts:
        receipt = freeze(conn, owner, scope, context, settings=settings)
        memories.update(receipt.memories)
        history.update(receipt.history)
        flags.update(receipt.coverage)
        if receipt.auxiliary:
            manifest = json.loads(receipt.auxiliary)
            if manifest not in auxiliary:
                auxiliary.append(manifest)
    # A server's explicit evidence list also participates, even when it was not
    # one of the selected snippets supplied to a contextual planner.
    view = RecallView(conn, owner, scope, settings)
    for identifier in set(evidence):
        snapshot = view.snapshot(identifier)
        if not snapshot:
            flags.add("unresolved_version")
            continue
        for mid, revision_id, _ in snapshot:
            head = view.head(mid)
            if head is None or head["id"] != revision_id:
                flags.add("unresolved_version")
            else:
                memories.add((mid, revision_id, head["source_event"], "hard_dependency", ""))
    if len(memories) > MAX_READS or len(history) > 64:
        raise ValueError("Queued read budget exceeded")
    result = {
        "format": 1,
        "owner": owner,
        "scope": scope,
        "mode": "contextual" if contexts else "literal",
        "coverage": sorted(flags),
        "memories": [list(value) for value in sorted(memories)],
        "history": [list(value) for value in sorted(history)],
        "auxiliary": auxiliary,
        "goal_history": [
            [
                identifier,
                conn.execute(
                    "SELECT COALESCE(MAX(rowid),0) FROM goal_history WHERE goal_id=?",
                    (identifier,),
                ).fetchone()[0],
            ]
            for identifier in sorted(
                {entry["id"] for manifest in auxiliary for entry in manifest["goals"]}
            )
        ],
    }
    if len(json.dumps(result).encode()) > MAX_BYTES:
        raise ValueError("Queued read budget exceeded")
    return result


def _capsule(payload):
    payload = json.loads(payload) if isinstance(payload, str) else payload
    if not isinstance(payload, dict):
        raise ValueError("Invalid queued payload")
    capsule = payload.get(KEY)
    if (
        not isinstance(capsule, dict)
        or set(capsule) - {"goal_history"}
        != {"format", "owner", "scope", "mode", "coverage", "memories", "history", "auxiliary"}
        or type(capsule["format"]) is not int
        or capsule["format"] != 1
        or capsule["mode"] not in {"contextual", "literal"}
        or not isinstance(capsule["owner"], str)
        or not isinstance(capsule["scope"], str)
        or not isinstance(capsule["coverage"], list)
        or not all(isinstance(flag, str) for flag in capsule["coverage"])
        or not isinstance(capsule["memories"], list)
        or len(capsule["memories"]) > MAX_READS
        or not isinstance(capsule["history"], list)
        or len(capsule["history"]) > 64
        or not isinstance(capsule["auxiliary"], list)
        or len(capsule["auxiliary"]) > 2
        or len(json.dumps(capsule).encode()) > MAX_BYTES
    ):
        raise ValueError("Unknown queued read coverage")
    watermarks = capsule.get("goal_history", [])
    if (
        not isinstance(watermarks, list)
        or len(watermarks) > 12
        or any(
            not isinstance(entry, list)
            or len(entry) != 2
            or not isinstance(entry[0], str)
            or type(entry[1]) is not int
            or entry[1] < 0
            for entry in watermarks
        )
        or len({entry[0] for entry in watermarks}) != len(watermarks)
    ):
        raise ValueError("Invalid queued goal history")
    for entry, size in [
        *((entry, 5) for entry in capsule["memories"]),
        *((entry, 2) for entry in capsule["history"]),
    ]:
        if (
            not isinstance(entry, list)
            or len(entry) != size
            or not all(isinstance(item, str) for item in entry)
        ):
            raise ValueError("Invalid queued read entry")
    return capsule


def _goal_sources(conn, owner, scope, settings, manifest, goal_updates, goal_history):
    """A running internal action may change only its own goal's state.

    Preserve the original goal source and exact evidence. Every change after
    enqueue must belong to this activity's trusted event; an external pause or
    revision is never excused as a self-update. Older receipts without a history
    watermark cannot use this exception.
    """
    from .dialogue_auxiliary import _Read, _settings

    if (
        not isinstance(manifest, dict)
        or (manifest.get("owner"), manifest.get("scope")) != (owner, scope)
        or manifest.get("format") != 1
        or manifest.get("mode") != "normal"
        or manifest.get("settings_hash") != _settings(settings)
    ):
        return False
    reader = _Read(conn, owner, scope, settings)
    if not reader.bound_persona(manifest["persona"]):
        return False
    for entry in manifest["social"]:
        row = conn.execute("SELECT * FROM social_events WHERE id=?", (entry["id"],)).fetchone()
        if reader.social_row(row) != entry:
            return False
    if reader.consent() != manifest["consent"]:
        return False
    for entry in manifest["goals"]:
        row = conn.execute("SELECT * FROM goals WHERE id=?", (entry["id"],)).fetchone()
        if entry["id"] not in goal_updates:
            if reader.goal(row) != entry:
                return False
        else:
            event_id = goal_updates[entry["id"]]
            watermark = goal_history.get(entry["id"])
            if not isinstance(event_id, str) or watermark is None:
                return False
            changes = conn.execute(
                "SELECT event_id FROM goal_history WHERE goal_id=? AND rowid>? ORDER BY rowid LIMIT 129",
                (entry["id"], watermark),
            ).fetchall()
            if (
                row is None
                or row["owner"] != owner
                or row["scope"] != scope
                or row["source_event"] != entry["source_event"]
                or json.loads(row["evidence"]) != entry["refs"]
                or not changes
                or len(changes) > 128
                or any(change["event_id"] != event_id for change in changes)
            ):
                return False
            reader.event(event_id, scope)
            reader.event(entry["source_event"], scope)
            for identifier in entry["refs"]:
                reader.memory(identifier)
    for entry in manifest["memories"]:
        if reader.memory(entry["memory_id"]) != entry:
            return False
    reader.check()
    return [reader.memories[key] for key in sorted(reader.memories)] == manifest["memories"]


def validate(conn, owner, scope, payload, settings=None, *, goal_updates=None):
    """Revalidate only frozen inputs with the same bounded B1 safety gate."""
    try:
        capsule = _capsule(payload)
        flags = set(capsule["coverage"])
        if (
            (capsule["owner"], capsule["scope"]) != (owner, scope)
            or COVERAGE not in flags
            or not flags <= RESOLVABLE
            or (flags - {COVERAGE} and not capsule["history"])
        ):
            return False
        view = RecallView(conn, owner, scope, settings)
        validator = HistoryValidator(view)
        upstream = set()
        for identifier, status in capsule["history"]:
            if status not in {"recorded", "partial"} or validator.validate(identifier) is None:
                return False
            upstream.add(identifier)
        for mid, revision, event, role, via in capsule["memories"]:
            if role not in {"direct", "hard_dependency", "event_evidence", "inherited"}:
                return False
            if (role == "inherited" and via not in upstream) or (role != "inherited" and via):
                return False
            validator._memory(
                {
                    "memory_id": mid,
                    "revision_id": revision,
                    "source_event": event,
                    "role": role,
                    "via_event": via,
                }
            )
        if capsule["auxiliary"]:
            from .dialogue_auxiliary import validate as valid_auxiliary

            for value in capsule["auxiliary"]:
                if not valid_auxiliary(conn, owner, scope, settings, value) and not (
                    isinstance(goal_updates, dict)
                    and goal_updates
                    and _goal_sources(
                        conn,
                        owner,
                        scope,
                        settings,
                        value,
                        goal_updates,
                        dict(capsule.get("goal_history", [])),
                    )
                ):
                    return False
        validator.budget()
        return True
    except (ValueError, TypeError, KeyError, RejectedHistory, RuntimeError):
        return False


def refs(payload):
    """Return metadata refs for impact matching, never infer missing provenance."""
    result = {
        "known": False,
        "owner": None,
        "scope": None,
        "memory_ids": set(),
        "revision_ids": set(),
        "event_ids": set(),
        "history_ids": set(),
        "auxiliary_ids": set(),
    }
    try:
        capsule = _capsule(payload)
        result.update(known=True, owner=capsule["owner"], scope=capsule["scope"])
        flags = set(capsule["coverage"])
        if (
            COVERAGE not in flags
            or not flags <= RESOLVABLE
            or (flags - {COVERAGE} and not capsule["history"])
        ):
            result["known"] = False
        for mid, revision, event, _role, _via in capsule["memories"]:
            result["memory_ids"].add(mid)
            result["revision_ids"].add(revision)
            result["event_ids"].add(event)
        result["history_ids"].update(entry[0] for entry in capsule["history"])
        for manifest in capsule["auxiliary"]:
            for entry in manifest.get("memories", []):
                result["memory_ids"].add(entry["memory_id"])
                result["revision_ids"].add(entry["revision_id"])
                result["event_ids"].add(entry["source_event"])
                for mid, revision, _scope in entry.get("snapshot", []):
                    result["memory_ids"].add(mid)
                    result["revision_ids"].add(revision)
            for section in ("social", "goals"):
                for entry in manifest.get(section, []):
                    result["auxiliary_ids"].add(entry["id"])
                    result["memory_ids"].update(entry.get("refs", []))
                    if entry.get("memory_id"):
                        result["memory_ids"].add(entry["memory_id"])
                    for field in ("source_event", "event_id"):
                        if entry.get(field):
                            result["event_ids"].add(entry[field])
            for entry in manifest.get("persona", {}).get("changes", []):
                result["auxiliary_ids"].add(entry["id"])
                result["memory_ids"].update(entry.get("refs", []))
        return result
    except (ValueError, TypeError, KeyError, AttributeError):
        result["known"] = False
        return result


def invalidate(conn, impact, *, private, reason):
    """Fence pending/running work within the affected owner's trusted scope.

    Unknown work is blocked, not reported as precisely traced. The caller owns
    the transaction. A possibly dispatched QQ operation becomes terminal unknown.
    """
    get = (
        impact.get
        if isinstance(impact, dict)
        else lambda key, default=None: getattr(impact, key, default)
    )
    owner = get("owner")
    if not owner or not conn.in_transaction:
        raise ValueError("Queue invalidation requires owner and transaction")
    scope, allowed_scope = get("scope"), get("allowed_scope")
    affected = {
        "memory_ids": set(get("memory_ids", ())),
        "revision_ids": set(get("revision_ids", ())),
        "event_ids": set(get("event_ids", ())),
        "history_ids": set(get("history_ids", ())) | set(get("dialogue_event_ids", ())),
        "auxiliary_ids": set(get("auxiliary_ids", ())),
    }
    now = datetime.now(UTC).isoformat()
    counts = {
        "activities": 0,
        "qq_operations": 0,
        "unknown": 0,
        "unknown_terminal": 0,
        "truncated": False,
    }
    for table, actor in (("activities", "owner"), ("qq_operations", "actor")):
        rows = conn.execute(
            f"SELECT * FROM {table} WHERE {actor}=? "
            + ("" if private else "AND status IN ('pending','running') ")
            + ("AND scope=? " if scope else "")
            + "ORDER BY rowid LIMIT ?",
            (owner, *((scope,) if scope else ()), MAX_QUEUE_SCAN + 1),
        ).fetchall()
        if len(rows) > MAX_QUEUE_SCAN:
            counts["truncated"] = True
            raise ValueError("Queue impact budget exceeded")
        for row in rows:
            if allowed_scope is not None and row["scope"] == allowed_scope:
                continue
            try:
                already_erased = (
                    json.loads(row["result"]).get("status") == "redacted"
                    and json.loads(row["payload"]) == {}
                    and json.loads(row["evidence"]) == []
                )
            except (ValueError, TypeError, AttributeError):
                already_erased = False
            if already_erased:
                continue
            source = refs(row["payload"])
            hit = any(source[key] & identifiers for key, identifiers in affected.items())
            event = row["source_event"] if table == "activities" else row["event_id"]
            hit = hit or event in affected["event_ids"]
            try:
                hit = hit or bool(set(json.loads(row["evidence"])) & affected["memory_ids"])
            except (TypeError, ValueError):
                source["known"] = False
            unknown = not source["known"]
            active = row["status"] in {"pending", "running"}
            if unknown and not hit and not active:
                try:
                    erased = json.loads(row["result"]).get("status") == "redacted"
                except (ValueError, TypeError, AttributeError):
                    erased = False
                counts["unknown_terminal"] += int(not erased)
                continue
            if not hit and not unknown:
                continue
            status = row["status"]
            if active:
                status = (
                    "unknown"
                    if table == "qq_operations" and row["status"] == "running"
                    else "cancelled"
                )
            outcome = (
                "queued_dependency_unknown" if unknown and not hit else "queued_source_withdrawn"
            )
            redacted = {"status": "redacted" if private else status, "reason": outcome}
            # Private deletion cannot retain a derived draft or decision body.
            # Ordinary invalidation retains legal history but cannot execute it.
            assignments = "status=?,finished_at=?,result=?"
            values = [status, now if active else row["finished_at"], json.dumps(redacted)]
            if private:
                assignments += ",payload='{}',evidence='[]'"
                if table == "activities":
                    assignments += ",decision=''"
            conn.execute(f"UPDATE {table} SET {assignments} WHERE id=?", (*values, row["id"]))
            if private and table == "activities":
                conn.execute(
                    "UPDATE activity_decisions SET reason='source_withdrawn',evidence='[]' WHERE activity_id=?",
                    (row["id"],),
                )
            conn.execute(
                "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,NULL,?)",
                (now, "queue_dependency", outcome),
            )
            counts[table] += 1
            counts["unknown"] += int(unknown)
    return counts
