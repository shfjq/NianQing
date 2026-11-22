"""Same-environment M4-B3 synthetic SQL proof/FTS experiments.

All databases are created in TemporaryDirectory. No existing DB path, service,
model or account is accepted. Original gold/reports are never modified.
"""

# ruff: noqa: E402

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import platform
import resource
import sqlite3
import sys
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from experiments.memory_m4b2.performance import (  # noqa:E402
    cases,
    footprint,
    freeze_and_persist,
    seed,
    summary,
)
from experiments.memory_m4b2.sql_lab import (
    Connection as B2Connection,
)  # noqa:E402
from experiments.memory_m4b2.sql_lab import (
    Probe,
    history_index,
    indexes,
)
from experiments.memory_m4b3.sql_lab import Connection  # noqa:E402
from experiments.memory_m4b3.stable_fts import install as install_fts  # noqa:E402
from nianqing.memory import MemoryContextChanged  # noqa:E402
from scripts.benchmark_memory_ranking_scale import application_digest  # noqa:E402


def manifest():
    paths = [
        *sorted((ROOT / "nianqing").glob("*.py")),
        *sorted(Path(__file__).parent.glob("*.py")),
        ROOT / "experiments/memory_m4b2/performance.py",
        ROOT / "experiments/memory_m4b2/sql_lab.py",
        ROOT / "experiments/memory_lifecycle_m4b/storage_probe.py",
        ROOT / "experiments/memory_lifecycle_m4b/spec.json",
        ROOT / "scripts/benchmark_memory_ranking_scale.py",
        ROOT / "scripts/benchmark_memory_candidates.py",
        ROOT / "pyproject.toml",
        ROOT / "uv.lock",
        ROOT / "main.py",
        ROOT / "_conf_schema.json",
    ]
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def save(output, report):
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix(output.suffix + ".new")
    with temp.open("w") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    temp.replace(output)


async def request(repo, case):
    name, text, turns, owner = case
    start = time.perf_counter()
    try:
        context = await repo.memory.prepare(
            owner, repo.ids["private"], text, turns=turns, fuse=False
        )
    except MemoryContextChanged:
        return (
            {
                "case": name,
                "status": "safe_rejected",
                "ms": (time.perf_counter() - start) * 1000,
                "facts": None,
                "history_messages": None,
            },
            None,
            None,
        )
    elapsed = (time.perf_counter() - start) * 1000
    binding = {
        "memories": context.memories,
        "history": context.history,
        "state": context.recall_state,
    }
    return (
        {
            "case": name,
            "status": "available",
            "ms": elapsed,
            "facts": len(context.memories),
            "history_messages": len(context.history),
        },
        context,
        binding,
    )


def verified_rows(rows, expected):
    """A fast result is ineligible if ANY input/history/state binding changed."""
    return len(rows) == expected and all(
        r["status"] == "available"
        and r.get("memory_binding_equal") is True
        and r.get("same_input_binding_equal") is True
        and r.get("final_valid") is True
        for r in rows
    )


def evict_file_pages(path):
    # File-local advisory request, never /proc/sys/vm/drop_caches or mmap tuning.
    if not hasattr(os, "posix_fadvise") or not hasattr(os, "POSIX_FADV_DONTNEED"):
        return {"requested": False, "physical_cold_verified": False, "reason": "unsupported"}
    fd = os.open(path, os.O_RDONLY)
    try:
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
    finally:
        os.close(fd)
    return {
        "requested": True,
        "physical_cold_verified": False,
        "reason": "OS advisory only; temp filesystem/storage may retain pages",
    }


