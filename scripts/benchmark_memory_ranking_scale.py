#!/usr/bin/env python3
"""M3-B local synthetic scale/SQL probes; NEVER opens a supplied/user database.

The temporary Schema-9 corpus uses real triggers/version capture. These are
performance and boundedness probes, not a replacement for relevance gold or a
claim about QQ, physical SSD, external providers, or production data.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import random
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from uuid import UUID

from benchmark_memory_candidates import ReadProbe, Repository, hardware, install_seed

try:
    import resource
except ImportError:  # Windows benchmark remains usable without another dependency.
    resource = None

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
IDENTITIES = {
    "owner": "qq:m3b-scale-owner",
    "other": "qq:m3b-scale-other",
    "private": "private:m3b-scale-owner",
    "group": "group:m3b-scale-room",
    "other_group": "group:m3b-scale-other-room",
}


class ScaleReadProbe(ReadProbe):
    """Capture only executed FTS statement shapes over this synthetic corpus."""

    def trace(self, sql):
        super().trace(sql)
        if sql.lstrip().startswith("--"):
            return
        for fragment, key in (
            ("memory_fts MATCH", "executed_fts_sql"),
            ("m.key LIKE 'episode-link:%'", "executed_event_link_sql"),
            ("r.event_time_precision", "executed_time_sql"),
        ):
            if fragment in sql:
                queries = self.metrics.setdefault(key, [])
                if sql not in queries and len(queries) < 8:
                    queries.append(sql)


def qident(name):
    return '"' + name.replace('"', '""') + '"'


def application_digest(store):
    """Stream deterministic rows; do not duplicate a 100k corpus in Python RAM."""
    digest = hashlib.sha256()
    with store._connect() as conn:
        tables = conn.execute(
            "SELECT name,sql FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
        for table in tables:
            name = table["name"]
            if name in {"events", "runs", "audit"} or name.startswith("sqlite_"):
                continue
            info = conn.execute(f"PRAGMA table_info({qident(name)})").fetchall()
            primary = sorted((row["pk"], row["name"]) for row in info if row["pk"])
            order = ",".join(qident(column) for _, column in primary) or "rowid"
            digest.update(name.encode())
            for row in conn.execute(f"SELECT * FROM {qident(name)} ORDER BY {order}"):
                digest.update(
                    json.dumps(tuple(row), ensure_ascii=False, default=str).encode() + b"\n"
                )
    return digest.hexdigest()


def read_metrics():
    return {
        "connections": 0,
        "read_transactions": 0,
        "sql_statements": 0,
        "write_statements": 0,
        "query_only_enabled": False,
        "query_only_at_close": False,
        "vm_steps_lower_bound": 0,
        "vm_interval": 0,
    }


def summary(values):
    ordered = sorted(values)
    return {
        "samples": len(values),
        "p50_ms": ordered[max(0, math.ceil(len(values) * 0.50) - 1)] if values else None,
        "p95_ms": ordered[max(0, math.ceil(len(values) * 0.95) - 1)] if values else None,
        "max_ms": max(values) if values else None,
        "percentile_method": "nearest rank",
    }


def case_summary(records, identifier):
    chosen = [record for record in records if record["id"] == identifier]
    return {
        **summary([record["elapsed_ms"] for record in chosen]),
        "status_counts": dict(Counter(record["status"] for record in chosen)),
        "returned_min": min(record["returned"] for record in chosen),
        "returned_max": max(record["returned"] for record in chosen),
        "max_initial_acl_checks": max(
            record["production_metrics"].get("acl_checks", 0) for record in chosen
        ),
        "max_initial_vm_steps": max(
            record["production_metrics"].get("vm_steps_sampled", 0) for record in chosen
        ),
    }


def manifest():
    paths = [
        *sorted((ROOT / "nianqing").glob("*.py")),
        ROOT / "scripts/benchmark_memory_candidates.py",
        Path(__file__).resolve(),
    ]
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def database_size(directory):
    return sum(p.stat().st_size for p in Path(directory).glob("scale.sqlite3*"))


def peak_rss_kib():
    if resource is None:
        return None
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return value / 1024 if sys.platform == "darwin" else value


async def corpus(path, size, seed):
    from nianqing.memory import tokenize
    from nianqing.memory_versions import capture
    from nianqing.storage import Storage

    install_seed(seed)
    repo = Repository(path, {"identities": IDENTITIES})

    def connect():
        connection = Storage._connect(repo.store)
        if repo.probe is not None:
            repo.probe["connections"] += 1
            return ScaleReadProbe(connection, repo.probe)
        return connection

    repo.store._connect = connect
    for spec in (
        {"alias": "person", "kind": "person", "key": "name", "content": "我叫林澈"},
        {"alias": "sparse", "key": "observatory", "content": "我喜欢在星港观测台预约望远镜"},
        {"alias": "acl_good", "key": "acl-good", "content": "我记录来源权限测试的星图"},
        {"alias": "drink", "key": "preference:饮品", "content": "我喜欢喝麦茶"},
        {"alias": "drink", "key": "preference:饮品", "content": "我现在喜欢喝咖啡"},
    ):
        await repo.put(spec)
    await repo.episodes(
        {
            "episodes": [
                {
                    "alias": "exam",
                    "topic": "星港天文考试",
                    "steps": [
                        {
                            "alias": "exam_start",
                            "content": "我准备参加天文考试",
                            "when": "2026-11-01",
                        },
                        {
                            "alias": "exam_end",
                            "content": "我的天文考试已经结束了",
                            "kind": "end",
                            "when": "2026-11-05",
                        },
                        {
                            "alias": "exam_result",
                            "content": "我的天文考试成绩公布了，得了90分",
                            "kind": "result",
                            "when": "2026-11-10",
                        },
                    ],
                }
            ],
            "links": [],
        }
    )
    rng = random.Random(seed + 1)
    at = "2026-10-01T00:00:00+00:00"
    with repo.store._connect() as conn:
        for person in (IDENTITIES["owner"], IDENTITIES["other"]):
            conn.execute("INSERT OR IGNORE INTO persons VALUES(?,?)", (person, at))
        current = conn.execute("SELECT count(*) FROM memories").fetchone()[0]
        for number in range(size - current):
            identifier = UUID(int=rng.getrandbits(128), version=4).hex
            event = f"m3b-scale-source-{number:06d}"
            owner, scope, status = IDENTITIES["owner"], IDENTITIES["private"], "generated"
            if number < 36:
                # Scope looks correct but the actual source is invalid; do NOT
                # filter after LIMIT. One accessible matching record already exists.
                content = f"我记录来源权限测试的星图编号 {number}"
                status = "model_failed"
            elif number % 10 == 0:
                owner = IDENTITIES["other"]
                content = f"我记录星港观测台预约编号 nqforeign{number}"
            elif number % 10 == 1:
                scope = IDENTITIES["other_group"]
                content = f"我记录星港观测台预约编号 nqotherscope{number}"
            else:
                # Deliberate broad, authorized astronomical matches make scan
                # budgets visible; not only empty/disjoint-token fast paths.
                content = f"我记录一次天文观测编号 nqscale{number:06d} {rng.getrandbits(48):012x}"
            conn.execute(
                "INSERT INTO events VALUES(?,?,?,?,?,?,?)",
                (event, scope, owner, status, at, at, repo.run),
            )
            conn.execute(
                "INSERT INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    identifier,
                    owner,
                    scope,
                    scope,
                    "knowledge",
                    f"noise:{number}",
                    content,
                    content,
                    event,
                    0.8,
                    "reported",
                    at,
                    at,
                    tokenize(content),
                ),
            )
            capture(conn, identifier, writer="memory.commit_turn", source_kind="user_direct")
        assert conn.execute("SELECT count(*) FROM memories").fetchone()[0] == size
    return repo


def plans(repo):
    """EXPLAIN only: a constant UDF chooses a plan, never authorizes data reads."""
    from nianqing.memory_evidence import WRITER, accessible
    from nianqing.memory_support import REASSESSMENT_WRITER

    with repo.store._connect() as conn:
        conn.create_function("nianqing_candidate_visible", 1, lambda _: 1)
        arguments = (IDENTITIES["owner"], IDENTITIES["private"], IDENTITIES["private"])
        keyword = (
            "SELECT m.id FROM memory_fts JOIN memories m ON m.id=memory_fts.memory_id "
            "WHERE memory_fts MATCH ? AND m.owner=? AND m.origin_scope=? "
            "AND m.scope IN (?, '@shared') AND nianqing_candidate_visible(m.id) "
            "ORDER BY bm25(memory_fts),m.id LIMIT ?"
        )
        return {
            "authorization_udf_placeholder_for_plan_only": True,
            "keyword": [
                tuple(r)
                for r in conn.execute("EXPLAIN QUERY PLAN " + keyword, ("星港", *arguments, 33))
            ],
            "reverse_dependency": [
                tuple(r)
                for r in conn.execute(
                    "EXPLAIN QUERY PLAN SELECT source_id FROM memory_links WHERE derived_id=?",
                    (repo.aliases["sparse"],),
                )
            ],
            "evidence_accessible": [
                tuple(row)
                for row in conn.execute(
                    "EXPLAIN QUERY PLAN "
                    + next(
                        value
                        for value in accessible.__code__.co_consts
                        if isinstance(value, str) and "WITH RECURSIVE sources" in value
                    ),
                    (repo.aliases["sparse"], WRITER, REASSESSMENT_WRITER),
                )
            ],
            "owner_scope": [
                tuple(r)
                for r in conn.execute(
                    "EXPLAIN QUERY PLAN SELECT id FROM memories WHERE owner=? AND origin_scope=? AND scope IN (?, '@shared') ORDER BY updated_at DESC,id LIMIT 33",
                    arguments,
                )
            ],
            "journal_mode": conn.execute("PRAGMA journal_mode").fetchone()[0],
            "busy_timeout_ms": conn.execute("PRAGMA busy_timeout").fetchone()[0],
        }


def executed_plans(repo, records, key="executed_fts_sql"):
    """Explain the actual SQL traced above; dummy UDFs are never executed."""
    statements = list(
        dict.fromkeys(sql for record in records for sql in record["sql_probe"].get(key, []))
    )[:8]
    result = []
    with repo.store._connect() as conn:
        conn.create_function("nianqing_candidate_visible", 1, lambda _: 1)
        conn.create_function("nianqing_candidate_time", 2, lambda *_: 1)
        for sql in statements:
            result.append(
                {
                    "sql": sql,
                    "plan": [tuple(row) for row in conn.execute("EXPLAIN QUERY PLAN " + sql)],
                }
            )
    return result


def cases(repo):
    return [
        {"id": "sparse_hit_with_unauthorized_competitors", "query": "星港预约"},
        {"id": "shared_subword_competition", "query": "星港观测台预约"},
        {"id": "expected_empty", "query": "翡翠考古计划"},
        {"id": "broad_authorized_topic", "query": "天文观测"},
        {"id": "invalid_source_before_limit", "query": "来源权限测试"},
        {"id": "explicit_person", "query": "", "subject_id": IDENTITIES["owner"]},
        {"id": "explicit_episode", "query": "考试结果", "episode_ids": (repo.aliases["exam"],)},
        {"id": "known_event_time", "query": "", "since": "2026-11-05", "until": "2026-11-05"},
        {"id": "explicit_history", "query": "以前的麦茶", "include_history": True},
    ]


async def invoke(repo, backend, case, event):
    options = {k: v for k, v in case.items() if k not in {"id", "query"}}
    if backend == "legacy":
        options["person_id"] = options.pop("subject_id", None)
        method = repo.memory.candidates
    else:
        method = repo.memory.ranked_candidates
    return await method(
        IDENTITIES["owner"],
        IDENTITIES["private"],
        case["query"],
        request_event=event,
        run_id=repo.run,
        limit=10,
        **options,
    )


def leakage(repo, response):
    violations = []
    with repo.store._connect() as conn:
        for item in response.get("items", []):
            row = conn.execute("SELECT * FROM memories WHERE id=?", (item["memory_id"],)).fetchone()
            source = (
                conn.execute("SELECT * FROM events WHERE id=?", (row["source_event"],)).fetchone()
                if row
                else None
            )
            if (
                row is None
                or row["owner"] != IDENTITIES["owner"]
                or row["origin_scope"] != IDENTITIES["private"]
                or row["scope"] not in {IDENTITIES["private"], "@shared"}
                or source is None
                or source["actor"] != IDENTITIES["owner"]
                or source["status"] != "generated"
            ):
                violations.append(item["memory_id"])
    return violations


async def measure(repo, backend, case, *, instrumented=False):
    event = repo.request()
    metrics = read_metrics() if instrumented else None
    repo.probe = metrics
    start = time.perf_counter_ns()
    try:
        response = await invoke(repo, backend, case, event)
    finally:
        elapsed = (time.perf_counter_ns() - start) / 1_000_000
        repo.probe = None
        repo.finish(event)
    violations = leakage(repo, response)
    assert not violations, violations
    if metrics is not None:
        assert metrics["write_statements"] == 0, metrics
    return {
        "id": case["id"],
        "status": response["status"],
        "elapsed_ms": elapsed,
        "returned": len(response.get("items", [])),
        "truncated": response.get("truncated"),
        "production_metrics": response.get("metrics", {}),
        "ranking_policy": response.get("ranking_policy"),
        "sql_probe": metrics,
        "scope_or_source_violations": violations,
    }


async def concurrency(repo, backend, count, *, instrumented=False):
    case = cases(repo)[0]
    events = [repo.request() for _ in range(count)]
    metrics = read_metrics() if instrumented else None
    repo.probe = metrics
    start = time.perf_counter_ns()
    try:
        results = await asyncio.gather(*(invoke(repo, backend, case, event) for event in events))
    finally:
        elapsed = (time.perf_counter_ns() - start) / 1_000_000
        repo.probe = None
        for event in events:
            repo.finish(event)
    if metrics is not None:
        assert metrics["write_statements"] == 0
    assert not any(leakage(repo, response) for response in results)
    return {
        "readers": count,
        "instrumented": instrumented,
        "wall_ms": elapsed,
        "statuses": dict(Counter(result["status"] for result in results)),
        "sql_probe": metrics,
        "definition": "Concurrent own SQLite connections; events claimed/finished outside probe; not external cloud concurrency.",
    }


async def reserved_writer(repo, backend):
    event = repo.request()
    conn = repo.store._connect()
    conn.execute("BEGIN IMMEDIATE")
    try:
        start = time.perf_counter_ns()
        response = await invoke(repo, backend, cases(repo)[0], event)
        elapsed = (time.perf_counter_ns() - start) / 1_000_000
    finally:
        conn.rollback()
        conn.close()
        repo.finish(event)
    assert not leakage(repo, response)
    return {
        "status": response["status"],
        "elapsed_ms": elapsed,
        "definition": "WAL reader while a separate synthetic connection holds BEGIN IMMEDIATE; no local writes performed. Elapsed includes scheduling/auth/SQL, not an isolated lock-wait measurement.",
    }


async def run(args):
    before_sources = manifest()
    scales = []
    from nianqing.memory import MemoryStore, tokenize

    tokenize("预热合成检索查询")
    if args.backend == "both" and not hasattr(MemoryStore, "ranked_candidates"):
        raise RuntimeError("ranked_candidates not implemented; use --backend legacy for baseline")
    backends = ("legacy",) if args.backend == "legacy" else ("legacy", "ranked")
    for size in args.sizes:
        print(f"Building isolated {size}-memory corpus", file=sys.stderr, flush=True)
        with tempfile.TemporaryDirectory(prefix=f"nianqing-m3b-{size}-") as temporary:
            start = time.perf_counter()
            repo = await corpus(Path(temporary) / "scale.sqlite3", size, args.seed)
            seeded_seconds = time.perf_counter() - start
            before_state = application_digest(repo.store)
            scale = {
                "memory_count": size,
                "seeded_seconds": seeded_seconds,
                "database_files_bytes": database_size(temporary),
                "query_plans": plans(repo),
                "backends": {},
            }
            for backend in backends:
                records = []
                for _ in range(args.repeats):
                    for case in cases(repo):
                        records.append(await measure(repo, backend, case))
                instrumented_records = [
                    await measure(repo, backend, case, instrumented=True) for case in cases(repo)
                ]
                scale["backends"][backend] = {
                    "latency": summary([r["elapsed_ms"] for r in records]),
                    "latency_available_response": summary(
                        [r["elapsed_ms"] for r in records if r["status"] == "available"]
                    ),
                    "latency_refused_or_budget_exhausted": summary(
                        [r["elapsed_ms"] for r in records if r["status"] != "available"]
                    ),
                    "status_counts": dict(Counter(r["status"] for r in records)),
                    "by_case": {
                        case["id"]: case_summary(records, case["id"]) for case in cases(repo)
                    },
                    "records": records,
                    "instrumented_records": instrumented_records,
                    "executed_keyword_plans": executed_plans(repo, instrumented_records),
                    "executed_event_link_plans": executed_plans(
                        repo, instrumented_records, "executed_event_link_sql"
                    ),
                    "executed_time_plans": executed_plans(
                        repo, instrumented_records, "executed_time_sql"
                    ),
                    "concurrent_readers": await concurrency(repo, backend, args.concurrent_readers),
                    "instrumented_concurrent_readers": await concurrency(
                        repo, backend, args.concurrent_readers, instrumented=True
                    ),
                    "reserved_writer": await reserved_writer(repo, backend),
                }
            scale["application_state_unchanged"] = application_digest(repo.store) == before_state
            assert scale["application_state_unchanged"]
            scale["process_peak_rss_kib"] = peak_rss_kib()
            scales.append(scale)
    after_sources = manifest()
    report = {
        "stage": "Memory V2.1 M3-B synthetic scale benchmark",
        "source_label": args.source_label,
        "seed": args.seed,
        "repeats": args.repeats,
        "hardware": hardware(),
        "scales": scales,
        "source_manifest": before_sources,
        "source_manifest_unchanged_during_run": before_sources == after_sources,
        "measurement_limits": [
            "Only synthetic temporary SQLite databases; no QQ/provider/user data.",
            "Fixture UUIDs use the seeded existing benchmark helper only inside this process; noise IDs use seed+1; no source files are altered.",
            "Latency and primary concurrent throughput exclude ReadProbe; separate instrumented_records/concurrent probes carry observer overhead. OS caches not flushed.",
            "Broad-hit budget_exhausted is a safe bounded refusal, never scored as successful relevance/empty result.",
            "Available-response latency is reported separately from refusals; available is not a gold-quality correctness verdict.",
            "RSS is the process high-water mark including imports/seeding/previous scales, not per-query allocations.",
            "No persistent query cache or identity merge; EXPLAIN placeholder UDF is never used to execute authorized results.",
            "Harness events/runs/audit excluded from application fingerprint; all retrieval SQL writes must be zero.",
            "No actual Windows/SSD, real AstrBot/QQ or external-service qualification is implied.",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(
        json.dumps(
            {
                "output": str(args.output),
                "sizes": args.sizes,
                "sources_unchanged": report["source_manifest_unchanged_during_run"],
            }
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="+", type=int, default=[1000, 10000])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--seed", type=int, default=932875)
    parser.add_argument("--backend", choices=("legacy", "both"), default="both")
    parser.add_argument("--source-label", default="current_working_tree")
    parser.add_argument("--concurrent-readers", type=int, default=8)
    parser.add_argument("--output", type=Path, default=Path("/tmp/nianqing-m3b-scale.json"))
    args = parser.parse_args()
    if (
        any(not 1000 <= size <= 100000 for size in args.sizes)
        or not 1 <= args.repeats <= 10
        or not 1 <= args.concurrent_readers <= 8
    ):
        parser.error("sizes must be 1k..100k, repeats 1..10, concurrent readers 1..8")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
