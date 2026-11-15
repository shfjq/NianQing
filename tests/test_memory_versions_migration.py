"""Schema-8 additive provenance migration from actual schema-7 structures."""

import importlib.util
import shutil
import sqlite3
from pathlib import Path

import pytest

from nianqing import memory_v2, memory_versions
from nianqing.storage import Storage

_fixture_path = Path(__file__).parent / "fixtures" / "storage_schema6.py"
_spec = importlib.util.spec_from_file_location("nianqing_test_versions_schema6", _fixture_path)
_legacy_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_legacy_module)
LegacyStorage = _legacy_module.Storage
OWNER, PRIVATE, GROUP = "qq:schema7", "private:schema7", "group:schema7"
CORE_TABLES = (
    "memories",
    "persons",
    "memory_links",
    "persona",
    "persona_history",
    "social_events",
    "relationship_consents",
    "goals",
    "goal_history",
    "qq_contacts",
    "qq_operations",
    "qq_inbound",
    "qq_requests",
    "memory_epochs",
)


def connect(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def rows(path, table):
    with connect(path) as conn:
        return [dict(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]


def names(path):
    with connect(path) as conn:
        return {row[0] for row in conn.execute("SELECT name FROM sqlite_master")}


def version(path):
    with connect(path) as conn:
        return conn.execute("PRAGMA user_version").fetchone()[0]


def core_snapshot(path):
    return {name: rows(path, name) for name in CORE_TABLES}


@pytest.fixture
def schema7(tmp_path):
    """Build schema 6 with frozen code, then apply the real published migration 7."""
    path = tmp_path / "schema7.sqlite3"
    old = LegacyStorage(path)
    run = old._initialize({})
    for identifier in ("reported", "inferred", "shared", "changed", "untracked"):
        old._claim(identifier, PRIVATE if identifier != "shared" else GROUP, OWNER, run)
        old._finish(identifier, "generated", "synthetic_fixture")
    stamp = "2026-10-01T08:30:00+00:00"
    with old._connect() as conn:
        conn.execute("INSERT INTO persons VALUES(?,?)", (OWNER, stamp))
        conn.execute("UPDATE events SET created_at=?,updated_at=?", (stamp, stamp))
        for identifier in ("reported", "inferred", "shared", "changed"):
            scope = "@shared" if identifier == "shared" else PRIVATE
            origin = GROUP if identifier == "shared" else PRIVATE
            epistemic = "inferred" if identifier == "inferred" else "reported"
            conn.execute(
                "INSERT INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    identifier,
                    OWNER,
                    scope,
                    origin,
                    "context" if identifier == "inferred" else "fact",
                    identifier,
                    f"原始内容:{identifier}",
                    f"原始证据:{identifier}",
                    identifier,
                    0.4 if identifier == "inferred" else 0.8,
                    epistemic,
                    stamp,
                    stamp,
                    identifier,
                ),
            )
        conn.execute(
            "INSERT INTO social_events(id,event_id,actor,scope,kind,emotion,intensity,importance,confidence,occurred_at,memory_id) "
            "VALUES('social','reported',?,?,'friendly','warmth',0.5,0.5,0.8,?,'reported')",
            (OWNER, PRIVATE, stamp),
        )
    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        memory_v2.install(conn)
        conn.execute("PRAGMA user_version=7")
        conn.execute(
            "INSERT INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "untracked",
                OWNER,
                PRIVATE,
                PRIVATE,
                "fact",
                "untracked",
                "未追踪当前内容",
                "未追踪证据",
                "untracked",
                0.6,
                "reported",
                stamp,
                stamp,
                "untracked",
            ),
        )
        conn.execute("UPDATE memories SET content='已变更的当前值' WHERE id='changed'")
    assert version(path) == 7
    assert "memory_revision_provenance" not in names(path)
    return path


async def test_schema7_to8_preserves_all_core_data_ids_acl_and_legacy_versions(schema7):
    before_core = core_snapshot(schema7)
    before_revisions = rows(schema7, "memory_revisions")
    before_meta = rows(schema7, "memory_v2_meta")
    store = Storage(schema7)
    await store.initialize({})
    assert version(schema7) == Storage.SCHEMA_VERSION
    assert core_snapshot(schema7) == before_core
    assert rows(schema7, "memory_revisions") == before_revisions
    assert rows(schema7, "memory_v2_meta") == before_meta
    provenance = {row["revision_id"]: row for row in rows(schema7, "memory_revision_provenance")}
    assert len(provenance) == len(before_revisions) == 4
    for revision in before_revisions:
        source = provenance[revision["id"]]
        expected = "ai_inference" if revision["epistemic"] == "inferred" else "unconfirmed"
        assert source["source_kind"] == expected
        assert source["write_kind"] == "legacy_capture"
        assert source["writer"] == "schema8_legacy_snapshot"
        assert all(
            revision[field] is None
            for field in (
                "event_time_start",
                "event_time_end",
                "asserted_at",
                "received_at",
                "recorded_at",
                "valid_from",
                "valid_to",
                "revised_at",
            )
        )
    with store._connect() as conn:
        memory_v2.integrity_check(conn)
        memory_versions.integrity_check(conn)


