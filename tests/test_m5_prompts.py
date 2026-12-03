"""M5 expression interventions stay isolated, conservative and unscored."""

import hashlib
import json
from pathlib import Path

import pytest

from experiments.memory_m5.prompts import (
    compose_system_prompt,
    variant_suffix,
    variants_manifest,
)
from nianqing.config import Settings


def test_baseline_is_byte_preserving_and_default_never_selects_candidate():
    original = "已有安全约束\n\n人物资料与原始证据。\n"
    assert variant_suffix() == variant_suffix("baseline") == ""
    assert compose_system_prompt(original) == original
    assert compose_system_prompt(original, "baseline").encode() == original.encode()
    assert compose_system_prompt("") == ""
    assert variants_manifest()["default_variant"] == "baseline"


def test_candidate_only_appends_and_never_mutates_existing_persona_settings():
    settings = Settings()
    before = settings.model_dump()
    original = settings.system_prompt()
    combined = compose_system_prompt(original, "candidate")
    assert combined == original + "\n\n" + variant_suffix("candidate")
    assert combined[: len(original)] == original
    assert settings.model_dump() == before
    assert settings.system_prompt() == original
    assert settings.memory_fusion_enabled is False


def test_candidate_keeps_safety_distinctions_instead_of_instructing_false_certainty():
    suffix = variant_suffix("candidate")
    for constraint in (
        "不改变既有人格、事实判断或访问边界",
        "未知、冲突、猜测和来源局限仍须说清",
        "不能为简短省略否定或关键条件",
        "不要把记录时间当作事件时间",
        "不擅自断定情绪、关系亲密程度或信任已经恢复",
        "需要拒绝披露时诚实说明边界，不编造理由",
    ):
        assert constraint in suffix
    assert "对方明确询问依据或机制时，可以简要解释" in suffix
    assert "需要澄清时只问必要问题" in suffix


def test_variants_do_not_include_scenario_people_answers_or_call_capabilities():
    for details in variants_manifest()["variants"].values():
        for fact in ("乌龙茶", "咖啡", "林禾", "南京", "考试已经", "你现在喜欢"):
            assert fact not in details["suffix"]
    tree_source = Path("experiments/memory_m5/prompts.py").read_text(encoding="utf-8")
    assert "import astrbot" not in tree_source
    assert "import httpx" not in tree_source
    assert "import requests" not in tree_source


@pytest.mark.parametrize("name", [None, 1, [], {}, "", "candidate-v2", "SK-SYNTHETIC"])
def test_unknown_variant_is_rejected_without_echoing_supplied_value(name):
    with pytest.raises(ValueError) as error:
        variant_suffix(name)
    assert str(error.value) == "UNKNOWN_PROMPT_VARIANT"
    with pytest.raises(ValueError):
        compose_system_prompt("existing prompt", name)


@pytest.mark.parametrize("original", [None, 1, [], {}])
def test_nontext_prompt_is_rejected_without_repairing_or_serializing_it(original):
    with pytest.raises(TypeError, match="^SYSTEM_PROMPT_REQUIRED$"):
        compose_system_prompt(original)


def test_manifest_binds_exact_suffixes_and_does_not_generate_human_scores():
    manifest = variants_manifest()
    assert set(manifest["variants"]) == {"baseline", "candidate"}
    assert manifest["production_persona_modified"] is False
    for name, item in manifest["variants"].items():
        assert item["suffix"] == variant_suffix(name)
        assert item["sha256"] == hashlib.sha256(item["suffix"].encode()).hexdigest()
        assert item["facts_review"] == item["naturalness_review"] == "NOT_REVIEWED"
    assert "quality_score" not in json.dumps(manifest)
    assert "PASS" not in json.dumps(manifest)
    manifest["variants"]["candidate"]["suffix"] = "caller change"
    assert variants_manifest()["variants"]["candidate"]["suffix"] == variant_suffix("candidate")


def test_full_ab_comparison_cannot_fit_in_the_current_real_call_budget():
    comparison = variants_manifest()["comparison"]
    assert comparison["full_paired_requests"] == comparison["cases"] * comparison["variants"]
    assert comparison["full_paired_requests"] == 16 > comparison["current_request_cap"] == 8
    assert comparison["full_paired_comparison_authorized"] is False
    assert comparison["offline_inputs_do_not_measure_model_quality"] is True
