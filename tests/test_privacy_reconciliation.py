"""Trusted online reconciliation with real SQLite/journal, synthetic data only."""

import asyncio
import json
import sqlite3
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from nianqing.config import Settings
from nianqing.memory import MemoryStore
from nianqing.privacy_journal import JournalError
from nianqing.privacy_reconciliation import PendingIntentReconciler, ReconciliationError
from nianqing.service import ChatService
from nianqing.storage import Storage

OWNER, PRIVATE = "qq:reconciliation", "private:reconciliation"
SECRET = "合成隐私花茶七五九"


@pytest.fixture
async def role(tmp_path):
    service = ChatService(Settings(), Storage(tmp_path / "online.sqlite3"))
    await service.start()
    await service.respond(
        event_id="source",
        actor=OWNER,
        scope=PRIVATE,
        prompt="我喜欢喝" + SECRET,
        generate_contextual=AsyncMock(return_value="收到。"),
    )
    yield service
    await service.close()


def rows(role, table):
    with role.store._connect() as conn:
        return [dict(r) for r in conn.execute(f"SELECT * FROM {table}")]


def target(role):
    return next(r["id"] for r in rows(role, "memories") if r["key"] == "preference:饮品")


def intent(role):
    return next(r for r in reversed(role.store.privacy_journal.load()) if r["kind"] == "intent")


async def pending_committed(role, monkeypatch, *, revoked=False):
    from nianqing.privacy_journal import PrivacyJournal

    with monkeypatch.context() as patch:
        patch.setattr(
            PrivacyJournal, "complete", lambda *a: (_ for _ in ()).throw(JournalError("synthetic"))
        )
        operation = role.memory.revoke_source if revoked else role.memory.delete
        assert await operation(OWNER, PRIVATE, target(role))
    assert intent(role)["details"], "Modern complete receipts must obtain a real proof"
    return intent(role)["event_id"]


async def pending_rollback(role, monkeypatch):
    with monkeypatch.context() as patch:

        def fail(*args, **kwargs):
            raise RuntimeError("synthetic SQL interruption")

        patch.setattr(MemoryStore, "_purge", staticmethod(fail))
        with pytest.raises(RuntimeError, match="synthetic"):
            await role.memory.delete(OWNER, PRIVATE, target(role))
    assert intent(role)["details"], "Do not fake a proof after the failed transaction"
    return intent(role)["event_id"]


async def reconcile(role, identifier, checkpoint=None):
    return await role.store.reconcile_privacy(
        identifier, trusted_checkpoint=checkpoint or role.store.privacy_journal.checkpoint()
    )


def assert_erased(role, identifier):
    record = next(r for r in role.store.privacy_journal.load() if r["event_id"] == identifier)
    ids = {r["memory_id"] for r in record["targets"]}
    for table, column in (
        ("memories", "id"),
        ("memory_revisions", "memory_id"),
        ("memory_fts", "memory_id"),
        ("dialogue_memory_reads", "memory_id"),
    ):
        assert not ids & {row[column] for row in rows(role, table)}
    assert SECRET not in str(rows(role, "dialogue"))
    assert any(
        r["kind"] == "completed" and r["event_id"] == identifier
        for r in role.store.privacy_journal.load()
    )


@pytest.mark.parametrize("revoked", [False, True])
async def test_sql_committed_completion_failed_is_verified_without_reapplying(
    role, monkeypatch, revoked
):
    identifier = await pending_committed(role, monkeypatch, revoked=revoked)
    before = {
        t: rows(role, t)
        for t in ("memories", "memory_epochs", "social_events", "goals", "activities")
    }
    report = await reconcile(role, identifier)
    assert report["previous_state"] == "committed_pending_completion"
    assert_erased(role, identifier)
    assert {t: rows(role, t) for t in before} == before
    again = await reconcile(role, identifier)
    assert again["previous_state"] == "already_completed"
    assert {t: rows(role, t) for t in before} == before


async def test_registered_sql_rollback_replays_only_exact_known_private_state(role, monkeypatch):
    memory = target(role)
    before = rows(role, "memories")
    identifier = await pending_rollback(role, monkeypatch)
    assert rows(role, "memories") == before and target(role) == memory
    with pytest.raises(JournalError, match="reconciliation"):
        await role.store.initialize({})
    result = await reconcile(role, identifier)
    assert result["previous_state"] == "verified_uncommitted_replayed"
    assert_erased(role, identifier)


