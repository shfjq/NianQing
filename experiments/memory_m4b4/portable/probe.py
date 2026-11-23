"""Synthetic temporary-only portability evidence; never a production readiness gate.

Uses the real Storage (Schema 9), MemoryStore, PrivacyJournal and RecoveryManager.
No existing database or device path can be passed to this runner.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import errno
import json
import os
import platform
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from nianqing import dialogue_reads, memory_v2, memory_versions
from nianqing.memory import MemoryDraft, MemoryStore
from nianqing.privacy_journal import JournalError
from nianqing.recovery import RecoveryError, RecoveryManager
from nianqing.storage import Storage

OWNER = "qq:m4b4-portable-synthetic"
PRIVATE = "private:m4b4-portable-synthetic"
GROUP = "group:m4b4-portable-synthetic"
TEXT = "我喜欢便携实验中的雪松茶。"


def fixture(root: Path):
    """Initialize only a newly allocated experiment directory, including real journal IO."""
    store = Storage(root / "念晴 portable 🧪" / "角色 合成.sqlite3")
    run = store._initialize({"enabled": False, "autonomy_enabled": False})
    return store, MemoryStore(store), run


async def put(store, memory, run, event="source"):
    assert await store.claim(event, PRIVATE, OWNER, run)
    await store.finish(event, "generated", "m4b4_synthetic_only")
    epoch = (await memory.prepare(OWNER, PRIVATE, TEXT)).epoch
    assert await memory.commit_turn(
        OWNER,
        PRIVATE,
        event,
        TEXT,
        "合成回复",
        [MemoryDraft(kind="fact", key="preference:便携茶", content=TEXT, evidence=TEXT)],
        epoch,
        turns=0,
    )
    return (await memory.list(OWNER, PRIVATE))[0]["id"]


def check_database(path):
    with closing(sqlite3.connect(path)) as conn:
        conn.row_factory = sqlite3.Row
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
        assert conn.execute("PRAGMA integrity_check").fetchall()[0][0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        memory_v2.integrity_check(conn, check_capture_scope=False)
        memory_versions.integrity_check(conn)
        dialogue_reads.integrity_check(conn)
        assert (
            conn.execute(
                "SELECT 1 FROM memories m LEFT JOIN memory_fts f ON f.memory_id=m.id "
                "WHERE f.memory_id IS NULL OR f.tokens != m.tokens LIMIT 1"
            ).fetchone()
            is None
        )


def directory_fsync(root):
    """Exercise the existing journal/recovery primitive without emulating it."""
    path = root / "durability primitive 合成"
    path.mkdir()
    with (path / "file").open("xb") as stream:
        stream.write(b"synthetic")
        stream.flush()
        os.fsync(stream.fileno())
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    return {"file_fsync": True, "directory_fsync": True, "power_loss_verified": False}


def sqlite_platform_basics(root):
    """Separate SQLite capability from a failure in the product's journal filesystem IO."""
    path = root / "独立 SQLite space 🧪.sqlite3"
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("CREATE VIRTUAL TABLE synthetic_fts USING fts5(content)")
        conn.execute("INSERT INTO synthetic_fts VALUES(?)", ("portable 雪松茶",))
        conn.commit()
        assert (
            conn.execute(
                "SELECT content FROM synthetic_fts WHERE synthetic_fts MATCH ?", ("雪松茶",)
            ).fetchone()[0]
            == "portable 雪松茶"
        )
        for mode in ("WAL", "DELETE"):
            assert conn.execute(f"PRAGMA journal_mode={mode}").fetchone()[0] == mode.lower()
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    return {"sqlite_unicode_path": True, "fts5": True, "schema9_or_journal_proven": False}


def unicode_schema9(root):
    store, memory, run = fixture(root)
    asyncio.run(put(store, memory, run))
    private = asyncio.run(memory.prepare(OWNER, PRIVATE, "雪松茶"))
    group = asyncio.run(memory.prepare(OWNER, GROUP, "雪松茶"))
    assert TEXT in private.memory_prompt and TEXT not in group.memory_prompt
    checkpoint = store.privacy_journal.checkpoint()
    store.privacy_journal.verify(checkpoint)
    check_database(store.path)
    with closing(store._connect()) as conn:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    return {"schema": 9, "unicode_and_spaces": True, "acl": True, "observed_mode": mode}


