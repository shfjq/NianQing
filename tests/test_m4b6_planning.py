"""M4-B6 adversarial planner-input receipts; synthetic SQLite and local doubles."""

import json

import pytest
from test_activity import OWNER, PRIVATE
from test_activity import runtime as runtime

from nianqing.activity import ActivityProposal


async def test_mutating_unbound_planner_field_is_not_a_valid_context(runtime):
    await runtime.seed()
    snapshot = await runtime.chat.activity.context(OWNER, PRIVATE)
    assert await runtime.chat.activity._context_current(OWNER, PRIVATE, snapshot)
    snapshot["event_ids"].append("an-unread-event")
    assert not await runtime.chat.activity._context_current(OWNER, PRIVATE, snapshot)


async def test_malformed_business_payload_is_terminal_and_cleans_execution_guard(runtime):
    _event, _memories, identifier = await queued(runtime)
    with runtime.chat.store._connect() as conn:
        row = conn.execute("SELECT payload FROM activities WHERE id=?", (identifier,)).fetchone()
        payload = json.loads(row["payload"])
        payload["untrusted_extra"] = True
        conn.execute(
            "UPDATE activities SET payload=? WHERE id=?", (json.dumps(payload), identifier)
        )
    engine = runtime.chat.activity
    assert (await engine._execute(identifier))["status"] == "failed"
    row = runtime.rows("SELECT * FROM activities WHERE id=?", (identifier,))[0]
    assert row["status"] == "failed" and row["finished_at"]
    assert engine._current_activity_id is engine._current_activity_event_id is None
    assert engine._execution_persona is None and engine._execution_child_domains == {}
    assert (await engine._execute(identifier))["status"] == "deferred"
    fresh = await engine.enqueue(
        OWNER, PRIVATE, ActivityProposal(kind="reflect", reason="独立的新任务，沿用正常权限。")
    )
    assert (await engine._execute(fresh))["status"] == "completed"


async def test_completed_activity_metadata_is_an_exact_planning_dependency(runtime):
    event, _ = await runtime.seed()
    identifier = await runtime.chat.activity.enqueue(
        OWNER,
        PRIVATE,
        ActivityProposal(kind="review", reason="真实完成回顾。"),
        source_event=event,
    )
    assert (await runtime.chat.activity._execute(identifier))["status"] == "completed"
    snapshot = await runtime.chat.activity.context(OWNER, PRIVATE)
    assert snapshot["activity_history"]
    with runtime.chat.store._connect() as conn:
        conn.execute("UPDATE activities SET kind='reflect' WHERE id=?", (identifier,))
    assert not await runtime.chat.activity._context_current(OWNER, PRIVATE, snapshot)


async def test_planner_public_persona_cannot_diverge_from_the_bound_rendering(runtime):
    await runtime.seed()
    snapshot = await runtime.chat.activity.context(OWNER, PRIVATE)
    snapshot["persona"]["short_term"]["focus"] = ["未被读取的额外输入"]
    assert not await runtime.chat.activity._context_current(OWNER, PRIVATE, snapshot)


async def queued(runtime, *, future=False):
    from datetime import timedelta

    event, memories = await runtime.seed()
    snapshot = await runtime.chat.activity.context(OWNER, PRIVATE)
    identifier = await runtime.chat.activity.enqueue(
        OWNER,
        PRIVATE,
        ActivityProposal(kind="review", reason="明确来源的内部回顾。"),
        source_event=event,
        read_context=snapshot.recalled,
        due_at=runtime.now + timedelta(minutes=30) if future else None,
    )
    return event, memories, identifier


def queued_valid(runtime, identifier):
    from nianqing import queued_reads

    with runtime.chat.store._connect() as conn:
        conn.execute("BEGIN")
        row = conn.execute("SELECT * FROM activities WHERE id=?", (identifier,)).fetchone()
        return queued_reads.validate(conn, OWNER, PRIVATE, row["payload"], runtime.chat.settings)


async def test_exact_planner_metadata_survives_json_and_contains_no_private_body(runtime):
    from nianqing import planning_sources, queued_reads

    event, memories, identifier = await queued(runtime)
    row = runtime.rows("SELECT * FROM activities WHERE id=?", (identifier,))[0]
    payload = json.loads(row["payload"])
    proof = payload[planning_sources.KEY]
    assert proof["format"] == 1 and proof["owner"] == OWNER and proof["scope"] == PRIVATE
    assert proof["snapshots"][0]["triggers"][0]["event_id"] == event
    text = json.dumps(proof, ensure_ascii=False)
    assert "我对天文学感兴趣" not in text and "read_receipt" not in text
    assert "projection" in text and "revision_id" in text
    assert planning_sources.KEY not in queued_reads.body(payload)
    refs = queued_reads.refs(payload)
    assert refs["known"] and event in refs["event_ids"]
    assert {m["id"] for m in memories} <= refs["memory_ids"]
    assert queued_valid(runtime, identifier)


