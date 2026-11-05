"""Real SQLite restart observations: elapsed time never becomes invented activity."""

import asyncio
import json
import sqlite3
from datetime import UTC, datetime, timedelta, timezone
from zoneinfo import ZoneInfoNotFoundError

import pytest

from nianqing.storage import Storage
from nianqing.timeline import Timeline, to_utc

BEFORE = datetime(2026, 10, 31, 12, tzinfo=UTC)
NOW = BEFORE + timedelta(days=5)


@pytest.fixture
def store(tmp_path):
    """Isolate recovery transitions while retaining real SQLite FK/transactions."""
    repository = Storage(tmp_path / "state.sqlite3")
    conn = repository._connect()
    with conn:
        for statement in (
            "CREATE TABLE runs(id TEXT PRIMARY KEY,started_at TEXT NOT NULL,stopped_at TEXT)",
            "CREATE TABLE events(id TEXT PRIMARY KEY,scope TEXT NOT NULL,actor TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,run_id TEXT NOT NULL REFERENCES runs(id))",
            "CREATE TABLE audit(id INTEGER PRIMARY KEY,at TEXT NOT NULL,category TEXT NOT NULL,event_id TEXT,outcome TEXT NOT NULL)",
            "CREATE TABLE runtime_state(id INTEGER PRIMARY KEY CHECK(id=1),run_id TEXT REFERENCES runs(id),last_seen_at TEXT NOT NULL,stopped_at TEXT,halted INTEGER NOT NULL DEFAULT 0)",
            "CREATE TABLE recoveries(run_id TEXT PRIMARY KEY REFERENCES runs(id),previous_run TEXT,last_seen_at TEXT,resumed_at TEXT NOT NULL,gap_seconds REAL NOT NULL,expired_count INTEGER NOT NULL,interrupted_count INTEGER NOT NULL,paused_goals INTEGER NOT NULL)",
            "CREATE TABLE activities(id TEXT PRIMARY KEY,status TEXT NOT NULL,due_at TEXT NOT NULL,finished_at TEXT,result TEXT NOT NULL)",
            "CREATE TABLE goals(id TEXT PRIMARY KEY,status TEXT NOT NULL,due_at TEXT,updated_at TEXT NOT NULL,progress REAL NOT NULL)",
            "CREATE TABLE goal_history(id TEXT PRIMARY KEY,goal_id TEXT REFERENCES goals(id),event_id TEXT REFERENCES events(id),at TEXT NOT NULL,change TEXT NOT NULL)",
        ):
            conn.execute(statement)
    conn.close()
    return repository


def write(store, statement, arguments=()):
    conn = store._connect()
    try:
        with conn:
            conn.execute(statement, arguments)
    finally:
        conn.close()


def rows(store, table):
    conn = store._connect()
    try:
        return [dict(row) for row in conn.execute(f"SELECT * FROM {table}")]
    finally:
        conn.close()


def run(store, run_id="current", started_at=NOW, stopped_at=None):
    write(
        store,
        "INSERT INTO runs VALUES(?,?,?)",
        (run_id, started_at.isoformat(), stopped_at.isoformat() if stopped_at else None),
    )
    return run_id


def runtime(store, *, halted=0):
    run(store, "previous", BEFORE - timedelta(hours=2))
    write(
        store,
        "INSERT INTO runtime_state VALUES(1,'previous',?,NULL,?)",
        (BEFORE.isoformat(), halted),
    )
    run(store)


def activity(store, activity_id, status="pending", due_at=BEFORE):
    write(
        store,
        "INSERT INTO activities VALUES(?,?,?,NULL,'{}')",
        (activity_id, status, due_at.isoformat()),
    )


def goal(store, goal_id, status="in_progress", due_at=BEFORE, progress=0.4):
    write(
        store,
        "INSERT INTO goals VALUES(?,?,?,?,?)",
        (goal_id, status, due_at.isoformat() if due_at else None, BEFORE.isoformat(), progress),
    )


def test_utc_conversion_preserves_instant():
    local = datetime(2026, 11, 5, 20, tzinfo=timezone(timedelta(hours=8)))
    assert to_utc(local) == NOW
    assert to_utc(local).tzinfo is UTC