async def test_registered_before_sql_is_not_misreported_as_a_proven_failure(role):
    with role.store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        identifier = role.store.record_privacy(conn, [target(role)], OWNER, "privacy_deleted")
        conn.rollback()
    assert target(role)
    result = await reconcile(role, identifier)
    assert result["previous_state"] == "verified_uncommitted_replayed"
    assert_erased(role, identifier)


@pytest.mark.parametrize("phase", ["before_commit", "after_commit", "completion_commit"])
async def test_commit_interruptions_preserve_durable_effects_and_retry_without_duplication(
    role, monkeypatch, phase
):
    identifier = await pending_rollback(role, monkeypatch)
    original = role.store._connect
    opened = 0

    class Interrupted:
        def __init__(self, connection):
            self.connection = connection

        def __getattr__(self, name):
            return getattr(self.connection, name)

        def commit(self):
            if phase == "after_commit":
                self.connection.commit()
            raise sqlite3.OperationalError("synthetic commit interruption")

    def connect():
        nonlocal opened
        opened += 1
        connection = original()
        if opened == (2 if phase == "completion_commit" else 1):
            return Interrupted(connection)
        return connection

    before = rows(role, "memories")
    with monkeypatch.context() as patch:
        patch.setattr(role.store, "_connect", connect)
        with pytest.raises(ReconciliationError):
            await reconcile(role, identifier)
    assert rows(role, "memories") == (before if phase == "before_commit" else [])
    await reconcile(role, identifier)
    assert_erased(role, identifier)
    assert (
        len(
            [
                r
                for r in rows(role, "audit")
                if r["category"] == "privacy_applied" and r["event_id"] == identifier
            ]
        )
        == 1
    )


async def test_crash_between_phases_restarts_as_committed_not_replayed(role, monkeypatch):
    identifier = await pending_rollback(role, monkeypatch)
    with monkeypatch.context() as patch:
        patch.setattr(
            PendingIntentReconciler,
            "_finish",
            lambda *a: (_ for _ in ()).throw(RuntimeError("synthetic crash")),
        )
        with pytest.raises(RuntimeError, match="synthetic crash"):
            await reconcile(role, identifier)
    epoch = rows(role, "memory_epochs")
    restarted = Storage(role.store.path)
    result = await restarted.reconcile_privacy(
        identifier, trusted_checkpoint=restarted.privacy_journal.checkpoint()
    )
    assert result["previous_state"] == "committed_pending_completion"
    assert rows(role, "memory_epochs") == epoch
    assert_erased(role, identifier)


@pytest.mark.parametrize("published", [False, True])
async def test_completion_write_failure_keeps_intent_and_durable_sql_truth(
    role, monkeypatch, published
):
    from nianqing.privacy_journal import PrivacyJournal

    identifier = await pending_rollback(role, monkeypatch)
    original = PrivacyJournal.complete

    def fail(journal, event):
        if published:
            original(journal, event)
        raise JournalError("synthetic journal interruption")

    with monkeypatch.context() as patch:
        patch.setattr(PrivacyJournal, "complete", fail)
        with pytest.raises(ReconciliationError):
            await reconcile(role, identifier)
    assert rows(role, "memories") == []
    assert len([r for r in role.store.privacy_journal.load() if r["kind"] == "completed"]) == int(
        published
    )
    epoch = rows(role, "memory_epochs")
    await reconcile(role, identifier)
    assert rows(role, "memory_epochs") == epoch
    assert_erased(role, identifier)


async def test_concurrent_reconciliation_replays_once_and_rejects_stale_checkpoint(
    role, monkeypatch
):
    identifier = await pending_rollback(role, monkeypatch)
    checkpoint = role.store.privacy_journal.checkpoint()
    calls = []
    original = MemoryStore._purge

    def count(conn, ids):
        calls.append(tuple(ids))
        return original(conn, ids)

    with monkeypatch.context() as patch:
        patch.setattr(MemoryStore, "_purge", staticmethod(count))
        results = await asyncio.gather(
            *(reconcile(role, identifier, checkpoint) for _ in range(8)), return_exceptions=True
        )
    assert any(isinstance(r, dict) for r in results)
    assert all(isinstance(r, (dict, ReconciliationError)) for r in results)
    assert len(calls) == 1
    assert_erased(role, identifier)
    assert len([r for r in role.store.privacy_journal.load() if r["kind"] == "completed"]) == 1


