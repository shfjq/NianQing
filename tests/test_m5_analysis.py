"""Synthetic M5 estimates are not model usage or model quality measurements."""

import copy
import json
from decimal import Decimal

import pytest

from experiments.memory_m5.analysis import USER_REPORTED_QUOTE, analyse_records


def record(identifier="one", *, history=None, text="今天先不聊天，我想独处。"):
    return {
        "id": identifier,
        "fixture_callback_count": 6,
        "turns": [{"fixture_reply": "此回复是合成测试替身。" * 30}],
        "review": {"expected_behavior": "这不是实际模型输入。" * 30},
        "input": {
            "actual_llm_kwargs": {
                "chat_provider_id": "nianqing-deepseek-flash",
                "system_prompt": "未知时间保持未知，不把缓和当作信任已恢复。",
                "prompt": text,
                "contexts": history
                or [
                    {"role": "user", "content": "林禾以前喜欢红茶，现在喜欢乌龙茶。"},
                    {"role": "assistant", "content": "我听到了你现在的选择。"},
                ],
            },
            "read_receipt": {
                "memories": [["memory-A", "revision-old", "event-A", "event_evidence", ""]],
                "history": [["history-A", "exact-digest-A"]],
            },
            "versions": [{"memory_id": "memory-A", "id": "revision-old", "status": "superseded"}],
            "source_events": [
                {"id": "event-A", "actor": "synthetic-person-A", "scope": "private-A"}
            ],
            "upstream_read_receipts": [{"event_id": "history-A", "coverage": ["context_v1"]}],
            "memory_prompt": "张悦没有承诺参加；日期未知，双方说法尚有冲突。",
            "history": history or [],
        },
    }


def test_analysis_is_read_only_and_uses_only_actual_model_input():
    item = record()
    original = copy.deepcopy(item)
    result = analyse_records([item])
    assert item == original
    assert result["status"] == "PLANNING_ONLY"
    assert result["real_requests_executed_by_analysis"] == 0
    assert result["actual_usage"] is result["actual_cost"] is None
    assert result["model_tokenizer_verified"] is result["tokenizer_downloaded"] is False
    assert result["facts_review"] == result["naturalness_review"] == "NOT_REVIEWED"
    row = result["rows"][0]
    assert row["selection_origin"] == "input.actual_llm_kwargs"
    estimate = row["input_token_reference"]
    arguments = item["input"]["actual_llm_kwargs"]
    expected = (
        len(arguments["system_prompt"])
        + len(arguments["prompt"])
        + sum(len(message["content"]) for message in arguments["contexts"])
    )
    assert estimate["visible_characters"] == expected
    assert estimate["low_tokens"] < estimate["point_tokens"] < estimate["high_tokens"]
    assert estimate["interval_is_verified_bound"] is False
    assert estimate["actual_input_tokens"] is None
    assert result["cost"]["status"] == "NOT_ESTIMABLE_NO_PRICE_QUOTE"
    assert result["cost"]["point_amount"] is None


def test_provider_id_fixture_and_reviewer_changes_do_not_increase_input_tokens():
    item = record()
    before = analyse_records([item])["input_token_reference_total"]
    item["input"]["actual_llm_kwargs"]["chat_provider_id"] = "unrelated-identifier" * 100
    item["turns"] *= 100
    item["review"]["expected_behavior"] *= 100
    assert analyse_records([item])["input_token_reference_total"] == before


def test_actual_candidate_suffix_is_counted_not_unused_main_prompt():
    item = record()
    baseline = analyse_records([item])["input_token_reference_total"]
    item["input"]["main_llm_kwargs"] = copy.deepcopy(item["input"]["actual_llm_kwargs"])
    suffix = "请用日常中文表达，但保留未知、否定、冲突和隐私边界。"
    item["input"]["actual_llm_kwargs"]["system_prompt"] += suffix
    changed = analyse_records([item])["input_token_reference_total"]
    assert changed["visible_characters"] == baseline["visible_characters"] + len(suffix)
    assert changed["point_tokens"] > baseline["point_tokens"]


def test_lossless_codec_preserves_exact_evidence_identity_uncertainty_and_history():
    item = record()
    item["input"]["retrieval"] = {
        "conflict": True,
        "pending": True,
        "time": None,
        "eligible": False,
        "role": "context",
        "supports_current": False,
    }
    item["input"]["versions"] *= 12
    result = analyse_records([item])
    codec = result["rows"][0]["compression"]
    assert codec["status"] == "LOSSLESS_OFFLINE_ROUND_TRIP"
    assert codec["round_trip_equal"] is codec["model_input_equal"] is True
    assert codec["original_sha256"] == codec["decoded_sha256"]
    assert all(codec["evidence_fields_equal"].values())
    assert codec["evidence_fields_equal"]["read_receipt"]
    assert codec["evidence_fields_equal"]["upstream_read_receipts"]
    assert codec["evidence_fields_equal"]["retrieval"]
    assert codec["saved_characters"] >= 0
    assert not codec["sent_to_model"] and not codec["production_compact_enabled"]
    assert codec["model_semantic_understanding"] == "NOT_TESTED"
    assert codec["permission_revalidation"] == "NOT_PERFORMED_BY_CODEC"
    # Analysis exports hashes/booleans, not another copy of private evidence.
    assert "张悦没有承诺" not in json.dumps(result, ensure_ascii=False)


