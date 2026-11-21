"""B2-B1: verify real isolated backup contents using synthetic data only."""

import json
import sqlite3
from pathlib import Path

import pytest
from test_dialogue_read_migration import schema8 as schema8
from test_dialogue_reads import commit, prepare
from test_memory_versions import OWNER, PRIVATE, Repository
from test_safe_recovery import backup, checkpoint, rows, snapshot

from nianqing import recovery_privacy
from nianqing.privacy_registry import ensure
from nianqing.recovery import RecoveryError, RecoveryManager
from nianqing.storage import Storage

SECRET = "离线审计私有星图5932"


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "audit-live.sqlite3")


async def quoted_backup(repository, tmp_path):
    root = await repository.put("source", "我喜欢" + SECRET)
    context = await prepare(repository, "consumer", SECRET)
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    assert await commit(repository, "consumer", context, reply="你喜欢" + SECRET)
    # A capsule contains a protected low-entropy state hash, not anonymous data.
    with repository.store._connect() as conn:
        coverage = json.loads(
            conn.execute(
                "SELECT coverage FROM dialogue_read_receipts WHERE event_id='consumer'"
            ).fetchone()[0]
        )
        coverage.append(
            {
                "auxiliary_v1": {
                    "format": 1,
                    "owner": OWNER,
                    "scope": PRIVATE,
                    "persona": {"changes": []},
                    "social": [],
                    "goals": [],
                    "consent": None,
                    "state_hash": "private-state-fingerprint",
                    "memories": [
                        {
                            "memory_id": root,
                            "revision_id": repository.revisions(root)[0]["id"],
                            "source_event": "source",
                            "snapshot": [],
                        }
                    ],
                }
            }
        )
        conn.execute(
            "UPDATE dialogue_read_receipts SET coverage=? WHERE event_id='consumer'",
            (json.dumps(coverage),),
        )
    source, _ = await backup(repository, tmp_path)
    assert await repository.memory.delete(OWNER, PRIVATE, root)
    return root, source


async def test_restore_replays_private_read_capsule_erasure_not_only_memory_rows(
    repository, tmp_path
):
    root, source = await quoted_backup(repository, tmp_path)
    manager = RecoveryManager(repository.store)
    trusted = checkpoint(repository)
    before = snapshot(repository.store.path)
    destination = tmp_path / "audited-copy.sqlite3"

    prepared = await manager.prepare_restore(source, destination, trusted_checkpoint=trusted)

    assert snapshot(repository.store.path) == before
    assert rows(destination, "memories") == []
    assert rows(destination, "dialogue") == []
    assert not any(row["memory_id"] == root for row in rows(destination, "dialogue_memory_reads"))
    assert "private-state-fingerprint" not in json.dumps(
        rows(destination, "dialogue_read_receipts")
    )
    checked = await manager.preflight_restore(prepared, trusted_checkpoint=trusted)
    assert checked["quarantined"] is True and checked["activation_enabled"] is False
    # The offline source is preserved, including its old contents. This process
    # cleans an isolated output; it does not erase all copies of the backup.
    assert SECRET in str(rows(source, "memories"))


async def test_restore_does_not_retain_unknown_pending_activity_decision_text(repository, tmp_path):
    root = await repository.put("source", "我喜欢" + SECRET)
    with repository.store._connect() as conn:
        conn.execute(
            """INSERT INTO activities
            (id,owner,scope,kind,status,planned_at,due_at,expires_at,evidence,payload,result,decision,dedup_key)
            VALUES('unknown-pending',?,?,'review','pending',?,?,?,'[]','{}','{}',?,'audit-unknown')""",
            (
                OWNER,
                PRIVATE,
                "2026-11-01T00:00:00Z",
                "2026-11-01T00:00:00Z",
                "2027-11-01T00:00:00Z",
                SECRET,
            ),
        )
    source, _ = await backup(repository, tmp_path)
    assert await repository.memory.delete(OWNER, PRIVATE, root)
    destination = tmp_path / "pending-copy.sqlite3"

    prepared = await RecoveryManager(repository.store).prepare_restore(
        source, destination, trusted_checkpoint=checkpoint(repository)
    )

    assert prepared["quarantined"] is True
    (activity,) = rows(destination, "activities")
    assert activity["status"] == "cancelled"
    assert SECRET not in json.dumps(activity, ensure_ascii=False)
    with sqlite3.connect(destination) as conn:
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


