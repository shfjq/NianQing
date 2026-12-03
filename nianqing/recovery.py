"""Verified backup envelopes and privacy replay into a quarantined new copy.

No live replacement, activation, Provider, scheduler or QQ operation is offered.
The trusted latest checkpoint must be retained outside the rollback domain.
"""

from __future__ import annotations

import asyncio
import errno
import hashlib
import json
import os
import sqlite3
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from . import dialogue_reads, memory_v2, memory_versions
from .memory import MemoryStore
from .privacy_journal import JournalError
from .privacy_registry import binding, ensure


class RecoveryError(RuntimeError):
    """Fixed diagnostic; no private payload or sensitive filesystem path."""


def _directory_fsync_supported() -> bool:
    # Python's directory-fd fsync protocol is not a verified Windows durability
    # primitive. Do not silently ignore its failure or grant a weaker success.
    return os.name != "nt"


def _sync_directory(path: Path) -> None:
    if not _directory_fsync_supported():
        raise RecoveryError("directory_durability_unavailable")
    descriptor = None
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        os.fsync(descriptor)
    except OSError as exc:
        if exc.errno in {errno.EINVAL, errno.ENOSYS, errno.ENOTSUP}:
            raise RecoveryError("directory_durability_unavailable") from None
        # Permission, I/O and media failures are not capability downgrades.
        raise
    finally:
        if descriptor is not None:
            os.close(descriptor)


def _prepare_output_directory(path: Path) -> None:
    # Check an existing ancestor without creating files, opening SQL or changing
    # the independent journal. Probe the actual directory again after mkdir;
    # every later publication still requires its own post-write fsync barrier.
    ancestor = path
    while not ancestor.exists() and ancestor.parent != ancestor:
        ancestor = ancestor.parent
    _sync_directory(ancestor)
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    _sync_directory(path)


def _json_file(path: Path, data) -> None:
    _prepare_output_directory(path.parent)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    _sync_directory(path.parent)


