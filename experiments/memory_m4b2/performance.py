"""Reproducible isolated SQL ablations; never accepts an existing DB path."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import platform
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from experiments.memory_lifecycle_m4b.storage_probe import enrich_fixture  # noqa:E402
from experiments.memory_m4b2.sql_lab import Connection, Probe, history_index, indexes  # noqa:E402
from scripts.benchmark_memory_ranking_scale import application_digest, corpus, summary  # noqa:E402


def manifest():
    paths = [
        *sorted((ROOT / "nianqing").glob("*.py")),
        Path(__file__),
        Path(__file__).with_name("sql_lab.py"),
        ROOT / "experiments/memory_lifecycle_m4b/storage_probe.py",
        ROOT / "experiments/memory_lifecycle_m4b/spec.json",
        ROOT / "experiments/memory_lifecycle_m4a/model.py",
        ROOT / "scripts/benchmark_memory_ranking_scale.py",
        ROOT / "scripts/benchmark_memory_candidates.py",
    ]
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


async def seed(path, size):
    repo = await corpus(path, size, 20261123)
    enrich_fixture(
        repo, json.loads((ROOT / "experiments/memory_lifecycle_m4b/spec.json").read_text()), size
    )
    with repo.store._connect() as c:
        pool = [
            r[0]
            for r in c.execute(
                "SELECT m.id FROM memories m JOIN events e ON e.id=m.source_event WHERE m.owner=? AND m.scope=? AND m.kind='knowledge' AND e.status='generated' ORDER BY m.id LIMIT 50",
                (repo.ids["owner"], repo.ids["private"]),
            )
        ]
    for n in range(0, 50, 2):
        await repo.memory.summarize(repo.ids["owner"], repo.ids["private"], pool[n : n + 2])
    # Four traceable dialogues, no invented memories or state updates.
    for n in range(4):
        event = repo.request()
        context = await repo.memory.prepare(
            repo.ids["owner"], repo.ids["private"], "咖啡", turns=2, fuse=False
        )
        await repo.memory.capture_reads(repo.ids["owner"], repo.ids["private"], context)
        assert await repo.memory.commit_turn(
            repo.ids["owner"],
            repo.ids["private"],
            event,
            f"合成近况{n}",
            "收到。",
            [],
            context.epoch,
            turns=6,
            context=context,
        )
        repo.finish(event)
    return repo


def cases(repo):
    return [
        ("m4b-wide", "星港观测台", 0, repo.ids["owner"]),
        ("m4b-slot", "咖啡", 0, repo.ids["owner"]),
        ("m4b-sparse", "nqscale000100", 0, repo.ids["owner"]),
        ("m4b-empty", "南极不存在的唱片", 0, repo.ids["owner"]),
        ("broad-topic", "天文观测", 0, repo.ids["owner"]),
        ("person", "我叫什么名字", 0, repo.ids["owner"]),
        ("event", "事件 " + repo.aliases["exam"], 0, repo.ids["owner"]),
        ("time", "2026-11-01", 0, repo.ids["owner"]),
        ("other-actor", "星港观测台", 0, repo.ids["other"]),
        ("history", "咖啡", 6, repo.ids["owner"]),
    ]


async def query(repo, case):
    name, text, turns, owner = case
    start = time.perf_counter()
    c = await repo.memory.prepare(owner, repo.ids["private"], text, turns=turns, fuse=False)
    elapsed = (time.perf_counter() - start) * 1000
    binding = {"memories": c.memories, "history": c.history, "state": c.recall_state}
    return {
        "case": name,
        "ms": elapsed,
        "facts": len(c.memories),
        "history_messages": len(c.history),
        "binding": binding,
    }, c


def footprint(store):
    with store._connect() as c:
        rows = c.execute("SELECT name,sum(pgsize) FROM dbstat GROUP BY name").fetchall()
    return {r[0]: r[1] for r in rows}


async def freeze_and_persist(repo, context):
    from nianqing.dialogue_reads import persist
    from nianqing.storage import utc_now

    start = time.perf_counter()
    await repo.memory.capture_reads(repo.ids["owner"], repo.ids["private"], context)
    freeze_ms = (time.perf_counter() - start) * 1000
    event = repo.request()
    with repo.store._connect() as c:
        c.execute("BEGIN IMMEDIATE")
        start = time.perf_counter()
        persist(c, repo.ids["owner"], repo.ids["private"], event, context, utc_now())
        persist_ms = (time.perf_counter() - start) * 1000
        count = c.execute(
            "SELECT count(*) FROM dialogue_memory_reads WHERE event_id=?", (event,)
        ).fetchone()[0]
        c.rollback()
    repo.finish(event)
    return {
        "freeze_ms": freeze_ms,
        "persist_sql_ms": persist_ms,
        "registered_reads_before_rollback": count,
        "registration_rolled_back": True,
    }


def fts_write_experiment(store):
    # Timed no-op updates are rolled back. This isolates the actual triggers.
    c = store._connect()
    try:
        ids = [r[0] for r in c.execute("SELECT id FROM memories ORDER BY id LIMIT 50")]
        plans = {
            "unindexed_id": [
                tuple(r)
                for r in c.execute(
                    "EXPLAIN QUERY PLAN DELETE FROM memory_fts WHERE memory_id=?", (ids[0],)
                )
            ],
            "rowid": [
                tuple(r)
                for r in c.execute("EXPLAIN QUERY PLAN DELETE FROM memory_fts WHERE rowid=?", (1,))
            ],
        }

        def trial():
            times = []
            c.execute("SAVEPOINT lab_write")
            for mid in ids:
                start = time.perf_counter()
                c.execute("UPDATE memories SET tokens=tokens WHERE id=?", (mid,))
                times.append((time.perf_counter() - start) * 1000)
            c.execute("ROLLBACK TO lab_write")
            c.execute("RELEASE lab_write")
            return summary(times)

        baseline = trial()
        start = time.perf_counter()
        c.execute("BEGIN IMMEDIATE")
        for trigger in ["memory_insert", "memory_delete", "memory_update"]:
            c.execute("DROP TRIGGER " + trigger)
        c.execute("DELETE FROM memory_fts")
        c.execute(
            "INSERT INTO memory_fts(rowid,memory_id,tokens) SELECT rowid,id,tokens FROM memories"
        )
        c.execute(
            "CREATE TRIGGER memory_insert AFTER INSERT ON memories BEGIN INSERT INTO memory_fts(rowid,memory_id,tokens) VALUES(new.rowid,new.id,new.tokens); END"
        )
        c.execute(
            "CREATE TRIGGER memory_delete AFTER DELETE ON memories BEGIN DELETE FROM memory_fts WHERE rowid=old.rowid; END"
        )
        c.execute(
            "CREATE TRIGGER memory_update AFTER UPDATE ON memories BEGIN DELETE FROM memory_fts WHERE rowid=old.rowid; INSERT INTO memory_fts(rowid,memory_id,tokens) VALUES(new.rowid,new.id,new.tokens); END"
        )
        c.commit()
        rebuild_ms = (time.perf_counter() - start) * 1000
        rowid = trial()
        mismatches = c.execute(
            "SELECT count(*) FROM memories m LEFT JOIN memory_fts f ON f.rowid=m.rowid WHERE f.memory_id IS NOT m.id OR f.tokens IS NOT m.tokens"
        ).fetchone()[0]
        assert mismatches == 0
        return {
            "before": baseline,
            "rowid_bound": rowid,
            "plans": plans,
            "rebuild_ms": rebuild_ms,
            "doc_mapping_mismatches": mismatches,
            "temporary_DDL_only": True,
            "qualification": "NOT_PRODUCTION_QUALIFIED: VACUUM/rowid stability, migration and deletion require separate review",
        }
    finally:
        c.close()


async def one(size, repeats, path):
    repo = await seed(path, size)
    original = repo.store._connect
    mode = ["baseline"]
    probe = [None]
    repo.store._connect = lambda: Connection(original(), mode[0], probe[0])
    reference = {}
    records = []
    profiles = []
    index_pages = {}
    fingerprint = application_digest(repo.store)
    for variant in ["baseline", "materialized", "indexed", "source_index", "leaf_proof"]:
        if variant == "indexed":
            with original() as c:
                indexes(c)
            index_pages = footprint(repo.store)
        if variant == "source_index":
            with original() as c:
                history_index(c)
            index_pages = footprint(repo.store)
        mode[0] = "materialized" if variant in {"indexed", "source_index"} else variant
        for repeat in range(repeats):
            for case in cases(repo):
                record, context = await query(repo, case)
                binding = record.pop("binding")
                if variant == "baseline" and repeat == 0:
                    reference[case[0]] = binding
                record.update(
                    variant=variant,
                    repeat=repeat,
                    exact_reference_equal=binding == reference[case[0]],
                )
                record["memory_binding_equal"] = (
                    binding["memories"] == reference[case[0]]["memories"]
                    and binding["state"]["memories"] == reference[case[0]]["state"]["memories"]
                )
                # History gate has an unchanged 250ms bound. Its availability
                # can vary even within baseline, and a source index can restore
                # more valid history. Preserve and report differences, never
                # relax the gate or shrink turns to force exact equality.
                record["history_reference_equal"] = (
                    binding["history"] == reference[case[0]]["history"]
                    and binding["state"]["history"] == reference[case[0]]["state"]["history"]
                )
                assert record["memory_binding_equal"], (size, variant, case[0], "memory mismatch")
                check_start = time.perf_counter()
                record["final_context_valid"] = await repo.memory.context_valid(
                    case[3], repo.ids["private"], context
                )
                record["final_check_ms"] = (time.perf_counter() - check_start) * 1000
                records.append(record)
        # Separate observed SQL profile; never use it as the latency sample.
        p = Probe()
        probe[0] = p
        start = time.perf_counter()
        record, context = await query(repo, cases(repo)[0])
        ledger = await freeze_and_persist(repo, context)
        profiles.append(
            {
                "variant": variant,
                "public_prepare_ms": record["ms"],
                "observed_total_ms": (time.perf_counter() - start) * 1000,
                "sql_calls": dict(p.calls),
                "inclusive_execute_ms": dict(p.sql_ms),
                "original_callback_calls": p.callback_calls,
                "leaf_sql_proofs_counted": p.leaf_proofs,
                "original_callback_inclusive_ms": p.callback_ms,
                "plans": p.plans,
                "ledger": ledger,
            }
        )
        probe[0] = None
        print(size, variant, "complete", flush=True)
    assert application_digest(repo.store) == fingerprint
    mode[0] = "leaf_proof"
    concurrent = await asyncio.gather(*(query(repo, cases(repo)[0]) for _ in range(4)))
    assert all(r[0]["binding"] == reference["m4b-wide"] for r in concurrent)
    ready = threading.Event()

    def hold_writer():
        with original() as c:
            c.execute("BEGIN IMMEDIATE")
            ready.set()
            time.sleep(0.05)
            c.rollback()

    thread = threading.Thread(target=hold_writer)
    thread.start()
    await asyncio.to_thread(ready.wait)
    held, _ = await query(repo, cases(repo)[1])
    await asyncio.to_thread(thread.join)
    assert application_digest(repo.store) == fingerprint
    repo.store._connect = original
    writes = fts_write_experiment(repo.store)
    groups = {}
    for variant in ["baseline", "materialized", "indexed", "source_index", "leaf_proof"]:
        selected = [r for r in records if r["variant"] == variant]
        groups[variant] = {
            "overall": summary([r["ms"] for r in selected]),
            "per_case": {
                case[0]: summary([r["ms"] for r in selected if r["case"] == case[0]])
                for case in cases(repo)
            },
            "all_bindings_equal": all(r["exact_reference_equal"] for r in selected),
            "all_memory_bindings_equal": all(r["memory_binding_equal"] for r in selected),
            "history_binding_mismatches": sum(not r["history_reference_equal"] for r in selected),
            "final_gate_rejections": sum(not r["final_context_valid"] for r in selected),
        }
    import resource

    return {
        "size": size,
        "groups": groups,
        "records": records,
        "profiles": profiles,
        "experimental_index_pages": {k: v for k, v in index_pages.items() if k.startswith("lab_")},
        "concurrent_four": summary([r[0]["ms"] for r in concurrent]),
        "held_writer_reader": held,
        "read_state_unchanged": True,
        "fts_write_experiment": writes,
        "peak_process_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    }


async def run(args):
    frozen = manifest()
    rows = []
    for size in args.sizes:
        with tempfile.TemporaryDirectory(prefix="nianqing-m4b2-") as d:
            rows.append(await one(size, args.repeats, Path(d) / "scale.sqlite3"))
    assert frozen == manifest()
    result = {
        "stage": "M4-B2 isolated SQL ablations",
        "synthetic_only": True,
        "repeats": args.repeats,
        "source_manifest": frozen,
        "source_unchanged": True,
        "sizes": rows,
        "hardware": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
        },
        "production_SQL_changed": False,
        "production_schema_changed": False,
        "profile_note": "Observed execute/callback costs are inclusive and overlapping, not additive; profile separate from unobserved p50/p95. Final guard time is recorded separately from public prepare. History mismatches/rejections are reported without altering its existing 250ms budget.",
        "time_query_note": "Default prepare does not parse structured event/time/person selectors. Those cases measure the existing unchanged result, not new semantic support.",
        "no_real_QQ_paid_model_cloud": True,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--sizes", type=int, nargs="+", default=[1000, 10000, 100000])
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--output", type=Path, required=True)
    asyncio.run(run(p.parse_args()))


if __name__ == "__main__":
    main()