async def test_known_orphaned_read_without_a_root_is_refused_not_declared_reconciled(
    repository, tmp_path
):
    root = await repository.put("source", "我喜欢" + SECRET)
    context = await prepare(repository, "consumer", SECRET)
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    assert await commit(repository, "consumer", context, reply=SECRET)
    # Model a previously inaccessible/missing source, not a supported deletion.
    with repository.store._connect() as conn:
        conn.execute("DELETE FROM memories WHERE id=?", (root,))
    source, _ = await backup(repository, tmp_path)
    repository.store.privacy_journal.intent(
        OWNER, [{"memory_id": root, "owner": OWNER}], "privacy_deleted", schema=9
    )
    before = snapshot(repository.store.path)
    destination = tmp_path / "orphan-copy.sqlite3"

    with pytest.raises(RecoveryError, match="restore_privacy_read_remaining"):
        await RecoveryManager(repository.store).prepare_restore(
            source, destination, trusted_checkpoint=checkpoint(repository)
        )

    assert snapshot(repository.store.path) == before
    assert destination.with_name(destination.name + ".restore-quarantine").exists()
    with pytest.raises(RuntimeError, match="quarantined"):
        await Storage(destination).initialize({})


async def test_preflight_rechecks_old_seals_instead_of_trusting_an_applied_marker(
    repository, tmp_path, monkeypatch
):
    root, source = await quoted_backup(repository, tmp_path)
    manager = RecoveryManager(repository.store)
    destination = tmp_path / "old-preparation.sqlite3"
    trusted = checkpoint(repository)
    # Reproduce the previous release's genuine sealed output: it purged memory
    # roots and marked the journal applied, but did not inspect read capsules.
    inspect = recovery_privacy.inspect
    with monkeypatch.context() as previous_release:
        previous_release.setattr(
            recovery_privacy,
            "replay",
            lambda conn, _owner, ids, _action: repository.memory._purge(conn, ids),
        )
        previous_release.setattr(recovery_privacy, "inspect", lambda *_: {})
        prepared = await manager.prepare_restore(source, destination, trusted_checkpoint=trusted)
    assert any(r["memory_id"] == root for r in rows(destination, "dialogue_memory_reads"))
    assert recovery_privacy.inspect is inspect
    before = snapshot(repository.store.path)

    with pytest.raises(RecoveryError, match="restore_privacy_read_remaining"):
        await manager.preflight_restore(prepared, trusted_checkpoint=trusted)

    assert snapshot(repository.store.path) == before
    assert destination.with_name(destination.name + ".restore-quarantine").exists()


async def test_unknown_history_is_reported_and_cannot_be_promoted_by_caller_metadata(
    repository, tmp_path
):
    repository.source("legacy")
    with repository.store._connect() as conn:
        conn.execute(
            "INSERT INTO dialogue VALUES('legacy',?,?,?,?,?)",
            (OWNER, PRIVATE, SECRET, "旧历史", "2026-11-01T00:00:00Z"),
        )
        conn.execute(
            "INSERT INTO dialogue_read_receipts VALUES('legacy',?,?,'legacy_unknown',?,'[\"legacy_no_read_ledger\"]')",
            (OWNER, PRIVATE, "2026-11-01T00:00:00Z"),
        )
    source, _ = await backup(repository, tmp_path)
    manager = RecoveryManager(repository.store)
    trusted = checkpoint(repository)
    destination = tmp_path / "unknown-copy.sqlite3"
    prepared = await manager.prepare_restore(source, destination, trusted_checkpoint=trusted)
    assert prepared["privacy_audit"]["unknown_dialogue_receipts"] == 1
    assert rows(destination, "dialogue")[0]["prompt"] == SECRET
    prepared["privacy_audit"] = {"all_writers_verified": True, "activation_enabled": True}

    checked = await manager.preflight_restore(prepared, trusted_checkpoint=trusted)

    assert checked["privacy_audit"]["unknown_dialogue_receipts"] == 1
    assert checked["privacy_audit"]["all_writers_verified"] is False
    assert checked["activation_enabled"] is False
    assert SECRET not in json.dumps(checked, ensure_ascii=False)
    with pytest.raises(RuntimeError, match="quarantined"):
        await Storage(destination).initialize({})


async def test_intents_before_backup_do_not_erase_a_legitimately_updated_stable_id(
    repository, tmp_path
):
    root = await repository.put("old", "我喜欢旧茶")
    assert await repository.put("new", "我喜欢新茶") == root
    source, _ = await backup(repository, tmp_path)
    manager = RecoveryManager(repository.store)
    trusted = checkpoint(repository)
    prepared = await manager.prepare_restore(
        source, tmp_path / "updated-copy.sqlite3", trusted_checkpoint=trusted
    )

    checked = await manager.preflight_restore(prepared, trusted_checkpoint=trusted)

    assert checked["privacy_audit"]["replayed_targets"] == 0
    assert {row["id"] for row in rows(Path(prepared["database_path"]), "memories")} == {root}
    assert checked["activation_enabled"] is False


