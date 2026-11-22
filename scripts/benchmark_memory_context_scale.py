#!/usr/bin/env python3
"""M3-C local synthetic prepare latency/RSS, reusing the frozen M3-B scale fixture."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib
import json
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
scale = importlib.import_module("scripts.benchmark_memory_ranking_scale")


def manifest():
    return {
        str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(
            [
                *(ROOT / "nianqing").glob("*.py"),
                Path(__file__),
                ROOT / "scripts/benchmark_memory_ranking_scale.py",
            ]
        )
    }


def footprint(directory, size):
    return sum(p.stat().st_size for p in Path(directory).glob(f"synthetic-{size}.sqlite3*"))


async def measure(repo, query, *, rank, compress):
    from nianqing.context_codec import decode
    from nianqing.memory_context import HEADER

    event = repo.request()
    start = time.perf_counter()
    context = await repo.memory.prepare(
        repo.ids["owner"],
        repo.ids["private"],
        query,
        limit=20,
        turns=0,
        request_event=event,
        run_id=repo.run,
        fuse=True,
        rank=rank,
        compact=True,
        compress=compress,
    )
    elapsed = (time.perf_counter() - start) * 1000
    violations = []
    if len(context.memory_prompt) > 12000:
        violations.append("character_budget")
    if context.retrieval.get("assembly"):
        document = decode(json.loads(context.memory_prompt[len(HEADER) :]))
        with repo.store._connect() as conn:
            for ref in document["sources"]:
                row = conn.execute(
                    "SELECT owner,origin_scope,source_event FROM memories WHERE id=?",
                    (ref["memory_id"],),
                ).fetchone()
                if row is None or row[0] != repo.ids["owner"] or row[1] != repo.ids["private"]:
                    violations.append("identity_or_scope")
    repo.finish(event)
    return {
        "elapsed_ms": elapsed,
        "status": context.retrieval["status"],
        "reason": context.retrieval.get("reason"),
        "characters": len(context.memory_prompt),
        "metrics": context.retrieval.get("metrics"),
        "violations": violations,
    }


async def run(args):
    from nianqing.config import Settings

    before = manifest()
    sizes = []
    with tempfile.TemporaryDirectory(prefix="nianqing-m3c-scale-") as directory:
        for size in args.sizes:
            repo = await scale.corpus(Path(directory) / f"synthetic-{size}.sqlite3", size, 373703)
            repo.memory.settings = Settings(memory_fusion_max_chars=12000)
            before_state = scale.application_digest(repo.store)
            queries = [
                ("sparse", "星港观测台预约"),
                ("broad", "天文观测"),
                ("empty", "翡翠考古计划"),
                ("event", "事件 " + repo.aliases["exam"]),
            ]
            records = []
            for rank in (False, True):
                for compress in (False, True):
                    for repeat in range(args.repeats):
                        for name, query in queries:
                            record = await measure(repo, query, rank=rank, compress=compress)
                            records.append(
                                {
                                    "case": name,
                                    "rank": rank,
                                    "compress": compress,
                                    "repeat": repeat,
                                    **record,
                                }
                            )
            concurrent = await asyncio.gather(
                *[measure(repo, "星港观测台预约", rank=True, compress=True) for _ in range(8)]
            )
            after_state = scale.application_digest(repo.store)
            groups = {}
            for rank in (False, True):
                for compress in (False, True):
                    rows = [r for r in records if (r["rank"], r["compress"]) == (rank, compress)]
                    successful = [r["elapsed_ms"] for r in rows if r["status"] == "fused"]
                    refused = [r["elapsed_ms"] for r in rows if r["status"] != "fused"]
                    groups[
                        f"{'ranked' if rank else 'candidates'}-{'packed' if compress else 'raw'}"
                    ] = {
                        "statuses": dict(Counter(r["status"] for r in rows)),
                        "available_latency": scale.summary(successful),
                        "refused_latency": scale.summary(refused),
                    }
            sizes.append(
                {
                    "memory_count": size,
                    "groups": groups,
                    "records": records,
                    "concurrent_readers": 8,
                    "concurrent_statuses": dict(Counter(r["status"] for r in concurrent)),
                    "concurrent_records": concurrent,
                    "state_unchanged": before_state == after_state,
                    "process_peak_rss_kib": scale.peak_rss_kib(),
                    "database_files_bytes": footprint(directory, size),
                }
            )
            print(f"Completed synthetic scale {size}", flush=True)
    return {
        "stage": "M3-C",
        "synthetic_only": True,
        "repeats": args.repeats,
        "hardware": scale.hardware(),
        "source_manifest": before,
        "source_unchanged": before == manifest(),
        "sizes": sizes,
        "limits": [
            "Four local query types, no real QQ/model/Windows/SSD acceptance.",
            "Prepare latency includes actual candidate search, selector, encoding and rechecks; no SQL observer.",
            "RSS is process peak including seeding/imports, not per-query delta.",
            "Actual context bodies are only candidate inputs; no legacy fact supplementation masks rank misses.",
            "Budget failures are recorded separately from successful empty results; no unsafe retry.",
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", nargs="+", type=int, default=[1000, 10000, 100000])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path, default=Path("/tmp/nianqing-m3c-scale.json"))
    args = parser.parse_args()
    if any(not 1000 <= n <= 100000 for n in args.sizes) or not 1 <= args.repeats <= 5:
        parser.error("sizes 1000..100000, repeats 1..5")
    report = asyncio.run(run(args))
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    if not report["source_unchanged"] or any(
        not s["state_unchanged"]
        or any(r["violations"] for r in s["records"] + s["concurrent_records"])
        for s in report["sizes"]
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