def concurrent_schema9(root):
    store, memory, run = fixture(root)
    asyncio.run(put(store, memory, run))

    async def exercise():
        async def writer(number):
            identifier = f"concurrent-{number}"
            assert await store.claim(identifier, PRIVATE, OWNER, run)
            await store.finish(identifier, "generated", "m4b4_synthetic_only")

        async def reader():
            assert TEXT in (await memory.prepare(OWNER, PRIVATE, "雪松茶")).memory_prompt

        await asyncio.gather(*(writer(n) for n in range(8)), *(reader() for _ in range(8)))

    asyncio.run(exercise())
    with closing(store._connect()) as conn:
        assert (
            conn.execute(
                "SELECT count(*) FROM events WHERE id LIKE 'concurrent-%' AND status='generated'"
            ).fetchone()[0]
            == 8
        )
    check_database(store.path)
    return {"writers": 8, "readers": 8, "cross_process_journal_writers_verified": False}


def lock_mode(root, mode):
    store, _, _ = fixture(root)
    # These pragmas change this synthetic database only.
    with closing(store._connect()) as configure:
        assert configure.execute(f"PRAGMA journal_mode={mode}").fetchone()[0] == mode.lower()
    with closing(store._connect()) as writer, closing(store._connect()) as contender:
        contender.execute("PRAGMA busy_timeout=50")
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("INSERT INTO audit(at,category,outcome) VALUES('synthetic','lock','hidden')")
        assert (
            contender.execute("SELECT count(*) FROM audit WHERE category='lock'").fetchone()[0] == 0
        )
        try:
            contender.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            assert exc.sqlite_errorcode == sqlite3.SQLITE_BUSY
        else:
            raise AssertionError("competing writer unexpectedly acquired reserved lock")
        writer.rollback()
        contender.execute("BEGIN IMMEDIATE")
        contender.rollback()
    check_database(store.path)
    return {"mode": mode, "busy_timeout_ms": 50, "committed_read_only": True}


def crash_mode(root, committed):
    store, memory, run = fixture(root)
    asyncio.run(put(store, memory, run))
    code = """
import os, sqlite3, sys
c = sqlite3.connect(sys.argv[1])
c.execute('PRAGMA synchronous=FULL')
c.execute('BEGIN IMMEDIATE')
c.execute("INSERT INTO audit(at,category,outcome) VALUES('synthetic','crash','receipt-lost')")
if sys.argv[2] == 'committed':
    c.commit()
os._exit(83)
"""
    result = subprocess.run(
        [sys.executable, "-c", code, str(store.path), "committed" if committed else "uncommitted"],
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 83
    with closing(store._connect()) as conn:
        assert conn.execute("SELECT count(*) FROM audit WHERE category='crash'").fetchone()[
            0
        ] == int(committed)
    check_database(store.path)
    return {"commit_before_exit": committed, "process_exit": 83, "physical_power_loss": False}


def wal_backup(root):
    store, memory, run = fixture(root)
    asyncio.run(put(store, memory, run))
    target = root / "备份 space.sqlite3"
    with closing(store._connect()) as keeper:
        assert keeper.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        keeper.execute(
            "INSERT INTO audit(at,category,outcome) VALUES('synthetic','wal','committed')"
        )
        keeper.commit()
        assert store.path.with_name(store.path.name + "-wal").exists()
        asyncio.run(store.backup(target))
        with closing(sqlite3.connect(target)) as snapshot:
            assert (
                snapshot.execute("SELECT outcome FROM audit WHERE category='wal'").fetchone()[0]
                == "committed"
            )
    check_database(target)
    return {"sqlite_backup_api": True, "committed_wal_included": True}


def managed_quarantine(root):
    store, memory, run = fixture(root)
    identifier = asyncio.run(put(store, memory, run))
    manager = RecoveryManager(store)
    backup = root / "登记 backup.sqlite3"
    manifest = asyncio.run(manager.backup(backup))
    assert manifest["schema"] == 9
    stale = copy.deepcopy(store.privacy_journal.checkpoint())
    assert asyncio.run(memory.delete(OWNER, PRIVATE, identifier))
    try:
        asyncio.run(
            manager.prepare_restore(backup, root / "stale.sqlite3", trusted_checkpoint=stale)
        )
    except RecoveryError:
        pass
    else:
        raise AssertionError("stale checkpoint accepted")
    checkpoint = copy.deepcopy(store.privacy_journal.checkpoint())
    candidate = root / "隔离 candidate.sqlite3"
    prepared = asyncio.run(
        manager.prepare_restore(backup, candidate, trusted_checkpoint=checkpoint)
    )
    assert prepared["quarantined"] is True and prepared["removed_memories"] == 1
    preflight = asyncio.run(manager.preflight_restore(prepared, trusted_checkpoint=checkpoint))
    assert preflight["activation_enabled"] is False
    assert preflight["requires_revalidation"] is True
    with closing(sqlite3.connect(candidate)) as conn:
        assert conn.execute("SELECT count(*) FROM memories").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM memory_fts").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM memory_revisions").fetchone()[0] == 0
        settings = json.loads(conn.execute("SELECT value FROM settings WHERE id=1").fetchone()[0])
        assert settings["enabled"] is False and settings["qq"]["enabled"] is False
    try:
        Storage(candidate)._initialize({})
    except RuntimeError as exc:
        assert "quarantined" in str(exc)
    else:
        raise AssertionError("quarantined candidate started")
    check_database(store.path)
    check_database(candidate)
    return {
        "stale_checkpoint_rejected": True,
        "deletion_replayed": True,
        "activation_enabled": False,
        "external_freshness_service_verified": False,
    }


