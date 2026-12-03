"""Linux durability barriers and synthetic unsupported-platform refusal.

These tests do not certify a Windows filesystem, SSD power loss, or activation.
"""

import errno
import json
import os
import sqlite3
import stat
from pathlib import Path

import pytest
from test_memory_versions import Repository
from test_safe_recovery import checkpoint

from nianqing import recovery
from nianqing.recovery import RecoveryError, RecoveryManager
from nianqing.storage import Storage


def live_state(repository):
    with repository.store._connect() as connection:
        rows = tuple(connection.iterdump())
        schema = connection.execute("PRAGMA user_version").fetchone()[0]
    return rows, schema, repository.store.privacy_journal_path.read_bytes()


def test_json_publication_flushes_file_and_directory_without_overwrite(tmp_path, monkeypatch):
    original = os.fsync
    flushed = []

    def fsync(descriptor):
        flushed.append("directory" if stat.S_ISDIR(os.fstat(descriptor).st_mode) else "file")
        original(descriptor)

    monkeypatch.setattr(recovery.os, "fsync", fsync)
    path = tmp_path / "sealed.json"
    recovery._json_file(path, {"state": "quarantined", "synthetic": "独立材料"})
    assert json.loads(path.read_text()) == {"state": "quarantined", "synthetic": "独立材料"}
    assert flushed[-2:] == ["file", "directory"]
    assert flushed[:2] == ["directory", "directory"]
    before = path.read_bytes()
    with pytest.raises(FileExistsError):
        recovery._json_file(path, {"state": "replacement"})
    assert path.read_bytes() == before


def test_unsupported_platform_refuses_before_creating_any_output(tmp_path, monkeypatch):
    monkeypatch.setattr(recovery, "_directory_fsync_supported", lambda: False)
    path = tmp_path / "new" / "nested" / "sealed.json"
    with pytest.raises(RecoveryError, match="^directory_durability_unavailable$"):
        recovery._json_file(path, {"synthetic": True})
    assert not path.parent.exists()


@pytest.mark.parametrize("failure", [errno.EINVAL, errno.ENOTSUP, errno.ENOSYS])
def test_unsupported_directory_open_is_not_mistaken_for_success(tmp_path, monkeypatch, failure):
    def unsupported(*args, **kwargs):
        raise OSError(failure, "synthetic unsupported primitive")

    monkeypatch.setattr(recovery.os, "open", unsupported)
    path = tmp_path / "new" / "sealed.json"
    with pytest.raises(RecoveryError, match="^directory_durability_unavailable$"):
        recovery._json_file(path, {"synthetic": True})
    assert not path.parent.exists()


@pytest.mark.parametrize("failure", [errno.EACCES, errno.EPERM, errno.EIO])
def test_directory_permission_and_media_failures_are_not_treated_as_unsupported(
    tmp_path, monkeypatch, failure
):
    def refused(*args, **kwargs):
        raise OSError(failure, "synthetic permission or media failure")

    monkeypatch.setattr(recovery.os, "open", refused)
    path = tmp_path / "new" / "sealed.json"
    with pytest.raises(OSError) as error:
        recovery._json_file(path, {"synthetic": True})
    assert error.value.errno == failure
    assert not isinstance(error.value, RecoveryError)
    assert not path.parent.exists()


@pytest.mark.parametrize("failure", [errno.EINVAL, errno.EIO])
def test_directory_descriptor_is_closed_even_when_flush_fails(tmp_path, monkeypatch, failure):
    opened = []
    closed = []
    original_open, original_close = os.open, os.close

    def tracked_open(*args, **kwargs):
        descriptor = original_open(*args, **kwargs)
        opened.append(descriptor)
        return descriptor

    def failed_flush(descriptor):
        raise OSError(failure, "synthetic directory flush failure")

    def tracked_close(descriptor):
        closed.append(descriptor)
        original_close(descriptor)

    monkeypatch.setattr(recovery.os, "open", tracked_open)
    monkeypatch.setattr(recovery.os, "fsync", failed_flush)
    monkeypatch.setattr(recovery.os, "close", tracked_close)
    expected = RecoveryError if failure == errno.EINVAL else OSError
    with pytest.raises(expected):
        recovery._sync_directory(tmp_path)
    assert len(opened) == 1 and closed == opened


async def test_unsupported_backup_never_opens_current_database_or_appends_journal(
    tmp_path, monkeypatch
):
    repository = Repository(tmp_path / "live.sqlite3")
    await repository.put("source", "我喜欢喝乌龙茶")
    before = live_state(repository)
    manager = RecoveryManager(repository.store)
    monkeypatch.setattr(recovery, "_directory_fsync_supported", lambda: False)

    def must_not_open():
        raise AssertionError("No SQL may start after a failed durability preflight")

    monkeypatch.setattr(manager, "_current", must_not_open)
    destination = tmp_path / "new-directory" / "backup.sqlite3"
    with pytest.raises(RecoveryError, match="^directory_durability_unavailable$"):
        await manager.backup(destination)
    assert not destination.parent.exists()
    assert live_state(repository) == before


