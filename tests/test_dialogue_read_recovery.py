"""Schema-9 compatibility preserves existing fail-closed, quarantined recovery."""

import copy
import hashlib
import json
import sqlite3

import pytest
from test_dialogue_read_migration import schema8 as schema8
from test_memory_versions import OWNER, PRIVATE, Repository

from nianqing.memory import MemoryStore
from nianqing.privacy_journal import JournalError, PrivacyJournal
from nianqing.privacy_registry import ensure
from nianqing.recovery import RecoveryError, RecoveryManager
from nianqing.storage import Storage


def records(path, table):
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]


def checkpoint(store):
    # A synthetic externally retained latest checkpoint, not freshness inferred
    # from a possibly rolled-back copy of the SSD or its journal.
    return copy.deepcopy(store.privacy_journal.checkpoint())


def replace_manifest_registration(store, path, schema):
    manifest_path = path.with_name(path.name + ".manifest.json")
    manifest = json.loads(manifest_path.read_text())
    record = store.privacy_journal.backup(
        hashlib.sha256(path.read_bytes()).hexdigest(), schema=schema
    )
    manifest.update(
        backup_id=record["event_id"],
        created_at=record["at"],
        schema=record["schema"],
        **record["details"],
    )
    manifest_path.write_text(json.dumps(manifest))


def test_one_journal_chain_keeps_old8_and_new9_operation_metadata(tmp_path):
    journal = PrivacyJournal(tmp_path / "revocations.json")
    journal.create()
    target = [{"memory_id": "synthetic-stable-id", "owner": OWNER}]
    for schema in (8, 9):
        event_id = journal.intent(OWNER, target, "privacy_delete", schema=schema)
        journal.complete(event_id)
        backup = journal.backup(str(schema) * 64, schema=schema)
        journal.revoke_backup(backup["event_id"])
    result = journal.verify(journal.checkpoint())
    assert [r["schema"] for r in result] == [8, 8, 8, 8, 9, 9, 9, 9]
    assert [r["sequence"] for r in result] == list(range(1, 9))
    before = journal.path.read_bytes()
    journal.complete(result[4]["event_id"])
    journal.revoke_backup(result[6]["event_id"])
    assert journal.path.read_bytes() == before


@pytest.mark.parametrize("schema", [7, 10, 999, True])
def test_unknown_or_ambiguous_journal_schemas_are_rejected_without_append(tmp_path, schema):
    journal = PrivacyJournal(tmp_path / "revocations.json")
    journal.create()
    before = journal.path.read_bytes()
    with pytest.raises(JournalError):
        journal.intent(
            OWNER, [{"memory_id": "synthetic-id", "owner": OWNER}], "privacy_delete", schema=schema
        )
    assert journal.path.read_bytes() == before


async def test_current_privacy_intent_and_completion_record_actual_schema9(tmp_path):
    repository = Repository(tmp_path / "live.sqlite3")
    memory_id = await repository.put("source", "我喜欢琥珀花茶")
    assert await repository.memory.delete(OWNER, PRIVATE, memory_id)
    entries = repository.store.privacy_journal.load()
    assert [r["kind"] for r in entries] == ["intent", "completed"]
    assert all(r["schema"] == 9 for r in entries)
    assert all(r["targets"] == [{"memory_id": memory_id, "owner": OWNER}] for r in entries)
    assert "琥珀花茶" not in json.dumps(entries, ensure_ascii=False)


async def test_schema9_backup_and_preflight_still_return_only_quarantined_copy(tmp_path):
    repository = Repository(tmp_path / "live.sqlite3")
    memory_id = await repository.put("source", "我喜欢琥珀花茶")
    manager = RecoveryManager(repository.store)
    source = tmp_path / "backup.sqlite3"
    manifest = await manager.backup(source)
    assert manifest["schema"] == 9
    assert repository.store.privacy_journal.load()[-1]["schema"] == 9
    before = {
        name: records(repository.store.path, name)
        for name in (
            "memories",
            "memory_revisions",
            "dialogue_read_receipts",
            "dialogue_memory_reads",
            "dialogue_history_reads",
        )
    }
    trusted = checkpoint(repository.store)
    destination = tmp_path / "isolated.sqlite3"
    prepared = await manager.prepare_restore(source, destination, trusted_checkpoint=trusted)
    checked = await manager.preflight_restore(prepared, trusted_checkpoint=trusted)
    assert prepared["quarantined"] is True
    assert checked["activation_enabled"] is False
    assert {r["id"] for r in records(destination, "memories")} == {memory_id}
    assert {name: records(repository.store.path, name) for name in before} == before
    assert records(destination, "dialogue_read_receipts") == before["dialogue_read_receipts"]
    with pytest.raises(RuntimeError, match="quarantined"):
        await Storage(destination).initialize({})


async def test_real_schema8_backup_remains_replayable_after_current_database_upgrades_to9(
    schema8, tmp_path
):
    store = Storage(schema8)
    with store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        ensure(conn, store.privacy_journal)
    manager = RecoveryManager(store)
    source = tmp_path / "old8-backup.sqlite3"
    manifest = await manager.backup(source)
    assert manifest["schema"] == 8
    await store.initialize({})
    assert await MemoryStore(store).delete(
        "qq:old-ledger-person", "private:old-ledger", "old-private-memory"
    )
    entries = store.privacy_journal.load()
    assert [r["schema"] for r in entries] == [8, 9, 9]
    destination = tmp_path / "old8-isolated.sqlite3"
    trusted = checkpoint(store)
    prepared = await manager.prepare_restore(source, destination, trusted_checkpoint=trusted)
    checked = await manager.preflight_restore(prepared, trusted_checkpoint=trusted)
    assert prepared["quarantined"] is True and prepared["removed_memories"] == 1
    assert checked["activation_enabled"] is False
    assert "old-private-memory" not in {r["id"] for r in records(destination, "memories")}
    assert "old-private-memory" not in {
        r["memory_id"] for r in records(destination, "memory_revisions")
    }
    with sqlite3.connect(destination) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 8
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


async def test_backup_record_cannot_relabel_actual_schema8_as9(schema8, tmp_path):
    store = Storage(schema8)
    with store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        ensure(conn, store.privacy_journal)
    manager = RecoveryManager(store)
    source = tmp_path / "old8-backup.sqlite3"
    await manager.backup(source)
    replace_manifest_registration(store, source, schema=9)
    with pytest.raises(RecoveryError, match="backup_schema_metadata_mismatch"):
        await manager.prepare_restore(
            source, tmp_path / "rejected.sqlite3", trusted_checkpoint=checkpoint(store)
        )
    assert not (tmp_path / "rejected.sqlite3").exists()


@pytest.mark.parametrize(
    "table", ["dialogue_memory_reads", "dialogue_history_reads", "dialogue_read_receipts"]
)
async def test_schema9_backup_with_missing_read_ledger_is_rejected_even_with_matching_digest(
    tmp_path,
    table,
):
    repository = Repository(tmp_path / "live.sqlite3")
    await repository.put("source", "我喜欢琥珀花茶")
    manager = RecoveryManager(repository.store)
    source = tmp_path / "backup.sqlite3"
    await manager.backup(source)
    with sqlite3.connect(source) as conn:
        conn.execute(f"DROP TABLE {table}")
    replace_manifest_registration(repository.store, source, schema=9)
    with pytest.raises(RecoveryError):
        await manager.prepare_restore(
            source, tmp_path / "rejected.sqlite3", trusted_checkpoint=checkpoint(repository.store)
        )
    assert not (tmp_path / "rejected.sqlite3").exists()
