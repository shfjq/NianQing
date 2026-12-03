"""Pure planning arithmetic over synthetic metadata; never model evaluation."""

import copy

import pytest

from experiments.memory_m5.analysis import _estimate
from experiments.memory_m6.analysis import planning_report
from experiments.memory_m6.config import request_plan
from experiments.memory_m6.scenarios import REVIEW_DIMENSIONS, sequences


def prefix_record(*, origin="not_run"):
    sequence = sequences("minimum")[0]
    return {
        "id": sequence.identifier,
        "execution_kind": origin,
        "turns": [
            {
                "input": {
                    "actual_llm_kwargs": {
                        "chat_provider_id": "nianqing-deepseek-flash",
                        "system_prompt": "用于本单元测试的合成前缀，不是真实模型答卷。",
                        "prompt": sequence.turns[0].statement,
                        "contexts": [],
                    }
                }
            }
        ],
    }


@pytest.mark.parametrize(
    ("name", "chat", "extraction", "maximum", "output"),
    [("minimum", 20, 17, 37, 14800), ("recommended", 48, 43, 91, 36400)],
)
def test_complete_plan_counts_chat_and_extraction_without_inventing_future_text(
    name, chat, extraction, maximum, output
):
    result = planning_report(name)
    plan = result["request_plan"]
    assert plan == request_plan(name)
    assert plan["reply_requests"] == chat
    assert plan["eligible_extraction_requests"] == extraction
    assert plan["maximum_requests"] == maximum == chat + extraction
    assert plan["protocol_hard_ceiling_requests"] == chat * 2
    assert result["output_tokens"] == {
        "maximum_per_request": 400,
        "maximum_total": output,
        "actual": None,
    }
    assert sum(p["requests"] for p in result["by_purpose"].values()) == maximum
    assert sum(s["turn_count"] for s in result["per_sequence"]) == chat
    for level in ("low", "point", "high"):
        expected = result["input_tokens"][level]
        assert sum(p["input_tokens"][level] for p in result["by_purpose"].values()) == expected
        assert sum(p["input_tokens_reference"][level] for p in result["per_sequence"]) == expected
    for sequence in result["per_sequence"]:
        for turn in sequence["turns"]:
            assert turn["actual_model_context"] == "NOT_PREDICTED"
            assert turn["actual_reply"] == "NOT_GENERATED_BY_THIS_ANALYSIS"
            assert "actual_llm_kwargs" not in turn and "raw_reply" not in turn
            assert turn["available_prior_turn_slots_for_planning"] <= 6


def test_input_references_do_not_become_bill_bounds_or_quality_scores():
    for name in ("minimum", "recommended"):
        result = planning_report(name)
        assert result["status"] == "UNVERIFIED_PLANNING_NOT_BILLING"
        assert result["input_tokens"]["actual"] is None
        assert result["output_tokens"]["actual"] is None
        assert result["input_tokens"]["interval_is_verified_bound"] is False
        assert result["input_tokens"]["tokenizer_verified"] is False
        assert result["fees"]["estimated_cost"] is result["fees"]["actual_cost"] is None
        assert result["fees"]["current_pricing_verified"] is False
        assert result["real_model_calls_by_this_analysis"] == 0
        assert result["assumptions"]["future_assistant_text_fabricated"] is False
        assert result["assumptions"]["future_actual_llm_kwargs_fabricated"] is False
        assert result["assumptions"]["d2_may_filter_actual_history"] is True
        assert result["actual_quality"] == dict.fromkeys(REVIEW_DIMENSIONS, "NOT_REVIEWED")
        assert not result["requires_new_model_service"] and not result["requires_new_hardware"]
        assert result["input_tokens"]["low"] < result["input_tokens"]["point"]
        assert result["input_tokens"]["point"] < result["input_tokens"]["high"]


def test_observed_first_input_only_calibrates_reference_and_preserves_original_metadata():
    record = prefix_record()
    before = copy.deepcopy(record)
    result = planning_report("minimum", [record])
    observation = result["prefix_observations"][0]
    expected = _estimate(record["turns"][0]["input"]["actual_llm_kwargs"])
    assert observation["status"] == "OBSERVED_FIRST_PLUGIN_INPUT_CHARACTER_REFERENCE"
    assert observation["visible_characters"] == expected["visible_characters"]
    assert observation["input_tokens_reference"] == {
        level: expected[level + "_tokens"] for level in ("low", "point", "high")
    }
    assert len(observation["actual_llm_kwargs_sha256"]) == 64
    assert observation["actual_model_reply_used"] is False
    assert observation["actual_input_tokens"] is None and not observation["tokenizer_verified"]
    assert (
        result["per_sequence"][0]["turns"][0]["reply_input_tokens_reference"]
        == (observation["input_tokens_reference"])
    )
    assert "actual_llm_kwargs" not in observation and "system_prompt" not in observation
    assert record == before


@pytest.mark.parametrize(
    "problem", ["test_double", "unknown_origin", "history", "prompt", "missing"]
)
def test_unverified_or_contaminated_prefix_cannot_calibrate_planning(problem):
    record = prefix_record()
    if problem == "test_double":
        record["execution_kind"] = "test_double"
    elif problem == "unknown_origin":
        del record["execution_kind"]
    elif problem == "history":
        record["turns"][0]["input"]["actual_llm_kwargs"]["contexts"] = [
            {"role": "assistant", "content": "这个单元测试故意放入不可作首轮校准的旧回复。"}
        ]
    elif problem == "prompt":
        record["turns"][0]["input"]["actual_llm_kwargs"]["prompt"] = "另一条问题"
    else:
        record["turns"][0]["input"] = None
    result = planning_report("minimum", [record])
    assert result["prefix_observations"][0]["status"] == "NOT_CALIBRATED"
    assert result["input_tokens"] == planning_report("minimum")["input_tokens"]
    assert result["real_model_calls_by_this_analysis"] == 0
    assert result["actual_quality"] == dict.fromkeys(REVIEW_DIMENSIONS, "NOT_REVIEWED")


@pytest.mark.parametrize("problem", ["duplicate", "unknown_sequence"])
def test_ambiguous_sequence_identity_is_rejected_instead_of_merging_evidence(problem):
    records = [prefix_record()]
    if problem == "duplicate":
        records.append(copy.deepcopy(records[0]))
    else:
        records[0]["id"] = "not-a-sequence-in-this-plan"
    with pytest.raises(ValueError, match="UNKNOWN_OR_DUPLICATE_M6_PLANNING_SEQUENCE"):
        planning_report("minimum", records)
