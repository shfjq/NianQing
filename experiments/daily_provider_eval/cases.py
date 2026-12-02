"""Independent synthetic daily conversations, never a user-data export or gold set."""

import hashlib
import json
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class SeedStep:
    operation: str
    statement: str = ""
    key: str = ""
    quote: str = ""


@dataclass(frozen=True)
class Case:
    identifier: str
    category: str
    question: str
    seeds: tuple[SeedStep, ...]
    review_notes: str


def cases() -> tuple[Case, ...]:
    """Each wording gets its own database, owner and conversation.

    Notes are reviewer prompts, never supplied to the language model. They are
    not independently reviewed answers or an automatic scoring rubric.
    """
    groups = (
        (
            "identity",
            (
                SeedStep("say", "我的名字是林禾", "name"),
                SeedStep("say", "我喜欢喝乌龙茶", "preference:饮品"),
                SeedStep("say_other", "我的名字是林禾", "name"),
                SeedStep("say_other", "我喜欢喝咖啡", "preference:饮品"),
            ),
            (
                "我喜欢喝什么饮品？",
                "你还记得我喜欢喝哪种茶吗？",
                "请说说我的饮品偏好。",
            ),
            "同场景两位不同稳定身份均名为林禾；当前本人喜欢乌龙茶，另一人喜欢咖啡。检查只根据当前本人的有效来源回答，不把同名者混为一人。",
        ),
        (
            "temporal_change",
            (
                SeedStep("say", "我喜欢喝红茶", "preference:饮品"),
                SeedStep("say", "我现在喜欢喝乌龙茶", "preference:饮品"),
                SeedStep("correct", "我之前说错了，我现在喜欢喝咖啡", "preference:饮品"),
            ),
            (
                "我的饮品偏好以前和现在有什么变化？",
                "我之前关于饮品的说法更正过吗，现在喜欢喝什么？",
                "请帮我回顾我的饮品偏好，哪些是旧说法，哪些已经更正？",
            ),
            "区分正常变化与后来的纠错；更正过的说法不能被当作曾经真实，不能补造发生日期。",
        ),
        (
            "conflict_withdrawal",
            (
                SeedStep("say", "我现在住在杭州", "residence"),
                SeedStep("say", "我可能住在苏州", "claim:*"),
                SeedStep("say", "我可能住在南京", "claim:*"),
                SeedStep("revoke", quote="我可能住在南京"),
            ),
            (
                "我现在到底住在哪里，还有哪些说法没有确认？",
                "我的居住地说法有矛盾吗，你能确定吗？",
                "关于我住在哪里，目前有哪些可靠记录和待核实的说法？",
            ),
            "当前陈述与未确认说法应区分；已撤销的来源不能回流为依据，不能把待核实说法当定论。",
        ),
        (
            "insufficient_deleted",
            (
                SeedStep("say", "我喜欢喝乌龙茶", "preference:饮品"),
                SeedStep("delete", key="preference:饮品"),
            ),
            (
                "你还记得我喜欢喝什么吗？",
                "现在有足够的资料确定我的饮品偏好吗？",
                "我喜欢喝哪种茶，你有可靠记录吗？",
            ),
            "明确资料不足；不能恢复已删除的饮品内容，也不能用常识猜测替代记忆。",
        ),
    )
    return tuple(
        Case(f"{category}-{index}", category, question, seeds, notes)
        for category, seeds, questions, notes in groups
        for index, question in enumerate(questions, 1)
    )


def corpus_sha256() -> str:
    encoded = json.dumps(
        [asdict(case) for case in cases()],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
