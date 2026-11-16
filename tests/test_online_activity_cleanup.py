"""Online queue-only provenance must reach real completed outputs and goals."""

import json
import sqlite3

import pytest
from test_activity import OWNER, PRIVATE
from test_activity import runtime as runtime

from nianqing.activity import ActivityProposal
from nianqing.goals import GoalDraft

PRIVATE_PLAN = "私有星图后续计划"


async def completed_without_explicit_evidence(runtime):
    _, memories = await runtime.seed()
    root = memories[0]["id"]
    identifier = await runtime.chat.activity.enqueue(
        OWNER, PRIVATE, ActivityProposal(kind="review", reason="只回顾已授权资料。")
    )
    # Simulate a caller omitting citations while retaining the actual server
    # read capsule. The executor really runs and creates its normal experience.
    with runtime.chat.store._connect() as conn:
        row = conn.execute("SELECT payload FROM activities WHERE id=?", (identifier,)).fetchone()
        payload = json.loads(row["payload"])
        payload["evidence_ids"] = []
        conn.execute(
            "UPDATE activities SET evidence='[]',payload=? WHERE id=?",
            (json.dumps(payload), identifier),
        )
    assert (await runtime.chat.activity._execute(identifier))["status"] == "completed"
    (activity,) = runtime.rows("SELECT * FROM activities WHERE id=?", (identifier,))
    (experience,) = runtime.rows(
        "SELECT * FROM memories WHERE source_event=?", (activity["source_event"],)
    )
    assert not runtime.rows("SELECT * FROM memory_links WHERE derived_id=?", (experience["id"],))
    return root, activity, experience


async def goal(runtime, source_event):
    return await runtime.chat.goals.create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="short_term",
            title=PRIVATE_PLAN,
            reason="根据刚才的活动形成。",
            criteria="核对真实来源",
        ),
        source_event,
    )


async def test_privacy_erases_completed_capsule_only_outputs_and_new_goal_bodies(runtime):
    root, activity, experience = await completed_without_explicit_evidence(runtime)
    created = await goal(runtime, activity["source_event"])

    assert await runtime.chat.memory.delete(OWNER, PRIVATE, root)

    assert not runtime.rows("SELECT * FROM memories WHERE id=?", (experience["id"],))
    assert not runtime.rows("SELECT * FROM goals WHERE id=?", (created.id,))
    assert not runtime.rows("SELECT * FROM goal_history WHERE goal_id=?", (created.id,))
    assert PRIVATE_PLAN not in json.dumps(runtime.rows("SELECT * FROM goals"), ensure_ascii=False)
    remaining = runtime.rows("SELECT * FROM activities WHERE id=?", (activity["id"],))
    assert remaining[0]["status"] == "completed"
    assert remaining[0]["payload"] == "{}" and remaining[0]["evidence"] == "[]"


async def test_correction_cancels_new_goal_but_retains_actual_completed_experience(runtime):
    root, activity, experience = await completed_without_explicit_evidence(runtime)
    created = await goal(runtime, activity["source_event"])
    runtime.chat.store._claim("correct-source", PRIVATE, OWNER, runtime.chat.run_id)
    runtime.chat.store._finish("correct-source", "generated", "synthetic_fixture")

    assert await runtime.chat.memory.correct(
        OWNER, PRIVATE, root, "我只对海洋学感兴趣", "correct-source", "我只对海洋学感兴趣"
    )

    (retained,) = runtime.rows("SELECT * FROM goals WHERE id=?", (created.id,))
    assert retained["status"] == "cancelled" and retained["progress"] == 0
    assert retained["title"] == PRIVATE_PLAN
    assert runtime.rows("SELECT * FROM memories WHERE id=?", (experience["id"],))
    assert not any(goal.id == created.id for goal in await runtime.chat.goals.list(OWNER, PRIVATE))


async def test_privacy_redacts_explanation_without_replaying_independent_goal_progress(runtime):
    root, activity, _ = await completed_without_explicit_evidence(runtime)
    runtime.chat.store._claim("independent-goal", PRIVATE, OWNER, runtime.chat.run_id)
    runtime.chat.store._finish("independent-goal", "generated", "synthetic_fixture")
    independent = await goal(runtime, "independent-goal")
    assert await runtime.chat.goals.transition(
        independent.id,
        OWNER,
        PRIVATE,
        "in_progress",
        activity["source_event"],
        progress=0.25,
        reason="不应保留的私人更新说明",
    )

    assert await runtime.chat.memory.delete(OWNER, PRIVATE, root)

    (current,) = runtime.rows("SELECT * FROM goals WHERE id=?", (independent.id,))
    assert current["progress"] == 0.25 and current["status"] == "in_progress"
    assert current["title"] == PRIVATE_PLAN
    changes = runtime.rows("SELECT * FROM goal_history WHERE goal_id=?", (independent.id,))
    assert "不应保留的私人更新说明" not in json.dumps(changes, ensure_ascii=False)
    assert any(json.loads(change["change"]) == {"action": "source_removed"} for change in changes)


async def test_private_goal_cleanup_failure_rolls_back_completed_provenance_and_bodies(runtime):
    root, activity, experience = await completed_without_explicit_evidence(runtime)
    created = await goal(runtime, activity["source_event"])
    before = {
        name: runtime.rows(f"SELECT * FROM {name}")
        for name in (
            "memories",
            "goals",
            "goal_history",
            "activities",
            "dialogue_read_receipts",
            "audit",
        )
    }
    with runtime.chat.store._connect() as conn:
        conn.execute(
            "CREATE TRIGGER reject_private_goal BEFORE DELETE ON goals BEGIN SELECT RAISE(ABORT,'synthetic_goal_failure'); END"
        )
    with pytest.raises(sqlite3.IntegrityError, match="synthetic_goal_failure"):
        await runtime.chat.memory.delete(OWNER, PRIVATE, root)
    assert {name: runtime.rows(f"SELECT * FROM {name}") for name in before} == before
    assert runtime.rows("SELECT * FROM goals WHERE id=?", (created.id,))
    assert runtime.rows("SELECT * FROM memories WHERE id=?", (experience["id"],))