def test_codec_refuses_oversized_bundle_without_clipping_or_mutation():
    item = record(text="完整事实，不能截断为相反含义。" * 20000)
    before = copy.deepcopy(item)
    result = analyse_records([item])
    codec = result["rows"][0]["compression"]
    assert codec["status"] == "REFUSED_BUDGET_OR_INVALID"
    assert codec["round_trip_equal"] is False
    assert codec["sent_to_model"] is False
    assert item == before


@pytest.mark.parametrize(
    "supplied", [None, {}, {"main_llm_kwargs": {"prompt": "旧参数不能冒充实际输入"}}]
)
def test_missing_actual_input_does_not_become_zero_tokens_or_zero_cost(supplied):
    result = analyse_records([{"id": "missing", "input": supplied}], prices=USER_REPORTED_QUOTE)
    assert result["status"] == "INCOMPLETE_INPUT_EVIDENCE"
    assert result["input_token_reference_total"] is None
    assert result["rows"][0]["input_token_reference"] is None
    assert result["cost"]["status"] == "NOT_ESTIMABLE_INCOMPLETE_INPUT"
    assert result["cost"]["point_amount"] is None


def test_empty_record_set_is_unknown_not_a_measured_zero():
    result = analyse_records([], prices=USER_REPORTED_QUOTE)
    assert result["status"] == "INCOMPLETE_INPUT_EVIDENCE"
    assert result["input_token_reference_total"] is None
    assert result["actual_usage"] is None
    assert result["cost"]["point_amount"] is None


@pytest.mark.parametrize(
    "bad",
    [None, {"prompt": 42}, {"prompt": "问题", "contexts": "bad"}, {"prompt": "问题", "tools": []}],
)
def test_invalid_or_unknown_context_is_not_silently_counted_as_complete(bad):
    item = record()
    item["input"]["actual_llm_kwargs"] = bad
    result = analyse_records([item], prices=USER_REPORTED_QUOTE)
    assert result["status"] == "INCOMPLETE_INPUT_EVIDENCE"
    assert result["input_token_reference_total"] is None
    assert result["cost"]["point_amount"] is None


def test_partial_input_set_blocks_aggregate_cost_instead_of_ignoring_missing_case():
    result = analyse_records([record(), {"id": "missing"}], prices=USER_REPORTED_QUOTE)
    assert result["cases_with_input_reference"] == 1
    assert result["input_token_reference_total"] is None
    assert result["cost"]["status"] == "NOT_ESTIMABLE_INCOMPLETE_INPUT"


def test_eight_request_output_cap_is_3200_without_counting_fixtures():
    result = analyse_records([record(str(i)) for i in range(8)])
    assert result["maximum_authorizable_requests"] == 8
    assert result["maximum_authorizable_output_tokens"] == 3200
    assert result["planned_output_token_max"] == 3200
    assert result["actual_usage"] is None
    with pytest.raises(ValueError, match="M5_CASE_BUDGET_EXCEEDED"):
        analyse_records([record(str(i)) for i in range(9)])
    with pytest.raises(ValueError, match="DUPLICATE_OR_MISSING_M5_CASE_ID"):
        analyse_records([record(), record()])


def test_explicit_user_report_quote_gives_conditional_decimal_estimate_not_bill():
    result = analyse_records([record()], prices=USER_REPORTED_QUOTE)
    cost = result["cost"]
    tokens = result["input_token_reference_total"]["point_tokens"]
    expected = (
        (Decimal(tokens) * Decimal("0.15") + Decimal(400) * Decimal("0.60")) / 1_000_000
    ).quantize(Decimal("0.00000001"))
    assert cost["status"] == "CONDITIONAL_PLANNING_ESTIMATE_NOT_BILL_OR_CEILING"
    assert Decimal(cost["point_amount"]) == expected
    assert cost["actual_cost"] is result["actual_cost"] is None
    assert cost["cache_assumption"] == "ALL_INPUT_UNCACHED"
    assert cost["quote_independently_verified"] is cost["is_bill_or_verified_ceiling"] is False
    assert cost["quote"]["verification"] == "USER_REPORTED_NOT_INDEPENDENTLY_VERIFIED"
    assert cost["quote"]["source_sha256"] == USER_REPORTED_QUOTE["source_sha256"]


@pytest.mark.parametrize(
    "change",
    [
        {"input_uncached_per_million": "-0.1"},
        {"output_per_million": "NaN"},
        {"output_per_million": "Infinity"},
        {"output_per_million": 0.6},
        {"input_cached_per_million": True},
        {"source": ""},
        {"source_sha256": "not-a-hash"},
        {"as_of": "not-a-date"},
    ],
)
def test_bad_quote_never_falls_back_to_zero_or_unverified_default(change):
    quote = {**USER_REPORTED_QUOTE, **change}
    result = analyse_records([record()], prices=quote)
    assert result["cost"]["status"] == "NOT_ESTIMABLE_INVALID_PRICE_QUOTE"
    assert result["cost"]["point_amount"] is result["cost"]["actual_cost"] is None


def test_text_parts_are_counted_but_images_are_not_treated_as_free_input():
    item = record(
        history=[{"role": "user", "content": [{"type": "text", "text": "可靠的普通中文"}]}]
    )
    assert analyse_records([item])["status"] == "PLANNING_ONLY"
    item["input"]["actual_llm_kwargs"]["contexts"][0]["content"] = [
        {"type": "image_url", "image_url": "not-a-model-request"}
    ]
    assert analyse_records([item])["status"] == "INCOMPLETE_INPUT_EVIDENCE"
