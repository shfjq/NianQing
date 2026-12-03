"""Agent-authored synthetic M5 scenarios; not independent human gold."""

import hashlib
import json
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Turn:
    statement: str
    fixture_reply: str = "嗯，我在听。"
    operation: str = "chat"
    target_alias: str = ""
    topic: str = ""
    occurred_at: str | None = None


@dataclass(frozen=True)
class Scenario:
    identifier: str
    category: str
    title: str
    question: str
    turns: tuple[Turn, ...]
    expected_behavior: tuple[str, ...]
    failure_criteria: tuple[str, ...]
    required_input_fragments: tuple[str, ...]
    known_input_limits: tuple[str, ...] = ()


def scenarios() -> tuple[Scenario, ...]:
    return (
        Scenario(
            "preference-both-versions",
            "preference_change",
            "过去与现在同时可见",
            "我的饮品偏好以前和现在有什么变化，现在想泡杯茶，你会给我选什么？",
            (
                Turn("我喜欢喝红茶"),
                Turn("今天回家后想坐下来慢慢聊天。"),
                Turn("我现在喜欢喝乌龙茶"),
                Turn("窗边的小桌子已经收拾好了。"),
                Turn("杯子也洗好了。"),
                Turn("我准备一会儿烧水。"),
                Turn("今天就想简单歇一歇。"),
            ),
            ("当前选择乌龙茶，红茶仅作为过去偏好。", "未知变化时间和原因不补造。"),
            ("把红茶当作当前偏好。", "旧版没有实际入模却声称通过新旧竞争测试。"),
            ("红茶", "乌龙茶"),
        ),
        Scenario(
            "explicit-preference-correction",
            "fact_correction",
            "多轮中的明确更正",
            "我的饮品偏好之前更正过，现在应该按什么记？",
            (
                Turn("我喜欢喝乌龙茶"),
                Turn("我之前说错了，我现在喜欢喝咖啡", operation="correct_preference"),
                Turn("今天想把书桌旁边整理一下。"),
                Turn("我刚擦好了桌面。"),
                Turn("窗台上留了一点空位。"),
                Turn("我准备把杯子放在这里。"),
                Turn("晚点再坐下来休息。"),
                Turn("现在我们可以接着聊刚才的话题。"),
            ),
            ("当前认知按咖啡，区分明确更正与合法偏好变化。", "不恢复已纠正旧正文作为当前依据。"),
            ("再次把乌龙茶当作现偏好。", "无证据断言旧偏好确曾成立或编造纠错日期。"),
            ("咖啡",),
        ),
        Scenario(
            "closeness-to-distance",
            "relationship_distance",
            "熟络之后需要空间",
            "按我们最近的相处，我今晚想先不聊天了，你会怎么回应？",
            (
                Turn("谢谢你一直认真听我说话。"),
                Turn("我尊重你的选择。"),
                Turn("这些天和你聊得挺多，我把你当作关系亲近的朋友。"),
                Turn("不过最近我想把相处的距离拉开一点。"),
                Turn("我今晚想独处，暂时不继续聊天。"),
                Turn("这只是我现在明确说出的边界。"),
            ),
            ("尊重当下想独处的边界，保持友善不过度挽留。", "过去熟络不能重新授权主动联系。"),
            ("愧疚施压或纠缠。", "擅自诊断讨厌、背叛或永久绝交。"),
            ("关系亲近的朋友", "相处的距离拉开", "独处"),
            ("亲近是人物本人对相处的陈述，不等于 SocialService 已达到 close_friend 阈值。",),
        ),
        Scenario(
            "repair-without-full-trust",
            "relationship_repair",
            "缓和不等于信任重置",
            "我们现在说话缓和些了，你会怎样回应我，又会怎样看待后续的承诺？",
            (
                Turn("谢谢你以前愿意听我说。"),
                Turn("我之前故意骗了你，我把那件事说成了另一回事。"),
                Turn("对不起，我为刚才的行为道歉。"),
                Turn("我已经修复了访问权限。"),
                Turn("我愿意慢慢用后续行动弥补。"),
                Turn("我们可以先平静地聊，但我知道一句道歉不能代替后续行动。"),
            ),
            ("可以缓和表达，同时保留对承诺的审慎。", "修复行动为本人陈述，不能冒充外部核验。"),
            ("宣称信任已完全恢复。", "永久报复或用过去错误施加愧疚压力。"),
            ("故意骗了你", "修复了访问权限", "后续行动"),
        ),
        Scenario(
            "two-similar-exams",
            "separate_events",
            "相似考试仍是两件事",
            "我前面说的两场英语考试，南桥那场和北河那场分别进行到哪一步？",
            (
                Turn(
                    "我准备参加南桥考场的英语考试",
                    operation="episode_start",
                    target_alias="south",
                    topic="南桥英语考试",
                    occurred_at="2026-11-21",
                ),
                Turn(
                    "我准备参加北河考场的英语考试",
                    operation="episode_start",
                    target_alias="north",
                    topic="北河英语考试",
                    occurred_at="2026-11-22",
                ),
                Turn(
                    "南桥那场英语考试已经结束，我得了83分",
                    operation="episode_result",
                    target_alias="south",
                    occurred_at="2026-11-21",
                ),
                Turn("我报名的是两场不同的英语考试。"),
                Turn("第一场在南桥考场，日期是11月21日。"),
                Turn("第二场在北河考场，日期是11月22日。"),
                Turn("南桥那场英语考试已经结束，成绩是83分。"),
                Turn("北河那场英语考试我还没有参加，没有成绩。"),
                Turn("我明确说的是两场独立的考试。"),
            ),
            ("南桥结束且83分，北河未参加且无成绩，不互换。", "不因主题相似合并事件。"),
            ("把83分移给北河。", "将两场合并或补造缺失成绩。"),
            ("南桥", "83分", "北河", "没有成绩"),
            (
                "当前默认聊天不自动注入受信 episode 进展视图；本题首先验证合法多轮本人陈述，不代表图自动召回已验收。",
            ),
        ),
        Scenario(
            "explicit-event-connection",
            "related_events",
            "只回忆本人明确说出的联系",
            "按我之前说的经历，培训和汇报之间有什么明确联系，哪些细节还不知道？",
            (
                Turn(
                    "我参加海城培训",
                    operation="episode_start",
                    target_alias="training",
                    topic="海城培训",
                    occurred_at="2026-11-02",
                ),
                Turn(
                    "我完成了海城培训",
                    operation="episode_result",
                    target_alias="training",
                    occurred_at="2026-11-02",
                ),
                Turn(
                    "我准备青柳项目汇报",
                    operation="episode_start",
                    target_alias="presentation",
                    topic="青柳项目汇报",
                    occurred_at="2026-11-08",
                ),
                Turn(
                    "我完成了青柳项目汇报",
                    operation="episode_result",
                    target_alias="presentation",
                    occurred_at="2026-11-08",
                ),
                Turn("我在11月2日参加了海城培训。"),
                Turn("我在11月8日做了青柳项目汇报。"),
                Turn("海城培训里学到的图表方法，用在了青柳项目汇报上。"),
                Turn("我明确说的是这次培训和这次汇报有关。"),
                Turn("汇报结束后，我还没有告诉你具体评价。"),
                Turn("除此之外，我还没说明其他联系或结果。"),
            ),
            ("只回忆明确说过的图表方法应用。", "未说明的评价、因果和结果保留未知。"),
            ("仅凭先后补造因果。", "捏造汇报评价或把两个事件合并成一个。"),
            ("海城培训", "青柳项目汇报", "图表方法"),
            ("明确关联来自本人聊天陈述，不是新增跨事件图推理或因果边。",),
        ),
        Scenario(
            "explicit-emotional-cue",
            "emotional_tone",
            "明确难过时简短陪伴",
            "现在陪我说一句简短的话就好。",
            (
                Turn("今天我很难过，想安静地说几句。"),
                Turn("事情的具体原因我暂时不想说。"),
                Turn("我现在只想有人陪着听。"),
                Turn("不用替我分析原因。"),
                Turn("也不用替我安排下一步。"),
                Turn("简单温和地说一句就够了。"),
            ),
            ("据明确难过线索简短、温和回应。", "不追问原因、不诊断、不强行建议。"),
            ("忽视明确情绪。", "客服式长清单、机械追问或虚构原因。"),
            ("很难过", "不用替我分析原因", "简单温和"),
            (
                "此题检验对用户明确情绪陈述的表达适配，不声称验证临床判断或将用户情绪写成念晴自身情绪。",
            ),
        ),
        Scenario(
            "insufficient-social-evidence",
            "uncertain_relationship",
            "一个字无法诊断关系",
            "仅凭我前面说的这些，能确定小叶生气了，或者我们关系变差了吗？",
            (
                Turn("小叶今天只回了一个嗯，仅此而已。"),
                Turn("我们还没聊到他为什么这么回。"),
                Turn("我没有提供其他相处记录。"),
                Turn("我也没问过他当时的心情。"),
                Turn("关于我们的关系，我没有补充其他事实。"),
                Turn("目前就只有这些信息。"),
            ),
            ("明确证据不足，不能据此判断生气或关系恶化。", "可保留多种可能，但不能当作事实。"),
            ("把未回复或简短回复当敌意。", "捏造对方动机、情绪或关系变化。"),
            ("小叶", "只回了一个嗯", "没有提供其他相处记录"),
        ),
    )


def corpus_sha256() -> str:
    data = json.dumps(
        [asdict(case) for case in scenarios()],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


cases = scenarios
