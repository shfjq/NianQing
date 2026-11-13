"""Bounded, trusted evidence metadata inspection; never recall or fact inference.

Reuse C2 proof validation. No historical text, media payloads, state replay,
confidence updates, identity grants or backfilling of legacy version links.
"""

import json

from . import media_provenance
from .memory_evidence import WRITER, accessible, trusted_request
from .memory_support import REASSESSMENT_WRITER, live_event, proofs
from .memory_versions import _matches
from .storage import utc_now

MAX_LINKS = 64


def _claim_state(row):
    if row["kind"] != "context" or not row["key"].startswith("claim:"):
        return None
    try:
        payload = json.loads(row["content"])
        return payload.get("state", "pending") if isinstance(payload, dict) else "pending"
    except (TypeError, ValueError):
        return "pending"


class EvidenceView:
    def __init__(self, conn, owner, scope, settings):
        self.conn, self.owner, self.scope, self.settings = conn, owner, scope, settings

    def memory(self, identifier):
        return self.conn.execute("SELECT * FROM memories WHERE id=?", (identifier,)).fetchone()

    def revision(self, identifier):
        return self.conn.execute(
            """SELECT r.*,p.source_kind,p.writer FROM memory_revisions r
            JOIN memory_revision_provenance p ON p.revision_id=r.id WHERE r.id=?""",
            (identifier,),
        ).fetchone()

    def head(self, identifier):
        row = self.conn.execute(
            "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?", (identifier,)
        ).fetchone()
        return self.revision(row[0]) if row and row[0] else None

    def allowed(self, row, revision=None):
        if (
            row is None
            or row["owner"] != self.owner
            or row["origin_scope"] != self.scope
            or row["scope"] not in (self.scope, "@shared")
        ):
            return False
        # Hard dependencies intersect permissions. A semantic association alone
        # neither grants access nor expands the private scene.
        sources = self.conn.execute(
            """WITH RECURSIVE sources(id) AS (SELECT ? UNION
            SELECT l.source_id FROM memory_links l JOIN sources s ON l.derived_id=s.id LIMIT 129)
            SELECT m.* FROM sources s LEFT JOIN memories m ON m.id=s.id""",
            (row["id"],),
        ).fetchall()
        if len(sources) > 128 or any(
            r["id"] is None
            or r["owner"] != self.owner
            or r["origin_scope"] != self.scope
            or r["scope"] not in (self.scope, "@shared")
            or not live_event(self.conn, r["source_event"], self.owner, self.scope)
            for r in sources
        ):
            return False
        for source in sources:
            is_media = source["kind"] == "context" and source["key"].startswith(
                ("vision:", "speech:")
            )
            if is_media and (
                self.settings is None
                or not media_provenance.source_access(
                    self.conn, source["id"], self.owner, self.scope, settings=self.settings
                )
            ):
                return False
        if revision is None:
            revision = self.head(row["id"])
        if (
            revision is None
            or revision["memory_id"] != row["id"]
            or revision["owner_snapshot"] != self.owner
            or revision["origin_scope_snapshot"] != self.scope
            or revision["scope_at_capture"] not in (self.scope, "@shared")
            or not live_event(self.conn, revision["source_event"], self.owner, self.scope)
        ):
            return False
        media = row["kind"] == "context" and row["key"].startswith(("vision:", "speech:"))
        return not media or (
            self.settings is not None
            and media_provenance.revision_access(
                self.conn, revision, self.owner, self.scope, settings=self.settings
            )
        )

    def state(self, row, revision):
        claim = _claim_state(row)
        if revision["status"] == "corrected":
            return "corrected"
        if revision["status"] in {"retracted", "legacy_invalidated"} or claim == "revoked":
            return "withdrawn"
        head = self.head(row["id"])
        if not head or head["id"] != revision["id"] or revision["status"] != "current":
            return "historical"
        if not _matches(revision, row):
            return "insufficient"
        if claim == "pending" or revision["epistemic"] == "inferred":
            return "pending"
        if revision["source_kind"] not in {"user_direct", "system_observation"}:
            return "insufficient"
        return "valid"

    @staticmethod
    def entry(revision, bound, *, relation, role, status, supported, association="active"):
        return {
            "memory_id": revision["memory_id"],
            "revision_id": revision["id"],
            "bound_revision_id": bound,
            "revision_no": revision["revision_no"],
            "source_event": revision["source_event"],
            "source_kind": revision["source_kind"],
            "epistemic": revision["epistemic"],
            "confidence": revision["confidence"],
            "revision_status": revision["status"],
            "association_status": association,
            "relation": relation,
            "role": role,
            "status": status,
            "supports_current": supported,
            "independent": False,
            **{
                key: revision[key]
                for key in (
                    "event_time_start",
                    "event_time_end",
                    "asserted_at",
                    "recorded_at",
                    "valid_from",
                    "valid_to",
                    "revised_at",
                )
            },
        }

    def sources(self, root, head):
        c2 = head["writer"] in {WRITER, REASSESSMENT_WRITER}
        valid = {p["revision_id"]: p for p in proofs(self.conn, head, access_scope=self.scope)}
        rows = self.conn.execute(
            """SELECT a.*,s.memory_id AS sm,t.memory_id AS tm FROM memory_associations a
            JOIN memory_revisions s ON s.id=a.source_revision
            JOIN memory_revisions t ON t.id=a.target_revision
            WHERE (t.memory_id=? AND a.relation_type='supports')
               OR (s.id=? AND a.relation_type='derived_from')
            ORDER BY (a.target_revision=? OR a.source_revision=?) DESC,
              a.status='active' DESC,a.id LIMIT 65""",
            (root["id"], head["id"], head["id"], head["id"]),
        ).fetchall()
        found = {}
        for link in rows[:MAX_LINKS]:
            support = link["relation_type"] == "supports"
            identifier = link["source_revision"] if support else link["target_revision"]
            bound = link["target_revision"] if support else link["source_revision"]
            revision = self.revision(identifier)
            row = self.memory(revision["memory_id"]) if revision else None
            if not revision or not self.allowed(row, revision):
                continue
            state = self.state(row, revision)
            role = "dependency"
            supported = False
            if c2 or support:
                proof = valid.get(identifier) if bound == head["id"] else None
                if proof and link["status"] == "active" and link["evidence_revision"] == identifier:
                    state, role, supported = "valid", proof["role"], True
                elif state == "valid":
                    state = "historical" if bound != head["id"] else "insufficient"
            elif head["writer"] == "memory.summarize":
                supported = (
                    not support
                    and link["evidence_revision"] == identifier
                    and link["status"] == "active"
                    and state == "valid"
                    and accessible(self.conn, self.owner, self.scope, row["id"])
                )
                if not supported and state == "valid":
                    state = "insufficient"
            else:
                state = "insufficient" if state == "valid" else state
            if link["status"] == "withdrawn":
                state, supported = state if state == "corrected" else "withdrawn", False
            entry = self.entry(
                revision,
                bound,
                relation=link["relation_type"],
                role=role,
                status=state,
                supported=supported,
                association=link["status"],
            )
            key = identifier, bound
            if key not in found or (supported and not found[key]["supports_current"]):
                found[key] = entry
        # New summary versions must not silently borrow today's head for old
        # memory-ID-only dependencies. No query backfills missing associations.
        if root["kind"] == "summary":
            linked = {e["memory_id"] for e in found.values()}
            for dependency in self.conn.execute(
                "SELECT source_id FROM memory_links WHERE derived_id=? LIMIT 65", (root["id"],)
            ):
                if dependency[0] in linked:
                    continue
                row, revision = self.memory(dependency[0]), self.head(dependency[0])
                if not revision or not self.allowed(row, revision):
                    continue
                entry = self.entry(
                    revision,
                    None,
                    relation="hard_dependency",
                    role="dependency",
                    status="legacy_unbound",
                    supported=False,
                )
                found[(revision["id"], None)] = entry
        elif not c2:
            state = self.state(root, head)
            found[(head["id"], head["id"])] = self.entry(
                head,
                head["id"],
                relation="origin",
                role="origin",
                status=state,
                supported=state == "valid",
            )
        result = list(found.values())
        events = set()
        # Prefer validated primary support when the same event was referenced
        # more than once; existing C2 proofs remain the authority on independence.
        result.sort(
            key=lambda e: (not e["supports_current"], e["role"] != "primary", e["revision_id"])
        )
        for entry in result:
            if entry["supports_current"]:
                entry["independent"] = entry["source_event"] not in events
                events.add(entry["source_event"])
            elif entry["source_event"] in events and entry["status"] == "insufficient":
                entry["status"] = "duplicate"
        return result, len(events), len(rows) > MAX_LINKS

    def derived(self, root, head):
        rows = self.conn.execute(
            """SELECT a.*,s.memory_id AS sm,t.memory_id AS tm FROM memory_associations a
            JOIN memory_revisions s ON s.id=a.source_revision
            JOIN memory_revisions t ON t.id=a.target_revision
            WHERE (s.memory_id=? AND a.relation_type='supports')
               OR (t.memory_id=? AND a.relation_type='derived_from')
            ORDER BY a.status='active' DESC,a.id LIMIT 65""",
            (root["id"], root["id"]),
        ).fetchall()
        found = {}
        for link in rows[:MAX_LINKS]:
            support = link["relation_type"] == "supports"
            source = self.revision(link["source_revision"] if support else link["target_revision"])
            target = self.revision(link["target_revision"] if support else link["source_revision"])
            if source is None or target is None:
                continue
            row = self.memory(target["memory_id"])
            current = self.head(target["memory_id"])
            if not current or not self.allowed(row, target) or not self.allowed(root, source):
                continue
            stale = (
                source["id"] != head["id"]
                or source["status"] != "current"
                or link["status"] != "active"
            )
            historical = current["id"] != target["id"]
            if support or current["writer"] in {WRITER, REASSESSMENT_WRITER}:
                usable = any(
                    proof["revision_id"] == source["id"]
                    for proof in proofs(self.conn, current, access_scope=self.scope)
                )
            else:
                usable = self.state(root, source) == "valid" and accessible(
                    self.conn, self.owner, self.scope, root["id"]
                )
            stale = stale or not usable or link["evidence_revision"] != source["id"]
            stale = stale or current["status"] != "current" or not _matches(current, row)
            found[(target["id"], source["id"])] = {
                "memory_id": target["memory_id"],
                "current_revision_id": current["id"],
                "bound_revision_id": target["id"],
                "source_revision_id": source["id"],
                "status": "historical" if historical else "stale" if stale else "valid",
                "affected_current": not historical and stale,
            }
        linked = {e["memory_id"] for e in found.values()}
        for dependency in self.conn.execute(
            "SELECT derived_id FROM memory_links WHERE source_id=? LIMIT 65", (root["id"],)
        ):
            if dependency[0] in linked:
                continue
            row, current = self.memory(dependency[0]), self.head(dependency[0])
            if current and self.allowed(row, current):
                found[(current["id"], None)] = {
                    "memory_id": row["id"],
                    "current_revision_id": current["id"],
                    "bound_revision_id": None,
                    "source_revision_id": None,
                    "status": "legacy_unbound",
                    "affected_current": False,
                }
        return list(found.values()), len(rows) > MAX_LINKS


