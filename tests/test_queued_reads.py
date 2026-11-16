"""D2-B2-A existing durable queues, synthetic records and captured QQ only."""

import asyncio
import json

import pytest
from test_qq_history_validation import QUOTE, fail, quoted
from test_qq_social import runtime as runtime

from nianqing import queued_reads


async def contextual_operation(runtime, *, key="context-bound"):
    route, evidence = await quoted(runtime)
    snapshot = await runtime.chat.activity.context(route["actor"], route["scope"])
    operation = await runtime.chat.qq.enqueue(
        route,
        "private_message",
        payload={"text": "已授权上下文形成的合成草稿。"},
        evidence=evidence,
        read_context=snapshot.recalled,
        dedup_key=key,
    )
    return route, evidence, operation


async def test_queue_receipt_freezes_actual_versions_history_and_auxiliary_without_body(runtime):
    route, evidence, identifier = await contextual_operation(runtime)
    row = await runtime.chat.qq.ledger.operation(identifier)
    capsule = row["payload"][queued_reads.KEY]
    assert capsule["mode"] == "contextual"
    assert capsule["owner"] == route["actor"] and capsule["scope"] == route["scope"]
    assert {entry[0] for entry in capsule["memories"]} >= set(evidence)
    assert any(entry[0] == "quote-b" for entry in capsule["history"])
    assert capsule["auxiliary"]
    encoded = json.dumps(capsule, ensure_ascii=False)
    assert QUOTE not in encoded and "projection" not in encoded
    assert "上次" not in encoded and "text" not in capsule
    assert await runtime.chat.qq.ledger.db(
        lambda conn: queued_reads.validate(
            conn, route["actor"], route["scope"], row["payload"], runtime.chat.settings
        )
    )
    assert (await runtime.chat.qq.execute(identifier))["status"] == "sent"


async def test_queued_history_reference_without_new_memory_cannot_survive_source_failure(runtime):
    route, _evidence, identifier = await contextual_operation(runtime)
    fail(runtime, route["event_id"])
    result = await runtime.chat.qq.execute(identifier)
    assert result["status"] == "denied"
    assert runtime.adapter.calls == []


async def test_successful_transport_receipt_keeps_authorized_experience_and_dedup(runtime):
    route, evidence, identifier = await contextual_operation(runtime)
    original = await runtime.chat.qq.ledger.operation(identifier)
    result = await runtime.chat.qq.execute(identifier)
    assert result["status"] == "sent"
    event = "qq-operation:" + identifier

    def read(conn):
        memories = conn.execute("SELECT id FROM memories WHERE source_event=?", (event,)).fetchall()
        assert len(memories) == 1
        return memories[0]["id"], {
            row["source_id"]
            for row in conn.execute(
                "SELECT source_id FROM memory_links WHERE derived_id=?", (memories[0]["id"],)
            )
        }

    receipt = await runtime.chat.qq.ledger.db(read)
    assert receipt[1] == set(evidence)
    await runtime.chat.qq._receipt(original, result, runtime.chat.activity.run_id)
    assert await runtime.chat.qq.ledger.db(read) == receipt
    assert (await runtime.chat.qq.execute(identifier))["status"] == "sent"
    assert len(runtime.adapter.calls) == 1


async def test_private_delete_after_finish_cannot_recreate_late_receipt(runtime, monkeypatch):
    route, evidence, identifier = await contextual_operation(runtime)
    original_audit = runtime.chat.qq.ledger.audit
    deleted = False

    async def audit(kind, reason, event_id=None):
        nonlocal deleted
        if kind == "private_message" and reason == "sent":
            assert not deleted
            assert await runtime.chat.memory.delete(route["actor"], route["scope"], evidence[0])
            deleted = True
            current = await runtime.chat.qq.ledger.operation(identifier)
            assert current["status"] == "sent"
            assert current["payload"] == {} and current["result"]["status"] == "redacted"
        await original_audit(kind, reason, event_id)

    monkeypatch.setattr(runtime.chat.qq.ledger, "audit", audit)
    assert (await runtime.chat.qq.execute(identifier))["status"] == "sent"
    assert deleted and len(runtime.adapter.calls) == 1
    event = "qq-operation:" + identifier
    assert await runtime.chat.qq.ledger.db(
        lambda conn: (
            conn.execute("SELECT count(*) FROM events WHERE id=?", (event,)).fetchone()[0],
            conn.execute("SELECT count(*) FROM memories WHERE source_event=?", (event,)).fetchone()[
                0
            ],
        )
    ) == (0, 0)
    current = await runtime.chat.qq.ledger.operation(identifier)
    assert current["status"] == "sent" and current["result"]["status"] == "redacted"
    assert not await runtime.chat.qq.ledger.finish(
        identifier, {"status": "sent", "external_id": "late"}
    )


