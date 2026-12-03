"""Observed multi-turn inputs over isolated synthetic SQLite, never live QQ.

Each scenario uses explicitly authored fixture replies for its prelude, followed
by at most one separately authorized native model submission. This is not eight
fully real-model multi-turn conversations. Production flags/persona stay intact.
"""

from __future__ import annotations

import asyncio
import copy
import json
import os
import tempfile
from pathlib import Path

from experiments.daily_provider_eval.harness import (
    EXECUTION_KINDS,
    PreparationFinished,
    _CaseFile,
    _context,
    _event,
    _json_value,
    _plugin_class,
    _read_snapshot,
)

from .prompts import compose_system_prompt, variant_suffix
from .scenarios import corpus_sha256, scenarios


def _settings(provider_id: str, data_path: Path) -> dict:
    return {
        "provider_id": provider_id,
        "data_path": str(data_path),
        "context_turns": 6,
        "affect_enabled": True,
        "autonomy_enabled": False,
        "automatic_extraction": True,
        "llm_social_analysis": False,
        "llm_activity_planning": False,
        "qq": {"enabled": False},
        "tts": {"enabled": False, "chat_enabled": False, "send_enabled": False},
        "vision": {"enabled": False, "auto_emotes": False},
        "speech": {"enabled": False},
    }


def _observed_input(plugin, dialogue):
    snapshot = _read_snapshot(plugin, dialogue)
    snapshot["auxiliary_prompts"] = {
        key: getattr(dialogue, key)
        for key in ("persona_prompt", "social_prompt", "activity_prompt")
    }
    snapshot["history_message_count"] = len(dialogue.history)
    snapshot["history_turn_count"] = len(dialogue.history) // 2
    history_events = [entry[0] for entry in dialogue.read_receipt.history]
    if len(history_events) > 128:
        raise ValueError("Observed history budget exceeded")
    with plugin.store._connect() as conn:
        snapshot["upstream_read_receipts"] = [
            {
                "event_id": identifier,
                **{
                    table: [
                        dict(row)
                        for row in conn.execute(
                            f"SELECT * FROM {table} WHERE event_id=?", (identifier,)
                        )
                    ]
                    for table in (
                        "dialogue_read_receipts",
                        "dialogue_memory_reads",
                        "dialogue_history_reads",
                    )
                },
            }
            for identifier in history_events
        ]
    return snapshot


async def _state(plugin, identity):
    return {
        "relationship": _json_value(
            await plugin.service.social.relationship(identity.actor, identity.scope)
        ),
        "emotion": _json_value(
            await plugin.service.social.emotion(owner=identity.actor, scope=identity.scope)
        ),
    }


def _event_result(plugin, event_id):
    with plugin.store._connect() as conn:
        event = conn.execute("SELECT status FROM events WHERE id=?", (event_id,)).fetchone()
        persisted = {
            table: [
                dict(row)
                for row in conn.execute(f"SELECT * FROM {table} WHERE event_id=?", (event_id,))
            ]
            for table in (
                "dialogue_read_receipts",
                "dialogue_memory_reads",
                "dialogue_history_reads",
            )
        }
    return (event[0] if event else None), persisted