def _process_reconcile(arguments):
    path, identifier, checkpoint = arguments
    try:
        return PendingIntentReconciler(Storage(Path(path)))._reconcile(identifier, checkpoint)[
            "status"
        ]
    except ReconciliationError:
        return "refused"


async def test_participating_processes_share_sqlite_writer_serialization(role, monkeypatch):
    import multiprocessing

    identifier = await pending_rollback(role, monkeypatch)
    args = (str(role.store.path), identifier, role.store.privacy_journal.checkpoint())
    with multiprocessing.get_context("spawn").Pool(2) as pool:
        results = await asyncio.to_thread(pool.map, _process_reconcile, [args, args])
    assert "verified" in results and set(results) <= {"verified", "refused"}
    assert_erased(role, identifier)
    assert len([r for r in rows(role, "audit") if r["category"] == "privacy_applied"]) == 1


@pytest.mark.parametrize("mode", ["missing", "truncated", "reordered"])
async def test_invalid_journal_is_not_recreated_or_reordered(role, monkeypatch, mode):
    identifier = await pending_rollback(role, monkeypatch)
    checkpoint = role.store.privacy_journal.checkpoint()
    path = role.store.privacy_journal_path
    if mode == "missing":
        path.unlink()
    elif mode == "truncated":
        path.write_bytes(path.read_bytes()[:-5])
    else:
        data = json.loads(path.read_text())
        data["records"][0]["sequence"] = 99
        path.write_text(json.dumps(data))
    before = rows(role, "memories")
    journal = path.read_bytes() if path.exists() else None
    with pytest.raises(ReconciliationError):
        await reconcile(role, identifier, checkpoint)
    assert rows(role, "memories") == before
    assert (path.read_bytes() if path.exists() else None) == journal


@pytest.mark.parametrize(
    "mutation", ["content", "revision", "actor", "scope", "source_status", "epoch", "audit"]
)
async def test_changed_preconditions_refuse_instead_of_guessing_previous_transaction(
    role, monkeypatch, mutation
):
    identifier = await pending_rollback(role, monkeypatch)
    mid = target(role)
    with role.store._connect() as conn:
        if mutation == "content":
            conn.execute(
                "UPDATE memories SET content='changed without a version' WHERE id=?", (mid,)
            )
        elif mutation == "revision":
            conn.execute(
                "UPDATE memory_v2_meta SET current_revision_id=NULL,capture_state='untracked' WHERE memory_id=?",
                (mid,),
            )
        elif mutation in {"actor", "scope", "source_status"}:
            column, value = {
                "actor": ("actor", "qq:other"),
                "scope": ("scope", "group:other"),
                "source_status": ("status", "failed"),
            }[mutation]
            conn.execute(f"UPDATE events SET {column}=? WHERE id='source'", (value,))
        elif mutation == "epoch":
            MemoryStore._invalidate(conn, OWNER)
        else:
            conn.execute(
                "INSERT INTO audit(at,category,outcome) VALUES('synthetic','unverified_writer','changed')"
            )
    before = rows(role, "memories")
    journal = role.store.privacy_journal_path.read_bytes()
    with pytest.raises(ReconciliationError):
        await reconcile(role, identifier)
    assert rows(role, "memories") == before
    assert role.store.privacy_journal_path.read_bytes() == journal