def read_evidence(conn, owner, scope, memory_id, *, request_event, run_id, settings=None, limit=20):
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("Evidence query limit must be between 1 and 20")
    unavailable = {
        "status": "unavailable",
        "sources": [],
        "derived": [],
        "independent_sources": 0,
        "truncated": False,
    }
    if not trusted_request(conn, owner, scope, request_event, run_id):
        return unavailable
    view = EvidenceView(conn, owner, scope, settings)
    root, head = view.memory(memory_id), view.head(memory_id)
    if not view.allowed(root, head) or head["status"] != "current" or not _matches(head, root):
        return unavailable
    sources, independent, truncated = view.sources(root, head)
    derived, more = view.derived(root, head)
    conn.execute(
        """INSERT INTO audit(at,category,event_id,outcome)
        SELECT ?,'memory_evidence_query',?,'evidence_inspected' WHERE NOT EXISTS
        (SELECT 1 FROM audit WHERE category='memory_evidence_query' AND event_id=?)""",
        (utc_now(), request_event, request_event),
    )
    return {
        "status": "available",
        "memory_id": memory_id,
        "current_revision_id": head["id"],
        "epistemic": root["epistemic"],
        "sources": sources[:limit],
        "derived": derived[:limit],
        "independent_sources": independent,
        "truncated": truncated or more or len(sources) > limit or len(derived) > limit,
    }