async def _question(
    plugin,
    scenario,
    question,
    identifier,
    artifact,
    record,
    *,
    fixture_reply=None,
    complete=None,
    variant="baseline",
):
    """Capture the actual main.py call, with every fixture callback labeled."""
    from astrbot.core.message.components import Plain
    from astrbot.core.provider.entities import LLMResponse

    event = _event(scenario, question, identifier)
    identity = plugin._ingress.reply_context(event)
    if identity is None:
        raise ValueError("Synthetic host event rejected")
    turn = {
        "event_id": identity.event_id,
        "question": question,
        "kind": "synthetic_fixture" if fixture_reply is not None else "terminal_evaluation",
        "status": "PREPARING",
        "input": None,
        "calls": [],
        "raw_reply": None,
        "final_reply": None,
        "event_status": None,
        "failure": None,
    }
    record["turns"].append(turn)
    original_capture = plugin.service.memory.capture_reads

    async def capture(owner, scope, dialogue, **kwargs):
        await original_capture(owner, scope, dialogue, **kwargs)
        turn["input"] = _observed_input(plugin, dialogue)
        artifact.save(record)

    plugin.service.memory.capture_reads = capture

    async def generate(**kwargs):
        source_args = _json_value(kwargs)
        is_extraction = "[NIANQING_MEMORY_EXTRACTION]" in kwargs.get("system_prompt", "")
        call = {
            "purpose": "fixture_extraction"
            if is_extraction
            else "fixture_reply"
            if fixture_reply is not None
            else "terminal_reply",
            "main_llm_kwargs": source_args,
            "actual_llm_kwargs": copy.deepcopy(source_args),
            "submission_status": "FIXTURE_ONLY"
            if fixture_reply is not None
            else "PREPARED_NOT_SUBMITTED",
            "raw_reply": None,
            "usage": None,
            "usage_status": "NOT_MEASURED",
        }
        turn["calls"].append(call)
        if fixture_reply is not None:
            text = '{"memories":[]}' if is_extraction else fixture_reply
            call["raw_reply"] = text
            record["fixture_callback_count"] += 1
            artifact.save(record)
            return LLMResponse(role="assistant", completion_text=text)
        if is_extraction or len(turn["calls"]) != 1 or turn["input"] is None:
            raise ValueError("Unexpected terminal model call")
        actual = dict(kwargs)
        actual["system_prompt"] = compose_system_prompt(kwargs.get("system_prompt", ""), variant)
        call["actual_llm_kwargs"] = _json_value(actual)
        turn["input"]["main_llm_kwargs"] = source_args
        turn["input"]["actual_llm_kwargs"] = call["actual_llm_kwargs"]
        turn["input"]["prompt_variant"] = variant
        turn["input"]["prompt_suffix"] = variant_suffix(variant)
        turn["input_gate"] = _input_gate(scenario, turn)
        artifact.save(record)
        if complete is None:
            turn["status"] = "PREPARED_NOT_SUBMITTED"
            artifact.save(record)
            raise PreparationFinished
        if turn["input_gate"]["status"] != "READY_FOR_AUTHORIZATION":
            turn["status"], turn["failure"] = "BLOCKED_INPUT_GAP", "REQUIRED_INPUT_MISSING"
            artifact.save(record)
            raise ValueError("Required context was not actually supplied")
        if record["provider_calls"]:
            raise PermissionError("ADDITIONAL_MODEL_CALL_FORBIDDEN")
        record["provider_calls"] = 1
        call["submission_status"] = "HANDED_TO_PROVIDER"
        turn["status"] = "IN_FLIGHT"
        artifact.save(record)
        try:
            response = await complete(actual)
        except asyncio.CancelledError:
            turn["failure"] = "PROVIDER_INTERRUPTED"
            artifact.save(record)
            raise
        except Exception:
            turn["failure"] = "PROVIDER_FAILED_OR_OUTCOME_UNKNOWN"
            artifact.save(record)
            raise
        if not isinstance(response, LLMResponse):
            raise ValueError("Native LLMResponse required")
        turn["raw_reply"] = response.completion_text if response.role == "assistant" else None
        call["raw_reply"] = turn["raw_reply"]
        if record["execution_kind"] == "real_provider":
            call["usage"] = _json_value(response.usage)
            call["usage_status"] = (
                "PROVIDER_REPORTED" if response.usage is not None else "NOT_MEASURED"
            )
        turn["status"] = "PROVIDER_RETURNED"
        artifact.save(record)
        if response.role != "assistant" or response.tools_call_name:
            raise ValueError("Only assistant text is accepted")
        return response

    plugin.context.llm_generate = generate
    try:
        try:
            final = [
                component.text
                async for result in plugin.chat(event, question)
                for component in result.chain
                if isinstance(component, Plain)
            ]
        except PreparationFinished:
            if complete is not None or fixture_reply is not None:
                raise
            turn["status"] = "PREPARED_NOT_SUBMITTED"
        else:
            turn["final_reply"] = "\n".join(final) if final else None
        turn["event_status"], turn["persisted_reads"] = _event_result(plugin, identity.event_id)
        if turn["status"] == "BLOCKED_INPUT_GAP":
            turn["final_reply"] = None
        elif turn["status"] != "PREPARED_NOT_SUBMITTED":
            if turn["event_status"] == "generated" and turn["final_reply"] is not None:
                turn["status"] = "FIXTURE_COMMITTED" if fixture_reply is not None else "COMPLETED"
            else:
                turn["status"] = "FAILED"
                turn["failure"] = turn["failure"] or "CONTEXT_OR_COMMIT_REJECTED"
        if fixture_reply is not None and turn["status"] != "FIXTURE_COMMITTED":
            raise ValueError("Fixture failed to commit through the original service")
        artifact.save(record)
        return turn
    finally:
        plugin.service.memory.capture_reads = original_capture


