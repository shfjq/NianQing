"""Temporary connection cache/mmap ablation after the frozen SQL experiment."""

import asyncio
import hashlib
import json
import resource
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from experiments.memory_m4b2.performance import (  # noqa:E402
    application_digest,
    cases,
    manifest,
    query,
    seed,
    summary,
)
from experiments.memory_m4b2.sql_lab import Connection, Probe, history_index, indexes  # noqa:E402


async def run():
    frozen = manifest()
    frozen[str(Path(__file__).relative_to(ROOT))] = hashlib.sha256(
        await asyncio.to_thread(Path(__file__).read_bytes)
    ).hexdigest()
    with tempfile.TemporaryDirectory(prefix="nianqing-m4b2-mmap-") as d:
        repo = await seed(Path(d) / "synthetic.sqlite3", 100000)
        original = repo.store._connect
        with original() as c:
            indexes(c)
            history_index(c)
        before = application_digest(repo.store)
        reference = {}
        results = []
        for name, mmap, cache in [
            ("default", 0, 0),
            ("mmap256", 268435456, 0),
            ("mmap512", 536870912, 0),
            ("cache64", 0, -65536),
            ("mmap512_cache64", 536870912, -65536),
        ]:
            actual = {}

            def connect(mmap=mmap, cache=cache, actual=actual):
                c = original()
                if mmap:
                    c.execute(f"PRAGMA mmap_size={mmap}")
                if cache:
                    c.execute(f"PRAGMA cache_size={cache}")
                actual["mmap_size"] = c.execute("PRAGMA mmap_size").fetchone()[0]
                actual["cache_size"] = c.execute("PRAGMA cache_size").fetchone()[0]
                return Connection(c, "leaf_proof")

            repo.store._connect = connect
            records = []
            for repeat in range(5):
                for case in cases(repo):
                    r, _ = await query(repo, case)
                    binding = r.pop("binding")
                    if name == "default" and repeat == 0:
                        reference[case[0]] = binding
                    r["exact_reference_equal"] = reference[case[0]] == binding
                    r["memory_binding_equal"] = (
                        reference[case[0]]["memories"] == binding["memories"]
                        and reference[case[0]]["state"]["memories"] == binding["state"]["memories"]
                    )
                    assert r["memory_binding_equal"]
                    r.update(repeat=repeat)
                    records.append(r)
            concurrent = await asyncio.gather(*(query(repo, cases(repo)[0]) for _ in range(4)))
            assert all(r["binding"] == reference["m4b-wide"] for r, _ in concurrent)
            results.append(
                {
                    "variant": name,
                    "settings": actual,
                    "overall": summary([r["ms"] for r in records]),
                    "per_case": {
                        case[0]: summary([r["ms"] for r in records if r["case"] == case[0]])
                        for case in cases(repo)
                    },
                    "records": records,
                    "concurrent_four": summary([r["ms"] for r, _ in concurrent]),
                    "peak_process_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                    "all_bindings_equal": all(r["exact_reference_equal"] for r in records),
                    "all_memory_bindings_equal": all(r["memory_binding_equal"] for r in records),
                }
            )
            print(name, results[-1]["overall"], flush=True)
        stage_profiles = []
        for stage in [
            "history_with_D2",
            "typed_episode_candidates",
            "typed_time_candidates",
            "typed_person_rank",
        ]:
            probe = Probe()
            repo.store._connect = lambda probe=probe: Connection(original(), "leaf_proof", probe)
            event = repo.request()
            start = time.perf_counter()
            if stage == "history_with_D2":
                result, _ = await query(repo, cases(repo)[-1])
                status = "legacy"
                count = result["history_messages"]
            elif stage == "typed_person_rank":
                result = await repo.memory.ranked_candidates(
                    repo.ids["owner"],
                    repo.ids["private"],
                    "",
                    subject_id=repo.ids["owner"],
                    request_event=event,
                    run_id=repo.run,
                )
                status = result["status"]
                count = len(result["items"])
            else:
                opts = (
                    {"episode_ids": (repo.aliases["exam"],)}
                    if stage == "typed_episode_candidates"
                    else {"since": "2026-11-01", "until": "2026-11-30"}
                )
                result = await repo.memory.candidates(
                    repo.ids["owner"],
                    repo.ids["private"],
                    "",
                    request_event=event,
                    run_id=repo.run,
                    **opts,
                )
                status = result["status"]
                count = len(result["items"])
            elapsed = (time.perf_counter() - start) * 1000
            repo.finish(event)
            stage_profiles.append(
                {
                    "stage": stage,
                    "instrumented_ms": elapsed,
                    "status": status,
                    "count": count,
                    "sql_calls": dict(probe.calls),
                    "inclusive_execute_ms": dict(probe.sql_ms),
                    "plans": probe.plans,
                }
            )
        assert application_digest(repo.store) == before
        for relative, digest in frozen.items():
            assert hashlib.sha256((ROOT / relative).read_bytes()).hexdigest() == digest
        report = {
            "synthetic_size": 100000,
            "production_changed": False,
            "source_state_unchanged": True,
            "results": results,
            "stage_profiles": stage_profiles,
            "source_manifest": frozen,
            "note": "Repeated temporary mmap/cache ablation; process RSS peak is cumulative, not per-arm isolated allocation. No result/ACL/version/limit changes. mmap capacities depend on build/OS and are not Windows qualification.",
        }
        await asyncio.to_thread(
            Path("docs/memory-v2/baselines/M4-B2-memory-tuning.json").write_text,
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        )


if __name__ == "__main__":
    asyncio.run(run())