@pytest.mark.parametrize("mutation", ["action", "bound", "duplicate", "fts", "reply"])
async def test_applied_marker_does_not_override_residuals_or_wrong_binding(
    role, monkeypatch, mutation
):
    identifier = await pending_committed(role, monkeypatch)
    with role.store._connect() as conn:
        if mutation == "action":
            conn.execute(
                "UPDATE audit SET outcome='memory_updated' WHERE category='privacy_applied'"
            )
        elif mutation == "bound":
            conn.execute("UPDATE audit SET outcome='{}' WHERE category='privacy_online_bound_v1'")
        elif mutation == "duplicate":
            conn.execute(
                "INSERT INTO audit(at,category,event_id,outcome) SELECT at,category,event_id,outcome FROM audit WHERE category='privacy_applied'"
            )
        elif mutation == "fts":
            mid = intent(role)["targets"][0]["memory_id"]
            conn.execute("INSERT INTO memory_fts VALUES(?,?)", (mid, SECRET))
        else:
            conn.execute(
                "INSERT INTO dialogue VALUES('source',?,?,?,?,?)",
                (OWNER, PRIVATE, SECRET, SECRET, "synthetic"),
            )
    before, journal = rows(role, "memories"), role.store.privacy_journal_path.read_bytes()
    with pytest.raises(ReconciliationError):
        await reconcile(role, identifier)
    assert rows(role, "memories") == before
    assert role.store.privacy_journal_path.read_bytes() == journal
    with pytest.raises(JournalError):
        await role.store.initialize({})


@pytest.mark.parametrize("action", ["privacy_deleted", "memory_updated", "sharing_revoked"])
async def test_legacy_or_unsupported_pending_is_never_force_completed(role, action):
    identifier = role.store.privacy_journal.intent(
        OWNER, [{"memory_id": target(role), "owner": OWNER}], action, schema=9
    )
    before, journal = rows(role, "memories"), role.store.privacy_journal_path.read_bytes()
    with pytest.raises(ReconciliationError, match="unverified"):
        await reconcile(role, identifier)
    assert rows(role, "memories") == before
    assert role.store.privacy_journal_path.read_bytes() == journal


async def test_restart_with_verified_commit_does_not_complete_without_trusted_request(
    role, monkeypatch
):
    identifier = await pending_committed(role, monkeypatch)
    journal = role.store.privacy_journal_path.read_bytes()
    restarted = Storage(role.store.path)
    run = await restarted.initialize({})
    assert restarted.privacy_journal_path.read_bytes() == journal
    await reconcile(role, identifier)
    await restarted.stop(run)
    assert_erased(role, identifier)


async def test_reconciliation_error_rolls_back_and_same_checkpoint_can_retry(role, monkeypatch):
    identifier = await pending_rollback(role, monkeypatch)
    checkpoint = role.store.privacy_journal.checkpoint()
    journal, before = role.store.privacy_journal_path.read_bytes(), rows(role, "memories")
    with monkeypatch.context() as patch:
        patch.setattr(
            MemoryStore,
            "_purge",
            staticmethod(
                lambda *a: (_ for _ in ()).throw(sqlite3.OperationalError("synthetic failure"))
            ),
        )
        with pytest.raises(ReconciliationError):
            await reconcile(role, identifier, checkpoint)
    assert (
        rows(role, "memories") == before and role.store.privacy_journal_path.read_bytes() == journal
    )
    await reconcile(role, identifier, checkpoint)
    assert_erased(role, identifier)


async def test_absent_or_quarantined_authority_is_not_opened_or_activated(
    role, monkeypatch, tmp_path
):
    identifier = await pending_committed(role, monkeypatch)
    missing = tmp_path / "not-created.sqlite3"
    with pytest.raises(ReconciliationError):
        await Storage(missing).reconcile_privacy(
            identifier, trusted_checkpoint=role.store.privacy_journal.checkpoint()
        )
    assert not missing.exists()
    marker = role.store.path.with_name(role.store.path.name + ".restore-quarantine")
    marker.write_text("synthetic quarantine")
    with pytest.raises(ReconciliationError):
        await reconcile(role, identifier)
    assert marker.read_text() == "synthetic quarantine"


async def test_checkpoint_changes_between_phases_leave_durable_sql_pending_not_completed(
    role, monkeypatch
):
    identifier = await pending_rollback(role, monkeypatch)
    original = PendingIntentReconciler._finish

    def changed(instance, event, checkpoint):
        instance.store.privacy_journal.backup("a" * 64, schema=9)
        return original(instance, event, checkpoint)

    with monkeypatch.context() as patch:
        patch.setattr(PendingIntentReconciler, "_finish", changed)
        with pytest.raises(ReconciliationError):
            await reconcile(role, identifier)
    assert rows(role, "memories") == []
    assert not any(r["kind"] == "completed" for r in role.store.privacy_journal.load())
    await reconcile(role, identifier)
    assert_erased(role, identifier)


