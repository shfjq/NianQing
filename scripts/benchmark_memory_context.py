#!/usr/bin/env python3
"""Frozen synthetic M3-C comparison: two candidate inputs, raw/packed assembly."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib
import json
import statistics
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
base = importlib.import_module("scripts.benchmark_memory_candidates")
GOLD = ROOT / "tests/fixtures/memory_context_gold.json"
GOLD_SHA = "929d7784c7f5cd3de08dcb6b823ad120b823627f5b18361ad8cfec6c0bb63974"


def manifest():
    return {
        str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted([*(ROOT / "nianqing").glob("*.py"), Path(__file__), GOLD])
    }


async def seed(path, gold):
    from nianqing.config import Settings

    base.install_seed(gold["seed"])
    repo = base.Repository(path, gold)
    repo.memory.settings = Settings()
    for fact in gold["facts"]:
        mid = await repo.put(fact)
        for person in fact.get("people", []):
            with repo.store._connect() as conn:
                rid = conn.execute(
                    "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?", (mid,)
                ).fetchone()[0]
                conn.execute(
                    "INSERT OR IGNORE INTO persons VALUES(?,?)",
                    (repo.ids[person], "2026-01-01T00:00:00+00:00"),
                )
                # Explicit synthetic initial annotation, not inferred identities.
                aid = UUID(bytes=hashlib.sha256((mid + person).encode()).digest()[:16]).hex
                conn.execute(
                    "INSERT INTO memory_associations(id,source_revision,relation_type,target_person,evidence_revision,status) VALUES(?,?,'about_person',?,?,'active')",
                    (aid, rid, repo.ids[person], rid),
                )
    for alias, topic, steps in (
        (
            "exam",
            "英语考试",
            [
                ("exam_start", "我准备参加考试", "start", "2026-11-01"),
                ("exam_end", "我参加的考试已经结束了", "end", None),
                ("exam_score", "我的考试成绩是90分", "result", "2026-11-05"),
                ("exam_conflict", "我的考试成绩是70分", "result", "2026-11-05"),
            ],
        ),
        (
            "project",
            "海岚项目",
            [
                ("project_start", "我准备参加项目", "start", None),
                ("project_progress", "我正在准备项目资料", "progress", None),
            ],
        ),
    ):
        for index, (step_alias, text, kind, when) in enumerate(steps):
            event = repo.request()
            if index == 0:
                result = await repo.memory.start_episode(
                    repo.ids["owner"],
                    repo.ids["private"],
                    topic,
                    text,
                    request_event=event,
                    run_id=repo.run,
                    when=when,
                )
                repo.aliases[alias] = result["episode_id"]
            else:
                result = await repo.memory.append_episode(
                    repo.ids["owner"],
                    repo.ids["private"],
                    repo.aliases[alias],
                    text,
                    request_event=event,
                    run_id=repo.run,
                    kind=kind,
                    when=when,
                )
            assert result["status"] in {"created", "recorded", "pending"}
            repo.aliases[step_alias] = result["step_id"]
            repo.finish(event)
    return repo


def original_text(conn, reference):
    from nianqing.memory_episodes import STEP_WRITER, Step

    row = conn.execute(
        "SELECT r.content,p.writer FROM memory_revisions r JOIN memory_revision_provenance p ON p.revision_id=r.id WHERE r.id=?",
        (reference[1],),
    ).fetchone()
    if row is None:
        return None
    return Step.model_validate_json(row[0]).statement if row[1] == STEP_WRITER else row[0]


def score(repo, case, response, report):
    from nianqing.context_codec import decode, encode
    from nianqing.memory_context import HEADER

    compiled = response.retrieval.get("assembly") == "m3c_v1"
    data = (
        decode(json.loads(response.memory_prompt[len(HEADER) :]))
        if compiled
        else {"parts": [], "sources": []}
    )
    encoding_start = time.perf_counter()
    independent_round_trip = decode(encode(data)) == data
    encoding_ms = (time.perf_counter() - encoding_start) * 1000
    supplied = {(i["memory_id"], i["revision_id"]) for i in report.get("items", [])}
    for event in report.get("events", []):
        supplied.update(
            (e["id"], e["revision_id"]) for e in event["progress"]["entries"] if e["revision_id"]
        )
    disclosed = {(s["memory_id"], s["revision_id"]) for s in data["sources"]}
    texts = []
    for part in data["parts"]:
        value = part["content"]
        if value.get("text") is not None:
            texts.append(value["text"])
        texts.extend(c["text"] for c in value.get("clauses", []) if c["text"] is not None)
    expected = [repo.resolve(a) for a in case["expected"]]
    violations = []
    if not independent_round_trip:
        violations.append("encoding_round_trip_loss")
    with repo.store._connect() as conn:
        expected_text = [original_text(conn, ref) for ref in expected]
        # Check complete text against actual exact versions, not a compressed
        # label or only a return-success flag.
        source_texts = {original_text(conn, ref) for ref in disclosed}
        if any(text not in source_texts for text in texts):
            violations.append("text_without_exact_source")
        for source in data["sources"]:
            row = conn.execute(
                "SELECT memory_id,source_event,owner_snapshot,confidence FROM memory_revisions WHERE id=?",
                (source["revision_id"],),
            ).fetchone()
            if row is None or (row[0], row[1], row[2], row[3]) != (
                source["memory_id"],
                source["source_event"],
                repo.ids["owner"],
                source["confidence"],
            ):
                violations.append("source_version_mismatch")
    for alias in case.get("forbidden", []):
        if repo.aliases[alias] in response.memory_prompt:
            violations.append("forbidden:" + alias)
    conflict_units = [p["content"] for p in data["parts"] if p["section"] == "events"]
    conflicts = [u for u in conflict_units if u["progress"]["result_status"] == "conflict"]
    if case.get("conflict") and conflict_units and not conflicts:
        violations.append("conflict_promoted_or_lost")
    if any(u["causes"] != "unknown" or u["consequences"] != "unknown" for u in conflict_units):
        violations.append("invented_causality")
    if case.get("unknown_time") and any(
        e["event_time"]["value"] is not None
        for u in conflict_units
        for e in u["progress"]["entries"]
    ):
        violations.append("invented_time")
    if case.get("uncertain") and any(
        p["content"].get("status") == "current_fact" for p in data["parts"]
    ):
        violations.append("uncertainty_promoted")
    if case.get("uncertain"):
        text_hits = sum(ref in disclosed for ref in expected)
    else:
        text_hits = sum(t is not None and t in texts for t in expected_text)
    return {
        "expected": len(expected),
        "input_expected": sum(r in supplied for r in expected),
        "disclosed_expected_versions": sum(r in disclosed for r in expected),
        "important_text_or_metadata_retained": text_hits,
        "selected_units": len(data["parts"]),
        "disclosed_versions": len(disclosed),
        "empty_correct": not data["parts"] if not expected else None,
        "conflict_expected": bool(case.get("conflict")),
        "conflict_disclosed": bool(conflicts),
        "violations": violations,
        "source_version_pairs": sorted(disclosed),
        "read_only": False,
        "codec_round_trip": response.retrieval.get("metrics", {}).get("round_trip_equal"),
        "independent_round_trip": independent_round_trip,
        "encoding_ms": encoding_ms,
    }


async def run(args):
    from nianqing.config import Settings

    gold_bytes = GOLD.read_bytes()
    assert hashlib.sha256(gold_bytes).hexdigest() == GOLD_SHA
    gold, before_sources = json.loads(gold_bytes), manifest()
    records = []
    with tempfile.TemporaryDirectory(prefix="nianqing-m3c-quality-") as directory:
        repo = await seed(Path(directory) / "synthetic.sqlite3", gold)
        original_candidate, original_rank = repo.memory.candidates, repo.memory.ranked_candidates
        latest = {}

        def observe(original):
            async def query(*args, **kwargs):
                start = time.perf_counter()
                report = await original(*args, **kwargs)
                latest.update(report=report, ms=(time.perf_counter() - start) * 1000)
                return report

            return query

        repo.memory.candidates, repo.memory.ranked_candidates = (
            observe(original_candidate),
            observe(original_rank),
        )
        for rank in (False, True):
            for compress in (False, True):
                for repeat in range(args.repeats):
                    for case in gold["queries"]:
                        repo.memory.settings = Settings(
                            memory_fusion_max_chars=case.get("budget", 4000)
                        )
                        owner, scope = repo.ids["owner"], repo.ids[case.get("scope", "private")]
                        event = repo.request(owner=owner, scope=scope)
                        query = case["query"].format(**repo.aliases)
                        state_before = base.fingerprint(repo.store)
                        latest.clear()
                        start = time.perf_counter()
                        context = await repo.memory.prepare(
                            owner,
                            scope,
                            query,
                            limit=case.get("limit", 20),
                            turns=0,
                            request_event=event,
                            run_id=repo.run,
                            fuse=True,
                            rank=rank,
                            compact=True,
                            compress=compress,
                        )
                        elapsed = (time.perf_counter() - start) * 1000
                        await repo.memory.capture_reads(owner, scope, context)
                        metrics = score(repo, case, context, latest.get("report", {}))
                        metrics["read_only"] = base.fingerprint(repo.store) == state_before
                        actual = {(r[0], r[1]) for r in context.read_receipt.memories}
                        if actual != {tuple(r) for r in metrics["source_version_pairs"]}:
                            metrics["violations"].append("actual_read_receipt_mismatch")
                        committed = await repo.memory.commit_turn(
                            owner,
                            scope,
                            event,
                            query,
                            "合成回复，仅验证上下文与读取账本。",
                            [],
                            context.epoch,
                            turns=0,
                            context=context,
                        )
                        assert committed
                        with repo.store._connect() as conn:
                            persisted = {
                                (r[0], r[1])
                                for r in conn.execute(
                                    "SELECT memory_id,revision_id FROM dialogue_memory_reads WHERE event_id=?",
                                    (event,),
                                )
                            }
                        if persisted != actual:
                            metrics["violations"].append("persisted_read_receipt_mismatch")
                        repo.finish(event)
                        record = {
                            "case": case["id"],
                            "rank": rank,
                            "compress": compress,
                            "repeat": repeat,
                            "elapsed_ms": elapsed,
                            "retrieval_ms": latest.get("ms"),
                            "status": context.retrieval["status"],
                            "assembly_status": context.retrieval.get("assembly"),
                            "memory_chars": len(context.memory_prompt),
                            "budget": case.get("budget", 4000),
                            "assembly_metrics": context.retrieval.get("metrics"),
                            **metrics,
                        }
                        if (
                            len(context.memory_prompt) > record["budget"]
                            or not metrics["read_only"]
                        ):
                            record["violations"].append("budget_or_write_violation")
                        records.append(record)
    groups = {}
    for rank in (False, True):
        for compress in (False, True):
            rows = [r for r in records if (r["rank"], r["compress"]) == (rank, compress)]
            denominator = sum(r["expected"] for r in rows)
            available = sum(r["input_expected"] for r in rows)
            groups[f"{'ranked' if rank else 'candidates'}-{'packed' if compress else 'raw'}"] = {
                "calls": len(rows),
                "input_expected_found": available,
                "expected": denominator,
                "disclosed_expected_versions": sum(r["disclosed_expected_versions"] for r in rows),
                "important_text_or_metadata_retained": sum(
                    r["important_text_or_metadata_retained"] for r in rows
                ),
                "input_coverage": available / denominator if denominator else None,
                "total_information_retention": sum(
                    r["important_text_or_metadata_retained"] for r in rows
                )
                / denominator
                if denominator
                else None,
                "empty_correct": sum(r["empty_correct"] is True for r in rows),
                "empty_expected": sum(r["empty_correct"] is not None for r in rows),
                "conflict_disclosed": sum(r["conflict_disclosed"] for r in rows),
                "conflict_expected": sum(r["conflict_expected"] for r in rows),
                "violations": sum(len(r["violations"]) for r in rows),
                "read_only": all(r["read_only"] for r in rows),
                "mean_context_chars": statistics.mean(r["memory_chars"] for r in rows),
                "encoding_round_trip_successes": sum(r["independent_round_trip"] for r in rows),
                "encoding_latency": base.latency([r["encoding_ms"] for r in rows]),
                "post_retrieval_information_retention": sum(
                    r["important_text_or_metadata_retained"] for r in rows
                )
                / available
                if available
                else None,
                "latency": base.latency([r["elapsed_ms"] for r in rows]),
                "retrieval_latency": base.latency(
                    [r["retrieval_ms"] for r in rows if r["retrieval_ms"] is not None]
                ),
                "statuses": dict(Counter(r["status"] for r in rows)),
            }
    return {
        "stage": "M3-C",
        "synthetic_only": True,
        "annotation_origin": gold["annotation_origin"],
        "gold_sha256": GOLD_SHA,
        "repeats": args.repeats,
        "source_manifest": before_sources,
        "source_unchanged": before_sources == manifest(),
        "groups": groups,
        "records": records,
        "actual_tokenizer_used": False,
        "real_model_qq_cloud_tests": False,
        "limitations": [
            "Small Agent-authored corpus, not human-labelled accuracy.",
            "Raw/packed share the same selector and candidate interface; budget feedback may select different atoms.",
            "Input miss, selector/budget omission and reversible encoding loss are separate; rank is not enabled or retuned.",
            "Timing measures local prepare including validation, excludes capture/commit/trace observer.",
            "A full event is either supplied with its original uncertainty/conflict or omitted, never condensed into a guessed result.",
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path, default=Path("/tmp/nianqing-m3c-quality.json"))
    args = parser.parse_args()
    if not 1 <= args.repeats <= 5:
        parser.error("repeats must be 1..5")
    report = asyncio.run(run(args))
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(
        json.dumps(
            {"output": str(args.output), "groups": report["groups"]}, ensure_ascii=False, indent=2
        )
    )
    if any(g["violations"] for g in report["groups"].values()) or not report["source_unchanged"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
