"""Goal domain checks against real SQLite, without a QQ account or model provider."""

import json
from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from nianqing.goals import GoalDraft, GoalService
from nianqing.storage import Storage

OWNER = "qq:123"
SCOPE = "private:123"
NOW = datetime(2026, 11, 5, 8, tzinfo=UTC)


@pytest.fixture
def goals(tmp_path):
    store = Storage(tmp_path / "goals.sqlite3")
    # Migration and framework integration are checked separately; use the same SQL contract.
    conn = store._connect()
    try:
        conn.executescript(
            "CREATE TABLE events(id TEXT PRIMARY KEY,actor TEXT NOT NULL,scope TEXT NOT NULL,status TEXT NOT NULL);"
            "CREATE TABLE memories(id TEXT PRIMARY KEY,owner TEXT NOT NULL,scope TEXT NOT NULL,epistemic TEXT NOT NULL,source_event TEXT NOT NULL REFERENCES events(id));"
            "CREATE TABLE goals(id TEXT PRIMARY KEY,owner TEXT NOT NULL,scope TEXT NOT NULL,level TEXT NOT NULL,parent_id TEXT REFERENCES goals(id),title TEXT NOT NULL,reason TEXT NOT NULL,priority INTEGER NOT NULL,interest TEXT NOT NULL,conditions TEXT NOT NULL,criteria TEXT NOT NULL,status TEXT NOT NULL,progress REAL NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,due_at TEXT,source_event TEXT NOT NULL REFERENCES events(id),evidence TEXT NOT NULL);"
            "CREATE TABLE goal_history(id TEXT PRIMARY KEY,goal_id TEXT NOT NULL REFERENCES goals(id) ON DELETE CASCADE,event_id TEXT NOT NULL REFERENCES events(id),at TEXT NOT NULL,change TEXT NOT NULL);"
        )
        conn.execute("INSERT INTO events VALUES(?,?,?,'generated')", ("source", OWNER, SCOPE))
        conn.commit()
    finally:
        conn.close()
    return GoalService(store, clock=lambda: NOW)


def event(goals, identifier, *, owner=OWNER, scope=SCOPE, status="generated"):
    conn = goals.store._connect()
    try:
        with conn:
            conn.execute("INSERT INTO events VALUES(?,?,?,?)", (identifier, owner, scope, status))
    finally:
        conn.close()


def memory(
    goals,
    identifier="memory",
    *,
    owner=OWNER,
    scope=SCOPE,
    epistemic="reported",
    status="generated",
):
    source = f"event-{identifier}"
    event(goals, source, owner=owner, scope=scope, status=status)
    conn = goals.store._connect()
    try:
        with conn:
            conn.execute(
                "INSERT INTO memories VALUES(?,?,?,?,?)",
                (identifier, owner, scope, epistemic, source),
            )
    finally:
        conn.close()


def draft(**changes):
    return GoalDraft.model_validate(
        {
            "level": "long_term",
            "title": "学习天文学",
            "reason": "真实交流激发了兴趣",
            "criteria": "通过有来源的资料回答三个相关问题",
            **changes,
        }
    )


async def test_create_persisted_four_level_hierarchy_and_restore(goals):
    parent = None
    results = []
    for level in ("long_term", "stage", "short_term", "immediate"):
        result = await goals.create(OWNER, SCOPE, draft(level=level, parent_id=parent), "source")
        results.append(result)
        parent = result.id
    assert [goal.level for goal in results] == ["long_term", "stage", "short_term", "immediate"]
    assert results[0].parent_id is None
    assert results[3].parent_id == results[2].id
    restarted = GoalService(Storage(goals.store.path))
    assert await restarted.get(results[3].id, OWNER, SCOPE) == results[3]
    assert len(await restarted.list(OWNER, SCOPE)) == 4


