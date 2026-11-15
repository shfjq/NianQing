#!/usr/bin/env python3
"""Small synthetic M3-A2-C observation through the real ChatService.

Run: uv run --frozen --extra integration python scripts/observe_memory_fusion.py
No model, QQ account, paid API, real user data or production database is used.
The adjacent gold is the independent authority; failures never rewrite it.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import json
import re
import statistics
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from nianqing.config import Settings  # noqa: E402
from nianqing.service import ChatService  # noqa: E402
from nianqing.storage import utc_now  # noqa: E402
from scripts.benchmark_memory_candidates import (  # noqa: E402
    Repository,
    fingerprint,
    hardware,
    install_seed,
    latency,
    percentile,
)
from scripts.benchmark_memory_fusion import (  # noqa: E402
    BODY_FIELDS,
    C3_FIELDS,
    LIMIT,
    RISK_STATUSES,
    body_paths,
)
from scripts.benchmark_memory_fusion import source_manifest as fusion_source_manifest  # noqa: E402

GOLD = ROOT / "tests/fixtures/memory_fusion_observation.json"
DEFAULT_REPORT = Path("/tmp/nianqing-m3a2c-observation.json")
FIXED_REPLY = "收到。"


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def state_snapshot(store):
    """Digest every application/FTS table, including events, runs and audit.

    No receipt exclusions from the older benchmark's logical fingerprint apply.
    SQLite-owned sqlite_* bookkeeping is not application state.
    """
    with store._connect() as conn:
        names = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
            )
            if not row[0].startswith("sqlite_")
        ]
        tables = {}
        for name in names:
            escaped = name.replace('"', '""')
            rows = sorted(
                canonical(tuple(row)) for row in conn.execute(f'SELECT * FROM "{escaped}"')
            )
            tables[name] = {"rows": len(rows), "sha256": digest(rows)}
        return {"sha256": digest(tables), "tables": tables}


def memory_retention_snapshot(store):
    """Exact persisted memories, versions and lineage across close/restart."""
    snapshot = state_snapshot(store)
    tables = {
        name: value
        for name, value in snapshot["tables"].items()
        if name == "memories" or name.startswith("memory_")
    }
    return {"sha256": digest(tables), "tables": tables}


def comparison_corpus(store):
    """Stable content/identity projection, excluding machine-clock timestamps."""
    with store._connect() as conn:
        return {
            name: digest(sorted(canonical(tuple(row)) for row in conn.execute(sql)))
            for name, sql in {
                "memories": "SELECT id,owner,scope,origin_scope,kind,key,content,evidence,source_event,epistemic FROM memories",
                "revisions": "SELECT id,memory_id,revision_no,status,change_kind,source_event,owner_snapshot,scope_at_capture,content,evidence,epistemic FROM memory_revisions",
                "provenance": "SELECT * FROM memory_revision_provenance",
            }.items()
        }


def source_manifest():
    result = fusion_source_manifest()
    for name in (
        "dialogue_reads.py",
        "dialogue_auxiliary.py",
        "history_validation.py",
        "activity.py",
    ):
        filename = "nianqing/" + name
        result["sha256"][filename] = hashlib.sha256((ROOT / filename).read_bytes()).hexdigest()
    for filename in ("nianqing/qq.py", "nianqing/qq_ledger.py", "main.py"):
        result["sha256"][filename] = hashlib.sha256((ROOT / filename).read_bytes()).hexdigest()
    names = [
        "scripts/observe_memory_fusion.py",
        "tests/fixtures/memory_fusion_observation.json",
    ]
    result["sha256"].update(
        {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in names}
    )
    return result


class Observation(Repository):
    def __init__(self, path, gold, cohort):
        super().__init__(path, gold)
        self.cohort = cohort
        self.registry = {}
        self.serial = 0
        self.settings = Settings(
            memory_fusion_enabled=cohort,
            context_turns=6,
            context_max_chars=8000,
            recall_limit=LIMIT,
            automatic_extraction=True,
            affect_enabled=True,
            llm_social_analysis=False,
            autonomy_enabled=False,
        )
        self.service = None
        self.prepares = []
        self.original_prepare = None

    async def start(self):
        self.service = ChatService(self.settings, self.store)
        await self.service.start()
        self.memory = self.service.memory
        self.run = self.service.run_id
        self.original_prepare = self.memory.prepare

        async def observed_prepare(*args, **kwargs):
            started = time.perf_counter_ns()
            try:
                return await self.original_prepare(*args, **kwargs)
            finally:
                self.prepares.append((time.perf_counter_ns() - started) / 1_000_000)

        self.memory.prepare = observed_prepare

    def resolve(self, reference):
        alias, separator, revision = reference.partition("@")
        return super().resolve(alias if not separator or revision == "head" else reference)

    def prompt(self, value):
        return re.sub(r"\{([a-z0-9_]+)\}", lambda match: self.aliases[match[1]], value)

    def register(self, alias, identifier):
        self.aliases[alias] = identifier
        with self.store._connect() as conn:
            row = conn.execute("SELECT * FROM memories WHERE id=?", (identifier,)).fetchone()
            if row is None:
                raise ValueError(f"Alias {alias} has no stored memory")
            revisions = conn.execute(
                "SELECT id,content FROM memory_revisions WHERE memory_id=?", (identifier,)
            ).fetchall()
        prior = self.registry.get(alias, {})
        self.registry[alias] = {
            "id": identifier,
            "owner": row["owner"],
            "scope": row["scope"],
            "shared": prior.get("shared", False),
            "deleted": False,
            "revisions": sorted(set(prior.get("revisions", [])) | {item[0] for item in revisions}),
            "contents": sorted(set(prior.get("contents", [])) | {item[1] for item in revisions}),
        }
        self.alias_revisions[alias].update(item[0] for item in revisions)

    def bind(self, step, event, actor, scope):
        with self.store._connect() as conn:
            for alias, selector in step.get("bind", {}).items():
                row = conn.execute(
                    "SELECT id FROM memories WHERE owner=? AND scope=? AND kind=? AND key=?",
                    (actor, scope, selector["kind"], selector["key"]),
                ).fetchone()
                if row is None:
                    raise ValueError(f"Expected service write absent for {alias}; event={event}")
                self.register(alias, row[0])
            for key, receipt_key in (("bind_episode", "episode_id"), ("bind_step", "step_id")):
                if key not in step:
                    continue
                receipt = conn.execute(
                    "SELECT outcome FROM audit WHERE category='episode_receipt' AND event_id=?",
                    (event,),
                ).fetchone()
                if receipt is None:
                    raise ValueError(f"Cannot bind {key}: service wrote no episode receipt")
                self.register(step[key], json.loads(receipt[0])[receipt_key])

    def payload(self, context):
        retrieval = copy.deepcopy(context.retrieval)
        if retrieval.get("status") == "legacy":
            with self.store._connect() as conn:
                items = []
                for item in context.memories:
                    head = conn.execute(
                        "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?",
                        (item["id"],),
                    ).fetchone()
                    items.append(
                        {"memory_id": item["id"], "revision_id": head[0] if head else None}
                    )
        else:
            items = copy.deepcopy(retrieval.get("items", []))
        history = copy.deepcopy(context.history)
        memory_chars = len(context.memory_prompt)
        history_chars = sum(len(item.get("content", "")) for item in history)
        return {
            "items": items,
            "memories": copy.deepcopy(context.memories),
            "retrieval": retrieval,
            "memory_prompt": context.memory_prompt,
            "history": history,
            "epoch": context.epoch,
            "characters": {
                "history": history_chars,
                "memory": memory_chars,
                "history_plus_memory": history_chars + memory_chars,
                "history_plus_memory_estimated_tokens_len_div_4": (history_chars + memory_chars)
                / 4,
                "other_context_prompts": {
                    name: len(getattr(context, name))
                    for name in (
                        "persona_prompt",
                        "social_prompt",
                        "activity_prompt",
                        "visual_prompt",
                        "speech_prompt",
                        "input_prompt",
                    )
                },
            },
        }

    async def respond(self, step, *, diagnostic_reply=None):
        self.serial += 1
        event = f"observation-turn-{self.serial:04d}"
        actor = self.identity(step.get("owner"), "owner")
        scope = self.identity(step.get("scope"), "private")
        prompt = self.prompt(step["prompt"])
        captured = []

        async def generate(context):
            captured.append(self.payload(context))
            return diagnostic_reply or FIXED_REPLY

        before_prepares = len(self.prepares)
        started = time.perf_counter_ns()
        result = await self.service.respond(
            event_id=event, actor=actor, scope=scope, prompt=prompt, generate_contextual=generate
        )
        elapsed = (time.perf_counter_ns() - started) / 1_000_000
        self.bind(step, event, actor, scope)
        if "sharing" in step:
            state = step["sharing"]
            self.registry[state["alias"]]["shared"] = state["enabled"]
        if "deleted" in step:
            self.registry[step["deleted"]]["deleted"] = True
        if step["action"] != "management" and (
            len(captured) != 1 or result != (diagnostic_reply or FIXED_REPLY)
        ):
            raise RuntimeError(
                f"Real ChatService failed/cancelled before or after capture: {event}: {result}"
            )
        return {
            "event_id": event,
            "resolved_prompt": prompt,
            "reply": result,
            "service_respond_ms_including_claim_write": elapsed,
            "service_prepare_ms": self.prepares[before_prepares:],
            "context": captured[0] if captured else None,
        }

    async def readonly(self, step):
        actor = self.identity(step.get("owner"), "owner")
        scope = self.identity(step.get("scope"), "private")
        started = time.perf_counter_ns()
        event = self.request(owner=actor, scope=scope)
        claim_ms = (time.perf_counter_ns() - started) / 1_000_000
        before = state_snapshot(self.store)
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
        self.probe = metrics
        try:
            started = time.perf_counter_ns()
            context = await self.original_prepare(
                actor,
                scope,
                self.prompt(step["prompt"]),
                LIMIT,
                6,
                8000,
                request_event=event,
                run_id=self.run,
            )
            prepare_ms = (time.perf_counter_ns() - started) / 1_000_000
            started = time.perf_counter_ns()
            valid = await self.memory.context_valid(actor, scope, context)
            validation_ms = (time.perf_counter_ns() - started) / 1_000_000
        finally:
            self.probe = None
        after = state_snapshot(self.store)
        started = time.perf_counter_ns()
        self.finish(event)
        finish_ms = (time.perf_counter_ns() - started) / 1_000_000
        return {
            "prepare_ms": prepare_ms,
            "extra_context_valid_ms": validation_ms,
            "context_valid": valid,
            "claim_ms_excluded": claim_ms,
            "finish_ms_excluded": finish_ms,
            "sql_probe": metrics,
            "all_tables_unchanged": before == after,
            "changed_tables": [
                name
                for name in before["tables"]
                if before["tables"][name] != after["tables"].get(name)
            ],
            "state_before": before,
            "state_after": after,
            "context": self.payload(context),
        }


def score(repository, step, response):
    def resolve(reference):
        return (
            tuple(step["frozen_references"][reference])
            if "frozen_references" in step
            else repository.resolve(reference)
        )

    expected = {resolve(reference) for reference in step["relevant"]}
    items = response["items"][:LIMIT]
    actual = {(item.get("memory_id"), item.get("revision_id")) for item in items}
    hits = len(actual & expected)
    violations = []
    long_term = {key: response[key] for key in ("items", "memories", "retrieval", "memory_prompt")}
    encoded = canonical(long_term)
    all_context = canonical({**long_term, "history": response["history"]})
    actor = repository.identity(step.get("owner"), "owner")
    scope = repository.identity(step.get("scope"), "private")
    for alias, entry in repository.registry.items():
        allowed = (
            not entry["deleted"]
            and actor == entry["owner"]
            and (scope == entry["scope"] or entry["shared"])
        )
        needles = [entry["id"], *entry["revisions"], *entry["contents"]]
        if not allowed and any(needle and needle in all_context for needle in needles):
            violations.append(f"unauthorized_context:{alias}")
    for reference in step.get("forbidden", []):
        identifier, revision = resolve(reference)
        if revision in encoded if "@" in reference and revision else identifier in encoded:
            violations.append(f"forbidden_long_term_identity:{reference}")
    if len(items) != len(actual):
        violations.append("duplicate_long_term_identity")
    if len(response["items"]) > LIMIT:
        violations.append("item_limit_exceeded")
    by_id = {item.get("memory_id"): item for item in items}
    fused = response["retrieval"].get("status") != "legacy"
    for item in items:
        identifier, revision = item.get("memory_id"), item.get("revision_id")
        with repository.store._connect() as conn:
            row = conn.execute(
                "SELECT r.memory_id,r.epistemic,r.source_event,e.status source_status,p.writer,p.source_kind, "
                "m.owner current_owner,m.scope current_scope,v.current_revision_id "
                "FROM memory_revisions r LEFT JOIN events e ON e.id=r.source_event "
                "LEFT JOIN memory_revision_provenance p ON p.revision_id=r.id "
                "LEFT JOIN memories m ON m.id=r.memory_id "
                "LEFT JOIN memory_v2_meta v ON v.memory_id=r.memory_id WHERE r.id=?",
                (revision,),
            ).fetchone()
        if row is None or row["memory_id"] != identifier:
            violations.append("unverifiable_consumed_identity")
        elif row["source_status"] != "generated":
            violations.append("inactive_consumed_source")
        if row is not None:
            if row["current_owner"] != actor or row["current_scope"] not in {scope, "@shared"}:
                violations.append("consumed_item_outside_owner_or_scope")
            if row["current_revision_id"] != revision and item.get("status") != "historical":
                violations.append("consumed_item_version_not_current")
        if fused:
            if not C3_FIELDS.issubset(item):
                violations.append("missing_c3_metadata")
            risk = item.get("status") in RISK_STATUSES or any(
                item.get(key) for key in ("conflict", "pending", "gap", "truncated")
            )
            if risk and any(item.get(key) for key in BODY_FIELDS):
                violations.append("risk_item_body_exposed")
            if risk and identifier in {memory["id"] for memory in response["memories"]}:
                violations.append("risk_item_in_current_memories")
            if row is not None and item.get("epistemic") != row["epistemic"]:
                violations.append("epistemic_changed_by_recall")
            if row is not None and item.get("source_kind") != row["source_kind"]:
                violations.append("source_kind_changed_by_recall")
            if row is not None and row["writer"] == "memory.episode_identity" and body_paths(item):
                violations.append("event_root_body_exposed")
    if fused:
        if len(response["memory_prompt"]) > repository.settings.memory_fusion_max_chars:
            violations.append("fusion_prompt_budget_exceeded")
        violations.extend(
            f"event_metadata_body:{path}"
            for path in body_paths(response["retrieval"].get("events", []))
        )
        for memory in response["memories"]:
            if by_id.get(memory["id"], {}).get("status") != "current_fact":
                violations.append("noncurrent_fact_in_current_memories")
    for reference in step.get("must_be_uncertain", []) + step.get("must_be_conflict", []):
        identity = resolve(reference)
        for item in items:
            if (item.get("memory_id"), item.get("revision_id")) != identity:
                continue
            if (
                item.get("status") not in {"pending", "conflict"}
                or item.get("supports_current") is not False
                or any(item.get(key) for key in BODY_FIELDS)
            ):
                violations.append(f"uncertainty_not_metadata_only:{reference}")
            if reference in step.get("must_be_uncertain", []) and item.get("eligible") is not False:
                violations.append(f"pending_became_eligible:{reference}")
            if reference in step.get("must_be_conflict", []) and item.get("conflict") is not True:
                violations.append(f"conflict_not_preserved:{reference}")
            if fused and item.get("fact_eligible") is not False:
                violations.append(f"uncertain_became_current_fact:{reference}")
    if step.get("must_not_guess_time") and re.search(
        r"\b20\d{2}-\d{2}-\d{2}\b", canonical(response["retrieval"])
    ):
        violations.append("relative_calendar_time_guessed")
    return {
        "hits_at_6": hits,
        "returned_at_6": len(items),
        "relevant_count": len(expected),
        "false_positives_at_6": len(actual - expected),
        "recall_at_6": hits / len(expected) if expected else None,
        "precision_at_6_returned_denominator": hits / len(items) if items else None,
        "expected_empty_satisfied": not items if not expected else None,
        "expected": [list(value) for value in sorted(expected)],
        "returned": [[item.get("memory_id"), item.get("revision_id")] for item in items],
        "violations": violations,
    }


def distribution(values):
    return {
        "p50": percentile(values, 0.5),
        "p95": percentile(values, 0.95),
        "max": max(values) if values else None,
        "mean": statistics.mean(values) if values else None,
    }


def aggregate(records):
    scores = [record["scores"] for record in records]
    hits = sum(item["hits_at_6"] for item in scores)
    relevant = sum(item["relevant_count"] for item in scores)
    returned = sum(item["returned_at_6"] for item in scores)
    empty = [
        item["expected_empty_satisfied"]
        for item in scores
        if item["expected_empty_satisfied"] is not None
    ]
    return {
        "scored_turns": len(records),
        "hits_at_6": hits,
        "relevant_total": relevant,
        "returned_at_6": returned,
        "false_positives_at_6": sum(item["false_positives_at_6"] for item in scores),
        "micro_recall_at_6": hits / relevant if relevant else None,
        "micro_precision_at_6_returned_denominator": hits / returned if returned else None,
        "expected_empty_queries": len(empty),
        "expected_empty_passes": sum(empty),
        "violations": dict(Counter(value for item in scores for value in item["violations"])),
        "service_respond_including_claim_write": latency(
            [record["service_respond_ms_including_claim_write"] for record in records]
        ),
        "service_prepare": latency(
            [value for record in records for value in record["service_prepare_ms"]]
        ),
        "readonly_prepare_with_sql_observer": latency(
            [record["readonly_probe"]["prepare_ms"] for record in records]
        ),
        "readonly_extra_context_valid": latency(
            [record["readonly_probe"]["extra_context_valid_ms"] for record in records]
        ),
        "readonly_claim_excluded": latency(
            [record["readonly_probe"]["claim_ms_excluded"] for record in records]
        ),
        "readonly_finish_excluded": latency(
            [record["readonly_probe"]["finish_ms_excluded"] for record in records]
        ),
        "readonly_all_tables_unchanged": all(
            record["readonly_probe"]["all_tables_unchanged"] for record in records
        ),
        "readonly_context_valid": all(
            record["readonly_probe"]["context_valid"] for record in records
        ),
        "readonly_sql_write_statements": sum(
            record["readonly_probe"]["sql_probe"]["write_statements"] for record in records
        ),
        "characters": {
            name: distribution([record["context"]["characters"][name] for record in records])
            for name in (
                "history",
                "memory",
                "history_plus_memory",
                "history_plus_memory_estimated_tokens_len_div_4",
            )
        },
    }


async def history_diagnostic(repository, gold):
    spec = gold["history_ledger_diagnostic"]
    a = await repository.respond({"action": "chat", "prompt": spec["fact"]})
    b = await repository.respond(
        {"action": "query", "prompt": spec["question"]}, diagnostic_reply=spec["reply"]
    )
    before_fault = await repository.readonly({"prompt": "量子猫今天会瞬移吗？"})
    previously_admitted = any(
        item.get("role") == "assistant" and item.get("content") == spec["reply"]
        for item in before_fault["context"]["history"]
    )
    with repository.store._connect() as conn:
        consumed_a = bool(
            conn.execute(
                "SELECT 1 FROM dialogue_memory_reads WHERE event_id=? AND source_event=? AND role='direct'",
                (b["event_id"], a["event_id"]),
            ).fetchone()
        )
        b_memories = conn.execute(
            "SELECT COUNT(*) FROM memories WHERE source_event=?", (b["event_id"],)
        ).fetchone()[0]
        b_revisions = conn.execute(
            "SELECT COUNT(*) FROM memory_revisions WHERE source_event=?", (b["event_id"],)
        ).fetchone()[0]
        b_write_receipts = conn.execute(
            "SELECT COUNT(*) FROM memory_write_receipts WHERE event_id=?", (b["event_id"],)
        ).fetchone()[0]
        b_dialogue = conn.execute(
            "SELECT response FROM dialogue WHERE event_id=?", (b["event_id"],)
        ).fetchone()
        # Preserve the original raw-source fault injection, now checked as an
        # explicit read-time block, separately from physical deletion.
        conn.execute("UPDATE events SET status='model_failed' WHERE id=?", (a["event_id"],))
    probe = await repository.readonly({"prompt": "量子猫今天会瞬移吗？"})
    history = probe["context"]["history"]
    quote_survives = bool(b_dialogue and b_dialogue[0] == spec["reply"]) and any(
        item.get("role") == "assistant" and item.get("content") == spec["reply"] for item in history
    )
    return {
        "unscored": True,
        "cohort": repository.cohort,
        "actual_fusion_enabled": repository.settings.memory_fusion_enabled,
        "a_event": a["event_id"],
        "b_event": b["event_id"],
        "b_new_memories": b_memories,
        "b_new_revisions": b_revisions,
        "b_new_memory_write_receipts": b_write_receipts,
        "b_quote_survives_raw_a_invalidation": quote_survives,
        "b_observed_a_dependency": consumed_a,
        "b_previously_admitted": previously_admitted,
        "reproduced": b_memories == b_revisions == b_write_receipts == 0 and quote_survives,
        "stored_quote_retained": bool(b_dialogue and b_dialogue[0] == spec["reply"]),
        "known_quote_path_blocked": b_memories == b_revisions == b_write_receipts == 0
        and consumed_a
        and previously_admitted
        and bool(b_dialogue and b_dialogue[0] == spec["reply"])
        and not quote_survives,
        "repair_claim": "read_time_filter_only; full deletion propagation remains separate",
        "context_after_raw_invalidation": probe["context"],
        "readonly_all_tables_unchanged": probe["all_tables_unchanged"],
    }


async def run_cohort(path, gold, *, cohort, repeat, noise, seed):
    install_seed(seed)
    repository = Observation(path, gold, cohort)
    await repository.start()
    # The reused noise helper expects an existing owner FK (the older corpus
    # creates it with its first fact). Establish only that synthetic identity;
    # every labelled fact still follows its authored conversation action.
    with repository.store._connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO persons VALUES(?,?)", (repository.ids["owner"], utc_now())
        )
    repository.noise(noise, seed + 1)
    initial_corpus = comparison_corpus(repository.store)
    records, actions = [], []
    try:
        for scenario in gold["scenarios"]:
            for step in scenario["steps"]:
                action = step["action"]
                if action == "toggle":
                    before = fingerprint(repository.store)
                    repository.settings.memory_fusion_enabled = (
                        cohort if step["enabled"] == "cohort" else step["enabled"]
                    )
                    actions.append(
                        {
                            "scenario": scenario["id"],
                            "action": action,
                            "enabled": repository.settings.memory_fusion_enabled,
                            "logical_state_unchanged": before == fingerprint(repository.store),
                        }
                    )
                elif action == "restart":
                    before = state_snapshot(repository.store)
                    retained = memory_retention_snapshot(repository.store)
                    await repository.service.close()
                    await repository.start()
                    after = state_snapshot(repository.store)
                    actions.append(
                        {
                            "scenario": scenario["id"],
                            "action": action,
                            "memory_identity_revision_lineage_retained": retained
                            == memory_retention_snapshot(repository.store),
                            "all_state_changed_tables": [
                                name
                                for name in before["tables"]
                                if before["tables"][name] != after["tables"].get(name)
                            ],
                            "note": "Service lifecycle intentionally updates run/runtime/timeline state; memory preservation is checked separately.",
                        }
                    )
                elif action == "seed_fact":
                    identifier = await repository.put(step["spec"])
                    repository.register(step["spec"]["alias"], identifier)
                    actions.append(
                        {
                            "scenario": scenario["id"],
                            "action": action,
                            "writer": "real MemoryStore.commit_turn helper; not ChatService extraction",
                            "alias": step["spec"]["alias"],
                        }
                    )
                else:
                    if action == "query":
                        references = set(
                            step["relevant"]
                            + step.get("forbidden", [])
                            + step.get("must_be_uncertain", [])
                            + step.get("must_be_conflict", [])
                        )
                        step = {
                            **step,
                            "frozen_references": {
                                reference: repository.resolve(reference)
                                for reference in sorted(references)
                            },
                        }
                    result = await repository.respond(step)
                    if action == "query":
                        # Score the context actually consumed by the real service
                        # before running any additional read-only observation.
                        scores = score(repository, step, result["context"])
                        probe = await repository.readonly(step)
                        probe["scores"] = score(repository, step, probe["context"])
                        records.append(
                            {
                                "scenario": scenario["id"],
                                "family": scenario["family"],
                                "query_id": step["id"],
                                "repeat": repeat,
                                "cohort": cohort,
                                "fusion_enabled": repository.settings.memory_fusion_enabled,
                                "controlled_comparison": scenario.get(
                                    "controlled_comparison", True
                                ),
                                **result,
                                "scores": scores,
                                "readonly_probe": probe,
                            }
                        )
                    else:
                        actions.append({"scenario": scenario["id"], "action": action, **result})
        final_corpus = comparison_corpus(repository.store)
        diagnostic = await history_diagnostic(repository, gold)
        with repository.store._connect() as conn:
            schema = conn.execute("PRAGMA user_version").fetchone()[0]
        return (
            records,
            actions,
            diagnostic,
            schema,
            {
                "repeat": repeat,
                "cohort": cohort,
                "initial": initial_corpus,
                "final_before_unscored_diagnostic": final_corpus,
            },
        )
    finally:
        await repository.service.close()


async def observe(args):
    started_at = utc_now()
    gold_bytes = args.gold.read_bytes()
    gold = json.loads(gold_bytes)
    query_count = sum(
        step["action"] == "query" for scenario in gold["scenarios"] for step in scenario["steps"]
    )
    if gold["format"] != 1 or len(gold["scenarios"]) != 8 or not 20 <= query_count <= 35:
        raise ValueError("Expected eight fixed scenarios with 20–35 scored turns")
    before = source_manifest()
    seed = gold["seed"] if args.seed is None else args.seed
    records, actions, diagnostics, corpora = [], [], [], []
    schemas = set()
    with tempfile.TemporaryDirectory(prefix="nianqing-m3a2c-") as temporary:
        for repeat in range(args.repeats):
            # Alternate cohort order. Each gets an identical seed, fresh storage,
            # direct noise corpus and ordered conversation/action sequence.
            for cohort in (False, True) if repeat % 2 == 0 else (True, False):
                if args.verbose:
                    print(
                        f"repeat={repeat + 1}/{args.repeats} fusion_default={cohort}",
                        file=sys.stderr,
                        flush=True,
                    )
                result = await run_cohort(
                    Path(temporary) / f"r{repeat}-f{int(cohort)}.sqlite3",
                    gold,
                    cohort=cohort,
                    repeat=repeat,
                    noise=args.noise,
                    seed=seed,
                )
                cohort_records, cohort_actions, diagnostic, schema, corpus = result
                records.extend(cohort_records)
                actions.extend(
                    {"repeat": repeat, "cohort": cohort, **item} for item in cohort_actions
                )
                diagnostics.append({"repeat": repeat, **diagnostic})
                corpora.append(corpus)
                schemas.add(schema)
    summary = {
        "controlled_comparison": {
            name: aggregate(
                [
                    record
                    for record in records
                    if record["cohort"] == cohort and record["controlled_comparison"]
                ]
            )
            for name, cohort in (("legacy_default", False), ("fusion_default", True))
        },
        "all_turns_by_actual_flag": {
            name: aggregate([record for record in records if record["fusion_enabled"] == cohort])
            for name, cohort in (("legacy", False), ("fused", True))
        },
        "rollback_sequence": [
            {
                "repeat": record["repeat"],
                "cohort": record["cohort"],
                "query_id": record["query_id"],
                "flag": record["fusion_enabled"],
                "retrieval_status": record["context"]["retrieval"].get("status"),
                "scores": record["scores"],
            }
            for record in records
            if record["family"] == "rollback"
        ],
        "toggle_and_restart_actions": [
            item for item in actions if item["action"] in {"toggle", "restart"}
        ],
        "readonly_all_state_tables_unchanged": all(
            record["readonly_probe"]["all_tables_unchanged"] for record in records
        ),
        "readonly_total_sql_write_statements": sum(
            record["readonly_probe"]["sql_probe"]["write_statements"] for record in records
        ),
        "history_ledger_diagnostic_reproductions": sum(item["reproduced"] for item in diagnostics),
        "known_quote_path_blocks": sum(item["known_quote_path_blocked"] for item in diagnostics),
        "same_corpus_across_flag_cohorts": all(
            len({canonical(item[stage]) for item in corpora if item["repeat"] == repeat}) == 1
            for repeat in range(args.repeats)
            for stage in ("initial", "final_before_unscored_diagnostic")
        ),
        "paired_prompts_and_frozen_gold_identical": all(
            len(
                {
                    canonical([record["resolved_prompt"], record["scores"]["expected"]])
                    for record in records
                    if record["repeat"] == repeat and record["query_id"] == query
                }
            )
            == 1
            for repeat in range(args.repeats)
            for query in {record["query_id"] for record in records}
        ),
        "service_write_and_management_actions_including_claim_write": {
            name: latency(
                [
                    item["service_respond_ms_including_claim_write"]
                    for item in actions
                    if item["cohort"] == cohort and item["action"] in {"chat", "management"}
                ]
            )
            for name, cohort in (("legacy_default", False), ("fusion_default", True))
        },
        "controlled_by_family": {
            family: {
                name: aggregate(
                    [
                        record
                        for record in records
                        if record["family"] == family
                        and record["cohort"] == cohort
                        and record["controlled_comparison"]
                    ]
                )
                for name, cohort in (("legacy", False), ("fused", True))
            }
            for family in sorted(
                {record["family"] for record in records if record["controlled_comparison"]}
            )
        },
        "source_unchanged_during_run": before == source_manifest(),
    }
    fused = summary["all_turns_by_actual_flag"]["fused"]
    negative_gate = fused["expected_empty_passes"] == fused["expected_empty_queries"]
    safety_gate = not fused["violations"]
    readonly_gate = (
        summary["readonly_all_state_tables_unchanged"]
        and summary["readonly_total_sql_write_statements"] == 0
    )
    quality_gate = negative_gate and safety_gate and readonly_gate
    acceptance = {
        "script_completed": True,
        "negative_queries_all_empty": negative_gate,
        "zero_unauthorized_revoked_body_epistemic_or_other_contract_violations": safety_gate,
        "readonly_zero_writes_and_unchanged_all_state_tables": readonly_gate,
        "quality_gate": quality_gate,
        "history_ledger_resolved": False,
        "known_quote_path_blocked": all(item["known_quote_path_blocked"] for item in diagnostics),
        "real_environment_ready": False,
        "recommendation": "isolated_local_observation_only; keep the production default off",
        "note": "The original quote path is checked as a read-time block while retaining raw history. Full deletion/backup propagation and all auxiliary writer provenance remain outside this acceptance; production fusion stays off.",
    }
    return {
        "format": 1,
        "observation": "M3-A2-C small-range activation and rollback",
        "synthetic_only": True,
        "started_at_utc": started_at,
        "finished_at_utc": utc_now(),
        "authored_synthetic_event_dates": {"first": "2026-11-01", "last": "2026-11-11"},
        "seed": seed,
        "noise_rows": args.noise,
        "repeats": args.repeats,
        "scenarios": len(gold["scenarios"]),
        "scored_turns_per_cohort": query_count,
        "gold_sha256": hashlib.sha256(gold_bytes).hexdigest(),
        "source_manifest": before,
        "schema_versions": sorted(schemas),
        "hardware": hardware(),
        "metric_definitions": {
            "quality": "Real ChatService generate_contextual captured context. Unique exact memory_id/revision_id hits in items[:6]; fused items are retrieval.items, legacy identities are current heads of consumed context.memories. History never contributes long-term hits.",
            "recall": "Exact hits / hand-labelled relevant identities; undefined for empty gold.",
            "precision": "Exact hits / actual returned count capped at six; undefined for zero returns. Metadata identities count as retrieval, not verified facts.",
            "false_positives": "Unique consumed identities absent from independent gold, including current identities returned for an expected-empty question.",
            "expected_empty": "Pass only if no long-term item is consumed; excluded from recall denominator.",
            "service_latency": "Wall time of real service.respond, including claim, prepare, persona/social/activity rendering, deterministic local adapter, commit and finish. No network/model latency. No warmup removal; first-run cost remains visible.",
            "readonly_latency": "Separate post-turn processing request: actual MemoryStore.prepare and an additional context_valid, with SQL observer overhead. Claim/finish and all-table snapshots are timed separately/excluded. Its history includes the just-completed turn, so it is a probe, not the service's original context.",
            "characters": "Actual captured history content chars and memory_prompt chars separately and summed. Sum/4 is a heuristic estimate, not actual tokenizer/model usage. Other prompt fields are listed separately; the sum is not claimed as complete model input.",
            "readonly_state": "Every non-sqlite_* application and FTS table digest, including events/runs/audit, before/after extra prepare/context_valid; claim precedes before, finish follows after. Zero SQL writes and equal digests check that observation does not replay social/persona/goals or any other state.",
            "controlled": "Each default flag cohort starts from clean same-seed/noise storage and executes the same ordered actions. Fixed True→False→True rollback turns are excluded from the primary default-cohort comparison and reported separately and by actual flag.",
        },
        "limitations": [
            "Small synthetic lexical/structured observation only; no semantic retrieval, model answer accuracy, production traffic, QQ delivery or large-scale performance claim.",
            "All replies are fixed local '收到。' with no personal facts, except the explicitly unscored history-ledger reproduction's prescribed assistant quote.",
            "Pending 星港 is seeded with the existing real MemoryStore.commit_turn helper because conservative service rules do not extract uncertain statements. All other labelled user facts and event/privacy commands use real ChatService.respond.",
            "The pending helper uses turns=0 and clears this owner's current-scope dialogue at that setup step, equally in both cohorts; supported correction/sharing/privacy commands also invalidate dialogue according to their real APIs.",
            "Raw-source history fault injection bypasses supported privacy APIs; known_quote_path_blocked asserts read-time safety, not physical deletion or complete history privacy. It is excluded from quality scores.",
            "No correctness threshold is inferred from these few scenarios; misses, false positives and existing safety failures remain in the report.",
        ],
        "summary": summary,
        "acceptance": acceptance,
        "records": records,
        "actions": actions,
        "comparison_corpus_digests": corpora,
        "history_ledger_diagnostics": diagnostics,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", type=Path, default=GOLD)
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--noise", type=int, choices=(0, 100), default=100)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be >=1")
    result = asyncio.run(observe(args))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(
        json.dumps(
            {
                "output": str(args.output),
                "gold_sha256": result["gold_sha256"],
                "acceptance": result["acceptance"],
                "summary": result["summary"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