async def _managed_turn(plugin, scenario, step, index, aliases, artifact, record):
    """Use existing trusted service operations; never create SQL evidence rows."""
    question = step.statement
    if step.operation == "correct_preference":
        identity = plugin._ingress.reply_context(_event(scenario, question, "management-identity"))
        rows = await plugin.service.memory.list(identity.actor, identity.scope)
        matches = [row for row in rows if row["key"] == "preference:饮品"]
        if len(matches) != 1:
            raise ValueError("Unambiguous preference source required")
        question = f"记忆 纠正 {matches[0]['id']} {step.statement}"
    elif step.operation == "episode_start":
        question = f"事件 新建 {step.topic} | {step.occurred_at or ''} {step.statement}"
    elif step.operation in {"episode_progress", "episode_result"}:
        verb = "进展" if step.operation == "episode_progress" else "结果"
        question = (
            f"事件 {verb} {aliases[step.target_alias]} {step.occurred_at or ''} {step.statement}"
        )
    else:
        raise ValueError("Unknown management fixture operation")
    turn = await _question(
        plugin,
        scenario,
        question,
        f"managed-{index}",
        artifact,
        record,
        fixture_reply=step.fixture_reply,
    )
    turn["kind"] = "trusted_management_fixture"
    turn["operation"] = step.operation
    turn["known_event_time"] = step.occurred_at
    if step.operation.startswith("episode_"):
        with plugin.store._connect() as conn:
            receipt = conn.execute(
                "SELECT outcome FROM audit WHERE category='episode_receipt' AND event_id=?",
                (turn["event_id"],),
            ).fetchone()
        if receipt is None:
            raise ValueError("Actual episode write receipt required")
        result = json.loads(receipt[0])
        aliases[step.target_alias] = result["episode_id"]
        turn["episode_write_receipt"] = result
    artifact.save(record)


def _input_gate(scenario, terminal):
    supplied = terminal.get("input") or {}
    arguments = supplied.get("main_llm_kwargs")
    if not isinstance(arguments, dict):
        return {"status": "BLOCKED_INPUT_GAP", "missing": ["actual_terminal_context"]}
    # The current question is not historical evidence. Neither is a style
    # suffix added by the experiment. Check only main.py's observed background.
    text = json.dumps(
        {
            "system_prompt": arguments.get("system_prompt", ""),
            "contexts": arguments.get("contexts", []),
        },
        ensure_ascii=False,
    )
    missing = [fragment for fragment in scenario.required_input_fragments if fragment not in text]
    if scenario.identifier == "preference-both-versions":
        versions = supplied.get("versions", [])
        if not any(v["status"] == "superseded" and "红茶" in v["content"] for v in versions):
            missing.append("exact_historical_revision")
        if not any(v["status"] == "current" and "乌龙茶" in v["content"] for v in versions):
            missing.append("exact_current_revision")
    if not supplied.get("history"):
        missing.append("authorized_history")
    return {
        "status": "READY_FOR_AUTHORIZATION" if not missing else "BLOCKED_INPUT_GAP",
        "missing": missing,
    }


