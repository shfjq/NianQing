"""B1 social composition guards reuse read closures; QQ is a local capture."""

import json

import pytest
from test_qq_social import USER
from test_qq_social import runtime as runtime

from nianqing.memory import MemoryContextChanged

QUOTE = "上次我们聊过天文学。"


async def quoted(runtime):
    route, evidence = await runtime.seed()
    assert (
        await runtime.chat.respond(
            event_id="quote-b",
            actor=route["actor"],
            scope=route["scope"],
            prompt="再说说天文学",
            generate_contextual=lambda _: quoted_reply(),
        )
        == QUOTE
    )
    with runtime.chat.store._connect() as conn:
        assert not conn.execute("SELECT 1 FROM memories WHERE source_event='quote-b'").fetchone()
    return route, evidence


async def quoted_reply():
    return QUOTE


def fail(runtime, event_id):
    with runtime.chat.store._connect() as conn:
        conn.execute("UPDATE events SET status='failed' WHERE id=?", (event_id,))


async def test_social_tick_keeps_verified_history_and_uses_existing_mock_sender(runtime):
    route, _ = await quoted(runtime)
    captured = []

    async def generate(snapshot):
        captured.append(snapshot)
        assert QUOTE in json.dumps(snapshot, ensure_ascii=False)
        assert "recall_state" not in json.dumps(snapshot, ensure_ascii=False)
        return "最近还想继续聊聊星系吗？"

    runtime.chat.qq.generate = generate
    result = await runtime.chat.qq.tick()

    assert result["status"] == "sent"
    assert len(captured) == 1 and len(runtime.adapter.calls) == 1
    assert runtime.adapter.calls[0][0:2] == ("private_message", USER)
    (operation,) = await runtime.rows("qq_operations")
    assert operation["actor"] == route["actor"] and operation["scope"] == route["scope"]
    assert "recall_state" not in operation["payload"] and "recalled" not in operation["payload"]


async def test_social_generation_source_failure_without_epoch_does_not_enqueue_or_send(runtime):
    route, _ = await quoted(runtime)
    targets = await runtime.chat.qq.ledger.targets()
    target = next(row for row in targets if row["actor"] == route["actor"])
    before = await runtime.chat.activity.context(route["actor"], route["scope"])
    calls = []

    async def generate(snapshot):
        calls.append(snapshot)
        assert QUOTE in json.dumps(snapshot, ensure_ascii=False)
        fail(runtime, route["event_id"])
        return "这条旧引用不应发送。"

    runtime.chat.qq.generate = generate
    assert await runtime.chat.qq._candidate(target) is None

    assert len(calls) == 1
    assert await runtime.rows("qq_operations") == []
    assert runtime.adapter.calls == []
    assert (
        await runtime.chat.memory.prepare(route["actor"], route["scope"], "继续")
    ).epoch == before["privacy_revision"]
    assert any(row["outcome"] == "source_revision_changed" for row in await runtime.rows("audit"))
    with runtime.chat.store._connect() as conn:
        assert (
            conn.execute("SELECT response FROM dialogue WHERE event_id='quote-b'").fetchone()[0]
            == QUOTE
        )


async def test_social_enqueue_rechecks_read_graph_inside_existing_ledger_transaction(
    runtime, monkeypatch
):
    route, evidence = await quoted(runtime)
    snapshot = await runtime.chat.activity.context(route["actor"], route["scope"])
    assert await runtime.chat.activity._context_current(route["actor"], route["scope"], snapshot)
    enqueue = runtime.chat.qq.ledger.enqueue

    async def revoke_before_transaction(data, *, guard=None):
        assert guard is not None
        fail(runtime, route["event_id"])
        return await enqueue(data, guard=guard)

    monkeypatch.setattr(runtime.chat.qq.ledger, "enqueue", revoke_before_transaction)
    with pytest.raises(MemoryContextChanged):
        await runtime.chat.qq.enqueue(
            route,
            "private_message",
            payload={"text": "不能重签旧历史。"},
            evidence=evidence,
            read_context=snapshot.recalled,
        )

    assert await runtime.rows("qq_operations") == [] and runtime.adapter.calls == []


async def test_ledger_optional_guard_runs_under_write_transaction_and_rolls_back(runtime):
    route, _ = await quoted(runtime)
    observed = []

    def guard(conn):
        observed.append(conn.in_transaction)
        conn.execute("UPDATE qq_contacts SET dnd=1 WHERE user_id=?", (USER,))
        return False

    with pytest.raises(MemoryContextChanged):
        await runtime.chat.qq.ledger.enqueue(
            {
                **route,
                "kind": "private_message",
                "payload": {"text": "guarded"},
                "dedup_key": "guarded",
            },
            guard=guard,
        )

    assert observed == [True]
    assert await runtime.rows("qq_operations") == []
    assert not (await runtime.chat.qq.ledger.targets())[0]["dnd"]