@pytest.mark.parametrize("value", [datetime(2026, 11, 5, 12), "2026-11-05T12:00:00", None])
def test_naive_or_non_datetime_never_gets_an_assumed_timezone(store, value):
    with pytest.raises(ValueError, match="aware"):
        to_utc(value)
    with pytest.raises(ValueError, match="aware"):
        Timeline(store).local_time(value)


def test_invalid_timezone_is_rejected(store):
    with pytest.raises(ZoneInfoNotFoundError):
        Timeline(store, timezone="Imaginary/NianQing")


def test_timezone_conversion_handles_dst_fold_without_changing_utc(store):
    timeline = Timeline(store, timezone="America/New_York")
    first = datetime(2026, 11, 1, 5, 30, tzinfo=UTC)
    second = first + timedelta(hours=1)
    first_local = timeline.local_time(first)
    second_local = timeline.local_time(second)
    assert first_local.hour == second_local.hour == 1
    assert first_local.fold == 0 and second_local.fold == 1
    assert to_utc(first_local) == first and to_utc(second_local) == second


async def test_first_start_has_no_invented_previous_experience(store):
    run(store)
    report = await Timeline(store, clock=lambda: NOW).recover("current")
    assert report.previous_run is None and report.last_seen_at is None
    assert report.gap_seconds == 0
    assert report.resumed_at == NOW and report.resumed_at.tzinfo is UTC
    assert report.expired_count == report.interrupted_count == report.paused_goals == 0
    assert rows(store, "events") == []
    assert rows(store, "activities") == []
    assert len(rows(store, "audit")) == 1


async def test_days_offline_expire_old_tasks_without_replay_or_fake_events(store):
    runtime(store)
    activity(store, "missed")
    activity(store, "due_now", due_at=NOW)
    activity(store, "unknown_result", status="running")
    activity(store, "future", due_at=NOW + timedelta(hours=2))
    activity(store, "completed", status="completed")
    report = await Timeline(store, clock=lambda: NOW).recover("current")
    assert report.previous_run == "previous"
    assert report.last_seen_at == BEFORE
    assert report.gap_seconds == timedelta(days=5).total_seconds()
    assert report.expired_count == 2 and report.interrupted_count == 1
    activities = {row["id"]: row for row in rows(store, "activities")}
    assert activities["missed"]["status"] == activities["due_now"]["status"] == "expired"
    assert activities["unknown_result"]["status"] == "interrupted"
    assert json.loads(activities["unknown_result"]["result"])["status"] == "unknown"
    assert activities["future"]["status"] == "pending"
    assert activities["future"]["finished_at"] is None
    assert activities["completed"]["result"] == "{}"
    assert rows(store, "events") == []


async def test_recovery_preserves_existing_chat_evidence(store):
    runtime(store)
    write(
        store,
        "INSERT INTO events VALUES('real_chat','private:1','qq:1','done',?,?,'previous')",
        (BEFORE.isoformat(), BEFORE.isoformat()),
    )
    original = rows(store, "events")
    await Timeline(store, clock=lambda: NOW).recover("current")
    assert rows(store, "events") == original


async def test_overdue_goals_pause_with_progress_and_actual_recovery_evidence(store):
    runtime(store)
    goal(store, "incomplete")
    goal(store, "pending", status="pending", progress=0)
    goal(store, "future", due_at=NOW + timedelta(days=1))
    goal(store, "undated", due_at=None)
    goal(store, "completed", status="completed", progress=1)
    goal(store, "already_paused", status="paused")
    report = await Timeline(store, clock=lambda: NOW).recover("current")
    assert report.paused_goals == 2
    goals = {row["id"]: row for row in rows(store, "goals")}
    assert goals["incomplete"]["status"] == "paused"
    assert goals["incomplete"]["progress"] == 0.4
    assert goals["future"]["status"] == goals["undated"]["status"] == "in_progress"
    assert goals["completed"]["status"] == "completed"
    history = rows(store, "goal_history")
    assert len(history) == 2
    assert all(row["event_id"] is None for row in history)
    assert all(json.loads(row["change"])["run_id"] == "current" for row in history)
    assert all(json.loads(row["change"])["reason"] == "restart_overdue" for row in history)
    assert rows(store, "events") == []