def _digest(path: Path) -> str:
    descriptor = os.open(
        path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    )
    with os.fdopen(descriptor, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise RecoveryError("backup_not_regular")
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _manifest_data(path):
    descriptor = os.open(
        path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    )
    with os.fdopen(descriptor, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > 16_384:
            raise RecoveryError("backup_manifest_invalid")
        return json.loads(stream.read(16_385))


def _connect_readonly(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)


def _fts_check(conn):
    if conn.execute("""SELECT 1 FROM memories m LEFT JOIN memory_fts f ON f.memory_id=m.id
        WHERE f.memory_id IS NULL OR f.tokens!=m.tokens
        UNION ALL SELECT 1 FROM memory_fts f LEFT JOIN memories m ON m.id=f.memory_id
        WHERE m.id IS NULL
        UNION ALL SELECT 1 FROM memory_fts GROUP BY memory_id HAVING count(*)!=1 LIMIT 1""").fetchone():
        raise RecoveryError("backup_fts_inconsistent")


def _verify_database(path, ledger_id):
    if path.is_symlink() or any(
        path.with_name(path.name + suffix).exists() for suffix in ("-wal", "-journal")
    ):
        raise RecoveryError("backup_not_standalone")
    conn = _connect_readonly(path)
    try:
        conn.row_factory = sqlite3.Row
        schema = conn.execute("PRAGMA user_version").fetchone()[0]
        if schema not in {8, 9}:
            raise RecoveryError("backup_schema_unsupported")
        memory_v2.integrity_check(conn, check_capture_scope=False)
        memory_versions.integrity_check(conn)
        if schema == 9:
            dialogue_reads.integrity_check(conn)
        _fts_check(conn)
        if binding(conn) != ledger_id:
            raise RecoveryError("backup_lineage_mismatch")
        return schema
    finally:
        conn.close()


class RecoveryManager:
    def __init__(self, store):
        self.store = store

    def _current(self):
        if self.store.path.is_symlink() or not self.store.path.is_file():
            raise RecoveryError("current_role_database_required")
        return self.store._connect()

    def _backup(self, destination: Path):
        destination = Path(destination)
        manifest_path = destination.with_name(destination.name + ".manifest.json")
        if destination.exists() or manifest_path.exists():
            raise RecoveryError("backup_destination_exists")
        if destination.resolve() in {
            self.store.path.resolve(),
            self.store.privacy_journal_path.resolve(),
        }:
            raise RecoveryError("backup_destination_conflict")
        try:
            _prepare_output_directory(destination.parent)
        except OSError:
            raise RecoveryError("backup_envelope_failed") from None
        conn = self._current()
        try:
            conn.execute("BEGIN IMMEDIATE")
            ledger_id = ensure(conn, self.store.privacy_journal)
            self.store._backup(destination)
            schema = _verify_database(destination, ledger_id)
            with destination.open("rb") as stream:
                os.fsync(stream.fileno())
            record = self.store.privacy_journal.backup(_digest(destination), schema=schema)
            manifest = {
                "format": 1,
                "backup_id": record["event_id"],
                "ledger_id": ledger_id,
                "created_at": record["at"],
                "schema": record["schema"],
                **record["details"],
            }
            _json_file(manifest_path, manifest)
            conn.commit()
            return manifest
        except (OSError, sqlite3.Error, JournalError, ValueError, RecoveryError) as exc:
            conn.rollback()
            if isinstance(exc, RecoveryError):
                raise
            raise RecoveryError("backup_envelope_failed") from exc
        finally:
            conn.close()

    async def backup(self, destination):
        return await asyncio.to_thread(self._backup, Path(destination))

    def _validated_manifest(self, backup, records, trusted_checkpoint):
        if trusted_checkpoint is None:
            raise RecoveryError("trusted_latest_checkpoint_required")
        self.store.privacy_journal.verify(trusted_checkpoint)
        path = backup.with_name(backup.name + ".manifest.json")
        manifest = _manifest_data(path)
        if set(manifest) != {
            "format",
            "backup_id",
            "ledger_id",
            "created_at",
            "schema",
            "sha256",
            "snapshot_checkpoint",
        }:
            raise RecoveryError("backup_manifest_invalid")
        if manifest["format"] != 1 or manifest["ledger_id"] != trusted_checkpoint["ledger_id"]:
            raise RecoveryError("backup_manifest_invalid")
        candidates = [r for r in records if r["event_id"] == manifest["backup_id"]]
        record = next((r for r in candidates if r["kind"] == "backup"), None)
        if record is None or any(r["kind"] == "backup_revoked" for r in candidates):
            raise RecoveryError("backup_unregistered_or_revoked")
        expected = {
            "format": 1,
            "backup_id": record["event_id"],
            "ledger_id": trusted_checkpoint["ledger_id"],
            "created_at": record["at"],
            "schema": record["schema"],
            **record["details"],
        }
        if manifest != expected or _digest(backup) != manifest["sha256"]:
            raise RecoveryError("backup_integrity_or_metadata_mismatch")
        created_at = datetime.fromisoformat(manifest["created_at"])
        if created_at > datetime.now(UTC) + timedelta(minutes=5):
            raise RecoveryError("backup_creation_time_in_future")
        if _verify_database(backup, trusted_checkpoint["ledger_id"]) != manifest["schema"]:
            raise RecoveryError("backup_schema_metadata_mismatch")
        return manifest

    def _prepare_restore(self, backup, destination, trusted_checkpoint):
        from .recovery_privacy import inspect, replay, replay_intents

        backup, destination = Path(backup), Path(destination)
        marker = destination.with_name(destination.name + ".restore-quarantine")
        if destination.exists() or marker.exists():
            raise RecoveryError("restore_destination_exists")
        protected = {
            backup.resolve(),
            self.store.path.resolve(),
            self.store.privacy_journal_path.resolve(),
        }
        if destination.resolve() in protected or marker.resolve() in protected:
            raise RecoveryError("restore_destination_conflict")
        try:
            _prepare_output_directory(destination.parent)
        except OSError:
            raise RecoveryError("restore_rejected") from None
        current = self._current()
        try:
            # Serialize privacy operations through the original database writer
            # lock. No active database data or lifecycle is changed here.
            current.execute("BEGIN IMMEDIATE")
            if trusted_checkpoint is None:
                raise RecoveryError("trusted_latest_checkpoint_required")
            records = self.store.privacy_journal.verify(trusted_checkpoint)
            if binding(current) != trusted_checkpoint["ledger_id"]:
                raise RecoveryError("restore_lineage_mismatch")
            manifest = self._validated_manifest(backup, records, trusted_checkpoint)
            intents = replay_intents(records, manifest["backup_id"])
            _json_file(
                marker, {"state": "quarantined", "backup_id": manifest["backup_id"], "format": 1}
            )
            # Copy verified bytes to an exclusively created new file. Quarantine
            # exists before any candidate data can be opened by the application.
            source_fd = os.open(backup, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            try:
                target_fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with (
                    os.fdopen(target_fd, "wb") as target,
                    os.fdopen(source_fd, "rb", closefd=False) as source,
                ):
                    for block in iter(lambda: source.read(1024 * 1024), b""):
                        target.write(block)
                    target.flush()
                    os.fsync(target.fileno())
            finally:
                os.close(source_fd)
            if _digest(destination) != manifest["sha256"]:
                raise RecoveryError("restore_copy_changed")
            conn = sqlite3.connect(destination)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA synchronous=FULL")
            try:
                conn.execute("PRAGMA journal_mode=DELETE")
                conn.execute("BEGIN IMMEDIATE")
                before = conn.execute("SELECT count(*) FROM memories").fetchone()[0]
                owners = set()
                for record in intents:
                    ids = []
                    owners.add(record["owner"])
                    for item in record["targets"]:
                        row = conn.execute(
                            "SELECT owner FROM memories WHERE id=?", (item["memory_id"],)
                        ).fetchone()
                        if row is not None:
                            if row[0] != item["owner"]:
                                raise RecoveryError("restore_target_owner_mismatch")
                            ids.append(item["memory_id"])
                            owners.add(item["owner"])
                    replay(conn, record["owner"], ids, record["action"])
                    conn.execute(
                        "INSERT INTO audit(at,category,event_id,outcome) SELECT ?,'privacy_applied',?,? WHERE NOT EXISTS(SELECT 1 FROM audit WHERE category='privacy_applied' AND event_id=?)",
                        (
                            datetime.now(UTC).isoformat(),
                            record["event_id"],
                            "replayed_in_quarantine",
                            record["event_id"],
                        ),
                    )
                for owner in owners:
                    # Preserve the pre-existing conservative quarantine replay
                    # policy. Online invalidation is now precise, but an old
                    # isolated snapshot still lacks provable historical reads.
                    # This is not live activation or an offline replay upgrade.
                    conn.execute("DELETE FROM dialogue WHERE owner=?", (owner,))
                    MemoryStore._invalidate(conn, owner)
                # Candidate permissions and work queues stay stopped, including
                # decisions that did not depend on a particular removed memory.
                conn.execute("UPDATE runtime_state SET halted=1")
                conn.execute(
                    "UPDATE activity_decisions SET reason='restore_quarantine' WHERE activity_id IN (SELECT id FROM activities WHERE status IN ('pending','running'))"
                )
                conn.execute(
                    "UPDATE activities SET status='cancelled',payload='{}',decision='restore_quarantine',result='restore_quarantine' WHERE status IN ('pending','running')"
                )
                conn.execute(
                    "UPDATE qq_operations SET status=CASE WHEN status='running' THEN 'unknown' ELSE 'cancelled' END,payload='{}',evidence='[]',result='{}' WHERE status IN ('pending','running')"
                )
                row = conn.execute("SELECT value FROM settings WHERE id=1").fetchone()
                settings = json.loads(row[0]) if row else {}
                settings.update(enabled=False, autonomy_enabled=False)
                for key in ("qq", "tools", "vision", "speech", "tts"):
                    settings.setdefault(key, {})["enabled"] = False
                conn.execute(
                    "INSERT OR REPLACE INTO settings VALUES(1,?)",
                    (json.dumps(settings, ensure_ascii=False),),
                )
                after = conn.execute("SELECT count(*) FROM memories").fetchone()[0]
                privacy_audit = inspect(conn, intents)
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
            finally:
                conn.close()
            _verify_database(destination, trusted_checkpoint["ledger_id"])
            with destination.open("rb") as stream:
                os.fsync(stream.fileno())
            # Detect even a journal writer that failed to obey the database lock.
            preparation_id = uuid4().hex
            seal = {
                "format": 1,
                "preparation_id": preparation_id,
                "backup_id": manifest["backup_id"],
                "checkpoint": trusted_checkpoint,
                "candidate_sha256": _digest(destination),
            }
            # The current realm's audit seals the candidate independently from
            # its editable marker; a caller cannot merely relabel an old copy.
            with self.store.privacy_journal.checked_checkpoint(trusted_checkpoint):
                current.execute(
                    "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,'recovery_prepared',?,?)",
                    (
                        datetime.now(UTC).isoformat(),
                        preparation_id,
                        json.dumps(seal, sort_keys=True),
                    ),
                )
                temporary = marker.with_name(marker.name + "." + preparation_id + ".tmp")
                try:
                    _json_file(temporary, {"state": "quarantined", "prepared": True, **seal})
                    os.replace(temporary, marker)
                    _sync_directory(marker.parent)
                    current.commit()
                finally:
                    temporary.unlink(missing_ok=True)
            return {
                "database_path": str(destination),
                "quarantined": True,
                "replayed_operations": len(intents),
                "removed_memories": before - after,
                "checkpoint": trusted_checkpoint,
                "preparation_id": preparation_id,
                "candidate_sha256": seal["candidate_sha256"],
                "privacy_audit": privacy_audit,
            }
        except (
            OSError,
            sqlite3.Error,
            JournalError,
            ValueError,
            KeyError,
            TypeError,
            RuntimeError,
        ) as exc:
            current.rollback()
            if isinstance(exc, RecoveryError):
                raise
            raise RecoveryError("restore_rejected") from exc
        finally:
            current.close()

    async def prepare_restore(self, backup, destination, *, trusted_checkpoint=None):
        return await asyncio.to_thread(
            self._prepare_restore, backup, destination, trusted_checkpoint
        )

    async def preflight_restore(self, prepared, *, trusted_checkpoint=None):
        """Recheck an isolated copy; never grants or performs activation."""
        from .recovery_preflight import preflight

        return await asyncio.to_thread(preflight, self, prepared, trusted_checkpoint)