async def test_upgrade_backup_is_real_schema7_and_restore_copy_keeps_original_state(
    schema7, tmp_path
):
    before = core_snapshot(schema7)
    before_revisions = rows(schema7, "memory_revisions")
    store = Storage(schema7)
    await store.initialize({})
    backup = store.last_migration_backup
    assert backup is not None and backup.exists()
    assert version(backup) == 7
    assert "memory_revision_provenance" not in names(backup)
    assert core_snapshot(backup) == before
    assert rows(backup, "memory_revisions") == before_revisions
    restored = tmp_path / "restored" / "state.sqlite3"
    restored.parent.mkdir(mode=0o700)
    shutil.copy2(backup, restored)
    with connect(restored) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert version(restored) == 7 and core_snapshot(restored) == before
    assert rows(restored, "memory_revisions") == before_revisions
    assert "memory_revision_provenance" not in names(restored)
    # Forward-upgrading the restored copy must also be safe and repeatable.
    await Storage(restored).initialize({})
    assert version(restored) == Storage.SCHEMA_VERSION and core_snapshot(restored) == before


@pytest.mark.parametrize("failure", ["install", "postcheck"])
async def test_schema8_migration_failure_rolls_back_to_complete_schema7(
    schema7, monkeypatch, failure
):
    before = core_snapshot(schema7)
    before_revisions = rows(schema7, "memory_revisions")
    before_meta = rows(schema7, "memory_v2_meta")
    original = getattr(memory_versions, "install" if failure == "install" else "integrity_check")

    def fail(conn):
        original(conn)
        raise RuntimeError("synthetic-schema8-failure")

    monkeypatch.setattr(
        memory_versions, "install" if failure == "install" else "integrity_check", fail
    )
    store = Storage(schema7)
    with pytest.raises(RuntimeError, match="synthetic-schema8-failure"):
        await store.initialize({})
    assert version(schema7) == 7
    assert "memory_revision_provenance" not in names(schema7)
    assert core_snapshot(schema7) == before
    assert rows(schema7, "memory_revisions") == before_revisions
    assert rows(schema7, "memory_v2_meta") == before_meta
    assert store.last_migration_backup is not None
    assert version(store.last_migration_backup) == 7
    assert core_snapshot(store.last_migration_backup) == before


async def test_schema8_repeated_startup_does_not_duplicate_snapshots_or_provenance(schema7):
    store = Storage(schema7)
    await store.initialize({})
    before_revisions = rows(schema7, "memory_revisions")
    before_provenance = rows(schema7, "memory_revision_provenance")
    before_meta = rows(schema7, "memory_v2_meta")
    second = Storage(schema7)
    await second.initialize({})
    assert second.last_migration_backup is None
    assert rows(schema7, "memory_revisions") == before_revisions
    assert rows(schema7, "memory_revision_provenance") == before_provenance
    assert rows(schema7, "memory_v2_meta") == before_meta


async def test_raw_unversioned_update_keeps_schema7_invalidation_fence(schema7):
    store = Storage(schema7)
    await store.initialize({})
    with store._connect() as conn:
        previous = conn.execute(
            "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id='reported'"
        ).fetchone()[0]
        conn.execute("UPDATE memories SET content='旧式SQL写入新值' WHERE id='reported'")
    meta = next(row for row in rows(schema7, "memory_v2_meta") if row["memory_id"] == "reported")
    assert meta["current_revision_id"] is None and meta["capture_state"] == "legacy_changed"
    revision = next(row for row in rows(schema7, "memory_revisions") if row["id"] == previous)
    assert revision["status"] == "legacy_invalidated"
    # The safety fence remains explicit; startup must not pretend raw writes were captured.
    await Storage(schema7).initialize({})
    assert len(rows(schema7, "memory_revisions")) == 4
    assert (
        next(row for row in rows(schema7, "memories") if row["id"] == "reported")["content"]
        == "旧式SQL写入新值"
    )
