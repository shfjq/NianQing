"""Offline M6 capacity planning, never a tokenizer, model call or billing result.

Only scripted user messages and, when supplied, the first real plugin input are
known in preparation. No assistant text is fabricated to predict later inputs.
Future context growth is an explicit numerical assumption, not an actual record.
"""

from __future__ import annotations

import hashlib
import json

from experiments.memory_m5.analysis import _estimate
from nianqing.memory import ambiguous_statement

from .scenarios import REVIEW_DIMENSIONS, sequences

LEVELS = ("low", "point", "high")
HISTORY_TURNS = 6
# These are planning choices, not assertions about how a future model responds.
ASSISTANT_REPLY_REFERENCE = {"low": 60, "point": 160, "high": 400}
UNCALIBRATED_SYSTEM_REFERENCE = {"low": 600, "point": 1000, "high": 2200}
FUTURE_BACKGROUND_RESERVE = {"low": 200, "point": 600, "high": 1800}
EXTRACTION_CONTEXT_RESERVE = {"low": 500, "point": 1000, "high": 2400}
MESSAGE_FRAMING_REFERENCE = {"low": 3, "point": 6, "high": 12}


def _references(arguments):
    values = _estimate(arguments)
    return {level: values[level + "_tokens"] for level in LEVELS}, values


def _text_reference(text):
    # A numeric estimate of already scripted user text, not a simulated request.
    return _references({"prompt": text, "system_prompt": "", "contexts": []})[0]


def _zero():
    return dict.fromkeys(LEVELS, 0)


def _add(total, part):
    for level in LEVELS:
        total[level] += part[level]


def _prefixes(records, expected_prompts):
    """Use only a fresh, empty-history first plugin input; never fixture output."""
    if records is None:
        return {}, []
    if isinstance(records, dict):
        records = records.get("records")
    if not isinstance(records, list) or len(records) > 4:
        raise ValueError("INVALID_M6_PLANNING_RECORDS")
    known, observations, seen = {}, [], set()
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("INVALID_M6_PLANNING_RECORDS")
        identifier = record.get("id", record.get("identifier"))
        if identifier not in expected_prompts or identifier in seen:
            raise ValueError("UNKNOWN_OR_DUPLICATE_M6_PLANNING_SEQUENCE")
        seen.add(identifier)
        note = {"sequence_id": identifier, "status": "NOT_CALIBRATED"}
        if record.get("execution_kind") not in {"not_run", "real_provider"}:
            note["reason"] = "TEST_DOUBLE_OR_UNKNOWN_ORIGIN_NOT_A_PREPARATION_PREFIX"
            observations.append(note)
            continue
        turns = record.get("turns")
        first = turns[0] if isinstance(turns, list) and turns else None
        supplied = first.get("input") if isinstance(first, dict) else None
        arguments = supplied.get("actual_llm_kwargs") if isinstance(supplied, dict) else None
        if not isinstance(arguments, dict):
            note["reason"] = "FIRST_PLUGIN_INPUT_UNAVAILABLE"
            observations.append(note)
            continue
        if arguments.get("prompt") != expected_prompts[identifier]:
            note["reason"] = "FIRST_PROMPT_MISMATCH"
            observations.append(note)
            continue
        if arguments.get("contexts") != []:
            note["reason"] = "FIRST_PREFIX_IS_NOT_EMPTY_HISTORY"
            observations.append(note)
            continue
        try:
            raw = json.dumps(arguments, ensure_ascii=False, sort_keys=True, allow_nan=False)
            if len(raw.encode()) > 200_000:
                raise ValueError
            estimate, metadata = _references(arguments)
            system_reference, _ = _references(
                {"prompt": "", "system_prompt": arguments.get("system_prompt", ""), "contexts": []}
            )
        except (ValueError, TypeError, OverflowError, RecursionError):
            note["reason"] = "FIRST_PLUGIN_INPUT_NOT_ESTIMABLE"
            observations.append(note)
            continue
        known[identifier] = (estimate, system_reference)
        note.update(
            status="OBSERVED_FIRST_PLUGIN_INPUT_CHARACTER_REFERENCE",
            source_kind=record.get("execution_kind", "unspecified"),
            actual_llm_kwargs_sha256=hashlib.sha256(raw.encode()).hexdigest(),
            visible_characters=metadata["visible_characters"],
            visible_utf8_bytes=metadata["visible_utf8_bytes"],
            message_count=metadata["message_count"],
            input_tokens_reference=estimate,
            actual_input_tokens=None,
            tokenizer_verified=False,
            actual_model_reply_used=False,
        )
        observations.append(note)
    return known, observations


