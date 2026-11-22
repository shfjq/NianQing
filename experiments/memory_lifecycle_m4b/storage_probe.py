"""Actual temporary Schema9 storage/FTS probes, not a new lifecycle database."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import platform
import random
import resource
import sqlite3
import sys
import tempfile
import time
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from experiments.memory_lifecycle_m4a.model import THRESHOLDS  # noqa: E402
from scripts.benchmark_memory_ranking_scale import (  # noqa: E402
    application_digest,
    corpus,
    summary,
)


def manifest():
    paths = [
        *sorted((ROOT / "nianqing").glob("*.py")),
        ROOT / "scripts/benchmark_memory_ranking_scale.py",
        ROOT / "scripts/benchmark_memory_candidates.py",
        Path(__file__),
        Path(__file__).with_name("spec.json"),
    ]
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def checkpoint(store):
    with store._connect() as conn:
        result = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        if result[0]:
            raise RuntimeError("Synthetic checkpoint remained busy")


def measure(store, *, integrity=False):
    checkpoint(store)
    with store._connect() as conn:
        counts = {
            name: conn.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
            for name in (
                "memories",
                "memory_revisions",
                "memory_associations",
                "memory_links",
                "memory_fts",
            )
        }
        rows = conn.execute(
            "SELECT name,sum(pgsize),sum(payload) FROM dbstat GROUP BY name"
        ).fetchall()
        pages = {r[0]: {"allocated_bytes": r[1], "payload_bytes": r[2]} for r in rows}
        indexes = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        stats = {
            "page_size": conn.execute("PRAGMA page_size").fetchone()[0],
            "page_count": conn.execute("PRAGMA page_count").fetchone()[0],
            "freelist_count": conn.execute("PRAGMA freelist_count").fetchone()[0],
        }
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
        if integrity:
            assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    return {
        "counts": counts,
        "tables_and_indexes": pages,
        **stats,
        "main_file_bytes": store.path.stat().st_size,
        "fts_allocated_bytes": sum(
            v["allocated_bytes"] for k, v in pages.items() if k.startswith("memory_fts")
        ),
        "index_allocated_bytes": sum(
            v["allocated_bytes"]
            for k, v in pages.items()
            if k.startswith("memory_fts") or k in indexes
        ),
        "wal_bytes_after_checkpoint": store.path.with_name(store.path.name + "-wal").stat().st_size
        if store.path.with_name(store.path.name + "-wal").exists()
        else 0,
    }


def enrich_fixture(repo, spec, size):
    """Declare class and historical event times in this temporary corpus only."""
    from nianqing.memory import tokenize
    from nianqing.memory_versions import before_update, capture

    rng = random.Random(spec["seed"] + size)
    asof = datetime(2026, 1, 1, tzinfo=UTC)
    archive = set()
    by_class = Counter()
    with repo.store._connect() as conn:
        rows = conn.execute(
            "SELECT m.*,v.current_revision_id FROM memories m "
            "JOIN memory_v2_meta v ON v.memory_id=m.id ORDER BY m.id"
        ).fetchall()
        for row in rows:
            category = rng.choices(
                list(spec["category_weights"]), list(spec["category_weights"].values())
            )[0]
            day = rng.randrange(3651)
            when = (asof - timedelta(days=day)).isoformat()
            known = rng.random() >= 0.1
            conn.execute(
                "UPDATE memory_v2_meta SET primary_class=? WHERE memory_id=?", (category, row["id"])
            )
            conn.execute(
                "UPDATE memory_revisions SET event_time_start=?,event_time_precision=?,event_time_basis=? WHERE id=?",
                (
                    when if known else None,
                    "day" if known else "unknown",
                    "reported" if known else "unknown",
                    row["current_revision_id"],
                ),
            )
            by_class[category] += 1
            if (
                known
                and category in {"working", "episodic", "semantic", "relational"}
                and day >= THRESHOLDS[category][2]
            ):
                archive.add(row["id"])
        # Explicit synthetic state changes, not guessed past versions.
        changed = [r for r in rows if r["key"].startswith("noise:")][: size // 20]
        for n, row in enumerate(changed):
            event = f"m4b-history-{n}"
            text = row["content"] + "；这是一条明确的合成状态变化。"
            conn.execute(
                "INSERT INTO events VALUES(?,?,?,?,?,?,?)",
                (
                    event,
                    row["scope"],
                    row["owner"],
                    "generated",
                    asof.isoformat(),
                    asof.isoformat(),
                    repo.run,
                ),
            )
            before_update(conn, row["id"])
            conn.execute(
                "UPDATE memories SET content=?,evidence=?,source_event=?,tokens=? WHERE id=?",
                (text, text, event, tokenize(text), row["id"]),
            )
            capture(
                conn,
                row["id"],
                writer="memory.commit_turn",
                source_kind="user_direct",
                write_kind="update",
                change_kind="temporal_update",
            )
            # A new current state has a new known time; old history keeps its own time.
            head = conn.execute(
                "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?", (row["id"],)
            ).fetchone()[0]
            conn.execute(
                "UPDATE memory_revisions SET event_time_start=?,event_time_precision='day',event_time_basis='reported' WHERE id=?",
                (asof.isoformat(), head),
            )
            archive.discard(row["id"])
    return archive, by_class, len(changed)


async def retrieval(repo):
    queries = ["星港观测台", "nqscale000100", "南极不存在的唱片", "咖啡"]
    fingerprint = application_digest(repo.store)
    records = []
    for _ in range(5):
        for q in queries:
            start = time.perf_counter()
            context = await repo.memory.prepare(
                repo.ids["owner"], repo.ids["private"], q, turns=0, fuse=False
            )
            records.append(
                {
                    "query": q,
                    "ms": (time.perf_counter() - start) * 1000,
                    "facts": len(context.memories),
                    "characters": len(context.memory_prompt),
                }
            )
    assert fingerprint == application_digest(repo.store)
    return {"timing": summary([r["ms"] for r in records]), "records": records, "read_only": True}


async def one(size, spec, path):
    start = time.perf_counter()
    repo = await corpus(path, size, spec["seed"])
    base = measure(repo.store, integrity=True)
    archive, classes, changed = enrich_fixture(repo, spec, size)
    revised = measure(repo.store)
    before = await retrieval(repo)
    with repo.store._connect() as conn:
        pool = [
            r[0]
            for r in conn.execute(
                "SELECT m.id FROM memories m JOIN events e ON e.id=m.source_event WHERE m.owner=? AND m.scope=? AND m.kind='knowledge' AND e.status='generated' ORDER BY m.id LIMIT 50",
                (repo.ids["owner"], repo.ids["private"]),
            )
        ]
    operations = []
    for n in range(0, len(pool) - 1, 2):
        old = measure(repo.store)
        t = time.perf_counter()
        result = await repo.memory.summarize(
            repo.ids["owner"], repo.ids["private"], pool[n : n + 2]
        )
        latency = (time.perf_counter() - t) * 1000
        new = measure(repo.store)
        repeated = await repo.memory.summarize(
            repo.ids["owner"], repo.ids["private"], pool[n : n + 2]
        )
        assert repeated == result
        repeat = measure(repo.store)
        assert repeat["counts"] == new["counts"]
        operations.append(
            {
                "operation": n // 2,
                "ms": latency,
                "allocated_delta_bytes": new["main_file_bytes"] - old["main_file_bytes"],
                "new_memories": new["counts"]["memories"] - old["counts"]["memories"],
                "new_revisions": new["counts"]["memory_revisions"]
                - old["counts"]["memory_revisions"],
                "repeat_additional_bytes": repeat["main_file_bytes"] - new["main_file_bytes"],
            }
        )
    final = measure(repo.store, integrity=True)
    after = await retrieval(repo)
    with repo.store._connect() as conn:
        assert all(
            conn.execute("SELECT 1 FROM memories WHERE id=?", (mid,)).fetchone() for mid in pool
        )
        grouped = conn.execute(
            "SELECT v.primary_class,count(*),sum(length(CAST(m.content AS BLOB))+length(CAST(m.evidence AS BLOB))) FROM memories m JOIN memory_v2_meta v ON v.memory_id=m.id GROUP BY v.primary_class"
        ).fetchall()
        archive_bytes = sum(
            conn.execute(
                "SELECT length(CAST(content AS BLOB))+length(CAST(evidence AS BLOB)) FROM memories WHERE id=?",
                (mid,),
            ).fetchone()[0]
            for mid in archive
        )
        original_remaining = conn.execute(
            "SELECT count(*) FROM memories WHERE kind!='summary'"
        ).fetchone()[0]
    assert original_remaining == size
    return {
        "original_memory_count": size,
        "baseline": base,
        "after_history_changes": revised,
        "history_changes_supplied": changed,
        "final": final,
        "by_class_counts": dict(classes),
        "class_logical_body_bytes": {
            str(r[0]): {"rows": r[1], "current_content_plus_evidence_bytes": r[2]} for r in grouped
        },
        "archive_projection": {
            "rows": len(archive),
            "current_body_plus_evidence_bytes": archive_bytes,
            "dedicated_archive_physical_bytes": 0,
            "schema_state_persisted": False,
        },
        "maintenance": operations,
        "maintenance_latency": summary([r["ms"] for r in operations]),
        "retrieval_before": before,
        "retrieval_after": after,
        "all_original_memories_retained": original_remaining == size,
        "process_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "elapsed_seconds": time.perf_counter() - start,
    }


async def run(args):
    spec = json.loads(Path(__file__).with_name("spec.json").read_text())
    before = manifest()
    results = []
    for size in args.sizes:
        with tempfile.TemporaryDirectory(prefix="nianqing-m4b-synthetic-") as directory:
            results.append(await one(size, spec, Path(directory) / "scale.sqlite3"))
        print(f"synthetic Schema9 size {size} completed", flush=True)
    assert manifest() == before
    report = {
        "stage": "M4-B actual temporary Schema9 storage probe",
        "synthetic_only": True,
        "source_manifest": before,
        "source_unchanged": True,
        "sizes": results,
        "hardware": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
        },
        "production_changes": False,
        "production_activation": False,
        "limitations": [
            "Archive is an external test classification; no lifecycle schema was installed.",
            "Consolidation measures the existing legacy concatenate/truncate summary, not semantic M4-C.",
            "dbstat page bytes are physical; per-class/archive body bytes are logical, not exclusive disk blocks.",
            "RSS is cumulative process peak including fixture generation.",
            "No real model, QQ, Windows, SSD or multi-year deployment is validated.",
        ],
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", type=int, nargs="+", default=[1000, 10000, 100000])
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
