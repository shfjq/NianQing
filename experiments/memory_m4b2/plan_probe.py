"""Supplementary structural EXPLAIN probes, not a scale timing benchmark."""

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from experiments.memory_m4b2.sql_lab import history_index, indexes  # noqa:E402
from nianqing.storage import Storage  # noqa:E402

QUERIES = {
    "canonical_source": (
        "SELECT id,kind,key FROM memories WHERE owner=? AND source_event=? LIMIT ?",
        ("synthetic", "event", 1025),
    ),
    "reverse_sources": (
        "WITH RECURSIVE sources(id) AS (SELECT ? UNION SELECT l.source_id FROM memory_links l JOIN sources s ON l.derived_id=s.id LIMIT 129) SELECT m.* FROM sources s LEFT JOIN memories m ON m.id=s.id ORDER BY s.id",
        ("memory",),
    ),
    "head": ("SELECT * FROM memory_v2_meta WHERE memory_id=?", ("memory",)),
    "exact_revision": (
        "SELECT r.*,p.writer,p.source_kind FROM memory_revisions r JOIN memory_revision_provenance p ON p.revision_id=r.id WHERE r.id=?",
        ("revision",),
    ),
    "associations": (
        "SELECT * FROM memory_associations WHERE source_revision=? OR target_revision=? OR evidence_revision=? ORDER BY id LIMIT 129",
        ("revision",) * 3,
    ),
    "summary_binding": (
        "SELECT 1 FROM memory_associations WHERE source_revision=? AND relation_type='derived_from' AND target_revision=? AND evidence_revision=? AND status='active'",
        ("revision",) * 3,
    ),
    "dialogue_inputs": ("SELECT * FROM dialogue_memory_reads WHERE event_id=?", ("event",)),
    "history_inputs": (
        "SELECT * FROM dialogue_history_reads WHERE event_id=? ORDER BY history_event_id LIMIT ?",
        ("event", 65),
    ),
    "fts_unindexed_delete": ("DELETE FROM memory_fts WHERE memory_id=?", ("memory",)),
    "fts_rowid_delete": ("DELETE FROM memory_fts WHERE rowid=?", (1,)),
}


def main():
    with tempfile.TemporaryDirectory(prefix="nianqing-m4b2-plans-") as d:
        store = Storage(Path(d) / "empty-synthetic.sqlite3")
        store._initialize({})
        rows = []
        with store._connect() as c:
            for mode in ["schema9", "temporary_indexes"]:
                if mode == "temporary_indexes":
                    indexes(c)
                    history_index(c)
                rows.append(
                    {
                        "mode": mode,
                        "queries": {
                            name: {
                                "sql": sql,
                                "plan": [
                                    list(r) for r in c.execute("EXPLAIN QUERY PLAN " + sql, params)
                                ],
                            }
                            for name, (sql, params) in QUERIES.items()
                        },
                    }
                )
            definitions = [
                dict(r) for r in c.execute("SELECT name,sql FROM sqlite_master WHERE type='index'")
            ]
        result = {
            "schema": 9,
            "empty_synthetic_schema_only": True,
            "not_latency_measurement": True,
            "note": "Supplementary structural plans without ANALYZE/data; actual 1k/10k/100k recall plans and measured costs remain in performance.json. EXPLAIN does not execute DELETE.",
            "results": rows,
            "index_definitions": definitions,
            "production_changed": False,
        }
        Path("docs/memory-v2/baselines/M4-B2-query-plans.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        )


if __name__ == "__main__":
    main()
