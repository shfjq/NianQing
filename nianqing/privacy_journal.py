"""Portable ID-only revocation ledger, independent of memory database snapshots.

A hash chain verifies a supplied checkpoint, not its freshness. Restore callers
must obtain the latest checkpoint from a trusted source outside the rollback
failure domain. No key, private content or absolute path is written here.

The application serializes journal mutations with its SQLite write transaction;
this module also serializes threads in the same process. It is not a multi-writer
or remote synchronization service.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import threading
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .persistence import (
    JournalError,
    JournalPersistence,
    _JournalObservations,
    check_unlinked_path,
)

_MAX_BYTES = 16 * 1024 * 1024
_MAX_RECORDS = 50_000
_HASH_PATTERN = r"^[0-9a-f]{64}$"
_UUID_PATTERN = r"^[0-9a-f]{32}$"
_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class _Target(_Model):
    memory_id: str = Field(min_length=1, max_length=256)
    owner: str = Field(min_length=1, max_length=1024)

    @field_validator("memory_id", "owner")
    @classmethod
    def identifier(cls, value):
        if not value.strip() or any(ord(c) < 32 for c in value):
            raise ValueError("Invalid identifier")
        return value


class _Checkpoint(_Model):
    ledger_id: str = Field(pattern=_UUID_PATTERN)
    sequence: int = Field(ge=0)
    head: str = Field(pattern=_HASH_PATTERN)


class _Record(_Model):
    sequence: int = Field(ge=1)
    previous_hash: str = Field(pattern=_HASH_PATTERN)
    hash: str = Field(pattern=_HASH_PATTERN)
    event_id: str = Field(pattern=_UUID_PATTERN)
    kind: Literal["intent", "completed", "backup", "backup_revoked"]
    at: str = Field(min_length=1, max_length=40)
    schema_version: Literal[8, 9] = Field(alias="schema")
    owner: str = Field(max_length=1024)
    targets: list[_Target] = Field(max_length=1024)
    action: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    details: dict

    @field_validator("at")
    @classmethod
    def utc_time(cls, value):
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None or parsed.utcoffset() != UTC.utcoffset(parsed):
            raise ValueError("Journal timestamps must be UTC")
        return value

    @field_validator("owner")
    @classmethod
    def owner_identifier(cls, value):
        if any(ord(c) < 32 for c in value):
            raise ValueError("Invalid owner")
        return value


class _Document(_Model):
    format: Literal[1]
    ledger_id: str = Field(pattern=_UUID_PATTERN)
    records: list[_Record] = Field(max_length=_MAX_RECORDS)


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate JSON metadata key")
        result[key] = value
    return result


def _canonical(value) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def _digest(value) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _genesis(document) -> str:
    return _digest({"format": 1, "ledger_id": document["ledger_id"]})


def _checkpoint(document) -> dict:
    records = document["records"]
    return {
        "ledger_id": document["ledger_id"],
        "sequence": len(records),
        "head": records[-1]["hash"] if records else _genesis(document),
    }


class PrivacyJournal:
    def __init__(
        self,
        path: Path,
        *,
        persistence: JournalPersistence | None = None,
        _observations: _JournalObservations | None = None,
    ):
        self.path = Path(path)
        self.persistence = persistence if persistence is not None else JournalPersistence()
        self.persistence.check_journal_scope(self.path)
        self._observations = _observations if _observations is not None else _JournalObservations()
        key = os.path.normcase(os.path.abspath(self.path))
        with _LOCKS_GUARD:
            self._lock = _LOCKS.setdefault(key, threading.RLock())

    def _check_path(self):
        # Reject links for both the ledger and its containing path. No absolute
        # location becomes part of the portable ledger's identity.
        check_unlinked_path(self.path)
        self.persistence.check_journal_scope(self.path)

    def _read(self) -> dict:
        self._check_path()
        try:
            if not stat.S_ISREG(self.path.lstat().st_mode):
                raise JournalError("Privacy journal file is invalid")
            flags = (
                os.O_RDONLY
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_NONBLOCK", 0)
                | getattr(os, "O_BINARY", 0)
            )
            fd = os.open(self.path, flags)
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_BYTES:
                    raise JournalError("Privacy journal file is invalid")
                payload = stream.read(_MAX_BYTES + 1)
            if len(payload) > _MAX_BYTES:
                raise JournalError("Privacy journal file is too large")
            document = json.loads(payload, object_pairs_hook=_pairs)
            self._validate(document)
            return document
        except JournalError:
            raise
        except (OSError, ValueError, TypeError, ValidationError, UnicodeError, RecursionError):
            raise JournalError("Privacy journal is missing or invalid") from None

    @staticmethod
    def _validate(document):
        _Document.model_validate(document)
        if type(document["format"]) is not int:
            raise JournalError("Invalid privacy journal format")
        previous = _genesis(document)
        original, completed, revoked = {}, set(), set()
        for index, record in enumerate(document["records"], 1):
            if (
                type(record["schema"]) is not int
                or record["sequence"] != index
                or record["previous_hash"] != previous
                or record["hash"] != _digest({k: v for k, v in record.items() if k != "hash"})
            ):
                raise JournalError("Privacy journal chain is invalid")
            previous = record["hash"]
            kind, event_id = record["kind"], record["event_id"]
            if kind in {"intent", "backup"}:
                if event_id in original:
                    raise JournalError("Duplicate privacy operation")
                original[event_id] = record
            if kind == "intent":
                ids = [t["memory_id"] for t in record["targets"]]
                if not record["owner"].strip() or not ids or len(set(ids)) != len(ids):
                    raise JournalError("Invalid revocation metadata")
                if record["details"]:
                    from .privacy_proof import parse

                    try:
                        parse(record)
                    except (ValueError, TypeError, KeyError):
                        raise JournalError("Invalid online revocation proof") from None
            elif kind == "completed":
                intent = original.get(event_id)
                if (
                    not intent
                    or intent["kind"] != "intent"
                    or event_id in completed
                    or record["details"]
                    or any(
                        record[key] != intent[key]
                        for key in ("owner", "targets", "action", "schema")
                    )
                ):
                    raise JournalError("Invalid completion metadata")
                completed.add(event_id)
            elif kind == "backup":
                details = record["details"]
                if (
                    set(details) != {"sha256", "snapshot_checkpoint"}
                    or not isinstance(details["sha256"], str)
                    or re.fullmatch(_HASH_PATTERN, details["sha256"]) is None
                    or record["owner"]
                    or record["targets"]
                    or record["action"] != "backup"
                ):
                    raise JournalError("Invalid backup metadata")
                _Checkpoint.model_validate(details["snapshot_checkpoint"])
                if details["snapshot_checkpoint"] != {
                    "ledger_id": document["ledger_id"],
                    "sequence": index - 1,
                    "head": record["previous_hash"],
                }:
                    raise JournalError("Invalid backup checkpoint")
            elif kind == "backup_revoked":
                backup = original.get(event_id)
                if (
                    not backup
                    or backup["kind"] != "backup"
                    or event_id in revoked
                    or record["owner"]
                    or record["targets"]
                    or record["details"]
                    or record["action"] != "backup_revoked"
                    or record["schema"] != backup["schema"]
                ):
                    raise JournalError("Invalid backup revocation metadata")
                revoked.add(event_id)

    def _write(self, document, *, exclusive=False):
        self.persistence.preflight_journal(self.path)
        self._validate(document)
        payload = _canonical(document)
        if len(payload) > _MAX_BYTES:
            raise JournalError("Privacy journal file is too large")
        self._check_path()
        temporary = self.path.parent / f".{self.path.name}.{uuid4().hex}.tmp"
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            self._check_path()
            with self._observations.operation("exclusive_create"):
                fd = os.open(
                    temporary,
                    os.O_WRONLY
                    | os.O_CREAT
                    | os.O_EXCL
                    | getattr(os, "O_NOFOLLOW", 0)
                    | getattr(os, "O_BINARY", 0),
                    0o600,
                )
            with os.fdopen(fd, "wb") as stream:
                stream.write(payload)
                stream.flush()
                with self._observations.operation("file_fsync"):
                    os.fsync(stream.fileno())
            if exclusive:
                # Publish only a fully fsynced file, and never overwrite another
                # initializer's ledger. Both paths are in the same directory.
                with self._observations.operation("no_replace_publish"):
                    if self.persistence.is_windows:
                        # Windows rename refuses an existing destination. Never
                        # use POSIX rename here, where it would overwrite it.
                        os.rename(temporary, self.path)
                    else:
                        os.link(temporary, self.path, follow_symlinks=False)
                if not self.persistence.is_windows:
                    temporary.unlink()
            else:
                self._check_path()
                with self._observations.operation("atomic_replace"):
                    os.replace(temporary, self.path)
            if not self.persistence.is_windows:
                with self._observations.operation("directory_sync"):
                    parent = os.open(
                        self.path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
                    )
                    try:
                        os.fsync(parent)
                    finally:
                        os.close(parent)
        except (OSError, ValueError, NotImplementedError):
            raise JournalError("Privacy journal write failed") from None
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    def create(self) -> str:
        with self._lock:
            self._check_path()
            if self.path.exists():
                raise JournalError("Privacy journal already exists")
            document = {"format": 1, "ledger_id": uuid4().hex, "records": []}
            self._write(document, exclusive=True)
            return document["ledger_id"]

    def load(self) -> list[dict]:
        with self._lock:
            return self._read()["records"]

    def checkpoint(self) -> dict:
        with self._lock:
            return _checkpoint(self._read())

    @contextmanager
    def checked_checkpoint(self, checkpoint):
        """Freeze this process's journal writers while a DB-locked caller checks.

        Always acquire the database writer lock first. This is not a cross-device
        freshness service or an activation lease; verify again before any use.
        """
        with self._lock:
            records = self.verify(checkpoint)
            yield records
            self.verify(checkpoint)

    def verify(self, checkpoint) -> list[dict]:
        with self._lock:
            try:
                _Checkpoint.model_validate(checkpoint)
            except (ValidationError, TypeError, ValueError):
                raise JournalError("Invalid trusted privacy checkpoint") from None
            document = self._read()
            if checkpoint != _checkpoint(document):
                raise JournalError("Privacy checkpoint is not the latest journal head")
            return document["records"]

    def _append(
        self,
        document,
        *,
        event_id=None,
        kind,
        owner="",
        targets=None,
        action,
        details=None,
        schema=8,
    ):
        prior = _checkpoint(document)
        record = {
            "sequence": prior["sequence"] + 1,
            "previous_hash": prior["head"],
            "event_id": event_id or uuid4().hex,
            "kind": kind,
            "at": datetime.now(UTC).isoformat(),
            "schema": schema,
            "owner": owner,
            "targets": targets or [],
            "action": action,
            "details": details or {},
        }
        try:
            record["hash"] = _digest(record)
            document["records"].append(record)
            self._write(document)
        except (ValidationError, TypeError, ValueError):
            raise JournalError("Invalid privacy operation metadata") from None
        return record

    def intent(self, owner, targets, action, schema=8, *, proof=None) -> str:
        with self._lock:
            document = self._read()
            return self._append(
                document,
                kind="intent",
                owner=owner,
                targets=targets,
                action=action,
                schema=schema,
                details={"online_v1": proof} if proof is not None else None,
            )["event_id"]

    def complete_checked(self, event_id, checkpoint):
        """Append only after a DB-locked caller proved durable online effects."""
        with self._lock:
            self.verify(checkpoint)
            self.complete(event_id)
            return self.checkpoint()

    def complete(self, event_id) -> None:
        with self._lock:
            document = self._read()
            records = document["records"]
            intent = next(
                (r for r in records if r["event_id"] == event_id and r["kind"] == "intent"), None
            )
            if intent is None:
                raise JournalError("Unknown revocation operation")
            if any(r["event_id"] == event_id and r["kind"] == "completed" for r in records):
                return
            self._append(
                document,
                event_id=event_id,
                kind="completed",
                owner=intent["owner"],
                targets=intent["targets"],
                action=intent["action"],
                schema=intent["schema"],
            )

    def backup(self, sha256, schema=8) -> dict:
        with self._lock:
            document = self._read()
            return self._append(
                document,
                kind="backup",
                action="backup",
                schema=schema,
                details={"sha256": sha256, "snapshot_checkpoint": _checkpoint(document)},
            )

    def revoke_backup(self, backup_id) -> None:
        with self._lock:
            document = self._read()
            records = document["records"]
            backup = next(
                (r for r in records if r["event_id"] == backup_id and r["kind"] == "backup"), None
            )
            if backup is None:
                raise JournalError("Unknown backup operation")
            if any(r["event_id"] == backup_id and r["kind"] == "backup_revoked" for r in records):
                return
            self._append(
                document,
                event_id=backup_id,
                kind="backup_revoked",
                action="backup_revoked",
                schema=backup["schema"],
            )
