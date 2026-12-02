"""Schema 9: metadata-only receipts for context submitted to a reply adapter.

These are observed inputs, not model attention or an invalidation engine. Old
dialogue is explicitly unknown; auxiliary renderers without receipts stay partial.
No body, prompt hash, file path, credential or guessed historical head is stored.
"""

import hashlib
import json
from dataclasses import dataclass

MAX_READS = 1024
COVERAGE = "long_term_and_history"


@dataclass(frozen=True)
class ReadReceipt:
    owner: str
    scope: str
    projection: str
    coverage: tuple[str, ...]
    memories: tuple[tuple[str, str, str, str, str], ...]
    history: tuple[tuple[str, str], ...]
    auxiliary: str | None = None
    context_manifest: str | None = None

    @property
    def status(self):
        return "recorded" if self.coverage == (COVERAGE,) else "partial"


def install(conn):
    if not conn.in_transaction:
        raise RuntimeError("Dialogue read migration requires a transaction")
    conn.execute("""CREATE TABLE dialogue_read_receipts (
        event_id TEXT PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE,
        owner TEXT NOT NULL, scope TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('recorded','partial','legacy_unknown')),
        at TEXT NOT NULL, coverage TEXT NOT NULL CHECK(json_valid(coverage))
    )""")
    # Source IDs deliberately do not cascade with source deletion: losing a
    # source must remain detectable, never turn a dependent reply into no-reads.
    conn.execute("""CREATE TABLE dialogue_memory_reads (
        event_id TEXT NOT NULL REFERENCES dialogue_read_receipts(event_id) ON DELETE CASCADE,
        memory_id TEXT NOT NULL, revision_id TEXT NOT NULL, source_event TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('direct','hard_dependency','event_evidence','inherited')),
        via_event TEXT NOT NULL DEFAULT '',
        PRIMARY KEY(event_id,memory_id,revision_id,role,via_event)
    )""")
    conn.execute("""CREATE TABLE dialogue_history_reads (
        event_id TEXT NOT NULL REFERENCES dialogue_read_receipts(event_id) ON DELETE CASCADE,
        history_event_id TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('recorded','partial','legacy_unknown','missing')),
        PRIMARY KEY(event_id,history_event_id)
    )""")
    conn.execute(
        "CREATE INDEX dialogue_reads_memory ON dialogue_memory_reads(memory_id,revision_id)"
    )
    conn.execute("CREATE INDEX dialogue_reads_source ON dialogue_memory_reads(source_event)")
    conn.execute("CREATE INDEX dialogue_reads_history ON dialogue_history_reads(history_event_id)")
    conn.execute("""INSERT INTO dialogue_read_receipts
        SELECT event_id,owner,scope,'legacy_unknown',at,'["legacy_no_read_ledger"]'
        FROM dialogue""")


def integrity_check(conn):
    # Check all three structures even on an empty database/backup.
    conn.execute("SELECT event_id,history_event_id,status FROM dialogue_history_reads LIMIT 0")
    if conn.execute("""SELECT 1 FROM dialogue_read_receipts d
        LEFT JOIN events e ON e.id=d.event_id
        WHERE e.id IS NULL OR e.actor!=d.owner OR e.scope!=d.scope LIMIT 1""").fetchone():
        raise RuntimeError("Dialogue receipt identity mismatch")
    if conn.execute("""SELECT 1 FROM dialogue_memory_reads m
        JOIN dialogue_read_receipts d ON d.event_id=m.event_id
        WHERE d.status='legacy_unknown'
        UNION ALL SELECT 1 FROM dialogue_history_reads h
        JOIN dialogue_read_receipts d ON d.event_id=h.event_id
        WHERE d.status='legacy_unknown' LIMIT 1""").fetchone():
        raise RuntimeError("Unknown legacy dialogue cannot have fabricated reads")
    if conn.execute("""SELECT 1 FROM dialogue_memory_reads m
        JOIN dialogue_read_receipts d ON d.event_id=m.event_id
        JOIN memory_revisions r ON r.id=m.revision_id
        WHERE r.memory_id!=m.memory_id OR r.source_event!=m.source_event
          OR r.owner_snapshot!=d.owner
        UNION ALL SELECT 1 FROM dialogue_history_reads h
        JOIN dialogue_read_receipts d ON d.event_id=h.event_id
        JOIN events e ON e.id=h.history_event_id
        WHERE e.actor!=d.owner OR e.scope!=d.scope LIMIT 1""").fetchone():
        raise RuntimeError("Dialogue dependency identity mismatch")
    if conn.execute("PRAGMA foreign_key_check").fetchone():
        raise RuntimeError("Dialogue receipt foreign key check failed")


