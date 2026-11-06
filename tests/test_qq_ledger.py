"""QQ ledger tests use real SQLite; no account or network is contacted."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest
from schema_fixtures import remove_v2_extensions_for_legacy_fixture

from nianqing.qq_ledger import QQLedger
from nianqing.storage import Storage

NOW = datetime(2026, 11, 5, 4, tzinfo=UTC)


@pytest.fixture
async def ledger(tmp_path):
    store = Storage(tmp_path / "qq.sqlite3")
    await store.initialize({})
    return QQLedger(store, lambda: NOW)


def incoming(event_id="message:1", **changes):
    return {
        "event_id": event_id,
        "kind": "message",
        "platform_id": "onebot",
        "self_id": "12345",
        "user_id": "67890",
        "group_id": None,
        "actor": "actor:67890",
        "scope": "private:67890",
        "text": "你好",
        **changes,
    }


def planned(dedup_key="operation:1", **changes):
    return {
        "platform_id": "onebot",
        "self_id": "12345",
        "user_id": "67890",
        "group_id": None,
        "actor": "actor:67890",
        "scope": "private:67890",
        "kind": "private_message",
        "payload": {"text": "你好"},
        "evidence": ["memory:1"],
        "event_id": "message:1",
        "dedup_key": dedup_key,
        **changes,
    }


async def counts(ledger, user_id="67890", group_id=None):
    return await ledger.counts(
        "onebot", "12345", user_id, group_id, NOW.replace(hour=0), NOW + timedelta(days=1)
    )


async def test_migration_adds_metadata_without_replacing_core_tables(ledger):
    conn = ledger.store._connect()
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == Storage.SCHEMA_VERSION
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {
            "memories",
            "persona",
            "social_events",
            "goals",
            "activities",
            "qq_contacts",
            "qq_operations",
            "qq_requests",
            "qq_inbound",
        } <= tables
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        conn.close()


async def test_inbound_is_deduplicated_and_does_not_persist_message_body(ledger):
    body = "私聊秘密不可进入第二个数据库"
    assert await ledger.inbound(incoming(text=body))
    assert not await ledger.inbound(incoming(text=body))
    row = await ledger.contact("onebot", "12345", "67890")
    assert row["known"] and not row["is_friend"]
    conn = ledger.store._connect()
    try:
        assert body not in json.dumps(
            [dict(r) for r in conn.execute("SELECT * FROM qq_inbound")], ensure_ascii=False
        )
        assert conn.execute("SELECT count(*) FROM qq_inbound").fetchone()[0] == 1
    finally:
        conn.close()


async def test_contacts_separate_scope_metadata_but_preserve_stable_actor(ledger):
    await ledger.inbound(incoming())
    await ledger.inbound(incoming("message:2", group_id="99999", scope="group:99999"))
    targets = await ledger.targets()
    assert len(targets) == 2
    assert {r["actor"] for r in targets} == {"actor:67890"}
    assert {r["group_id"] for r in targets} == {"", "99999"}
    await ledger.set_contact("onebot", "12345", "67890", declined=True)
    assert not (await ledger.contact("onebot", "12345", "67890", "99999"))["declined"]


async def test_decline_persists_until_explicit_restore_and_appropriate_chat_resets_unanswered(
    ledger,
):
    await ledger.inbound(incoming())
    await ledger.set_contact("onebot", "12345", "67890", unanswered=2)
    await ledger.inbound(incoming("message:2", text="不要主动联系我", declined=True))
    await ledger.inbound(incoming("message:3", text="今天下雨了"))
    contact = await ledger.contact("onebot", "12345", "67890")
    assert contact["declined"] and contact["unanswered"] == 0
    await ledger.inbound(incoming("message:4", text="可以恢复主动联系", restore_contact=True))
    assert not (await ledger.contact("onebot", "12345", "67890"))["declined"]


async def test_poke_and_empty_message_do_not_reset_unanswered(ledger):
    await ledger.inbound(incoming())
    await ledger.set_contact("onebot", "12345", "67890", unanswered=2)
    await ledger.inbound(incoming("notice:2", kind="poke"))
    await ledger.inbound(incoming("message:3", text=""))
    assert (await ledger.contact("onebot", "12345", "67890"))["unanswered"] == 2


async def test_dedup_survives_restart_and_changed_proposal_content(ledger):
    first = await ledger.enqueue(planned())
    assert await ledger.enqueue(planned(payload={"text": "不同内容"})) == first
    reopened = QQLedger(ledger.store, lambda: NOW)
    assert await reopened.enqueue(planned()) == first
    assert len(await reopened.pending()) == 1


async def test_concurrent_claim_is_unique_and_reserves_one_attempt(ledger):
    await ledger.inbound(incoming())
    identifier = await ledger.enqueue(planned())
    results = await asyncio.gather(*(ledger.claim(identifier) for _ in range(8)))
    assert sum(r is not None for r in results) == 1
    assert (await ledger.contact("onebot", "12345", "67890"))["unanswered"] == 1
    assert (await counts(ledger))["private_today"] == 1


async def test_claim_guard_runs_in_transaction_and_can_deny(ledger):
    identifier = await ledger.enqueue(planned())
    called = []

    def guard(conn):
        called.append(conn.in_transaction)
        return False

    assert await ledger.claim(identifier, guard=guard) is None
    assert called == [True]
    assert (await ledger.operation(identifier))["status"] == "pending"
    assert (await counts(ledger))["private_today"] == 0


async def test_atomic_guard_enforces_frequency_across_different_pending_operations(ledger):
    identifiers = [await ledger.enqueue(planned(f"operation:{i}")) for i in range(2)]

    def guard(conn):
        return (
            ledger.counts_in(
                conn, "onebot", "12345", "67890", None, NOW.replace(hour=0), NOW + timedelta(days=1)
            )["private_today"]
            < 1
        )

    results = await asyncio.gather(*(ledger.claim(i, guard=guard) for i in identifiers))
    assert sum(r is not None for r in results) == 1


async def test_explicit_response_does_not_consume_proactive_budget_or_unanswered(ledger):
    await ledger.inbound(incoming())
    identifier = await ledger.enqueue(
        planned(payload={"text": "直接回应", "explicit_request": True})
    )
    assert await ledger.claim(identifier)
    assert (await counts(ledger))["private_today"] == 0
    assert (await ledger.contact("onebot", "12345", "67890"))["unanswered"] == 0


async def test_unknown_outcome_is_terminal_counted_and_never_retried(ledger):
    identifier = await ledger.enqueue(planned())
    await ledger.claim(identifier)
    assert await ledger.finish(identifier, {"status": "unknown", "error": "timeout"})
    assert not await ledger.finish(identifier, {"status": "sent", "external_id": "123"})
    assert await ledger.claim(identifier) is None
    assert (await counts(ledger))["private_today"] == 1
    assert await ledger.recover() == {"unknown": 0, "expired": 0}


async def test_recovery_never_replays_overdue_or_potentially_sent_operations(ledger):
    running = await ledger.enqueue(planned("running"))
    await ledger.claim(running)
    overdue = await ledger.enqueue(planned("old"))
    future = await ledger.enqueue(planned("future", due_at=NOW + timedelta(days=3)))
    ledger.clock = lambda: NOW + timedelta(days=2)
    assert await ledger.recover() == {"unknown": 1, "expired": 1}
    assert (await ledger.operation(running))["status"] == "unknown"
    assert (await ledger.operation(overdue))["status"] == "expired"
    assert (await ledger.operation(future))["status"] == "pending"
    assert await ledger.pending() == []
    assert await ledger.recover() == {"unknown": 0, "expired": 0}


async def test_pending_expires_instead_of_sending_after_expiry(ledger):
    identifier = await ledger.enqueue(planned(expires_at=NOW + timedelta(minutes=1)))
    ledger.clock = lambda: NOW + timedelta(minutes=2)
    assert await ledger.pending() == []
    assert await ledger.claim(identifier) is None
    assert (await ledger.operation(identifier))["status"] == "expired"


async def test_group_daily_counts_are_shared_between_members_but_isolated_between_groups(ledger):
    for key, user, group in [
        ("a", "67890", "99999"),
        ("b", "22222", "99999"),
        ("c", "67890", "88888"),
    ]:
        identifier = await ledger.enqueue(
            planned(key, user_id=user, group_id=group, kind="group_message")
        )
        await ledger.claim(identifier)
    assert (await counts(ledger, group_id="99999"))["group_today"] == 2
    assert (await counts(ledger, group_id="88888"))["group_today"] == 1
    assert (await counts(ledger))["group_today"] == 0


async def test_group_leave_cancels_only_matching_platform_and_group(ledger):
    first = await ledger.enqueue(planned("a", group_id="99999", kind="group_message"))
    second = await ledger.enqueue(planned("b", group_id="88888", kind="group_message"))
    assert await ledger.cancel_group("onebot", "12345", "99999") == 1
    assert await ledger.claim(first) is None
    assert await ledger.claim(second)


async def test_friend_request_flags_are_deduplicated_and_deferral_is_not_replayed_as_new(ledger):
    data = incoming("request:1", kind="friend_request", text="", request_flag="opaque")
    assert await ledger.inbound(data)
    assert len(await ledger.requests()) == 1
    assert await ledger.set_request("opaque", "onebot", "12345", "deferred")
    assert not await ledger.inbound(data)
    assert (await ledger.request("opaque", "onebot", "12345"))["status"] == "deferred"
    assert await ledger.requests() == []


@pytest.mark.parametrize("approve,status", [(True, "accepted"), (False, "rejected")])
async def test_friend_request_result_records_actual_accept_or_reject(ledger, approve, status):
    await ledger.inbound(
        incoming("request:1", kind="friend_request", request_flag="opaque", text="")
    )
    identifier = await ledger.enqueue(
        planned(kind="friend_request", payload={"request_flag": "opaque", "approve": approve})
    )
    await ledger.claim(identifier)
    assert await ledger.finish(identifier, {"status": "accepted"})
    assert (await ledger.request("opaque", "onebot", "12345"))["status"] == status


async def test_operation_receipt_does_not_duplicate_transport_data_or_body(ledger):
    identifier = await ledger.enqueue(planned())
    await ledger.claim(identifier)
    await ledger.finish(
        identifier, {"status": "sent", "external_id": "123", "data": {"secret": "private body"}}
    )
    assert (await ledger.operation(identifier))["result"] == {
        "status": "sent",
        "external_id": "123",
    }


async def test_source_deletion_redacts_pending_and_sent_payloads_but_preserves_dedup(ledger):
    pending = await ledger.enqueue(planned("pending", payload={"text": "私聊秘密"}))
    sent = await ledger.enqueue(planned("sent", payload={"text": "私聊秘密"}))
    await ledger.claim(sent)
    await ledger.finish(sent, {"status": "sent", "external_id": "receipt"})
    await ledger.db(lambda conn: QQLedger.purge(conn, ["memory:1"]))
    first, second = await ledger.operation(pending), await ledger.operation(sent)
    assert first["status"] == "cancelled" and second["status"] == "sent"
    assert first["payload"] == second["payload"] == {}
    assert first["evidence"] == second["evidence"] == []
    assert "私聊秘密" not in json.dumps([first, second], ensure_ascii=False)
    assert await ledger.enqueue(planned("sent")) == sent
    assert await ledger.claim(sent) is None


async def test_share_revocation_only_redacts_other_scope_plans(ledger):
    private = await ledger.enqueue(planned("private"))
    group = await ledger.enqueue(planned("group", group_id="99999", scope="group:99999"))
    await ledger.db(lambda conn: QQLedger.purge(conn, ["memory:1"], allowed_scope="private:67890"))
    assert (await ledger.operation(private))["status"] == "pending"
    assert (await ledger.operation(group))["status"] == "cancelled"


async def test_audit_rejects_raw_private_text_and_only_saves_fixed_categories(ledger):
    with pytest.raises(ValueError):
        await ledger.audit("decision", "私聊秘密")
    await ledger.audit("decision", "declined_by_contact")
    conn = ledger.store._connect()
    try:
        assert (
            conn.execute("SELECT outcome FROM audit ORDER BY id DESC LIMIT 1").fetchone()[0]
            == "declined_by_contact"
        )
    finally:
        conn.close()


async def test_metadata_refuses_arbitrary_relation_fields(ledger):
    await ledger.inbound(incoming())
    with pytest.raises(ValueError):
        await ledger.set_contact("onebot", "12345", "67890", trust=100)
    with pytest.raises(ValueError):
        await ledger.set_contact("onebot", "12345", "67890", dnd="true")


async def test_schema_four_database_migrates_in_place_and_preserves_old_run(ledger):
    conn = ledger.store._connect()
    try:
        old_runs = [dict(r) for r in conn.execute("SELECT * FROM runs")]
        with conn:
            remove_v2_extensions_for_legacy_fixture(conn)
            for name in ("tool_calls", "qq_operations", "qq_requests", "qq_contacts", "qq_inbound"):
                conn.execute(f"DROP TABLE {name}")
            conn.execute("PRAGMA user_version=4")
    finally:
        conn.close()
    await ledger.store.initialize({"migration": "test"})
    conn = ledger.store._connect()
    try:
        for row in old_runs:
            assert (
                dict(conn.execute("SELECT * FROM runs WHERE id=?", (row["id"],)).fetchone()) == row
            )
        assert conn.execute("PRAGMA user_version").fetchone()[0] == Storage.SCHEMA_VERSION
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        conn.close()
    identifier = await ledger.enqueue(planned())
    assert await ledger.claim(identifier)


async def test_success_cannot_be_recorded_before_execution_claim(ledger):
    identifier = await ledger.enqueue(planned())
    assert not await ledger.finish(identifier, {"status": "sent", "external_id": "invented"})
    assert (await ledger.operation(identifier))["status"] == "pending"
    assert await ledger.finish(identifier, {"status": "denied", "error": "permission_denied"})


async def test_interrupted_request_is_unknown_and_not_offered_as_pending_after_restart(ledger):
    await ledger.inbound(
        incoming("request:1", kind="friend_request", request_flag="opaque", text="")
    )
    identifier = await ledger.enqueue(
        planned(kind="friend_request", payload={"request_flag": "opaque", "approve": True})
    )
    await ledger.claim(identifier)
    await ledger.recover()
    assert (await ledger.request("opaque", "onebot", "12345"))["status"] == "unknown"
    assert await ledger.requests() == []


async def test_expired_request_is_deferred_instead_of_automatically_requeued(ledger):
    await ledger.inbound(
        incoming("request:1", kind="friend_request", request_flag="opaque", text="")
    )
    await ledger.enqueue(
        planned(kind="friend_request", payload={"request_flag": "opaque", "approve": True})
    )
    await ledger.recover()
    assert (await ledger.request("opaque", "onebot", "12345"))["status"] == "deferred"
    assert await ledger.requests() == []


async def test_non_message_operations_share_one_account_budget_across_targets_and_groups(ledger):
    for key, user, group, kind in [
        ("delete-a", "11111", None, "delete_friend"),
        ("leave-b", "22222", "99999", "leave_group"),
        ("signature", "12345", None, "signature"),
    ]:
        identifier = await ledger.enqueue(planned(key, user_id=user, group_id=group, kind=kind))
        assert await ledger.claim(identifier)
    other_account = await ledger.enqueue(
        planned("other-account", self_id="33333", kind="signature")
    )
    await ledger.claim(other_account)
    assert (await counts(ledger, user_id="44444", group_id="88888"))["operation_today"] == 3
    assert (await counts(ledger, user_id="11111"))["operation_today"] == 3


async def test_private_and_poke_budgets_follow_same_person_across_temporary_group_routes(ledger):
    for key, group, kind in [
        ("private-a", None, "private_message"),
        ("private-b", "99999", "private_message"),
        ("private-c", "88888", "private_message"),
        ("poke-a", "99999", "poke"),
        ("poke-b", "88888", "poke"),
    ]:
        identifier = await ledger.enqueue(planned(key, group_id=group, kind=kind))
        await ledger.claim(identifier)
    for group in (None, "99999", "88888"):
        current = await counts(ledger, group_id=group)
        assert current["private_today"] == 3 and current["poke_today"] == 2
    assert (await counts(ledger, user_id="22222"))["private_today"] == 0


async def test_unanswered_is_person_wide_and_appropriate_group_reply_resets_all_routes(ledger):
    await ledger.inbound(incoming())
    await ledger.inbound(incoming("group-chat", group_id="99999", scope="group:99999"))
    for key, group in [("private-a", None), ("temporary-private", "99999")]:
        identifier = await ledger.enqueue(planned(key, group_id=group))
        await ledger.claim(identifier)
    assert (await ledger.contact("onebot", "12345", "67890"))["unanswered"] == 2
    assert (await ledger.contact("onebot", "12345", "67890", "99999"))["unanswered"] == 2
    # A newly observed route cannot start a fresh unanswered counter.
    await ledger.inbound(
        incoming("new-poke-route", kind="poke", group_id="88888", scope="group:88888")
    )
    assert (await ledger.contact("onebot", "12345", "67890", "88888"))["unanswered"] == 2
    await ledger.set_contact("onebot", "12345", "67890", declined=True)
    await ledger.inbound(
        incoming(
            "appropriate-group-reply", group_id="99999", scope="group:99999", text="谢谢你的关心"
        )
    )
    for group in (None, "99999", "88888"):
        assert (await ledger.contact("onebot", "12345", "67890", group))["unanswered"] == 0
    assert (await ledger.contact("onebot", "12345", "67890"))["declined"]


async def test_claim_request_processing_flag_is_atomic_across_distinct_operations(ledger):
    await ledger.inbound(
        incoming("request:1", kind="friend_request", request_flag="opaque", text="")
    )
    identifiers = [
        await ledger.enqueue(
            planned(
                f"request-operation:{i}",
                kind="friend_request",
                payload={"request_flag": "opaque", "approve": True},
            )
        )
        for i in range(2)
    ]

    def guard(conn):
        return (
            conn.execute(
                "UPDATE qq_requests SET status='processing' WHERE flag='opaque' AND status IN ('pending','deferred')"
            ).rowcount
            == 1
        )

    results = await asyncio.gather(
        *(ledger.claim(identifier, guard=guard) for identifier in identifiers)
    )
    assert sum(row is not None for row in results) == 1
    assert (await ledger.request("opaque", "onebot", "12345"))["status"] == "processing"
    await ledger.recover()
    assert (await ledger.request("opaque", "onebot", "12345"))["status"] == "unknown"


@pytest.mark.parametrize("outcome", ["failed", "unsupported", "cancelled"])
async def test_unsuccessful_processing_request_is_deferred_without_false_success(ledger, outcome):
    await ledger.inbound(
        incoming("request:1", kind="friend_request", request_flag="opaque", text="")
    )
    identifier = await ledger.enqueue(
        planned(kind="friend_request", payload={"request_flag": "opaque", "approve": True})
    )
    await ledger.claim(identifier)
    await ledger.set_request("opaque", "onebot", "12345", "processing")
    assert await ledger.finish(identifier, {"status": outcome})
    assert (await ledger.request("opaque", "onebot", "12345"))["status"] == "deferred"


async def test_expiring_duplicate_pending_request_cannot_release_another_processing_operation(
    ledger,
):
    await ledger.inbound(
        incoming("request:1", kind="friend_request", request_flag="opaque", text="")
    )
    active = await ledger.enqueue(
        planned(
            "active", kind="friend_request", payload={"request_flag": "opaque", "approve": True}
        )
    )
    expired = await ledger.enqueue(
        planned(
            "expired-duplicate",
            kind="friend_request",
            payload={"request_flag": "opaque", "approve": True},
            expires_at=NOW + timedelta(minutes=1),
        )
    )
    await ledger.claim(active)
    await ledger.set_request("opaque", "onebot", "12345", "processing")
    ledger.clock = lambda: NOW + timedelta(minutes=2)
    await ledger.pending()
    assert (await ledger.operation(expired))["status"] == "expired"
    assert (await ledger.request("opaque", "onebot", "12345"))["status"] == "processing"