async def test_legacy_shutdown_time_excludes_the_new_run_start(store):
    run(store, "previous", BEFORE - timedelta(hours=2), BEFORE)
    run(store)
    report = await Timeline(store, clock=lambda: NOW).recover("current")
    assert report.last_seen_at == BEFORE
    assert report.gap_seconds == timedelta(days=5).total_seconds()


async def test_legacy_real_event_updates_are_used_before_shutdown(store):
    run(store, "previous", BEFORE - timedelta(hours=2))
    run(store)
    write(
        store,
        "INSERT INTO events VALUES('observed','private:1','qq:1','done',?,?,'previous')",
        ((BEFORE - timedelta(hours=1)).isoformat(), BEFORE.isoformat()),
    )
    report = await Timeline(store, clock=lambda: NOW).recover("current")
    assert report.last_seen_at == BEFORE


async def test_legacy_interrupted_bookkeeping_does_not_erase_the_offline_gap(store):
    run(store, "previous", BEFORE - timedelta(hours=2))
    run(store)
    write(
        store,
        "INSERT INTO events VALUES('interrupted','private:1','qq:1','interrupted',?,?,'previous')",
        (BEFORE.isoformat(), NOW.isoformat()),
    )
    report = await Timeline(store, clock=lambda: NOW).recover("current")
    assert report.last_seen_at == BEFORE
    assert report.gap_seconds == timedelta(days=5).total_seconds()


async def test_clock_going_backwards_never_creates_negative_elapsed_time(store):
    runtime(store)
    report = await Timeline(store, clock=lambda: BEFORE - timedelta(hours=1)).recover("current")
    assert report.gap_seconds == 0
    assert report.resumed_at == BEFORE - timedelta(hours=1)
    assert rows(store, "events") == []


async def test_new_process_is_current_even_if_system_clock_went_backwards(store):
    run(store, "previous", NOW)
    run(store, "current", BEFORE)
    report = await Timeline(store, clock=lambda: BEFORE).recover("current")
    assert report.previous_run == "previous" and report.last_seen_at == NOW
    assert report.gap_seconds == 0


async def test_legacy_previous_run_uses_actual_start_order_not_wall_clock_order(store):
    run(store, "older", NOW)
    run(store, "previous", BEFORE)
    run(store, "current", NOW + timedelta(hours=1))
    report = await Timeline(store, clock=lambda: NOW + timedelta(hours=1)).recover("current")
    assert report.previous_run == "previous" and report.last_seen_at == BEFORE


async def test_recover_twice_returns_saved_report_without_reapplying_changes(store):
    runtime(store)
    goal(store, "incomplete")
    activity(store, "missed")
    timeline = Timeline(store, clock=lambda: NOW)
    first = await timeline.recover("current")
    activity(store, "later_created", due_at=NOW + timedelta(minutes=1))
    original_history = rows(store, "goal_history")
    original_audit = rows(store, "audit")
    timeline.clock = lambda: NOW + timedelta(days=1)
    repeated = await timeline.recover("current")
    assert not first.idempotent and repeated.idempotent
    assert repeated.model_dump(exclude={"idempotent"}) == first.model_dump(exclude={"idempotent"})
    assert rows(store, "goal_history") == original_history
    assert rows(store, "audit") == original_audit
    assert (
        next(row for row in rows(store, "activities") if row["id"] == "later_created")["status"]
        == "pending"
    )


async def test_concurrent_recovery_uses_one_transactional_marker(store):
    runtime(store)
    activity(store, "missed")
    first, second = await asyncio.gather(
        Timeline(store, clock=lambda: NOW).recover("current"),
        Timeline(store, clock=lambda: NOW).recover("current"),
    )
    assert sorted([first.idempotent, second.idempotent]) == [False, True]
    assert len(rows(store, "recoveries")) == len(rows(store, "audit")) == 1


async def test_restart_keeps_emergency_halt_active(store):
    runtime(store, halted=1)
    await Timeline(store, clock=lambda: NOW).recover("current")
    assert rows(store, "runtime_state")[0]["halted"] == 1