async def test_known_summary_and_persona_are_erased_but_other_people_and_groups_are_preserved(
    role, monkeypatch
):
    from nianqing.goals import GoalDraft

    for identifier, owner, scope, text in (
        ("name", OWNER, PRIVATE, "我叫合成小林"),
        ("other-person", "qq:other", "private:other", "我喜欢喝蓝莓茶"),
        ("other-group", OWNER, "group:other", "我喜欢喝蓝莓茶"),
    ):
        await role.respond(
            event_id=identifier,
            actor=owner,
            scope=scope,
            prompt=text,
            generate_contextual=AsyncMock(return_value="收到。"),
        )
    mid = target(role)
    name = next(r["id"] for r in rows(role, "memories") if r["kind"] == "person")
    summary = await role.memory.summarize(OWNER, PRIVATE, [mid, name])
    assert await role.persona.change(
        "short_term", "focus", [SECRET], [summary], owner=OWNER, scope=PRIVATE
    )
    goal = await role.goals.create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="short_term",
            title=SECRET,
            reason=SECRET,
            criteria="合成验收",
            evidence_ids=[summary],
        ),
        "source",
    )
    unaffected = [r for r in rows(role, "memories") if r["scope"] != PRIVATE]
    identifier = await pending_rollback(role, monkeypatch)
    await reconcile(role, identifier)
    assert not {mid, summary} & {r["id"] for r in rows(role, "memories")}
    assert name in {r["id"] for r in rows(role, "memories")}
    assert all(r in rows(role, "memories") for r in unaffected)
    assert SECRET not in (await role.persona.get()).model_dump_json()
    assert goal.id not in {r["id"] for r in rows(role, "goals")}
    assert not [r for r in rows(role, "audit") if r["category"] == "persona_sources_v1"]


async def test_new_dependency_after_registration_requires_review_not_broader_deletion(
    role, monkeypatch
):
    await role.respond(
        event_id="independent",
        actor=OWNER,
        scope=PRIVATE,
        prompt="我叫合成小林",
        generate_contextual=AsyncMock(return_value="收到。"),
    )
    mid = target(role)
    independent = next(r["id"] for r in rows(role, "memories") if r["kind"] == "person")
    identifier = await pending_rollback(role, monkeypatch)
    with role.store._connect() as conn:
        conn.execute("INSERT INTO memory_links VALUES(?,?)", (mid, independent))
    before = rows(role, "memories")
    with pytest.raises(ReconciliationError):
        await reconcile(role, identifier)
    assert rows(role, "memories") == before


async def test_unknown_history_is_not_filled_in_retroactively(role, monkeypatch):
    with role.store._connect() as conn:
        conn.execute(
            "UPDATE dialogue_read_receipts SET status='legacy_unknown',coverage='[]' WHERE event_id='source'"
        )
    with monkeypatch.context() as patch:
        patch.setattr(
            MemoryStore,
            "_purge",
            staticmethod(lambda *a: (_ for _ in ()).throw(RuntimeError("synthetic failure"))),
        )
        with pytest.raises(RuntimeError):
            await role.memory.delete(OWNER, PRIVATE, target(role))
    assert intent(role)["details"] == {}
    before = rows(role, "memories")
    with pytest.raises(ReconciliationError, match="unverified"):
        await reconcile(role, intent(role)["event_id"])
    assert rows(role, "memories") == before
    assert rows(role, "dialogue_read_receipts")[0]["status"] == "legacy_unknown"


async def test_later_independent_deletion_can_be_verified_after_earlier_privacy_tombstones(
    role, monkeypatch
):
    assert await role.memory.delete(OWNER, PRIVATE, target(role))
    await role.respond(
        event_id="new-source",
        actor=OWNER,
        scope=PRIVATE,
        prompt="我喜欢喝" + SECRET,
        generate_contextual=AsyncMock(return_value="收到。"),
    )
    identifier = await pending_rollback(role, monkeypatch)
    await reconcile(role, identifier)
    assert_erased(role, identifier)


