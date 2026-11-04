"""P1 text interaction. No autonomous actions, tools, or invented memories."""

import asyncio
from collections.abc import Awaitable, Callable

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .config import Settings
from .storage import Storage


class Reply(BaseModel):
    model_config = ConfigDict(strict=True)
    text: str = Field(min_length=1, max_length=20000)

    @field_validator("text")
    @classmethod
    def nonblank(cls, text: str) -> str:
        if not text.strip():
            raise ValueError("Model returned blank text")
        return text.strip()


class ChatService:
    def __init__(self, settings: Settings, store: Storage):
        self.settings = settings
        self.store = store
        self.run_id: str | None = None
        self._lock = asyncio.Lock()
        self._closing = False

    async def start(self) -> None:
        if self.run_id is not None:
            raise RuntimeError("Service is already started")
        self.run_id = await self.store.initialize(self.settings.model_dump())
        self._closing = False

    async def respond(
        self,
        *,
        event_id: str,
        scope: str,
        actor: str,
        prompt: str,
        generate: Callable[[], Awaitable[str]],
    ) -> str | None:
        async with self._lock:
            if self.run_id is None or self._closing:
                return "念晴正在关闭，请稍后再试。"
            if not self.settings.enabled:
                return "念晴已停用，可在 AstrBot 插件配置中启用。"
            if not prompt.strip():
                return "请使用 /念晴 想说的话。当前为 P1 基础交互版本。"
            if len(prompt) > self.settings.max_input_chars:
                return f"消息过长，请控制在 {self.settings.max_input_chars} 字以内。"
            if not event_id or not scope or not actor:
                return "无法确认消息来源，本次未调用模型。"
            if not await self.store.claim(event_id, scope, actor, self.run_id):
                return None
            try:
                async with asyncio.timeout(self.settings.model_timeout_seconds):
                    reply = Reply(text=await generate()).text
            except asyncio.CancelledError:
                await self.store.finish(event_id, "interrupted", "cancelled_no_replay")
                raise
            except Exception as exc:
                # Provider errors can contain credentials or private text: never persist them.
                outcome = (
                    "timeout" if isinstance(exc, TimeoutError) else "invalid_or_failed_response"
                )
                await self.store.finish(event_id, "failed", outcome)
                return "本次模型调用未完成，请稍后发送一条新消息重试。"
            await self.store.finish(event_id, "generated", "text_generated_delivery_unconfirmed")
            return reply

    async def close(self) -> None:
        self._closing = True
        async with self._lock:
            if self.run_id is not None:
                await self.store.stop(self.run_id)
                self.run_id = None
