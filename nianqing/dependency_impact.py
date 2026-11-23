"""Bounded, metadata-only impact plans for the online authoritative database.

No semantic association is a hard dependency. A source turn is redacted as a
whole when its body cannot be separated, but other facts from that source turn
are not guessed to be derivatives. Unknown read receipts remain a reported gap;
unverified writers on a known consumed-input turn refuse the mutation.
The caller owns one writer transaction around plan, journal, apply and cleanup.
"""

import json
import time
from dataclasses import dataclass, field

from .dialogue_reads import COVERAGE

MAX_MEMORIES = 1024
MAX_RECEIPTS = 4096
MAX_ROWS = 16384
MAX_BYTES = 4 * 1024 * 1024
MAX_SECONDS = 1.0
INVALIDATED = "dependency_invalidated"
ERASED = "privacy_erased"

# These are audited input contracts, not name prefixes or source_kind guesses.
# Only the speech history marker consumes the generated reply. The other
# writers use user statements, media observations, actual execution metadata or
# explicitly linked inputs; sharing the reply's event is not a dependency.
REPLY_WRITERS = frozenset({"speech.persist_history"})
INPUT_WRITERS = frozenset(
    {
        "memory.commit_turn",
        "memory.correct",
        "memory.pending_claim",
        "memory.claim_confirmation",
        "memory.claim_lifecycle",
        "memory.evidence_reassessment",
        "memory.summarize",
        "memory.observe_interaction",
        "memory.episode_identity",
        "memory.episode_step",
        "memory.episode_link",
        "activity.observe_chat",
        "activity.complete",
        "qq.observe_experience",
        "qq.receipt",
        "vision.persist",
        "speech.persist",
        "voice_choice.observe_inbound",
    }
)


class ImpactUnavailable(RuntimeError):
    """The complete known closure cannot be established within safe limits."""


@dataclass(frozen=True)
class Impact:
    owner: str
    allowed_scope: str | None
    root_memory_ids: tuple[str, ...]
    derived_memory_ids: tuple[str, ...]
    memory_ids: tuple[str, ...]
    revision_ids: tuple[str, ...]
    event_ids: tuple[str, ...]
    derived_activity_events: tuple[str, ...]
    unknown_receipts: int
    missing_receipts: int
    scanned_receipts: int
    scanned_rows: int
    _connection: int = field(repr=False)

    @property
    def dialogue_event_ids(self):
        return self.event_ids


class _Budget:
    def __init__(self):
        self.started = time.monotonic()
        self.rows = 0
        self.bytes = 0

    def check(self, *, rows=0, size=0):
        self.rows += rows
        self.bytes += size
        if (
            self.rows > MAX_ROWS
            or self.bytes > MAX_BYTES
            or time.monotonic() - self.started > MAX_SECONDS
        ):
            raise ImpactUnavailable("Online dependency impact budget exceeded")

    def fetch(self, conn, sql, params=()):
        self.check()
        rows = []
        for row in conn.execute(sql + " LIMIT ?", (*params, MAX_ROWS + 1)):
            self.check(
                rows=1,
                size=sum(len(value.encode()) for value in row if isinstance(value, str)),
            )
            rows.append(row)
        return rows


def _capsule(value, owner, scope):
    """Return only declared IDs, never hashes, body or guessed dependencies."""
    memories, revisions, events = set(), set(), set()
    if not isinstance(value, dict) or value.get("format") != 1:
        return memories, revisions, events, False
    if (value.get("owner"), value.get("scope")) != (owner, scope):
        return memories, revisions, events, False
    try:

        def identifier(value, target):
            if not isinstance(value, str) or not value:
                raise ValueError
            target.add(value)

        for entry in value["memories"]:
            identifier(entry["memory_id"], memories)
            identifier(entry["revision_id"], revisions)
            identifier(entry["source_event"], events)
            for mid, rid, _scope in entry["snapshot"]:
                identifier(mid, memories)
                identifier(rid, revisions)
        for entry in value["persona"]["changes"]:
            for mid in entry["refs"]:
                identifier(mid, memories)
        for entry in value["social"]:
            identifier(entry["event_id"], events)
            if entry["memory_id"] is not None:
                identifier(entry["memory_id"], memories)
        for entry in value["goals"]:
            identifier(entry["source_event"], events)
            for mid in entry["refs"]:
                identifier(mid, memories)
        consent = value.get("consent")
        if consent is not None:
            from .consent_sources import refs

            mids, rids, eids, complete = refs(consent)
            memories.update(mids)
            revisions.update(rids)
            events.update(eids)
            if not complete:
                return memories, revisions, events, False
        return memories, revisions, events, True
    except (KeyError, TypeError, ValueError):
        # Retain any accurately parsed refs but never declare full coverage.
        return memories, revisions, events, False


