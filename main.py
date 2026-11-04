"""AstrBot adapter for scoped memory, personality, emotion and relationships."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from astrbot.api import AstrBotConfig
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, StarTools
from astrbot.core.agent.message import AssistantMessageSegment, UserMessageSegment
from astrbot.core.star.filter.command import GreedyStr

from .nianqing.config import Settings
from .nianqing.service import ChatService
from .nianqing.storage import Storage

if TYPE_CHECKING:
    from .nianqing.memory import DialogueContext


class NianQingPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        # Invalid settings fail plugin loading; do not log their values.
        self.settings = Settings.model_validate(dict(config))
        self.service: ChatService | None = None
        self.store: Storage | None = None

    async def initialize(self):
        default = StarTools.get_data_dir("astrbot_plugin_nianqing")
        path = self.settings.resolve_data_path(default)
        self.store = Storage(path / "nianqing.sqlite3")
        self.service = ChatService(self.settings, self.store)
        await self.service.start()
        self.logger.info("NianQing P3 v0.3.0 initialized; autonomous actions are not implemented.")

    @filter.command("念晴", alias={"nianqing"})
    async def chat(self, event: AstrMessageEvent, question: GreedyStr):
        # In AstrBot 4.29.4 ProcessStage, call_llm=True suppresses the fallback agent.
        # Keep propagation alive until RespondStage sends the yielded result.
        event.should_call_llm(True)
        if self.service is None:
            yield event.plain_result("念晴尚未初始化。")
            event.stop_event()
            return

        provider_id = self.settings.provider_id.strip()

        async def generate(dialogue: DialogueContext) -> str:
            nonlocal provider_id
            if not provider_id:
                provider_id = await self.context.get_current_chat_provider_id(
                    event.unified_msg_origin
                )
            response = await self.context.llm_generate(
                chat_provider_id=provider_id,
                prompt=str(question),
                system_prompt="\n\n".join(
                    (
                        self.settings.system_prompt(),
                        dialogue.persona_prompt,
                        dialogue.memory_prompt,
                        dialogue.social_prompt,
                    )
                ),
                contexts=[
                    (UserMessageSegment if item["role"] == "user" else AssistantMessageSegment)(
                        content=item["content"]
                    )
                    for item in dialogue.history
                ],
            )
            if response.role != "assistant" or response.tools_call_name:
                raise ValueError("NianQing only supports assistant text, not tool calls")
            return response.completion_text

        async def analyze(prompt: str) -> str:
            nonlocal provider_id
            if not provider_id:
                provider_id = await self.context.get_current_chat_provider_id(
                    event.unified_msg_origin
                )
            response = await self.context.llm_generate(
                chat_provider_id=provider_id,
                prompt=prompt,
                system_prompt=(
                    "[NIANQING_SOCIAL_APPRAISAL]\n"
                    "只分析 JSON 中 statement 的真实用户陈述，输出严格 JSON，不要 Markdown。"
                    '格式：{"kind":"friendly","emotion":"warmth","intensity":0.3,'
                    '"importance":0.2,"confidence":0.8,"evidence":"谢谢你"}。'
                    "kind 只能是 neutral、friendly、understanding、help、preference_disagreement、"
                    "important_disagreement、disrespect、trust_breach、apology、repair_action、unanswered；"
                    "emotion 只能是 calm、joy、warmth、sadness、anger、worry。"
                    "intensity、importance、confidence 必须为 0 到 1 的数字；"
                    "evidence 必须逐字来自 statement。不要把引语、假设、否认或未回复当作恶意证据。"
                    "不得输出关系数值变化、actor、scope、身份、关系类型、授权或工具调用。"
                    "没有可靠事件依据时使用 neutral，不得虚构经历。"
                ),
                contexts=[],
            )
            if response.role != "assistant" or response.tools_call_name:
                raise ValueError("Social appraisal must return assistant JSON without tools")
            return response.completion_text

        async def extract(prompt: str) -> str:
            nonlocal provider_id
            if not provider_id:
                provider_id = await self.context.get_current_chat_provider_id(
                    event.unified_msg_origin
                )
            response = await self.context.llm_generate(
                chat_provider_id=provider_id,
                prompt=prompt,
                system_prompt=(
                    "[NIANQING_MEMORY_EXTRACTION]\n"
                    "你只抽取当前用户明确陈述的重要信息，输出严格 JSON 对象，不要 Markdown。"
                    '格式：{"memories":[{"kind":"fact","key":"preference:饮品",'
                    '"content":"用户喜欢喝茶","evidence":"我喜欢喝茶","confidence":0.8}]}。'
                    "evidence 必须逐字来自本次用户消息。不得从助手回复、猜测或虚构设定建立事实；"
                    "对于已存在的同一属性复用 known_memories 的 kind 和 key，避免产生重复事实。"
                    "不得创造用户、群聊授权、共享权限或已执行活动。"
                    '没有可保存的重要信息时返回 {"memories":[]}。'
                ),
                contexts=[],
            )
            if response.role != "assistant" or response.tools_call_name:
                raise ValueError("Memory extraction must return assistant JSON without tools")
            return response.completion_text

        message_id = event.message_obj.message_id
        if not all(
            (
                message_id,
                event.get_sender_id(),
                event.get_self_id(),
                event.get_platform_id(),
                event.unified_msg_origin,
            )
        ):
            yield event.plain_result("无法确认消息来源，本次未调用模型。")
            event.stop_event()
            return
        scope = json.dumps(
            [event.get_platform_id(), event.get_self_id(), event.unified_msg_origin],
            ensure_ascii=False,
        )
        # Identity excludes group ID; scope includes it. No context is shared across scopes.
        actor = json.dumps(
            [event.get_platform_name(), event.get_self_id(), event.get_sender_id()],
            ensure_ascii=False,
        )
        event_id = json.dumps([scope, str(message_id)]) if message_id else ""
        try:
            answer = await self.service.respond(
                event_id=event_id,
                scope=scope,
                actor=actor,
                prompt=str(question),
                generate_contextual=generate,
                extract=extract if self.settings.automatic_extraction else None,
                analyze=(
                    analyze
                    if self.settings.affect_enabled and self.settings.llm_social_analysis
                    else None
                ),
            )
        except Exception:
            # Do not print raw exceptions: even transport errors can embed secret values.
            self.logger.error("NianQing could not persist or process this message.")
            answer = "状态存储暂时不可用，本次处理未完成。"
        if answer is not None:
            yield event.plain_result(answer)
        # Stop only after the yielded result has traversed the sending stages.
        event.stop_event()

    async def terminate(self):
        if self.service is not None:
            await self.service.close()
        self.logger.info("NianQing stopped.")
