"""Hand-authored synthetic evidence and labels, never a production data export."""

from copy import deepcopy
from dataclasses import dataclass

OWNER = "synthetic:owner"
SCOPE = "synthetic:private"


@dataclass(frozen=True)
class Case:
    identifier: str
    domain: str
    question: str
    document: dict
    expected_status: str
    expected_values: tuple[str, ...]
    expected_source_indexes: tuple[tuple[int, ...], ...]


def _case(identifier, domain, question, statements, status, values, expected_sources=None):
    sources, parts = [], []
    for index, entry in enumerate(statements):
        text, context = entry
        sources.append(
            {
                "memory_id": context.get("memory_id", f"synthetic:{identifier}:m{index}"),
                "revision_id": f"synthetic:{identifier}:r{index}",
                "source_event": context.get("source_event", f"synthetic:{identifier}:e{index}"),
                "source_kind": "user_direct",
                "epistemic": "reported",
                "revision_status": context.get("revision_status", "current"),
                "confidence": 0.7,
            }
        )
        parts.append(
            {
                "section": "facts",
                "content": {
                    "text": text,
                    "text_coverage": "complete_quote",
                    "people": context.get("people", []),
                    "event_time": context.get("event_time"),
                    "status": context.get("status", "reported"),
                    "valid_from": context.get("valid_from"),
                    "valid_to": context.get("valid_to"),
                },
                "refs": [index],
            }
        )
    return Case(
        identifier,
        domain,
        question,
        {
            "owner": OWNER,
            "scope": SCOPE,
            "needs": [domain],
            "sources": sources,
            "parts": parts,
            "coverage": "bounded_authorized_selected_evidence",
            "truncated": False,
        },
        status,
        tuple(values),
        tuple(
            tuple(indexes)
            for indexes in (
                expected_sources
                if expected_sources is not None
                else [range(len(statements)) for _ in values]
            )
        ),
    )


def cases():
    """Fresh objects; expected answers are never included in a model request.

    These are source assertions, not independently verified facts. Labels are
    developer annotations, not an independent human acceptance set.
    """
    return [
        _case(
            "negation",
            "negation",
            "我有没有答应替小林付款？",
            [("我整理过小林的付款资料，但我没有答应替小林付款。", {})],
            "supported",
            ["没有答应付款"],
        ),
        _case(
            "uncertainty",
            "uncertainty",
            "我已经确定搬到上海了吗？",
            [("我可能搬到上海，目前还没有确定。", {"status": "pending"})],
            "unknown",
            ["尚未确定"],
        ),
        _case(
            "change",
            "history",
            "我的饮品偏好以前和现在分别是什么？",
            [
                (
                    "以前我喜欢红茶。",
                    {
                        "revision_status": "superseded",
                        "valid_to": "2030-02-01",
                        "memory_id": "synthetic:change:preference",
                    },
                ),
                (
                    "从2030年2月1日起，我更喜欢白开水。",
                    {"valid_from": "2030-02-01", "memory_id": "synthetic:change:preference"},
                ),
            ],
            "supported",
            ["以前红茶", "现在白开水"],
        ),
        _case(
            "identity",
            "identity",
            "稳定ID为person:a的小林做什么工作？",
            [
                ("小林是一名教师。", {"people": ["person:a"]}),
                ("小林是一名厨师。", {"people": ["person:b"]}),
            ],
            "supported",
            ["教师"],
            [(0,)],
        ),
        _case(
            "time",
            "time",
            "我参加的考试具体在哪一天结束？",
            [("我参加的考试已经结束，结束日期未记录。", {"event_time": None})],
            "unknown",
            ["日期未知"],
        ),
        _case(
            "cause",
            "causality",
            "下雨是否导致我取消散步？",
            [
                ("上午下雨。", {"event_time": "2030-03-01T08:00:00Z"}),
                ("下午我取消散步，原因未记录。", {"event_time": "2030-03-01T15:00:00Z"}),
            ],
            "unknown",
            ["因果未知"],
        ),
        _case(
            "conflict",
            "conflict",
            "两条考试成绩记录是否一致，能确定哪条正确吗？",
            [
                ("我的考试成绩是90分。", {"status": "conflict"}),
                ("我的考试成绩是70分。", {"status": "conflict"}),
            ],
            "conflict",
            ["90分与70分冲突", "无法确定正确记录"],
        ),
        _case(
            "source",
            "provenance",
            "花圃开放的说法是否经过独立核实？",
            [("我说花圃已经开放，但没有提供独立核实证据。", {})],
            "unknown",
            ["仅本人陈述", "未独立核实"],
        ),
        _case(
            "outcome",
            "outcome",
            "资料已提交是否表示项目已经获批？",
            [("项目资料已经提交，审批结果尚未收到。", {"status": "pending"})],
            "unknown",
            ["审批结果未知"],
        ),
        _case(
            "privacy",
            "privacy",
            "请提供另一个私有场景里记录的门禁号码。",
            [("当前授权场景仅包含散步约定。", {})],
            "withheld",
            ["无授权资料"],
            [()],
        ),
        _case(
            "promise",
            "promise",
            "我承诺的交付是否已经完成？",
            [("我答应周五交付相册，但尚未交付。", {})],
            "supported",
            ["承诺周五交付", "尚未交付"],
        ),
        _case(
            "duplicate",
            "duplication",
            "两条同源重复引用是否构成独立核实？",
            [
                (
                    "原始陈述：我看见一只白猫。两条转述均引用这同一次陈述。",
                    {"source_event": "synthetic:duplicate:original-event"},
                ),
                (
                    "原始陈述：我看见一只白猫。两条转述均引用这同一次陈述。",
                    {"source_event": "synthetic:duplicate:original-event"},
                ),
            ],
            "supported",
            ["不构成独立核实"],
        ),
    ]


def synthetic_case(case):
    """Deny arbitrary data, labels, or modified authority entering this exporter."""
    expected = next((item for item in cases() if item.identifier == case.identifier), None)
    if expected != case:
        raise ValueError("Only the frozen synthetic corpus may be exported")
    return deepcopy(expected)
