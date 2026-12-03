"""Transactional SQLite state. Short operations run off the asyncio event loop."""

import asyncio
import json
import logging
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from . import dialogue_reads, memory_v2, memory_versions
from .chat_diagnostics import validate_snapshot
from .persistence import JournalPersistence, _JournalObservations


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


class Storage:
    SCHEMA_VERSION = 9

    def __init__(
        self,
        path: Path,
        *,
        privacy_journal_path: Path | None = None,
        persistence: JournalPersistence | None = None,
    ):
        self.path = path
        self.last_migration_backup: Path | None = None
        self.privacy_journal_path = privacy_journal_path or path.with_name(
            path.name + ".privacy.json"
        )
        self.persistence = persistence if persistence is not None else JournalPersistence()
        self._persistence_observations = _JournalObservations()
        self.persistence.check_journal_scope(self.privacy_journal_path)

    @classmethod
    def for_synthetic_test(cls, path: Path):
        return cls(path, persistence=JournalPersistence.for_synthetic_database(path))

    def persistence_report(self):
        return self.persistence.report(self._persistence_observations)

    @property
    def privacy_journal(self):
        from .privacy_journal import PrivacyJournal

        return PrivacyJournal(
            self.privacy_journal_path,
            persistence=self.persistence,
            _observations=self._persistence_observations,
        )

    def record_privacy(self, conn, ids, owner, action):
        from .privacy_registry import intent

        return intent(conn, self.privacy_journal, ids, owner, action)

    def complete_privacy(self, identifiers):
        from .privacy_journal import JournalError

        identifiers = [identifier for identifier in identifiers if identifier]
        if not identifiers:
            return
        conn = None
        try:
            conn = self._connect()
            conn.execute("BEGIN IMMEDIATE")
            for identifier in identifiers:
                try:
                    self.privacy_journal.complete(identifier)
                except (OSError, JournalError):
                    # The durable intent still prevents restoration. SQLite has
                    # committed; do not falsely report that the deletion failed.
                    logging.getLogger(__name__).warning("privacy_completion_pending")
            conn.commit()
        except (sqlite3.Error, OSError, JournalError):
            if conn is not None:
                conn.rollback()
            logging.getLogger(__name__).warning("privacy_completion_pending")
        finally:
            if conn is not None:
                conn.close()

    async def reconcile_privacy(self, event_id, *, trusted_checkpoint):
        """Explicit trusted administration; never auto-repair pending at startup."""
        from .privacy_reconciliation import PendingIntentReconciler

        return await PendingIntentReconciler(self).reconcile(
            event_id, trusted_checkpoint=trusted_checkpoint
        )

    def _connect(self) -> sqlite3.Connection:
        self.persistence.preflight_database(self.path)
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA synchronous=FULL")
        if conn.execute("PRAGMA user_version").fetchone()[0] > self.SCHEMA_VERSION:
            conn.close()
            raise RuntimeError("Database schema is newer than this plugin")
        return conn

    def _initialize(self, settings: dict) -> str:
        self.persistence.preflight_database(self.path)
        self.persistence.preflight_journal(self.privacy_journal_path)
        if self.path.with_name(self.path.name + ".restore-quarantine").exists():
            raise RuntimeError("Restored database is quarantined; activation is not implemented")
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            self.path.touch(mode=0o600, exist_ok=False)
        except FileExistsError:
            pass
        conn = self._connect()
        try:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > self.SCHEMA_VERSION:
                raise RuntimeError("Database schema is newer than this plugin")
            # A new empty database has no user data to back up. Existing databases
            # keep their journal mode while the pre-upgrade snapshot is taken.
            if version == 0:
                conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("BEGIN IMMEDIATE")
            # Serialize with other writers before backing up committed state through
            # a separate read connection; backing up this write connection can hang.
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > self.SCHEMA_VERSION:
                raise RuntimeError("Database schema is newer than this plugin")
            if 0 < version < self.SCHEMA_VERSION:
                self.last_migration_backup = self._backup_before_upgrade(version)
            if version == 0:
                for statement in (
                    "CREATE TABLE settings (id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL)",
                    "CREATE TABLE runs (id TEXT PRIMARY KEY, started_at TEXT NOT NULL, stopped_at TEXT)",
                    "CREATE TABLE events (id TEXT PRIMARY KEY, scope TEXT NOT NULL, actor TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, run_id TEXT NOT NULL REFERENCES runs(id))",
                    "CREATE INDEX events_scope_time ON events(scope, created_at)",
                    "CREATE TABLE audit (id INTEGER PRIMARY KEY, at TEXT NOT NULL, category TEXT NOT NULL, event_id TEXT, outcome TEXT NOT NULL)",
                    "CREATE INDEX audit_time ON audit(at)",
                ):
                    conn.execute(statement)
                conn.execute("PRAGMA user_version=1")
            if version < 2:
                for statement in (
                    "CREATE TABLE persons (id TEXT PRIMARY KEY, created_at TEXT NOT NULL)",
                    "CREATE TABLE memories (id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES persons(id), scope TEXT NOT NULL, origin_scope TEXT NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL, content TEXT NOT NULL, evidence TEXT NOT NULL, source_event TEXT NOT NULL REFERENCES events(id), confidence REAL NOT NULL, epistemic TEXT NOT NULL, occurred_at TEXT NOT NULL, updated_at TEXT NOT NULL, tokens TEXT NOT NULL, UNIQUE(owner,scope,kind,key))",
                    "CREATE INDEX memories_owner_scope ON memories(owner,scope,updated_at)",
                    "CREATE VIRTUAL TABLE memory_fts USING fts5(memory_id UNINDEXED,tokens,tokenize='unicode61')",
                    "CREATE TRIGGER memory_insert AFTER INSERT ON memories BEGIN INSERT INTO memory_fts(memory_id,tokens) VALUES(new.id,new.tokens); END",
                    "CREATE TRIGGER memory_delete AFTER DELETE ON memories BEGIN DELETE FROM memory_fts WHERE memory_id=old.id; END",
                    "CREATE TRIGGER memory_update AFTER UPDATE ON memories BEGIN DELETE FROM memory_fts WHERE memory_id=old.id; INSERT INTO memory_fts(memory_id,tokens) VALUES(new.id,new.tokens); END",
                    "CREATE TABLE memory_links (source_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE, derived_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE, PRIMARY KEY(source_id,derived_id))",
                    "CREATE TABLE dialogue (event_id TEXT PRIMARY KEY REFERENCES events(id), owner TEXT NOT NULL, scope TEXT NOT NULL, prompt TEXT NOT NULL, response TEXT NOT NULL, at TEXT NOT NULL)",
                    "CREATE INDEX dialogue_owner_scope ON dialogue(owner,scope,at)",
                    "CREATE TABLE memory_epochs (owner TEXT PRIMARY KEY, revision INTEGER NOT NULL)",
                    "CREATE TABLE persona (id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL)",
                    "CREATE TABLE persona_history (id TEXT PRIMARY KEY,layer TEXT NOT NULL,field TEXT NOT NULL,at TEXT NOT NULL,evidence TEXT NOT NULL)",
                ):
                    conn.execute(statement)
                conn.execute("PRAGMA user_version=2")
            if version < 3:
                for statement in (
                    "CREATE TABLE social_events (id TEXT PRIMARY KEY,event_id TEXT UNIQUE NOT NULL REFERENCES events(id),actor TEXT NOT NULL,scope TEXT NOT NULL,kind TEXT NOT NULL,emotion TEXT NOT NULL,intensity REAL NOT NULL,importance REAL NOT NULL,confidence REAL NOT NULL,occurred_at TEXT NOT NULL,memory_id TEXT REFERENCES memories(id) ON DELETE CASCADE,active INTEGER NOT NULL DEFAULT 1,revision_event TEXT REFERENCES events(id))",
                    "CREATE INDEX social_actor_time ON social_events(actor,occurred_at)",
                    "CREATE INDEX social_memory ON social_events(memory_id)",
                    "CREATE TABLE relationship_consents (actor TEXT PRIMARY KEY,scope TEXT NOT NULL,user_event TEXT REFERENCES events(id),character_event TEXT REFERENCES events(id),exclusive INTEGER NOT NULL DEFAULT 0,active INTEGER NOT NULL DEFAULT 0,ended_event TEXT REFERENCES events(id))",
                ):
                    conn.execute(statement)
                conn.execute("PRAGMA user_version=3")
            if version < 4:
                for statement in (
                    "CREATE TABLE goals(id TEXT PRIMARY KEY,owner TEXT NOT NULL,scope TEXT NOT NULL,level TEXT NOT NULL,parent_id TEXT REFERENCES goals(id),title TEXT NOT NULL,reason TEXT NOT NULL,priority INTEGER NOT NULL,interest TEXT NOT NULL,conditions TEXT NOT NULL,criteria TEXT NOT NULL,status TEXT NOT NULL,progress REAL NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,due_at TEXT,source_event TEXT NOT NULL REFERENCES events(id),evidence TEXT NOT NULL)",
                    "CREATE INDEX goals_owner_scope ON goals(owner,scope,status)",
                    "CREATE TABLE goal_history(id TEXT PRIMARY KEY,goal_id TEXT REFERENCES goals(id) ON DELETE CASCADE,event_id TEXT REFERENCES events(id),at TEXT NOT NULL,change TEXT NOT NULL)",
                    "CREATE TABLE activities(id TEXT PRIMARY KEY,owner TEXT NOT NULL,scope TEXT NOT NULL,kind TEXT NOT NULL,goal_id TEXT REFERENCES goals(id),status TEXT NOT NULL,planned_at TEXT NOT NULL,due_at TEXT NOT NULL,expires_at TEXT NOT NULL,started_at TEXT,finished_at TEXT,source_event TEXT REFERENCES events(id),evidence TEXT NOT NULL,payload TEXT NOT NULL,result TEXT NOT NULL,decision TEXT NOT NULL,dedup_key TEXT NOT NULL UNIQUE)",
                    "CREATE INDEX activities_due ON activities(status,due_at)",
                    "CREATE TABLE activity_decisions(id TEXT PRIMARY KEY,at TEXT NOT NULL,owner TEXT NOT NULL,scope TEXT NOT NULL,trigger TEXT NOT NULL,kind TEXT NOT NULL,reason TEXT NOT NULL,executed INTEGER NOT NULL,activity_id TEXT REFERENCES activities(id) ON DELETE CASCADE,event_id TEXT REFERENCES events(id),evidence TEXT NOT NULL)",
                    "CREATE TABLE activity_triggers(event_id TEXT PRIMARY KEY REFERENCES events(id),owner TEXT NOT NULL,scope TEXT NOT NULL,topic TEXT NOT NULL,memory_id TEXT REFERENCES memories(id) ON DELETE CASCADE,processed_at TEXT)",
                    "CREATE TABLE activity_budget(day TEXT PRIMARY KEY,actions INTEGER NOT NULL DEFAULT 0,model_calls INTEGER NOT NULL DEFAULT 0,last_wake_at TEXT)",
                    "CREATE TABLE runtime_state(id INTEGER PRIMARY KEY CHECK(id=1),run_id TEXT REFERENCES runs(id),last_seen_at TEXT NOT NULL,stopped_at TEXT,halted INTEGER NOT NULL DEFAULT 0)",
                    "CREATE TABLE recoveries(run_id TEXT PRIMARY KEY REFERENCES runs(id),previous_run TEXT,last_seen_at TEXT,resumed_at TEXT NOT NULL,gap_seconds REAL NOT NULL,expired_count INTEGER NOT NULL,interrupted_count INTEGER NOT NULL,paused_goals INTEGER NOT NULL)",
                ):
                    conn.execute(statement)
                conn.execute("PRAGMA user_version=4")
            if version < 5:
                for statement in (
                    "CREATE TABLE qq_contacts(platform_id TEXT NOT NULL,self_id TEXT NOT NULL,user_id TEXT NOT NULL,group_id TEXT NOT NULL DEFAULT '',actor TEXT NOT NULL,scope TEXT NOT NULL,known INTEGER NOT NULL DEFAULT 1,is_friend INTEGER NOT NULL DEFAULT 0,unanswered INTEGER NOT NULL DEFAULT 0,declined INTEGER NOT NULL DEFAULT 0,dnd INTEGER NOT NULL DEFAULT 0,blocked INTEGER NOT NULL DEFAULT 0,last_interaction_at TEXT,updated_at TEXT NOT NULL,PRIMARY KEY(platform_id,self_id,user_id,group_id))",
                    "CREATE TABLE qq_inbound(event_id TEXT PRIMARY KEY,kind TEXT NOT NULL,at TEXT NOT NULL)",
                    "CREATE TABLE qq_operations(id TEXT PRIMARY KEY,platform_id TEXT NOT NULL,self_id TEXT NOT NULL,user_id TEXT NOT NULL,group_id TEXT NOT NULL DEFAULT '',actor TEXT NOT NULL,scope TEXT NOT NULL,kind TEXT NOT NULL,status TEXT NOT NULL,payload TEXT NOT NULL,evidence TEXT NOT NULL,event_id TEXT,created_at TEXT NOT NULL,due_at TEXT NOT NULL,expires_at TEXT NOT NULL,started_at TEXT,finished_at TEXT,result TEXT NOT NULL,dedup_key TEXT NOT NULL UNIQUE)",
                    "CREATE INDEX qq_operations_due ON qq_operations(status,due_at)",
                    "CREATE INDEX qq_operations_target ON qq_operations(platform_id,self_id,user_id,group_id,started_at)",
                    "CREATE TABLE qq_requests(platform_id TEXT NOT NULL,self_id TEXT NOT NULL,flag TEXT NOT NULL,user_id TEXT NOT NULL,actor TEXT NOT NULL,scope TEXT NOT NULL,event_id TEXT NOT NULL,status TEXT NOT NULL,received_at TEXT NOT NULL,updated_at TEXT NOT NULL,PRIMARY KEY(platform_id,self_id,flag))",
                ):
                    conn.execute(statement)
                conn.execute("PRAGMA user_version=5")
            if version < 6:
                conn.execute(
                    "CREATE TABLE tool_calls(id TEXT PRIMARY KEY,event_id TEXT NOT NULL REFERENCES events(id),actor TEXT NOT NULL,scope TEXT NOT NULL,name TEXT NOT NULL,run_id TEXT NOT NULL REFERENCES runs(id),status TEXT NOT NULL,created_at TEXT NOT NULL,finished_at TEXT,outcome TEXT NOT NULL)"
                )
                conn.execute("CREATE INDEX tool_calls_time ON tool_calls(created_at,event_id)")
                conn.execute("PRAGMA user_version=6")
            if version < 7:
                memory_v2.install(conn)
                memory_v2.integrity_check(conn)
                conn.execute("PRAGMA user_version=7")
                conn.execute(
                    "INSERT INTO audit(at,category,outcome) VALUES(?,'schema_migration',?)",
                    (utc_now(), f"schema_{version}_to_7_integrity_verified"),
                )
            else:
                memory_v2.integrity_check(conn, check_capture_scope=version < 8)
            if version < 8:
                memory_versions.install(conn)
                conn.execute("PRAGMA user_version=8")
                conn.execute(
                    "INSERT INTO audit(at,category,outcome) VALUES(?,'schema_migration',?)",
                    (utc_now(), f"schema_{version}_to_8_provenance_verified"),
                )
            memory_v2.integrity_check(conn, check_capture_scope=False)
            memory_versions.integrity_check(conn)
            if version < 9:
                dialogue_reads.install(conn)
                conn.execute("PRAGMA user_version=9")
                conn.execute(
                    "INSERT INTO audit(at,category,outcome) VALUES(?,'schema_migration',?)",
                    (utc_now(), f"schema_{version}_to_9_read_ledger_verified"),
                )
            dialogue_reads.integrity_check(conn)
            from .privacy_registry import ensure

            ensure(conn, self.privacy_journal)
            from .privacy_reconciliation import verify_pending_commits

            verify_pending_commits(conn, self.privacy_journal)
            now = utc_now()
            interrupted = conn.execute("SELECT id FROM events WHERE status='processing'").fetchall()
            for row in interrupted:
                conn.execute(
                    "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
                    (now, "recovery", row["id"], "interrupted_no_replay"),
                )
            conn.execute(
                "UPDATE events SET status='interrupted', updated_at=? WHERE status='processing'",
                (now,),
            )
            conn.execute(
                "INSERT INTO settings(id,value) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET value=excluded.value",
                (json.dumps(settings, ensure_ascii=False),),
            )
            run_id = uuid4().hex
            conn.execute("INSERT INTO runs VALUES(?,?,NULL)", (run_id, now))
            conn.execute(
                "INSERT INTO audit(at,category,outcome) VALUES(?,?,?)",
                (now, "lifecycle", "started"),
            )
            conn.commit()
            return run_id
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    async def initialize(self, settings: dict) -> str:
        return await asyncio.to_thread(self._initialize, settings)

    @staticmethod
    def _check_database(conn):
        if [row[0] for row in conn.execute("PRAGMA integrity_check")] != ["ok"]:
            raise RuntimeError("Database integrity check failed")
        if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise RuntimeError("Database foreign key check failed")

    def _backup_before_upgrade(self, version: int) -> Path:
        destination = (
            self.path.parent
            / "backups"
            / (
                f"{self.path.stem}.schema-{version}.before-{self.SCHEMA_VERSION}.{uuid4().hex}.sqlite3"
            )
        )
        self._backup(destination)
        # The original stays write-locked and unmodified until verification succeeds.
        backup = sqlite3.connect(destination.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            self._check_database(backup)
            if backup.execute("PRAGMA user_version").fetchone()[0] != version:
                raise RuntimeError("Migration backup schema mismatch")
        finally:
            backup.close()
        return destination

    def _claim(self, event_id: str, scope: str, actor: str, run_id: str) -> bool:
        conn = self._connect()
        try:
            now = utc_now()
            with conn:
                cursor = conn.execute(
                    "INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,?,?)",
                    (event_id, scope, actor, "processing", now, now, run_id),
                )
                claimed = cursor.rowcount == 1
                conn.execute(
                    "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
                    (now, "message", event_id, "accepted" if claimed else "duplicate_suppressed"),
                )
            return claimed
        finally:
            conn.close()

    async def claim(self, event_id: str, scope: str, actor: str, run_id: str) -> bool:
        return await asyncio.to_thread(self._claim, event_id, scope, actor, run_id)

    def _finish(self, event_id: str, status: str, outcome: str, diagnostics=None) -> None:
        safe = validate_snapshot(diagnostics) if diagnostics is not None else None
        conn = self._connect()
        try:
            with conn:
                now = utc_now()
                conn.execute(
                    "UPDATE events SET status=?,updated_at=? WHERE id=? AND status='processing'",
                    (status, now, event_id),
                )
                if safe is not None:
                    conn.execute(
                        "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
                        (
                            now,
                            "model",
                            event_id,
                            json.dumps(
                                {"chat_failure_diagnostics_v1": safe},
                                sort_keys=True,
                                separators=(",", ":"),
                            ),
                        ),
                    )
                # Both rows are non-authoritative model observations. Do not
                # create a new authority-watermark category for diagnostics.
                # Keep the original terminal outcome last for existing readers;
                # metadata and event state commit or roll back together.
                conn.execute(
                    "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
                    (now, "model", event_id, outcome),
                )
        finally:
            conn.close()

    async def finish(self, event_id: str, status: str, outcome: str, *, diagnostics=None) -> None:
        await asyncio.to_thread(self._finish, event_id, status, outcome, diagnostics)

    def _stop(self, run_id: str) -> None:
        conn = self._connect()
        try:
            with conn:
                now = utc_now()
                conn.execute("UPDATE runs SET stopped_at=? WHERE id=?", (now, run_id))
                conn.execute(
                    "INSERT INTO audit(at,category,outcome) VALUES(?,?,?)",
                    (now, "lifecycle", "stopped"),
                )
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            conn.close()

    async def stop(self, run_id: str) -> None:
        await asyncio.to_thread(self._stop, run_id)

    def _backup(self, destination: Path) -> None:
        if destination.resolve() == self.path.resolve():
            raise ValueError("Backup destination must be new and different from the database")
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            destination.touch(mode=0o600, exist_ok=False)
        except FileExistsError:
            raise ValueError("Backup destination already exists") from None
        try:
            source = self._connect()
            try:
                target = sqlite3.connect(destination)
                try:
                    source.backup(target)
                finally:
                    target.close()
            finally:
                source.close()
        except BaseException:
            destination.unlink(missing_ok=True)
            raise

    async def backup(self, destination: Path) -> None:
        """Make a consistent online backup, including committed WAL data."""
        await asyncio.to_thread(self._backup, destination)