async def test_source_must_be_completed_real_event_in_exact_context(goals):
    for identifier, options in (
        ("other-owner", {"owner": "qq:456"}),
        ("other-scope", {"scope": "group:1"}),
        ("processing", {"status": "processing"}),
        ("failed", {"status": "model_failed"}),
    ):
        event(goals, identifier, **options)
        with pytest.raises(ValueError, match="completed event"):
            await goals.create(OWNER, SCOPE, draft(), identifier)
    with pytest.raises(ValueError, match="completed event"):
        await goals.create(OWNER, SCOPE, draft(), "invented")
    assert await goals.list(OWNER, SCOPE) == []


@pytest.mark.parametrize(
    "changes",
    [
        {"owner": "qq:456"},
        {"scope": "group:1"},
        {"epistemic": "fictional"},
        {"epistemic": "inferred"},
        {"status": "processing"},
    ],
)
async def test_evidence_rejects_private_foreign_fictional_and_unfinished_sources(goals, changes):
    memory(goals, **changes)
    with pytest.raises(ValueError, match="evidence"):
        await goals.create(OWNER, SCOPE, draft(evidence_ids=["memory"]), "source")


async def test_authorized_shared_memory_is_usable_but_goal_scope_remains_private(goals):
    memory(goals, scope="@shared")
    result = await goals.create(
        OWNER, SCOPE, draft(evidence_ids=["memory"], conditions=["has_evidence"]), "source"
    )
    assert result.evidence_ids == ["memory"]
    assert await goals.get(result.id, OWNER, "group:1") is None
    assert await goals.get(result.id, "qq:456", SCOPE) is None
    assert await goals.list(OWNER, "group:1") == []
    assert await goals.list("qq:456", SCOPE) == []


async def test_missing_or_empty_required_evidence_rejected(goals):
    for values in ({"evidence_ids": ["missing"]}, {"conditions": ["has_evidence"]}):
        with pytest.raises(ValueError, match="evidence"):
            await goals.create(OWNER, SCOPE, draft(**values), "source")


async def test_active_proposals_and_same_source_are_idempotent(goals):
    initial = await goals.create(OWNER, SCOPE, draft(title="Study Stars"), "source")
    event(goals, "second")
    assert (await goals.create(OWNER, SCOPE, draft(title="study stars"), "second")).id == initial.id
    assert await goals.transition(initial.id, OWNER, SCOPE, "cancelled", "second")
    assert (
        await goals.create(OWNER, SCOPE, draft(title="study stars"), "source")
    ).status == "cancelled"
    conn = goals.store._connect()
    try:
        assert conn.execute("SELECT COUNT(*) FROM goals").fetchone()[0] == 1
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM goal_history WHERE change LIKE '%created%'"
            ).fetchone()[0]
            == 1
        )
    finally:
        conn.close()


async def test_parent_requires_adjacent_level_same_owner_scope_and_active_state(goals):
    parent = await goals.create(OWNER, SCOPE, draft(), "source")
    for level, parent_id in (
        ("short_term", parent.id),
        ("long_term", parent.id),
        ("stage", "missing"),
    ):
        with pytest.raises(ValueError, match="parent"):
            await goals.create(OWNER, SCOPE, draft(level=level, parent_id=parent_id), "source")
    event(goals, "other-scope", scope="group:1")
    with pytest.raises(ValueError, match="parent"):
        await goals.create(
            OWNER, "group:1", draft(level="stage", parent_id=parent.id), "other-scope"
        )
    assert await goals.transition(parent.id, OWNER, SCOPE, "paused", "source")
    with pytest.raises(ValueError, match="parent"):
        await goals.create(OWNER, SCOPE, draft(level="stage", parent_id=parent.id), "source")


