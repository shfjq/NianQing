"""P6.1 bounded tool gateway. No tools are enabled or scheduled by this module."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ToolPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    enabled: bool = False
    allowed_names: list[str] = Field(default_factory=list, max_length=50)
    allowed_scopes: list[str] = Field(default_factory=list, max_length=100)
    allow_side_effects: bool = False
    daily_limit: int = Field(default=8, ge=0, le=100)
    request_limit: int = Field(default=2, ge=0, le=10)
    timeout_seconds: int = Field(default=20, ge=1, le=60)


class ToolResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    status: Literal["returned", "denied", "failed", "unknown", "unsupported"]
    reason: str = Field(default="", max_length=100)
    text: str = Field(default="", max_length=4000)


@dataclass(frozen=True)
class ToolBinding:
    name: str
    inputs: type[BaseModel]
    execute: Callable[[dict], Awaitable[ToolResult]]
    available: Callable[[], bool] = lambda: True
    side_effects: bool = True
    actor: str | None = None
    scope: str | None = None
    event_id: str | None = None
    revision: int | None = None


class ToolService:
    def __init__(self, settings, store, activity):
        self.settings, self.store, self.activity = settings, store, activity
        self.bindings: dict[str, ToolBinding] = {}

    async def _db(self, operation):
        return await self.activity._db(operation)

    def register(self, binding: ToolBinding):
        # Registration is a trusted integration API, never an LLM tool.
        self._validate(binding)
        if binding.name in self.bindings:
            raise ValueError("Tool already registered")
        self.bindings[binding.name] = binding

    @staticmethod
    def _validate(binding):
        if (
            not binding.name
            or len(binding.name) > 80
            or not all(c.isascii() and (c.isalnum() or c in "_-.:") for c in binding.name)
        ):
            raise ValueError("Invalid tool name")
        if (
            not issubclass(binding.inputs, BaseModel)
            or not binding.inputs.model_config.get("strict")
            or binding.inputs.model_config.get("extra") != "forbid"
        ):
            raise ValueError("Tool inputs must use strict Pydantic validation")

    async def start(self):
        await self._db(
            lambda conn: (
                conn.execute(
                    "UPDATE tool_calls SET status='unknown',finished_at=?,outcome='interrupted_no_replay' WHERE status='running'",
                    (self.activity.now().isoformat(),),
                ).rowcount
            )
        )

    def _denial(self, conn, binding, actor, scope, event_id, expected_run):
        policy = self.settings.tools
        if not self.activity._run_guard(conn, expected_run) or not policy.enabled:
            return "disabled_or_halted"
        if binding.name not in policy.allowed_names or scope not in policy.allowed_scopes:
            return "permission_denied"
        if binding.side_effects and not policy.allow_side_effects:
            return "side_effects_denied"
        if (binding.actor is not None and binding.actor != actor) or (
            binding.scope is not None and binding.scope != scope
        ):
            return "context_mismatch"
        if binding.event_id is not None and binding.event_id != event_id:
            return "context_mismatch"
        if binding.revision is not None:
            row = conn.execute(
                "SELECT revision FROM memory_epochs WHERE owner=?", (actor,)
            ).fetchone()
            if (row[0] if row else 0) != binding.revision:
                return "source_revision_changed"
        try:
            if not binding.available():
                return "host_tool_unavailable"
        except Exception:
            return "host_tool_unavailable"
        event = conn.execute(
            "SELECT actor,scope,status FROM events WHERE id=?", (event_id,)
        ).fetchone()
        if (
            event is None
            or event["actor"] != actor
            or event["scope"] != scope
            or event["status"] not in {"processing", "generated"}
        ):
            return "event_mismatch"
        return None

    async def invoke(
        self,
        *,
        call_id: str,
        event_id: str,
        actor: str,
        scope: str,
        name: str,
        arguments: dict,
        binding: ToolBinding | None = None,
    ):
        if binding is not None:
            self._validate(binding)
            if binding.name != name:
                raise ValueError("Binding name mismatch")
        else:
            binding = self.bindings.get(name)
        if not call_id or len(call_id) > 200:
            raise ValueError("A bounded stable call ID is required")
        try:
            if binding is None:
                raise LookupError
            if len(json.dumps(arguments, ensure_ascii=False)) > 8000:
                raise ValueError
            values = binding.inputs.model_validate(arguments).model_dump(mode="json")
        except Exception:
            reason = "tool_unregistered" if binding is None else "invalid_arguments"
            await self._audit(reason)
            return ToolResult(status="unsupported" if binding is None else "denied", reason=reason)
        expected_run = self.activity.run_id
        now = self.activity.now()
        start = self.activity.timeline.local_time(now).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        revision = None

        def current_denial(conn):
            denial = self._denial(conn, binding, actor, scope, event_id, expected_run)
            current = conn.execute(
                "SELECT revision FROM memory_epochs WHERE owner=?", (actor,)
            ).fetchone()
            if revision is not None and (current[0] if current else 0) != revision:
                return "source_revision_changed"
            return denial

        def reserve(conn):
            nonlocal revision
            prior = conn.execute("SELECT status FROM tool_calls WHERE id=?", (call_id,)).fetchone()
            if prior:
                return "duplicate_no_replay"
            denial = self._denial(conn, binding, actor, scope, event_id, expected_run)
            if denial:
                return denial
            current = conn.execute(
                "SELECT revision FROM memory_epochs WHERE owner=?", (actor,)
            ).fetchone()
            revision = current[0] if current else 0
            daily = conn.execute(
                "SELECT count(*) FROM tool_calls WHERE created_at>=? AND created_at<?",
                (
                    start.astimezone(UTC).isoformat(),
                    (start + timedelta(days=1)).astimezone(UTC).isoformat(),
                ),
            ).fetchone()[0]
            count = conn.execute(
                "SELECT count(*) FROM tool_calls WHERE event_id=?", (event_id,)
            ).fetchone()[0]
            if (
                daily >= self.settings.tools.daily_limit
                or count >= self.settings.tools.request_limit
            ):
                return "call_budget_exhausted"
            conn.execute(
                "INSERT INTO tool_calls VALUES(?,?,?,?,?,?,'running',?,NULL,'reserved')",
                (call_id, event_id, actor, scope, name, expected_run, now.isoformat()),
            )
            return None

        denial = await self._db(reserve)
        if denial:
            await self._audit(denial)
            return ToolResult(status="denied", reason=denial)
        try:
            # Recheck permission and runtime after the reservation await.
            denial = await self._db(current_denial)
            if denial:
                result = ToolResult(status="denied", reason=denial)
            else:
                async with asyncio.timeout(self.settings.tools.timeout_seconds):
                    result = ToolResult.model_validate(await binding.execute(values))
        except asyncio.CancelledError:
            await self._finish(call_id, ToolResult(status="unknown", reason="cancelled_no_replay"))
            raise
        except TimeoutError:
            result = ToolResult(status="unknown", reason="timeout_no_replay")
        except Exception:
            result = ToolResult(status="failed", reason="adapter_failed")
        # An output generated against withdrawn permission is not released to a caller.
        denial = await self._db(current_denial)
        if denial:
            result = ToolResult(status="unknown", reason="permission_withdrawn")
        await self._finish(call_id, result)
        return result

    async def _audit(self, reason):
        await self._db(
            lambda conn: (
                conn.execute(
                    "INSERT INTO audit(at,category,outcome) VALUES(?,'tool',?)",
                    (self.activity.now().isoformat(), reason),
                ).rowcount
            )
        )

    async def _finish(self, call_id, result):
        def finish(conn):
            conn.execute(
                "UPDATE tool_calls SET status=?,finished_at=?,outcome=? WHERE id=? AND status='running'",
                (result.status, self.activity.now().isoformat(), result.status, call_id),
            )
            conn.execute(
                "INSERT INTO audit(at,category,outcome) VALUES(?,'tool',?)",
                (self.activity.now().isoformat(), result.status),
            )

        await self._db(finish)

    def register_native(self, context, event, name, inputs, *, side_effects=True):
        """Bind an explicit official tool to one real event identity and scope.

        This does not register tools with the model, enable plugins or create an Agent.
        Native permissions remain enforced by AstrBot's own guarded executor.
        """
        from astrbot.core.agent.handoff import HandoffTool
        from astrbot.core.agent.mcp_client import MCPTool
        from astrbot.core.astr_agent_context import AgentContextWrapper, AstrAgentContext
        from astrbot.core.astr_agent_tool_exec import FunctionToolExecutor

        from .host_bridge import TrustedMessageBridge

        bridge = TrustedMessageBridge()
        route = bridge.reply_context(event)
        if route is None:
            raise ValueError("A verified host message is required for native tool binding")
        manager = context.get_llm_tool_manager()
        actor, scope, event_id = route.actor, route.scope, route.event_id

        def available():
            tool = manager.get_full_tool_set().get_tool(name)
            original = getattr(tool, "_wrapped", tool)
            return (
                tool is not None
                and tool.active
                and not getattr(original, "is_background_task", False)
                and not isinstance(original, (HandoffTool, MCPTool))
            )

        async def execute(arguments):
            if bridge.reply_context(event) != route:
                return ToolResult(status="denied", reason="host_event_changed")
            if not available():
                return ToolResult(status="unsupported", reason="host_tool_unavailable")
            tool = manager.get_full_tool_set().get_tool(name)
            wrapper = AgentContextWrapper(
                context=AstrAgentContext(context=context, event=event),
                tool_call_timeout=self.settings.tools.timeout_seconds,
            )
            parts = []
            async for output in FunctionToolExecutor.execute(tool, wrapper, **arguments):
                if output is None:
                    return ToolResult(status="unknown", reason="host_direct_result_unconfirmed")
                if output.isError:
                    return ToolResult(status="failed", reason="host_tool_error")
                for block in output.content:
                    if block.type != "text":
                        return ToolResult(status="unsupported", reason="nontext_result_deferred")
                    if block.text.lower().startswith("error:"):
                        return ToolResult(status="denied", reason="host_tool_rejected")
                    parts.append(block.text)
                if sum(map(len, parts)) > 4000 or len(parts) > 8:
                    return ToolResult(status="failed", reason="result_limit")
            return ToolResult(status="returned", text="\n".join(parts))

        self.register(
            ToolBinding(name, inputs, execute, available, side_effects, actor, scope, event_id)
        )
