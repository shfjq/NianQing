"""D2-A upgrade from a real synthetic schema 8, never version-number rollback."""

import importlib.util
import json
import sqlite3
import stat
from pathlib import Path

import pytest

from nianqing import dialogue_reads, memory_v2, memory_versions
from nianqing.config import Settings
from nianqing.memory import tokenize
from nianqing.storage import Storage

_spec = importlib.util.spec_from_file_location(
    "nianqing_d2_schema6", Path(__file__).parent / "fixtures" / "storage_schema6.py"
)
_legacy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_legacy)
OWNER, PRIVATE, GROUP = "qq:old-ledger-person", "private:old-ledger", "group:old-ledger"
READ_TABLES = {"dialogue_read_receipts", "dialogue_memory_reads", "dialogue_history_reads"}
PRESERVED_TABLES = (
    "persons",
    "memories",
    "memory_links",
    "memory_fts",
    "memory_revisions",
    "memory_v2_meta",
    "memory_revision_provenance",
    "memory_write_receipts",
    "memory_turn_receipts",
    "dialogue",
    "persona",
    "persona_history",
    "social_events",
    "relationship_consents",
    "goals",
    "goal_history",
)


def version(path):
    with sqlite3.connect(path) as conn:
        return conn.execute("PRAGMA user_version").fetchone()[0]


def names(path):
    with sqlite3.connect(path) as conn:
        return {row[0] for row in conn.execute("SELECT name FROM sqlite_master")}


def rows(path, table):
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]


def snapshot(path):
    return {table: rows(path, table) for table in PRESERVED_TABLES}


@pytest.fixture
async def schema8(tmp_path):
    path = tmp_path / "schema8.sqlite3"
    old = _legacy.Storage(path)
    run = await old.initialize(Settings().model_dump())
    for event_id, scope, prompt, response in (
        ("old-private", PRIVATE, "我喜欢喝茶", "旧的私人回复"),
        ("old-group", GROUP, "我喜欢蓝色", "旧的群聊回复"),
    ):
        await old.claim(event_id, scope, OWNER, run)
        await old.finish(event_id, "generated", "synthetic_fixture")
        with old._connect() as conn:
            at = conn.execute("SELECT created_at FROM events WHERE id=?", (event_id,)).fetchone()[0]
            conn.execute("INSERT OR IGNORE INTO persons VALUES(?,?)", (OWNER, at))
            conn.execute(
                "INSERT INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    event_id + "-memory",
                    OWNER,
                    scope,
                    scope,
                    "fact",
                    event_id,
                    prompt,
                    prompt,
                    event_id,
                    0.7,
                    "reported",
                    at,
                    at,
                    tokenize(prompt),
                ),
            )
            conn.execute(
                "INSERT INTO dialogue VALUES(?,?,?,?,?,?)",
                (event_id, OWNER, scope, prompt, response, at),
            )
    await old.stop(run)
    # Replay only the published append-only 7/8 migrations over the frozen 6
    # implementation. This builds an actual old schema; it is not a newer DB
    # with its version lowered, tables dropped or copied from current code.
    with old._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        memory_v2.install(conn)
        conn.execute("PRAGMA user_version=7")
        memory_versions.install(conn)
        conn.execute("PRAGMA user_version=8")
        memory_v2.integrity_check(conn, check_capture_scope=False)
        memory_versions.integrity_check(conn)
    assert version(path) == 8
    assert not READ_TABLES.intersection(names(path))
    return path


async def test_schema8_upgrade_keeps_ids_versions_scopes_and_all_original_content(schema8):
    before = snapshot(schema8)
    store = Storage(schema8)
    await store.initialize(Settings().model_dump())
    assert version(schema8) == 9 == Storage.SCHEMA_VERSION
    assert snapshot(schema8) == before
    assert READ_TABLES.issubset(names(schema8))
    with store._connect() as conn:
        Storage._check_database(conn)
        dialogue_reads.integrity_check(conn)


