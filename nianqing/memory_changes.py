"""Conservative C1 changes from original statements, never model authority.

The rules intentionally recognize a small set of explicit Chinese forms. Unknown
same-slot disagreements stay pending; source attribution is not verification.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .memory_v2 import ChangeKind
from .memory_versions import SourceKind, classify_statement

ChangeCategory = Literal[
    "new_fact",
    "supplement",
    "state_change",
    "preference_change",
    "opinion_change",
    "correction",
    "source_conflict",
    "uncertain",
]


class ChangeDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)
    category: ChangeCategory
    reason: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    source_kind: SourceKind
    pending: bool
    change_kind: ChangeKind


_THIRD_PARTY = re.compile(
    r'他说|她说|他们说|别人说|有人说|某人说|听说|据说|转述|引用|我猜(?!我)|[“”‘’「」"]'
)
_UNCERTAIN = re.compile(
    r"可能|也许|或许|大概|似乎|假如|如果|假设|虚构|扮演|设定|编造|不确定|猜测|我猜|准备|打算|计划|我想|希望|想要|是否|吗|呢|[？?]"
)
_CORRECTION = re.compile(
    r"记错|纠正|更正|说错|写错|从来没|从未|之前.*(?:不对|错误)|刚才.*(?:不对|错误)"
)
_SELF = re.compile(r"(?:^|[。！!，,；;：:\n])\s*我")
_RESIDENCE = re.compile(
    r"我(?:现在|目前|已经|如今|以前|过去|之前)?(?:住在|居住在|定居在|搬到|搬家到|迁居到)([^。！!，,；;\n]{1,60})"
)
_MOVE = re.compile(
    r"我(?:现在|目前|已经|如今)?(?:搬到|搬家到|迁居到)|我(?:现在|目前|如今)(?:住在|居住在|定居在)"
)
_PREFERENCE = re.compile(r"我(?:现在|目前|最|最近|已经)?(?:不再喜欢|不喜欢|喜欢|偏好)")
_OPINION = re.compile(r"我(?:现在|目前|最近)?(?:认为|觉得)|我的(?:看法|观点)")
_KINDS: dict[str, ChangeKind] = {
    "new_fact": "legacy_current_snapshot",
    "supplement": "legacy_current_snapshot",
    "state_change": "temporal_update",
    "preference_change": "preference_change",
    "opinion_change": "opinion_change",
    "correction": "fact_correction",
    "source_conflict": "unresolved_conflict",
    "uncertain": "unresolved_conflict",
}


def _decision(category, reason, source_kind):
    return ChangeDecision(
        category=category,
        reason=reason,
        source_kind=source_kind,
        pending=category in {"uncertain", "source_conflict"},
        change_kind=_KINDS[category],
    )


def _residence_value(text):
    match = _RESIDENCE.search(text)
    return match[1].strip().removesuffix("了").strip() if match else None


def _preference_value(text):
    match = _PREFERENCE.search(text)
    if not match:
        return None
    value = text[match.end() :].strip(" 。！!，,；;\n").removeprefix("喝").removeprefix("吃")
    return ("不" in match[0], value.removesuffix("了").strip())


def classify_change(
    *, old: dict | None, content: str, evidence: str, statement: str, kind: str, key: str
) -> ChangeDecision:
    """Classify only grounded evidence in the supplied real speaker's statement.

    ``content`` is not used to decide truth or source: a proposed paraphrase may
    omit qualifiers. Ownership, ACL and deduplication remain MemoryStore's job.
    """
    source = classify_statement(statement)
    if not evidence.strip() or evidence not in statement:
        return _decision("uncertain", "evidence_not_in_statement", "unconfirmed")
    if (
        kind == "recent_event"
        and key.startswith("social:")
        and not _THIRD_PARTY.search(evidence)
        and not _UNCERTAIN.search(evidence)
    ):
        return _decision("new_fact", "real_social_statement", classify_statement(evidence))
    if _THIRD_PARTY.search(statement):
        return _decision(
            "source_conflict" if old else "uncertain", "attributed_or_quoted_claim", "third_party"
        )
    if _UNCERTAIN.search(statement):
        return _decision("uncertain", "uncertainty_or_intention", "unconfirmed")
    own = bool(_SELF.search(evidence))
    if old and old["content"].strip() == evidence.strip():
        return _decision("supplement", "same_statement", source)
    residence_slot = key in {"residence", "person:residence", "fact:residence"}
    residence = _residence_value(evidence)
    denies_residence = bool(
        re.search(
            r"我(?:从来没有|从来没|从未|没有|没)(?:在[^。！!，,；;\n]{1,60})?(?:住过|居住过)",
            evidence,
        )
    )
    if residence_slot and residence is None and not denies_residence:
        return _decision("uncertain", "residence_slot_not_supported", source)
    if own and _CORRECTION.search(statement):
        if residence_slot and denies_residence and old is not None:
            denied = re.search(
                r"我(?:从来没有|从来没|从未|没有|没)(?:在([^。！!，,；;\n]{1,60}))?(?:住过|居住过)([^。！!，,；;\n]*)",
                evidence,
            )
            denied_value = (denied[1] or denied[2]).strip().removesuffix("了") if denied else None
            prior_value = _residence_value(old["content"]) or _residence_value(
                old.get("evidence", "")
            )
            if not prior_value or denied_value != prior_value:
                return _decision("source_conflict", "correction_target_unproven", "user_direct")
        return _decision("correction", "explicit_self_correction", "user_direct")
    if old is None:
        return _decision("new_fact", "new_grounded_statement", source)
    prior = old["content"]
    prior_value = _residence_value(prior)
    if residence_slot and residence and residence == prior_value:
        return _decision("supplement", "same_residence_value", source)
    # A supplement must demonstrably retain the old proposition. A merely
    # different assertion after the word 补充 is not sufficient.
    if (
        "补充" in statement
        and own
        and (
            (residence and prior_value and residence.startswith(prior_value))
            or prior.strip(" 。！!，,；;\n") in evidence
        )
        and not re.search(r"不|没|从未", evidence)
    ):
        return _decision("supplement", "compatible_explicit_addition", "user_direct")
    if residence_slot:
        if residence and _MOVE.search(evidence):
            return _decision("state_change", "explicit_residence_transition", "user_direct")
        return _decision("source_conflict", "residence_transition_unproven", source)
    if (
        own
        and _PREFERENCE.search(evidence)
        and (key.startswith("preference") or _PREFERENCE.search(prior))
    ):
        if _preference_value(evidence) == _preference_value(prior):
            return _decision("supplement", "same_preference_value", "user_direct")
        return _decision("preference_change", "current_self_preference", "user_direct")
    # A global opinion slot does not prove that two sentences concern the same
    # topic. Only a direct acknowledgement of changing the prior view is enough
    # in C1; topic resolution remains outside this conservative rule set.
    if (
        own
        and _OPINION.search(evidence)
        and re.search(r"改变(?:了)?(?:看法|观点)|(?:看法|观点)(?:改变|变了)", evidence)
    ):
        return _decision("opinion_change", "explicit_self_view_change", "user_direct")
    return _decision("source_conflict", "same_slot_relation_unproven", source)


def controlled_drafts(statement: str) -> list[dict]:
    """Small deterministic extractor; preserve attribution and uncertainty intact.

    It does not infer person IDs, normalize arbitrary entities, or invent dates.
    Existing preference/name/goal extraction is retained by the caller.
    """
    if not isinstance(statement, str) or not statement.strip() or len(statement) > 4000:
        return []
    result = []
    text = statement.strip()
    if _RESIDENCE.search(text) or re.search(
        r"我(?:从来没有|从来没|从未|没有|没)(?:在[^。！!，,；;\n]{1,60})?(?:住过|居住过)|(?:我|小[\u4e00-\u9fff]{1,3})[^。！!，,；;\n]{0,15}(?:搬到|住在|居住在)",
        text,
    ):
        result.append(
            {
                "kind": "fact",
                "key": "residence",
                "content": text[:1500],
                "evidence": text[:1500],
                "confidence": 0.8,
            }
        )
    negative = re.search(
        r"我(?:现在|已经|最近)?(?:不再喜欢|不喜欢)(?:喝|吃)?([^。！!，,；;\n]{1,60})", text
    )
    if negative:
        value = negative[1].strip().removesuffix("了").strip()
        if re.search(r"茶|咖啡|可乐|果汁|牛奶|饮料|汽水", value):
            slot = "preference:饮品"
        elif re.search(r"色|红|蓝|绿|紫|黑|白|黄", value):
            slot = "preference:颜色"
        else:
            slot = "preference:" + value[:80]
        result.append(
            {
                "kind": "fact",
                "key": slot,
                "content": text[:1500],
                "evidence": text[:1500],
                "confidence": 0.8,
            }
        )
    if _OPINION.search(text):
        result.append(
            {
                "kind": "fact",
                "key": "opinion",
                "content": text[:1500],
                "evidence": text[:1500],
                "confidence": 0.8,
            }
        )
    return result[:4]
