"""Explicit scene-bound metadata review of old state, never retroactive proof.

Unknown-state archiving here is an administrative view marker, not M4 storage
archiving, consent, execution permission, a fact confirmation or source repair.
"""

import asyncio
import json

from .memory_evidence import trusted_request
from .storage import utc_now
from .writer_sources import GOAL, SOCIAL, digest, social_valid

CATEGORY = "source_review_v1"


def _record(conn, kind, identifier, owner, scope):
    if kind == "goal":
        row = conn.execute(
            "SELECT * FROM goals WHERE id=? AND owner=? AND scope=?", (identifier, owner, scope)
        ).fetchone()
        history = conn.execute(
            "SELECT id FROM goal_history WHERE goal_id=? ORDER BY rowid DESC LIMIT 1", (identifier,)
        ).fetchone()
        return row, GOAL, history[0] if history else ""
    if kind == "social":
        row = conn.execute(
            "SELECT * FROM social_events WHERE id=? AND actor=? AND scope=?",
            (identifier, owner, scope),
        ).fetchone()
        return row, SOCIAL, identifier
    if kind == "consent" and identifier == owner:
        from .consent_sources import CATEGORY as CONSENT
        from .consent_sources import identifier as consent_id

        row = conn.execute(
            "SELECT * FROM relationship_consents WHERE actor=? AND scope=?", (owner, scope)
        ).fetchone()
        return row, CONSENT, consent_id(row) if row is not None else ""
    return None, "", ""


def _view(conn, kind, identifier, owner, scope):
    row, category, receipt_id = _record(conn, kind, identifier, owner, scope)
    if row is None:
        return None
    receipts = conn.execute(
        "SELECT outcome FROM audit WHERE category=? AND event_id=? LIMIT 2", (category, receipt_id)
    ).fetchall()
    status, trusted = "missing_receipt", False
    if receipts:
        status = "unverifiable_receipt"
        try:
            if len(receipts) != 1 or len(receipts[0][0].encode()) > 128_000:
                raise ValueError
            proof = json.loads(receipts[0][0])
            if not isinstance(proof, dict):
                raise ValueError
            exact = [*proof.get("inputs", []), *proof.get("reads", [])]
            if len(exact) > 1024:
                raise ValueError
            versions = []
            for item in exact:
                revision = conn.execute(
                    "SELECT status FROM memory_revisions WHERE id=? AND memory_id=? AND owner_snapshot=?",
                    (item["revision_id"], item["memory_id"], owner),
                ).fetchone()
                if revision is None:
                    raise ValueError
                versions.append(revision[0])
            if kind == "goal":
                from .goals import GoalService

                trusted = GoalService._visible(conn, row)
            elif kind == "social":
                trusted = social_valid(conn, row, scope)
            else:
                from .consent_sources import valid

                trusted = valid(conn, row, scope)
            status = "verified" if trusted else "invalid_source"
            if not trusted and "corrected" in versions:
                status = "corrected_source"
            elif not trusted and any(v in {"retracted", "legacy_invalidated"} for v in versions):
                status = "withdrawn_source"
        except (ValueError, TypeError, KeyError, RuntimeError):
            trusted = False
    # A missing receipt cannot be explained by reading today's replacement head.
    raw_status = row["status"] if kind == "goal" else ("active" if row["active"] else "inactive")
    if kind == "goal" and (
        row["source_event"].startswith("activity:")
        or conn.execute(
            "SELECT 1 FROM audit WHERE category='autonomy' AND event_id=? "
            "AND outcome='internal_decision_accepted' LIMIT 1",
            (row["source_event"],),
        ).fetchone()
    ):
        if not conn.execute(
            "SELECT 1 FROM audit WHERE category='activity_execution_v1' AND event_id=? LIMIT 1",
            (row["source_event"],),
        ).fetchone():
            status, trusted = "missing_execution_receipt", False
    active = raw_status in {"pending", "in_progress", "paused", "active"}
    sources = (
        [row["user_event"], row["character_event"]]
        if kind == "consent"
        else [row["source_event"] if kind == "goal" else row["event_id"]]
    )
    if any(
        not conn.execute(
            "SELECT 1 FROM events WHERE id=? AND actor=? AND scope=? AND status='generated'",
            (event, owner, scope),
        ).fetchone()
        for event in sources
    ):
        status, trusted = "invalid_source", False
    row_hash = digest(dict(row))
    marker = conn.execute(
        "SELECT outcome FROM audit WHERE category=? AND "
        "CASE WHEN json_valid(outcome) THEN "
        "json_extract(outcome,'$.owner')=? AND json_extract(outcome,'$.scope')=? "
        "AND json_extract(outcome,'$.kind')=? AND json_extract(outcome,'$.id')=? "
        "AND json_extract(outcome,'$.row_hash')=? ELSE 0 END ORDER BY rowid DESC LIMIT 1",
        (CATEGORY, owner, scope, kind, identifier, row_hash),
    ).fetchall()
    archived = False
    for item in marker:
        try:
            value = json.loads(item[0])
            if (
                value.get("owner"),
                value.get("scope"),
                value.get("kind"),
                value.get("id"),
                value.get("row_hash"),
            ) == (owner, scope, kind, identifier, row_hash):
                archived = value.get("action") == "archive_unknown"
                break
        except (ValueError, TypeError, AttributeError):
            continue
    return {
        "id": identifier,
        "kind": kind,
        "owner": owner,
        "scope": scope,
        "provenance": status,
        "receipt_present": bool(receipts),
        "record_status": raw_status,
        "usable_current": bool(trusted and active),
        "review": "archived_unknown" if archived else "unreviewed",
        "row_hash": row_hash,
        "historical_truth_confirmed": False,
    }


class SourceGovernance:
    """Internal trusted-host API; deliberately not exposed as a model tool."""

    def __init__(self, store):
        self.store = store

    def _review(self, owner, scope, kind, identifier, request_event, run_id, archive, authorized):
        conn = self.store._connect()
        try:
            conn.execute("BEGIN IMMEDIATE" if archive else "BEGIN")
            if not trusted_request(conn, owner, scope, request_event, run_id):
                return None
            view = _view(conn, kind, identifier, owner, scope)
            if view is None or not archive:
                return view
            if authorized is not True or view["usable_current"] or view["provenance"] == "verified":
                return None
            effect = {
                k: view[k] for k in ("owner", "scope", "kind", "id", "row_hash", "provenance")
            }
            effect.update(format=1, action="archive_unknown")
            old = conn.execute(
                "SELECT outcome FROM audit WHERE category=? AND event_id=? LIMIT 2",
                (CATEGORY, request_event),
            ).fetchall()
            if old:
                if len(old) != 1 or json.loads(old[0][0]) != effect:
                    return None
            else:
                conn.execute(
                    "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
                    (utc_now(), CATEGORY, request_event, json.dumps(effect, sort_keys=True)),
                )
            conn.commit()
            return dict(view, review="archived_unknown")
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    async def inspect(self, owner, scope, kind, identifier, *, request_event, run_id):
        return await asyncio.to_thread(
            self._review, owner, scope, kind, identifier, request_event, run_id, False, False
        )

    async def archive_unknown(
        self, owner, scope, kind, identifier, *, request_event, run_id, authorized=False
    ):
        return await asyncio.to_thread(
            self._review, owner, scope, kind, identifier, request_event, run_id, True, authorized
        )
