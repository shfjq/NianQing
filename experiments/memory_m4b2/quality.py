"""Frozen symbolic query-routing experiment. Never imported by production."""

from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import json
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from nianqing.context_codec import decode, dumps, encode  # noqa: E402
from nianqing.memory_candidates import Exhausted  # noqa: E402
from nianqing.memory_fusion import projection  # noqa: E402
from nianqing.memory_relevance import analyse  # noqa: E402
from scripts.benchmark_memory_ranking import (  # noqa: E402
    aggregate,
    fingerprint,
    install_seed,
    options,
    score,
    seed,
)

GOLD_SHA = "0038c5196fa1f9b18716e45a78b066091b80fa04fab3402d0f6c6ce86dd5eaaa"
# Predeclared finite vocabulary/frames, not learned from holdout outputs.
ALIASES = (
    ("拍照", "摄影"),
    ("照相", "摄影"),
    ("远足", "徒步"),
    ("登山", "徒步"),
    ("观星", "天文观测"),
    ("看星星", "天文观测"),
)
TOPICS = ("摄影", "徒步", "天文观测")


def routes(query):
    original = query.get("query", "")
    normalized = original
    for old, new in ALIASES:
        normalized = normalized.replace(old, new)
    topics = [t for t in TOPICS if t in normalized]
    result = [original]
    if normalized != original:
        result.append(normalized)
    if topics:
        result.append(" ".join(topics))
    return list(dict.fromkeys(result))[:3]


def rerank(items, text):
    # Same-pool reordering: no admission drop, evidence/status mutation or confidence change.
    terms = set(analyse(text).search_terms)

    def key(item):
        body = (item.get("snippet") or "").lower()
        overlap = sum(t in body for t in terms)
        return -overlap

    return sorted(items, key=key)


def fresh(repo, owner, scope, items, episode_ids):
    plan = [(i["memory_id"], i["revision_id"], i["relevance_sources"]) for i in items]
    with repo.store._connect() as c:
        current, events, _, signature = projection(
            c,
            owner,
            scope,
            repo.memory.settings,
            plan,
            ranking_episodes=episode_ids,
            allow_history=True,
        )
    # Projection may sanitize a body. Never use an earlier body's unchecked copy.
    if current != items:
        raise ValueError("route projection changed or is not compatible")
    return current, events, signature


async def call(repo, query, arm, *, budget_seconds=0.750, before_final=None):
    owner = repo.identity(query.get("owner"), "owner")
    scope = repo.identity(query.get("scope"), "private")
    event = repo.request(owner=owner, scope=scope)
    started = time.perf_counter()

    def check_budget():
        if time.perf_counter() - started > budget_seconds:
            raise TimeoutError("global route/projection budget")

    diagnostic = {
        "routes": [],
        "total_budget_ms": budget_seconds * 1000,
        "candidate_pool_limit": 30,
        "production_qualified": False,
    }
    try:
        async with asyncio.timeout(budget_seconds):
            if arm in {"legacy", "rank", "same_pool"}:
                fn = repo.memory.ranked_candidates if arm == "rank" else repo.memory.candidates
                response = await fn(
                    owner,
                    scope,
                    query.get("query", ""),
                    request_event=event,
                    run_id=repo.run,
                    **options(repo, query, "lexicographic" if arm == "rank" else "legacy"),
                )
                if arm == "same_pool":
                    response = copy.deepcopy(response)
                    response["items"] = rerank(response.get("items", []), query.get("query", ""))
                check_budget()
                return response, diagnostic
            pooled = {}
            episodes = tuple(repo.aliases[e] for e in query.get("episode_ids", []))
            structured = any(query.get(k) for k in ("subject_id", "episode_ids", "since", "until"))
            route_specs = [(text, structured) for text in routes(query)]
            if query.get("subject_id"):
                route_specs = route_specs[:2] + [("", True)]
            for text, subject in route_specs[:3]:
                check_budget()
                opts = options(repo, query, "lexicographic" if subject else "legacy")
                fn = repo.memory.ranked_candidates if subject else repo.memory.candidates
                response = await fn(
                    owner, scope, text, request_event=event, run_id=repo.run, **opts
                )
                diagnostic["routes"].append(
                    {"query": text, "trusted_subject": subject, "status": response["status"]}
                )
                if response["status"] != "available":
                    raise ValueError("unavailable route")
                for item in response["items"]:
                    pooled.setdefault((item["memory_id"], item["revision_id"]), item)
            if len(pooled) > 30:
                raise Exhausted("total candidate pool")
            selected = rerank(list(pooled.values()), " ".join(routes(query)))[:10]
            selected, events, signature = fresh(repo, owner, scope, selected, episodes)
            if before_final:
                before_final(repo)
            again, current_events, final = fresh(repo, owner, scope, selected, episodes)
            check_budget()
            if signature != final:
                raise ValueError("source state changed")
            return {
                "status": "available",
                "items": again,
                "events": [
                    {
                        "episode_id": e["episode_id"],
                        "revision_id": e["revision_id"],
                        "progress": {
                            k: v for k, v in e.items() if k not in {"episode_id", "revision_id"}
                        },
                    }
                    for e in current_events
                ],
                "coverage": "isolated_route_union",
            }, diagnostic
    except (ValueError, TimeoutError, Exhausted, sqlite3.Error) as exc:
        diagnostic["failure"] = type(exc).__name__
        return {"status": "unavailable", "items": [], "events": []}, diagnostic
    finally:
        repo.finish(event)