def projection(context):
    """RAM-only binding; never persisted or used as a replacement for source ACL."""
    return hashlib.sha256(
        json.dumps(
            [context.memory_prompt, context.memories, context.history, context.retrieval],
            ensure_ascii=False,
            sort_keys=True,
        ).encode()
    ).hexdigest()


def freeze(conn, owner, scope, context, *, contextual=True, settings=None):
    """Freeze before generation, after the existing exact-version/context checks.

    Direct means handed to the contextual adapter. Evidence rows describe inputs
    to a supplied event projection, not additional snippets or independent proof.
    """
    flags, reads, histories = {COVERAGE}, set(), set()
    if not contextual:
        return ReadReceipt(
            owner, scope, projection(context), (COVERAGE, "adapter_unobserved"), (), ()
        )
    state = context.recall_state

    def add(mid, revision_id, role, via=""):
        if len(reads) >= MAX_READS:
            raise ValueError("Dialogue read dependency budget exceeded")
        revision = conn.execute(
            "SELECT memory_id,source_event,owner_snapshot FROM memory_revisions WHERE id=?",
            (revision_id,),
        ).fetchone()
        if not revision or revision["memory_id"] != mid or revision["owner_snapshot"] != owner:
            flags.add("unresolved_version")
            return
        reads.add((mid, revision_id, revision["source_event"], role, via))

    from .memory_context import submitted_mode

    compact = submitted_mode(context)
    if compact:
        from .memory_context import valid

        if not valid(conn, context, {"context_v1": compact}):
            raise ValueError("Compressed input sources changed")
        for mid, revision_id, source_event, role, via in compact["reads"]:
            add(mid, revision_id, role, via)
            if (mid, revision_id, source_event, role, via) not in reads:
                raise ValueError("Compressed input evidence changed")
    else:
        for mid, snapshot in state["memories"].items():
            for source_id, revision_id, _ in snapshot:
                add(source_id, revision_id, "direct" if source_id == mid else "hard_dependency")

    # Event output depends on more than its selected snippet. Reuse exactly the
    # existing bounded, authorized projection for output events, never the full
    # candidate plan or the set of all SQL/ACL probes.
    if not compact and state.get("fusion") and context.retrieval.get("events"):
        from .memory_candidates import Budget, CandidateView, Recall

        ranking_episodes = state["fusion"].get("ranking_episodes")
        if ranking_episodes is None:
            view = CandidateView(conn, owner, scope, settings, Budget())
        else:
            from .memory_ranking import RankingView

            view = RankingView(conn, owner, scope, settings, Budget(), episode_ids=ranking_episodes)
        # Media remain subject to the caller's existing destination checks. This
        # projection has no media permission and cannot grant one via a receipt.
        recall = Recall(view)
        conn.create_function("nianqing_candidate_visible", 1, view.visible)
        event_revisions = set()
        for item in context.retrieval["events"]:
            event = recall.event(item["episode_id"])
            if event is None or event["revision_id"] != item["revision_id"]:
                flags.add("event_projection_unresolved")
                continue
            event_revisions.add(event["revision_id"])
            for entry in recall.entry_maps[item["episode_id"]].values():
                # These entries determine the delivered progress/conflict/gap
                # metadata. Unrelated candidate and ACL caches are not reads.
                for key in ("revision_id", "association_revision_id", "corrects_revision_id"):
                    if entry.get(key):
                        event_revisions.add(entry[key])
                if not entry.get("revision_id"):
                    flags.add("event_projection_unresolved")
            if event["progress"]["truncated"]:
                flags.add("event_projection_bounded")
        for revision_id in sorted(event_revisions):
            revision = view.revision(revision_id)
            if revision and view.allowed(view.memory(revision["memory_id"]), revision):
                add(revision["memory_id"], revision["id"], "event_evidence")
            else:
                flags.add("event_projection_unresolved")

    # Freeze exact active support versions of directly supplied facts. A source
    # name alone is insufficient, and historical evidence is never rebound.
    for _mid, revision_id, _, role, _ in tuple(reads):
        if role != "direct":
            continue
        from .memory_query import EvidenceView
        from .memory_support import proofs

        view = EvidenceView(conn, owner, scope, settings)
        target = view.revision(revision_id)
        if target:
            for proof in proofs(conn, target, access_scope=scope):
                revision = view.revision(proof["revision_id"])
                if revision and view.allowed(view.memory(revision["memory_id"]), revision):
                    add(revision["memory_id"], revision["id"], "hard_dependency")
                else:
                    flags.add("support_unresolved")
        if (
            len(
                conn.execute(
                    "SELECT id FROM memory_associations WHERE target_revision=? AND relation_type='supports' LIMIT 65",
                    (revision_id,),
                ).fetchall()
            )
            > 64
        ):
            flags.add("support_coverage_bounded")

    for original in state["history"]:
        history_id = original["row"]["event_id"]
        prior = conn.execute(
            "SELECT * FROM dialogue_read_receipts WHERE event_id=? AND owner=? AND scope=?",
            (history_id, owner, scope),
        ).fetchone()
        status = prior["status"] if prior else "missing"
        histories.add((history_id, status))
        if not original.get("reads"):
            flags.add("upstream_validity_not_revalidated")
        if status != "recorded" and not original.get("reads"):
            flags.add("upstream_unknown_or_partial")
        if prior:
            inherited = conn.execute(
                "SELECT * FROM dialogue_memory_reads WHERE event_id=? LIMIT ?",
                (history_id, MAX_READS + 1),
            ).fetchall()
            if len(inherited) > MAX_READS:
                raise ValueError("Dialogue read dependency budget exceeded")
            for entry in inherited:
                # Preserve the original recorded tuple even after its revision
                # is removed. Never replace it with today's head or guess a source.
                reads.add(
                    (
                        entry["memory_id"],
                        entry["revision_id"],
                        entry["source_event"],
                        "inherited",
                        history_id,
                    )
                )
                if len(reads) > MAX_READS:
                    raise ValueError("Dialogue read dependency budget exceeded")
        # These are versions of this retained turn's own source records that
        # RecallView actually checked; they do not fill its unknown older reads.
        for snapshot in original["sources"]:
            for mid, revision_id, _ in snapshot or ():
                add(mid, revision_id, "inherited", history_id)

    auxiliary = None
    bound = getattr(context, "auxiliary_receipt", None)
    if bound is not None:
        from .dialogue_auxiliary import validate

        if bound["projection"] != auxiliary_projection(context) or not validate(
            conn, owner, scope, settings, bound["manifest"]
        ):
            raise ValueError("Auxiliary input sources changed")
        auxiliary = json.dumps(bound["manifest"], ensure_ascii=False, sort_keys=True)
    for field in (
        "persona_prompt",
        "social_prompt",
        "activity_prompt",
        "visual_prompt",
        "speech_prompt",
    ):
        if getattr(context, field, ""):
            if auxiliary is None or field in {"visual_prompt", "speech_prompt"}:
                flags.add("auxiliary_inputs_untracked")
    return ReadReceipt(
        owner,
        scope,
        projection(context),
        tuple(sorted(flags)),
        tuple(sorted(reads)),
        tuple(sorted(histories)),
        auxiliary,
        json.dumps(compact["manifest"], ensure_ascii=False) if compact else None,
    )


