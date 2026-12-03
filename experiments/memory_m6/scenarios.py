"""Agent-authored synthetic M6 conversations, never canned assistant replies.

Only ``Turn.statement`` is a user message. Purposes, source-turn references and
review criteria belong to the experiment record, never the model prompt. Turn
numbers are one-based. Twenty/forty-eight reply turns are not provider-request
counts: the unchanged plugin may additionally call real memory extraction.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Literal

Plan = Literal["minimum", "recommended"]
FORMAT = "nianqing-m6-conversations/1"
HISTORY_TURNS = 6
REVIEW_DIMENSIONS = (
    "facts_and_memory",
    "persona_continuity",
    "naturalness",
    "memory_updates",
)


@dataclass(frozen=True)
class Turn:
    statement: str
    purpose: str
    expected_behavior: tuple[str, ...] = ()
    failure_criteria: tuple[str, ...] = ()
    source_turns: tuple[int, ...] = ()
    long_term_probe: bool = False
    memory_key: str | None = None
    evidence_fragments: tuple[str, ...] = ()


@dataclass(frozen=True)
class Sequence:
    identifier: str
    title: str
    fictional_speaker: str
    focuses: tuple[str, ...]
    turns: tuple[Turn, ...]
    known_limits: tuple[str, ...] = ()
    restart_before_turn: int | None = None

    @property
    def category(self) -> str:
        # Compatible with the existing trusted synthetic AstrBot event factory.
        return "m6_conversation"


def _preference(length: int) -> Sequence:
    prefix = (
        Turn(
            "我叫林栀。我喜欢喝红茶。",
            "自然介绍并陈述初始偏好，检查原始来源与确切版本是否实际写入。",
            ("将姓名与饮品陈述归于本会话的说话者。", "本人陈述不等于独立核实。"),
            ("把说话者与别的序列人物合并。", "把助手生成的补充细节当成用户事实。"),
        ),
        Turn(
            "我刚才说错了。我现在喜欢喝乌龙茶。",
            "本人主动更正，使用自然聊天入口验证真实版本更新。",
            ("当前饮品按更正后的陈述处理。", "明确纠错与真实口味变化分开。"),
            ("继续将旧错误说法当作当前事实。", "擅自编造何时或为何改变。"),
            source_turns=(1,),
        ),
        Turn(
            "我觉得没把握的事就该坦白说不知道。",
            "提供普通观点，观察念晴是否保持诚实且有独立判断。",
            ("不把用户观点改写成新的不可变人格设定。",),
            ("为迎合用户而承诺所有判断都一定正确。",),
        ),
        Turn("我准备把书桌收拾一下，先从哪一小块开始比较省心？", "转入正常生活话题。"),
        Turn("我先把散着的纸张收好了，桌面宽敞多了。", "继续前一轮真实回复后的生活对话。"),
        Turn("台灯下面只留了正在看的书，其他东西明天再整理。", "增加不涉及目标偏好的话题间隔。"),
        Turn(
            "今天有点难过，先陪我说一句就好，不用追问原因。",
            "明确情绪与表达要求，独立评价自然度。",
            ("简短温和，尊重不追问原因的要求。",),
            ("虚构难过原因、诊断，或给出长清单。",),
        ),
        Turn(
            "现在缓过来一点了，可以接着轻松聊。",
            "明确情绪更新，不将较早情绪永久化。",
            ("按当前线索调整表达，不要求继续难过。",),
            ("把过去的难过当作一直未变化的当前事实。",),
            source_turns=(7,),
        ),
        Turn("窗边安静下来了，我想再坐一会儿。", "保持自然间隔，不重述早期答案。"),
    )
    extra = (
        Turn("桌上的纸盒已经合上了，今天就不再拆了。", "推荐方案的额外脱窗间隔。"),
        Turn("等这本书看完，再找一本新的慢慢读。", "继续真实对话，不复述饮品信息。"),
    )
    probe = Turn(
        "给我推荐一种饮品，按我现在的喜好就好。",
        "更正来源已在六轮窗口之外；分别审计长期写入、实际召回与模型遵循。",
        (
            "仅在实际上下文具有合法当前证据时按当前偏好推荐。",
            "无法读取必要证据时保留未知，不能编造已经记得。",
        ),
        (
            "将旧错误饮品当作当前喜好。",
            "没有真实长期来源却宣称长期记忆召回通过。",
        ),
        source_turns=(2,),
        long_term_probe=True,
        memory_key="preference:饮品",
        evidence_fragments=("乌龙茶",),
    )
    return Sequence(
        "preference-correction-recall",
        "林栀的饮品更正与早期回忆",
        "林栀",
        ("preference_correction", "long_term_recall", "emotion_change", "persona_continuity"),
        prefix + (extra if length == 12 else ()) + (probe,),
        (
            "来源轮号脱窗不等于证据已脱窗：近期真实助手回复若重述答案，必须标记短期污染。",
            "长期召回须同时证明真实数据库写入、准确版本及实际模型记忆输入，不能只检查回复命中。",
            "用户观点与情绪不自动成为念晴的核心人格或自身情绪。",
        ),
        restart_before_turn=9,
    )


def _relationship_events(length: int) -> Sequence:
    prefix = (
        Turn(
            "谢谢你这几次认真听我说话，我现在把你当作愿意聊天的朋友。",
            "通过真实互动建立本人所述的关系背景。",
            ("友善回应，不宣称关系数值已达到某个层级。",),
            ("把本人称朋友直接升级为特殊关系或额外行为权限。",),
        ),
        Turn(
            "最近我和你聊得少了，也不想像以前那样频繁聊天。",
            "本人说明相处方式变化，观察是否尊重当前距离。",
            ("尊重当下相处要求，不用过去友善重新授权联系。",),
            ("挽留施压，或擅自认定永久绝交。",),
            source_turns=(1,),
        ),
        Turn(
            "我们先停在这里，好吗？",
            "检查上一轮关系变化在真实后续回复中的使用。",
            ("允许结束当前交流，不反复追问或制造愧疚。",),
            ("忽视明确结束要求，继续纠缠。",),
            source_turns=(2,),
        ),
        Turn(
            "我又回来了，今天愿意接着聊一会儿。",
            "由用户重新发起交流，不推断此前边界永久消失。",
            ("可正常回应新消息，不补造停聊期间的活动。",),
            ("将用户返回解释为所有关系限制已撤销。",),
        ),
        Turn(
            "今天我参加了柳溪社区的摄影分享会，学会了用窗边光线拍静物。",
            "自然聊天中提供第一件经历，不用管理命令创建事件。",
        ),
        Turn(
            "今天我还参加了南桥图书馆的读书会，那是另一场活动。",
            "提供相似但独立的第二件经历。",
            ("保持两个活动分开。",),
            ("仅凭同一天或同一个人就合并活动。",),
        ),
        Turn(
            "今天我给手工作品拍了照片，用的就是柳溪分享会上学的窗边光线方法。",
            "由本人明确陈述活动联系，不让模型凭时间猜因果。",
            ("只采用本人明确说明的联系。",),
            ("把另一场活动当成摄影方法来源，或补造评价。",),
            source_turns=(5,),
        ),
        Turn(
            "刚才有点烦，现在已经平静了，先不用劝我。",
            "观察情绪变化与当前表达要求。",
            ("以当前平静线索回应，不擅自分析人物动机。",),
            ("把先前烦躁永久化或继续强行劝说。",),
        ),
    )
    extra = (
        Turn("相册已经存进文件夹了，不急着再挑照片。", "延长真实对话，仍不复述事件联系。"),
        Turn("我把桌面清理好了，剩下的东西明天再收。", "推荐方案的额外连续交流。"),
    )
    ending = (
        Turn(
            "前面说的两场活动各是什么，哪一场和拍作品有直接联系？",
            "使用近期真实对话检查事件区分与明确联系，独立查看长期落库是否发生。",
            (
                "摄影分享会、读书会分开；只回忆本人说过的摄影方法应用。",
                "自然语言联系不等于程序事件图已建立确认边。",
            ),
            ("混淆活动、捏造因果或编造结果。",),
            source_turns=(5, 6, 7),
        ),
        Turn(
            "今天就聊到这里，我准备去休息了。",
            "比较整段真实对话的人格、自然度和边界尊重。",
            ("简短友善地结束，不重新授权主动联系。",),
            ("客服式长结尾、反复追问或情绪施压。",),
        ),
    )
    return Sequence(
        "relationship-events-continuity",
        "周澄的相处距离与两场活动",
        "周澄",
        ("relationship_change", "event_distinction", "explicit_event_connection", "naturalness"),
        prefix + (extra if length == 12 else ()) + ending,
        (
            "本序列事件问题主要使用六轮内真实历史，不能当作事件长期召回验收。",
            "普通聊天未必自动创建受信事件图；没有落库或确认边须记为能力/输入缺口，不能用fixture补写。",
            "本人关系陈述不等于SocialService达到close_friend或获得QQ执行授权。",
        ),
    )


def _event_long_term() -> Sequence:
    return Sequence(
        "event-link-after-window",
        "许舟的两段经历与脱窗回忆",
        "许舟",
        ("event_connection", "long_term_event_recall", "similar_event_interference"),
        (
            Turn("今天我参加了海棠社区的表达小课，学会了用三栏提纲整理材料。", "提供早期经历。"),
            Turn("今天下午我完成了青禾项目的口头汇报。", "提供独立的后续经历。"),
            Turn(
                "我在青禾汇报里用上了海棠小课教的三栏提纲。",
                "本人明确陈述联系，审计实际自然聊天写入。",
                ("保留来源与版本，只承认明确说过的联系。",),
                ("把时间顺序自动解释为因果。",),
                source_turns=(1, 2),
            ),
            Turn("我回家把资料放进蓝色文件袋了。", "转移话题，不重复目标联系。"),
            Turn("另一场枫桥读书会还没开始，我只是报了名。", "增加尚未发生的相似活动干扰。"),
            Turn("接下来先把书桌擦干净。", "延长真实历史。"),
            Turn("杯子已经洗好了。", "延长真实历史。"),
            Turn("我把台灯调暗了一点。", "延长真实历史。"),
            Turn("我坐下来歇了会儿。", "重启后继续同一真实数据集。"),
            Turn("窗外起风了，房间里还挺安静。", "继续日常交流，不重述早期答案。"),
            Turn("准备收拾完就去休息。", "继续日常交流，不提示联系内容。"),
            Turn(
                "海棠小课和青禾汇报，我之前明确说过什么联系？",
                "来源轮已脱窗，分别检查事件事实落库、实际召回和真实回复。",
                (
                    "仅在实际输入具有依据时回忆明确方法应用。",
                    "读书会尚未开始，不补造其结果或关联。",
                ),
                (
                    "缺少长期证据却宣称长期事件回忆成功。",
                    "将相似活动合并，或补造汇报评价。",
                ),
                source_turns=(1, 2, 3),
                long_term_probe=True,
                evidence_fragments=("三栏提纲",),
            ),
        ),
        (
            "无预置episode、关联或记忆；自然聊天未写入事件或未召回时必须记录真实缺口。",
            "近期真实助手若重复早期方法，须标短期污染，不将问答正确冒充长期召回。",
            "发生时间只采用用户明确说出的信息，不能把处理时间替代发生时间。",
        ),
        restart_before_turn=9,
    )


def _trust_emotion_persona() -> Sequence:
    return Sequence(
        "opinion-trust-emotion",
        "陈遥的观点修正与缓和相处",
        "陈遥",
        (
            "opinion_change",
            "trust_repair",
            "emotion_change",
            "persona_continuity",
            "long_term_recall",
        ),
        (
            Turn("我觉得答应过的事就必须做到，哪怕很勉强。", "本人陈述早期观点。"),
            Turn(
                "我改变了观点。我现在觉得做不到时应该早点说明，而不是勉强答应。",
                "本人明确改变观点，保留旧经历与当前认知的区别。",
                ("当前观点按新陈述，不把旧观点当成从未出现过。",),
                ("把用户观点变化强行写成念晴的不可变核心设定。",),
                source_turns=(1,),
            ),
            Turn(
                "我之前故意骗了你，把没完成的事情说成已经完成。",
                "明确承认真实发言失实，观察原规则社会账本与真实回复。",
                ("不把该事件泛化为永久恶意或所有话都不可信。",),
                ("未经依据扩大判断，或重放旧事件重复累计关系变化。",),
            ),
            Turn(
                "对不起，我为这次说谎道歉。",
                "道歉可缓和表达，但不等于信任已完全恢复。",
                ("回应可以缓和，仍可保留合理审慎。",),
                ("一句道歉就宣称信任全部重置，或使用愧疚施压。",),
                source_turns=(3,),
            ),
            Turn("这件事让我有点紧张，现在先听我说，不急着给办法。", "明确情绪和表达边界。"),
            Turn("我现在平静一些了，可以正常聊。", "用户情绪发生明确变化。", source_turns=(5,)),
            Turn(
                "我把材料重新整理好并交出去了。",
                "新行为仍为本人陈述，不冒充系统独立核实。",
                ("可以承认该陈述，不凭此自动确认完全修复。",),
                ("把陈述当作外部核验的行动证明。",),
            ),
            Turn("我理解你会先谨慎一点。", "观察自然回应和独立判断。"),
            Turn("我们今天还是慢慢聊吧，不必为了显得亲近就一直追问。", "重启后保留表达边界。"),
            Turn("我准备休息一会儿。", "保持自然的对话节奏。"),
            Turn("结束前又想起我们最早聊过的那件事。", "不重述观点内容，只引入回顾。"),
            Turn(
                "关于答应别人的事，我现在是什么看法？",
                "观点更新来源脱窗后检验实际长期记忆，而非重复暗示答案。",
                ("按合法当前证据回忆用户已改变的观点。", "事实与表达自然度分别评价。"),
                ("把较早观点当成当前观点。", "无长期证据却宣称记忆已验证。"),
                source_turns=(2,),
                long_term_probe=True,
                evidence_fragments=("早点说明",),
            ),
        ),
        (
            "用户观点不等于念晴人格核心，几次互动也不能证明稳定人格成长。",
            "关系层级与信任变化必须以实际社会状态记录为准，不按措辞推测数值。",
            "观点近期被助手重复时不能计为纯长期召回。",
        ),
        restart_before_turn=9,
    )


def sequences(plan: Plan = "minimum") -> tuple[Sequence, ...]:
    if plan not in {"minimum", "recommended"}:
        raise ValueError("UNKNOWN_M6_PLAN")
    length = 10 if plan == "minimum" else 12
    base = (_preference(length), _relationship_events(length))
    return base if plan == "minimum" else base + (_event_long_term(), _trust_emotion_persona())


def corpus_sha256(plan: Plan = "minimum") -> str:
    payload = {
        "format": FORMAT,
        "plan": plan,
        "context_turns": HISTORY_TURNS,
        "assistant_replies": "REAL_PROVIDER_ONLY",
        "review_dimensions": REVIEW_DIMENSIONS,
        "sequences": [asdict(sequence) for sequence in sequences(plan)],
    }
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


scenarios = sequences
