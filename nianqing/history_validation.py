"""Bounded, read-only admission of retained replies using Schema 9 receipts.

This filters a model input; it never deletes history or repairs missing evidence.
Every new transaction gets a fresh view and rebinds the exact dependency graph.
"""

import hashlib
import json
from time import monotonic

from .dialogue_reads import COVERAGE
from .memory_episode_links import _usable
from .memory_support import live_event

MAX_NODES = 64
MAX_DEPTH = 16
MAX_READS = 1024
MAX_SECONDS = 0.25
MAX_SCAN = 128
RESOLVABLE = {COVERAGE, "upstream_validity_not_revalidated", "upstream_unknown_or_partial"}


class RejectedHistory(Exception):
    pass


def digest(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


class HistoryValidator:
    def __init__(self, view, include_speech=False):
        self.view = view
        self.conn, self.owner, self.scope = view.conn, view.owner, view.scope
        self.include_speech = include_speech
        self.started = monotonic()
        self.nodes, self.reads = 0, 0
        self.cache = {}
        self.heights = {}
        self.active = set()

    def budget(self, *, reads=0):
        self.reads += reads
        if (
            self.nodes > MAX_NODES
            or self.reads > MAX_READS
            # A zero budget is exhausted even when a coarse clock has not
            # advanced. Reaching the deadline must not grant an extra tick.
            or monotonic() - self.started >= MAX_SECONDS
        ):
            raise RejectedHistory

    def validate(self, event_id):
        try:
            if self.conn.execute("PRAGMA user_version").fetchone()[0] < 9:
                return None
            return self._visit(event_id, 0)
        except (RejectedHistory, ValueError, TypeError, KeyError):
            # A depth-limited failure belongs to that traversal, not to every
            # later shallower root. Preserve completed proofs and all consumed
            # budgets, but never retain unfinished/cycle markers after unwind.
            self.active.clear()
            for identifier, result in tuple(self.cache.items()):
                if result is None:
                    del self.cache[identifier]
            return None

    def _memory(self, entry, historical=()):
        self.budget(reads=1)
        mid, revision = entry["memory_id"], entry["revision_id"]
        row, head = self.view.memory(mid), self.view.head(mid)
        binding = self.view.snapshot(mid, media=self.include_speech)
        past = (
            entry["role"] == "event_evidence"
            and (mid, revision, entry["source_event"]) in historical
        )
        evidence = self.view.revision(revision) if past else head
        if (
            row is None
            or head is None
            or not binding
            or evidence is None
            or evidence["id"] != revision
            or evidence["source_event"] != entry["source_event"]
            or (
                past
                and (
                    evidence["status"] not in {"superseded", "corrected"}
                    or not self.view.allowed(row, evidence)
                )
            )
            or not live_event(self.conn, entry["source_event"], self.owner, row["origin_scope"])
        ):
            raise RejectedHistory
        if entry["role"] == "direct":
            # Match current-fact recall's epistemic contract. A real quoted
            # interaction such as a thank-you can have source_kind=unconfirmed
            # without being an AI inference or independent fact verification.
            if (
                row["epistemic"] not in {"reported", "observed"}
                or head["source_kind"] == "ai_inference"
            ):
                raise RejectedHistory
            if head["writer"] in {
                "memory.claim_confirmation",
                "memory.evidence_reassessment",
            } and not _usable(self.view, row, head):
                raise RejectedHistory
        from .memory_recall import read_time_valid

        if not read_time_valid(row, evidence, entry["role"]):
            raise RejectedHistory
        # Keep the exact graph state, not merely the source's display name.
        links = self.conn.execute(
            "SELECT * FROM memory_associations WHERE source_revision=? OR target_revision=? "
            "OR evidence_revision=? ORDER BY id LIMIT 129",
            (revision, revision, revision),
        ).fetchall()
        if len(links) > 128:
            raise RejectedHistory
        self.budget(reads=len(links))
        if entry["role"] == "hard_dependency" and row["key"].startswith("claim:"):
            if not any(
                r["status"] == "active"
                and r["source_revision"] == revision
                and r["evidence_revision"] == revision
                and r["relation_type"] == "supports"
                for r in links
            ):
                raise RejectedHistory
        return (
            [binding, dict(head), dict(evidence), [dict(r) for r in links]]
            if past
            else [binding, dict(head), [dict(r) for r in links]]
        )

    def _visit(self, event_id, depth):
        self.budget()
        if depth > MAX_DEPTH or event_id in self.active:
            raise RejectedHistory
        if event_id in self.cache:
            result = self.cache[event_id]
            if result is None or depth + self.heights[event_id] > MAX_DEPTH:
                raise RejectedHistory
            return result
        self.nodes += 1
        self.budget()
        self.cache[event_id] = None
        if not live_event(self.conn, event_id, self.owner, self.scope):
            raise RejectedHistory
        receipt = self.conn.execute(
            "SELECT * FROM dialogue_read_receipts WHERE event_id=? AND owner=? AND scope=?",
            (event_id, self.owner, self.scope),
        ).fetchone()
        if receipt is None or receipt["status"] not in {"recorded", "partial"}:
            raise RejectedHistory
        coverage = json.loads(receipt["coverage"])
        if not isinstance(coverage, list) or len(coverage) > 16:
            raise RejectedHistory
        flags, auxiliary, context_manifest = set(), None, None
        for value in coverage:
            if isinstance(value, str):
                flags.add(value)
            elif isinstance(value, dict) and set(value) == {"auxiliary_v1"} and auxiliary is None:
                auxiliary = value["auxiliary_v1"]
                if not isinstance(auxiliary, dict):
                    raise RejectedHistory
            elif (
                isinstance(value, dict)
                and set(value) == {"context_v1"}
                and context_manifest is None
            ):
                context_manifest = value["context_v1"]
                if not isinstance(context_manifest, dict):
                    raise RejectedHistory
            else:
                raise RejectedHistory
        if COVERAGE not in flags or not flags.issubset(RESOLVABLE):
            raise RejectedHistory
        if receipt["status"] == "partial" and flags == {COVERAGE}:
            raise RejectedHistory  # An unexplained gap is not proof of safety.
        if auxiliary is not None:
            from .dialogue_auxiliary import validate

            if not validate(self.conn, self.owner, self.scope, self.view.settings, auxiliary):
                raise RejectedHistory
        memories = self.conn.execute(
            "SELECT * FROM dialogue_memory_reads WHERE event_id=? "
            "ORDER BY memory_id,revision_id,role,via_event LIMIT ?",
            (event_id, MAX_READS + 1),
        ).fetchall()
        histories = self.conn.execute(
            "SELECT * FROM dialogue_history_reads WHERE event_id=? ORDER BY history_event_id LIMIT ?",
            (event_id, MAX_NODES + 1),
        ).fetchall()
        self.budget(reads=len(histories))
        if len(memories) > MAX_READS or len(histories) > MAX_NODES:
            raise RejectedHistory
        if context_manifest is not None:
            from .memory_context import validate_manifest

            if not validate_manifest(
                self.conn,
                context_manifest,
                [
                    (r["memory_id"], r["revision_id"], r["source_event"], r["role"], r["via_event"])
                    for r in memories
                ],
            ):
                raise RejectedHistory
        if flags - {COVERAGE} and not histories:
            raise RejectedHistory
        self.active.add(event_id)
        upstream = {}
        for history in histories:
            if history["status"] not in {"recorded", "partial"}:
                raise RejectedHistory
            upstream[history["history_event_id"]] = self._visit(
                history["history_event_id"], depth + 1
            )
        historical = (
            {(r[0], r[1], r[2]) for r in context_manifest["historical"]}
            if context_manifest
            else set()
        )
        bindings = []
        for entry in memories:
            if entry["role"] == "inherited" and entry["via_event"] not in upstream:
                raise RejectedHistory
            if entry["role"] != "inherited" and entry["via_event"]:
                raise RejectedHistory
            bindings.append(self._memory(entry, historical))
        # Also preserve the existing checks of this turn's canonical source
        # records, including source-only turns reached through a pruned parent.
        sources = self.conn.execute(
            "SELECT id,kind,key FROM memories WHERE owner=? AND source_event=? LIMIT ?",
            (self.owner, event_id, MAX_READS + 1),
        ).fetchall()
        self.budget(reads=len(sources))
        source_bindings = []
        # Row order is not evidence. This bounded set has already passed the
        # read budget; canonicalize it without changing source/ACL predicates
        # or relying on a particular SQLite index/scan order.
        for source in sorted(sources, key=lambda source: source["id"]):
            is_media = source["kind"] == "context" and source["key"].startswith(
                ("vision:", "speech:")
            )
            if is_media and (not self.include_speech or not source["key"].startswith("speech:")):
                raise RejectedHistory
            binding = self.view.snapshot(source["id"], media=self.include_speech)
            if not binding:
                raise RejectedHistory
            source_bindings.append(binding)
        signature = digest(
            [
                dict(receipt),
                [dict(r) for r in memories],
                [dict(r) for r in histories],
                bindings,
                source_bindings,
                upstream,
            ]
        )
        self.budget()  # Last source snapshots and hashing must fit the budget too.
        self.active.remove(event_id)
        self.heights[event_id] = max((1 + self.heights[key] for key in upstream), default=0)
        self.cache[event_id] = signature
        return signature