async def test_touch_and_stop_observe_only_the_current_recovered_run(store):
    runtime(store)
    timeline = Timeline(store, clock=lambda: NOW)
    await timeline.recover("current")
    timeline.clock = lambda: NOW + timedelta(minutes=3)
    assert await timeline.touch("current") == NOW + timedelta(minutes=3)
    observed = rows(store, "runtime_state")[0]
    assert observed["last_seen_at"] == (NOW + timedelta(minutes=3)).isoformat()
    assert observed["stopped_at"] is None
    timeline.clock = lambda: NOW + timedelta(minutes=5)
    assert await timeline.stop("current") == NOW + timedelta(minutes=5)
    observed = rows(store, "runtime_state")[0]
    assert observed["stopped_at"] == observed["last_seen_at"]
    assert next(row for row in rows(store, "runs") if row["id"] == "current")["stopped_at"] is None
    timeline.clock = lambda: NOW + timedelta(minutes=6)
    assert await timeline.stop("current") == NOW + timedelta(minutes=5)
    with pytest.raises(ValueError, match="stopped"):
        await timeline.touch("current")


@pytest.mark.parametrize("operation", ["touch", "stop"])
async def test_stale_or_unknown_run_cannot_update_current_runtime(store, operation):
    runtime(store)
    timeline = Timeline(store, clock=lambda: NOW)
    await timeline.recover("current")
    original = rows(store, "runtime_state")
    for run_id in ("previous", "unknown"):
        with pytest.raises(ValueError, match="current"):
            await getattr(timeline, operation)(run_id)
    assert rows(store, "runtime_state") == original


async def test_time_cannot_be_touched_before_recovery(store):
    run(store)
    timeline = Timeline(store, clock=lambda: NOW)
    with pytest.raises(ValueError, match="current"):
        await timeline.touch("current")


async def test_stopped_run_ledger_cannot_observe_even_if_runtime_was_not_closed(store):
    run(store)
    timeline = Timeline(store, clock=lambda: NOW)
    await timeline.recover("current")
    write(store, "UPDATE runs SET stopped_at=? WHERE id='current'", (NOW.isoformat(),))
    with pytest.raises(ValueError, match="stopped"):
        await timeline.touch("current")


async def test_unknown_stopped_or_older_run_cannot_take_ownership(store):
    run(store, "stopped", BEFORE - timedelta(days=1), BEFORE)
    run(store, "stale", BEFORE)
    run(store)
    timeline = Timeline(store, clock=lambda: NOW)
    for run_id in ("unknown", "stopped", "stale"):
        with pytest.raises(ValueError):
            await timeline.recover(run_id)
    assert rows(store, "runtime_state") == rows(store, "recoveries") == []


async def test_recovery_failure_rolls_back_activity_goals_and_runtime_together(store):
    runtime(store, halted=1)
    goal(store, "incomplete")
    activity(store, "missed")
    activity(store, "running", status="running")
    write(
        store,
        "CREATE TRIGGER fail_history BEFORE INSERT ON goal_history BEGIN SELECT RAISE(ABORT,'simulated disk write failure'); END",
    )
    original = {name: rows(store, name) for name in ("runtime_state", "goals", "activities")}
    with pytest.raises(sqlite3.IntegrityError, match="simulated"):
        await Timeline(store, clock=lambda: NOW).recover("current")
    assert {name: rows(store, name) for name in original} == original
    assert rows(store, "recoveries") == rows(store, "goal_history") == rows(store, "audit") == []
    write(store, "DROP TRIGGER fail_history")
    report = await Timeline(store, clock=lambda: NOW).recover("current")
    assert report.expired_count == report.interrupted_count == report.paused_goals == 1


async def test_invalid_stored_timestamp_fails_closed_and_rolls_back(store):
    runtime(store)
    activity(store, "running", status="running")
    activity(store, "corrupt")
    write(store, "UPDATE activities SET due_at='2026-11-05T12:00:00' WHERE id='corrupt'")
    original = rows(store, "activities")
    with pytest.raises(ValueError, match="aware"):
        await Timeline(store, clock=lambda: NOW).recover("current")
    assert rows(store, "activities") == original
    assert rows(store, "recoveries") == []


async def test_naive_clock_is_rejected_before_any_database_change(store):
    run(store)
    with pytest.raises(ValueError, match="aware"):
        await Timeline(store, clock=lambda: NOW.replace(tzinfo=None)).recover("current")
    assert rows(store, "runtime_state") == rows(store, "recoveries") == rows(store, "audit") == []