@pytest.mark.parametrize("limit", ["MAX_ROWS", "MAX_BYTES", "MAX_TARGETS"])
async def test_audit_budget_refuses_without_changing_live_or_backup_data(
    repository, tmp_path, monkeypatch, limit
):
    root, source = await quoted_backup(repository, tmp_path)
    before = snapshot(repository.store.path)
    original_backup = source.read_bytes()
    journal = repository.store.privacy_journal_path.read_bytes()
    destination = tmp_path / "over-budget.sqlite3"
    monkeypatch.setattr(recovery_privacy, limit, 0)

    with pytest.raises(RecoveryError, match="restore_privacy_audit_budget_exceeded"):
        await RecoveryManager(repository.store).prepare_restore(
            source, destination, trusted_checkpoint=checkpoint(repository)
        )

    assert snapshot(repository.store.path) == before
    assert source.read_bytes() == original_backup
    assert repository.store.privacy_journal_path.read_bytes() == journal
    if destination.exists():
        assert root in {row["id"] for row in rows(destination, "memories")}
        with pytest.raises(RuntimeError, match="quarantined"):
            await Storage(destination).initialize({})


async def test_repeating_copy_replay_does_not_append_new_revocations_or_replay_social_effects(
    repository, tmp_path
):
    _, source = await quoted_backup(repository, tmp_path)
    manager = RecoveryManager(repository.store)
    trusted = checkpoint(repository)
    journal = repository.store.privacy_journal_path.read_bytes()
    before = snapshot(repository.store.path)

    first = await manager.prepare_restore(
        source, tmp_path / "first-audit.sqlite3", trusted_checkpoint=trusted
    )
    second = await manager.prepare_restore(
        source, tmp_path / "second-audit.sqlite3", trusted_checkpoint=trusted
    )

    assert snapshot(repository.store.path) == before
    assert repository.store.privacy_journal_path.read_bytes() == journal
    assert first["privacy_audit"] == second["privacy_audit"]
    for table in (
        "memories",
        "dialogue_read_receipts",
        "dialogue_memory_reads",
        "dialogue_history_reads",
        "social_events",
        "goal_history",
    ):
        assert rows(Path(first["database_path"]), table) == rows(
            Path(second["database_path"]), table
        )


def test_read_only_inspection_rejects_known_auxiliary_capsule_residue(repository):
    repository.source("capsule")
    root = "previously-removed-memory"
    coverage = [
        "long_term_and_history",
        {
            "auxiliary_v1": {
                "format": 1,
                "owner": OWNER,
                "scope": PRIVATE,
                "persona": {"changes": []},
                "social": [],
                "goals": [],
                "consent": None,
                "memories": [
                    {
                        "memory_id": root,
                        "revision_id": "old-version",
                        "source_event": "source",
                        "snapshot": [],
                    }
                ],
            }
        },
    ]
    with repository.store._connect() as conn:
        conn.execute(
            "INSERT INTO dialogue_read_receipts VALUES('capsule',?,?,'recorded',?,?)",
            (OWNER, PRIVATE, "2026-11-01T00:00:00Z", json.dumps(coverage)),
        )
        before = conn.total_changes
        with pytest.raises(RecoveryError, match="restore_privacy_auxiliary_remaining"):
            recovery_privacy.inspect(conn, [{"targets": [{"memory_id": root}]}])
        assert conn.total_changes == before


async def test_schema8_audit_reports_missing_ledger_without_silent_migration(schema8, tmp_path):
    store = Storage(schema8)
    with store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        ensure(conn, store.privacy_journal)
    manager = RecoveryManager(store)
    source = tmp_path / "schema8-backup.sqlite3"
    await manager.backup(source)
    trusted = store.privacy_journal.checkpoint()
    destination = tmp_path / "schema8-audit.sqlite3"

    prepared = await manager.prepare_restore(source, destination, trusted_checkpoint=trusted)
    checked = await manager.preflight_restore(prepared, trusted_checkpoint=trusted)

    assert checked["privacy_audit"]["read_ledger_available"] is False
    assert checked["privacy_audit"]["all_writers_verified"] is False
    assert checked["activation_enabled"] is False
    with sqlite3.connect(destination) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 8