async def test_legacy_activity_with_d2_receipt_but_missing_extra_input_proof_is_not_resigned(
    runtime,
):
    from nianqing import planning_sources

    _, _, identifier = await queued(runtime)
    with runtime.chat.store._connect() as conn:
        row = conn.execute("SELECT payload FROM activities WHERE id=?", (identifier,)).fetchone()
        payload = json.loads(row["payload"])
        payload.pop(planning_sources.KEY)
        conn.execute(
            "UPDATE activities SET payload=? WHERE id=?", (json.dumps(payload), identifier)
        )
    before = runtime.rows("SELECT * FROM goals"), runtime.rows("SELECT * FROM persona")
    assert (await runtime.chat.activity._execute(identifier))["status"] == "deferred"
    row = runtime.rows("SELECT * FROM activities WHERE id=?", (identifier,))[0]
    assert row["status"] == "cancelled"
    assert planning_sources.KEY not in json.loads(row["payload"])
    assert before == (runtime.rows("SELECT * FROM goals"), runtime.rows("SELECT * FROM persona"))


@pytest.mark.parametrize(
    "fault", ["trigger_changed", "source_failed", "version_missing", "foreign_scope"]
)
async def test_exact_extra_source_mutation_blocks_queued_task_without_new_effect(runtime, fault):
    event, memories, identifier = await queued(runtime)
    with runtime.chat.store._connect() as conn:
        if fault == "trigger_changed":
            conn.execute(
                "UPDATE activity_triggers SET topic='未被读取的话题' WHERE event_id=?", (event,)
            )
        elif fault == "source_failed":
            conn.execute("UPDATE events SET status='failed' WHERE id=?", (event,))
        elif fault == "version_missing":
            conn.execute(
                "DELETE FROM memory_revision_provenance WHERE revision_id IN (SELECT id FROM memory_revisions WHERE memory_id=?)",
                (memories[0]["id"],),
            )
        else:
            conn.execute(
                "UPDATE activity_triggers SET scope='group:foreign' WHERE event_id=?", (event,)
            )
    assert not queued_valid(runtime, identifier)
    before = runtime.rows("SELECT * FROM goals"), runtime.rows("SELECT * FROM persona")
    assert (await runtime.chat.activity._execute(identifier))["status"] == "deferred"
    assert before == (runtime.rows("SELECT * FROM goals"), runtime.rows("SELECT * FROM persona"))
    assert not runtime.rows("SELECT * FROM memories WHERE key=?", ("activity:" + identifier,))


async def test_time_passing_and_unrelated_actor_do_not_invalidate_exact_queue_inputs(runtime):
    _, _, identifier = await queued(runtime, future=True)
    runtime.advance(minutes=2)
    await runtime.seed("我喜欢木工", owner="qq:other", scope="private:other")
    assert queued_valid(runtime, identifier)


async def test_planner_goal_projection_covers_more_than_six_goals_without_dropping_sources(runtime):
    from nianqing import planning_sources
    from nianqing.goals import GoalDraft

    event, memories = await runtime.seed()
    goals = []
    for i in range(9):
        goals.append(
            await runtime.chat.goals.create(
                OWNER,
                PRIVATE,
                GoalDraft(
                    level="long_term",
                    title=f"原始目标{i}",
                    reason="明确来源。",
                    criteria="核实真实来源。",
                    evidence_ids=[memories[0]["id"]],
                ),
                event,
            )
        )
    snapshot = await runtime.chat.activity.context(OWNER, PRIVATE)
    assert len(snapshot["goals"]) == 9
    assert await runtime.chat.activity._context_current(OWNER, PRIVATE, snapshot)
    identifier = await runtime.chat.activity.enqueue(
        OWNER,
        PRIVATE,
        ActivityProposal(kind="review", reason="九项目标均参与当前规划。"),
        read_context=snapshot.recalled,
    )
    payload = json.loads(
        runtime.rows("SELECT payload FROM activities WHERE id=?", (identifier,))[0]["payload"]
    )
    assert {g["id"] for g in payload[planning_sources.KEY]["snapshots"][0]["goals"]} == {
        g.id for g in goals
    }
    with runtime.chat.store._connect() as conn:
        conn.execute(
            "UPDATE goals SET reason='改变了排队时读取的额外目标' WHERE id=?", (goals[-1].id,)
        )
    assert not queued_valid(runtime, identifier)