async def evaluate(path):
    gold = json.loads(path.read_text())
    install_seed(gold["seed"])
    # MemoryDraft disallows context creation. Correct the fixture adapter ONLY,
    # not the frozen prose/judgments: pending statement enters real fact writer.
    seeding = copy.deepcopy(gold)
    from nianqing.memory_changes import classify_change

    for spec in seeding["facts"]:
        if spec.get("claim") and spec.get("kind") == "context":
            spec["kind"] = "fact"
        decision = classify_change(
            old=None,
            content=spec["content"],
            evidence=spec["content"],
            statement=spec["content"],
            kind=spec.get("kind", "fact"),
            key=spec["key"],
        )
        if decision.pending:
            spec["claim"] = True
    with tempfile.TemporaryDirectory(prefix="nianqing-m4b2-quality-") as d:
        repo = await seed(Path(d) / "synthetic.sqlite3", seeding)
        repo.gold_facts = gold["facts"]
        with repo.store._connect() as c:
            for spec in seeding["facts"]:
                if spec.get("claim"):
                    claim = c.execute(
                        "SELECT kind,epistemic,content FROM memories WHERE id=?",
                        (repo.aliases[spec["alias"]],),
                    ).fetchone()
                    assert claim["kind"] == "context" and claim["epistemic"] == "inferred"
                    assert json.loads(claim["content"]).get("state", "pending") == "pending"
                    assert json.loads(claim["content"])["claim"] == spec["content"]
        before = fingerprint(repo.store)
        reports = {}
        for arm in ["legacy", "rank", "same_pool", "hybrid"]:
            rows = []
            for q in gold["queries"]:
                start = time.perf_counter()
                response, diagnostics = await call(repo, q, arm)
                retrieval_ms = (time.perf_counter() - start) * 1000
                row = score(repo, q, response)
                row.update(
                    id=q["id"],
                    split=q["split"],
                    elapsed_ms=retrieval_ms,
                    response_chars=len(json.dumps(response, ensure_ascii=False)),
                    diagnostics=diagnostics,
                )
                rows.append(row)
            reports[arm] = {
                "overall": aggregate(rows),
                "splits": {
                    s: aggregate([r for r in rows if r["split"] == s])
                    for s in ["development", "validation", "holdout"]
                },
                "queries": rows,
            }
        assert fingerprint(repo.store) == before
        return {
            "fixture": str(path.relative_to(ROOT)),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "label_origin": "Agent authored synthetic; not human adjudicated",
            "adapter_note": "pending context draft seeded through real fact writer; all actual C1 pending decisions retained, no promotion; frozen relevance judgments untouched",
            "actual_pending_aliases": [s["alias"] for s in seeding["facts"] if s.get("claim")],
            "read_only_unchanged": True,
            "reports": reports,
        }


def codec_experiment():
    documents = []
    for n in range(20):
        documents.append(
            {
                "actor": f"qq:synthetic-{n % 3}",
                "scope": f"group:synthetic-{n % 2}",
                "facts": [
                    {
                        "memory_id": f"memory-{n}-{i}",
                        "revision_id": f"revision-{n}-{i}",
                        "source_event": f"event-{n}-{i}",
                        "statement": "我没有答应参加考试；可能改到下周。",
                        "status": "conflict" if i % 2 else "pending",
                        "event_time": None,
                        "supports_current": False,
                        "role": "background",
                    }
                    for i in range(12)
                ],
            }
        )
    rows = []
    for d in documents:
        packed = encode(d)
        rows.append(
            {
                "roundtrip_exact": decode(packed) == d,
                "raw_chars": len(dumps({"codec": "nq-context/raw1", "data": d})),
                "packed_chars": len(dumps(packed)),
            }
        )
    return {
        "scope": "offline JSON exact roundtrip and format only; not tokenizer/model understanding",
        "real_model_status": "NOT_RUN_NO_AUTHORIZED_MODEL_CONFIGURATION",
        "documents": rows,
        "roundtrip_accuracy": sum(r["roundtrip_exact"] for r in rows) / len(rows),
    }


async def run(output):
    new = Path(__file__).with_name("quality_gold.json")
    assert hashlib.sha256(new.read_bytes()).hexdigest() == GOLD_SHA
    result = {
        "stage": "M4-B2 isolated M3-B and M3-C checks",
        "no_api_or_embedding": True,
        "selection_note": "policy/vocabulary frozen before evaluation; no tuning on validation or holdout",
        "datasets": [
            await evaluate(ROOT / "tests/fixtures/memory_ranking_gold.json"),
            await evaluate(new),
        ],
        "codec": codec_experiment(),
        "production_changed": False,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    asyncio.run(run(p.parse_args().output))