def _record(scenario, execution_kind, provider_id, variant):
    return {
        "id": scenario.identifier,
        "category": scenario.category,
        "title": scenario.title,
        "question": scenario.question,
        "provider_id": provider_id,
        "execution_kind": execution_kind,
        "synthetic_only": True,
        "prompt_variant": variant,
        "context_turns": 6,
        "status": "PREPARING",
        "failure": None,
        "provider_calls": 0,
        "real_model_calls": None if execution_kind == "real_provider" else 0,
        "fixture_callback_count": 0,
        "turns": [],
        "input": None,
        "raw_reply": None,
        "final_reply": None,
        "input_limits": list(scenario.known_input_limits),
        "limitations": list(scenario.known_input_limits),
        "readiness": {"status": "BLOCKED_INPUT_GAP", "gaps": ["not_prepared"]},
        "review": {
            "facts": "NOT_REVIEWED",
            "naturalness": "NOT_REVIEWED",
            "expected_behavior": list(scenario.expected_behavior),
            "failure_criteria": list(scenario.failure_criteria),
            "rubric_source": "Agent-authored synthetic expectations, not independent human gold",
        },
        "coverage": {
            "prelude": "explicit_synthetic_fixture_not_real_model",
            "terminal": "one_request_maximum",
            "fully_real_multiturn": "NOT_TESTED",
            "production_event_graph_recall": "NOT_TESTED",
            "production_compaction": "DISABLED_NOT_TESTED",
        },
    }


async def _evaluate_case(
    plugin_class, scenario, root, provider_id, complete, execution_kind, artifact, record, variant
):
    context = _context()
    plugin = plugin_class(context, _settings(provider_id, root / scenario.identifier))
    identity = plugin._ingress.reply_context(_event(scenario, scenario.question, "identity"))
    if identity is None:
        raise ValueError("Synthetic identity rejected")
    aliases = {}
    try:
        await plugin.initialize()
        record["identity"] = {
            "actor": identity.actor,
            "scope": identity.scope,
            "run_id": plugin.service.run_id,
        }
        record["settings"] = {
            "context_turns": plugin.settings.context_turns,
            "memory_fusion_enabled": plugin.settings.memory_fusion_enabled,
            "affect_enabled": True,
            "llm_social_analysis": False,
            "autonomy_enabled": False,
            "qq_enabled": False,
            "model_extraction_during_final": False,
        }
        record["social_before"] = await _state(plugin, identity)
        for index, step in enumerate(scenario.turns, 1):
            if step.operation == "chat":
                await _question(
                    plugin,
                    scenario,
                    step.statement,
                    f"fixture-{index}",
                    artifact,
                    record,
                    fixture_reply=step.fixture_reply,
                )
            else:
                await _managed_turn(plugin, scenario, step, index, aliases, artifact, record)
        record["social_after_fixtures"] = await _state(plugin, identity)
        record["episode_aliases"] = aliases
        plugin.settings.automatic_extraction = False
        terminal = await _question(
            plugin,
            scenario,
            scenario.question,
            "terminal",
            artifact,
            record,
            complete=complete,
            variant=variant,
        )
        record["input"] = terminal["input"]
        record["raw_reply"], record["final_reply"] = terminal["raw_reply"], terminal["final_reply"]
        record["status"], record["failure"] = terminal["status"], terminal["failure"]
        record["input_gate"] = _input_gate(scenario, terminal)
        if terminal["status"] not in {"PREPARED_NOT_SUBMITTED", "COMPLETED"}:
            record["input_gate"] = {
                "status": "BLOCKED_INPUT_GAP",
                "missing": ["terminal_context_or_commit_not_accepted"],
            }
        record["readiness"] = {
            "status": "READY"
            if record["input_gate"]["status"] == "READY_FOR_AUTHORIZATION"
            else "BLOCKED_INPUT_GAP",
            "gaps": record["input_gate"]["missing"],
        }
        record["social_after_terminal"] = await _state(plugin, identity)
        artifact.save(record)
    finally:
        await plugin.terminate()