async def test_unsupported_restore_never_creates_candidate_or_mutates_current_state(
    tmp_path, monkeypatch
):
    repository = Repository(tmp_path / "live.sqlite3")
    await repository.put("source", "我喜欢喝乌龙茶")
    manager = RecoveryManager(repository.store)
    backup = tmp_path / "backup.sqlite3"
    await manager.backup(backup)
    trusted = checkpoint(repository)
    before = live_state(repository)
    backup_bytes = backup.read_bytes()
    monkeypatch.setattr(recovery, "_directory_fsync_supported", lambda: False)

    def must_not_open():
        raise AssertionError("No SQL may start after a failed durability preflight")

    monkeypatch.setattr(manager, "_current", must_not_open)
    destination = tmp_path / "new-directory" / "candidate.sqlite3"
    with pytest.raises(RecoveryError, match="^directory_durability_unavailable$"):
        await manager.prepare_restore(backup, destination, trusted_checkpoint=trusted)
    assert not destination.parent.exists()
    assert not destination.with_name(destination.name + ".restore-quarantine").exists()
    assert live_state(repository) == before and backup.read_bytes() == backup_bytes


@pytest.mark.parametrize("entry", ["backup", "restore"])
@pytest.mark.parametrize("failure", [errno.EACCES, errno.EIO])
async def test_public_preflight_errors_keep_fixed_diagnostic_and_leave_source_unchanged(
    tmp_path, monkeypatch, entry, failure
):
    repository = Repository(tmp_path / "live.sqlite3")
    await repository.put("source", "我喜欢喝乌龙茶")
    manager = RecoveryManager(repository.store)
    backup = tmp_path / "backup.sqlite3"
    await manager.backup(backup)
    trusted = checkpoint(repository)
    before = live_state(repository)
    backup_bytes = backup.read_bytes()
    private_path = "private-sensitive-location-do-not-expose"

    def failed_directory_preflight(path):
        raise OSError(failure, "synthetic permission or media failure", private_path)

    def must_not_open():
        raise AssertionError("No SQL may start after a failed durability preflight")

    monkeypatch.setattr(recovery, "_prepare_output_directory", failed_directory_preflight)
    monkeypatch.setattr(manager, "_current", must_not_open)
    destination = tmp_path / "new-directory" / "candidate.sqlite3"
    expected = "backup_envelope_failed" if entry == "backup" else "restore_rejected"
    with pytest.raises(RecoveryError) as error:
        if entry == "backup":
            await manager.backup(destination)
        else:
            await manager.prepare_restore(backup, destination, trusted_checkpoint=trusted)
    assert str(error.value) == expected and private_path not in str(error.value)
    assert error.value.__cause__ is None and error.value.__suppress_context__ is True
    assert not destination.parent.exists()
    assert live_state(repository) == before and backup.read_bytes() == backup_bytes


async def test_flush_failure_after_marker_replace_rolls_back_seal_and_keeps_quarantine(
    tmp_path, monkeypatch
):
    repository = Repository(tmp_path / "live.sqlite3")
    await repository.put("source", "我喜欢喝乌龙茶")
    manager = RecoveryManager(repository.store)
    backup = tmp_path / "backup.sqlite3"
    await manager.backup(backup)
    trusted = checkpoint(repository)
    before = live_state(repository)
    destination = tmp_path / "candidate.sqlite3"
    marker = destination.with_name(destination.name + ".restore-quarantine")
    real_replace, real_sync = os.replace, recovery._sync_directory
    replaced = False

    def replacement(source, target):
        nonlocal replaced
        result = real_replace(source, target)
        if Path(target) == marker:
            replaced = True
        return result

    def failed_after_publication(path):
        if replaced:
            raise OSError(errno.EIO, "synthetic post-replacement failure")
        real_sync(path)

    monkeypatch.setattr(recovery.os, "replace", replacement)
    monkeypatch.setattr(recovery, "_sync_directory", failed_after_publication)
    with pytest.raises(RecoveryError, match="^restore_rejected$"):
        await manager.prepare_restore(backup, destination, trusted_checkpoint=trusted)
    assert replaced and destination.exists() and marker.exists()
    assert live_state(repository) == before
    with repository.store._connect() as connection:
        assert not connection.execute(
            "SELECT 1 FROM audit WHERE category='recovery_prepared'"
        ).fetchone()
    with pytest.raises(RuntimeError, match="quarantined"):
        await Storage(destination).initialize({})
    forged = {
        "database_path": str(destination),
        "quarantined": True,
        **json.loads(marker.read_text()),
    }
    with pytest.raises(RecoveryError, match="^restore_preparation_unsealed$"):
        await manager.preflight_restore(forged, trusted_checkpoint=trusted)
    assert backup.exists() and marker.exists()
    with sqlite3.connect(destination) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
