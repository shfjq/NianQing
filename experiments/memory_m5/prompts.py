"""Expression-only M5 variants; no facts, model client or production changes."""

from __future__ import annotations

import hashlib

_CANDIDATE_SUFFIX = """以下只调整这次回复的表达，不改变既有人格、事实判断或访问边界：
直接回应当前问题，使用日常中文；把材料当作背景，不复述内部编号、数据字段或处理步骤。对方明确询问依据或机制时，可以简要解释。
保留人物、过去与现在、纠错与变化的区别。未知、冲突、猜测和来源局限仍须说清，不能为简短省略否定或关键条件。
时间只用材料已经说明的信息；不要把记录时间当作事件时间，没必要时不用完整时间戳。
根据对方明确表达及已授权的经历调整语气，不擅自断定情绪、关系亲密程度或信任已经恢复。
回答到位即可，不机械重复证据、免责声明或客服式结尾；需要澄清时只问必要问题。需要拒绝披露时诚实说明边界，不编造理由。"""

_VARIANTS = {
    "baseline": ("原生产提示，不增加表达指引。", ""),
    "candidate": ("仅追加通用表达指引；未证明优于 baseline，不写入生产人格。", _CANDIDATE_SUFFIX),
}


def variant_suffix(name: str = "baseline") -> str:
    """Return an explicit, unchanged suffix; no implicit candidate activation."""
    if not isinstance(name, str) or name not in _VARIANTS:
        raise ValueError("UNKNOWN_PROMPT_VARIANT")
    return _VARIANTS[name][1]


def compose_system_prompt(original: str, variant: str = "baseline") -> str:
    """Append style instructions without replacing or rewriting any original text."""
    if not isinstance(original, str):
        raise TypeError("SYSTEM_PROMPT_REQUIRED")
    suffix = variant_suffix(variant)
    return original + ("\n\n" + suffix if suffix else "")


def variants_manifest() -> dict:
    """A fresh, deterministic definition for corpus binding, never a quality score."""
    return {
        "schema": "nianqing-m5-prompt-variants/1",
        "default_variant": "baseline",
        "production_persona_modified": False,
        "variants": {
            name: {
                "description": description,
                "suffix": suffix,
                "sha256": hashlib.sha256(suffix.encode("utf-8")).hexdigest(),
                "facts_review": "NOT_REVIEWED",
                "naturalness_review": "NOT_REVIEWED",
            }
            for name, (description, suffix) in _VARIANTS.items()
        },
        "comparison": {
            "cases": 8,
            "variants": 2,
            "full_paired_requests": 16,
            "current_request_cap": 8,
            "full_paired_comparison_authorized": False,
            "offline_inputs_do_not_measure_model_quality": True,
        },
    }