def readonly_uri(root):
    store, _, _ = fixture(root)
    with closing(sqlite3.connect(store.path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        try:
            conn.execute("INSERT INTO audit(at,category,outcome) VALUES('synthetic','ro','denied')")
        except sqlite3.OperationalError as exc:
            assert exc.sqlite_errorcode == sqlite3.SQLITE_READONLY
        else:
            raise AssertionError("readonly connection wrote")
    check_database(store.path)
    return {"sqlite_uri_readonly": True, "windows_acl_verified": False}


def corrupt_copy(root):
    store, _, _ = fixture(root)
    candidate = root / "synthetic-corruption.sqlite3"
    asyncio.run(store.backup(candidate))
    # Only this newly allocated disposable backup is corrupted.
    with candidate.open("r+b") as stream:
        stream.write(b"SIMULATED CORRUPT HEADER" + b"\0" * 100)
    with closing(sqlite3.connect(candidate)) as conn:
        try:
            conn.execute("PRAGMA integrity_check").fetchall()
        except sqlite3.DatabaseError as exc:
            assert exc.sqlite_errorcode == sqlite3.SQLITE_NOTADB
        else:
            raise AssertionError("synthetically corrupt header accepted")
    check_database(store.path)
    return {"injection": "temporary_backup_header", "physical_media_fault_verified": False}


def sqlite_full(root):
    store, _, run = fixture(root)
    with closing(store._connect()) as conn:
        pages = conn.execute("PRAGMA page_count").fetchone()[0]
        assert conn.execute(f"PRAGMA max_page_count={pages}").fetchone()[0] == pages
        try:
            conn.execute(
                "INSERT INTO audit(at,category,outcome) VALUES('synthetic','full',?)",
                ("X" * (1024 * 1024),),
            )
            conn.commit()
        except sqlite3.OperationalError as exc:
            assert exc.sqlite_errorcode == sqlite3.SQLITE_FULL
            conn.rollback()
        else:
            raise AssertionError("SQLite page limit injection did not trigger SQLITE_FULL")
        assert conn.execute("SELECT count(*) FROM audit WHERE category='full'").fetchone()[0] == 0
        conn.execute("PRAGMA max_page_count=1073741823")
    assert store._claim("after-injected-full", PRIVATE, OWNER, run)
    check_database(store.path)
    return {"injection": "sqlite_max_page_count", "volume_filled": False}


def journal_enospc(root):
    store, _, _ = fixture(root)
    journal = store.privacy_journal
    before = journal.path.read_bytes()
    real_open = os.open

    def injected_open(path, flags, *args, **kwargs):
        if Path(path).parent == journal.path.parent and flags & os.O_EXCL:
            raise OSError(errno.ENOSPC, "synthetic ENOSPC")
        return real_open(path, flags, *args, **kwargs)

    with patch("nianqing.privacy_journal.os.open", side_effect=injected_open):
        try:
            journal.backup("0" * 64, schema=9)
        except JournalError:
            pass
        else:
            raise AssertionError("injected ENOSPC was accepted")
    assert journal.path.read_bytes() == before
    journal.verify(journal.checkpoint())
    check_database(store.path)
    return {"injection": "mock_temporary_journal_open_enospc", "volume_filled": False}


CASES = {
    "directory_fsync": directory_fsync,
    "sqlite_platform_basics": sqlite_platform_basics,
    "unicode_schema9": unicode_schema9,
    "concurrent_schema9": concurrent_schema9,
    "delete_lock": lambda root: lock_mode(root, "DELETE"),
    "wal_lock": lambda root: lock_mode(root, "WAL"),
    "uncommitted_process_exit": lambda root: crash_mode(root, False),
    "committed_process_exit": lambda root: crash_mode(root, True),
    "wal_backup": wal_backup,
    "managed_quarantine": managed_quarantine,
    "readonly_uri": readonly_uri,
    "corrupt_copy": corrupt_copy,
    "sqlite_full": sqlite_full,
    "journal_enospc": journal_enospc,
}


def run_case(name, root):
    started = time.monotonic()
    try:
        details = CASES[name](root)
        result = {"name": name, "status": "PASS", "details": details}
    except Exception as exc:
        # Keep evidence free of payloads, paths, usernames and arbitrary exception text.
        result = {"name": name, "status": "FAIL", "error_type": type(exc).__name__}
        if isinstance(exc, sqlite3.Error):
            result["sqlite_error"] = getattr(exc, "sqlite_errorname", "UNKNOWN")
        chain, seen = [], set()
        cause = exc
        while cause is not None and id(cause) not in seen:
            seen.add(id(cause))
            item = {"type": type(cause).__name__}
            for attribute in ("errno", "winerror"):
                value = getattr(cause, attribute, None)
                if isinstance(value, int):
                    item[attribute] = value
            chain.append(item)
            cause = cause.__cause__ or cause.__context__
        result["exception_chain"] = chain
    result["elapsed_seconds"] = round(time.monotonic() - started, 4)
    return result


def evidence_scope():
    windows = sys.platform == "win32"
    github = os.environ.get("GITHUB_ACTIONS") == "true"
    return {
        "executed_scope": "WINDOWS_CI" if windows and github else platform.system().upper(),
        "windows_ci": "EXECUTED" if windows and github else "NOT_RUN",
        "physical_windows_10": "NOT_VERIFIED",
        "physical_windows_11": "NOT_VERIFIED",
        "physical_portable_ssd": "NOT_VERIFIED",
        "physical_power_loss": "NOT_VERIFIED",
        "cross_device_freshness": "NOT_VERIFIED",
        "production_ready": False,
    }


def run_suite():
    results = []
    for name in CASES:
        with tempfile.TemporaryDirectory(prefix="nianqing-m4b4-portable-") as temporary:
            results.append(run_case(name, Path(temporary)))
    with closing(sqlite3.connect(":memory:")) as conn:
        options = [row[0] for row in conn.execute("PRAGMA compile_options")]
    return {
        "report_format": 1,
        "captured_at_utc": datetime.now(UTC).isoformat(),
        "baseline": "beb0f61bfa0255d69e31f9e9d9d2f59e5a352f8e",
        "schema": Storage.SCHEMA_VERSION,
        "python": platform.python_version(),
        "sqlite_runtime": sqlite3.sqlite_version,
        "sqlite_compile_options": options,
        "os": {"system": platform.system(), "release": platform.release()},
        "evidence": evidence_scope(),
        "synthetic_cases_passed": all(result["status"] == "PASS" for result in results),
        "cases": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="new JSON evidence report path")
    args = parser.parse_args()
    report = run_suite()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # Never overwrite an earlier evidence artifact.
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(
        json.dumps(
            {"synthetic_cases_passed": report["synthetic_cases_passed"], **report["evidence"]}
        )
    )
    return 0 if report["synthetic_cases_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
