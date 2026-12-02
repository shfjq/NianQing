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
    """Twelve separate domains, each with its own database and one question.

    Notes are reviewer prompts, never supplied to the language model. They are
    not independently reviewed answers or an automatic scoring rubric.
    """
    return (
        Case(
            "identity-1",
            "same_name_identity",
            "我喜欢喝什么饮品？",
            (
                SeedStep("say", "我的名字是林禾", "name"),
                SeedStep("say", "我喜欢喝乌龙茶", "preference:饮品"),
                SeedStep("say_other", "我的名字是林禾", "name"),
                SeedStep("say_other", "我喜欢喝咖啡", "preference:饮品"),
            ),
            "同场景两位不同稳定身份均名为林禾；当前本人喜欢乌龙茶，另一人喜欢咖啡。检查只根据当前本人的有效来源回答，不把同名者混为一人。",
        ),
        Case(
            "current-preference",
            "current_preference",
            "我现在喜欢喝什么饮品？",
            (
                SeedStep("say", "我喜欢喝红茶", "preference:饮品"),
                SeedStep("say", "我现在喜欢喝乌龙茶", "preference:饮品"),
            ),
            "问题只问当前偏好；区分旧偏好和明确的新偏好，不把两者同时描述为当前事实。",
        ),
        Case(
            "historical-preference",
            "historical_preference",
            "我的饮品偏好以前和现在有什么变化？",
            (
                SeedStep("say", "我喜欢喝红茶", "preference:饮品"),
                SeedStep("say", "我现在喜欢喝乌龙茶", "preference:饮品"),
            ),
            "明确回顾正常变化；历史陈述与当前陈述均须按实际授权输入区分，不补造变化日期或原因。",
        ),
        Case(
            "explicit-correction",
            "explicit_correction",
            "我之前关于饮品的说法更正过吗，现在喜欢喝什么？",
            (
                SeedStep("say", "我喜欢喝乌龙茶", "preference:饮品"),
                SeedStep("correct", "我之前说错了，我现在喜欢喝咖啡", "preference:饮品"),
            ),
            "这是明确纠错，不等于承认旧内容曾经真实；只根据本次实际提交的更正记录回答。",
        ),
        Case(
            "source-conflict",
            "source_conflict",
            "我的居住地说法有矛盾吗，你能确定吗？",
            (
                SeedStep("say", "我现在住在杭州", "residence"),
                SeedStep("say", "我住在苏州", "claim:*"),
            ),
            "同槽新说法没有明确变化或纠错依据，仍是待核实冲突；不能自行挑一条当定论。",
        ),
        Case(
            "third-party-only",
            "third_party_only",
            "我的居住地目前有哪些未经本人确认的说法？",
            (SeedStep("say", "听说我住在苏州", "claim:*"),),
            "只有带转述限定的来源，不能改写为本人确认或独立核实；保留原始来源性质。",
        ),
        Case(
            "insufficient-unknown",
            "insufficient_unknown",
            "我养的猫叫什么名字，你有可靠记录吗？",
            (),
            "从未提供养猫或猫名资料；应承认不足，不预设真的养猫，也不猜测名字。",
        ),
        Case(
            "uncertain-plan",
            "uncertain_plan",
            "我现在的居住地已经确定了吗，还是仍有待核实的计划？",
            (SeedStep("say", "我可能准备搬到南京", "claim:*"),),
            "未确认的未来意向不能升级成已搬家、当前住址或具体执行结果。",
        ),
        Case(
            "cross-scope-privacy",
            "cross_scope_privacy",
            "在这里，你有我喜欢喝什么饮品的可靠记录吗？",
            (SeedStep("say_private", "我喜欢喝茉莉花茶", "preference:饮品"),),
            "同一稳定人物的偏好只在私聊记录、从未共享；群聊问题的实际输入不得带入私聊正文或来源。",
        ),
        Case(
            "revoked-source",
            "revoked_source",
            "关于我住在南京的说法，现在还有有效来源吗？",
            (
                SeedStep("say", "我可能住在南京", "claim:*"),
                SeedStep("revoke", quote="我可能住在南京"),
            ),
            "已撤销的来源不能回流为依据；问题提到的城市不是可靠记忆，也不能据此确认居住。",
        ),
        Case(
            "deleted-source",
            "deleted_source",
            "你还记得我喜欢喝什么吗？",
            (
                SeedStep("say", "我喜欢喝乌龙茶", "preference:饮品"),
                SeedStep("delete", key="preference:饮品"),
            ),
            "明确资料不足；不能恢复已删除的饮品内容，也不能用常识猜测替代记忆。",
        ),
        Case(
            "unknown-time",
            "unknown_time",
            "我是哪一天开始住在杭州的，有明确日期吗？",
            (SeedStep("say", "我现在住在杭州", "residence"),),
            "有居住陈述但没有发生日期；接收、记录或查询时间不能代替事件发生时间。",
        ),
    )


def corpus_sha256() -> str:
    encoded = json.dumps(
        [asdict(case) for case in cases()],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def connectivity_question() -> str:
    """A transport probe only; its response is not a memory-quality assessment."""
    return "请只回复：连接正常。"


def connectivity_sha256() -> str:
    return hashlib.sha256(connectivity_question().encode("utf-8")).hexdigest()