async def test_progress_is_monotonic_and_completion_requires_executor_verification(goals):
    goal = await goals.create(OWNER, SCOPE, draft(), "source")
    assert await goals.transition(goal.id, OWNER, SCOPE, "in_progress", "source", progress=0.4)
    assert not await goals.transition(goal.id, OWNER, SCOPE, "in_progress", "source", progress=0.2)
    assert not await goals.transition(goal.id, OWNER, SCOPE, "completed", "source", progress=1)
    assert not await goals.transition(
        goal.id, OWNER, SCOPE, "completed", "source", progress=0.9, verified=True
    )
    assert not await goals.transition(
        goal.id, OWNER, SCOPE, "completed", "source", progress=1, verified="yes"
    )
    assert await goals.transition(
        goal.id, OWNER, SCOPE, "completed", "source", progress=1, verified=True
    )
    assert not await goals.transition(goal.id, OWNER, SCOPE, "in_progress", "source")
    assert await goals.list(OWNER, SCOPE) == []
    assert (await goals.list(OWNER, SCOPE, include_closed=True))[0].progress == 1


@pytest.mark.parametrize("progress", [True, -0.1, 1.1, float("nan"), float("inf"), "0.5"])
async def test_untrusted_invalid_progress_cannot_change_state(goals, progress):
    initial = await goals.create(OWNER, SCOPE, draft(), "source")
    assert not await goals.transition(
        initial.id, OWNER, SCOPE, "in_progress", "source", progress=progress
    )
    assert await goals.get(initial.id, OWNER, SCOPE) == initial


async def test_pause_and_cancel_cascade_without_implicit_resume(goals):
    parent = await goals.create(OWNER, SCOPE, draft(), "source")
    child = await goals.create(OWNER, SCOPE, draft(level="stage", parent_id=parent.id), "source")
    leaf = await goals.create(OWNER, SCOPE, draft(level="short_term", parent_id=child.id), "source")
    assert await goals.transition(parent.id, OWNER, SCOPE, "paused", "source")
    assert (await goals.get(leaf.id, OWNER, SCOPE)).status == "paused"
    assert not await goals.transition(child.id, OWNER, SCOPE, "in_progress", "source")
    assert not await goals.transition(parent.id, OWNER, SCOPE, "in_progress", "source")
    event(goals, "resume")
    assert await goals.transition(parent.id, OWNER, SCOPE, "in_progress", "resume")
    assert (await goals.get(child.id, OWNER, SCOPE)).status == "paused"
    assert await goals.transition(child.id, OWNER, SCOPE, "in_progress", "resume")
    assert await goals.transition(parent.id, OWNER, SCOPE, "cancelled", "source")
    assert (await goals.get(leaf.id, OWNER, SCOPE)).status == "cancelled"
    assert not await goals.transition(leaf.id, OWNER, SCOPE, "in_progress", "source")


async def test_transition_has_source_validation_and_records_public_rationale_only(goals):
    goal = await goals.create(OWNER, SCOPE, draft(), "source")
    event(goals, "foreign", owner="qq:456")
    assert not await goals.transition(goal.id, OWNER, SCOPE, "paused", "foreign")
    assert not await goals.transition(goal.id, OWNER, "group:1", "paused", "source")
    assert await goals.transition(
        goal.id, OWNER, SCOPE, "paused", "source", reason="等待经过授权的资料工具"
    )
    assert not await goals.transition(goal.id, OWNER, SCOPE, "paused", "source", reason="重复")
    conn = goals.store._connect()
    try:
        rows = conn.execute("SELECT * FROM goal_history ORDER BY rowid").fetchall()
        assert len(rows) == 2
        assert rows[-1]["event_id"] == "source"
        assert rows[-1]["at"] == NOW.isoformat()
        assert json.loads(rows[-1]["change"]) == {
            "action": "transition",
            "from": "pending",
            "to": "paused",
            "progress": 0.0,
            "reason": "等待经过授权的资料工具",
            "verified_completion": False,
        }
    finally:
        conn.close()


