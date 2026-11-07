"""Bounded, explicit owner history inspection; never an automatic recall route."""

from __future__ import annotations

from datetime import UTC, datetime

from . import media_provenance


def read_history(conn, owner, scope, memory_id, *, request_event, run_id, settings=None, limit=20):
    """Require a live trusted message, current ACL and frozen per-revision ACL.

    The caller derives owner/scope/event/run from the authenticated message
    pipeline. None of these are model-selected arguments or an admin bypass.
    Sharing a current value does not grant historical access in another scope.
    """
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 20:
        raise ValueError("History limit must be between 1 and 20")
    request = conn.execute(
        """SELECT 1 FROM events e JOIN runs r ON r.id=e.run_id
        WHERE e.id=? AND e.actor=? AND e.scope=? AND e.run_id=?
          AND e.status='processing' AND r.stopped_at IS NULL""",
        (request_event, owner, scope, run_id),
    ).fetchone()
    runtime = conn.execute("SELECT run_id FROM runtime_state WHERE id=1").fetchone()
    if not request or (runtime and runtime[0] != run_id):
        return []
    root = conn.execute(
        """SELECT m.* FROM memories m JOIN events e ON e.id=m.source_event
        WHERE m.id=? AND m.owner=? AND m.scope IN (?, '@shared')
          AND e.status='generated' AND e.actor=m.owner""",
        (memory_id, owner, scope),
    ).fetchone()
    if root is None:
        return []
    # A hard evidence dependency must remain usable in this same scene. Typed
    # semantic associations are not permissions or hard evidence dependencies.
    if conn.execute(
        """WITH RECURSIVE sources(id) AS (
            SELECT ? UNION SELECT l.source_id FROM memory_links l JOIN sources s ON l.derived_id=s.id
        ) SELECT 1 FROM sources s JOIN memories m ON m.id=s.id
        JOIN events e ON e.id=m.source_event
        WHERE m.owner!=? OR m.scope NOT IN (?, '@shared') OR e.status!='generated'
          OR e.actor!=m.owner LIMIT 1""",
        (memory_id, owner, scope),
    ).fetchone():
        return []
    rows = conn.execute(
        """SELECT r.*,m.kind AS memory_kind,m.key AS memory_key,p.source_kind
        FROM memory_revisions r JOIN memories m ON m.id=r.memory_id
        JOIN memory_revision_provenance p ON p.revision_id=r.id
        JOIN events e ON e.id=r.source_event
        WHERE r.memory_id=? AND r.owner_snapshot=? AND r.origin_scope_snapshot=?
          AND r.scope_at_capture IN (?, '@shared') AND r.status IN ('superseded','corrected')
          AND e.actor=? AND e.scope=? AND e.status='generated'
        ORDER BY r.revision_no DESC LIMIT ?""",
        (memory_id, owner, scope, scope, owner, scope, limit),
    ).fetchall()
    result, remaining = [], 6000
    for row in rows:
        revision = dict(row)
        is_media = revision["memory_kind"] == "context" and revision["memory_key"].startswith(
            ("vision:", "speech:")
        )
        if is_media:
            if settings is None or not media_provenance.revision_access(
                conn, revision, owner, scope, cloud=False, settings=settings
            ):
                continue
        content = media_provenance.history_content(revision)
        if not content or len(content) > remaining:
            continue
        remaining -= len(content)
        result.append(
            {
                key: revision[key]
                for key in (
                    "id",
                    "memory_id",
                    "revision_no",
                    "status",
                    "epistemic",
                    "confidence",
                    "source_kind",
                    "change_kind",
                    "source_event",
                    "event_time_start",
                    "event_time_end",
                    "asserted_at",
                    "recorded_at",
                    "valid_from",
                    "valid_to",
                    "revised_at",
                )
            }
            | {"content": content}
        )
    conn.execute(
        "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,'memory_history',?,?)",
        (
            datetime.now(UTC).isoformat(),
            request_event,
            "history_inspected" if result else "history_unavailable",
        ),
    )
    return result
