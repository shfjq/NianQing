"""Exact-query rewrites on explicitly temporary SQLite connections only.

Never imported by the plugin; no permission predicate, result limit or source
validator is removed. This is a candidate experiment, not production SQL.
"""

import time
from collections import Counter

FTS_PREFIX = "SELECT m.* FROM memory_fts JOIN memories m ON m.id=memory_fts.memory_id WHERE memory_fts MATCH ? AND "
KEY_PREFIX = "SELECT m.* FROM memories m WHERE ("
ORDER = " ORDER BY bm25(memory_fts), m.updated_at DESC LIMIT ?"


def leaf_guard(alias, *, counted=False):
    if alias not in {"m", "local"}:
        raise ValueError("Fixed SQL aliases only")
    # This is a proof of the EXISTING RecallView contract for a leaf only.
    # All dependency/media/summary/C2 cases retain the original callback.
    return f"""(CASE WHEN EXISTS (
        SELECT 1 FROM memory_v2_meta v
        JOIN memory_revisions r ON r.id=v.current_revision_id AND r.memory_id={alias}.id
        JOIN memory_revision_provenance p ON p.revision_id=r.id
        JOIN events e ON e.id={alias}.source_event
        JOIN runs run ON run.id=e.run_id
        WHERE v.memory_id={alias}.id AND r.status='current'
          AND {alias}.epistemic IN ('reported','observed')
          AND r.owner_snapshot IS {alias}.owner
          AND r.origin_scope_snapshot IS {alias}.origin_scope
          AND r.content IS {alias}.content AND r.evidence IS {alias}.evidence
          AND r.source_event IS {alias}.source_event
          AND r.epistemic IS {alias}.epistemic AND r.confidence IS {alias}.confidence
          AND r.scope_at_capture IN ({alias}.origin_scope,'@shared')
          AND e.actor={alias}.owner AND e.scope={alias}.origin_scope
          AND (e.status='generated' OR (e.status='processing' AND run.stopped_at IS NULL
            AND NOT EXISTS (SELECT 1 FROM runtime_state rt WHERE rt.id=1 AND rt.run_id!=e.run_id)))
          AND p.writer NOT IN ('memory.summarize','memory.claim_confirmation','memory.evidence_reassessment')
          AND NOT ({alias}.kind='context' AND substr({alias}.key,1,7) IN ('vision:','speech:'))
          AND NOT EXISTS (SELECT 1 FROM memory_links l WHERE l.derived_id={alias}.id)
        ) THEN {f"lab_leaf_ok({alias}.id)" if counted else "1"} ELSE recall_visible({alias}.id) END)"""


def rewrite(sql, *, leaves=False, counted=False):
    if leaves and (sql.startswith(FTS_PREFIX) or sql.startswith(KEY_PREFIX)):
        sql = sql.replace("recall_visible(m.id)", leaf_guard("m", counted=counted)).replace(
            "recall_visible(local.id)", leaf_guard("local", counted=counted)
        )
    if sql.startswith(FTS_PREFIX) and sql.endswith(ORDER):
        bounds = sql[len(FTS_PREFIX) : -len(ORDER)]
        return (
            "WITH hits AS MATERIALIZED (SELECT memory_id,bm25(memory_fts) AS score "
            "FROM memory_fts WHERE memory_fts MATCH ?) "
            "SELECT m.* FROM hits CROSS JOIN memories m ON m.id=hits.memory_id WHERE "
            + bounds
            + " ORDER BY hits.score, m.updated_at DESC LIMIT ?"
        )
    if sql.startswith(KEY_PREFIX):
        predicate, tail = sql[len(KEY_PREFIX) :].split(") AND ", 1)
        return (
            "WITH keyed AS MATERIALIZED (SELECT m.* FROM memories m WHERE (" + predicate + ") ) "
            "SELECT m.* FROM keyed m WHERE " + tail
        )
    return sql


def label(sql):
    if "memory_fts MATCH" in sql:
        return "fts_recall"
    if "WITH keyed" in sql or sql.startswith(KEY_PREFIX):
        return "slot_recall"
    if "WITH RECURSIVE sources" in sql:
        return "source_closure"
    if "memory_associations" in sql:
        return "evidence_associations"
    if "memory_revisions" in sql or "memory_v2_meta" in sql:
        return "exact_versions"
    if "FROM events e JOIN runs" in sql:
        return "source_events"
    if "dialogue" in sql:
        return "dialogue_and_reads"
    if "FROM memories WHERE id" in sql:
        return "identity_lookup"
    return "other"


class Probe:
    def __init__(self):
        self.calls = Counter()
        self.sql_ms = Counter()
        self.callback_ms = 0.0
        self.callback_calls = 0
        self.leaf_proofs = 0
        self.plans = {}
        self.depth = 0


class Connection:
    def __init__(self, conn, mode="baseline", probe=None):
        self.raw, self.mode, self.probe = conn, mode, probe
        if probe is not None and mode == "leaf_proof":

            def counted_leaf(_identifier):
                probe.leaf_proofs += 1
                return 1

            self.raw.create_function("lab_leaf_ok", 1, counted_leaf)

    def __getattr__(self, name):
        return getattr(self.raw, name)

    def __enter__(self):
        self.raw.__enter__()
        return self

    def __exit__(self, *args):
        return self.raw.__exit__(*args)

    def execute(self, sql, args=()):
        sql = (
            rewrite(sql, leaves=self.mode == "leaf_proof", counted=self.probe is not None)
            if self.mode in {"materialized", "leaf_proof"}
            else sql
        )
        if self.probe is None:
            return self.raw.execute(sql, args)
        p = self.probe
        kind = label(sql)
        p.calls[kind] += 1
        if ("memory_fts MATCH" in sql or kind == "slot_recall") and sql not in p.plans:
            p.plans[sql] = [tuple(r) for r in self.raw.execute("EXPLAIN QUERY PLAN " + sql, args)]
        start = time.perf_counter()
        try:
            return self.raw.execute(sql, args)
        finally:
            p.sql_ms[kind] += (time.perf_counter() - start) * 1000

    def create_function(self, name, nargs, function, *args, **kwargs):
        if self.probe is None or name not in {"recall_visible", "recall_dialogue"}:
            return self.raw.create_function(name, nargs, function, *args, **kwargs)
        p = self.probe

        def observed(*values):
            start = time.perf_counter()
            p.callback_calls += 1
            try:
                return function(*values)
            finally:
                p.callback_ms += (time.perf_counter() - start) * 1000

        return self.raw.create_function(name, nargs, observed, *args, **kwargs)


def indexes(conn):
    # Isolated test-only DDL. user_version is not raised; no runtime migration.
    conn.execute(
        "CREATE INDEX IF NOT EXISTS lab_links_derived ON memory_links(derived_id,source_id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS lab_meta_head ON memory_v2_meta(current_revision_id,memory_id)"
    )


def remove_indexes(conn):
    conn.execute("DROP INDEX IF EXISTS lab_links_derived")
    conn.execute("DROP INDEX IF EXISTS lab_meta_head")


def history_index(conn):
    conn.execute("CREATE INDEX IF NOT EXISTS lab_memory_source ON memories(owner,source_event)")