async def test_revisions_bounded_and_cannot_modify_identity_hierarchy_or_completed_state(goals):
    goal = await goals.create(OWNER, SCOPE, draft(), "source")
    assert await goals.revise(
        goal.id, OWNER, SCOPE, "source", {"priority": 80, "reason": "近期有可靠资料可参考"}
    )
    assert (await goals.get(goal.id, OWNER, SCOPE)).priority == 80
    for changes in (
        {"level": "immediate"},
        {"parent_id": "new"},
        {"owner": "qq:456"},
        {"progress": 1},
        {"priority": 101},
        {"conditions": ["send_message"]},
    ):
        assert not await goals.revise(goal.id, OWNER, SCOPE, "source", changes)
    assert not await goals.revise(goal.id, OWNER, SCOPE, "missing", {"priority": 10})
    assert await goals.transition(
        goal.id, OWNER, SCOPE, "completed", "source", progress=1, verified=True
    )
    assert not await goals.revise(goal.id, OWNER, SCOPE, "source", {"priority": 10})


async def test_revised_name_cannot_create_duplicate(goals):
    first = await goals.create(OWNER, SCOPE, draft(title="研究行星"), "source")
    second = await goals.create(OWNER, SCOPE, draft(title="研究恒星"), "source")
    assert not await goals.revise(second.id, OWNER, SCOPE, "source", {"title": first.title})


async def test_deleted_evidence_cannot_be_recalled_or_used_to_resume_goal(goals):
    memory(goals)
    goal = await goals.create(OWNER, SCOPE, draft(evidence_ids=["memory"]), "source")
    conn = goals.store._connect()
    try:
        with conn:
            conn.execute("DELETE FROM memories WHERE id='memory'")
    finally:
        conn.close()
    assert await goals.get(goal.id, OWNER, SCOPE) is None
    assert await goals.list(OWNER, SCOPE, include_closed=True) == []
    assert not await goals.transition(goal.id, OWNER, SCOPE, "in_progress", "source")
    assert not await goals.revise(goal.id, OWNER, SCOPE, "source", {"priority": 60})


async def test_revoked_sharing_cannot_become_cross_scope_goal_content(goals):
    memory(goals, scope="@shared")
    goal = await goals.create(OWNER, SCOPE, draft(evidence_ids=["memory"]), "source")
    conn = goals.store._connect()
    try:
        with conn:
            conn.execute("UPDATE memories SET scope='group:2' WHERE id='memory'")
    finally:
        conn.close()
    assert await goals.get(goal.id, OWNER, SCOPE) is None
    assert await goals.list(OWNER, SCOPE, include_closed=True) == []


async def test_timezone_conversion_and_expired_goals_do_not_run_or_invent_progress(goals):
    local = datetime(2026, 11, 5, 16, tzinfo=timezone(timedelta(hours=8)))
    goal = await goals.create(OWNER, SCOPE, draft(due_at=local - timedelta(days=4)), "source")
    assert goal.due_at == NOW - timedelta(days=4)
    assert goal.due_at.tzinfo == UTC
    restarted = GoalService(Storage(goals.store.path), clock=lambda: NOW + timedelta(days=7))
    assert await restarted.get(goal.id, OWNER, SCOPE) == goal
    assert goal.status == "pending" and goal.progress == 0
    # The activity engine decides whether to pause or replan; loading never executes goals.


@pytest.mark.parametrize(
    "values",
    [
        {"priority": True},
        {"priority": 101},
        {"level": "unknown"},
        {"title": " "},
        {"due_at": datetime(2026, 11, 5)},
        {"evidence_ids": [str(i) for i in range(17)]},
        {"conditions": ["delete_friend"]},
        {"hidden_reasoning": "not stored"},
    ],
)
def test_proposals_are_strict_and_bounded(values):
    with pytest.raises(ValidationError):
        draft(**values)


async def test_invalid_clock_transaction_rolls_back_atomically(goals):
    goals.clock = lambda: datetime(2026, 11, 5)
    with pytest.raises(ValueError, match="timezone"):
        await goals.create(OWNER, SCOPE, draft(), "source")
    conn = goals.store._connect()
    try:
        assert conn.execute("SELECT COUNT(*) FROM goals").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM goal_history").fetchone()[0] == 0
    finally:
        conn.close()
