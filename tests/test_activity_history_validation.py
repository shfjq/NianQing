"""D2-B1 planner history uses the same exact read guard as ordinary chat."""

import json

import pytest
from test_activity import OWNER, PRIVATE
from test_activity import runtime as runtime
from test_dialogue_reads import commit, prepare
from test_memory_versions import Repository

from nianqing.activity import ActivityProposal
from nianqing.goals import GoalDraft
from nianqing.memory import MemoryContextChanged

TOPIC = "天文学"
QUOTE = "我们确实交流过天文学。"


def repository(runtime):
    # Reuse the real running service and storage instead of starting a second
    # lifecycle/role database solely to construct a synthetic safe receipt.
    result = object.__new__(Repository)
    result.store = runtime.chat.store
    result.run = runtime.chat.run_id
    result.memory = runtime.chat.memory
    return result


async def quoted(runtime):
    repo = repository(runtime)
    mid = await repo.put(
        "fact-a", "我对天文学感兴趣", key="interest:天文学", owner=OWNER, scope=PRIVATE
    )
    context = await prepare(repo, "reply-b", TOPIC, owner=OWNER, scope=PRIVATE, turns=0)
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    assert await commit(repo, "reply-b", context, owner=OWNER, scope=PRIVATE, reply=QUOTE)
    await runtime.chat.activity.observe_chat("fact-a", OWNER, PRIVATE, "我对天文学感兴趣")
    return repo, mid


def fail(runtime, event_id="fact-a"):
    with runtime.chat.store._connect() as conn:
        conn.execute("UPDATE events SET status='failed' WHERE id=?", (event_id,))


async def test_planner_keeps_valid_history_without_serializing_its_read_guard(runtime):
    repo, _ = await quoted(runtime)
    captured = []
    runtime.chat.settings.llm_activity_planning = True

    async def planner(value):
        captured.append(json.loads(value))
        assert QUOTE in value
        assert "read_receipt" not in value and "recall_state" not in value
        assert "dialogue_read_receipts" not in value
        return ActivityProposal(kind="rest", reason="保留合法上下文后休息。").model_dump_json()

    runtime.chat.activity.planner = planner
    result = await runtime.chat.activity.wake(event_id="fact-a")

    assert result == {"status": "rest", "reason": "chosen_rest"}
    assert captured[0]["history"]
    assert any(row["event_id"] == "reply-b" for row in repo.rows("dialogue"))


async def test_failed_source_cannot_reenter_planner_via_history_or_seed_fallback(runtime):
    repo, mid = await quoted(runtime)
    before = repo.rows("dialogue")
    assert QUOTE in json.dumps(
        await runtime.chat.activity.context(OWNER, PRIVATE), ensure_ascii=False
    )
    with runtime.chat.store._connect() as conn:
        epoch = runtime.chat.memory._epoch(conn, OWNER)
    fail(runtime)

    context = await runtime.chat.activity.context(OWNER, PRIVATE)

    assert context["history"] == []
    assert mid not in {row["id"] for row in context["memories"]}
    assert QUOTE not in json.dumps(context, ensure_ascii=False)
    assert context["privacy_revision"] == epoch
    assert repo.rows("dialogue") == before


async def test_invalid_goal_source_cannot_reenter_model_through_auxiliary_state(runtime):
    trigger, _ = await runtime.seed()
    repo = repository(runtime)
    repo.source("goal-only-source", owner=OWNER, scope=PRIVATE)
    await runtime.chat.goals.create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="short_term",
            title="不能重新注入的私人计划",
            reason="合成来源",
            criteria="本测试只验证读取安全",
            evidence_ids=[],
        ),
        "goal-only-source",
    )
    runtime.chat.settings.context_turns = 0
    fail(runtime, "goal-only-source")
    seen = []
    runtime.chat.settings.llm_activity_planning = True

    async def planner(payload):
        seen.append(payload)
        return ActivityProposal(kind="rest", reason="不应执行").model_dump_json()

    runtime.chat.activity.planner = planner
    before = repo.rows("goals"), repo.rows("activities")
    result = await runtime.chat.activity.wake(event_id=trigger)
    assert result == {"status": "deferred", "reason": "source_revision_changed"}
    assert seen == []
    assert (repo.rows("goals"), repo.rows("activities")) == before


