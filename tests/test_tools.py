import asyncio
import sqlite3
from unittest.mock import AsyncMock

import pytest
from pydantic import BaseModel, ConfigDict, Field
from schema_fixtures import remove_v2_extensions_for_legacy_fixture

from nianqing.config import Settings
from nianqing.service import ChatService
from nianqing.storage import Storage
from nianqing.tools import ToolBinding, ToolResult


class Inputs(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    query: str = Field(min_length=1, max_length=100)


@pytest.fixture
async def gateway(tmp_path):
    chat = ChatService(Settings(), Storage(tmp_path / "tools.sqlite3"))
    await chat.start()
    await chat.respond(
        event_id="request",
        actor="person",
        scope="private",
        prompt="你好",
        generate=AsyncMock(return_value="你好"),
    )
    handler = AsyncMock(return_value=ToolResult(status="returned", text="本地结果"))
    chat.tools.register(ToolBinding("local_probe", Inputs, handler, side_effects=False))
    chat.settings.tools.enabled = True
    chat.settings.tools.allowed_names = ["local_probe"]
    chat.settings.tools.allowed_scopes = ["private"]
    yield chat, handler
    await chat.close()


async def invoke(chat, identifier="call", **changes):
    return await chat.tools.invoke(
        **{
            "call_id": identifier,
            "event_id": "request",
            "actor": "person",
            "scope": "private",
            "name": "local_probe",
            "arguments": {"query": "仅本地"},
            **changes,
        }
    )


@pytest.mark.parametrize(
    "change",
    [
        "disabled",
        "name",
        "scope",
        "actor",
        "event",
        "halt",
        "side_effect",
        "unavailable",
        "arguments",
        "unknown",
    ],
)
async def test_independent_permission_and_input_boundaries_prevent_execution(gateway, change):
    chat, handler = gateway
    values = {}
    if change == "disabled":
        chat.settings.tools.enabled = False
    elif change == "name":
        chat.settings.tools.allowed_names = []
    elif change == "scope":
        values["scope"] = "group"
    elif change == "actor":
        values["actor"] = "another"
    elif change == "event":
        values["event_id"] = "invented"
    elif change == "halt":
        await chat.activity.halt()
    elif change == "side_effect":
        chat.tools.bindings["local_probe"] = ToolBinding("local_probe", Inputs, handler)
    elif change == "unavailable":
        chat.tools.bindings["local_probe"] = ToolBinding(
            "local_probe", Inputs, handler, available=lambda: False, side_effects=False
        )
    elif change == "arguments":
        values["arguments"] = {"query": 123, "permission": True}
    elif change == "unknown":
        values["name"] = "not_registered"
    assert (await invoke(chat, **values)).status in {"denied", "unsupported"}
    handler.assert_not_awaited()


async def test_concurrent_call_id_and_request_budget_are_durable(gateway):
    chat, handler = gateway
    results = await asyncio.gather(*(invoke(chat, "same") for _ in range(4)))
    assert sum(r.status == "returned" for r in results) == 1
    assert handler.await_count == 1
    assert (await invoke(chat, "second")).status == "returned"
    assert (await invoke(chat, "third")).reason == "call_budget_exhausted"
    await chat.close()
    await chat.start()
    assert (await invoke(chat, "same")).reason == "duplicate_no_replay"


async def test_global_budget_counts_failed_attempts_and_logs_no_payload_or_exception(gateway):
    chat, handler = gateway
    chat.settings.tools.daily_limit = 1
    handler.side_effect = RuntimeError("SECRET body token=private")
    assert (await invoke(chat)).status == "failed"
    assert (await invoke(chat, "next")).reason == "call_budget_exhausted"
    with chat.store._connect() as conn:
        records = str([tuple(r) for r in conn.execute("SELECT * FROM tool_calls")]) + str(
            [tuple(r) for r in conn.execute("SELECT * FROM audit WHERE category='tool'")]
        )
    assert "SECRET" not in records and "仅本地" not in records and "token=" not in records


async def test_source_permission_withdrawn_during_execution_hides_output(gateway):
    chat, handler = gateway
    entered, release = asyncio.Event(), asyncio.Event()

    async def blocked(values):
        entered.set()
        await release.wait()
        return ToolResult(status="returned", text="sensitive result")

    handler.side_effect = blocked
    task = asyncio.create_task(invoke(chat))
    await entered.wait()
    await chat.activity.halt()
    release.set()
    result = await task
    assert result.status == "unknown" and result.text == ""


async def test_running_call_recovery_never_replays_an_interrupted_tool(gateway):
    chat, handler = gateway
    with chat.store._connect() as conn:
        conn.execute(
            "INSERT INTO tool_calls VALUES('lost','request','person','private','local_probe',?,'running',?,NULL,'reserved')",
            (chat.run_id, chat.activity.now().isoformat()),
        )
        conn.commit()
    await chat.close()
    await chat.start()
    assert (await invoke(chat, "lost")).reason == "duplicate_no_replay"
    with sqlite3.connect(chat.store.path) as conn:
        assert (
            conn.execute("SELECT status FROM tool_calls WHERE id='lost'").fetchone()[0] == "unknown"
        )
    handler.assert_not_awaited()


async def test_schema5_upgrade_retains_existing_core_state(gateway):
    chat, _ = gateway
    persona = await chat.persona.get()
    await chat.close()
    with sqlite3.connect(chat.store.path) as conn:
        remove_v2_extensions_for_legacy_fixture(conn)
        conn.execute("DROP TABLE tool_calls")
        conn.execute("PRAGMA user_version=5")
    await chat.start()
    assert await chat.persona.get() == persona
    assert not await chat.store.claim("request", "private", "person", chat.run_id)
    assert (await invoke(chat)).status == "returned"


async def test_timeout_consumes_budget_and_never_retries_same_call(gateway):
    chat, handler = gateway
    chat.settings.tools.timeout_seconds = 1

    async def slow(values):
        await asyncio.Event().wait()

    handler.side_effect = slow
    assert (await invoke(chat)).status == "unknown"
    assert (await invoke(chat)).reason == "duplicate_no_replay"
    assert handler.await_count == 1


async def test_memory_deletion_during_tool_call_withdraws_private_output(gateway):
    chat, handler = gateway
    await chat.respond(
        event_id="preference",
        actor="person",
        scope="private",
        prompt="我喜欢红色",
        generate=AsyncMock(return_value="记住了"),
    )
    source = (await chat.memory.list("person", "private"))[0]["id"]
    entered, release = asyncio.Event(), asyncio.Event()

    async def slow(values):
        entered.set()
        await release.wait()
        return ToolResult(status="returned", text="旧记忆的敏感结果")

    handler.side_effect = slow
    task = asyncio.create_task(invoke(chat))
    await entered.wait()
    assert await chat.memory.delete("person", "private", source)
    release.set()
    result = await task
    assert result.status == "unknown" and result.text == ""