def trigger_trials(store):
    with store._connect() as c:
        ids = [r[0] for r in c.execute("SELECT id FROM memories ORDER BY id LIMIT 50")]

        def trial():
            records = []
            c.execute("SAVEPOINT triggers")
            try:
                for mid in ids:
                    start = time.perf_counter()
                    c.execute("UPDATE memories SET tokens=tokens WHERE id=?", (mid,))
                    records.append((time.perf_counter() - start) * 1000)
            finally:
                c.execute("ROLLBACK TO triggers")
                c.execute("RELEASE triggers")
            return summary(records)

        old_plan = [
            tuple(r)
            for r in c.execute(
                "EXPLAIN QUERY PLAN DELETE FROM memory_fts WHERE memory_id=?", (ids[0],)
            )
        ]
        before = trial()
        start = time.perf_counter()
        c.execute("BEGIN IMMEDIATE")
        install_fts(c)
        c.commit()
        install_ms = (time.perf_counter() - start) * 1000
        after = trial()
        mismatches = c.execute(
            "SELECT count(*) FROM memories m LEFT JOIN lab_fts_docids d ON d.memory_id=m.id LEFT JOIN memory_fts f ON f.rowid=d.doc_id WHERE f.memory_id IS NOT m.id OR f.tokens IS NOT m.tokens"
        ).fetchone()[0]
        assert mismatches == 0
        return {
            "old_trigger": before,
            "old_delete_plan": old_plan,
            "stable_delete_plan": [
                tuple(r)
                for r in c.execute(
                    "EXPLAIN QUERY PLAN DELETE FROM memory_fts WHERE rowid=(SELECT doc_id FROM lab_fts_docids WHERE memory_id=?)",
                    (ids[0],),
                )
            ],
            "stable_docid_trigger": after,
            "install_ms": install_ms,
            "mapping_mismatches": mismatches,
            "temporary_only": True,
            "production_qualification": "NOT_QUALIFIED: new table/triggers need independent migration/privacy/recovery registry review",
        }


