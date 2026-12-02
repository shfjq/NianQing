"""Read-only checks for legacy current-fact recall, composed from V2 evidence rules.

Unlike historical EvidenceView.allowed, explicit sharing grants the *current*
ordinary fact across scenes. Frozen provenance is never a new ACL grant. Media
derived facts stay out of this generic route until a destination-aware consumer
is available; speech dialogue keeps its existing guarded opt-in.
"""

import hashlib
import json
from datetime import UTC, datetime

from . import media_provenance
from .memory_evidence import accessible
from .memory_query import EvidenceView
from .memory_support import live_event
from .memory_versions import _matches


def temporal_state(revision, now=None):
    """Known validity bounds only; receipt/event time never fills unknown bounds."""
    if revision is None:
        return "invalid"
    now = now or datetime.now(UTC)
    bounds = []
    for key in ("valid_from", "valid_to"):
        raw = revision[key]
        if raw is None:
            bounds.append(None)
            continue
        try:
            value = datetime.fromisoformat(raw)
            if value.tzinfo is None or value.utcoffset() is None:
                return "invalid"
            bounds.append(value)
        except (ValueError, TypeError):
            return "invalid"
    start, end = bounds
    if start is not None and end is not None and start >= end:
        return "invalid"
    if start is not None and now < start:
        return "not_yet_valid"
    if end is not None and now >= end:
        return "expired"
    return "active"


def read_time_valid(row, revision, role):
    """Current assertions/pending inputs expire; explicit historical quotes do not."""
    if row is None or revision is None:
        return False
    current_claim = (
        role == "event_evidence"
        and revision["status"] == "current"
        and row["kind"] == "context"
        and row["key"].startswith("claim:")
    )
    return role != "direct" and not current_claim or temporal_state(revision) == "active"