async def test_mixed_person_deletion_registration_refuses_before_copying(repository, tmp_path):
    root = await repository.put("source", "我喜欢" + SECRET)
    source, _ = await backup(repository, tmp_path)
    repository.store.privacy_journal.intent(
        "qq:another-person", [{"memory_id": root, "owner": OWNER}], "privacy_deleted", schema=9
    )
    destination = tmp_path / "wrong-person.sqlite3"
    before = snapshot(repository.store.path)

    with pytest.raises(RecoveryError, match="restore_target_owner_mismatch"):
        await RecoveryManager(repository.store).prepare_restore(
            source, destination, trusted_checkpoint=checkpoint(repository)
        )

    assert not destination.exists()
    assert snapshot(repository.store.path) == before


async def test_pending_intent_copy_replay_does_not_reconcile_the_live_database(
    repository, tmp_path
):
    root = await repository.put("source", "我喜欢" + SECRET)
    source, _ = await backup(repository, tmp_path)
    repository.store.privacy_journal.intent(
        OWNER, [{"memory_id": root, "owner": OWNER}], "privacy_deleted", schema=9
    )
    trusted = checkpoint(repository)
    manager = RecoveryManager(repository.store)
    prepared = await manager.prepare_restore(
        source, tmp_path / "pending-intent.sqlite3", trusted_checkpoint=trusted
    )
    assert rows(Path(prepared["database_path"]), "memories") == []
    assert root in {row["id"] for row in rows(repository.store.path, "memories")}

    with pytest.raises(RecoveryError):
        await manager.preflight_restore(prepared, trusted_checkpoint=trusted)

    assert prepared["quarantined"] is True
    assert not [
        row
        for row in rows(repository.store.path, "audit")
        if row["category"] == "recovery_preflight"
    ]


async def test_backup_copy_cleans_completed_qq_capsule_and_draft_without_dispatch(tmp_path):
    from test_qq_social import Runtime
    from test_queued_reads import contextual_operation

    runtime = Runtime(tmp_path / "qq-audit.sqlite3")
    await runtime.start()
    try:
        route, evidence, operation = await contextual_operation(runtime)
        with runtime.chat.store._connect() as conn:
            conn.execute("UPDATE qq_operations SET evidence='[]' WHERE id=?", (operation,))
        assert (await runtime.chat.qq.execute(operation))["status"] == "sent"
        manager = RecoveryManager(runtime.chat.store)
        source = tmp_path / "qq-backup.sqlite3"
        await manager.backup(source)
        assert await runtime.chat.memory.delete(route["actor"], route["scope"], evidence[0])
        calls = list(runtime.adapter.calls)
        trusted = runtime.chat.store.privacy_journal.checkpoint()
        destination = tmp_path / "qq-audited-copy.sqlite3"

        prepared = await manager.prepare_restore(source, destination, trusted_checkpoint=trusted)
        checked = await manager.preflight_restore(prepared, trusted_checkpoint=trusted)

        assert runtime.adapter.calls == calls
        (operation_row,) = rows(destination, "qq_operations")
        assert operation_row["status"] == "sent"
        assert operation_row["payload"] == "{}" and operation_row["evidence"] == "[]"
        assert "已授权上下文形成的合成草稿" not in json.dumps(operation_row, ensure_ascii=False)
        assert checked["activation_enabled"] is False
        assert not [
            row
            for row in rows(destination, "memories")
            if row["source_event"] == "qq-operation:" + operation
        ]
    finally:
        await runtime.chat.close()


@pytest.mark.parametrize("table", ["goals", "activity_decisions", "persona_history"])
def test_named_auxiliary_evidence_residue_is_refused_read_only(repository, table):
    with repository.store._connect() as conn:
        # Isolate the scan contract with a SELECT-only evidence view, retaining
        # the real database and all other structures. No destructive cleanup.
        conn.execute(f"ALTER TABLE {table} RENAME TO original_{table}")
        conn.execute(f"CREATE VIEW {table} AS SELECT '[\"removed-private-source\"]' AS evidence")
        before = conn.total_changes
        with pytest.raises(RecoveryError, match="restore_privacy_evidence_remaining"):
            recovery_privacy.inspect(conn, [{"targets": [{"memory_id": "removed-private-source"}]}])
        assert conn.total_changes == before


def test_empty_recorded_coverage_is_unknown_not_proof_of_safe_history(repository):
    repository.source("empty-coverage")
    with repository.store._connect() as conn:
        conn.execute(
            "INSERT INTO dialogue_read_receipts VALUES('empty-coverage',?,?,'recorded',?,'[]')",
            (OWNER, PRIVATE, "2026-11-01T00:00:00Z"),
        )
        before = conn.total_changes
        report = recovery_privacy.inspect(conn, [])
        assert report["unknown_dialogue_receipts"] == 1
        assert report["all_writers_verified"] is False
        assert conn.total_changes == before