async def test_completed_history_source_deletion_clears_derived_queue_payload(runtime):
    from nianqing import planning_sources

    event, memories, first = await queued(runtime)
    assert (await runtime.chat.activity._execute(first))["status"] == "completed"
    runtime.advance()
    snapshot = await runtime.chat.activity.context(OWNER, PRIVATE)
    assert snapshot["activity_history"]
    second = await runtime.chat.activity.enqueue(
        OWNER,
        PRIVATE,
        ActivityProposal(kind="reflect", reason="回顾已确认的完成历史。"),
        read_context=snapshot.recalled,
    )
    payload = json.loads(
        runtime.rows("SELECT payload FROM activities WHERE id=?", (second,))[0]["payload"]
    )
    assert payload[planning_sources.KEY]["snapshots"][0]["completed"]
    assert await runtime.chat.memory.delete(OWNER, PRIVATE, memories[0]["id"])
    row = runtime.rows("SELECT * FROM activities WHERE id=?", (second,))[0]
    assert row["status"] == "cancelled" and row["payload"] == "{}"
    assert (await runtime.chat.activity._execute(second))["status"] == "deferred"
    assert event not in row["result"]


async def test_future_task_receipt_survives_restart_without_recreating_sources(runtime):
    _, _, identifier = await queued(runtime, future=True)
    payload = runtime.rows("SELECT payload FROM activities WHERE id=?", (identifier,))[0]["payload"]
    await runtime.chat.close()
    runtime.advance(minutes=2)
    await runtime.start()
    assert (
        runtime.rows("SELECT payload FROM activities WHERE id=?", (identifier,))[0]["payload"]
        == payload
    )
    assert queued_valid(runtime, identifier)
    runtime.advance(minutes=31)
    assert (await runtime.chat.activity._execute(identifier))["status"] == "completed"
    assert (await runtime.chat.activity._execute(identifier))["status"] == "deferred"
    assert len(runtime.rows("SELECT * FROM memories WHERE key=?", ("activity:" + identifier,))) == 1


async def test_planning_envelope_sql_failure_and_concurrent_duplicate_are_atomic(runtime):
    import asyncio

    from nianqing import planning_sources

    event, _ = await runtime.seed()
    with runtime.chat.store._connect() as conn:
        conn.execute(
            "CREATE TRIGGER deny_planning BEFORE INSERT ON activities BEGIN SELECT RAISE(ABORT, 'planning_insert_failed'); END"
        )
    with pytest.raises(Exception, match="planning_insert_failed"):
        await runtime.chat.activity.enqueue(
            OWNER,
            PRIVATE,
            ActivityProposal(kind="review", reason="事务失败不留半个任务。"),
            source_event=event,
        )
    assert not runtime.rows("SELECT * FROM activities")
    with runtime.chat.store._connect() as conn:
        conn.execute("DROP TRIGGER deny_planning")
    ids = await asyncio.gather(
        *(
            runtime.chat.activity.enqueue(
                OWNER,
                PRIVATE,
                ActivityProposal(kind="review", reason="相同操作安全去重。"),
                source_event=event,
            )
            for _ in range(4)
        )
    )
    assert len(set(ids)) == 1
    rows = runtime.rows("SELECT * FROM activities")
    assert len(rows) == 1 and planning_sources.KEY in json.loads(rows[0]["payload"])


async def test_cancelled_and_halted_planning_task_cannot_resume(runtime):
    _, _, identifier = await queued(runtime)
    assert await runtime.chat.activity.cancel(identifier, OWNER, PRIVATE)
    await runtime.chat.activity.halt()
    await runtime.chat.activity.resume()
    assert (await runtime.chat.activity._execute(identifier))["status"] == "deferred"
    assert not runtime.rows("SELECT * FROM memories WHERE key=?", ("activity:" + identifier,))