class RecallView(EvidenceView):
    def __init__(self, *args):
        super().__init__(*args)
        self.checked = {}
        self.history_validators = {}
        self.versioned = self.conn.execute("PRAGMA user_version").fetchone()[0] >= 8

    def snapshot(self, identifier, *, media=False):
        key = (identifier, media)
        if key in self.checked:
            return self.checked[key]
        self.checked[key] = None
        sources = self.conn.execute(
            """WITH RECURSIVE sources(id) AS (SELECT ? UNION
            SELECT l.source_id FROM memory_links l JOIN sources s ON l.derived_id=s.id LIMIT 129)
            SELECT m.* FROM sources s LEFT JOIN memories m ON m.id=s.id ORDER BY s.id""",
            (identifier,),
        ).fetchall()
        if len(sources) > 128:
            return None
        snapshot = []
        for row in sources:
            if (
                row["id"] is None
                or row["owner"] != self.owner
                or row["scope"] not in (self.scope, "@shared")
                or not live_event(self.conn, row["source_event"], self.owner, row["origin_scope"])
            ):
                return None
            is_media = row["kind"] == "context" and row["key"].startswith(("vision:", "speech:"))
            if not self.versioned:
                # Frozen pre-V2 migration fixtures have no revision tables.
                # Keep their original current-row ACL/source checks and bind
                # the row itself, without inventing a historical revision.
                # Normal Storage startup always upgrades to Schema 8 first.
                if is_media:
                    return None
                digest = hashlib.sha256(
                    json.dumps(dict(row), sort_keys=True, ensure_ascii=False).encode()
                ).hexdigest()
                snapshot.append((row["id"], "legacy-current:" + digest, row["scope"]))
                continue
            head = self.head(row["id"])
            if (
                head is None
                or head["memory_id"] != row["id"]
                or head["status"] != "current"
                or head["scope_at_capture"] not in (row["origin_scope"], "@shared")
                or not _matches(head, row)
            ):
                return None
            if is_media and (
                not media
                or not media_provenance.source_access(
                    self.conn, row["id"], self.owner, self.scope, settings=self.settings
                )
                or not media_provenance.revision_access(
                    self.conn, head, self.owner, self.scope, settings=self.settings
                )
            ):
                return None
            # A summary supports precisely the frozen versions it actually used.
            if head["writer"] == "memory.summarize":
                dependencies = self.conn.execute(
                    "SELECT source_id FROM memory_links WHERE derived_id=?", (row["id"],)
                ).fetchall()
                if not 2 <= len(dependencies) <= 8:
                    return None
                for dependency in dependencies:
                    source_head = self.head(dependency[0])
                    if (
                        source_head is None
                        or not self.conn.execute(
                            """SELECT 1 FROM memory_associations WHERE source_revision=?
                        AND relation_type='derived_from' AND target_revision=?
                        AND evidence_revision=? AND status='active'""",
                            (head["id"], source_head["id"], source_head["id"]),
                        ).fetchone()
                    ):
                        return None
            if (
                head["writer"] == "memory.summarize"
                and self.conn.execute(
                    """SELECT 1 FROM memory_associations a
                LEFT JOIN memory_v2_meta v ON v.memory_id=(
                    SELECT memory_id FROM memory_revisions WHERE id=a.target_revision)
                WHERE a.source_revision=? AND a.relation_type='derived_from'
                  AND (a.status!='active' OR a.evidence_revision!=a.target_revision
                    OR v.current_revision_id IS NULL OR v.current_revision_id!=a.target_revision
                    OR NOT EXISTS(SELECT 1 FROM memory_links l
                        JOIN memory_revisions r ON r.memory_id=l.source_id
                        WHERE l.derived_id=? AND r.id=a.target_revision))
                LIMIT 1""",
                    (head["id"], row["id"]),
                ).fetchone()
            ):
                return None
            snapshot.append((row["id"], head["id"], row["scope"]))
        if not accessible(self.conn, self.owner, self.scope, identifier):
            return None
        self.checked[key] = tuple(snapshot)
        return self.checked[key]

    def presentation(self, row):
        """Expose current evidence times without upgrading a legacy processing time."""
        result = {
            key: row[key]
            for key in (
                "id",
                "kind",
                "key",
                "content",
                "confidence",
                "epistemic",
                "occurred_at",
                "source_event",
            )
        }
        head = self.head(row["id"]) if self.versioned else None
        result["revision_id"] = head["id"] if head else None
        result["source_kind"] = head["source_kind"] if head else "unconfirmed"
        for key in (
            "event_time_start",
            "event_time_end",
            "event_time_precision",
            "event_time_basis",
            "asserted_at",
            "received_at",
            "recorded_at",
            "valid_from",
            "valid_to",
        ):
            result[key] = head[key] if head else None
        return result

    def visible(self, identifier):
        row = self.memory(identifier)
        return bool(
            row is not None
            and row["epistemic"] in {"reported", "observed"}
            and self.snapshot(identifier)
            and (not self.versioned or temporal_state(self.head(identifier)) == "active")
        )

    def dialogue(self, event_id, include_speech):
        if not live_event(self.conn, event_id, self.owner, self.scope):
            return None
        row = self.conn.execute(
            "SELECT event_id,prompt,response FROM dialogue WHERE event_id=? AND owner=? AND scope=?",
            (event_id, self.owner, self.scope),
        ).fetchone()
        if row is None:
            return None
        from .history_validation import HistoryValidator

        if include_speech not in self.history_validators:
            self.history_validators[include_speech] = HistoryValidator(self, include_speech)
        receipt = self.history_validators[include_speech].validate(event_id)
        if receipt is None:
            return None
        speech = []
        source_state = []
        # Validate retained source records of this turn, not just direct speech.
        # Unknown old receipts are filtered, never guessed or deleted.
        for source in self.conn.execute(
            "SELECT id,kind,key FROM memories WHERE owner=? AND source_event=?",
            (self.owner, event_id),
        ).fetchall():
            if source["kind"] == "context" and source["key"].startswith("vision:"):
                return None
            if source["kind"] == "context" and source["key"].startswith("speech:"):
                if not include_speech or not self.snapshot(source["id"], media=True):
                    return None
                speech.append(source["id"])
            elif not self.snapshot(source["id"]):
                return None
            source_state.append(self.snapshot(source["id"], media=True))
        return dict(row), speech, tuple(sorted(source_state)), receipt


def policy(settings):
    # A change to the settings that govern this prompt invalidates a prepared
    # snapshot. No credentials or private content are persisted by these checks.
    return settings.model_dump(mode="json") if settings is not None else None
