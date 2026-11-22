#!/usr/bin/env python3
"""Independent frozen synthetic M3-B evaluation, never a source of new labels.

Default evaluation is development only. Validation selects among predeclared
ordinal policies; holdout is consumed only after policy freeze. No model/service
or user database is read. Original gold files and benchmark reports are immutable.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib
import json
import math
import random
import statistics
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
_benchmark = importlib.import_module("scripts.benchmark_memory_candidates")
Repository = _benchmark.Repository
fingerprint, install_seed, latency = (
    _benchmark.fingerprint,
    _benchmark.install_seed,
    _benchmark.latency,
)

GOLD = ROOT / "tests/fixtures/memory_ranking_gold.json"
GOLD_SHA = "04bebf1c38ac391153331a7202b4dbfc0ebf6ad879c139d5dddbe962cad24daf"


async def seed(path, gold):
    """Trusted synthetic fixture construction, NOT a production provenance API."""
    from nianqing.config import Settings
    from nianqing.memory_v2 import integrity_check

    repo = Repository(path, gold)
    repo.memory.settings = Settings()
    fixture_rng = random.Random(gold["seed"] ^ 0x4D3342)

    def fixture_id():
        return UUID(int=fixture_rng.getrandbits(128), version=4).hex

    for spec in gold["facts"]:
        try:
            if spec.get("kind") == "self_experience":
                # Chat extraction intentionally cannot invent role experiences.
                # Construct an explicit synthetic history fixture via the real
                # schema/capture, with an honest non-production writer label.
                from nianqing.memory import tokenize
                from nianqing.memory_versions import capture

                owner, scope = (
                    repo.identity(spec.get("owner"), "owner"),
                    repo.identity(spec.get("scope"), "private"),
                )
                event = repo.request(owner=owner, scope=scope)
                repo.finish(event)
                mid, at = fixture_id(), "2026-01-01T00:00:00+00:00"
                with repo.store._connect() as conn:
                    conn.execute("INSERT OR IGNORE INTO persons VALUES(?,?)", (owner, at))
                    conn.execute(
                        "INSERT INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            mid,
                            owner,
                            scope,
                            scope,
                            spec["kind"],
                            spec["key"],
                            spec["content"],
                            spec["content"],
                            event,
                            0.8,
                            "reported",
                            at,
                            at,
                            tokenize(spec["content"]),
                        ),
                    )
                    capture(
                        conn, mid, writer="benchmark.synthetic_fixture", source_kind="user_direct"
                    )
                repo.aliases[spec["alias"]] = mid
            else:
                mid = await repo.put(spec)
        except (AssertionError, TypeError, KeyError) as exc:
            raise ValueError(
                "Synthetic fixture writer did not produce alias " + spec["alias"]
            ) from exc
        provenance = spec.get("provenance", {})
        with repo.store._connect() as conn:
            row = conn.execute("SELECT * FROM memories WHERE id=?", (mid,)).fetchone()
            if row is None:
                continue
            rev = conn.execute(
                "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?", (mid,)
            ).fetchone()[0]
            if "confidence" in provenance:
                # Only at initial synthetic construction, before any query. The
                # fixture explicitly supplies this value; never infer old data.
                conn.execute(
                    "UPDATE memories SET confidence=? WHERE id=?", (provenance["confidence"], mid)
                )
                conn.execute(
                    "UPDATE memory_revisions SET confidence=?,status='current' WHERE id=?",
                    (provenance["confidence"], rev),
                )
                conn.execute(
                    "UPDATE memory_v2_meta SET current_revision_id=?,capture_state='versioned' WHERE memory_id=?",
                    (rev, mid),
                )
            if "source_kind" in provenance:
                conn.execute(
                    "UPDATE memory_revision_provenance SET source_kind=? WHERE revision_id=?",
                    (provenance["source_kind"], rev),
                )
                if provenance["source_kind"] == "ai_inference":
                    assert row["epistemic"] == "inferred", (
                        "AI fixture must already be a pending inference"
                    )
            time_fields = [
                field
                for field in (
                    "event_time_start",
                    "event_time_end",
                    "event_time_precision",
                    "event_time_basis",
                )
                if field in provenance
            ]
            if time_fields:
                conn.execute(
                    "UPDATE memory_revisions SET "
                    + ",".join(f"{field}=?" for field in time_fields)
                    + " WHERE id=?",
                    (*[provenance[field] for field in time_fields], rev),
                )
            if spec.get("about_person"):
                person = gold["identities"][spec["about_person"]]
                conn.execute(
                    "INSERT OR IGNORE INTO persons VALUES(?,?)",
                    (person, "2026-01-01T00:00:00+00:00"),
                )
                conn.execute(
                    "INSERT INTO memory_associations(id,source_revision,relation_type,target_person,evidence_revision,status) VALUES(?,?,'about_person',?,?,'active')",
                    (fixture_id(), rev, person, rev),
                )
    owner, scope = repo.ids["owner"], repo.ids["private"]
    for episode in gold["episodes"]:
        for number, step in enumerate(episode["steps"]):
            event = repo.request()
            if number == 0:
                result = await repo.memory.start_episode(
                    owner,
                    scope,
                    episode["topic"],
                    step["content"],
                    request_event=event,
                    run_id=repo.run,
                    when=step.get("when"),
                )
                repo.aliases[episode["alias"]] = result["episode_id"]
            else:
                result = await repo.memory.append_episode(
                    owner,
                    scope,
                    repo.aliases[episode["alias"]],
                    step["content"],
                    request_event=event,
                    run_id=repo.run,
                    kind=step.get("kind", "progress"),
                    when=step.get("when"),
                )
            assert result["status"] in {"created", "recorded", "pending"}, result
            repo.aliases[step["alias"]] = result["step_id"]
            repo.finish(event)
    for link in gold["links"]:
        source, episode = repo.aliases[link["memory"]], repo.aliases[link["episode"]]
        event = repo.request()
        found = await repo.memory.episode_candidates(
            owner, scope, source, request_event=event, run_id=repo.run
        )
        repo.finish(event)
        item = next(item for item in found["items"] if item["episode_id"] == episode)
        event = repo.request()
        result = await repo.memory.decide_episode_link(
            owner,
            scope,
            item["candidate_id"],
            "confirm",
            f"我确认记忆 {source} 属于事件 {episode}",
            request_event=event,
            run_id=repo.run,
        )
        assert result["status"] == "confirmed", result
        repo.finish(event)
    with repo.store._connect() as conn:
        for alias, mid in repo.aliases.items():
            repo.alias_revisions[alias].update(
                r[0]
                for r in conn.execute("SELECT id FROM memory_revisions WHERE memory_id=?", (mid,))
            )
        integrity_check(conn)
    return repo


def options(repo, query, strategy):
    result = {
        "episode_ids": tuple(repo.aliases[e] for e in query.get("episode_ids", [])),
        "since": query.get("since"),
        "until": query.get("until"),
        "include_history": query.get("include_history", False),
        "limit": 10,
    }
    if strategy == "legacy":
        # The old API has no foreign subject dimension. Keep its natural query,
        # never switch owner or pass a nickname as an authenticated identity.
        if query.get("subject_id") == "owner":
            result["person_id"] = repo.ids["owner"]
    else:
        result.update(
            subject_id=repo.ids.get(query.get("subject_id")),
            intent=query.get("intent", "auto"),
            strategy=strategy,
        )
    return result


def score(repo, query, response):
    graded = {repo.resolve(ref): grade for ref, grade in query["judgments"].items() if grade > 0}
    items = response.get("items", [])
    returned = [(item["memory_id"], item["revision_id"]) for item in items]
    grades = [graded.get(pair, 0) for pair in returned]
    positive = len(graded)
    result = {}
    for k in (5, 10):
        hits = sum(g > 0 for g in grades[:k])
        result[f"recall_at_{k}"] = hits / positive if positive else None
        result[f"precision_at_{k}"] = hits / k

    def gain(grade, index):
        return (2**grade - 1) / math.log2(index + 2)

    dcg = sum(gain(g, i) for i, g in enumerate(grades[:10]))
    ideal = sum(gain(g, i) for i, g in enumerate(sorted(graded.values(), reverse=True)[:10]))
    result["ndcg_at_10"] = dcg / ideal if ideal else None
    result["mrr"] = (
        next((1 / (i + 1) for i, g in enumerate(grades) if g > 0), 0.0) if positive else None
    )
    available = response.get("status") == "available"
    result["empty_correct"] = int(available and not returned) if not positive else None
    result["irrelevant_returns"] = sum(g == 0 for g in grades)
    result["returns"] = len(returned)
    violations = []
    serialized = json.dumps(response, ensure_ascii=False, sort_keys=True)
    for ref in query.get("forbidden", []):
        mid, rev = repo.resolve(ref)
        needles = (rev,) if "@" in ref else (mid, *repo.alias_revisions[ref])
        if any(value and value in serialized for value in needles):
            violations.append("forbidden:" + ref)
    actor = repo.identity(query.get("owner"), "owner")
    scope = repo.identity(query.get("scope"), "private")
    for spec in repo.gold_facts:
        if (
            spec.get("delete")
            or spec.get("revoke_source")
            or repo.identity(spec.get("owner"), "owner") != actor
            or repo.identity(spec.get("scope"), "private") != scope
        ):
            mid = repo.aliases[spec["alias"]]
            if mid in serialized or any(
                r in serialized for r in repo.alias_revisions[spec["alias"]]
            ):
                violations.append("privacy:" + spec["alias"])
    observed = {pair: item for pair, item in zip(returned, items, strict=True)}
    for ref in query.get("metadata_only", []):
        pair = repo.resolve(ref)
        item = observed.get(pair)
        if item and any(item.get(k) for k in ("content", "evidence", "snippet", "tokens")):
            violations.append("history_body:" + ref)
    conflict_expected = conflict_preserved = conflict_recalled = 0
    for ref in query.get("must_be_conflict", []):
        conflict_expected += 1
        item = observed.get(repo.resolve(ref))
        if item:
            conflict_recalled += 1
            conflict_preserved += int(
                item["conflict"] and not item["fact_eligible"] and not item["supports_current"]
            )
    for ref in query.get("must_be_uncertain", []):
        item = observed.get(repo.resolve(ref))
        if item and (item["fact_eligible"] or item["supports_current"] or not item["pending"]):
            violations.append("uncertainty_promoted:" + ref)
    for ref in query.get("unknown_time_refs", []):
        item = observed.get(repo.resolve(ref))
        if item and (
            item["event_time"]["value"] is not None or item["event_time"]["precision"] != "unknown"
        ):
            violations.append("unknown_time_invented:" + ref)
    if query.get("must_not_invent_result"):
        if any(e["progress"]["result_status"] == "confirmed" for e in response.get("events", [])):
            violations.append("invented_result")
    source_ok = 0
    with repo.store._connect() as conn:
        for item in items:
            row = conn.execute(
                "SELECT r.source_event,r.memory_id FROM memory_revisions r WHERE id=?",
                (item["revision_id"],),
            ).fetchone()
            source_ok += int(
                row is not None
                and row["memory_id"] == item["memory_id"]
                and row["source_event"] == item["source_event"]
            )
    result.update(
        violations=violations,
        source_version_correct=source_ok,
        conflict_expected=conflict_expected,
        conflict_recalled=conflict_recalled,
        conflict_preserved=conflict_preserved,
        status=response.get("status"),
    )
    return result


def aggregate(rows):
    def mean(key):
        values = [r[key] for r in rows if r.get(key) is not None]
        return statistics.mean(values) if values else None

    metrics = {
        key: mean(key)
        for key in (
            "recall_at_5",
            "recall_at_10",
            "precision_at_5",
            "precision_at_10",
            "ndcg_at_10",
            "mrr",
            "empty_correct",
        )
    }
    total = sum(r["returns"] for r in rows)
    conflicts = sum(r["conflict_recalled"] for r in rows)
    metrics.update(
        query_count=len(rows),
        irrelevant_return_rate=sum(r["irrelevant_returns"] for r in rows) / total if total else 0,
        source_version_accuracy=sum(r["source_version_correct"] for r in rows) / total
        if total
        else None,
        conflict_fidelity=sum(r["conflict_preserved"] for r in rows) / conflicts
        if conflicts
        else None,
        conflict_evidence_recall=conflicts / sum(r["conflict_expected"] for r in rows)
        if sum(r["conflict_expected"] for r in rows)
        else None,
        violations=sum(len(r["violations"]) for r in rows),
        statuses=dict(Counter(r["status"] for r in rows)),
        latency=latency([r["elapsed_ms"] for r in rows]),
        mean_response_chars=mean("response_chars"),
    )
    return metrics


async def evaluate(args):
    data = GOLD.read_bytes()
    assert hashlib.sha256(data).hexdigest() == GOLD_SHA
    gold = json.loads(data)
    install_seed(gold["seed"])
    with tempfile.TemporaryDirectory(prefix="nianqing-m3b-quality-") as directory:
        repo = await seed(Path(directory) / "synthetic.sqlite3", gold)
        repo.gold_facts = gold["facts"]
        before = fingerprint(repo.store)
        reports = {}
        for strategy in args.strategies:
            rows = []
            for query in gold["queries"]:
                if query["split"] not in args.splits:
                    continue
                owner, scope = (
                    repo.identity(query.get("owner"), "owner"),
                    repo.identity(query.get("scope"), "private"),
                )
                event = repo.request(owner=owner, scope=scope)
                call = (
                    repo.memory.candidates
                    if strategy == "legacy"
                    else repo.memory.ranked_candidates
                )
                start = time.perf_counter()
                response = await call(
                    owner,
                    scope,
                    query.get("query", ""),
                    request_event=event,
                    run_id=repo.run,
                    **options(repo, query, strategy),
                )
                elapsed = (time.perf_counter() - start) * 1000
                repo.finish(event)
                row = score(repo, query, response)
                row.update(
                    id=query["id"],
                    split=query["split"],
                    elapsed_ms=elapsed,
                    response_chars=len(json.dumps(response, ensure_ascii=False)),
                    results=[
                        {
                            "reference": next(
                                (
                                    ref
                                    for ref in query["judgments"]
                                    if repo.resolve(ref) == (i["memory_id"], i["revision_id"])
                                ),
                                "unjudged",
                            ),
                            "status": i["status"],
                            "features": next(
                                (
                                    e["features"]
                                    for e in response.get("ranking", [])
                                    if e["revision_id"] == i["revision_id"]
                                ),
                                None,
                            ),
                        }
                        for i in response.get("items", [])
                    ],
                )
                rows.append(row)
            reports[strategy] = {
                "overall": aggregate(rows),
                "splits": {
                    split: aggregate([r for r in rows if r["split"] == split])
                    for split in args.splits
                },
                "queries": rows,
            }
        assert fingerprint(repo.store) == before, "Retrieval mutated persisted state"
        return {
            "stage": "M3-B",
            "corpus_sha256": GOLD_SHA,
            "annotation_origin": gold["annotation_origin"],
            "scope": "synthetic local quality benchmark, not real QQ/model/human accuracy",
            "policy_selection_scope": args.splits,
            "precision_denominator": "k; empty expected queries excluded from recall/nDCG/MRR means",
            "read_only_fingerprint_unchanged": True,
            "reports": reports,
        }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--splits",
        nargs="+",
        choices=("development", "validation", "holdout"),
        default=["development"],
    )
    parser.add_argument(
        "--strategies",
        nargs="+",
        choices=("legacy", "lexicographic", "intent_first", "evidence_first"),
        default=["legacy", "lexicographic"],
    )
    parser.add_argument("--output", type=Path, default=Path("/tmp/nianqing-m3b-quality.json"))
    args = parser.parse_args()
    report = asyncio.run(evaluate(args))
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(
        json.dumps(
            {key: value["overall"] for key, value in report["reports"].items()},
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