async def one(size, repeats):
    with tempfile.TemporaryDirectory(prefix="nianqing-m4b3-formal-") as d:
        repo = await seed(Path(d) / "scale.sqlite3", size)
        original = repo.store._connect
        mode = ["original"]
        probe = [None]

        def connect():
            c = original()
            if mode[0] == "b2_leaf":
                return B2Connection(c, "leaf_proof", probe[0])
            if mode[0] == "batch_join":
                return Connection(c, "join", probe[0])
            return B2Connection(c, "baseline", probe[0])

        repo.store._connect = connect
        before = application_digest(repo.store)
        references = {}
        indexed_references = {}
        samples = []
        profiles = []
        cold = []
        idx = {}
        for variant in ["original", "b2_leaf", "batch_join"]:
            mode[0] = variant
            if variant == "b2_leaf":
                with original() as c:
                    indexes(c)
                    history_index(c)
                idx = {k: v for k, v in footprint(repo.store).items() if k.startswith("lab_")}
            # One common, unscored warmup per case. No source/state mutations.
            for case in cases(repo):
                await request(repo, case)
            for repeat in range(repeats):
                for case in cases(repo):
                    r, context, b = await request(repo, case)
                    r.update(variant=variant, repeat=repeat)
                    if b is not None:
                        if variant == "original" and case[0] not in references:
                            references[case[0]] = b
                        ref = references.get(case[0])
                        r["memory_binding_equal"] = (
                            None
                            if ref is None
                            else (
                                b["memories"] == ref["memories"]
                                and b["state"]["memories"] == ref["state"]["memories"]
                            )
                        )
                        r["history_binding_equal"] = (
                            None
                            if ref is None
                            else (
                                b["history"] == ref["history"]
                                and b["state"]["history"] == ref["state"]["history"]
                            )
                        )
                        if ref is not None:
                            assert r["memory_binding_equal"], (size, variant, case[0])
                        start = time.perf_counter()
                        r["final_valid"] = await repo.memory.context_valid(
                            case[3], repo.ids["private"], context
                        )
                        r["extra_recheck_ms"] = (time.perf_counter() - start) * 1000
                        if (
                            variant == "b2_leaf"
                            and r["final_valid"]
                            and case[0] not in indexed_references
                        ):
                            indexed_references[case[0]] = b
                        comparable = (
                            references.get(case[0])
                            if variant == "original"
                            else indexed_references.get(case[0])
                        )
                        r["same_input_binding_equal"] = (
                            None if comparable is None else b == comparable
                        )
                        r["equivalence_reference"] = (
                            "unindexed_original"
                            if variant == "original"
                            else "indexed_B2_same_inputs"
                        )
                    samples.append(r)
            p = Probe()
            probe[0] = p
            r, context, _ = await request(repo, cases(repo)[0])
            ledger = None if context is None else await freeze_and_persist(repo, context)
            profiles.append(
                {
                    "variant": variant,
                    "status": r["status"],
                    "instrumented_ms": r["ms"],
                    "sql_calls": dict(p.calls),
                    "inclusive_sql_execute_ms": dict(p.sql_ms),
                    "original_callback_calls": p.callback_calls,
                    "leaf_proof_accepts_counted": p.leaf_proofs,
                    "callback_inclusive_ms": p.callback_ms,
                    "plans": p.plans,
                    "ledger": ledger,
                }
            )
            probe[0] = None
            # Close transactions first; advisory eviction is only our own file.
            for case in (cases(repo)[0], cases(repo)[-1], cases(repo)[3]):
                with original() as c:
                    checkpoint = c.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                    assert checkpoint[0] == 0
                eviction = evict_file_pages(repo.store.path)
                r, _, b = await request(repo, case)
                r.update(variant=variant, eviction=eviction)
                if b is not None and case[0] in references:
                    r["memory_binding_equal"] = b["memories"] == references[case[0]]["memories"]
                    assert r["memory_binding_equal"]
                    comparable = (
                        references.get(case[0])
                        if variant == "original"
                        else indexed_references.get(case[0])
                    )
                    r["same_input_binding_equal"] = None if comparable is None else b == comparable
                cold.append(r)
            print(size, variant, "complete", flush=True)
        assert application_digest(repo.store) == before
        # Real structured read-only APIs, separate from legacy prepare text
        # probes. Budget exhaustion remains refusal, not a fast empty success.
        structured = []
        for stage in ["person", "event", "time", "other_person"]:
            actor = repo.ids["other"] if stage == "other_person" else repo.ids["owner"]
            event = repo.request(owner=actor, scope=repo.ids["private"])
            opts = (
                {"person_id": actor}
                if stage in {"person", "other_person"}
                else {"episode_ids": (repo.aliases["exam"],)}
                if stage == "event"
                else {"since": "2026-11-01", "until": "2026-11-30"}
            )
            start = time.perf_counter()
            response = await repo.memory.candidates(
                actor, repo.ids["private"], "", request_event=event, run_id=repo.run, **opts
            )
            elapsed = (time.perf_counter() - start) * 1000
            repo.finish(event)
            structured.append(
                {
                    "stage": stage,
                    "status": response["status"],
                    "ms": elapsed,
                    "returned": len(response["items"]),
                    "metrics": response.get("metrics"),
                    "item_states": dict(Counter(i["status"] for i in response["items"])),
                }
            )
        assert application_digest(repo.store) == before
        mode[0] = "batch_join"
        concurrent = await asyncio.gather(*(request(repo, cases(repo)[0]) for _ in range(4)))
        for _r, _, b in concurrent:
            if b is not None and "m4b-wide" in indexed_references:
                assert b == indexed_references["m4b-wide"]
        ready = threading.Event()

        def writer():
            with original() as c:
                c.execute("BEGIN IMMEDIATE")
                ready.set()
                time.sleep(0.05)
                c.rollback()

        t = threading.Thread(target=writer)
        t.start()
        await asyncio.to_thread(ready.wait)
        held, _, _ = await request(repo, cases(repo)[1])
        await asyncio.to_thread(t.join)
        assert application_digest(repo.store) == before
        # Functional trigger experiment comes AFTER all latency/read-state checks.
        repo.store._connect = original
        writes = trigger_trials(repo.store)
        groups = {}
        for variant in ["original", "b2_leaf", "batch_join"]:
            selected = [r for r in samples if r["variant"] == variant]
            available = [r for r in selected if r["status"] == "available"]
            groups[variant] = {
                "statuses": dict(Counter(r["status"] for r in selected)),
                "available_only": summary([r["ms"] for r in available]),
                "all_requests": summary([r["ms"] for r in selected]),
                "per_case": {
                    case[0]: {
                        "latency": summary([r["ms"] for r in available if r["case"] == case[0]]),
                        "statuses": dict(
                            Counter(r["status"] for r in selected if r["case"] == case[0])
                        ),
                    }
                    for case in cases(repo)
                },
                "all_memory_bindings_equal": all(
                    r.get("memory_binding_equal") is True for r in available
                ),
                "same_input_binding_mismatches": sum(
                    r.get("same_input_binding_equal") is not True for r in available
                ),
                "history_differences": sum(
                    r.get("history_binding_equal") is False for r in available
                ),
                "extra_recheck_rejections": sum(not r["final_valid"] for r in available),
            }
        target = groups["batch_join"]
        reference_verified = (
            verified_rows([r for r in samples if r["variant"] == "b2_leaf"], 10 * repeats)
            and len(indexed_references) == 10
        )
        single_complete = reference_verified and verified_rows(
            [r for r in samples if r["variant"] == "batch_join"], 10 * repeats
        )
        target["observation_750ms"] = {
            "all_required_requests_available_and_verified": single_complete,
            "indexed_B2_reference_verified_and_stable": reference_verified,
            "overall_p95_met": bool(single_complete and target["available_only"]["p95_ms"] <= 750),
            "every_required_case_p95_met": bool(
                single_complete
                and all(
                    v["latency"]["p95_ms"] is not None and v["latency"]["p95_ms"] <= 750
                    for v in target["per_case"].values()
                )
            ),
            "production_qualified": False,
        }
        return {
            "size": size,
            "groups": groups,
            "samples": samples,
            "structured_read_only_APIs": structured,
            "profiles": profiles,
            "file_advisory_cold_samples": cold,
            "temporary_index_bytes": idx,
            "read_state_fingerprint_unchanged": True,
            "source_fingerprint": before,
            "concurrent_four": {
                "statuses": dict(Counter(r["status"] for r, _, _ in concurrent)),
                "latency": summary([r["ms"] for r, _, _ in concurrent]),
            },
            "held_write_transaction_read": held,
            "stable_docid_trigger_experiment": writes,
            "peak_process_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        }


async def run(args):
    frozen = manifest()
    report = {
        "stage": "M4-B3 isolated SQL/performance",
        "status": "running",
        "source_manifest": frozen,
        "sizes": [],
        "repeats": args.repeats,
        "hardware": {
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
            "platform": platform.platform(),
        },
        "no_production_SQL_schema_migration": True,
        "no_mmap_or_cache_configuration": True,
        "no_QQ_model_cloud_hardware": True,
        "notes": [
            "p50/p95 include public prepare and its existing validation; extra recheck measured separately.",
            "SQLite callbacks/root execute timing overlaps and is inclusive; do not sum.",
            "Safe refusals are not fast empty successes. Available-only metrics require status counts.",
            "File-local fadvise is advisory, not verified physical cold cache or Windows/SSD qualification.",
            "Original source event request bookkeeping excluded from business-state fingerprint.",
        ],
    }
    save(args.output, report)
    try:
        for size in args.sizes:
            report["sizes"].append(await one(size, args.repeats))
            save(args.output, report)
        assert frozen == manifest(), "Source changed during benchmark; no qualification claimed"
        report["status"] = "completed"
        report["source_unchanged"] = True
    except BaseException as exc:
        report["status"] = "incomplete"
        report["error_type"] = type(exc).__name__
        save(args.output, report)
        raise
    save(args.output, report)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--sizes", type=int, nargs="+", default=[1000, 10000, 100000])
    p.add_argument("--repeats", type=int, default=5)
    p.add_argument(
        "--output", type=Path, default=Path(__file__).parent / "results/performance.json"
    )
    asyncio.run(run(p.parse_args()))