@pytest.mark.parametrize("fault", ["missing_format", "missing_goal_versions", "bad_association"])
async def test_partial_or_malformed_extra_proof_is_rejected_without_repair(runtime, fault):
    from nianqing import planning_sources, queued_reads
    from nianqing.goals import GoalDraft

    event, memories = await runtime.seed()
    await runtime.chat.goals.create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="short_term",
            title="核实额外来源",
            reason="原始来源",
            criteria="完成来源复核",
            evidence_ids=[memories[0]["id"]],
        ),
        event,
    )
    identifier = await runtime.chat.activity.enqueue(
        OWNER,
        PRIVATE,
        ActivityProposal(kind="review", reason="完整证据是必要条件。"),
    )
    original = runtime.rows("SELECT payload FROM activities WHERE id=?", (identifier,))[0][
        "payload"
    ]
    payload = json.loads(original)
    proof = payload[planning_sources.KEY]
    if fault == "missing_format":
        proof.pop("format")
    elif fault == "missing_goal_versions":
        proof["snapshots"][0]["goals"][0]["memories"] = []
    else:
        proof["snapshots"][0]["goals"][0]["memories"][0]["associations"] = [[]]
    with runtime.chat.store._connect() as conn:
        conn.execute("BEGIN")
        assert not queued_reads.validate(conn, OWNER, PRIVATE, payload, runtime.chat.settings)
        assert not queued_reads.refs(payload)["known"]
    assert (
        runtime.rows("SELECT payload FROM activities WHERE id=?", (identifier,))[0]["payload"]
        == original
    )


async def test_legacy_completed_control_metadata_is_not_a_new_proof_of_old_planner_inputs(runtime):
    from nianqing import planning_sources

    _, _, identifier = await queued(runtime)
    assert (await runtime.chat.activity._execute(identifier))["status"] == "completed"
    with runtime.chat.store._connect() as conn:
        row = conn.execute("SELECT payload FROM activities WHERE id=?", (identifier,)).fetchone()
        old_payload = json.loads(row["payload"])
        old_payload.pop(planning_sources.KEY)
        conn.execute(
            "UPDATE activities SET payload=? WHERE id=?", (json.dumps(old_payload), identifier)
        )
    unchanged = runtime.rows("SELECT * FROM activities WHERE id=?", (identifier,))[0]
    snapshot = await runtime.chat.activity.context(OWNER, PRIVATE)
    assert snapshot["activity_history"] == [
        {
            "kind": "review",
            "finished_at": unchanged["finished_at"],
            "basis_scope": "execution_metadata_only",
        }
    ]
    assert await runtime.chat.activity._context_current(OWNER, PRIVATE, snapshot)
    proof = snapshot.recalled.planning_inputs["completed"][0]
    assert proof["basis_scope"] == "execution_metadata_only" and proof["audit_id"] > 0
    assert runtime.rows("SELECT * FROM activities WHERE id=?", (identifier,))[0] == unchanged
    assert planning_sources.KEY not in old_payload


async def test_completed_metadata_without_matching_native_audit_is_not_exposed(runtime):
    _, _, identifier = await queued(runtime)
    assert (await runtime.chat.activity._execute(identifier))["status"] == "completed"
    with runtime.chat.store._connect() as conn:
        conn.execute("DELETE FROM audit WHERE category='activity_result'")
    snapshot = await runtime.chat.activity.context(OWNER, PRIVATE)
    assert snapshot["activity_history"] == []


async def test_changed_completion_audit_cannot_support_already_frozen_plan(runtime):
    _, _, identifier = await queued(runtime)
    assert (await runtime.chat.activity._execute(identifier))["status"] == "completed"
    snapshot = await runtime.chat.activity.context(OWNER, PRIVATE)
    with runtime.chat.store._connect() as conn:
        conn.execute("UPDATE audit SET outcome='unknown_result' WHERE category='activity_result'")
    assert not await runtime.chat.activity._context_current(OWNER, PRIVATE, snapshot)


async def test_new_legitimate_persona_after_queue_is_not_an_unregistered_execution_input(runtime):
    from test_activity_history_validation import repository

    _, memories, identifier = await queued(runtime)
    repo = repository(runtime)
    fresh = await repo.put("new-persona-input", "我对木工感兴趣", owner=OWNER, scope=PRIVATE)
    assert await runtime.chat.persona.change(
        "short_term",
        "temporary_interests",
        ["木工"],
        [fresh],
        owner=OWNER,
        scope=PRIVATE,
    )
    # The original D2 source remains valid; the actual control value is new.
    assert queued_valid(runtime, identifier)
    before = runtime.rows("SELECT * FROM persona"), runtime.rows("SELECT * FROM goals")
    assert (await runtime.chat.activity._execute(identifier))["status"] == "failed"
    assert before == (runtime.rows("SELECT * FROM persona"), runtime.rows("SELECT * FROM goals"))
    assert not runtime.rows("SELECT * FROM memories WHERE key=?", ("activity:" + identifier,))
    assert memories