async def test_untracked_legacy_queue_task_is_denied_not_rebound(runtime):
    route, _ = await runtime.seed()
    identifier = await runtime.operation(route)
    await runtime.chat.qq.ledger.db(
        lambda conn: conn.execute(
            "UPDATE qq_operations SET payload=? WHERE id=?",
            (json.dumps({"text": "旧草稿", "privacy_revision": 0}), identifier),
        )
    )
    assert (await runtime.chat.qq.execute(identifier))["status"] == "denied"
    assert runtime.adapter.calls == []
    assert queued_reads.KEY not in (await runtime.chat.qq.ledger.operation(identifier))["payload"]


async def test_caller_supplied_receipt_cannot_forge_server_scope_or_sources(runtime):
    route, _ = await runtime.seed()
    identifier = await runtime.operation(
        route,
        payload={"text": "可信字面操作", queued_reads.KEY: {"format": 1, "owner": "other"}},
    )
    row = await runtime.chat.qq.ledger.operation(identifier)
    assert row["payload"][queued_reads.KEY]["owner"] == route["actor"]
    assert row["payload"][queued_reads.KEY]["mode"] == "literal"
    assert (await runtime.chat.qq.execute(identifier))["status"] == "sent"


async def test_missing_explicit_evidence_is_recorded_unknown_and_never_authorizes_send(runtime):
    route, _ = await runtime.seed()
    identifier = await runtime.operation(route, evidence=["does-not-exist"])
    row = await runtime.chat.qq.ledger.operation(identifier)
    assert not queued_reads.refs(row["payload"])["known"]
    assert (await runtime.chat.qq.execute(identifier))["status"] == "denied"
    assert runtime.adapter.calls == []


async def test_receipt_without_declared_coverage_is_unknown_active_work(runtime):
    route, _ = await runtime.seed()
    identifier = await runtime.operation(route)
    row = await runtime.chat.qq.ledger.operation(identifier)
    row["payload"][queued_reads.KEY]["coverage"] = []
    await runtime.chat.qq.ledger.db(
        lambda conn: conn.execute(
            "UPDATE qq_operations SET payload=? WHERE id=?",
            (json.dumps(row["payload"]), identifier),
        )
    )
    assert not queued_reads.refs(row["payload"])["known"]
    outcome = await runtime.chat.qq.ledger.db(
        lambda conn: queued_reads.invalidate(
            conn,
            {"owner": route["actor"], "memory_ids": ["unrelated-source"]},
            private=False,
            reason="source_withdrawal",
        )
    )
    assert outcome["unknown"] == 1
    current = await runtime.chat.qq.ledger.operation(identifier)
    assert current["status"] == "cancelled"
    assert current["result"]["reason"] == "queued_dependency_unknown"
    assert (await runtime.chat.qq.execute(identifier))["status"] == "cancelled"
    assert runtime.adapter.calls == []


async def test_dedup_does_not_resign_unknown_old_draft(runtime):
    route, _ = await runtime.seed()
    identifier = await runtime.operation(route, dedup_key="same")
    await runtime.chat.qq.ledger.db(
        lambda conn: conn.execute("UPDATE qq_operations SET payload='{}' WHERE id=?", (identifier,))
    )
    assert await runtime.operation(route, dedup_key="same") == identifier
    assert (await runtime.chat.qq.ledger.operation(identifier))["payload"] == {}
    assert (await runtime.chat.qq.execute(identifier))["status"] == "denied"