def plan(
    conn, owner, ids, *, allowed_scope=None, protected_memory_ids=(), invalidated_revision_ids=()
):
    """Discover the complete *known* owner-local closure before any write.

    allowed_scope is the original scope preserved during sharing revocation.
    Root metadata is still returned, but histories and newly found derivatives
    in that scope are excluded. Missing/legacy/partial coverage is counted, not
    guessed. Exceeding any bound refuses the mutation instead of truncating it.
    Trusted evidence reassessment may protect a newer independently sourced
    current slot while invalidating its exact older supporting revisions.
    Protection never excuses a separately proven contaminated write.
    """
    if not conn.in_transaction:
        raise ImpactUnavailable("Dependency planning requires a caller transaction")
    budget = _Budget()
    roots = set(ids)
    protected = set(protected_memory_ids)
    invalidated = set(invalidated_revision_ids)
    if (
        not isinstance(owner, str)
        or not owner
        or any(not isinstance(i, str) for i in roots | protected | invalidated)
    ):
        raise ImpactUnavailable("Invalid dependency identity")
    if len(roots | protected) + len(invalidated) > MAX_MEMORIES:
        raise ImpactUnavailable("Online dependency memory budget exceeded")
    for mid in sorted(protected):
        row = conn.execute("SELECT owner FROM memories WHERE id=?", (mid,)).fetchone()
        budget.check(rows=1)
        if not row or row["owner"] != owner:
            raise ImpactUnavailable("Invalid protected cognition identity")
    roots -= protected
    existing = set()
    for mid in sorted(roots):
        row = conn.execute("SELECT owner FROM memories WHERE id=?", (mid,)).fetchone()
        if row:
            if row["owner"] != owner:
                raise ImpactUnavailable("Cross-owner dependency root")
            existing.add(mid)
        budget.check(rows=1)
    roots = existing
    metadata, scopes, caps, unknown = {}, {}, {}, set()
    receipts = budget.fetch(
        conn,
        "SELECT event_id,scope,status,coverage FROM dialogue_read_receipts WHERE owner=?",
        (owner,),
    )
    if len(receipts) > MAX_RECEIPTS:
        raise ImpactUnavailable("Online dependency receipt budget exceeded")
    for row in receipts:
        budget.check()
        identity = conn.execute(
            "SELECT actor,scope FROM events WHERE id=?", (row["event_id"],)
        ).fetchone()
        budget.check(rows=1)
        if not identity or (identity["actor"], identity["scope"]) != (owner, row["scope"]):
            raise ImpactUnavailable("Dialogue receipt identity mismatch")
        if allowed_scope is not None and row["scope"] == allowed_scope:
            continue
        event_id = row["event_id"]
        scopes[event_id] = row["scope"]
        refs = (set(), set(), set())
        complete = row["status"] == "recorded"
        try:
            coverage = json.loads(row["coverage"])
            if not isinstance(coverage, list):
                raise ValueError
            complete = complete and COVERAGE in coverage
            for value in coverage:
                if value == COVERAGE:
                    continue
                if isinstance(value, dict) and set(value) == {"auxiliary_v1"}:
                    parsed = _capsule(value["auxiliary_v1"], owner, row["scope"])
                    for destination, source in zip(refs, parsed[:3], strict=True):
                        destination.update(source)
                    complete = complete and parsed[3]
                elif isinstance(value, dict) and set(value) == {"context_v1"}:
                    from .memory_context import stored_manifest_valid

                    complete = complete and stored_manifest_valid(
                        conn, event_id, value["context_v1"]
                    )
                else:
                    complete = False
        except (TypeError, ValueError):
            complete = False
        if not complete:
            unknown.add(event_id)
        caps[event_id] = refs

    missing_rows = budget.fetch(
        conn,
        "SELECT d.event_id,d.scope FROM dialogue d LEFT JOIN dialogue_read_receipts r "
        "ON r.event_id=d.event_id WHERE d.owner=? AND r.event_id IS NULL",
        (owner,),
    )
    missing_dialogue = {
        row["event_id"]
        for row in missing_rows
        if allowed_scope is None or row["scope"] != allowed_scope
    }

    reads = budget.fetch(
        conn,
        "SELECT m.event_id,m.memory_id,m.revision_id,m.source_event "
        "FROM dialogue_memory_reads m JOIN dialogue_read_receipts d ON d.event_id=m.event_id "
        "WHERE d.owner=?",
        (owner,),
    )
    reverse = {}
    for row in budget.fetch(
        conn,
        "SELECT h.event_id,h.history_event_id FROM dialogue_history_reads h "
        "JOIN dialogue_read_receipts d ON d.event_id=h.event_id WHERE d.owner=?",
        (owner,),
    ):
        if row["event_id"] in scopes:
            reverse.setdefault(row["history_event_id"], set()).add(row["event_id"])

    from .queued_reads import MAX_QUEUE_SCAN
    from .queued_reads import refs as queued_refs

    activity_rows = budget.fetch(
        conn,
        "SELECT scope,source_event,payload FROM activities "
        "WHERE owner=? AND status='completed' AND source_event IS NOT NULL",
        (owner,),
    )
    if len(activity_rows) > MAX_QUEUE_SCAN:
        raise ImpactUnavailable("Online dependency activity budget exceeded")
    queue_outputs = []
    for row in activity_rows:
        if allowed_scope is not None and row["scope"] == allowed_scope:
            continue
        refs = queued_refs(row["payload"])
        if not refs["known"]:
            # Queue cleanup reports unknown terminal coverage separately; no
            # exact outputs can be attributed to an unrecorded planner input.
            continue
        if (refs["owner"], refs["scope"]) != (owner, row["scope"]):
            raise ImpactUnavailable("Activity receipt identity mismatch")
        queue_outputs.append((row["source_event"], row["scope"], refs, "activity.complete"))
    from .activity_sources import CATEGORY as EXECUTION
    from .activity_sources import matches, parse

    accepted = budget.fetch(
        conn,
        "SELECT a.event_id,a.outcome,e.scope AS event_scope FROM audit a "
        "JOIN events e ON e.id=a.event_id WHERE a.category=? AND e.actor=?",
        (EXECUTION, owner),
    )
    if len(accepted) > MAX_QUEUE_SCAN:
        raise ImpactUnavailable("Activity origin budget exceeded")
    seen_accepted = set()
    for row in accepted:
        if allowed_scope is not None and row["event_scope"] == allowed_scope:
            continue
        try:
            origin = parse(row)
            if (
                row["event_id"] in seen_accepted
                or (origin["owner"], origin["scope"]) != (owner, row["event_scope"])
                or not matches(conn, origin)
            ):
                raise ValueError
            seen_accepted.add(row["event_id"])
            source = conn.execute(
                "SELECT payload FROM activities WHERE id=?", (origin["activity_id"],)
            ).fetchone()
            refs = queued_refs(source[0])
            if not refs["known"] or (refs["owner"], refs["scope"]) != (owner, row["event_scope"]):
                raise ValueError
        except (ValueError, TypeError, KeyError):
            raise ImpactUnavailable("Accepted activity origin cannot be verified") from None
        queue_outputs.append((row["event_id"], row["event_scope"], refs, "activity.accepted"))
    qq_rows = budget.fetch(
        conn,
        "SELECT id,scope,payload FROM qq_operations "
        "WHERE actor=? AND status IN ('sent','verified','accepted')",
        (owner,),
    )
    if len(qq_rows) > MAX_QUEUE_SCAN:
        raise ImpactUnavailable("Online dependency QQ receipt budget exceeded")
    for row in qq_rows:
        if allowed_scope is not None and row["scope"] == allowed_scope:
            continue
        refs = queued_refs(row["payload"])
        if not refs["known"]:
            continue
        if (refs["owner"], refs["scope"]) != (owner, row["scope"]):
            raise ImpactUnavailable("QQ receipt identity mismatch")
        queue_outputs.append(("qq-operation:" + row["id"], row["scope"], refs, "qq.receipt"))

    memories, revisions, events, contaminated = set(roots), set(invalidated), set(), set()
    derived_activity_events = set()
    derived_output_writers = {}
    processed_memories, processed_events = set(), set()

    def event(identifier):
        row = conn.execute("SELECT actor,scope FROM events WHERE id=?", (identifier,)).fetchone()
        budget.check(rows=1)
        if (
            row
            and row["actor"] == owner
            and (allowed_scope is None or row["scope"] != allowed_scope)
        ):
            events.add(identifier)

    for revision_id in sorted(invalidated):
        revision = conn.execute(
            "SELECT owner_snapshot,source_event FROM memory_revisions WHERE id=?", (revision_id,)
        ).fetchone()
        budget.check(rows=1)
        if not revision or revision["owner_snapshot"] != owner:
            raise ImpactUnavailable("Invalid withdrawn evidence version identity")
        event(revision["source_event"])

    while True:
        before = (len(memories), len(events), len(contaminated), len(derived_output_writers))
        for mid in sorted(memories - processed_memories):
            processed_memories.add(mid)
            row = conn.execute("SELECT source_event FROM memories WHERE id=?", (mid,)).fetchone()
            budget.check(rows=1)
            if row:
                event(row["source_event"])
            for revision in budget.fetch(
                conn,
                "SELECT id,source_event FROM memory_revisions WHERE memory_id=? AND owner_snapshot=?",
                (mid, owner),
            ):
                revisions.add(revision["id"])
                event(revision["source_event"])
            for child in budget.fetch(
                conn,
                "SELECT m.id,m.scope,m.owner FROM memory_links l JOIN memories m ON m.id=l.derived_id "
                "WHERE l.source_id=?",
                (mid,),
            ):
                if child["owner"] != owner:
                    raise ImpactUnavailable("Cross-owner hard dependency")
                if child["id"] not in protected and (
                    allowed_scope is None or child["scope"] != allowed_scope
                ):
                    memories.add(child["id"])
        for row in reads:
            if row["event_id"] in scopes and (
                row["memory_id"] in memories or row["revision_id"] in revisions
            ):
                event(row["event_id"])
                contaminated.add(row["event_id"])
        for eid, (mids, rids, source_events) in caps.items():
            if mids & memories or rids & revisions or source_events & events:
                event(eid)
                contaminated.add(eid)
        for eid in sorted(events - processed_events):
            processed_events.add(eid)
            for dependent in reverse.get(eid, ()):
                event(dependent)
                contaminated.add(dependent)
        for eid, scope, refs, writer in queue_outputs:
            if (
                eid in derived_output_writers
                or (writer == "activity.accepted" and eid in derived_activity_events)
                or not (
                    refs["memory_ids"] & memories
                    or refs["revision_ids"] & revisions
                    or (refs["event_ids"] | refs["history_ids"]) & events
                )
            ):
                continue
            identity = conn.execute(
                "SELECT actor,scope,status FROM events WHERE id=?", (eid,)
            ).fetchone()
            budget.check(rows=1)
            if not identity and writer == "qq.receipt":
                # A transport can finish just before its guarded receipt write
                # is refused. Without an event there is no persisted output.
                continue
            if not identity or (identity["actor"], identity["scope"], identity["status"]) != (
                owner,
                scope,
                "generated",
            ):
                raise ImpactUnavailable("Queued output event identity mismatch")
            if writer == "activity.accepted":
                # A real accepted execution may have committed partial control
                # effects before failing. Do not call it a completed experience.
                derived_activity_events.add(eid)
                event(eid)
                continue
            if writer == "activity.complete":
                verified = conn.execute(
                    "SELECT 1 FROM audit WHERE event_id=? AND category='activity_result' "
                    "AND outcome='internal_activity_verified' LIMIT 1",
                    (eid,),
                ).fetchone()
                budget.check(rows=1)
                if not verified:
                    # enqueue.source_event may still be the user's original
                    # source; only the completion writer can certify its event.
                    raise ImpactUnavailable("Unverified activity output event")
                derived_activity_events.add(eid)
            event(eid)
            derived_output_writers[eid] = writer
        # A reply receipt attests to assistant inputs, not to dependencies of
        # every user statement or media observation committed in that turn.
        for eid in sorted(contaminated | set(derived_output_writers)):
            output_key = (eid, derived_output_writers.get(eid))
            if output_key in metadata:
                continue
            metadata[output_key] = True
            for child in budget.fetch(
                conn,
                "SELECT m.id,m.scope,p.writer FROM memories m "
                "LEFT JOIN memory_v2_meta v ON v.memory_id=m.id AND v.capture_state='versioned' "
                "LEFT JOIN memory_revisions r ON r.id=v.current_revision_id AND r.memory_id=m.id "
                "AND r.status='current' AND r.owner_snapshot=m.owner "
                "AND r.origin_scope_snapshot=m.origin_scope AND r.source_event=m.source_event "
                "AND r.content=m.content AND r.evidence=m.evidence "
                "AND r.epistemic=m.epistemic AND r.confidence=m.confidence "
                "LEFT JOIN memory_revision_provenance p ON p.revision_id=r.id "
                "WHERE m.source_event=? AND m.owner=?",
                (eid, owner),
            ):
                if allowed_scope is None or child["scope"] != allowed_scope:
                    if child["id"] in memories:
                        continue
                    derived = (eid in contaminated and child["writer"] in REPLY_WRITERS) or (
                        eid in derived_output_writers
                        and child["writer"] == derived_output_writers[eid]
                    )
                    if not derived and child["writer"] in INPUT_WRITERS | REPLY_WRITERS:
                        continue
                    if not derived:
                        raise ImpactUnavailable("Unverified writer on contaminated turn")
                    if child["id"] in protected:
                        raise ImpactUnavailable(
                            "Protected cognition has invalidated read provenance"
                        )
                    memories.add(child["id"])
        if len(memories) > MAX_MEMORIES:
            raise ImpactUnavailable("Online dependency memory budget exceeded")
        budget.check(rows=len(reads) + len(caps) + len(queue_outputs))
        if before == (len(memories), len(events), len(contaminated), len(derived_output_writers)):
            break
    missing = len(missing_dialogue | (events - set(scopes)))
    return Impact(
        owner,
        allowed_scope,
        tuple(sorted(roots)),
        tuple(sorted(memories - roots)),
        tuple(sorted(memories)),
        tuple(sorted(revisions)),
        tuple(sorted(events)),
        tuple(sorted(derived_activity_events)),
        len(unknown),
        missing,
        len(receipts),
        budget.rows,
        id(conn),
    )


