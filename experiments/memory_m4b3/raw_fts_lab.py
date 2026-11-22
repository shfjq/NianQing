"""Direct FTS cursor + the identical joined leaf proof, lab use only."""

from experiments.memory_m4b2.sql_lab import FTS_PREFIX, ORDER, leaf_guard
from experiments.memory_m4b3.sql_lab import Connection as MaterializedConnection
from experiments.memory_m4b3.sql_lab import joins, proof


def rewrite(sql, *, counted=False):
    if not sql.startswith(FTS_PREFIX) or not sql.endswith(ORDER):
        return sql
    bounds = sql[len(FTS_PREFIX) : -len(ORDER)]
    accept = "lab_join_ok(m.id)" if counted else "1"
    bounds = bounds.replace(
        "recall_visible(m.id)", f"(CASE WHEN {proof()} THEN {accept} ELSE recall_visible(m.id) END)"
    )
    bounds = bounds.replace("recall_visible(local.id)", leaf_guard("local"))
    # Keep the original BM25 formula, same ACL/source predicates and same
    # result ORDER/LIMIT. No hits are materialized or pre-ACL truncated.
    return (
        "SELECT m.* FROM memory_fts CROSS JOIN memories m ON m.id=memory_fts.memory_id "
        + joins()
        + " WHERE memory_fts MATCH ? AND "
        + bounds
        + ORDER
    )


class Connection(MaterializedConnection):
    def execute(self, sql, args=()):
        if sql.startswith(FTS_PREFIX) and sql.endswith(ORDER):
            if not self.raw.in_transaction:
                raise ValueError("Original read transaction required")
            sql = rewrite(sql, counted=self.probe is not None)
        return super().execute(sql, args)
