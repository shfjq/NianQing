"""Explicit privacy-journal persistence requirements and synthetic test scope.

Native primitive availability is a declaration, not filesystem certification or
proof against power loss. Windows has no verified parent-directory flush here;
production therefore refuses writes before creating output. The narrowly scoped
synthetic policy permits that one declared limitation and no other failed step.

The frozen policy prevents accidental changes by trusted application code. It is
not an unforgeable boundary against an operator who can modify Python code.
"""

from __future__ import annotations

import os
import stat
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

_OPERATIONS = (
    "file_fsync",
    "exclusive_create",
    "no_replace_publish",
    "atomic_replace",
    "directory_sync",
)


class JournalError(RuntimeError):
    """Fixed-message failure without journal content or filesystem secrets."""


class PersistenceUnavailable(JournalError):
    """The required publication durability cannot be provided by this backend."""

    code = "directory_durability_unavailable"

    def __init__(self):
        super().__init__(self.code)


def _is_windows() -> bool:
    """One patchable platform decision; tests need not replace os.name."""
    return os.name == "nt"


def check_unlinked_path(path: Path) -> None:
    """Reject lexical symlinks, Windows junctions and all other reparse points.

    Inspection and opening are separate operations. Callers must use a controlled
    private directory; this does not claim protection against hostile path races.
    """
    try:
        path = Path(path).absolute()
        for part in (*reversed(path.parents), path):
            try:
                info = part.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & getattr(
                stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400
            ):
                raise JournalError("Privacy journal links are not allowed")
    except JournalError:
        raise
    except (OSError, ValueError, RuntimeError):
        raise JournalError("Privacy journal path is unavailable") from None


def _canonical_path(path: Path) -> Path:
    check_unlinked_path(path)
    try:
        return Path(path).resolve()
    except (OSError, RuntimeError, ValueError):
        raise JournalError("synthetic_persistence_scope_invalid") from None


class _JournalObservations:
    """Per-Storage observations, separate from the immutable policy decision."""

    def __init__(self):
        self._lock = threading.Lock()
        self._counts = {name: {"attempted": 0, "succeeded": 0} for name in _OPERATIONS}

    @contextmanager
    def operation(self, name):
        with self._lock:
            self._counts[name]["attempted"] += 1
        yield
        with self._lock:
            self._counts[name]["succeeded"] += 1

    def snapshot(self):
        with self._lock:
            return {name: dict(counts) for name, counts in self._counts.items()}


@dataclass(frozen=True, slots=True)
class JournalPersistence:
    """Strict by default; only the factory can bind a weaker synthetic scope."""

    _database_path: Path | None = field(default=None, init=False, repr=False)
    _directory_identity: tuple[int, int] | None = field(default=None, init=False, repr=False)

    @classmethod
    def for_synthetic_database(cls, database_path: Path) -> JournalPersistence:
        """Bind one database and its default journal in an existing empty directory.

        The same token may reopen that exact dataset after a deliberate test
        restart. It cannot be applied to another database or custom journal path.
        """
        path = _canonical_path(Path(database_path))
        try:
            info = path.parent.lstat()
            if not stat.S_ISDIR(info.st_mode) or next(path.parent.iterdir(), None) is not None:
                raise JournalError("synthetic_persistence_scope_invalid")
        except OSError:
            raise JournalError("synthetic_persistence_scope_invalid") from None
        policy = cls()
        object.__setattr__(policy, "_database_path", path)
        object.__setattr__(policy, "_directory_identity", (info.st_dev, info.st_ino))
        return policy

    @property
    def profile(self) -> str:
        return (
            "production-strict-v1"
            if self._database_path is None
            else "synthetic-windows-file-sync-v1"
        )

    @property
    def is_windows(self) -> bool:
        return _is_windows()

    def _check_scope(self, path: Path, *, journal: bool) -> None:
        if self._database_path is None:
            return
        expected = self._database_path
        if journal:
            expected = expected.with_name(expected.name + ".privacy.json")
        if _canonical_path(Path(path)) != expected:
            raise JournalError("synthetic_persistence_scope_mismatch")
        try:
            info = expected.parent.lstat()
            if (
                not stat.S_ISDIR(info.st_mode)
                or (info.st_dev, info.st_ino) != self._directory_identity
            ):
                raise JournalError("synthetic_persistence_scope_mismatch")
        except OSError:
            raise JournalError("synthetic_persistence_scope_mismatch") from None

    def check_journal_scope(self, path: Path) -> None:
        """Allow read-only strict diagnostics without granting write capability."""
        self._check_scope(path, journal=True)

    def _require_write_capability(self) -> None:
        if self.is_windows and self._database_path is None:
            raise PersistenceUnavailable()

    def preflight_database(self, path: Path) -> None:
        self._require_write_capability()
        self._check_scope(path, journal=False)

    def preflight_journal(self, path: Path) -> None:
        self._require_write_capability()
        self._check_scope(path, journal=True)

    def report(self, observations: _JournalObservations | None = None) -> dict:
        windows = self.is_windows
        return {
            "profile": self.profile,
            "platform": "windows" if windows else "posix",
            "synthetic_only": self._database_path is not None,
            "directory_durability": "unavailable" if windows else "required",
            "capability_basis": "declared_native_primitives_not_filesystem_certification",
            "capabilities": {
                "file_fsync": True,
                "exclusive_create": True,
                "no_replace_publish": True,
                "atomic_replace": True,
                "directory_sync": not windows,
            },
            "observed_operations": (observations or _JournalObservations()).snapshot(),
            "hardware_power_loss_verified": False,
            "windows_acl_verified": False,
            "filesystem_scope": "controlled_private_local_filesystem_requires_native_validation",
        }