def auxiliary_projection(context):
    return hashlib.sha256(
        json.dumps(
            [context.persona_prompt, context.social_prompt, context.activity_prompt],
            ensure_ascii=False,
        ).encode()
    ).hexdigest()


def persist(conn, owner, scope, event_id, context, at):
    """Caller owns the reply transaction; any failure rolls back both together."""
    if conn.execute("PRAGMA user_version").fetchone()[0] < 9:
        return  # Frozen pre-V2 fixtures have no receipt structure.
    receipt = context.read_receipt if context is not None else None
    if receipt is not None and (
        not isinstance(receipt, ReadReceipt)
        or (receipt.owner, receipt.scope) != (owner, scope)
        or receipt.projection != projection(context)
    ):
        raise ValueError("Submitted dialogue context changed")
    from .memory_context import submitted_mode

    mode = submitted_mode(context) if context else None
    if mode:
        from .memory_context import validate_manifest

        if (
            receipt is None
            or receipt.context_manifest is None
            or json.loads(receipt.context_manifest) != mode["manifest"]
            or not validate_manifest(conn, mode["manifest"], receipt.memories)
        ):
            raise ValueError("Compressed dialogue receipt changed")
    flags = receipt.coverage if receipt else (COVERAGE, "submission_unobserved")
    coverage = list(flags)
    if receipt and receipt.auxiliary:
        coverage.append({"auxiliary_v1": json.loads(receipt.auxiliary)})
    if receipt and receipt.context_manifest:
        coverage.append({"context_v1": json.loads(receipt.context_manifest)})
    conn.execute(
        "INSERT INTO dialogue_read_receipts VALUES(?,?,?,?,?,?)",
        (
            event_id,
            owner,
            scope,
            receipt.status if receipt else "partial",
            at,
            json.dumps(coverage),
        ),
    )
    if receipt:
        conn.executemany(
            "INSERT INTO dialogue_memory_reads VALUES(?,?,?,?,?,?)",
            [(event_id, *row) for row in receipt.memories],
        )
        conn.executemany(
            "INSERT INTO dialogue_history_reads VALUES(?,?,?)",
            [(event_id, *row) for row in receipt.history],
        )