async def test_planner_wait_source_failure_is_deferred_without_new_activity_or_goal(runtime):
    repo, _ = await quoted(runtime)
    runtime.chat.settings.llm_activity_planning = True
    original_dialogue = repo.rows("dialogue")
    original_goals = repo.rows("goals")
    original_activities = repo.rows("activities")
    calls = []

    async def planner(value):
        calls.append(value)
        assert QUOTE in value
        fail(runtime)
        return ActivityProposal(
            kind="develop_interest", reason="旧来源已失效。", topic=TOPIC
        ).model_dump_json()

    runtime.chat.activity.planner = planner
    result = await runtime.chat.activity.wake(event_id="fact-a")

    assert result == {"status": "deferred", "reason": "source_revision_changed"}
    assert len(calls) == 1
    assert repo.rows("goals") == original_goals
    assert repo.rows("activities") == original_activities
    assert repo.rows("dialogue") == original_dialogue


async def test_goal_evidence_fallback_uses_current_source_validation(runtime):
    repo = repository(runtime)
    mid = await repo.put("goal-source", "我喜欢琥珀薄荷茶", owner=OWNER, scope=PRIVATE)
    goal = await runtime.chat.goals.create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="short_term",
            title="整理已授权饮品偏好",
            reason="真实聊天",
            criteria="依据明确时完成一次整理",
            evidence_ids=[mid],
        ),
        "goal-source",
    )
    before = await runtime.chat.activity.context(OWNER, PRIVATE)
    assert mid in {row["id"] for row in before["memories"]}
    fail(runtime, "goal-source")

    after = await runtime.chat.activity.context(OWNER, PRIVATE)

    assert mid not in {row["id"] for row in after["memories"]}
    assert all(row["id"] != goal.id for row in after["goals"])
    assert any(row["id"] == goal.id for row in repo.rows("goals"))
    assert any(row["id"] == mid for row in repo.rows("memories"))


async def test_enqueue_rechecks_original_planner_read_graph_inside_transaction(runtime):
    repo, _ = await quoted(runtime)
    engine = runtime.chat.activity
    snapshot = await engine.context(OWNER, PRIVATE)
    assert await engine._context_current(OWNER, PRIVATE, snapshot)
    fail(runtime)

    with pytest.raises(MemoryContextChanged):
        await engine.enqueue(
            OWNER,
            PRIVATE,
            ActivityProposal(kind="review", reason="不能重签旧规划。"),
            read_context=snapshot.recalled,
        )

    assert repo.rows("activities") == []
    assert any(row["event_id"] == "reply-b" for row in repo.rows("dialogue"))


async def test_extra_evidence_version_is_part_of_private_planner_guard(runtime):
    repo = repository(runtime)
    mid = await repo.put("extra-source", "我喜欢琥珀薄荷茶", owner=OWNER, scope=PRIVATE)
    await runtime.chat.goals.create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="short_term",
            title="整理饮品偏好",
            reason="来源明确",
            criteria="依据明确时完成一次整理",
            evidence_ids=[mid],
        ),
        "extra-source",
    )
    snapshot = await runtime.chat.activity.context(OWNER, PRIVATE)
    assert mid in snapshot.recalled.recall_state["memories"]
    assert await runtime.chat.activity._context_current(OWNER, PRIVATE, snapshot)
    fail(runtime, "extra-source")

    assert not await runtime.chat.activity._context_current(OWNER, PRIVATE, snapshot)
    assert "recall_state" not in json.dumps(snapshot, ensure_ascii=False)
