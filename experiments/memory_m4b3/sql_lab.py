"""M4-B3 temporary-only join and transaction-local proof experiments.

No production import, SQL edit, persistent cache, permission bypass or pre-ACL
LIMIT. Caller-owned private databases are not accepted by the benchmark runner.
"""

from experiments.memory_m4b2.sql_lab import (
    FTS_PREFIX,
    KEY_PREFIX,
    ORDER,
    leaf_guard,
)
from experiments.memory_m4b2.sql_lab import (
    Connection as OldConnection,
)


def joins(alias="m"):
    if alias != "m":
        raise ValueError("Fixed aliases only")
    return """ LEFT JOIN memory_v2_meta lv ON lv.memory_id=m.id
    LEFT JOIN memory_revisions lr ON lr.id=lv.current_revision_id
    LEFT JOIN memory_revision_provenance lp ON lp.revision_id=lr.id
    LEFT JOIN events le ON le.id=m.source_event
    LEFT JOIN runs lu ON lu.id=le.run_id """


def proof():
    return """lr.memory_id=m.id AND lr.status='current'
      AND m.epistemic IN ('reported','observed')
      AND lr.owner_snapshot IS m.owner AND lr.origin_scope_snapshot IS m.origin_scope
      AND lr.content IS m.content AND lr.evidence IS m.evidence
      AND lr.source_event IS m.source_event AND lr.epistemic IS m.epistemic
      AND lr.confidence IS m.confidence
      AND lr.scope_at_capture IN (m.origin_scope,'@shared')
      AND le.actor=m.owner AND le.scope=m.origin_scope AND lu.id IS NOT NULL
      AND (le.status='generated' OR (le.status='processing' AND lu.stopped_at IS NULL
        AND NOT EXISTS(SELECT 1 FROM runtime_state rt WHERE rt.id=1 AND rt.run_id!=le.run_id)))
      AND lp.writer NOT IN ('memory.summarize','memory.claim_confirmation','memory.evidence_reassessment')
      AND NOT(m.kind='context' AND substr(m.key,1,7) IN ('vision:','speech:'))
      AND NOT EXISTS(SELECT 1 FROM memory_links l WHERE l.derived_id=m.id)"""


def rewrite(sql, *, bulk=False, counted=False):
    accept = "lab_join_ok(m.id)" if counted else "1"
    if sql.startswith(FTS_PREFIX) and sql.endswith(ORDER):
        bounds = sql[len(FTS_PREFIX) : -len(ORDER)]
        if not bulk:
            bounds = bounds.replace(
                "recall_visible(m.id)",
                f"(CASE WHEN {proof()} THEN {accept} ELSE recall_visible(m.id) END)",
            )
        bounds = bounds.replace("recall_visible(local.id)", leaf_guard("local"))
        return (
            "WITH hits AS MATERIALIZED (SELECT memory_id,bm25(memory_fts) AS score FROM memory_fts WHERE memory_fts MATCH ?) "
            "SELECT m.* FROM hits CROSS JOIN memories m ON m.id=hits.memory_id "
            + (joins() if not bulk else "")
            + " WHERE "
            + bounds
            + " ORDER BY hits.score,m.updated_at DESC LIMIT ?"
        )
    if sql.startswith(KEY_PREFIX) and "recall_visible(m.id)" in sql and not bulk:
        predicate, tail = sql[len(KEY_PREFIX) :].split(") AND ", 1)
        tail = tail.replace(
            "recall_visible(m.id)",
            f"(CASE WHEN {proof()} THEN {accept} ELSE recall_visible(m.id) END)",
        )
        tail = tail.replace("recall_visible(local.id)", leaf_guard("local"))
        return "SELECT m.* FROM memories m " + joins() + " WHERE (" + predicate + ") AND " + tail
    return sql


class Connection(OldConnection):
    def __init__(self, conn, mode="join", probe=None):
        super().__init__(conn, "baseline", probe)
        self.variant = mode
        self.proven = set()
        self.view = None
        self.batch_calls = 0
        self.proved_rows = 0
        if probe is not None and mode == "join":

            def accepted(_identifier):
                probe.leaf_proofs += 1
                return 1

            self.raw.create_function("lab_join_ok", 1, accepted)

    def create_function(self, name, nargs, fn, *args, **kwargs):
        if name == "recall_visible" and self.variant == "bulk_callback":
            self.proven.clear()
            self.view = getattr(fn, "__self__", None)

            def known(identifier):
                return identifier in self.proven or fn(identifier)

            return super().create_function(name, nargs, known, *args, **kwargs)
        return super().create_function(name, nargs, fn, *args, **kwargs)

    def commit(self):
        self.proven.clear()
        self.view = None
        return self.raw.commit()

    def rollback(self):
        self.proven.clear()
        self.view = None
        return self.raw.rollback()

    def close(self):
        self.proven.clear()
        self.view = None
        return self.raw.close()

    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.proven.clear()
            self.view = None

    def execute(self, sql, args=()):
        # This negative prototype never lends a proof to another statement,
        # transaction or newly registered RecallView. If SQLite streams later
        # fetches, they simply fall back to the original bound validator.
        self.proven.clear()
        if sql.lstrip().split(None, 1)[0].upper() in {"BEGIN", "COMMIT", "ROLLBACK", "END"}:
            self.view = None
        is_fts = sql.startswith(FTS_PREFIX) and sql.endswith(ORDER)
        is_slot = sql.startswith(KEY_PREFIX) and "recall_visible(m.id)" in sql
        if (is_fts or is_slot) and self.variant in {"join", "bulk_callback"}:
            if not self.raw.in_transaction:
                raise ValueError("Proof requires the original read transaction")
            if self.variant == "bulk_callback" and is_fts:
                if self.view is None:
                    raise ValueError("Expected bound RecallView callback")
                query = (
                    "SELECT m.id FROM memory_fts CROSS JOIN memories m ON m.id=memory_fts.memory_id "
                    + joins()
                    + " WHERE memory_fts MATCH ? AND m.owner=? AND m.scope IN (?, '@shared') AND "
                    + proof()
                )
                rows = self.raw.execute(
                    query, (args[0], self.view.owner, self.view.scope)
                ).fetchall()
                self.proven.update(r[0] for r in rows)
                self.batch_calls += 1
                self.proved_rows += len(rows)
            sql = rewrite(sql, bulk=self.variant == "bulk_callback", counted=self.probe is not None)
        try:
            return super().execute(sql, args)
        finally:
            self.proven.clear()
