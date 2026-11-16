"""Activity provenance is metadata in the existing Schema 9 queue payload."""

import json

import pytest
from test_activity import OWNER, PRIVATE
from test_activity import runtime as runtime

from nianqing import queued_reads
from nianqing.activity import ActivityProposal
from nianqing.goals import GoalDraft


async def scheduled(runtime):
    event, memories = await runtime.seed()
    snapshot = await runtime.chat.activity.context(OWNER, PRIVATE)
    identifier = await runtime.chat.activity.enqueue(
        OWNER,
        PRIVATE,
        ActivityProposal(kind="review", reason="仅根据授权来源回顾。"),
        source_event=event,
        read_context=snapshot.recalled,
    )
    return event, memories, identifier


async def test_activity_persists_exact_receipt_but_preserves_strict_business_model(runtime):
    _event, memories, identifier = await scheduled(runtime)
    (row,) = runtime.rows("SELECT * FROM activities WHERE id=?", (identifier,))
    capsule = json.loads(row["payload"])[queued_reads.KEY]
    assert {entry[0] for entry in capsule["memories"]} >= {memory["id"] for memory in memories}
    assert "recall_state" not in row["payload"] and "memory_prompt" not in row["payload"]
    assert ActivityProposal.model_validate(queued_reads.body(row["payload"])).kind == "review"
    assert (await runtime.chat.activity._execute(identifier))["status"] == "completed"


async def test_activity_source_failure_after_queueing_blocks_claim_and_mutation(runtime):
    event, _memories, identifier = await scheduled(runtime)
    before = runtime.rows("SELECT * FROM persona"), runtime.rows("SELECT * FROM goals")
    with runtime.chat.store._connect() as conn:
        conn.execute("UPDATE events SET status='failed' WHERE id=?", (event,))
    assert (await runtime.chat.activity._execute(identifier))["status"] == "deferred"
    assert (
        runtime.rows("SELECT status FROM activities WHERE id=?", (identifier,))[0]["status"]
        == "cancelled"
    )
    assert (runtime.rows("SELECT * FROM persona"), runtime.rows("SELECT * FROM goals")) == before


async def test_legacy_activity_is_not_resigned_with_fresh_snapshot(runtime):
    _event, _memories, identifier = await scheduled(runtime)
    with runtime.chat.store._connect() as conn:
        conn.execute(
            "UPDATE activities SET payload=? WHERE id=?",
            (
                ActivityProposal(kind="review", reason="旧任务没有读取凭据。 ").model_dump_json(),
                identifier,
            ),
        )
    assert (await runtime.chat.activity._execute(identifier))["status"] == "deferred"
    assert (
        runtime.rows("SELECT status FROM activities WHERE id=?", (identifier,))[0]["status"]
        == "cancelled"
    )


@pytest.mark.parametrize("state", ["pending", "running", "completed"])
async def test_private_activity_redaction_covers_payload_result_and_decision(runtime, state):
    event, memories, identifier = await scheduled(runtime)
    with runtime.chat.store._connect() as conn:
        conn.execute(
            "UPDATE activities SET status=?,decision='私人决策正文',result=? WHERE id=?",
            (
                state,
                json.dumps({"summary": "私人结果正文"}),
                identifier,
            ),
        )
        conn.execute(
            "INSERT INTO activity_decisions VALUES('decision',?,?,?,?,?,? ,1,?,NULL,?)",
            (
                runtime.now.isoformat(),
                OWNER,
                PRIVATE,
                "timer",
                "review",
                "私人决策摘要",
                identifier,
                json.dumps([memory["id"] for memory in memories]),
            ),
        )
    await runtime.chat.activity._db(
        lambda conn: queued_reads.invalidate(
            conn,
            {"owner": OWNER, "event_ids": [event]},
            private=True,
            reason="privacy_delete",
        )
    )
    (row,) = runtime.rows("SELECT * FROM activities WHERE id=?", (identifier,))
    assert row["status"] == ("completed" if state == "completed" else "cancelled")
    assert row["payload"] == "{}" and row["decision"] == "" and row["evidence"] == "[]"
    assert "私人" not in row["result"]
    (decision,) = runtime.rows(
        "SELECT * FROM activity_decisions WHERE activity_id=?", (identifier,)
    )
    assert decision["reason"] == "source_withdrawn" and decision["evidence"] == "[]"


async def test_activity_running_guard_rechecks_source_during_execution(runtime):
    event, _memories, identifier = await scheduled(runtime)
    original = runtime.chat.activity._perform

    async def perform(*args):
        with runtime.chat.store._connect() as conn:
            conn.execute("UPDATE events SET status='failed' WHERE id=?", (event,))
        return await original(*args)

    runtime.chat.activity._perform = perform
    assert (await runtime.chat.activity._execute(identifier))["status"] == "failed"
    assert not runtime.rows("SELECT * FROM memories WHERE key=?", ("activity:" + identifier,))


async def goal_activity(runtime, kind="advance_goal"):
    event, memories = await runtime.seed()
    goal = await runtime.chat.goals.create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="immediate",
            title="根据授权经历安排内部工作",
            reason="核对目标活动的真实变更来源。",
            criteria="基于现有来源形成研究提纲",
            evidence_ids=[memory["id"] for memory in memories],
        ),
        event,
    )
    identifier = await runtime.chat.activity.enqueue(
        OWNER,
        PRIVATE,
        ActivityProposal(kind=kind, goal_id=goal.id, reason="核对内部目标。"),
    )
    return event, goal, identifier


@pytest.mark.parametrize(
    ("kind", "status"),
    [
        ("advance_goal", "completed"),
        ("pause_goal", "paused"),
        ("cancel_goal", "cancelled"),
        ("replan_goal", "pending"),
    ],
)
async def test_activity_own_goal_changes_keep_exact_activity_event_authority(runtime, kind, status):
    _event, goal, identifier = await goal_activity(runtime, kind)
    assert (await runtime.chat.activity._execute(identifier))["status"] == "completed"
    current = await runtime.chat.goals.get(goal.id, OWNER, PRIVATE)
    assert current.status == status
    assert runtime.rows("SELECT * FROM memories WHERE key=?", ("activity:" + identifier,))


@pytest.mark.parametrize("change", ["paused", "cancelled", "revised"])
async def test_external_goal_change_after_read_is_not_activity_self_update(
    runtime, monkeypatch, change
):
    event, goal, identifier = await goal_activity(runtime)
    original_get = runtime.chat.goals.get
    changes = []

    async def change_after_read(goal_id, owner, scope):
        observed = await original_get(goal_id, owner, scope)
        if not changes:
            if change == "revised":
                changed = await runtime.chat.goals.revise(
                    goal_id, owner, scope, event, {"title": "外部明确修改的目标"}
                )
            else:
                changed = await runtime.chat.goals.transition(
                    goal_id, owner, scope, change, event, reason="外部明确停止目标。"
                )
            changes.append(changed)
        return observed

    monkeypatch.setattr(runtime.chat.goals, "get", change_after_read)
    assert (await runtime.chat.activity._execute(identifier))["status"] == "failed"
    assert changes == [True]
    current = await original_get(goal.id, OWNER, PRIVATE)
    assert current.status == ("pending" if change == "revised" else change)
    assert current.progress == 0
    assert not runtime.rows("SELECT * FROM memories WHERE key=?", ("activity:" + identifier,))
