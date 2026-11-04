"""AstrBot entry point; only the explicitly invoked text command is handled in P1."""

import json

from astrbot.api import AstrBotConfig
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, StarTools
from astrbot.core.star.filter.command import GreedyStr

from .nianqing.config import Settings
from .nianqing.service import ChatService
from .nianqing.storage import Storage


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
        self.logger.info("NianQing P1 initialized; autonomous actions are not implemented.")

    @filter.command("念晴", alias={"nianqing"})
    async def chat(self, event: AstrMessageEvent, question: GreedyStr):
        # In AstrBot 4.29.4 ProcessStage, call_llm=True suppresses the fallback agent.
        # Keep propagation alive until RespondStage sends the yielded result.
        event.should_call_llm(True)
        if self.service is None:
            yield event.plain_result("念晴尚未初始化。")
            event.stop_event()
            return

        async def generate() -> str:
            provider_id = self.settings.provider_id.strip()
            if not provider_id:
                provider_id = await self.context.get_current_chat_provider_id(
                    event.unified_msg_origin
                )
            response = await self.context.llm_generate(
                chat_provider_id=provider_id,
                prompt=str(question),
                system_prompt=self.settings.system_prompt(),
                contexts=[],
            )
            if response.role != "assistant" or response.tools_call_name:
                raise ValueError("P1 only supports assistant text, not tool calls")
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
                generate=generate,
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