async def test_new_child_after_queue_does_not_silently_change_parent_progress(runtime):
    from test_activity_history_validation import repository

    from nianqing.goals import GoalDraft

    event, memories = await runtime.seed()
    parent = await runtime.chat.goals.create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="long_term",
            title="原父目标",
            reason="原有来源",
            criteria="完成子目标并复核结果",
            evidence_ids=[memories[0]["id"]],
        ),
        event,
    )
    identifier = await runtime.chat.activity.enqueue(
        OWNER,
        PRIVATE,
        ActivityProposal(kind="advance_goal", goal_id=parent.id, reason="只使用原规划输入"),
    )
    repo = repository(runtime)
    fresh = await repo.put(
        "new-child-input", "我喜欢绘画", key="interest:绘画", owner=OWNER, scope=PRIVATE
    )
    child = await runtime.chat.goals.create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="stage",
            title="后来加入的子目标",
            reason="新的实际来源",
            parent_id=parent.id,
            criteria="完成实际步骤",
            evidence_ids=[fresh],
        ),
        "new-child-input",
    )
    assert queued_valid(runtime, identifier)
    assert (await runtime.chat.activity._execute(identifier))["status"] == "failed"
    assert (await runtime.chat.goals.get(parent.id, OWNER, PRIVATE)).progress == 0
    assert await runtime.chat.goals.get(child.id, OWNER, PRIVATE) == child


async def test_original_completed_child_is_bound_before_parent_settlement(runtime):
    from nianqing.goals import GoalDraft

    event, memories = await runtime.seed()
    parent = await runtime.chat.goals.create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="long_term",
            title="父目标复核",
            reason="原有来源",
            criteria="完成子目标并复核结果",
            evidence_ids=[memories[0]["id"]],
        ),
        event,
    )
    child = await runtime.chat.goals.create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="stage",
            title="已完成的合法子目标",
            reason="同一真实来源",
            parent_id=parent.id,
            criteria="完成受控内部步骤",
            evidence_ids=[memories[0]["id"]],
        ),
        event,
    )
    assert await runtime.chat.goals.transition(
        child.id, OWNER, PRIVATE, "completed", event, progress=1, verified=True
    )
    identifier = await runtime.chat.activity.enqueue(
        OWNER,
        PRIVATE,
        ActivityProposal(kind="advance_goal", goal_id=parent.id, reason="复核原有子结果"),
    )
    assert (await runtime.chat.activity._execute(identifier))["status"] == "completed"
    assert (await runtime.chat.goals.get(parent.id, OWNER, PRIVATE)).status == "completed"


async def test_develop_interest_does_not_reread_unregistered_persona_inside_perform(
    runtime, monkeypatch
):
    from unittest.mock import AsyncMock

    event, memories = await runtime.seed()
    identifier = await runtime.chat.activity.enqueue(
        OWNER,
        PRIVATE,
        ActivityProposal(
            kind="develop_interest",
            topic="天文学",
            reason="原交流形成兴趣",
            evidence_ids=[memories[0]["id"]],
        ),
        source_event=event,
    )
    spy = AsyncMock(wraps=runtime.chat.persona.project)
    monkeypatch.setattr(runtime.chat.persona, "project", spy)
    assert (await runtime.chat.activity._execute(identifier))["status"] == "completed"
    assert spy.await_count == 1