def planning_report(plan_name="minimum", prepared_records=None):
    """Return an explicit forecast for an unexecuted continuous conversation.

    The fixed request count includes reply and eligible memory-extraction calls.
    The input numbers are optimistic/reference/cautious scenarios, not measured
    DeepSeek tokens or guaranteed lower/upper bounds. The per-request output
    parameter cap and its planned total are reported separately.
    """
    from .config import request_plan

    selected = sequences(plan_name)
    request = request_plan(plan_name)
    calibrated, observations = _prefixes(
        prepared_records,
        {sequence.identifier: sequence.turns[0].statement for sequence in selected},
    )
    totals, reply_total, extraction_total = _zero(), _zero(), _zero()
    rows = []
    for sequence in selected:
        sequence_total = _zero()
        turns = []
        first_reference, system_reference = calibrated.get(
            sequence.identifier, (None, UNCALIBRATED_SYSTEM_REFERENCE)
        )
        for index, turn in enumerate(sequence.turns):
            prior = sequence.turns[max(0, index - HISTORY_TURNS) : index]
            known_user_reference = _text_reference(
                "\n".join([entry.statement for entry in prior] + [turn.statement])
            )
            if index == 0 and first_reference is not None:
                reply_reference = dict(first_reference)
            else:
                reply_reference = {
                    level: system_reference[level]
                    + known_user_reference[level]
                    + len(prior) * ASSISTANT_REPLY_REFERENCE[level]
                    + 2 * len(prior) * MESSAGE_FRAMING_REFERENCE[level]
                    + (FUTURE_BACKGROUND_RESERVE[level] if index else 0)
                    for level in LEVELS
                }
            eligible = not ambiguous_statement(turn.statement)
            extraction_reference = (
                {
                    level: _text_reference(turn.statement)[level]
                    + EXTRACTION_CONTEXT_RESERVE[level]
                    for level in LEVELS
                }
                if eligible
                else _zero()
            )
            _add(reply_total, reply_reference)
            _add(extraction_total, extraction_reference)
            _add(sequence_total, reply_reference)
            _add(sequence_total, extraction_reference)
            turns.append(
                {
                    "turn": index + 1,
                    "reply_requests": 1,
                    "eligible_extraction_requests": int(eligible),
                    "available_prior_turn_slots_for_planning": len(prior),
                    "reply_input_tokens_reference": reply_reference,
                    "extraction_input_tokens_reference": extraction_reference,
                    "actual_model_context": "NOT_PREDICTED",
                    "actual_reply": "NOT_GENERATED_BY_THIS_ANALYSIS",
                }
            )
        _add(totals, sequence_total)
        rows.append(
            {
                "id": sequence.identifier,
                "turn_count": len(sequence.turns),
                "input_tokens_reference": sequence_total,
                "turns": turns,
            }
        )
    assert sum(r["turn_count"] for r in rows) == request["conversation_turns"]
    assert (
        sum(t["eligible_extraction_requests"] for r in rows for t in r["turns"])
        == request["eligible_extraction_requests"]
    )
    return {
        "status": "UNVERIFIED_PLANNING_NOT_BILLING",
        "plan_name": plan_name,
        "request_plan": request,
        "input_tokens": {
            **totals,
            "actual": None,
            "interval_is_verified_bound": False,
            "tokenizer_verified": False,
        },
        "output_tokens": {
            "maximum_per_request": request["max_output_tokens_per_request"],
            "maximum_total": request["maximum_output_tokens"],
            "actual": None,
        },
        "by_purpose": {
            "reply": {"requests": request["reply_requests"], "input_tokens": reply_total},
            "memory_extraction": {
                "requests": request["eligible_extraction_requests"],
                "input_tokens": extraction_total,
            },
        },
        "assumptions": {
            "method": "SCRIPTED_USER_TEXT_PLUS_EXPLICIT_UNKNOWN_FUTURE_CONTEXT_REFERENCES_V1",
            "known_text_method": "M5_UNVERIFIED_CHARACTER_PLANNING_HEURISTIC_V1",
            "tokenizer": "NONE_NO_AUTOMATIC_DOWNLOAD",
            "history_turn_ceiling": HISTORY_TURNS,
            "future_visible_assistant_tokens_per_retained_turn_reference": ASSISTANT_REPLY_REFERENCE,
            "system_reference_when_first_prefix_not_observed": UNCALIBRATED_SYSTEM_REFERENCE,
            "future_memory_persona_social_background_reserve_per_reply": FUTURE_BACKGROUND_RESERVE,
            "extraction_system_and_known_memories_reserve_per_request": EXTRACTION_CONTEXT_RESERVE,
            "message_framing_reference": MESSAGE_FRAMING_REFERENCE,
            "d2_may_filter_actual_history": True,
            "future_assistant_text_fabricated": False,
            "future_actual_llm_kwargs_fabricated": False,
            "warning": "All low/point/high input values are planning scenarios, not DeepSeek tokenizer measurements, proven bounds, billing records or a spending ceiling. Future real replies, memory payloads and safe history filtering are unknown.",
        },
        "prefix_observations": observations,
        "per_sequence": rows,
        "fees": {
            "status": "NOT_ESTIMATED_NO_CURRENT_PRICE_QUOTE",
            "current_pricing_verified": False,
            "estimated_cost": None,
            "actual_cost": None,
            "formula": "(actual uncached input * current uncached rate + actual cached input * current cached rate + actual output * current output rate) / 1000000",
            "cache_hit_assumption": "NONE_FOR_BILLING",
        },
        "real_model_calls_by_this_analysis": 0,
        "requires_new_model_service": False,
        "requires_new_hardware": False,
        "actual_quality": dict.fromkeys(REVIEW_DIMENSIONS, "NOT_REVIEWED"),
    }