@pytest.mark.parametrize("starting_status", ["pending", "running", "sent"])
async def test_private_invalidation_redacts_precisely_including_terminal_payload(
    runtime, starting_status
):
    route, evidence, identifier = await contextual_operation(runtime)
    unrelated_route, _ = await runtime.seed(user="23456")
    unrelated = await runtime.operation(
        unrelated_route, payload={"text": "独立联系人草稿"}, dedup_key="unrelated"
    )
    await runtime.chat.qq.ledger.db(
        lambda conn: conn.execute(
            "UPDATE qq_operations SET status=? WHERE id=?", (starting_status, identifier)
        )
    )
    impact = {"owner": route["actor"], "memory_ids": evidence, "event_ids": [route["event_id"]]}
    result = await runtime.chat.qq.ledger.db(
        lambda conn: queued_reads.invalidate(conn, impact, private=True, reason="privacy_delete")
    )
    row = await runtime.chat.qq.ledger.operation(identifier)
    assert result["qq_operations"] == 1
    assert (
        row["status"]
        == {"pending": "cancelled", "running": "unknown", "sent": "sent"}[starting_status]
    )
    assert row["payload"] == {} and row["evidence"] == []
    assert row["result"] == {"status": "redacted", "reason": "queued_source_withdrawn"}
    assert not await runtime.chat.qq.ledger.finish(
        identifier, {"status": "sent", "external_id": "late"}
    )
    other = await runtime.chat.qq.ledger.operation(unrelated)
    assert other["status"] == "pending" and other["payload"]["text"] == "独立联系人草稿"
    assert await runtime.chat.qq.ledger.db(
        lambda conn: queued_reads.invalidate(conn, impact, private=True, reason="privacy_delete")
    ) == {
        "activities": 0,
        "qq_operations": 0,
        "unknown": 0,
        "unknown_terminal": 0,
        "truncated": False,
    }


async def test_permission_change_during_target_probe_is_rechecked_before_transport(runtime):
    runtime.chat.settings.qq.allow_stranger_private = True
    route, evidence = await runtime.seed(group="77777")
    snapshot = await runtime.chat.activity.context(route["actor"], route["scope"])
    identifier = await runtime.chat.qq.enqueue(
        route,
        "private_message",
        payload={"text": "不得在等待后发送"},
        evidence=evidence,
        read_context=snapshot.recalled,
    )
    runtime.adapter.member_started, runtime.adapter.member_continue = (
        asyncio.Event(),
        asyncio.Event(),
    )
    task = asyncio.create_task(runtime.chat.qq.execute(identifier))
    await asyncio.wait_for(runtime.adapter.member_started.wait(), timeout=3)
    fail(runtime, route["event_id"])
    runtime.adapter.member_continue.set()
    assert (await asyncio.wait_for(task, timeout=3))["status"] == "cancelled"
    assert runtime.adapter.calls == []


async def test_invalidation_transaction_failure_rolls_back_and_does_not_resend(runtime):
    route, evidence, identifier = await contextual_operation(runtime)
    before = await runtime.chat.qq.ledger.operation(identifier)

    def fail_transaction(conn):
        queued_reads.invalidate(
            conn,
            {"owner": route["actor"], "memory_ids": evidence},
            private=True,
            reason="privacy_delete",
        )
        raise RuntimeError("synthetic failure")

    with pytest.raises(RuntimeError, match="synthetic failure"):
        await runtime.chat.qq.ledger.db(fail_transaction)
    assert await runtime.chat.qq.ledger.operation(identifier) == before


async def test_share_withdrawal_preserves_origin_scope_tasks(runtime):
    route, evidence, identifier = await contextual_operation(runtime)
    result = await runtime.chat.qq.ledger.db(
        lambda conn: queued_reads.invalidate(
            conn,
            {"owner": route["actor"], "memory_ids": evidence, "allowed_scope": route["scope"]},
            private=False,
            reason="share_withdrawal",
        )
    )
    assert result["qq_operations"] == 0
    assert (await runtime.chat.qq.ledger.operation(identifier))["status"] == "pending"


async def test_unknown_terminal_gap_is_reported_not_erased_by_guess(runtime):
    route, _ = await runtime.seed()
    identifier = await runtime.operation(route)
    await runtime.chat.qq.ledger.db(
        lambda conn: conn.execute(
            "UPDATE qq_operations SET status='sent',payload=? WHERE id=?",
            (json.dumps({"text": "来源未知，不猜测删除范围"}), identifier),
        )
    )
    result = await runtime.chat.qq.ledger.db(
        lambda conn: queued_reads.invalidate(
            conn,
            {"owner": route["actor"], "memory_ids": ["unrelated"]},
            private=True,
            reason="privacy_delete",
        )
    )
    assert result["unknown_terminal"] == 1 and result["qq_operations"] == 0
    assert (await runtime.chat.qq.ledger.operation(identifier))["payload"][
        "text"
    ] == "来源未知，不猜测删除范围"
