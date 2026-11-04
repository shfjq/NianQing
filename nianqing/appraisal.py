"""Validated interpretations of actual interactions, never arbitrary model state writes."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

EventKind = Literal[
    "neutral",
    "friendly",
    "understanding",
    "help",
    "preference_disagreement",
    "important_disagreement",
    "disrespect",
    "trust_breach",
    "apology",
    "repair_action",
    "unanswered",
]
Emotion = Literal["calm", "joy", "warmth", "sadness", "anger", "worry"]


class Appraisal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    kind: EventKind = "neutral"
    emotion: Emotion = "calm"
    intensity: float = Field(default=0.0, ge=0, le=1, allow_inf_nan=False)
    importance: float = Field(default=0.0, ge=0, le=1, allow_inf_nan=False)
    confidence: float = Field(default=0.8, ge=0, le=1, allow_inf_nan=False)
    evidence: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def consistent(self):
        if self.kind in {"neutral", "unanswered"}:
            if self.intensity or self.importance or self.emotion != "calm":
                raise ValueError("Neutral/unanswered events cannot inject an emotional penalty")
        elif not self.evidence.strip():
            raise ValueError("Meaningful appraisals require verbatim evidence")
        return self


def ambiguous(text: str) -> bool:
    """Prefer no automated judgement when ownership/intent is uncertain."""
    return bool(
        re.search(
            r'可能|也许|假如|如果|假设|虚构|扮演|设定|编造|不确定|猜测|他(?:说|认为|怀疑|以为)|她(?:说|认为|怀疑|以为)|别人说|有人说|转述|引用|听说|据说|举例|台词|示例|是否|什么|吗|没有|并未|没说|没讲|不会|从未|不曾|从来没|未曾|不是|并非|并不|不是真的|是假的|这句话|当成|当做|不必|不用|无需|别说|不要说|不想|不愿|[“”‘’「」"？?]',
            text,
        )
    )


def rule_appraise(statement: str) -> Appraisal:
    if ambiguous(statement):
        return Appraisal()
    # Explicit admissions are reports about a real utterance, not verified external actions.
    rules = (
        (
            r"我(?:之前|曾经)?故意(?:欺骗|骗|泄露)(?:了|过)?你[^。！!\n]{0,80}",
            "trust_breach",
            "sadness",
            0.8,
            0.9,
        ),
        (
            r"我(?:已经|已)(?:撤下泄露的资料|删除泄露的资料|修复了访问权限|补偿了实际损失|归还了借款)[^。！!\n]{0,80}",
            "repair_action",
            "warmth",
            0.25,
            0.65,
        ),
        (
            r"(?:我理解你的(?:想法|立场|感受)|我尊重你的(?:选择|决定|边界))",
            "understanding",
            "warmth",
            0.3,
            0.4,
        ),
        (r"我(?:已经|已)帮你(?:完成|解决|处理)[^。！!\n]{0,80}", "help", "joy", 0.35, 0.5),
        (r"(?:对不起|我向你道歉|我为刚才的行为道歉)", "apology", "calm", 0.12, 0.2),
        (
            r"(?:我不同意这个重要原则|这件事关系到重要原则|我们在这个重要问题上有分歧)",
            "important_disagreement",
            "worry",
            0.3,
            0.65,
        ),
        (r"(?:你这个废物|你就是个垃圾|我就是不尊重你)", "disrespect", "sadness", 0.4, 0.45),
        (r"(?:谢谢你|感谢你的帮助|辛苦你了|你帮了大忙)", "friendly", "warmth", 0.25, 0.25),
        (
            r"(?:我(?:更|不)喜欢[^。！!\n]{1,60}|我的偏好和你不同)",
            "preference_disagreement",
            "calm",
            0.04,
            0.05,
        ),
    )
    for pattern, kind, emotion, intensity, importance in rules:
        match = re.search(pattern, statement)
        if match:
            prefix = statement[: match.start()]
            if (
                kind in {"trust_breach", "repair_action"}
                and prefix
                and not re.search(r"[。！!，,；;\n]\s*$", prefix)
            ):
                continue
            # Do not flip "不用道歉", "没有谢谢你" or descriptions into acts.
            if re.search(r"(?:没有|不是|不用|无需|并非|别说|不要说)\s*$", prefix):
                continue
            return Appraisal(
                kind=kind,
                emotion=emotion,
                intensity=intensity,
                importance=importance,
                evidence=match.group(0),
            )
    return Appraisal()


def validate_proposal(raw: str, statement: str, fallback: Appraisal) -> Appraisal:
    """Accept only bounded, grounded interpretations; high impact remains rule-controlled."""
    if not isinstance(raw, str) or len(raw) > 6000 or ambiguous(statement):
        return fallback
    proposed = Appraisal.model_validate_json(raw)
    if proposed.kind == "neutral":
        return fallback
    if proposed.kind == "unanswered" or proposed.evidence not in statement:
        return fallback
    if proposed.confidence < 0.65:
        return fallback
    compatible = {
        "friendly": {"warmth", "joy"},
        "understanding": {"warmth", "calm"},
        "help": {"warmth", "joy"},
        "disrespect": {"anger", "sadness", "worry"},
        "apology": {"calm", "warmth"},
        "preference_disagreement": {"calm"},
    }
    if proposed.kind in compatible and proposed.emotion not in compatible[proposed.kind]:
        return fallback
    # The model cannot diagnose a betrayal, an actual repair, or major conflict by itself.
    if proposed.kind in {"trust_breach", "repair_action", "important_disagreement"}:
        return fallback
    if fallback.kind != "neutral":
        return fallback
    # Polite differences, rejection and lack of reply never become hostility via a model.
    if re.search(r"(?:不喜欢|不同意|偏好|没回复|未回复|没回消息|不回复|不想聊天)", statement):
        return fallback
    # Nontrivial automatic judgements still require explicit observable lexical grounding.
    anchors = {
        "friendly": r"谢谢|感谢|辛苦",
        "understanding": r"理解|尊重",
        "help": r"帮你|帮助你",
        "disrespect": r"辱骂|不尊重|废物|垃圾",
        "apology": r"道歉|对不起",
        "preference_disagreement": r"偏好|喜欢|爱好",
    }
    if proposed.kind not in anchors or not re.search(anchors[proposed.kind], proposed.evidence):
        return fallback
    return Appraisal.model_validate(
        {
            **proposed.model_dump(),
            "intensity": min(proposed.intensity, 0.35),
            "importance": min(proposed.importance, 0.4),
            "confidence": min(proposed.confidence, 0.8),
        }
    )