async def test_quarantine_replay_is_not_accepted_as_online_completion_even_if_marker_removed(
    role, monkeypatch, tmp_path
):
    from nianqing.recovery import RecoveryManager

    manager = RecoveryManager(role.store)
    backup = tmp_path / "backup.sqlite3"
    await manager.backup(backup)
    identifier = await pending_committed(role, monkeypatch)
    checkpoint = role.store.privacy_journal.checkpoint()
    destination = tmp_path / "quarantined.sqlite3"
    prepared = await manager.prepare_restore(backup, destination, trusted_checkpoint=checkpoint)
    isolated = Storage(destination, privacy_journal_path=role.store.privacy_journal_path)
    assert prepared["quarantined"] is True
    before = role.store.privacy_journal_path.read_bytes()
    with pytest.raises(ReconciliationError):
        await isolated.reconcile_privacy(identifier, trusted_checkpoint=checkpoint)
    destination.with_name(destination.name + ".restore-quarantine").unlink()
    with pytest.raises(ReconciliationError, match="quarantine"):
        await isolated.reconcile_privacy(identifier, trusted_checkpoint=checkpoint)
    assert role.store.privacy_journal_path.read_bytes() == before


@pytest.mark.parametrize("mode", ["missing", "malformed", "stale"])
async def test_invalid_trusted_checkpoint_cannot_authorize_reconciliation(role, monkeypatch, mode):
    identifier = await pending_rollback(role, monkeypatch)
    checkpoint = role.store.privacy_journal.checkpoint()
    if mode == "missing":
        checkpoint = None
    elif mode == "malformed":
        checkpoint = {"ledger_id": checkpoint["ledger_id"], "head": "bad", "sequence": 1}
    else:
        role.store.privacy_journal.backup("a" * 64, schema=9)
    before = rows(role, "memories")
    with pytest.raises(ReconciliationError):
        await role.store.reconcile_privacy(identifier, trusted_checkpoint=checkpoint)
    assert rows(role, "memories") == before


async def test_unverified_legacy_applied_marker_cannot_resume_at_startup(role):
    identifier = role.store.privacy_journal.intent(
        OWNER, [{"memory_id": target(role), "owner": OWNER}], "privacy_deleted", schema=9
    )
    with role.store._connect() as conn:
        conn.execute(
            "INSERT INTO audit(at,category,event_id,outcome) VALUES('synthetic','privacy_applied',?,'privacy_deleted')",
            (identifier,),
        )
    with pytest.raises(JournalError, match="trusted_review"):
        await role.store.initialize({})


async def test_proof_contains_no_private_body_and_failures_log_only_fixed_categories(
    role, monkeypatch, caplog
):
    identifier = await pending_rollback(role, monkeypatch)
    document = role.store.privacy_journal_path.read_text()
    assert SECRET not in document and str(role.store.path) not in document
    with role.store._connect() as conn:
        conn.execute("UPDATE events SET status='failed' WHERE id='source'")
    with caplog.at_level("WARNING", logger="nianqing.privacy_reconciliation"):
        with pytest.raises(ReconciliationError):
            await reconcile(role, identifier)
    assert "privacy_reconciliation_refused" in caplog.text
    assert SECRET not in caplog.text and OWNER not in caplog.text


async def test_unmarked_snapshot_is_not_the_online_authority(role, monkeypatch, tmp_path):
    identifier = await pending_rollback(role, monkeypatch)
    snapshot = tmp_path / "unmarked-copy.sqlite3"
    role.store._backup(snapshot)
    copy = Storage(snapshot, privacy_journal_path=role.store.privacy_journal_path)
    checkpoint = role.store.privacy_journal.checkpoint()
    journal = role.store.privacy_journal_path.read_bytes()
    with pytest.raises(ReconciliationError):
        await copy.reconcile_privacy(identifier, trusted_checkpoint=checkpoint)
    assert target(role)
    assert role.store.privacy_journal_path.read_bytes() == journal


async def test_known_failure_logging_and_restart_do_not_fabricate_or_invalidate_source_versions(
    role, monkeypatch
):
    assert await role.store.claim("deletion-request", PRIVATE, OWNER, role.run_id)
    identifier = await pending_rollback(role, monkeypatch)
    await role.store.finish("deletion-request", "model_failed", "synthetic_error")
    await role.store.stop(role.run_id)
    result = await Storage(role.store.path).reconcile_privacy(
        identifier, trusted_checkpoint=role.store.privacy_journal.checkpoint()
    )
    assert result["previous_state"] == "verified_uncommitted_replayed"
    assert result["uncommitted_cause"] == "not_started_or_rolled_back"
    assert_erased(role, identifier)