async def test_old_dialogue_only_gets_unknown_receipts_and_no_fabricated_dependencies(schema8):
    before = rows(schema8, "dialogue")
    await Storage(schema8).initialize(Settings().model_dump())
    receipts = {r["event_id"]: r for r in rows(schema8, "dialogue_read_receipts")}
    assert set(receipts) == {r["event_id"] for r in before}
    for old in before:
        receipt = receipts[old["event_id"]]
        assert receipt["owner"] == old["owner"] and receipt["scope"] == old["scope"]
        assert receipt["status"] == "legacy_unknown"
        assert receipt["at"] == old["at"]
        assert isinstance(json.loads(receipt["coverage"]), list)
        assert old["prompt"] not in receipt["coverage"]
        assert old["response"] not in receipt["coverage"]
    assert rows(schema8, "dialogue_memory_reads") == []
    assert rows(schema8, "dialogue_history_reads") == []


async def test_upgrade_backup_is_complete_schema8_and_can_be_opened_by_old_program(schema8):
    before = snapshot(schema8)
    store = Storage(schema8)
    await store.initialize(Settings().model_dump())
    backup = store.last_migration_backup
    assert backup is not None and backup.exists() and backup != schema8
    assert version(backup) == 8
    assert snapshot(backup) == before
    assert not READ_TABLES.intersection(names(backup))
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    old_program = Storage(backup)
    old_program.SCHEMA_VERSION = 8
    with old_program._connect() as conn:
        Storage._check_database(conn)


async def test_reinitialize_does_not_replace_unknown_receipts_or_create_more_backups(schema8):
    first = Storage(schema8)
    await first.initialize(Settings().model_dump())
    before = {table: rows(schema8, table) for table in READ_TABLES}
    second = Storage(schema8)
    await second.initialize(Settings().model_dump())
    assert second.last_migration_backup is None
    assert {table: rows(schema8, table) for table in READ_TABLES} == before


async def test_backup_failure_refuses_upgrade_before_touching_any_old_data(schema8, monkeypatch):
    before = snapshot(schema8)
    store = Storage(schema8)

    def fail(*args):
        raise OSError("synthetic_backup_failure")

    monkeypatch.setattr(store, "_backup", fail)
    with pytest.raises(OSError, match="synthetic_backup_failure"):
        await store.initialize(Settings().model_dump())
    assert version(schema8) == 8 and snapshot(schema8) == before
    assert not READ_TABLES.intersection(names(schema8))


@pytest.mark.parametrize("point", ["install", "postcheck"])
async def test_interrupted_upgrade_rolls_back_new_tables_and_preserves_real_backup(
    schema8, monkeypatch, point
):
    before = snapshot(schema8)
    store = Storage(schema8)
    original = getattr(dialogue_reads, "install" if point == "install" else "integrity_check")

    def fail(conn):
        original(conn)
        raise RuntimeError("synthetic_ledger_migration_failure")

    monkeypatch.setattr(
        dialogue_reads, "install" if point == "install" else "integrity_check", fail
    )
    with pytest.raises(RuntimeError, match="synthetic_ledger_migration_failure"):
        await store.initialize(Settings().model_dump())
    assert version(schema8) == 8 and snapshot(schema8) == before
    assert not READ_TABLES.intersection(names(schema8))
    assert store.last_migration_backup is not None
    assert version(store.last_migration_backup) == 8
    assert snapshot(store.last_migration_backup) == before


async def test_old_schema8_program_refuses_to_open_new_schema9(schema8):
    await Storage(schema8).initialize(Settings().model_dump())
    old_program = Storage(schema8)
    old_program.SCHEMA_VERSION = 8
    with pytest.raises(RuntimeError, match="newer"):
        old_program._connect()
    assert version(schema8) == 9


async def test_unknown_future_schema_refused_without_overwriting_data(schema8):
    before = snapshot(schema8)
    with sqlite3.connect(schema8) as conn:
        conn.execute("PRAGMA user_version=999")
    with pytest.raises(RuntimeError, match="newer"):
        await Storage(schema8).initialize(Settings().model_dump())
    assert version(schema8) == 999 and snapshot(schema8) == before
    assert not READ_TABLES.intersection(names(schema8))