async def evaluate(
    output_dir: Path,
    provider_id: str,
    complete=None,
    execution_kind="not_run",
    max_cases=8,
    prompt_variant="baseline",
):
    """Eight independent synthetic histories, at most one model call each."""
    variant_suffix(prompt_variant)
    if execution_kind not in EXECUTION_KINDS or (complete is None) != (execution_kind == "not_run"):
        raise ValueError("Completion callback and execution kind disagree")
    if complete is not None and not callable(complete):
        raise TypeError("Completion callback must be callable")
    if type(max_cases) is not int or not 1 <= max_cases <= 8:
        raise ValueError("max_cases must be between one and eight")
    if not isinstance(provider_id, str) or not provider_id.strip() or len(provider_id) > 200:
        raise ValueError("An explicit provider identifier is required")
    output_dir = Path(output_dir)
    output_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(output_dir, 0o700)
    selected = scenarios()[:max_cases]
    if any((output_dir / f"case-{case.identifier}.json").exists() for case in selected):
        raise FileExistsError("Choose a new output directory")
    plugin_class = _plugin_class()
    records, halted = [], False
    with tempfile.TemporaryDirectory(prefix="nianqing-m5-cases-") as temporary:
        for scenario in selected:
            artifact = _CaseFile(output_dir / f"case-{scenario.identifier}.json")
            record = _record(scenario, execution_kind, provider_id, prompt_variant)
            artifact.save(record)
            if halted:
                record["status"], record["failure"] = (
                    "NOT_RUN_AFTER_FAILURE",
                    "PREVIOUS_CASE_FAILED",
                )
            else:
                try:
                    await _evaluate_case(
                        plugin_class,
                        scenario,
                        Path(temporary),
                        provider_id,
                        complete,
                        execution_kind,
                        artifact,
                        record,
                        prompt_variant,
                    )
                except asyncio.CancelledError:
                    record["status"], record["failure"] = "INTERRUPTED", "RUN_INTERRUPTED"
                    artifact.save(record)
                    raise
                except Exception:
                    record["status"], record["failure"] = "FAILED", "PREPARATION_OR_HOST_FAILED"
                if complete is not None and (
                    record["failure"] is not None
                    or record.get("input_gate", {}).get("status") == "BLOCKED_INPUT_GAP"
                ):
                    halted = True
            artifact.save(record)
            records.append(record)
    return {
        "synthetic_only": True,
        "context_turns": 6,
        "corpus_sha256": corpus_sha256(),
        "prompt_variant": prompt_variant,
        "execution_kind": execution_kind,
        "real_model_status": "ATTEMPTED_UNVERIFIED"
        if execution_kind == "real_provider" and any(r["provider_calls"] for r in records)
        else "NOT_RUN",
        "provider_calls": sum(r["provider_calls"] for r in records),
        "real_model_calls": None if execution_kind == "real_provider" else 0,
        "input_gate": "READY_FOR_AUTHORIZATION"
        if all(r.get("input_gate", {}).get("status") == "READY_FOR_AUTHORIZATION" for r in records)
        else "BLOCKED_INPUT_GAP",
        "readiness": {
            "status": "READY"
            if all(r["readiness"]["status"] == "READY" for r in records)
            else "BLOCKED_INPUT_GAP",
            "gaps": [
                {"case_id": r["id"], "gaps": r["readiness"]["gaps"]}
                for r in records
                if r["readiness"]["status"] != "READY"
            ],
        },
        "fully_real_multiturn": "NOT_TESTED_REQUIRES_DIFFERENT_BUDGET",
        "facts": "NOT_REVIEWED",
        "naturalness": "NOT_REVIEWED",
        "actual_cost": None,
        "records": records,
    }
