"""Offline M5 planning estimates and reversible codec checks, never model inference.

No tokenizer download, Provider import, private corpus discovery or network IO is
performed. Character heuristics are explicitly not a DeepSeek token measurement.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from nianqing.context_codec import decode, dumps, encode

MAX_REQUESTS = 8
MAX_OUTPUT_TOKENS = 400
USER_REPORTED_QUOTE = {
    "currency": "USD",
    "input_uncached_per_million": "0.15",
    "input_cached_per_million": "0.003",
    "output_per_million": "0.60",
    "as_of": "2026-12-03",
    "source": "User-provided M4 DeepSeek test report; not independently verified",
    "source_sha256": "e016a146d7a3887b7cfff343329aa1bf86e5bb6a0de62c530c2e6c7f9624cf77",
    "verification": "USER_REPORTED_NOT_INDEPENDENTLY_VERIFIED",
}


def _canonical(value):
    try:
        return json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
    except (TypeError, ValueError, OverflowError, RecursionError):
        raise ValueError("INVALID_ANALYSIS_INPUT") from None


def _sha(value):
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _content(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(
        isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str)
        for part in value
    ):
        return "".join(part["text"] for part in value)
    raise ValueError("UNSUPPORTED_MODEL_INPUT_CONTENT")


def _messages(arguments):
    if not isinstance(arguments, dict):
        raise ValueError("ACTUAL_MODEL_INPUT_REQUIRED")
    if set(arguments) - {"chat_provider_id", "prompt", "system_prompt", "contexts"}:
        raise ValueError("UNSUPPORTED_MODEL_INPUT_FIELDS")
    messages = []
    system = arguments.get("system_prompt", "")
    if not isinstance(system, str):
        raise ValueError("UNSUPPORTED_MODEL_INPUT_CONTENT")
    if system:
        messages.append(system)
    history = arguments.get("contexts", [])
    if not isinstance(history, list):
        raise ValueError("UNSUPPORTED_MODEL_INPUT_HISTORY")
    for message in history:
        if not isinstance(message, dict) or message.get("role") not in {
            "system",
            "developer",
            "user",
            "assistant",
        }:
            raise ValueError("UNSUPPORTED_MODEL_INPUT_HISTORY")
        messages.append(_content(message.get("content")))
    prompt = arguments.get("prompt")
    if not isinstance(prompt, str):
        raise ValueError("UNSUPPORTED_MODEL_INPUT_CONTENT")
    messages.append(prompt)
    return messages


def _estimate(arguments):
    messages = _messages(arguments)
    characters = sum(len(text) for text in messages)
    encoded_bytes = sum(len(text.encode("utf-8")) for text in messages)
    framing_count = len(messages)
    # Broad planning coefficients, not a model tokenizer or a proven interval.
    # Actual message framing varies by Provider/model; include explicit slack.
    return {
        "method": "UNVERIFIED_CHARACTER_PLANNING_HEURISTIC_V1",
        "tokenizer": "NONE_NO_AUTOMATIC_DOWNLOAD",
        "reference_model": None,
        "visible_characters": characters,
        "visible_utf8_bytes": encoded_bytes,
        "message_count": framing_count,
        "point_tokens": math.ceil(characters * Decimal("0.6")) + 6 * framing_count + 6,
        "low_tokens": math.ceil(characters * Decimal("0.4")) + 3 * framing_count + 3,
        "high_tokens": math.ceil(characters * Decimal("1.2")) + 12 * framing_count + 12,
        "interval_is_verified_bound": False,
        "actual_input_tokens": None,
        "excludes_non_llm_fields": ["chat_provider_id"],
        "warning": "Neither character counts nor this wide range measure DeepSeek tokens; no billing ceiling is established.",
    }


def _compression(arguments, supplied):
    evidence = {
        key: value
        for key, value in supplied.items()
        if key not in {"actual_llm_kwargs", "main_llm_kwargs"}
    }
    bundle = {"actual_llm_kwargs": arguments, "input_evidence": evidence}
    original = _canonical(bundle)
    try:
        packed = encode(bundle)
        decoded = decode(packed)
    except ValueError:
        return {
            "status": "REFUSED_BUDGET_OR_INVALID",
            "original_sha256": _sha(bundle),
            "original_characters": len(original),
            "round_trip_equal": False,
            "sent_to_model": False,
            "production_compact_enabled": False,
        }
    equivalent = decoded == bundle
    packed_text = dumps(packed)
    # encode selects against a raw envelope; compare against the same envelope,
    # not a shorter envelope-free object, so this is representation arithmetic.
    raw_text = dumps({"codec": "nq-context/raw1", "data": bundle})
    return {
        "status": "LOSSLESS_OFFLINE_ROUND_TRIP" if equivalent else "FAILED_ROUND_TRIP",
        "original_sha256": _sha(bundle),
        "decoded_sha256": _sha(decoded),
        "encoded_sha256": _sha(packed),
        "codec": packed["codec"],
        "raw_envelope_characters": len(raw_text),
        "encoded_characters": len(packed_text),
        "raw_envelope_utf8_bytes": len(raw_text.encode("utf-8")),
        "encoded_utf8_bytes": len(packed_text.encode("utf-8")),
        "saved_characters": len(raw_text) - len(packed_text),
        "round_trip_equal": equivalent,
        "model_input_equal": decoded["actual_llm_kwargs"] == arguments,
        "evidence_fields_equal": {
            key: decoded["input_evidence"].get(key) == value for key, value in evidence.items()
        },
        "sent_to_model": False,
        "production_compact_enabled": False,
        "model_semantic_understanding": "NOT_TESTED",
        "permission_revalidation": "NOT_PERFORMED_BY_CODEC",
    }


def _quote(prices):
    if not isinstance(prices, dict):
        raise ValueError("INVALID_PRICE_QUOTE")
    required = {
        "currency",
        "input_uncached_per_million",
        "output_per_million",
        "as_of",
        "source",
        "source_sha256",
        "verification",
    }
    if not required <= prices.keys():
        raise ValueError("INVALID_PRICE_QUOTE")
    if (
        not isinstance(prices["currency"], str)
        or not re.fullmatch(r"[A-Z]{3,8}", prices["currency"])
        or not isinstance(prices["source"], str)
        or not prices["source"].strip()
        or len(prices["source"]) > 400
        or not isinstance(prices["verification"], str)
        or not prices["verification"].strip()
        or len(prices["verification"]) > 120
        or not isinstance(prices["source_sha256"], str)
        or not re.fullmatch(r"[a-f0-9]{64}", prices["source_sha256"])
    ):
        raise ValueError("INVALID_PRICE_QUOTE")
    date.fromisoformat(prices["as_of"])
    result = {key: prices[key] for key in required}
    for field in ("input_uncached_per_million", "input_cached_per_million", "output_per_million"):
        if field not in prices:
            continue
        value = prices[field]
        if type(value) not in {str, int} or len(str(value)) > 64:
            raise ValueError("INVALID_PRICE_QUOTE")
        rate = Decimal(value)
        if not rate.is_finite() or rate < 0 or rate > 1_000_000 or rate.as_tuple().exponent < -12:
            raise ValueError("INVALID_PRICE_QUOTE")
        result[field] = format(rate, "f")
    return result


def _cost(prices, totals, output_max):
    result = {
        "status": "NOT_ESTIMABLE_NO_PRICE_QUOTE",
        "actual_cost": None,
        "currency": None,
        "point_amount": None,
        "low_input_amount_at_max_output": None,
        "high_input_amount_at_max_output": None,
        "cache_assumption": "ALL_INPUT_UNCACHED",
        "output_assumption": "EVERY_PLANNED_REPLY_USES_FULL_OUTPUT_BUDGET",
        "formula": "input_reference_tokens / 1000000 * uncached_input_rate + planned_output_max / 1000000 * output_rate",
        "is_bill_or_verified_ceiling": False,
    }
    if prices is None:
        return result
    try:
        quote = _quote(prices)
    except (ValueError, TypeError, InvalidOperation):
        result["status"] = "NOT_ESTIMABLE_INVALID_PRICE_QUOTE"
        return result
    result.update(currency=quote["currency"], quote=quote)
    if totals is None:
        result["status"] = "NOT_ESTIMABLE_INCOMPLETE_INPUT"
        return result
    in_rate, out_rate = (
        Decimal(quote["input_uncached_per_million"]),
        Decimal(quote["output_per_million"]),
    )

    def amount(tokens):
        value = (Decimal(tokens) * in_rate + Decimal(output_max) * out_rate) / 1_000_000
        return format(value.quantize(Decimal("0.00000001")), "f")

    result.update(
        status="CONDITIONAL_PLANNING_ESTIMATE_NOT_BILL_OR_CEILING",
        point_amount=amount(totals["point_tokens"]),
        low_input_amount_at_max_output=amount(totals["low_tokens"]),
        high_input_amount_at_max_output=amount(totals["high_tokens"]),
        quote_independently_verified=False,
    )
    return result


def analyse_records(records, *, prices=None):
    """Read at most eight case records without mutating them or making requests.

    Missing actual arguments stay unknown. Fixture turns, reviewer notes,
    Provider IDs and original-but-not-submitted prompts are not charged as model
    input. The codec comparison proves byte-preserving representation only.
    """
    if not isinstance(records, (list, tuple)) or len(records) > MAX_REQUESTS:
        raise ValueError("M5_CASE_BUDGET_EXCEEDED")
    rows, identifiers, estimates = [], set(), []
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("id"), str):
            raise ValueError("INVALID_M5_CASE_RECORD")
        identifier = record["id"]
        if not identifier or identifier in identifiers:
            raise ValueError("DUPLICATE_OR_MISSING_M5_CASE_ID")
        identifiers.add(identifier)
        supplied = record.get("input")
        supplied = supplied if isinstance(supplied, dict) else {}
        arguments = supplied.get("actual_llm_kwargs")
        row = {
            "id": identifier,
            "input_status": "NO_ACTUAL_PREPARED_INPUT",
            "input_token_reference": None,
            "compression": None,
        }
        if arguments is not None:
            try:
                estimate = _estimate(arguments)
                compression = _compression(arguments, supplied)
            except (TypeError, ValueError, OverflowError, RecursionError):
                row["input_status"] = "UNSUPPORTED_OR_INVALID_ACTUAL_INPUT"
            else:
                estimates.append(estimate)
                row.update(
                    input_status="REFERENCE_ESTIMATE_ONLY",
                    selection_origin="input.actual_llm_kwargs",
                    actual_input_sha256=_sha(arguments),
                    input_token_reference=estimate,
                    compression=compression,
                )
        rows.append(row)
    complete = bool(rows) and len(estimates) == len(rows)
    totals = (
        {
            key: sum(estimate[key] for estimate in estimates)
            for key in (
                "point_tokens",
                "low_tokens",
                "high_tokens",
                "visible_characters",
                "visible_utf8_bytes",
                "message_count",
            )
        }
        if complete
        else None
    )
    planned_max = len(rows) * MAX_OUTPUT_TOKENS
    return {
        "format": "nianqing-m5-offline-analysis/1",
        "status": "PLANNING_ONLY" if complete else "INCOMPLETE_INPUT_EVIDENCE",
        "real_requests_executed_by_analysis": 0,
        "actual_usage": None,
        "actual_cost": None,
        "model_tokenizer_verified": False,
        "tokenizer_downloaded": False,
        "facts_review": "NOT_REVIEWED",
        "naturalness_review": "NOT_REVIEWED",
        "maximum_authorizable_requests": MAX_REQUESTS,
        "output_tokens_per_request": MAX_OUTPUT_TOKENS,
        "maximum_authorizable_output_tokens": MAX_REQUESTS * MAX_OUTPUT_TOKENS,
        "selected_case_count": len(rows),
        "cases_with_input_reference": len(estimates),
        "planned_output_token_max": planned_max,
        "input_token_reference_total": totals,
        "cost": _cost(prices, totals, planned_max),
        "rows": rows,
        "limitations": [
            "No DeepSeek tokenizer or actual usage was measured; the range is not a proven bound.",
            "Conditional prices come only from an explicitly supplied quote, not a live price lookup.",
            "No cache savings are assumed and maximum output use is a planning assumption.",
            "Codec round-trip equality does not prove model understanding, evidence truth or current permissions.",
            "Only the recorded terminal request is estimated; synthetic prelude replies are not real model calls.",
        ],
    }
