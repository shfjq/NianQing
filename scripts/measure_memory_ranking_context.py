#!/usr/bin/env python3
"""Measure actual prepared context components over independent synthetic turns.

Uses the real prepare/capture/commit APIs, not a second assembler. No M3-B gold
or holdout file is opened, no Provider/QQ/cloud service is contacted, and no
tokenizer result or full Provider wire payload is claimed. The adjacent framework
tests separately exercise real AstrBot with local Provider/QQ doubles.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib
import json
import math
import statistics
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
base = importlib.import_module("scripts.benchmark_memory_candidates")

SEED = 93287583
IDENTITIES = {
    "owner": "qq:context-measurement-owner",
    "private": "private:context-measurement-owner",
    "group": "group:context-measurement-room",
}
FACTS = (
    {"alias": "tea", "key": "preference:饮品", "content": "我喜欢喝乌龙茶。"},
    {"alias": "name", "kind": "person", "key": "name", "content": "我叫林澈。"},
    {
        "alias": "tea-storage",
        "kind": "knowledge",
        "key": "tea-storage",
        "content": "我记录乌龙茶保存时要保持干燥，避免日晒。",
    },
    {
        "alias": "tea-cup",
        "kind": "knowledge",
        "key": "tea-cup",
        "content": "我记录乌龙茶冲泡时使用紫砂杯。",
    },
    {
        "alias": "friend",
        "kind": "relationship",
        "key": "weekend-agreement",
        "content": "我和顾遥约定周末一起散步。",
    },
    {
        "alias": "run",
        "kind": "recent_event",
        "key": "morning-run",
        "content": "我完成了晨跑训练。",
    },
    {
        "alias": "garden",
        "kind": "knowledge",
        "key": "garden-soil",
        "content": "我记录园艺种植需要观察土壤湿度。",
    },
)
QUESTIONS = (
    "你还记得我喜欢喝什么饮品吗？",
    "乌龙茶要怎么保存？",
    "我的名字是什么？",
    "我和顾遥有什么约定？",
    "回顾事件 {episode_id}",
    "今天聊聊量子纠缠。",
    "请再说说乌龙茶。",
    "谢谢，你记得这些让我很安心。",
)
PROFILES = {
    "default": {"memory_fusion_max_chars": 4000, "context_max_chars": 8000, "context_turns": 6},
    "tight": {"memory_fusion_max_chars": 512, "context_max_chars": 400, "context_turns": 4},
}


def source_manifest():
    names = (
        "scripts/measure_memory_ranking_context.py",
        "scripts/benchmark_memory_candidates.py",
        "nianqing/memory.py",
        "nianqing/memory_candidates.py",
        "nianqing/memory_ranking.py",
        "nianqing/memory_fusion.py",
        "nianqing/memory_recall.py",
        "nianqing/memory_relevance.py",
        "nianqing/history_validation.py",
        "nianqing/dialogue_reads.py",
    )
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in names}


def distribution(values):
    ordered = sorted(values)
    return {
        "count": len(values),
        "mean": statistics.mean(values) if values else None,
        "p50": ordered[max(0, math.ceil(len(values) * 0.5) - 1)] if values else None,
        "p95": ordered[max(0, math.ceil(len(values) * 0.95) - 1)] if values else None,
        "maximum": max(values) if values else None,
    }


async def seed(path, profile):
    from nianqing.config import Settings

    base.install_seed(SEED)
    repository = base.Repository(path, {"identities": IDENTITIES})
    repository.memory.settings = Settings(**profile)
    assert repository.memory.settings.memory_fusion_enabled is False
    for fact in FACTS:
        await repository.put(fact)
    # The legacy benchmark helper assumes every step is confirmed. Real C3
    # admission can legitimately retain pending steps: use the same production
    # APIs directly and preserve that result instead of loosening its gate.
    repository.context_fixture_episode_statuses = []
    for index, step in enumerate(
        (
            {"content": "我准备参加英语考试。", "kind": "start", "when": "2026-10-01"},
            {"content": "我参加的英语考试已经结束。", "kind": "end", "when": "2026-10-04"},
            {"content": "我的英语考试成绩是90分。", "kind": "result", "when": "2026-10-10"},
        )
    ):
        event = repository.request()
        if index == 0:
            result = await repository.memory.start_episode(
                IDENTITIES["owner"],
                IDENTITIES["private"],
                "英语考试",
                step["content"],
                request_event=event,
                run_id=repository.run,
                when=step["when"],
            )
            repository.aliases["exam"] = result["episode_id"]
        else:
            result = await repository.memory.append_episode(
                IDENTITIES["owner"],
                IDENTITIES["private"],
                repository.aliases["exam"],
                step["content"],
                request_event=event,
                run_id=repository.run,
                kind=step["kind"],
                when=step["when"],
            )
        if result["status"] not in {"created", "recorded", "pending"}:
            raise RuntimeError("Synthetic episode fixture safely refused")
        repository.context_fixture_episode_statuses.append(
            {"kind": step["kind"], "actual_status": result["status"]}
        )
        repository.finish(event)
    return repository


async def measure(path, profile_name, *, rank, inject_failure=False):
    repository = await seed(path, PROFILES[profile_name])
    settings = repository.memory.settings
    owner, scope = IDENTITIES["owner"], IDENTITIES["private"]
    records = []
    if inject_failure:

        async def unavailable(*args, **kwargs):
            raise RuntimeError("synthetic_context_measurement_rank_failure")

        repository.memory.ranked_candidates = unavailable
    for number, question in enumerate(QUESTIONS):
        prompt = question.format(episode_id=repository.aliases["exam"])
        event = repository.request()
        before = base.fingerprint(repository.store)
        try:
            context = await repository.memory.prepare(
                owner,
                scope,
                prompt,
                limit=3,
                turns=settings.context_turns,
                chars=settings.context_max_chars,
                request_event=event,
                run_id=repository.run,
                fuse=True,
                rank=rank,
            )
        except Exception as exc:
            repository.store._finish(event, "failed", "synthetic_context_measurement_failure")
            records.append(
                {"turn": number + 1, "query": prompt, "prepare_error": type(exc).__name__}
            )
            continue
        readonly = before == base.fingerprint(repository.store)
        context.input_prompt = prompt
        try:
            await repository.memory.capture_reads(owner, scope, context)
        except Exception as exc:
            repository.store._finish(event, "failed", "synthetic_context_capture_rejected")
            records.append(
                {
                    "turn": number + 1,
                    "query": prompt,
                    "capture_error": type(exc).__name__,
                    "retrieval_status": context.retrieval.get("status"),
                    "fallback_reason": context.retrieval.get("reason"),
                    "memory_prompt_characters": len(context.memory_prompt),
                    "history_content_characters": sum(
                        len(row["content"]) for row in context.history
                    ),
                    "prepare_application_state_unchanged": readonly,
                    "fixture_reply_committed": False,
                }
            )
            continue
        receipt = context.read_receipt
        history_chars = sum(len(row["content"]) for row in context.history)
        memory_chars = len(context.memory_prompt)
        selected = context.retrieval.get("items", [])
        record = {
            "turn": number + 1,
            "query": prompt,
            "retrieval_status": context.retrieval["status"],
            "fallback_reason": context.retrieval.get("reason"),
            "truncated": context.retrieval.get("truncated", False),
            "memory_prompt_characters": memory_chars,
            "memory_prompt_utf8_bytes": len(context.memory_prompt.encode()),
            "history_content_characters": history_chars,
            "history_messages": len(context.history),
            "history_json_characters_diagnostic_only": len(
                json.dumps(context.history, ensure_ascii=False)
            ),
            "current_input_prompt_characters": len(prompt),
            "prepared_memory_and_history_text_characters": memory_chars + history_chars,
            "retrieval_diagnostics_characters_not_provider_input": len(
                json.dumps(context.retrieval, ensure_ascii=False)
            ),
            "selected_current_fact_count": len(context.memories),
            "selected_retrieval_item_count": len(selected),
            "event_projection_count": len(context.retrieval.get("events", [])),
            "actual_read_receipt_status": receipt.status,
            "read_dependencies_by_role": dict(Counter(row[3] for row in receipt.memories)),
            "unique_memory_revision_dependencies": len({row[:2] for row in receipt.memories}),
            "history_dependencies": len(receipt.history),
            "prepare_application_state_unchanged": readonly,
            "memory_character_budget_respected": memory_chars <= settings.memory_fusion_max_chars,
            "history_character_budget_respected": history_chars <= settings.context_max_chars,
            "selected_item_budget_respected": len(selected) <= 3,
        }
        try:
            committed = await repository.memory.commit_turn(
                owner,
                scope,
                event,
                prompt,
                f"这是第{number + 1}轮的本地合成回复，未调用真实模型。",
                [],
                context.epoch,
                turns=settings.context_turns,
                chars=settings.context_max_chars,
                context=context,
            )
        except Exception as exc:
            # Preserve an unknown outcome rather than manufacturing completion
            # or changing a safety gate merely to obtain consumption numbers.
            committed = None
            record["commit_error"] = type(exc).__name__
        record["fixture_reply_committed"] = committed
        if committed:
            repository.finish(event)
        elif committed is False:
            repository.store._finish(event, "failed", "synthetic_context_commit_rejected")
        with repository.store._connect() as conn:
            persisted = conn.execute(
                "SELECT status FROM dialogue_read_receipts WHERE event_id=?", (event,)
            ).fetchone()
            record["persisted_read_receipt_status"] = persisted[0] if persisted else None
            record["persisted_memory_read_rows"] = conn.execute(
                "SELECT COUNT(*) FROM dialogue_memory_reads WHERE event_id=?", (event,)
            ).fetchone()[0]
            record["event_status_after"] = conn.execute(
                "SELECT status FROM events WHERE id=?", (event,)
            ).fetchone()[0]
        records.append(record)
    measured = [r for r in records if "prepare_error" not in r and "capture_error" not in r]
    checks = (
        "prepare_application_state_unchanged",
        "memory_character_budget_respected",
        "history_character_budget_respected",
        "selected_item_budget_respected",
        "fixture_reply_committed",
    )
    return {
        "profile": profile_name,
        "rank": rank,
        "injected_rank_failure": inject_failure,
        "budgets": {**PROFILES[profile_name], "recall_limit": 3},
        "episode_fixture_actual_statuses": repository.context_fixture_episode_statuses,
        "fusion_default_before_and_after": settings.memory_fusion_enabled,
        "retrieval_status_counts": dict(
            Counter(r.get("retrieval_status", "prepare_error") for r in records)
        ),
        "memory_prompt_characters": distribution([r["memory_prompt_characters"] for r in measured]),
        "history_content_characters": distribution(
            [r["history_content_characters"] for r in measured]
        ),
        "prepared_memory_and_history_text_characters": distribution(
            [r["prepared_memory_and_history_text_characters"] for r in measured]
        ),
        "unique_memory_revision_dependencies": distribution(
            [r["unique_memory_revision_dependencies"] for r in measured]
        ),
        "prepare_errors": sum("prepare_error" in r for r in records),
        "capture_errors": sum("capture_error" in r for r in records),
        "commit_errors": sum("commit_error" in r for r in records),
        "invariant_violations": [
            {"turn": r["turn"], "check": key} for r in measured for key in checks if not r[key]
        ],
        "turns": records,
    }


async def run():
    before = source_manifest()
    with tempfile.TemporaryDirectory(prefix="nianqing-m3b-context-") as directory:
        results = []
        for profile in PROFILES:
            for rank in (False, True):
                results.append(
                    await measure(Path(directory) / f"{profile}-{rank}.sqlite3", profile, rank=rank)
                )
        results.append(
            await measure(
                Path(directory) / "rank-failure.sqlite3", "default", rank=True, inject_failure=True
            )
        )
    after = source_manifest()
    stable = before == after
    return {
        "stage": "Memory V2.1 M3-B prepared-context consumption",
        "scope": "Exact DialogueContext component lengths and real synthetic SQLite read receipts; not a Provider wire/token measurement.",
        "data_origin": "Independent inline synthetic corpus and eight natural multi-turn questions; no gold or holdout file opened.",
        "seed": SEED,
        "runtime": "Real MemoryStore prepare/capture_reads/commit_turn; deterministic fixture replies, no AstrBot runtime or Provider invoked by this script.",
        "actual_provider_calls": 0,
        "actual_qq_calls": 0,
        "paid_service_calls": 0,
        "tokenizer_used": None,
        "actual_token_count_measured": False,
        "diagnostics_are_model_tokens": False,
        "omitted_components": [
            "persona_prompt",
            "social_prompt",
            "activity_prompt",
            "visual_prompt",
            "speech_prompt",
            "Provider serialization and role/framing tokens",
        ],
        "summation_rule": "memory_prompt + history content lengths only. Retrieval diagnostics, JSON projections and repeated fact objects must not be added as if they were extra Provider input.",
        "readonly_fingerprint_scope": "Existing benchmark application-state fingerprint; harness events/runs/audit and sqlite internal tables excluded. Separate real-framework test snapshots every persisted table.",
        "source_stable": stable,
        "source_sha256": before,
        "changed_source_sha256_after": after if not stable else None,
        "results": results,
        "total_measured_turns": sum(len(r["turns"]) for r in results),
        "prepare_errors": sum(r["prepare_errors"] for r in results),
        "capture_errors": sum(r["capture_errors"] for r in results),
        "commit_errors": sum(r["commit_errors"] for r in results),
        "invariant_violations": sum(len(r["invariant_violations"]) for r in results)
        + int(not stable),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--report", type=Path, default=Path("/tmp/nianqing-m3b-context-consumption.json")
    )
    args = parser.parse_args()
    report = asyncio.run(run())
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(
        json.dumps(
            {
                key: report[key]
                for key in (
                    "total_measured_turns",
                    "prepare_errors",
                    "capture_errors",
                    "commit_errors",
                    "invariant_violations",
                    "actual_token_count_measured",
                )
            },
            ensure_ascii=False,
        )
    )
    return (
        0
        if not (
            report["prepare_errors"]
            or report["capture_errors"]
            or report["commit_errors"]
            or report["invariant_violations"]
        )
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
