"""Transactional SQLite state. Short operations run off the asyncio event loop."""

import asyncio
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


class Storage:
    SCHEMA_VERSION = 3

    def __init__(self, path: Path):
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA synchronous=FULL")
        return conn

    def _initialize(self, settings: dict) -> str:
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
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("BEGIN IMMEDIATE")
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

    def _finish(self, event_id: str, status: str, outcome: str) -> None:
        conn = self._connect()
        try:
            with conn:
                now = utc_now()
                conn.execute(
                    "UPDATE events SET status=?,updated_at=? WHERE id=? AND status='processing'",
                    (status, now, event_id),
                )
                conn.execute(
                    "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
                    (now, "model", event_id, outcome),
                )
        finally:
            conn.close()

    async def finish(self, event_id: str, status: str, outcome: str) -> None:
        await asyncio.to_thread(self._finish, event_id, status, outcome)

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