def apply(conn, impact, *, private, reason):
    """Invalidate exactly the planned turn set, never commit or touch dedup.

    The reason argument is an audit classification supplied by trusted callers;
    it is deliberately not copied into stored metadata. Privacy leaves only a
    fixed, content-free tombstone, removing auxiliary hashes and child edges.
    Ordinary invalidation preserves permitted historical text and provenance.
    """
    if not conn.in_transaction or id(conn) != impact._connection:
        raise ImpactUnavailable("Dependency cleanup requires the planning transaction")
    if private:
        from .consent_sources import forget

        # Shared by live deletion and quarantined replay; includes replies
        # without new memory rows, not just direct source memory IDs.
        forget(conn, impact.owner, ids=impact.memory_ids, events=impact.event_ids)
    flag = ERASED if private else INVALIDATED
    for event_id in impact.event_ids:
        identity = conn.execute(
            "SELECT actor,scope,created_at FROM events WHERE id=?", (event_id,)
        ).fetchone()
        if (
            not identity
            or identity["actor"] != impact.owner
            or (impact.allowed_scope is not None and identity["scope"] == impact.allowed_scope)
        ):
            raise ImpactUnavailable("Dependency cleanup identity changed")
        row = conn.execute(
            "SELECT coverage FROM dialogue_read_receipts WHERE event_id=?", (event_id,)
        ).fetchone()
        coverage = [COVERAGE, flag]
        if not private and row:
            prior = json.loads(row["coverage"])
            if isinstance(prior, list):
                coverage = list(prior)
                if flag not in coverage:
                    coverage.append(flag)
        if private:
            from .activity_sources import forget as forget_activity_origin
            from .dialogue_origin import forget as forget_origin

            forget_origin(conn, event_id)
            forget_activity_origin(conn, event_id)
            conn.execute(
                "DELETE FROM dialogue WHERE event_id=? AND owner=?", (event_id, impact.owner)
            )
            conn.execute("DELETE FROM dialogue_memory_reads WHERE event_id=?", (event_id,))
            conn.execute("DELETE FROM dialogue_history_reads WHERE event_id=?", (event_id,))
        conn.execute(
            "INSERT INTO dialogue_read_receipts(event_id,owner,scope,status,at,coverage) "
            "VALUES(?,?,?,'partial',?,?) ON CONFLICT(event_id) DO UPDATE SET "
            "status='partial',coverage=excluded.coverage",
            (
                event_id,
                impact.owner,
                identity["scope"],
                identity["created_at"],
                json.dumps(coverage),
            ),
        )