async def test_persona_change_between_execution_read_and_write_is_fenced_in_writer_transaction(
    runtime, monkeypatch
):
    import asyncio
    import threading

    from test_activity_history_validation import repository

    event, memories = await runtime.seed()
    repo = repository(runtime)
    other = await repo.put(
        "concurrent-persona-source",
        "我对木工感兴趣",
        key="interest:木工",
        owner=OWNER,
        scope=PRIVATE,
    )
    identifier = await runtime.chat.activity.enqueue(
        OWNER,
        PRIVATE,
        ActivityProposal(
            kind="develop_interest",
            topic="天文学",
            reason="原始计划",
            evidence_ids=[memories[0]["id"]],
        ),
        source_event=event,
    )
    entered, release = asyncio.Event(), threading.Event()
    original = runtime.chat.persona._change
    loop = asyncio.get_running_loop()

    def delayed(*args, **kwargs):
        loop.call_soon_threadsafe(entered.set)
        if not release.wait(5):
            raise TimeoutError("test did not release persona thread")
        return original(*args, **kwargs)

    monkeypatch.setattr(runtime.chat.persona, "_change", delayed)
    work = asyncio.create_task(runtime.chat.activity._execute(identifier))
    try:
        await asyncio.wait_for(entered.wait(), 3)
        assert await asyncio.to_thread(
            original, "short_term", "temporary_interests", ["木工"], [other], OWNER, PRIVATE
        )
        release.set()
        assert (await asyncio.wait_for(work, 5))["status"] == "failed"
    finally:
        release.set()
        await asyncio.gather(work, return_exceptions=True)
    assert (await runtime.chat.persona.project(OWNER, PRIVATE))["short_term"][
        "temporary_interests"
    ] == ["木工"]
    assert not runtime.rows("SELECT * FROM goals")
    assert not runtime.rows("SELECT * FROM memories WHERE key=?", ("activity:" + identifier,))


async def test_child_added_between_domain_check_and_goal_writer_is_fenced_atomically(
    runtime, monkeypatch
):
    import asyncio
    import threading

    from nianqing.goals import GoalDraft

    event, memories = await runtime.seed()
    parent = await runtime.chat.goals.create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="long_term",
            title="并发父目标",
            reason="原始来源",
            criteria="完成子目标并复核结果",
            evidence_ids=[memories[0]["id"]],
        ),
        event,
    )
    identifier = await runtime.chat.activity.enqueue(
        OWNER,
        PRIVATE,
        ActivityProposal(kind="advance_goal", goal_id=parent.id, reason="受控内部推进"),
    )
    entered, release = asyncio.Event(), threading.Event()
    original = runtime.chat.goals._create
    loop = asyncio.get_running_loop()

    def delayed(*args, **kwargs):
        loop.call_soon_threadsafe(entered.set)
        if not release.wait(5):
            raise TimeoutError("test did not release goal thread")
        return original(*args, **kwargs)

    monkeypatch.setattr(runtime.chat.goals, "_create", delayed)
    work = asyncio.create_task(runtime.chat.activity._execute(identifier))
    try:
        await asyncio.wait_for(entered.wait(), 3)
        child = await asyncio.to_thread(
            original,
            OWNER,
            PRIVATE,
            GoalDraft(
                level="stage",
                title="另一个合法执行者增加的子目标",
                reason="独立明确操作",
                parent_id=parent.id,
                criteria="完成独立工作",
                evidence_ids=[memories[0]["id"]],
            ),
            event,
        )
        release.set()
        assert (await asyncio.wait_for(work, 5))["status"] == "failed"
    finally:
        release.set()
        await asyncio.gather(work, return_exceptions=True)
    children = runtime.rows("SELECT * FROM goals WHERE parent_id=?", (parent.id,))
    assert len(children) == 1 and children[0]["id"] == child.id
    assert (await runtime.chat.goals.get(parent.id, OWNER, PRIVATE)).progress == 0


async def test_new_planned_task_after_persona_change_does_not_inherit_previous_ram_guard(runtime):
    from test_activity_history_validation import repository

    _, _, first = await queued(runtime)
    assert (await runtime.chat.activity._execute(first))["status"] == "completed"
    assert runtime.chat.activity._execution_persona is None
    repo = repository(runtime)
    other = await repo.put(
        "next-task-persona", "我喜欢木工", key="interest:木工", owner=OWNER, scope=PRIVATE
    )
    assert await runtime.chat.persona.change(
        "short_term", "focus", ["木工"], [other], owner=OWNER, scope=PRIVATE
    )
    runtime.advance()
    second = await runtime.chat.activity.enqueue(
        OWNER,
        PRIVATE,
        ActivityProposal(kind="reflect", reason="新状态下的全新明确计划"),
    )
    assert (await runtime.chat.activity._execute(second))["status"] == "completed"
    assert (
        runtime.chat.activity._execution_persona is None
        and runtime.chat.activity._execution_child_domains == {}
    )


async def test_disabled_affect_is_not_an_unregistered_raw_planner_input(runtime):
    await runtime.seed("谢谢你")
    runtime.chat.settings.affect_enabled = False
    snapshot = await runtime.chat.activity.context(OWNER, PRIVATE)
    assert snapshot["emotion"]["event_ids"] == []
    assert snapshot["relationship"]["history"] == []
    assert await runtime.chat.activity._context_current(OWNER, PRIVATE, snapshot)
