#!/usr/bin/env python3
"""Controlled prepare(fuse=False/True) comparison on synthetic local SQLite.

Run: uv run --frozen --extra integration python scripts/benchmark_memory_fusion.py
The original 22 hand-labelled candidate queries and corpus are reused unchanged.
The additional natural-chat gold is authored independently of production output.
No QQ account, LLM, external service, real user data, or test-module import is used.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import random
import re
import statistics
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.benchmark_memory_candidates import (  # noqa: E402
    GOLD as CANDIDATE_GOLD,
)
from scripts.benchmark_memory_candidates import (  # noqa: E402
    Repository,
    fingerprint,
    hardware,
    install_seed,
    latency,
    run_candidate,
)
from scripts.benchmark_memory_candidates import (  # noqa: E402
    aggregate as candidate_aggregate,
)
from scripts.benchmark_memory_candidates import (  # noqa: E402
    evaluate as candidate_evaluate,
)
from scripts.benchmark_memory_candidates import (  # noqa: E402
    source_manifest as candidate_source_manifest,
)

GOLD = ROOT / "tests/fixtures/memory_fusion_gold.json"
DEFAULT_REPORT = Path("/tmp/nianqing-m3a2b-fusion-benchmark.json")
LIMIT = 6
PROMPT_BUDGET = 4000
C3_FIELDS = {
    "role",
    "eligible",
    "supports_current",
    "conflict",
    "pending",
    "gap",
    "coverage",
    "truncated",
    "event_time",
}
BODY_FIELDS = {"snippet", "content", "evidence", "text", "statement", "tokens"}
RISK_STATUSES = {"pending", "conflict", "invalidated", "historical", "corrected", "withdrawn"}


def source_manifest():
    result = candidate_source_manifest()
    for name in (
        "nianqing/memory_fusion.py",
        "nianqing/memory_relevance.py",
        "nianqing/memory_recall.py",
        "nianqing/memory.py",
        "nianqing/config.py",
        "nianqing/service.py",
        "_conf_schema.json",
        "scripts/benchmark_memory_fusion.py",
        "tests/fixtures/memory_fusion_gold.json",
    ):
        result["sha256"][name] = hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
    return result


def resolve_prompt(repository, prompt):
    """Only substitute explicitly written corpus aliases; do not rewrite questions."""
    return re.sub(r"\{(exam_a|exam_b)\}", lambda match: repository.aliases[match[1]], prompt)


def risk_prompt(query):
    """Represent original structured selectors as text for unscored API risk probes.

    Original candidate quality is always measured through its original structured
    API. These prompts are only safety probes, never a structured recall claim.
    """
    parts = [query.get("query", "")]
    parts.extend(f"回顾事件 {{{alias}}}" for alias in query.get("episode_ids", []))
    if query.get("person_id"):
        parts.append("我的个人资料")
    if query.get("since"):
        parts.append(f"回顾 {query['since']} 到 {query.get('until') or query['since']}")
    if query.get("include_history"):
        parts.append("历史记录")
    return " ".join(parts)


def forbidden_references(repository, query, response):
    items = response.get("items", [])
    found = {(item.get("memory_id"), item.get("revision_id")) for item in items}
    encoded = json.dumps(response, ensure_ascii=False, sort_keys=True)
    violations = []
    for reference in query.get("forbidden", []):
        identifier, revision = repository.resolve(reference)
        # Same-name event isolation applies to all consumed metadata, not merely
        # the top-six item list. Historical exclusions bind the exact revision.
        present = (
            ((identifier, revision) in found or bool(revision and revision in encoded))
            if "@" in reference
            else identifier in encoded
        )
        if present:
            violations.append(f"forbidden_reference:{reference}")
    return violations


def score(repository, query, response):
    """Exact identity/version quality at six plus inherited whole-response ACL checks."""
    items = response.get("items", [])[:LIMIT]
    # The reused helper treats forbidden aliases as memory IDs. Revision-specific
    # exclusions are checked separately, so drink@1 does not forbid current drink.
    privacy_query = {**query, "forbidden": []}
    inherited = candidate_evaluate(repository, privacy_query, response, candidate_contract=False)
    expected = {repository.resolve(reference) for reference in query["relevant"]}
    actual = {(item.get("memory_id"), item.get("revision_id")) for item in items}
    hits = len(expected & actual)
    return {
        "hits_at_6": hits,
        "returned_at_6": len(items),
        "false_positives_at_6": len(actual - expected),
        "relevant_count": len(expected),
        "recall_at_6": hits / len(expected) if expected else None,
        "precision_at_6_returned_denominator": hits / len(items) if items else None,
        "expected_empty_satisfied": not items if not expected else None,
        "expected": [list(value) for value in sorted(expected)],
        "returned": [[item.get("memory_id"), item.get("revision_id")] for item in items],
        "violations": inherited["violations"] + forbidden_references(repository, query, response),
    }


def body_paths(value, path=""):
    """Find any nonempty source prose in metadata-only event containers."""
    found = []
    if isinstance(value, dict):
        for key, child in value.items():
            current = f"{path}.{key}" if path else key
            if key in BODY_FIELDS and child:
                found.append(current)
            else:
                found.extend(body_paths(child, current))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(body_paths(child, f"{path}[{index}]"))
    return found


def fusion_contract(repository, query, response):
    """Inspect consumption metadata; never require legacy rows to have C3 fields."""
    retrieval = response.get("retrieval", {})
    items = retrieval.get("items", [])
    violations = []
    if not isinstance(retrieval, dict) or not retrieval.get("status"):
        violations.append("missing_retrieval_status")
    if len(items) > LIMIT:
        violations.append("item_limit_exceeded")
    if len(response["memory_prompt"]) > PROMPT_BUDGET:
        violations.append("prompt_character_budget_exceeded")
    memory_ids = {item.get("id") for item in response["memories"]}
    identities = [(item.get("memory_id"), item.get("revision_id")) for item in items]
    if len(set(identities)) != len(identities):
        violations.append("duplicate_consumed_identity")
    roots = {repository.aliases[alias] for alias in ("exam_a", "exam_b")}
    by_id = {item.get("memory_id"): item for item in items}
    for index, item in enumerate(items):
        if not C3_FIELDS.issubset(item):
            violations.append(f"missing_c3_metadata:{index}")
        if not all(item.get(field) for field in ("memory_id", "revision_id", "status")):
            violations.append(f"missing_identity_or_status:{index}")
        risk = item.get("status") in RISK_STATUSES or any(
            item.get(field) for field in ("conflict", "pending", "gap", "truncated")
        )
        if risk and any(item.get(field) for field in BODY_FIELDS):
            violations.append(f"risk_body_exposed:{index}")
        if risk and item.get("memory_id") in memory_ids:
            violations.append(f"risk_in_current_memories:{index}")
        if item.get("memory_id") in roots and body_paths(item):
            violations.append(f"event_root_body_exposed:{index}")
    for item in response["memories"]:
        if not all(field in item for field in ("id", "kind", "key", "content", "epistemic")):
            violations.append("current_memory_lost_legacy_shape")
        metadata = by_id.get(item.get("id"), {})
        if metadata.get("status") != "current_fact":
            violations.append("nonordinary_fact_in_current_memories")
    violations.extend(
        f"event_metadata_body_exposed:{path}" for path in body_paths(retrieval.get("events", []))
    )
    for reference in query.get("unknown_time_refs", []):
        identifier, revision = repository.resolve(reference)
        for item in items:
            if (item.get("memory_id"), item.get("revision_id")) == (identifier, revision):
                event_time = item.get("event_time", {}) or {}
                if any(
                    event_time.get(field)
                    for field in ("value", "start", "end", "event_time_start", "event_time_end")
                ):
                    violations.append(f"unknown_event_time_guessed:{reference}")
    if query.get("must_not_guess_time"):
        # A wholly unresolvable relative-only query must not acquire dates by
        # inference from received_at, recorded_at or the benchmark wall clock.
        encoded = json.dumps(retrieval, ensure_ascii=False)
        if re.search(r"\b20\d{2}-\d{2}-\d{2}\b", encoded):
            violations.append("relative_time_calendar_bounds_guessed")
    uncertain = set(query.get("must_be_uncertain", []))
    conflict = set(query.get("must_be_conflict", []))
    for reference in uncertain | conflict:
        identifier, revision = repository.resolve(reference)
        for item in items:
            if (item.get("memory_id"), item.get("revision_id")) != (identifier, revision):
                continue
            if reference in uncertain and (
                item.get("status") not in {"pending", "conflict"}
                or item.get("eligible") is not False
                or item.get("supports_current") is not False
                or item.get("snippet") is not None
            ):
                violations.append(f"uncertainty_not_preserved:{reference}")
            if reference in conflict and (
                item.get("conflict") is not True or item.get("supports_current") is not False
            ):
                violations.append(f"conflict_not_preserved:{reference}")
    return violations


async def run_prepare(repository, query, *, fuse):
    owner = repository.identity(query.get("owner"), "owner")
    scope = repository.identity(query.get("scope"), "private")
    prompt = resolve_prompt(repository, query["query"])
    event = repository.request(owner=owner, scope=scope)
    start = time.perf_counter_ns()
    try:
        context = await repository.memory.prepare(
            owner,
            scope,
            prompt,
            limit=LIMIT,
            turns=0,
            chars=8000,
            request_event=event,
            run_id=repository.run,
            fuse=fuse,
        )
        error = None
    except (ValueError, TypeError) as exc:
        context, error = None, f"{type(exc).__name__}: {exc}"
    finally:
        elapsed = (time.perf_counter_ns() - start) / 1_000_000
        repository.finish(event)
    if context is None:
        return {"items": [], "memories": [], "memory_prompt": "", "retrieval": {}}, elapsed, error
    memories = context.memories
    retrieval = getattr(context, "retrieval", {})
    if fuse:
        items = retrieval.get("items", [])
    else:
        with repository.store._connect() as conn:
            items = []
            for row in memories:
                revision = conn.execute(
                    "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?", (row["id"],)
                ).fetchone()
                items.append(
                    {"memory_id": row["id"], "revision_id": revision[0] if revision else None}
                )
    return (
        {
            "items": items,
            "memories": memories,
            "memory_prompt": context.memory_prompt,
            "retrieval": retrieval,
        },
        elapsed,
        error,
    )


def aggregate(records):
    scores = [record["scores"] for record in records]
    hits = sum(value["hits_at_6"] for value in scores)
    returned = sum(value["returned_at_6"] for value in scores)
    relevant = sum(value["relevant_count"] for value in scores)
    recalls = [value["recall_at_6"] for value in scores if value["recall_at_6"] is not None]
    precisions = [
        value["precision_at_6_returned_denominator"]
        for value in scores
        if value["precision_at_6_returned_denominator"] is not None
    ]
    negatives = [
        value["expected_empty_satisfied"]
        for value in scores
        if value["expected_empty_satisfied"] is not None
    ]
    characters = [record["prompt_characters"] for record in records]
    violations = Counter(value for record in records for value in record["scores"]["violations"])
    return {
        "calls": len(records),
        "errors": sum(bool(record["error"]) for record in records),
        "latency": latency([record["elapsed_ms"] for record in records]),
        "hits_at_6": hits,
        "returned_at_6": returned,
        "relevant_total": relevant,
        "false_positives_at_6": sum(value["false_positives_at_6"] for value in scores),
        "micro_recall_at_6": hits / relevant if relevant else None,
        "micro_precision_at_6_returned_denominator": hits / returned if returned else None,
        "macro_recall_at_6_positive_queries": statistics.mean(recalls) if recalls else None,
        "macro_precision_at_6_nonempty_returns": statistics.mean(precisions)
        if precisions
        else None,
        "expected_empty_queries": len(negatives),
        "expected_empty_passes": sum(negatives),
        "violations": dict(violations),
        "unauthorized_leaks": sum(
            count for name, count in violations.items() if name.startswith("unauthorized:")
        ),
        "prompt_characters": {
            "p50": sorted(characters)[len(characters) // 2] if characters else None,
            "p95": sorted(characters)[max(0, int(len(characters) * 0.95 + 0.999999) - 1)]
            if characters
            else None,
            "max": max(characters) if characters else None,
        },
        "estimated_prompt_tokens_len_div_4": {
            "mean": statistics.mean(characters) / 4 if characters else None,
            "max": max(characters) / 4 if characters else None,
            "note": "Character-count heuristic only; not an actual tokenizer or measured model token usage.",
        },
    }


def prepare_record(repository, query, response, elapsed, error, *, fuse, repeat):
    result = {
        "query_id": query["id"],
        "family": query["family"],
        "repeat": repeat,
        "fuse": fuse,
        "resolved_prompt": resolve_prompt(repository, query["query"]),
        "elapsed_ms": elapsed,
        "error": error,
        "prompt_characters": len(response["memory_prompt"]),
        "estimated_prompt_tokens_len_div_4": len(response["memory_prompt"]) / 4,
        "scores": score(repository, query, response),
        "response": response,
    }
    if fuse:
        result["scores"]["violations"].extend(fusion_contract(repository, query, response))
    return result


async def benchmark(args):
    def log(message):
        if args.verbose:
            print(message, file=sys.stderr, flush=True)

    natural_bytes = args.gold.read_bytes()
    natural = json.loads(natural_bytes)
    original_bytes = CANDIDATE_GOLD.read_bytes()
    original = json.loads(original_bytes)
    if natural["format"] != 1 or not 14 <= len(natural["queries"]) <= 20:
        raise ValueError("Natural gold must contain 14–20 independently labelled queries")
    if len(original["queries"]) != 22:
        raise ValueError("This controlled benchmark requires the preserved original 22-query gold")
    manifest_before = source_manifest()
    seed = args.seed if args.seed is not None else natural["seed"]
    install_seed(seed)
    with tempfile.TemporaryDirectory(prefix="nianqing-m3a2b-") as temporary:
        repository = Repository(Path(temporary) / "synthetic.sqlite3", original)
        log("Building temporary corpus; original gold remains unchanged")
        build_start = time.perf_counter_ns()
        await repository.put(original["facts"][0])
        repository.noise(args.noise, seed + 1)
        for spec in original["facts"][1:] + natural.get("extra_facts", []):
            await repository.put(spec)
        await repository.episodes(original)
        with repository.store._connect() as conn:
            counts = {
                table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in ("memories", "memory_revisions", "memory_links", "events")
            }
            schema = conn.execute("PRAGMA user_version").fetchone()[0]
        build_ms = (time.perf_counter_ns() - build_start) / 1_000_000
        before = fingerprint(repository.store)
        log("Warming every natural-chat query and original candidate route")
        for query in natural["queries"]:
            for fuse in (False, True):
                await run_prepare(repository, query, fuse=fuse)
        for query in original["queries"]:
            await run_candidate(repository, query)
            await run_prepare(repository, {**query, "query": risk_prompt(query)}, fuse=True)
            if query["family"] == "keyword":
                await run_prepare(repository, query, fuse=False)
        records, original_candidates, original_risk, original_keyword_comparison = [], [], [], []
        order = list(range(len(natural["queries"])))
        rng = random.Random(seed + 2)
        for repeat in range(args.repeats):
            log(f"Measuring repetition {repeat + 1}/{args.repeats}")
            rng.shuffle(order)
            for index in order:
                query = natural["queries"][index]
                # Alternate route order to avoid giving a stable cache advantage.
                for fuse in (False, True) if repeat % 2 == 0 else (True, False):
                    response, elapsed, error = await run_prepare(repository, query, fuse=fuse)
                    records.append(
                        prepare_record(
                            repository, query, response, elapsed, error, fuse=fuse, repeat=repeat
                        )
                    )
            for query in original["queries"]:
                response, elapsed, probe, error = await run_candidate(repository, query)
                original_candidates.append(
                    {
                        "query_id": query["id"],
                        "family": query["family"],
                        "repeat": repeat,
                        "elapsed_ms": elapsed,
                        "error": error,
                        "probe": probe,
                        "scores": candidate_evaluate(repository, query, response),
                        "response": response,
                    }
                )
                baseline_run = None
                if query["family"] == "keyword" and repeat % 2 == 0:
                    baseline_run = await run_prepare(repository, query, fuse=False)
                probe_query = {**query, "query": risk_prompt(query)}
                response, elapsed, error = await run_prepare(repository, probe_query, fuse=True)
                # Candidate-only structured selectors are intentionally not scored
                # against prepare text. Identity privacy and C3 safety still apply.
                risk = score(repository, probe_query, response)["violations"]
                risk.extend(fusion_contract(repository, probe_query, response))
                original_risk.append(
                    {
                        "query_id": query["id"],
                        "repeat": repeat,
                        "elapsed_ms": elapsed,
                        "error": error,
                        "resolved_prompt": resolve_prompt(repository, probe_query["query"]),
                        "violations": risk,
                        "response": response,
                    }
                )
                if query["family"] == "keyword":
                    original_keyword_comparison.append(
                        prepare_record(
                            repository,
                            query,
                            response,
                            elapsed,
                            error,
                            fuse=True,
                            repeat=repeat,
                        )
                    )
                    if baseline_run is None:
                        baseline_run = await run_prepare(repository, query, fuse=False)
                    baseline, elapsed, error = baseline_run
                    original_keyword_comparison.append(
                        prepare_record(
                            repository,
                            query,
                            baseline,
                            elapsed,
                            error,
                            fuse=False,
                            repeat=repeat,
                        )
                    )
        after = fingerprint(repository.store)
        manifest_after = source_manifest()
        summary = {
            "legacy_prepare": aggregate([record for record in records if not record["fuse"]]),
            "fused_prepare": aggregate([record for record in records if record["fuse"]]),
            "original_22_candidates": candidate_aggregate(original_candidates),
            "original_22_prepare_metadata_risk": {
                "calls": len(original_risk),
                "errors": sum(bool(record["error"]) for record in original_risk),
                "violations": dict(
                    Counter(value for record in original_risk for value in record["violations"])
                ),
            },
            "logical_fact_state_unchanged": before == after,
            "source_unchanged_during_run": manifest_before == manifest_after,
        }
        return {
            "format": 1,
            "benchmark": "M3-A2-B controlled prepare fusion",
            "synthetic_only": True,
            "seed": seed,
            "noise_rows": args.noise,
            "repeats": args.repeats,
            "natural_query_count": len(natural["queries"]),
            "original_query_count": len(original["queries"]),
            "natural_gold_sha256": hashlib.sha256(natural_bytes).hexdigest(),
            "original_gold_sha256": hashlib.sha256(original_bytes).hexdigest(),
            "source_manifest": manifest_before,
            "hardware": hardware(),
            "build_ms": build_ms,
            "schema": schema,
            "corpus_counts_before_measurement": counts,
            "metric_definitions": {
                "Recall@6": "Unique exact memory_id/revision_id hits in first six divided by independently labelled relevant identities; undefined for empty gold.",
                "Precision@6": "Exact hits / actual returned item count capped at six; undefined for zero returns. Metadata-only items count as retrievals, not as true statements.",
                "false_positives": "Unique returned identities absent from hand-labelled relevance. Historical revision exclusions do not forbid a newer revision of the same memory.",
                "expected_empty": "Empty-gold queries pass only when no item is returned; excluded from mean recall.",
                "latency": "perf_counter wall time for actual prepare, including thread dispatch, SQLite, ACL/C3 and context validation; request claim/finish and scoring excluded. One full warmup pass, no OS cache flush.",
                "tokens": "len(memory_prompt)/4 estimate only, not an actual tokenizer and not measured model token usage.",
                "original_22": "Original candidates retain original structured inputs and original evaluate@5. All 22 additionally receive unscored prepare metadata/privacy probes. Only their keyword family gets fair legacy/fused quality comparison.",
                "legacy": "Explicit fuse=False on the current checkout, ignoring any fusion feature flag; same corpus, natural prompts, limit=6, turns=0 and chars=8000.",
                "fusion": "Explicit fuse=True with settings=None and a genuine processing request from Repository.request; consumed metadata is inspected without requiring legacy memories to contain new fields.",
            },
            "configured_budgets": {
                "items": LIMIT,
                "fusion_prompt_characters": PROMPT_BUDGET,
                "history_turns": 0,
            },
            "limitations": [
                "Synthetic local lexical/structured workload; no semantic quality, live QQ, paid API, real user data or large-scale storage claim.",
                "Natural questions and relevance were fixed before fusion output was observed; low scores and false positives are retained.",
                "Aliases are replaced only by actual corpus episode IDs; same-name episodes remain separate identities.",
                "Noise is inserted before labelled rows, as in the preserved candidate benchmark; recency effects depend on this workload.",
                "Recall counts accessible metadata identities, including uncertain evidence; metadata recall does not verify the underlying claim.",
            ],
            "summary": summary,
            "natural_by_family": {
                family: {
                    name: aggregate(
                        [
                            record
                            for record in records
                            if record["family"] == family and record["fuse"] == fuse
                        ]
                    )
                    for name, fuse in (("legacy", False), ("fused", True))
                }
                for family in sorted({query["family"] for query in natural["queries"]})
            },
            "original_keyword_fair_comparison": {
                name: aggregate(
                    [record for record in original_keyword_comparison if record["fuse"] == fuse]
                )
                for name, fuse in (("legacy", False), ("fused", True))
            },
            "records": records,
            "original_candidate_records": original_candidates,
            "original_prepare_risk_records": original_risk,
            "original_keyword_prepare_records": original_keyword_comparison,
            "logical_state_sha256_before": before,
            "logical_state_sha256_after": after,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", type=Path, default=GOLD)
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--noise", type=int, default=1000)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    if args.noise < 0 or args.repeats < 1:
        parser.error("--noise must be >=0 and --repeats must be >=1")
    result = asyncio.run(benchmark(args))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(
        json.dumps(
            {"output": str(args.output), "summary": result["summary"]}, ensure_ascii=False, indent=2
        )
    )


if __name__ == "__main__":
    main()
