"""Real-world time and transactional restart recovery, without offline activities.

This module only records observations of the running process. Character background
or imagined daily life must never be supplied as runtime evidence. Waking and
executing activities remain the responsibility of the AstrBot-backed coordinator.
"""

import asyncio
import json
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field

from .storage import Storage


def to_utc(value: datetime) -> datetime:
    """Normalize an observed, timezone-aware instant; never guess its timezone."""
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("An aware real-world datetime is required")
    return value.astimezone(UTC)


def _instant(value: str) -> datetime:
    return to_utc(datetime.fromisoformat(value))


class RecoveryReport(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    previous_run: str | None
    last_seen_at: datetime | None
    resumed_at: datetime
    gap_seconds: float = Field(ge=0, allow_inf_nan=False)
    expired_count: int = Field(ge=0)
    interrupted_count: int = Field(ge=0)
    paused_goals: int = Field(ge=0)
    idempotent: bool = False


def _report(row: sqlite3.Row, *, idempotent: bool) -> RecoveryReport:
    return RecoveryReport(
        previous_run=row["previous_run"],
        last_seen_at=_instant(row["last_seen_at"]) if row["last_seen_at"] else None,
        resumed_at=_instant(row["resumed_at"]),
        gap_seconds=float(row["gap_seconds"]),
        expired_count=row["expired_count"],
        interrupted_count=row["interrupted_count"],
        paused_goals=row["paused_goals"],
        idempotent=idempotent,
    )


class Timeline:
    def __init__(
        self,
        store: Storage,
        timezone: str = "Asia/Shanghai",
        clock: Callable[[], datetime] | None = None,
    ):
        self.store = store
        self.timezone = ZoneInfo(timezone)
        self.clock = clock or (lambda: datetime.now(UTC))

    @staticmethod
    def to_utc(value: datetime) -> datetime:
        return to_utc(value)

    def local_time(self, value: datetime) -> datetime:
        return to_utc(value).astimezone(self.timezone)

    def _now(self) -> datetime:
        return to_utc(self.clock())

    @staticmethod
    def _legacy_previous(conn: sqlite3.Connection, run_id: str):
        """Use only observations from previous runs during a P3 database upgrade."""
        runs = conn.execute(
            "SELECT rowid AS sequence,* FROM runs WHERE id<>?", (run_id,)
        ).fetchall()
        if not runs:
            return None, None
        # Insertion order identifies process starts even if the system clock moved
        # backwards. Timestamp ordering could select the wrong previous process.
        previous = max(runs, key=lambda row: row["sequence"])
        observations = [_instant(previous["started_at"])]
        if previous["stopped_at"]:
            observations.append(_instant(previous["stopped_at"]))
        for event in conn.execute(
            "SELECT status,created_at,updated_at FROM events WHERE run_id=?", (previous["id"],)
        ):
            # Storage.initialize marks interrupted P3 events at startup. Their new
            # updated_at is recovery bookkeeping, not an observation before shutdown.
            observations.append(_instant(event["created_at"]))
            if event["status"] != "interrupted":
                observations.append(_instant(event["updated_at"]))
        return previous["id"], max(observations)

    def _recover(self, run_id: str) -> RecoveryReport:
        now = self._now()
        conn = self.store._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            run = conn.execute(
                "SELECT rowid AS sequence,* FROM runs WHERE id=?", (run_id,)
            ).fetchone()
            if run is None:
                raise ValueError("Recovery requires an existing run")
            saved = conn.execute("SELECT * FROM recoveries WHERE run_id=?", (run_id,)).fetchone()
            if saved is not None:
                report = _report(saved, idempotent=True)
                conn.commit()
                return report
            if run["stopped_at"] is not None:
                raise ValueError("A stopped run cannot resume")
            # A stale process cannot take back runtime ownership from a newer run.
            newer = conn.execute(
                "SELECT id FROM runs WHERE rowid>? LIMIT 1", (run["sequence"],)
            ).fetchone()
            if newer is not None:
                raise ValueError("A previous run cannot replace the current runtime")
            state = conn.execute("SELECT * FROM runtime_state WHERE id=1").fetchone()
            if state is not None:
                previous_run = state["run_id"]
                last_seen = _instant(state["last_seen_at"])
                if state["stopped_at"]:
                    last_seen = max(last_seen, _instant(state["stopped_at"]))
            else:
                previous_run, last_seen = self._legacy_previous(conn, run_id)
            gap = max(0.0, (now - last_seen).total_seconds()) if last_seen else 0.0
            stamp = now.isoformat()
            result = json.dumps(
                {"status": "not_executed", "reason": "startup_no_replay", "run_id": run_id},
                ensure_ascii=False,
            )
            interrupted_result = json.dumps(
                {"status": "unknown", "reason": "startup_no_replay", "run_id": run_id},
                ensure_ascii=False,
            )
            interrupted = conn.execute(
                "UPDATE activities SET status='interrupted',finished_at=?,result=? WHERE status='running'",
                (stamp, interrupted_result),
            ).rowcount
            expired = 0
            for activity in conn.execute(
                "SELECT id,due_at FROM activities WHERE status='pending'"
            ).fetchall():
                if _instant(activity["due_at"]) <= now:
                    expired += conn.execute(
                        "UPDATE activities SET status='expired',finished_at=?,result=? WHERE id=? AND status='pending'",
                        (stamp, result, activity["id"]),
                    ).rowcount
            paused = 0
            for goal in conn.execute(
                "SELECT * FROM goals WHERE status IN ('pending','in_progress') AND due_at IS NOT NULL"
            ).fetchall():
                if _instant(goal["due_at"]) <= now:
                    from .goals import GoalService
                    from .writer_sources import record_goal

                    # Only preserve a proof already validated before this real
                    # restart policy operation. Legacy rows remain unknown.
                    proven = conn.execute("PRAGMA user_version").fetchone()[
                        0
                    ] >= 9 and GoalService._visible(conn, goal)
                    history_id = uuid4().hex
                    paused += conn.execute(
                        "UPDATE goals SET status='paused',updated_at=? WHERE id=?",
                        (stamp, goal["id"]),
                    ).rowcount
                    conn.execute(
                        "INSERT INTO goal_history(id,goal_id,event_id,at,change) VALUES(?,?,NULL,?,?)",
                        (
                            history_id,
                            goal["id"],
                            stamp,
                            json.dumps(
                                {
                                    "status": "paused",
                                    "reason": "restart_overdue",
                                    "run_id": run_id,
                                    "previous_status": goal["status"],
                                },
                                ensure_ascii=False,
                            ),
                        ),
                    )
                    if proven:
                        record_goal(conn, goal["id"], history_id)
            conn.execute(
                "INSERT INTO runtime_state(id,run_id,last_seen_at,stopped_at,halted) VALUES(1,?,?,NULL,0) "
                "ON CONFLICT(id) DO UPDATE SET run_id=excluded.run_id,last_seen_at=excluded.last_seen_at,stopped_at=NULL",
                (run_id, stamp),
            )
            conn.execute(
                "INSERT INTO recoveries(run_id,previous_run,last_seen_at,resumed_at,gap_seconds,expired_count,interrupted_count,paused_goals) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (
                    run_id,
                    previous_run,
                    last_seen.isoformat() if last_seen else None,
                    stamp,
                    gap,
                    expired,
                    interrupted,
                    paused,
                ),
            )
            conn.execute(
                "INSERT INTO audit(at,category,outcome) VALUES(?,?,?)",
                (
                    stamp,
                    "time_recovery",
                    json.dumps(
                        {
                            "run_id": run_id,
                            "expired": expired,
                            "interrupted": interrupted,
                            "paused": paused,
                        },
                        ensure_ascii=False,
                    ),
                ),
            )
            saved = conn.execute("SELECT * FROM recoveries WHERE run_id=?", (run_id,)).fetchone()
            report = _report(saved, idempotent=False)
            conn.commit()
            return report
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    async def recover(self, run_id: str) -> RecoveryReport:
        return await asyncio.to_thread(self._recover, run_id)

    def _observe(self, run_id: str, *, stopped: bool) -> datetime:
        now = self._now()
        conn = self.store._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            state = conn.execute("SELECT * FROM runtime_state WHERE id=1").fetchone()
            if state is None or state["run_id"] != run_id:
                raise ValueError("Only the current recovered run can observe time")
            run = conn.execute("SELECT stopped_at FROM runs WHERE id=?", (run_id,)).fetchone()
            if run is None or (run["stopped_at"] is not None and state["stopped_at"] is None):
                raise ValueError("A stopped run cannot observe time")
            if state["stopped_at"] is not None:
                if stopped:
                    conn.commit()
                    return _instant(state["stopped_at"])
                raise ValueError("A stopped runtime cannot observe time")
            conn.execute(
                "UPDATE runtime_state SET last_seen_at=?,stopped_at=? WHERE id=1 AND run_id=?",
                (now.isoformat(), now.isoformat() if stopped else None, run_id),
            )
            conn.commit()
            return now
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    async def touch(self, run_id: str) -> datetime:
        return await asyncio.to_thread(self._observe, run_id, stopped=False)

    async def stop(self, run_id: str) -> datetime:
        """Record actual shutdown; Storage.stop separately closes the run ledger."""
        return await asyncio.to_thread(self._observe, run_id, stopped=True)
