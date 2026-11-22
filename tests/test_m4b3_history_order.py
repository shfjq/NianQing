"""History hashes ignore legal SQL row-order changes, never invalid sources."""

import json
from unittest.mock import AsyncMock

import pytest

from nianqing.config import Settings
from nianqing.service import ChatService
from nianqing.storage import Storage

OWNER, SCOPE = "qq:m4b3-order", "private:m4b3-order"


@pytest.fixture
async def chat(tmp_path):
    service = ChatService(Settings(), Storage(tmp_path / "synthetic.sqlite3"))
    await service.start()
    try:
        yield service
    finally:
        await service.close()


async def introduce(chat):
    assert (
        await chat.respond(
            event_id="synthetic-source",
            actor=OWNER,
            scope=SCOPE,
            prompt="我叫小夏。我喜欢喝乌龙茶",
            generate_contextual=AsyncMock(return_value="两项信息已收到。"),
        )
        == "两项信息已收到。"
    )
    with chat.store._connect() as conn:
        assert (
            conn.execute(
                "SELECT count(*) FROM memories WHERE source_event='synthetic-source'"
            ).fetchone()[0]
            == 2
        )


def state(chat):
    with chat.store._connect() as conn:
        return {
            table: sorted(
                json.dumps(dict(r), sort_keys=True) for r in conn.execute(f"SELECT * FROM {table}")
            )
            for table in ("memories", "memory_revisions", "social_events", "persona", "goals")
        }


def reverse_connections(chat):
    original = chat.store._connect

    def connect():
        conn = original()
        conn.execute("PRAGMA reverse_unordered_selects=ON")
        return conn

    chat.store._connect = connect
    return original


@pytest.mark.parametrize("reverse_first", [False, True])
async def test_multisource_history_remains_valid_under_both_unordered_scan_directions(
    chat, reverse_first
):
    await introduce(chat)
    original = reverse_connections(chat) if reverse_first else chat.store._connect
    context = await chat.memory.prepare(OWNER, SCOPE, "量子纠缠", fuse=False)
    assert "两项信息已收到。" in str(context.history)
    baseline = state(chat)
    if reverse_first:
        chat.store._connect = original
    else:
        reverse_connections(chat)
    try:
        assert await chat.memory.context_valid(OWNER, SCOPE, context)
        other = await chat.memory.prepare(OWNER, SCOPE, "量子纠缠", fuse=False)
        assert other.history == context.history
        assert other.recall_state["history"] == context.recall_state["history"]
        assert state(chat) == baseline
        with chat.store._connect() as conn:
            conn.execute("UPDATE events SET status='failed' WHERE id='synthetic-source'")
        assert not await chat.memory.context_valid(OWNER, SCOPE, context)
        assert not (await chat.memory.prepare(OWNER, SCOPE, "量子纠缠", fuse=False)).history
    finally:
        chat.store._connect = original


async def test_upstream_multisource_history_rechecks_without_replaying_state(chat):
    await introduce(chat)
    for index in range(2):
        assert (
            await chat.respond(
                event_id=f"synthetic-reply-{index}",
                actor=OWNER,
                scope=SCOPE,
                prompt="量子纠缠",
                generate_contextual=AsyncMock(return_value=f"合成回顾{index}。"),
            )
            == f"合成回顾{index}。"
        )
    context = await chat.memory.prepare(OWNER, SCOPE, "量子纠缠", fuse=False)
    assert len(context.history) == 6
    baseline = state(chat)
    original = reverse_connections(chat)
    try:
        for _ in range(3):
            assert await chat.memory.context_valid(OWNER, SCOPE, context)
            assert (
                await chat.memory.prepare(OWNER, SCOPE, "量子纠缠", fuse=False)
            ).history == context.history
        assert state(chat) == baseline
    finally:
        chat.store._connect = original


async def test_restart_and_duplicate_preserve_multisource_history(chat):
    await introduce(chat)
    context = await chat.memory.prepare(OWNER, SCOPE, "量子纠缠", fuse=False)
    baseline = state(chat)
    await chat.close()
    resumed = ChatService(Settings(), Storage(chat.store.path))
    await resumed.start()
    original = reverse_connections(resumed)
    try:
        current = await resumed.memory.prepare(OWNER, SCOPE, "量子纠缠", fuse=False)
        assert current.history == context.history
        model = AsyncMock(return_value="不应重新生成")
        assert (
            await resumed.respond(
                event_id="synthetic-source",
                actor=OWNER,
                scope=SCOPE,
                prompt="我叫小夏。我喜欢喝乌龙茶",
                generate_contextual=model,
            )
            is None
        )
        model.assert_not_awaited()
        assert state(resumed) == baseline
    finally:
        resumed.store._connect = original
        await resumed.close()
