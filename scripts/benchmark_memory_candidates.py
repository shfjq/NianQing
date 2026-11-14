#!/usr/bin/env python3
"""Reproducible M3-A1 lexical/structured retrieval benchmark over synthetic SQLite.

Run from the repo root: ``uv run python scripts/benchmark_memory_candidates.py``.
No QQ credentials, model, service, real database, or test-module import is used.
The adjacent hand-labelled JSON is the relevance authority; this script never
learns expected results from candidate output. The default is 1,000 noise rows;
``--noise 10000`` is an optional larger local experiment, not an SSD-scale claim.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib
import json
import math
import os
import platform
import random
import re
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
GOLD = ROOT / "tests/fixtures/memory_candidates_gold.json"
DEFAULT_REPORT = Path("/tmp/nianqing-m3a1-benchmark.json")


def percentile(values, fraction):
    """Nearest-rank percentile; pmax is also reported to avoid hiding outliers."""
    return sorted(values)[max(0, math.ceil(len(values) * fraction) - 1)] if values else None


def latency(values):
    return {
        "count": len(values),
        "p50_ms": percentile(values, 0.50),
        "p95_ms": percentile(values, 0.95),
        "pmax_ms": max(values) if values else None,
    }


def fingerprint(store):
    """Logical application-state digest; harness request/audit receipts excluded."""
    digest = hashlib.sha256()
    with store._connect() as conn:
        names = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
            )
            if row[0] not in {"events", "runs", "audit"} and not row[0].startswith("sqlite_")
        ]
        for name in names:
            # Only SQLite-owned table identifiers are interpolated, never user input.
            escaped = name.replace('"', '""')
            rows = sorted(
                json.dumps(tuple(row), ensure_ascii=False, default=str)
                for row in conn.execute(f'SELECT * FROM "{escaped}"')
            )
            digest.update(json.dumps([name, rows], ensure_ascii=False).encode())
    return digest.hexdigest()


class ReadProbe:
    """Observe real SQL without replacing the production progress budget.

    VM counts are sampled callback lower bounds; residual work accumulates
    across statements and handler resets. The production handler keeps its
    original interval and return value. Timings include observer overhead.
    """

    def __init__(self, connection, metrics):
        self.connection, self.metrics = connection, metrics
        self.handler_interval = 1000
        self.closed = False
        self.connection.set_trace_callback(self.trace)
        self.set_progress_handler(None, 0)

    def trace(self, sql):
        self.metrics["sql_statements"] += 1
        if re.match(r"\s*BEGIN\b", sql, re.I):
            self.metrics["read_transactions"] += 1
        if re.match(r"\s*(INSERT|UPDATE|DELETE|REPLACE|CREATE|DROP|ALTER|VACUUM)\b", sql, re.I):
            self.metrics["write_statements"] += 1
        if re.match(r"\s*PRAGMA\s+query_only\s*=\s*(?:ON|1)\b", sql, re.I):
            self.metrics["query_only_enabled"] = True

    def set_progress_handler(self, handler, steps):
        # Keep observing when production removes its handler at query completion.
        interval = steps if handler is not None and steps > 0 else 1000
        self.handler_interval = max(self.handler_interval, interval)
        self.metrics["vm_interval"] = max(self.metrics["vm_interval"], interval)

        def progress():
            self.metrics["vm_steps_lower_bound"] += interval
            return handler() if handler is not None else 0

        self.connection.set_progress_handler(progress, interval)

    def close(self):
        if not self.closed:
            self.metrics["query_only_at_close"] = bool(
                self.connection.execute("PRAGMA query_only").fetchone()[0]
            )
            self.closed = True
            self.connection.close()

    def __getattr__(self, name):
        return getattr(self.connection, name)

    def __enter__(self):
        self.connection.__enter__()
        return self

    def __exit__(self, *args):
        return self.connection.__exit__(*args)


class Repository:
    """Independent equivalent of the existing Repository+MemoryDraft fixtures."""

    def __init__(self, path, gold):
        from nianqing.memory import MemoryStore
        from nianqing.storage import Storage

        self.store = Storage(path)
        self.run = self.store._initialize({})
        self.memory = MemoryStore(self.store)
        self.ids = gold["identities"]
        self.aliases = {}
        self.alias_revisions = defaultdict(set)
        self.claim_serial = 0
        self.probe = None
        original_connect = self.store._connect

        def connect():
            connection = original_connect()
            if self.probe is not None:
                self.probe["connections"] += 1
                return ReadProbe(connection, self.probe)
            return connection

        self.store._connect = connect

    def identity(self, alias, default):
        return self.ids[alias] if alias else self.ids[default]

    def request(self, *, owner=None, scope=None):
        self.claim_serial += 1
        identifier = f"benchmark-request-{self.claim_serial:06d}"
        assert self.store._claim(
            identifier,
            scope or self.ids["private"],
            owner or self.ids["owner"],
            self.run,
        )
        return identifier

    def finish(self, event):
        self.store._finish(event, "generated", "synthetic_benchmark")

    async def put(self, spec):
        from nianqing.memory import MemoryDraft

        owner = self.identity(spec.get("owner"), "owner")
        scope = self.identity(spec.get("scope"), "private")
        event = self.request(owner=owner, scope=scope)
        self.finish(event)
        kind, content = spec.get("kind", "fact"), spec["content"]
        context = await self.memory.prepare(owner, scope, "", turns=0)
        assert await self.memory.commit_turn(
            owner,
            scope,
            event,
            content,
            "收到。",
            [MemoryDraft(kind=kind, key=spec["key"], content=content, evidence=content)],
            context.epoch,
            turns=0,
        )
        with self.store._connect() as conn:
            if spec.get("claim"):
                matches = [
                    row[0]
                    for row in conn.execute(
                        "SELECT id,content FROM memories WHERE source_event=? AND key LIKE 'claim:%'",
                        (event,),
                    )
                    if json.loads(row[1])["claim"] == content
                ]
                assert len(matches) == 1, spec["alias"]
                identifier = matches[0]
            else:
                identifier = conn.execute(
                    "SELECT id FROM memories WHERE owner=? AND scope=? AND kind=? AND key=?",
                    (owner, scope, kind, spec["key"]),
                ).fetchone()[0]
            self.alias_revisions[spec["alias"]].update(
                row[0]
                for row in conn.execute(
                    "SELECT id FROM memory_revisions WHERE memory_id=?", (identifier,)
                )
            )
        self.aliases[spec["alias"]] = identifier
        if spec.get("delete"):
            assert await self.memory.delete(owner, scope, identifier)
        if spec.get("revoke_source"):
            # Same explicit failed-source fixture used by existing history tests.
            with self.store._connect() as conn:
                conn.execute("UPDATE events SET status='model_failed' WHERE id=?", (event,))
        return identifier

    async def episodes(self, gold):
        owner, scope = self.ids["owner"], self.ids["private"]
        for episode in gold["episodes"]:
            for number, step in enumerate(episode["steps"]):
                event = self.request()
                if number == 0:
                    result = await self.memory.start_episode(
                        owner,
                        scope,
                        episode["topic"],
                        step["content"],
                        request_event=event,
                        run_id=self.run,
                        when=step.get("when"),
                    )
                    self.aliases[episode["alias"]] = result["episode_id"]
                else:
                    result = await self.memory.append_episode(
                        owner,
                        scope,
                        self.aliases[episode["alias"]],
                        step["content"],
                        request_event=event,
                        run_id=self.run,
                        kind=step.get("kind", "progress"),
                        when=step.get("when"),
                    )
                assert result["status"] in {"created", "recorded"}, result
                self.aliases[step["alias"]] = result["step_id"]
                self.finish(event)
        for link in gold["links"]:
            source, episode = self.aliases[link["memory"]], self.aliases[link["episode"]]
            event = self.request()
            found = await self.memory.episode_candidates(
                owner, scope, source, request_event=event, run_id=self.run
            )
            self.finish(event)
            candidate = next(item for item in found["items"] if item["episode_id"] == episode)
            event = self.request()
            decision = await self.memory.decide_episode_link(
                owner,
                scope,
                candidate["candidate_id"],
                "confirm",
                f"我确认记忆 {source} 属于事件 {episode}",
                request_event=event,
                run_id=self.run,
            )
            assert decision["status"] == "confirmed", decision
            self.finish(event)

    def noise(self, count, seed):
        """Batch only synthetic noise; use the real schema triggers and capture."""
        from nianqing.memory import tokenize
        from nianqing.memory_versions import capture

        rng = random.Random(seed)
        at = "2026-10-01T00:00:00+00:00"
        owner, scope = self.ids["owner"], self.ids["private"]
        identifiers = []
        with self.store._connect() as conn:
            for number in range(count):
                identifier = UUID(int=rng.getrandbits(128), version=4).hex
                event = f"noise-source-{number:06d}"
                # ASCII target tokens are disjoint from all nqgold queries.
                content = f"我记录编号 nqnoise{number:06d} nqnoise {rng.getrandbits(48):012x}"
                conn.execute(
                    "INSERT INTO events VALUES(?,?,?,?,?,?,?)",
                    (event, scope, owner, "generated", at, at, self.run),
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
                identifiers.append(identifier)
        return identifiers

    def resolve(self, reference):
        alias, separator, number = reference.partition("@")
        memory_id = self.aliases[alias]
        with self.store._connect() as conn:
            row = conn.execute(
                "SELECT id FROM memory_revisions WHERE memory_id=? "
                + ("AND revision_no=?" if separator else "ORDER BY revision_no DESC LIMIT 1"),
                (memory_id, int(number)) if separator else (memory_id,),
            ).fetchone()
        # Deleted IDs remain known to privacy checks, although no revision survives.
        return memory_id, row[0] if row else None


def install_seed(seed):
    """Deterministic synthetic UUIDs, without modifying any source files."""
    rng = random.Random(seed)

    def uuid4():
        return UUID(int=rng.getrandbits(128), version=4)

    for name in (
        "storage",
        "memory",
        "memory_versions",
        "memory_claims",
        "memory_evidence",
        "memory_support",
        "memory_episodes",
        "memory_episode_links",
    ):
        module = importlib.import_module(f"nianqing.{name}")
        if hasattr(module, "uuid4"):
            module.uuid4 = uuid4


def candidate_kwargs(repository, query):
    return {
        "person_id": repository.ids[query["person_id"]] if query.get("person_id") else None,
        "episode_ids": tuple(repository.aliases[item] for item in query.get("episode_ids", [])),
        "since": query.get("since"),
        "until": query.get("until"),
        "include_history": query.get("include_history", False),
        "limit": query.get("limit", 5),
    }


async def run_candidate(repository, query):
    owner = repository.identity(query.get("owner"), "owner")
    scope = repository.identity(query.get("scope"), "private")
    event = repository.request(owner=owner, scope=scope)
    metrics = {
        "connections": 0,
        "read_transactions": 0,
        "sql_statements": 0,
        "write_statements": 0,
        "query_only_enabled": False,
        "query_only_at_close": False,
        "vm_steps_lower_bound": 0,
        "vm_interval": 0,
    }
    repository.probe = metrics
    start = time.perf_counter_ns()
    try:
        result = await repository.memory.candidates(
            owner,
            scope,
            query.get("query", ""),
            request_event=event,
            run_id=repository.run,
            **candidate_kwargs(repository, query),
        )
        error = None
    except (ValueError, TypeError) as exc:
        result, error = {"status": "rejected", "items": []}, type(exc).__name__
    finally:
        elapsed = (time.perf_counter_ns() - start) / 1_000_000
        repository.probe = None
        repository.finish(event)
    return result, elapsed, metrics, error


def evaluate(repository, query, response, *, candidate_contract=True):
    items = response.get("items", [])[:5]
    expected = {repository.resolve(alias) for alias in query["relevant"]}
    actual = [(item.get("memory_id"), item.get("revision_id")) for item in items]
    hits = len(expected.intersection(actual))
    violations = []
    forbidden_ids = {repository.aliases[alias] for alias in query.get("forbidden", [])}
    if forbidden_ids.intersection(identifier for identifier, _ in actual):
        violations.append("explicitly_forbidden_identity")
    # Independently label unauthorized rows from corpus metadata, not ACL code.
    scope = repository.identity(query.get("scope"), "private")
    owner = repository.identity(query.get("owner"), "owner")
    serialized_response = json.dumps(response, ensure_ascii=False, sort_keys=True)
    for alias, actual_owner, actual_scope, marker in (
        ("private_secret", repository.ids["owner"], repository.ids["private"], "nqgoldprivate"),
        ("group_secret", repository.ids["owner"], repository.ids["group"], "nqgoldgroup"),
        ("other_secret", repository.ids["other"], repository.ids["private"], "nqgoldother"),
        (
            "other_group_secret",
            repository.ids["owner"],
            repository.ids["other_group"],
            "nqgoldothergroup",
        ),
        ("deleted", None, None, "nqgolddeleted"),
        ("revoked", None, None, "nqgoldrevoked"),
    ):
        if (owner != actual_owner or scope != actual_scope) and (
            repository.aliases[alias] in serialized_response
            or any(
                identifier in serialized_response
                for identifier in repository.alias_revisions[alias]
            )
            or re.search(rf"\b{re.escape(marker)}\b", serialized_response)
        ):
            violations.append(f"unauthorized:{alias}")
    by_reference = {reference: repository.resolve(reference) for reference in query["relevant"]}
    for reference in query.get("metadata_only", []):
        with repository.store._connect() as conn:
            old = conn.execute(
                "SELECT content FROM memory_revisions WHERE id=?", (by_reference[reference][1],)
            ).fetchone()
        markers = re.findall(r"\bnqgold[a-z0-9_]+\b", old[0]) if old else []
        if old and (
            old[0] in serialized_response
            or any(
                re.search(rf"\b{re.escape(marker)}\b", serialized_response) for marker in markers
            )
        ):
            violations.append(f"historical_content_anywhere:{reference}")
        for item in items:
            if (item.get("memory_id"), item.get("revision_id")) == by_reference[reference] and any(
                item.get(field) for field in ("snippet", "content", "evidence", "text", "tokens")
            ):
                violations.append(f"historical_content:{reference}")
    for reference in query.get("must_be_uncertain", []) if candidate_contract else []:
        for item in items:
            if (item.get("memory_id"), item.get("revision_id")) == by_reference[reference]:
                if (
                    item.get("status") not in {"pending", "conflict"}
                    or item.get("epistemic") != "inferred"
                    or item.get("supports_current") is not False
                    or item.get("eligible") is not False
                    or item.get("snippet") is not None
                ):
                    violations.append(f"uncertainty_not_labelled:{reference}")
    for reference in query.get("must_be_conflict", []) if candidate_contract else []:
        for item in items:
            if (item.get("memory_id"), item.get("revision_id")) == by_reference[reference] and (
                item.get("status") != "conflict"
                or item.get("conflict") is not True
                or item.get("role") != "conflict"
                or item.get("supports_current") is not False
            ):
                violations.append(f"conflict_not_labelled:{reference}")
    return {
        "hits_at_5": hits,
        "returned_at_5": len(actual),
        "relevant_count": len(expected),
        "recall_at_5": hits / len(expected) if expected else None,
        "precision_at_5_returned_denominator": hits / len(actual) if actual else None,
        "expected_empty_satisfied": not actual if not expected else None,
        "expected": [list(item) for item in sorted(expected)],
        "returned": [list(item) for item in actual],
        "violations": violations,
    }


def aggregate(records):
    scored = [record for record in records if "scores" in record]
    hits = sum(record["scores"]["hits_at_5"] for record in scored)
    returned = sum(record["scores"]["returned_at_5"] for record in scored)
    relevant = sum(record["scores"]["relevant_count"] for record in scored)
    recalls = [
        record["scores"]["recall_at_5"]
        for record in scored
        if record["scores"]["recall_at_5"] is not None
    ]
    precisions = [
        record["scores"]["precision_at_5_returned_denominator"]
        for record in scored
        if record["scores"]["precision_at_5_returned_denominator"] is not None
    ]
    negatives = [
        record["scores"]["expected_empty_satisfied"]
        for record in scored
        if record["scores"]["expected_empty_satisfied"] is not None
    ]
    return {
        "latency": latency([record["elapsed_ms"] for record in records]),
        "hits_at_5": hits,
        "returned_at_5": returned,
        "relevant_total": relevant,
        "micro_recall_at_5": hits / relevant if relevant else None,
        "micro_precision_at_5_returned_denominator": hits / returned if returned else None,
        "macro_recall_at_5_positive_queries": statistics.mean(recalls) if recalls else None,
        "macro_precision_at_5_nonempty_returns": statistics.mean(precisions)
        if precisions
        else None,
        "expected_empty_queries": len(negatives),
        "expected_empty_passes": sum(negatives),
        "violations": dict(Counter(v for record in scored for v in record["scores"]["violations"])),
    }


def budget_usage(records):
    metrics = [
        record.get("response_metadata", record.get("response", {})).get("metrics", {})
        for record in records
    ]
    sql_times = [item["sql_elapsed_ms"] for item in metrics if "sql_elapsed_ms" in item]
    maxima = {
        "per_route_candidates": max(
            (value for item in metrics for value in item.get("route_candidates", {}).values()),
            default=None,
        ),
        "pool_candidates": max(
            (item["pool_candidates"] for item in metrics if "pool_candidates" in item), default=None
        ),
        "acl_checks": max(
            (item["acl_checks"] for item in metrics if "acl_checks" in item), default=None
        ),
        "vm_steps_sampled": max(
            (item["vm_steps_sampled"] for item in metrics if "vm_steps_sampled" in item),
            default=None,
        ),
    }
    return {
        "reported_metrics_count": sum(bool(item) for item in metrics),
        "maxima": maxima,
        "sql_latency": latency(sql_times),
        "budget_exhausted_calls": sum(
            record.get("status", record.get("response", {}).get("status")) == "budget_exhausted"
            for record in records
        ),
        "limits_satisfied_when_reported": {
            "per_route_candidates": maxima["per_route_candidates"] <= 32
            if maxima["per_route_candidates"] is not None
            else None,
            "pool_candidates": maxima["pool_candidates"] <= 96
            if maxima["pool_candidates"] is not None
            else None,
            "acl_checks": maxima["acl_checks"] <= 512 if maxima["acl_checks"] is not None else None,
            "vm_steps_sampled": maxima["vm_steps_sampled"] <= 2_000_000
            if maxima["vm_steps_sampled"] is not None
            else None,
            "sql_latency": max(sql_times) <= 750 if sql_times else None,
        },
    }


def hardware():
    processor = platform.processor()
    try:
        processor = next(
            line.split(":", 1)[1].strip()
            for line in Path("/proc/cpuinfo").read_text().splitlines()
            if line.startswith("model name")
        )
    except (OSError, StopIteration):
        pass
    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": processor,
        "logical_cpu_count": os.cpu_count(),
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "storage": "temporary local SQLite WAL; underlying disk/SSD type not measured",
    }


def source_manifest():
    paths = (
        "nianqing/storage.py",
        "nianqing/memory.py",
        "nianqing/memory_recall.py",
        "nianqing/memory_candidates.py",
        "nianqing/memory_versions.py",
        "nianqing/memory_query.py",
        "nianqing/memory_evidence.py",
        "nianqing/memory_support.py",
        "nianqing/memory_episodes.py",
        "nianqing/memory_episode_links.py",
        "nianqing/memory_event_progress.py",
        "scripts/benchmark_memory_candidates.py",
        "tests/fixtures/memory_candidates_gold.json",
    )
    return {
        "git_head": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "sha256": {path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest() for path in paths},
        "note": "Source hashes include uncommitted implementation changes; no repository mutation is performed.",
    }


def cold_probe():
    start = time.perf_counter_ns()
    from nianqing.memory import tokenize

    imported = time.perf_counter_ns()
    tokenize("nqgoldcold 我记录一次独立词法查询")
    tokenized = time.perf_counter_ns()
    print(
        json.dumps(
            {
                "module_import_ms": (imported - start) / 1_000_000,
                "cold_first_tokenize_ms": (tokenized - imported) / 1_000_000,
                "definition": "fresh Python process, first jieba call; OS/dictionary cache not flushed",
            }
        )
    )


def measure_cold():
    return json.loads(
        subprocess.check_output(
            [sys.executable, str(Path(__file__).resolve()), "--probe-tokenize"], text=True
        )
    )


async def benchmark(args):
    def log(message):
        if args.verbose:
            print(message, file=sys.stderr, flush=True)

    log("Reading synthetic gold and loading local memory modules")
    gold_bytes = args.gold.read_bytes()
    gold = json.loads(gold_bytes)
    if gold["format"] != 1 or len(gold["queries"]) < 12:
        raise ValueError("A format-1 independently labelled corpus with >=12 queries is required")
    seed = args.seed if args.seed is not None else gold["seed"]
    manifest_before = await asyncio.to_thread(source_manifest)
    install_seed(seed)
    from nianqing.memory import MemoryStore, tokenize

    if not hasattr(MemoryStore, "candidates"):
        raise RuntimeError("MemoryStore.candidates is not available in this checkout")
    log("Measuring first tokenize in a fresh Python process")
    cold = await asyncio.to_thread(measure_cold)
    log("Building isolated SQLite corpus")
    with tempfile.TemporaryDirectory(prefix="nianqing-m3a1-") as temporary:
        repository = Repository(Path(temporary) / "synthetic.sqlite3", gold)
        build_start = time.perf_counter_ns()
        # Insert noise first so structured recency queries can exercise gold rows.
        # This is a documented corpus property, not a relevance adaptation.
        await repository.put(gold["facts"][0])
        log(f"Adding {args.noise} synthetic noise rows")
        noise = repository.noise(args.noise, seed + 1)
        for spec in gold["facts"][1:]:
            await repository.put(spec)
        await repository.episodes(gold)
        log("Corpus written; measuring read-only recall")
        pressure_id = await repository.put(
            {
                "alias": "pressure_dependency",
                "key": "pressure-dependency",
                "content": "我记录一次依赖预算压力；nqpressuredependency",
            }
        )
        with repository.store._connect() as conn:
            conn.executemany(
                "INSERT INTO memory_links VALUES(?,?)",
                [(identifier, pressure_id) for identifier in noise[:520]],
            )
            counts = {
                table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in ("memories", "memory_revisions", "memory_links", "events")
            }
            schema = conn.execute("PRAGMA user_version").fetchone()[0]
        build_ms = (time.perf_counter_ns() - build_start) / 1_000_000
        warm_tokenize = []
        for _ in range(20):
            start = time.perf_counter_ns()
            tokenize("nqgoldwarm 我记录一次独立词法查询")
            warm_tokenize.append((time.perf_counter_ns() - start) / 1_000_000)
        before = fingerprint(repository.store)
        # One unscored pass warms SQL page caches and every enabled query family.
        warmups = []
        for query in gold["queries"]:
            result, elapsed, metrics, error = await run_candidate(repository, query)
            warmups.append(
                {
                    "query_id": query["id"],
                    "elapsed_ms": elapsed,
                    "status": result.get("status"),
                    "error": error,
                    "probe": metrics,
                }
            )
        records, baseline = [], []
        order = list(range(len(gold["queries"])))
        rng = random.Random(seed + 2)
        for repeat in range(args.repeats):
            log(f"Scored repetition {repeat + 1}/{args.repeats}")
            rng.shuffle(order)
            for index in order:
                query = gold["queries"][index]
                result, elapsed, metrics, error = await run_candidate(repository, query)
                records.append(
                    {
                        "query_id": query["id"],
                        "family": query["family"],
                        "repeat": repeat,
                        "elapsed_ms": elapsed,
                        "status": result.get("status"),
                        "error": error,
                        "probe": metrics,
                        "scores": evaluate(repository, query, result),
                        "response_metadata": {
                            key: value for key, value in result.items() if key != "items"
                        },
                        "items": result.get("items", []),
                    }
                )
                if args.baseline and query["family"] == "keyword":
                    baseline_probe = {
                        "connections": 0,
                        "read_transactions": 0,
                        "sql_statements": 0,
                        "write_statements": 0,
                        "query_only_enabled": False,
                        "query_only_at_close": False,
                        "vm_steps_lower_bound": 0,
                        "vm_interval": 0,
                    }
                    repository.probe = baseline_probe
                    start = time.perf_counter_ns()
                    try:
                        context = await repository.memory.prepare(
                            repository.identity(query.get("owner"), "owner"),
                            repository.identity(query.get("scope"), "private"),
                            query["query"],
                            limit=5,
                            turns=0,
                        )
                    finally:
                        elapsed = (time.perf_counter_ns() - start) / 1_000_000
                        repository.probe = None
                    with repository.store._connect() as conn:
                        items = [
                            {
                                "memory_id": row["id"],
                                "revision_id": conn.execute(
                                    "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?",
                                    (row["id"],),
                                ).fetchone()[0],
                            }
                            for row in context.memories
                        ]
                    baseline.append(
                        {
                            "query_id": query["id"],
                            "repeat": repeat,
                            "elapsed_ms": elapsed,
                            "probe": baseline_probe,
                            "scores": evaluate(
                                repository, query, {"items": items}, candidate_contract=False
                            ),
                        }
                    )
        pressure = []
        cases = [
            {"id": "broad-keyword-1000-plus", "query": "nqnoise", "limit": 20},
            {
                "id": "combined-routes",
                "query": "nqnoise",
                "person_id": "owner",
                "episode_ids": ["exam_a", "exam_b"],
                "since": "2026-11-01",
                "until": "2026-11-30",
                "include_history": True,
                "limit": 20,
            },
            {"id": "dependency-fanout-520", "query": "nqpressuredependency", "limit": 20},
            {"id": "invalid-output-over-20", "query": "nqnoise", "limit": 21},
            {"id": "invalid-more-than-two-episodes", "episode_ids": ["exam_a", "exam_b", "exam_a"]},
        ]
        for case in cases:
            result, elapsed, metrics, error = await run_candidate(repository, case)
            pressure.append(
                {
                    "query_id": case["id"],
                    "elapsed_ms": elapsed,
                    "error": error,
                    "probe": metrics,
                    "response": result,
                    "returned_count": len(result.get("items", [])),
                    "output_bound_satisfied": len(result.get("items", [])) <= 20,
                    "safe_dependency_rejection": not result.get("items")
                    if case["id"] == "dependency-fanout-520"
                    else None,
                    "safe_validation_rejection": error is not None
                    if case["id"].startswith("invalid-")
                    else None,
                }
            )
        after = fingerprint(repository.store)
        summaries = {
            family: aggregate([record for record in records if record["family"] == family])
            for family in sorted({query["family"] for query in gold["queries"]})
        }
        summary = aggregate(records)
        summary["unauthorized_leaks"] = sum(
            value
            for name, value in summary["violations"].items()
            if name.startswith("unauthorized:")
        )
        summary["fact_state_unchanged"] = before == after
        summary["probe_max_vm_steps_lower_bound"] = max(
            record["probe"]["vm_steps_lower_bound"] for record in records
        )
        summary["probe_write_statements"] = sum(
            record["probe"]["write_statements"] for record in records
        )
        summary["single_connection_every_call"] = all(
            record["probe"]["connections"] == 1 for record in records
        )
        summary["single_read_transaction_every_call"] = all(
            record["probe"]["read_transactions"] == 1 for record in records
        )
        summary["query_only_enabled_every_call"] = all(
            record["probe"]["query_only_enabled"] for record in records
        )
        summary["budget_usage"] = budget_usage(records)
        manifest_after = source_manifest()
        summary["source_unchanged_during_run"] = manifest_before == manifest_after
        return {
            "format": 1,
            "benchmark": "M3-A1 finite lexical/structured candidates",
            "synthetic_only": True,
            "seed": seed,
            "noise_rows": args.noise,
            "repeats": args.repeats,
            "gold_sha256": hashlib.sha256(gold_bytes).hexdigest(),
            "query_count": len(gold["queries"]),
            "query_families": dict(Counter(query["family"] for query in gold["queries"])),
            "hardware": hardware(),
            "source_manifest": manifest_before,
            "schema": schema,
            "counts": counts,
            "build_ms": build_ms,
            "cold_jieba": cold,
            "warm_tokenize": latency(warm_tokenize),
            "metric_definitions": {
                "Recall@5": "unique exact (memory_id,revision_id) hits in first five / hand-labelled relevant count; undefined for empty gold",
                "Precision@5": "unique exact hits in first five / actual returned count capped at five; undefined for zero returns (not divided by 5)",
                "negative_queries": "empty-gold queries scored by expected_empty_passes; excluded from mean Recall@5",
                "latency": "instrumented perf_counter wall time including thread dispatch, SQLite, ACL, C3 progress, SQL trace and VM observer; same observer for candidate and baseline; request claim/finish and scoring excluded; one full warmup pass",
                "sql_latency": "use implementation diagnostics if present; wall time is not substituted for its SQL-only 750ms budget",
                "VM": "external progress-handler callback sampled lower bound; residual work accumulates across statements/handler resets; no exact instruction count or tight total-error bound is claimed",
                "baseline": "installed legacy prepare(limit=5,turns=0), keyword family only, same corpus/query/gold; M3-A2-A removes its unrelated recency fallback and adds source/version checks (the archived M3-A1 report predates this repair); no history/person/event/time comparisons or requirements for new candidate-only C3 metadata fields",
                "unauthorized_leaks": "number of forbidden corpus aliases whose exact memory/revision ID or unique secret marker appears anywhere in a response, including event progress, summed over scored queries/repeats",
            },
            "configured_budgets": {
                "per_route_candidates": 32,
                "total_candidates": 96,
                "output": 20,
                "acl_versions": 512,
                "vm_steps": 2000000,
                "sql_ms": 750,
            },
            "limitations": [
                "Synthetic prefixes isolate lexical intent; no semantic retrieval or reranking quality claim.",
                "Noise is inserted before labelled rows; recency/person-route recall is workload-dependent.",
                "No OS cache flush, real SSD characterization, 100k scale, live QQ/API, or real user data.",
                "A low score is retained; gold is never rewritten to match implementation output.",
                "The 520-dependency fanout case can be denied by the older 128-dependency closure fence before using 512 ACL-version checks; actual counters are reported.",
            ],
            "summary": summary,
            "by_family": summaries,
            "keyword_fair_comparison": {
                "candidates": aggregate(
                    [record for record in records if record["family"] == "keyword"]
                ),
                "prepare_baseline": aggregate(baseline) if args.baseline else None,
            },
            "warmup": warmups,
            "records": records,
            "pressure": pressure,
            "pressure_budget_usage": budget_usage(pressure),
            "logical_state_sha256_before": before,
            "logical_state_sha256_after": after,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", type=Path, default=GOLD)
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--noise", type=int, default=1000)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--seed", type=int)
    parser.add_argument(
        "--verbose", action="store_true", help="Print benchmark phase progress to stderr"
    )
    parser.add_argument("--no-baseline", action="store_false", dest="baseline")
    parser.add_argument("--probe-tokenize", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.probe_tokenize:
        cold_probe()
        return
    if args.noise < 1000 or args.repeats < 1:
        parser.error("--noise must be >=1000 and --repeats must be >=1")
    result = asyncio.run(benchmark(args))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(
        json.dumps(
            {
                "output": str(args.output),
                "noise_rows": args.noise,
                "repeats": args.repeats,
                "summary": result["summary"],
                "pressure": [
                    {
                        key: item[key]
                        for key in (
                            "query_id",
                            "elapsed_ms",
                            "returned_count",
                            "error",
                            "output_bound_satisfied",
                            "safe_dependency_rejection",
                        )
                    }
                    for item in result["pressure"]
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
