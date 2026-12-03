"""Native synthetic persistence contracts; no model, recovery or hardware certification.

The CI matrix runs these cases on actual Windows and Linux. Explicit helper
patches below test policy decisions only and are not Windows filesystem evidence.
"""

import asyncio
import errno
import json
import os
import sqlite3
import stat
import subprocess
import sys
from contextlib import closing
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from nianqing import persistence
from nianqing.memory import MemoryDraft, MemoryStore
from nianqing.persistence import JournalPersistence, PersistenceUnavailable
from nianqing.privacy_journal import JournalError, PrivacyJournal
from nianqing.storage import Storage

ROOT = Path(__file__).resolve().parents[1]
OWNER = "qq:native-persistence-synthetic"
SCOPE = "private:native-persistence-synthetic"
TEXT = "我喜欢合成测试中的雪松茶。"


@pytest.fixture
def store(tmp_path):
    directory = tmp_path / "合成 数据 🧪"
    directory.mkdir()
    return Storage.for_synthetic_test(directory / "角色.sqlite3")


def initialized_journal(store):
    journal = store.privacy_journal
    journal.create()
    return journal


def no_temporary_files(journal):
    assert not list(journal.path.parent.glob("*.tmp"))


def child_environment():
    # Preserve Windows interpreter requirements without inheriting credentials.
    allowed = {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "TMPDIR"}
    env = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    env.update(PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    if os.name != "nt":
        env["LD_LIBRARY_PATH"] = str(Path(sys.base_prefix) / "lib")
    return env


async def put(store, memory, run, identifier, text, key):
    assert await store.claim(identifier, SCOPE, OWNER, run)
    await store.finish(identifier, "generated", "synthetic_native_persistence")
    epoch = (await memory.prepare(OWNER, SCOPE, text)).epoch
    assert await memory.commit_turn(
        OWNER,
        SCOPE,
        identifier,
        text,
        "合成回复",
        [MemoryDraft(kind="fact", key=key, content=text, evidence=text)],
        epoch,
        turns=0,
    )
    return next(row["id"] for row in await memory.list(OWNER, SCOPE) if row["key"] == key)


async def test_native_database_journal_writes_survive_reopen_and_readonly_process(store):
    run = await store.initialize({"synthetic_only": True})
    memory = MemoryStore(store)
    memory_id = await put(store, memory, run, "keep", TEXT, "preference:合成茶")
    deleted = await put(
        store, memory, run, "delete", "我喜欢合成测试中的旧饮料。", "preference:合成旧饮料"
    )
    assert await memory.delete(OWNER, SCOPE, deleted)
    checkpoint = store.privacy_journal.checkpoint()
    records = store.privacy_journal.verify(checkpoint)
    assert [row["kind"] for row in records] == ["intent", "completed"]
    assert all(row["schema"] == 9 for row in records)
    assert TEXT not in store.privacy_journal.path.read_text(encoding="utf-8")

    reopened = Storage(store.path, persistence=store.persistence)
    assert reopened.persistence is store.persistence
    await reopened.initialize({"synthetic_only": True})
    rows = await MemoryStore(reopened).list(OWNER, SCOPE)
    assert [(row["id"], row["content"]) for row in rows] == [(memory_id, TEXT)]
    assert reopened.privacy_journal.verify(checkpoint) == records
    with closing(sqlite3.connect(store.path)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 9
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert connection.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []

    script = """
import json, sqlite3, sys
from contextlib import closing
from pathlib import Path
def deny(event, args):
    if event in {'socket.connect', 'socket.connect_ex', 'socket.getaddrinfo'}:
        raise AssertionError('Native persistence test cannot use a network')
sys.addaudithook(deny)
from nianqing.privacy_journal import PrivacyJournal
database = Path(sys.argv[1])
checkpoint = json.loads(sys.argv[2])
journal = PrivacyJournal(database.with_name(database.name + '.privacy.json'))
with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as conn:
    assert conn.execute('PRAGMA user_version').fetchone()[0] == 9
    assert conn.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
    assert conn.execute('PRAGMA foreign_key_check').fetchall() == []
    rows = conn.execute('SELECT id,content FROM memories').fetchall()
print(json.dumps({'memories': rows, 'records': journal.verify(checkpoint),
                  'checkpoint': journal.checkpoint()}, ensure_ascii=False))
"""
    child = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "-c", script, str(store.path), json.dumps(checkpoint)],
        cwd=store.path.parent,
        env=child_environment(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert child.returncode == 0, child.stderr
    result = json.loads(child.stdout)
    assert result == {
        "memories": [[memory_id, TEXT]],
        "records": records,
        "checkpoint": checkpoint,
    }
    report = store.persistence_report()
    assert report["profile"] == "synthetic-windows-file-sync-v1"
    assert report["synthetic_only"] is True
    assert report["hardware_power_loss_verified"] is report["windows_acl_verified"] is False
    observed = report["observed_operations"]
    assert observed["no_replace_publish"] == {"attempted": 1, "succeeded": 1}
    assert observed["atomic_replace"] == {"attempted": 2, "succeeded": 2}
    assert observed["file_fsync"] == {"attempted": 3, "succeeded": 3}


def test_synthetic_policy_is_immutable_and_bound_to_one_fresh_dataset(store, tmp_path):
    policy = store.persistence
    with pytest.raises(FrozenInstanceError):
        policy._database_path = tmp_path / "different.sqlite3"
    with pytest.raises(JournalError, match="^synthetic_persistence_scope_mismatch$"):
        Storage(store.path.with_name("different.sqlite3"), persistence=policy)
    with pytest.raises(JournalError, match="^synthetic_persistence_scope_mismatch$"):
        Storage(store.path, privacy_journal_path=tmp_path / "other.json", persistence=policy)
    with pytest.raises(JournalError, match="^synthetic_persistence_scope_mismatch$"):
        PrivacyJournal(tmp_path / "other.json", persistence=policy)
    nonempty = tmp_path / "nonempty"
    nonempty.mkdir()
    (nonempty / "existing.txt").write_text("synthetic existing material", encoding="utf-8")
    with pytest.raises(JournalError, match="^synthetic_persistence_scope_invalid$"):
        JournalPersistence.for_synthetic_database(nonempty / "new.sqlite3")
    with pytest.raises(JournalError, match="^synthetic_persistence_scope_invalid$"):
        JournalPersistence.for_synthetic_database(tmp_path / "absent" / "new.sqlite3")


def test_strict_windows_policy_refuses_before_output_and_keeps_default_strict(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(persistence, "_is_windows", lambda: True)
    path = tmp_path / "never-created" / "role.sqlite3"
    strict = Storage(path)
    assert strict.persistence_report()["profile"] == "production-strict-v1"
    for operation in (
        lambda: strict._initialize({}),
        strict._connect,
        strict.privacy_journal.create,
    ):
        with pytest.raises(PersistenceUnavailable, match="^directory_durability_unavailable$"):
            operation()
        assert not path.parent.exists()
    assert all(
        counts == {"attempted": 0, "succeeded": 0}
        for counts in strict.persistence_report()["observed_operations"].values()
    )


def test_strict_windows_readonly_journal_diagnostics_do_not_grant_writes(store, monkeypatch):
    journal = initialized_journal(store)
    checkpoint, before = journal.checkpoint(), journal.path.read_bytes()
    monkeypatch.setattr(persistence, "_is_windows", lambda: True)
    strict = PrivacyJournal(journal.path)
    assert strict.load() == []
    assert strict.verify(checkpoint) == []
    assert strict.checkpoint() == checkpoint
    with pytest.raises(PersistenceUnavailable, match="^directory_durability_unavailable$"):
        strict.backup("b" * 64, schema=9)
    assert journal.path.read_bytes() == before


def test_native_publication_fsync_order_and_capability_evidence(store, monkeypatch):
    events = []
    original_fsync, original_link = os.fsync, os.link
    original_rename, original_replace = os.rename, os.replace

    def fsync(descriptor):
        events.append(
            "directory_sync" if stat.S_ISDIR(os.fstat(descriptor).st_mode) else "file_fsync"
        )
        return original_fsync(descriptor)

    def link(*args, **kwargs):
        events.append("link")
        return original_link(*args, **kwargs)

    def rename(*args, **kwargs):
        events.append("rename")
        return original_rename(*args, **kwargs)

    def replace(*args, **kwargs):
        events.append("replace")
        return original_replace(*args, **kwargs)

    monkeypatch.setattr(os, "fsync", fsync)
    monkeypatch.setattr(os, "link", link)
    monkeypatch.setattr(os, "rename", rename)
    monkeypatch.setattr(os, "replace", replace)
    journal = initialized_journal(store)
    journal.backup("b" * 64, schema=9)
    report = store.persistence_report()
    if os.name == "nt":
        assert events == ["file_fsync", "rename", "file_fsync", "replace"]
        assert report["platform"] == "windows"
        assert report["directory_durability"] == "unavailable"
        assert report["observed_operations"]["directory_sync"] == {"attempted": 0, "succeeded": 0}
    else:
        assert events == [
            "file_fsync",
            "link",
            "directory_sync",
            "file_fsync",
            "replace",
            "directory_sync",
        ]
        assert report["platform"] == "posix"
        assert report["directory_durability"] == "required"
        assert report["observed_operations"]["directory_sync"] == {"attempted": 2, "succeeded": 2}
    assert report["capabilities"] == {
        "file_fsync": True,
        "exclusive_create": True,
        "no_replace_publish": True,
        "atomic_replace": True,
        "directory_sync": os.name != "nt",
    }
    assert report["capability_basis"] == "declared_native_primitives_not_filesystem_certification"
    before = journal.path.read_bytes()
    with pytest.raises(JournalError, match="already exists"):
        journal.create()
    assert journal.path.read_bytes() == before
    no_temporary_files(journal)


def test_native_initial_publication_never_overwrites_a_competing_destination(store, monkeypatch):
    journal = store.privacy_journal
    operation = "rename" if os.name == "nt" else "link"
    native_publish = getattr(os, operation)
    competing_bytes = b"synthetic competing initializer: preserve these bytes"

    def competing_publish(source, destination, *args, **kwargs):
        Path(destination).write_bytes(competing_bytes)
        return native_publish(source, destination, *args, **kwargs)

    monkeypatch.setattr(os, operation, competing_publish)
    with pytest.raises(JournalError, match="^Privacy journal write failed$"):
        journal.create()
    assert journal.path.read_bytes() == competing_bytes
    observed = store.persistence_report()["observed_operations"]
    assert observed["file_fsync"] == {"attempted": 1, "succeeded": 1}
    assert observed["no_replace_publish"] == {"attempted": 1, "succeeded": 0}
    no_temporary_files(journal)


def test_initial_publication_failure_leaves_no_published_or_temporary_file(store, monkeypatch):
    journal = store.privacy_journal

    def fail_publish(*args, **kwargs):
        raise OSError(errno.EIO, "synthetic publication interruption")

    monkeypatch.setattr(os, "rename" if os.name == "nt" else "link", fail_publish)
    with pytest.raises(JournalError, match="^Privacy journal write failed$"):
        journal.create()
    assert not journal.path.exists()
    no_temporary_files(journal)


@pytest.mark.parametrize("stage", ["exclusive_create", "file_fsync", "atomic_replace"])
@pytest.mark.parametrize("failure", [errno.EACCES, errno.EIO, errno.ENOSPC])
def test_failed_update_preserves_previous_complete_journal_and_checkpoint(
    store, monkeypatch, stage, failure
):
    journal = initialized_journal(store)
    before, checkpoint = journal.path.read_bytes(), journal.checkpoint()
    original_open = os.open
    previous_counts = store.persistence_report()["observed_operations"][stage]

    def fail(*args, **kwargs):
        raise OSError(failure, "synthetic interruption", "private-sensitive-path-must-not-leak")

    def open_file(path, flags, *args, **kwargs):
        if flags & os.O_EXCL:
            fail()
        return original_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(
        os,
        {"exclusive_create": "open", "file_fsync": "fsync", "atomic_replace": "replace"}[stage],
        open_file if stage == "exclusive_create" else fail,
    )
    with pytest.raises(JournalError, match="^Privacy journal write failed$") as error:
        journal.backup("b" * 64, schema=9)
    assert "private-sensitive" not in str(error.value)
    assert journal.path.read_bytes() == before
    assert journal.verify(checkpoint) == []
    counts = store.persistence_report()["observed_operations"][stage]
    assert counts == {
        "attempted": previous_counts["attempted"] + 1,
        "succeeded": previous_counts["succeeded"],
    }
    no_temporary_files(journal)


def test_simulated_windows_limit_does_not_swallow_a_file_flush_failure(store, monkeypatch):
    journal = initialized_journal(store)
    before, checkpoint = journal.path.read_bytes(), journal.checkpoint()
    directory_counts = store.persistence_report()["observed_operations"]["directory_sync"]
    monkeypatch.setattr(persistence, "_is_windows", lambda: True)

    def failed_flush(descriptor):
        raise OSError(errno.EIO, "synthetic file flush interruption")

    monkeypatch.setattr(os, "fsync", failed_flush)
    with pytest.raises(JournalError, match="^Privacy journal write failed$"):
        journal.backup("b" * 64, schema=9)
    assert journal.path.read_bytes() == before
    assert journal.verify(checkpoint) == []
    report = store.persistence_report()
    assert report["capabilities"]["directory_sync"] is False
    assert report["observed_operations"]["directory_sync"] == directory_counts


@pytest.mark.parametrize("stage", ["directory_open", "directory_fsync"])
@pytest.mark.parametrize("failure", [errno.EACCES, errno.EIO, errno.EINVAL])
def test_simulated_posix_directory_failure_never_reports_durable_success(
    store, monkeypatch, stage, failure
):
    """Fake directory descriptors make the refusal contract portable to Windows."""
    journal = initialized_journal(store)
    checkpoint = journal.checkpoint()
    prior_counts = store.persistence_report()["observed_operations"]["directory_sync"]
    original_open, original_fsync, original_close = os.open, os.fsync, os.close
    directory_descriptor = 91827364
    closed = []

    def fail():
        raise OSError(failure, "synthetic directory barrier interruption")

    def open_file(path, flags, *args, **kwargs):
        if Path(path) == journal.path.parent:
            if stage == "directory_open":
                fail()
            return directory_descriptor
        return original_open(path, flags, *args, **kwargs)

    def fsync(descriptor):
        if descriptor == directory_descriptor:
            fail()
        return original_fsync(descriptor)

    def close(descriptor):
        if descriptor == directory_descriptor:
            closed.append(descriptor)
            return None
        return original_close(descriptor)

    monkeypatch.setattr(persistence, "_is_windows", lambda: False)
    monkeypatch.setattr(os, "open", open_file)
    monkeypatch.setattr(os, "fsync", fsync)
    monkeypatch.setattr(os, "close", close)
    with pytest.raises(JournalError, match="^Privacy journal write failed$"):
        journal.backup("b" * 64, schema=9)
    # Replacement completed; the barrier failure must still be reported. The
    # newly published file is whole, and an older checkpoint cannot verify it.
    assert len(journal.load()) == 1
    assert journal.checkpoint()["sequence"] == 1
    with pytest.raises(JournalError, match="latest"):
        journal.verify(checkpoint)
    assert closed == ([directory_descriptor] if stage == "directory_fsync" else [])
    assert store.persistence_report()["observed_operations"]["directory_sync"] == {
        "attempted": prior_counts["attempted"] + 1,
        "succeeded": prior_counts["succeeded"],
    }
    no_temporary_files(journal)
