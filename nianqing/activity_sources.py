"""Native accepted-control origin, distinct from verified activity completion."""

import json

from .storage import utc_now
from .writer_sources import digest

CATEGORY = "activity_execution_v1"


def record(conn, activity_id, event_id, owner, scope):
    if not conn.in_transaction:
        raise RuntimeError("Activity origin requires the acceptance transaction")
    row = conn.execute("SELECT * FROM activities WHERE id=?", (activity_id,)).fetchone()
    if row is None or (row["owner"], row["scope"], row["status"]) != (owner, scope, "running"):
        raise ValueError("Activity origin identity is unavailable")
    payload = json.loads(row["payload"])
    value = dict(
        format=1,
        activity_id=activity_id,
        event_id=event_id,
        owner=owner,
        scope=scope,
        payload_hash=digest(payload),
    )
    if conn.execute(
        "SELECT 1 FROM audit WHERE category=? AND event_id=?", (CATEGORY, event_id)
    ).fetchone():
        raise ValueError("Activity origin cannot be re-signed")
    conn.execute(
        "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
        (utc_now(), CATEGORY, event_id, json.dumps(value, sort_keys=True)),
    )


def parse(row):
    if len(row["outcome"].encode()) > 4096:
        raise ValueError("Activity origin budget exceeded")
    value = json.loads(row["outcome"])
    if (
        not isinstance(value, dict)
        or set(value) != {"format", "activity_id", "event_id", "owner", "scope", "payload_hash"}
        or type(value["format"]) is not int
        or value["format"] != 1
        or value["event_id"] != row["event_id"]
        or any(not isinstance(v, str) or not v for k, v in value.items() if k != "format")
    ):
        raise ValueError("Invalid activity origin")
    return value


def matches(conn, value):
    row = conn.execute("SELECT * FROM activities WHERE id=?", (value["activity_id"],)).fetchone()
    return bool(
        row is not None
        and (row["owner"], row["scope"]) == (value["owner"], value["scope"])
        and len(row["payload"].encode()) <= 2 * 1024 * 1024
        and digest(json.loads(row["payload"])) == value["payload_hash"]
    )


def current(conn, event_id, owner, scope):
    """Legacy accepted decisions without original bindings remain unknown.

    Revalidate frozen memory versions without recursively re-reading the goals
    which originally influenced this goal. D2 controls wider exact cleanup.
    """
    accepted = conn.execute(
        "SELECT 1 FROM audit WHERE category='autonomy' AND event_id=? AND outcome='internal_decision_accepted' LIMIT 1",
        (event_id,),
    ).fetchone()
    rows = conn.execute(
        "SELECT event_id,outcome FROM audit WHERE category=? AND event_id=? LIMIT 2",
        (CATEGORY, event_id),
    ).fetchall()
    if not accepted and not rows and not event_id.startswith("activity:"):
        return True  # Ordinary authenticated events, not a planner origin.
    # The reserved native namespace only refuses undocumented control events;
    # it never establishes provenance or supplies a missing historical version.
    if not accepted or len(rows) != 1:
        return False
    try:
        value = parse(rows[0])
        if (value["owner"], value["scope"]) != (owner, scope) or not matches(conn, value):
            return False
        from .config import Settings
        from .memory_recall import RecallView
        from .queued_reads import _capsule, refs

        activity = conn.execute(
            "SELECT payload FROM activities WHERE id=?", (value["activity_id"],)
        ).fetchone()
        source = refs(activity[0])
        if not source["known"] or len(source["revision_ids"]) > 1024:
            return False
        view = RecallView(conn, owner, scope, Settings())
        capsule = _capsule(activity[0])
        historical = {
            tuple(item[:3])
            for context in capsule.get("contexts", [])
            if context.get("context_v1") is not None
            for item in context["context_v1"]["historical"]
        }
        for mid in source["memory_ids"]:
            if not view.visible(mid):
                return False
        for rid in source["revision_ids"]:
            revision = view.revision(rid)
            if revision is None:
                return False
            memory = view.memory(revision["memory_id"])
            if memory is None:
                return False
            if revision["status"] == "current":
                if view.head(memory["id"])["id"] != rid:
                    return False
            elif revision["status"] == "superseded":
                if (
                    memory["id"],
                    rid,
                    revision["source_event"],
                ) not in historical or not view.allowed(memory, revision):
                    return False
            else:
                return False
        return True
    except (ValueError, TypeError, KeyError, RuntimeError):
        return False


def forget(conn, event_id):
    conn.execute("DELETE FROM audit WHERE category=? AND event_id=?", (CATEGORY, event_id))
