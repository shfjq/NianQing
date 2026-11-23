"""P4 autonomy uses real SQLite and services; no QQ action or paid provider is used."""

import asyncio
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from nianqing.activity import INTERNAL_OWNER, INTERNAL_SCOPE, ActivityProposal
from nianqing.config import Settings
from nianqing.goals import GoalDraft
from nianqing.service import ChatService
from nianqing.storage import Storage

OWNER = "qq:123"
PRIVATE = "private:123"
INTEREST = "我对天文学感兴趣"


class Runtime:
    def __init__(self, path):
        self.path = path
        self.now = datetime.now(UTC) + timedelta(minutes=1)
        self.services = []
        self.counter = 0

    async def start(self, **overrides):
        settings = Settings.model_validate(
            {
                "activity_interval_minutes": 1,
                "activity_daily_limit": 100,
                **overrides,
            }
        )
        chat = ChatService(settings, Storage(self.path))
        chat.activity.clock = lambda: self.now
        chat.social.clock = lambda: self.now
        await chat.start()
        self.services.append(chat)
        self.chat = chat
        return chat

    def advance(self, *, minutes=2, days=0):
        self.now += timedelta(minutes=minutes, days=days)

    def rows(self, sql, args=()):
        conn = self.chat.store._connect()
        try:
            return [dict(row) for row in conn.execute(sql, args).fetchall()]
        finally:
            conn.close()

    async def seed(self, text=INTEREST, *, owner=OWNER, scope=PRIVATE):
        self.counter += 1
        identifier = f"real-chat-{self.counter}"
        assert (
            await self.chat.respond(
                event_id=identifier,
                scope=scope,
                actor=owner,
                prompt=text,
                generate_contextual=AsyncMock(return_value="我会认真对待这次交流。"),
            )
            == "我会认真对待这次交流。"
        )
        evidence = [
            m for m in await self.chat.memory.list(owner, scope) if m["source_event"] == identifier
        ]
        return identifier, evidence

    def planner(self, kind="rest", **changes):
        self.chat.settings.llm_activity_planning = True
        self.chat.activity.planner = AsyncMock(
            return_value=ActivityProposal(
                kind=kind,
                reason="结合真实来源与当前状态选择一次内部活动。",
                **changes,
            ).model_dump_json()
        )
        return self.chat.activity.planner


@pytest.fixture
async def runtime(tmp_path):
    rig = Runtime(tmp_path / "activity.sqlite3")
    await rig.start()
    yield rig
    for chat in reversed(rig.services):
        if chat.run_id is not None:
            await chat.close()


async def test_timer_without_chat_performs_real_internal_review(runtime):
    result = await runtime.chat.activity.wake()
    assert result["status"] == "completed"
    rows = runtime.rows("SELECT * FROM activities")
    assert len(rows) == 1 and rows[0]["kind"] == "review"
    assert rows[0]["owner"] == INTERNAL_OWNER and rows[0]["scope"] == INTERNAL_SCOPE
    memories = await runtime.chat.memory.list(INTERNAL_OWNER, INTERNAL_SCOPE)
    assert len(memories) == 1 and memories[0]["kind"] == "self_experience"
    assert memories[0]["epistemic"] == "observed"
    versions = runtime.rows(
        """SELECT r.memory_id,r.epistemic,p.source_kind,p.writer
        FROM memory_revisions r JOIN memory_revision_provenance p ON p.revision_id=r.id"""
    )
    assert len(versions) == 1 and versions[0]["memory_id"] == memories[0]["id"]
    assert versions[0]["source_kind"] == "system_observation"
    assert versions[0]["writer"] == "activity.complete"
    assert runtime.rows("SELECT * FROM dialogue") == []
    decision = runtime.rows("SELECT * FROM activity_decisions")[0]
    assert decision["trigger"] == "timer" and decision["executed"] == 1
    assert "hidden_reasoning" not in decision


async def test_real_interest_autonomously_forms_four_level_goals_and_survives_restart(runtime):
    source, evidence = await runtime.seed()
    assert evidence
    assert (await runtime.chat.activity.wake(event_id=source))["status"] == "completed"
    persona = await runtime.chat.persona.project(OWNER, PRIVATE)
    assert "天文学" in persona["short_term"]["temporary_interests"]
    # A single exchange forms curiosity; stable personality still needs repeated evidence.
    assert "天文学" not in persona["evolving"].get("interests", [])
    assert (await runtime.chat.goals.list(OWNER, PRIVATE))[0].level == "long_term"
    for _ in range(3):
        runtime.advance()
        assert (await runtime.chat.activity.wake())["status"] == "completed"
    goals = await runtime.chat.goals.list(OWNER, PRIVATE)
    by_level = {goal.level: goal for goal in goals}
    assert set(by_level) == {"long_term", "stage", "short_term", "immediate"}
    assert by_level["stage"].parent_id == by_level["long_term"].id
    assert by_level["short_term"].parent_id == by_level["stage"].id
    assert by_level["immediate"].parent_id == by_level["short_term"].id
    assert by_level["long_term"].progress > 0
    core = (await runtime.chat.persona.get()).core
    await runtime.chat.close()
    runtime.advance()
    await runtime.start()
    assert {g.id for g in await runtime.chat.goals.list(OWNER, PRIVATE)} == {g.id for g in goals}
    assert (
        "天文学"
        in (await runtime.chat.persona.project(OWNER, PRIVATE))["short_term"]["temporary_interests"]
    )
    assert (await runtime.chat.activity.wake())["status"] == "completed"
    completed = await runtime.chat.goals.get(by_level["immediate"].id, OWNER, PRIVATE)
    assert completed.status == "completed" and completed.progress == 1
    assert (await runtime.chat.persona.get()).core == core
    assert (
        runtime.rows("SELECT COUNT(*) AS count FROM activities WHERE status='completed'")[0][
            "count"
        ]
        == 5
    )


async def test_model_planner_receives_actual_persona_memory_emotion_relationship_history_and_time(
    runtime,
):
    source, evidence = await runtime.seed("谢谢你，我对天文学感兴趣")
    assert (await runtime.chat.activity.wake(event_id=source))["status"] == "completed"
    planner = runtime.planner()
    runtime.advance()
    assert (await runtime.chat.activity.wake())["status"] == "rest"
    snapshot = json.loads(planner.call_args.args[0])
    assert snapshot["persona"]["core"]["name"] == runtime.chat.settings.character_name
    assert "天文学" in snapshot["interests"]
    recalled = [
        m for m in snapshot["memories"] if m["source_event"] == source and "天文" in m["content"]
    ]
    assert recalled and {m["id"] for m in recalled} <= {m["id"] for m in evidence}
    assert snapshot["emotion"]["intensity"] > 0
    assert source in snapshot["emotion"]["event_ids"]
    assert snapshot["relationship"]["actor"] == OWNER
    assert snapshot["relationship"]["affection"] > 50
    assert snapshot["goals"][0]["level"] == "long_term"
    assert any(turn["content"] == "谢谢你，我对天文学感兴趣" for turn in snapshot["history"])
    assert datetime.fromisoformat(snapshot["time"]["utc"]) == runtime.now
    assert snapshot["time"]["timezone"] == runtime.chat.settings.timezone
    assert snapshot["trigger"] == "timer"
    assert any(item["kind"] == "develop_interest" for item in snapshot["activity_history"])


async def test_reobserving_one_real_chat_does_not_duplicate_interest_or_social_effects(runtime):
    text = "谢谢你，我对天文学感兴趣"
    source, _ = await runtime.seed(text)
    relation = await runtime.chat.social.relationship(OWNER, PRIVATE)
    emotion = await runtime.chat.social.emotion(owner=OWNER, scope=PRIVATE)
    for _ in range(3):
        await runtime.chat.activity.observe_chat(source, OWNER, PRIVATE, text)
    assert len(runtime.rows("SELECT * FROM activity_triggers WHERE event_id=?", (source,))) == 1
    assert (await runtime.chat.activity.wake(event_id=source))["status"] == "completed"
    await runtime.chat.activity.observe_chat(source, OWNER, PRIVATE, text)
    assert (await runtime.chat.social.relationship(OWNER, PRIVATE)) == relation
    assert (await runtime.chat.social.emotion(owner=OWNER, scope=PRIVATE)) == emotion
    assert len(runtime.rows("SELECT * FROM activities WHERE kind='develop_interest'")) == 1
    assert len(await runtime.chat.goals.list(OWNER, PRIVATE)) == 1


async def test_chosen_rest_has_an_audit_record_without_claiming_an_experience(runtime):
    planner = runtime.planner()
    assert (await runtime.chat.activity.wake())["status"] == "rest"
    assert planner.await_count == 1
    assert runtime.rows("SELECT * FROM activities") == []
    assert await runtime.chat.memory.list(INTERNAL_OWNER, INTERNAL_SCOPE) == []
    decision = runtime.rows("SELECT * FROM activity_decisions")[0]
    assert decision["kind"] == "rest" and decision["executed"] == 0
    assert decision["reason"] == "chosen_rest"
    assert runtime.rows("SELECT * FROM audit WHERE category='activity_decision'")


@pytest.mark.parametrize("kind", ["web_search", "send_message", "delete_friend"])
async def test_model_cannot_execute_unknown_or_unavailable_tools_and_denial_is_audited(
    runtime, kind
):
    runtime.planner(kind)
    result = await runtime.chat.activity.wake()
    assert result["status"] == "denied"
    assert runtime.rows("SELECT * FROM activities") == []
    assert await runtime.chat.memory.list(INTERNAL_OWNER, INTERNAL_SCOPE) == []
    decision = runtime.rows("SELECT * FROM activity_decisions")[0]
    assert decision["kind"] == kind and decision["executed"] == 0
    assert decision["reason"] == "permission_denied"


async def test_planner_errors_consume_persisted_budget_and_preserve_existing_data(runtime):
    # This case asserts one day's budget. Keep its neutral synthetic inputs
    # inside one declared day; midnight reset has a separate explicit test.
    runtime.now = (runtime.now + timedelta(days=1)).replace(
        hour=4, minute=0, second=0, microsecond=0
    )
    _, memories = await runtime.seed()
    before = await runtime.chat.persona.get()
    runtime.chat.settings.llm_activity_planning = True
    runtime.chat.settings.activity_model_daily_limit = 2
    planner = AsyncMock(side_effect=[RuntimeError("provider-secret-do-not-store"), "not-json"])
    runtime.chat.activity.planner = planner
    for _ in range(2):
        assert (await runtime.chat.activity.wake())["status"] == "deferred"
        runtime.advance()
    assert (await runtime.chat.activity.wake())["status"] == "deferred"
    assert planner.await_count == 2
    assert runtime.rows("SELECT * FROM activity_budget")[0]["model_calls"] == 2
    assert await runtime.chat.memory.list(OWNER, PRIVATE) == memories
    assert await runtime.chat.persona.get() == before
    assert await runtime.chat.goals.list(OWNER, PRIVATE) == []
    assert "provider-secret-do-not-store" not in json.dumps(runtime.rows("SELECT * FROM audit"))
    await runtime.chat.close()
    runtime.advance()
    await runtime.start(llm_activity_planning=True, activity_model_daily_limit=2)
    restarted_planner = AsyncMock(return_value='{"kind":"review","reason":"真实回顾"}')
    runtime.chat.activity.planner = restarted_planner
    assert (await runtime.chat.activity.wake())["status"] == "deferred"
    restarted_planner.assert_not_awaited()
    assert runtime.rows("SELECT * FROM activity_budget")[0]["model_calls"] == 2


async def test_planner_timeout_is_bounded_and_does_not_damage_sources(runtime):
    _, memories = await runtime.seed()
    runtime.chat.settings.llm_activity_planning = True
    runtime.chat.settings.activity_max_runtime_seconds = 1
    waiting = asyncio.Event()

    async def stuck(_):
        await waiting.wait()

    runtime.chat.activity.planner = stuck
    result = await asyncio.wait_for(runtime.chat.activity.wake(), timeout=3)
    assert result["status"] == "deferred"
    assert runtime.rows("SELECT * FROM activity_budget")[0]["model_calls"] == 1
    assert await runtime.chat.memory.list(OWNER, PRIVATE) == memories
    assert runtime.rows("SELECT * FROM activities") == []


async def test_frequency_and_daily_action_limits_apply_before_new_model_calls(runtime):
    runtime.chat.settings.activity_daily_limit = 2
    runtime.chat.settings.activity_model_daily_limit = 50
    planner = runtime.planner()
    assert (await runtime.chat.activity.wake())["status"] == "rest"
    assert (await runtime.chat.activity.wake())["status"] == "deferred"
    assert planner.await_count == 1
    runtime.advance()
    assert (await runtime.chat.activity.wake())["status"] == "rest"
    runtime.advance()
    assert (await runtime.chat.activity.wake())["status"] == "deferred"
    assert planner.await_count == 2
    budget = runtime.rows("SELECT * FROM activity_budget")[0]
    assert budget["actions"] == 2 and budget["model_calls"] == 2


async def test_repeated_distinct_real_experiences_can_slowly_form_a_stable_interest(runtime):
    source, _ = await runtime.seed()
    core = (await runtime.chat.persona.get()).core
    assert (await runtime.chat.activity.wake(event_id=source))["status"] == "completed"
    await runtime.seed("我想学习天文学中的恒星知识")
    await runtime.seed("我喜欢宇宙和星系，想研究它们")
    runtime.advance(days=1)
    assert (await runtime.chat.activity.wake())["status"] == "completed"
    persona = await runtime.chat.persona.project(OWNER, PRIVATE)
    assert "天文学" in persona["evolving"].get("interests", [])
    assert (await runtime.chat.persona.get()).core == core
    assert len(await runtime.chat.goals.list(OWNER, PRIVATE)) == 1


async def test_verified_goal_completion_affects_emotion_once_without_inventing_contact_affection(
    runtime,
):
    source, memories = await runtime.seed()
    goal = await runtime.chat.goals.create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="immediate",
            title="整理已有天文来源",
            reason="依据真实交流完成一个内部研究步骤。",
            criteria="基于现有来源形成研究提纲",
            interest="天文学",
            evidence_ids=[memories[0]["id"]],
        ),
        source,
    )
    relation = await runtime.chat.social.relationship(OWNER, PRIVATE)
    assert (await runtime.chat.social.emotion(owner=OWNER, scope=PRIVATE)).intensity == 0
    result = await runtime.chat.activity.wake()
    assert result["status"] == "completed"
    assert (await runtime.chat.goals.get(goal.id, OWNER, PRIVATE)).status == "completed"
    activity = runtime.rows("SELECT * FROM activities WHERE id=?", (result["activity_id"],))[0]
    emotion = await runtime.chat.social.emotion(owner=OWNER, scope=PRIVATE)
    assert emotion.emotion == "joy" and emotion.intensity > 0
    assert emotion.event_ids == [activity["source_event"]]
    assert await runtime.chat.social.relationship(OWNER, PRIVATE) == relation
    assert (await runtime.chat.activity.wake())["status"] == "deferred"
    assert await runtime.chat.social.emotion(owner=OWNER, scope=PRIVATE) == emotion
    assert len(runtime.rows("SELECT * FROM social_events WHERE kind='activity_success'")) == 1
    await runtime.chat.close()
    await runtime.start()
    assert (
        await runtime.chat.social.emotion(owner=OWNER, scope=PRIVATE)
    ).event_ids == emotion.event_ids
    assert await runtime.chat.social.relationship(OWNER, PRIVATE) == relation


async def test_enqueued_future_activity_is_deduplicated_then_runs_only_when_due(runtime):
    # Both intended due times belong to the same local day in this scenario.
    runtime.now = (runtime.now + timedelta(days=1)).replace(
        hour=4, minute=0, second=0, microsecond=0
    )
    engine = runtime.chat.activity
    due = runtime.now + timedelta(minutes=10)
    proposal = ActivityProposal(kind="review", reason="在合适时间回顾现有资料。")
    first = await engine.enqueue(INTERNAL_OWNER, INTERNAL_SCOPE, proposal, due_at=due)
    assert await engine.enqueue(INTERNAL_OWNER, INTERNAL_SCOPE, proposal, due_at=due) == first
    await engine.wake()
    assert (
        runtime.rows("SELECT status FROM activities WHERE id=?", (first,))[0]["status"] == "pending"
    )
    assert await runtime.chat.memory.list(INTERNAL_OWNER, INTERNAL_SCOPE) == []
    runtime.advance(minutes=11)
    result = await engine.wake()
    assert result["status"] == "completed" and result["activity_id"] == first
    assert len(runtime.rows("SELECT * FROM activities")) == 1


async def test_days_offline_preserve_goals_and_expire_old_tasks_without_catchup(runtime):
    source, _ = await runtime.seed()
    assert (await runtime.chat.activity.wake(event_id=source))["status"] == "completed"
    goal = (await runtime.chat.goals.list(OWNER, PRIVATE))[0]
    for kind in ("review", "reflect", "plan_research"):
        await runtime.chat.activity.enqueue(
            OWNER,
            PRIVATE,
            ActivityProposal(kind=kind, reason="授权的未来内部活动。"),
            due_at=runtime.now + timedelta(minutes=3),
            expires_at=runtime.now + timedelta(minutes=5),
        )
    before = len(runtime.rows("SELECT * FROM memories WHERE kind='self_experience'"))
    await runtime.chat.close()
    runtime.advance(days=4)
    await runtime.start()
    assert len(runtime.rows("SELECT * FROM memories WHERE kind='self_experience'")) == before
    assert len(runtime.rows("SELECT * FROM activities WHERE status='expired'")) == 3
    restored = await runtime.chat.goals.get(goal.id, OWNER, PRIVATE)
    assert restored == goal
    recovery = runtime.rows("SELECT * FROM recoveries ORDER BY rowid DESC LIMIT 1")[0]
    assert recovery["expired_count"] == 3 and recovery["gap_seconds"] >= 4 * 86400
    assert (await runtime.chat.activity.wake())["status"] == "completed"
    assert len(runtime.rows("SELECT * FROM memories WHERE kind='self_experience'")) == before + 1
    assert len(runtime.rows("SELECT * FROM activities WHERE status='expired'")) == 3


async def test_cancel_and_emergency_stop_prevent_future_execution_and_halt_survives_restart(
    runtime,
):
    engine = runtime.chat.activity
    identifier = await engine.enqueue(
        OWNER,
        PRIVATE,
        ActivityProposal(kind="review", reason="稍后进行内部回顾。"),
        due_at=runtime.now + timedelta(minutes=3),
    )
    assert not await engine.cancel(identifier, "qq:456", PRIVATE)
    assert not await engine.cancel(identifier, OWNER, "group:1")
    assert await engine.cancel(identifier, OWNER, PRIVATE)
    await engine.halt()
    runtime.advance(minutes=5)
    assert (await engine.wake())["status"] == "deferred"
    assert (
        runtime.rows("SELECT status FROM activities WHERE id=?", (identifier,))[0]["status"]
        == "cancelled"
    )
    assert runtime.rows("SELECT * FROM memories WHERE kind='self_experience'") == []
    await runtime.chat.close()
    await runtime.start()
    assert (await runtime.chat.activity.wake())["status"] == "deferred"
    assert runtime.rows("SELECT halted FROM runtime_state")[0]["halted"] == 1


async def test_halt_during_planning_blocks_proposal_before_any_activity_is_committed(runtime):
    runtime.chat.settings.llm_activity_planning = True
    entered, release = asyncio.Event(), asyncio.Event()

    async def planner(_):
        entered.set()
        await release.wait()
        return ActivityProposal(kind="review", reason="回顾授权资料。").model_dump_json()

    runtime.chat.activity.planner = planner
    wake = asyncio.create_task(runtime.chat.activity.wake())
    await asyncio.wait_for(entered.wait(), 2)
    await runtime.chat.activity.halt()
    release.set()
    assert (await asyncio.wait_for(wake, 2))["status"] == "deferred"
    assert runtime.rows("SELECT * FROM activities") == []
    assert runtime.rows("SELECT * FROM memories WHERE kind='self_experience'") == []
    assert runtime.rows("SELECT * FROM activity_decisions")[-1]["executed"] == 0


async def test_idle_days_do_not_recursively_summarize_activity_receipts_as_new_learning(runtime):
    assert (await runtime.chat.activity.wake())["status"] == "completed"
    for _ in range(3):
        runtime.advance(days=1)
        assert (await runtime.chat.activity.wake())["status"] == "rest"
    assert len(runtime.rows("SELECT * FROM activities")) == 1
    memories = await runtime.chat.memory.list(INTERNAL_OWNER, INTERNAL_SCOPE)
    assert len(memories) == 1
    assert memories[0]["kind"] == "self_experience"


async def test_planner_context_bounds_social_history_without_truncating_authoritative_ledger(
    runtime,
):
    for _ in range(18):
        await runtime.seed("谢谢你")
    snapshot = await runtime.chat.activity.context(OWNER, PRIVATE)
    assert len(snapshot["relationship"]["history"]) == 12
    assert len(snapshot["emotion"]["event_ids"]) <= 16
    assert len(await runtime.chat.social.history(OWNER, PRIVATE)) == 18


async def test_closing_during_planning_does_not_commit_late_activity(runtime):
    runtime.chat.settings.llm_activity_planning = True
    entered, release = asyncio.Event(), asyncio.Event()

    async def planner(_):
        entered.set()
        await release.wait()
        return ActivityProposal(kind="review", reason="回顾授权资料。").model_dump_json()

    runtime.chat.activity.planner = planner
    wake = asyncio.create_task(runtime.chat.activity.wake())
    await asyncio.wait_for(entered.wait(), 2)
    closing = asyncio.create_task(runtime.chat.close())
    await asyncio.sleep(0)
    assert runtime.chat.activity._closing is True
    release.set()
    assert (await asyncio.wait_for(wake, 2))["status"] == "deferred"
    await asyncio.wait_for(closing, 2)
    assert runtime.chat.run_id is None
    assert runtime.rows("SELECT * FROM activities") == []
    assert runtime.rows("SELECT * FROM memories WHERE kind='self_experience'") == []


async def test_cancel_running_review_does_not_create_false_completed_experience(
    runtime, monkeypatch
):
    engine = runtime.chat.activity
    entered, release = asyncio.Event(), asyncio.Event()
    original = engine._perform

    async def delayed(*args):
        entered.set()
        await release.wait()
        return await original(*args)

    monkeypatch.setattr(engine, "_perform", delayed)
    wake = asyncio.create_task(engine.wake())
    await asyncio.wait_for(entered.wait(), 2)
    activity = runtime.rows("SELECT * FROM activities WHERE status='running'")[0]
    assert await engine.cancel(activity["id"], INTERNAL_OWNER, INTERNAL_SCOPE)
    release.set()
    try:
        result = await asyncio.wait_for(wake, 2)
    except asyncio.CancelledError:
        result = {"status": "interrupted"}
    assert result["status"] != "completed"
    assert (
        runtime.rows("SELECT status FROM activities WHERE id=?", (activity["id"],))[0]["status"]
        == "cancelled"
    )
    assert await runtime.chat.memory.list(INTERNAL_OWNER, INTERNAL_SCOPE) == []


@pytest.mark.parametrize("operation", ["cancel", "halt", "close"])
async def test_stop_during_interest_execution_cannot_commit_late_persona_or_goals(
    runtime, monkeypatch, operation
):
    _, memories = await runtime.seed()
    before = await runtime.chat.persona.get()
    engine = runtime.chat.activity
    entered, release = asyncio.Event(), asyncio.Event()
    original = engine._perform

    async def delayed(*args):
        entered.set()
        await release.wait()
        return await original(*args)

    monkeypatch.setattr(engine, "_perform", delayed)
    wake = asyncio.create_task(engine.wake())
    await asyncio.wait_for(entered.wait(), 2)
    activity = runtime.rows("SELECT * FROM activities WHERE status='running'")[0]
    closing = None
    if operation == "cancel":
        assert await engine.cancel(activity["id"], OWNER, PRIVATE)
    elif operation == "halt":
        await engine.halt()
    else:
        closing = asyncio.create_task(runtime.chat.close())
        await asyncio.sleep(0)
        assert engine._closing is True
    release.set()
    try:
        result = await asyncio.wait_for(wake, 2)
    except asyncio.CancelledError:
        result = {"status": "interrupted"}
    if closing:
        await asyncio.wait_for(closing, 2)
    assert result["status"] != "completed"
    assert await runtime.chat.persona.get() == before
    assert await runtime.chat.goals.list(OWNER, PRIVATE, include_closed=True) == []
    assert await runtime.chat.memory.list(OWNER, PRIVATE) == memories


async def test_deleting_real_source_removes_goals_activity_summaries_and_decision_shadows(runtime):
    source, memories = await runtime.seed()
    memory_id = memories[0]["id"]
    assert (await runtime.chat.activity.wake(event_id=source))["status"] == "completed"
    runtime.advance()
    assert (await runtime.chat.activity.wake())["status"] == "completed"
    queued = {row["id"]: row["dedup_key"] for row in runtime.rows("SELECT * FROM activities")}
    assert await runtime.chat.memory.delete(OWNER, PRIVATE, memory_id)
    assert await runtime.chat.goals.list(OWNER, PRIVATE, include_closed=True) == []
    assert_private_activity_tombstones(runtime, queued)
    assert runtime.rows("SELECT * FROM goal_history") == []
    assert await runtime.chat.memory.list(OWNER, PRIVATE) == []
    assert "天文学" not in json.dumps(
        await runtime.chat.persona.project(OWNER, PRIVATE), ensure_ascii=False
    )


def assert_private_activity_tombstones(runtime, queued):
    # Keep an opaque dedup tombstone when precise read closure requires it;
    # legal completed history must not be falsely relabelled as unexecuted.
    for row in runtime.rows("SELECT * FROM activities"):
        assert row["id"] in queued and row["dedup_key"] == queued[row["id"]]
        assert row["status"] not in {"pending", "running"}
        assert json.loads(row["payload"]) == {} and json.loads(row["evidence"]) == []
        assert row["decision"] == ""
        assert json.loads(row["result"])["status"] == "redacted"
    for row in runtime.rows("SELECT * FROM activity_decisions"):
        assert row["reason"] in {"source_withdrawn", "source_revision_changed"}
        assert json.loads(row["evidence"]) == []


async def test_deletion_while_planner_waits_cannot_recreate_source_or_decision_shadow(runtime):
    _, memories = await runtime.seed()
    memory_id = memories[0]["id"]
    runtime.chat.settings.llm_activity_planning = True
    entered, release = asyncio.Event(), asyncio.Event()

    async def planner(_):
        entered.set()
        await release.wait()
        return ActivityProposal(
            kind="develop_interest",
            reason="依据刚才的真实交流形成兴趣。",
            topic="天文学",
            evidence_ids=[memory_id],
        ).model_dump_json()

    runtime.chat.activity.planner = planner
    wake = asyncio.create_task(runtime.chat.activity.wake())
    await asyncio.wait_for(entered.wait(), 2)
    assert await runtime.chat.memory.delete(OWNER, PRIVATE, memory_id)
    release.set()
    assert (await asyncio.wait_for(wake, 2))["status"] != "completed"
    assert runtime.rows("SELECT * FROM goals") == []
    assert runtime.rows("SELECT * FROM activities") == []
    assert await runtime.chat.memory.list(OWNER, PRIVATE) == []
    serialized = json.dumps(runtime.rows("SELECT * FROM activity_decisions"), ensure_ascii=False)
    assert memory_id not in serialized and "天文学" not in serialized


@pytest.mark.parametrize("when", ["completed", "planning"])
async def test_planner_omitting_citations_cannot_leave_derived_activity_after_forgetting(
    runtime, when
):
    _, memories = await runtime.seed()
    memory_id = memories[0]["id"]
    runtime.chat.settings.llm_activity_planning = True
    entered, release = asyncio.Event(), asyncio.Event()

    async def planner(_):
        entered.set()
        if when == "planning":
            await release.wait()
        # The planner has read private context even if it does not volunteer citations.
        return ActivityProposal(
            kind="review", reason="回顾刚才的私聊来源。", evidence_ids=[]
        ).model_dump_json()

    runtime.chat.activity.planner = planner
    wake = asyncio.create_task(runtime.chat.activity.wake())
    await asyncio.wait_for(entered.wait(), 2)
    if when == "completed":
        assert (await asyncio.wait_for(wake, 2))["status"] == "completed"
        assert runtime.rows("SELECT * FROM activities")
    queued = {row["id"]: row["dedup_key"] for row in runtime.rows("SELECT * FROM activities")}
    assert await runtime.chat.memory.delete(OWNER, PRIVATE, memory_id)
    release.set()
    if when == "planning":
        assert (await asyncio.wait_for(wake, 2))["status"] != "completed"
    assert_private_activity_tombstones(runtime, queued)
    assert await runtime.chat.memory.list(OWNER, PRIVATE) == []
    assert await runtime.chat.goals.list(OWNER, PRIVATE, include_closed=True) == []
    serialized = json.dumps(runtime.rows("SELECT * FROM activity_decisions"), ensure_ascii=False)
    assert memory_id not in serialized and "天文学" not in serialized


async def test_explicit_shared_source_can_drive_group_goal_and_revocation_removes_it(runtime):
    _, memories = await runtime.seed()
    memory_id = memories[0]["id"]
    assert await runtime.chat.memory.share(OWNER, PRIVATE, memory_id)
    await runtime.seed("你好", scope="group:1")
    identifier = await runtime.chat.activity.enqueue(
        OWNER,
        "group:1",
        ActivityProposal(
            kind="develop_interest",
            reason="依据已授权共享的交流来源。",
            topic="天文学",
            evidence_ids=[memory_id],
        ),
    )
    result = await runtime.chat.activity.wake()
    assert result["status"] == "completed" and result["activity_id"] == identifier
    assert len(await runtime.chat.goals.list(OWNER, "group:1")) == 1
    assert await runtime.chat.memory.share(OWNER, PRIVATE, memory_id, revoke=True)
    assert await runtime.chat.goals.list(OWNER, "group:1", include_closed=True) == []
    assert runtime.rows("SELECT * FROM activities WHERE scope='group:1'") == []
    assert runtime.rows("SELECT * FROM activity_decisions WHERE scope='group:1'") == []
    group = await runtime.chat.activity.context(OWNER, "group:1")
    assert "天文学" not in json.dumps(group, ensure_ascii=False)
    assert memory_id not in json.dumps(group)


async def test_private_state_cannot_enter_another_person_or_group_activity_context(runtime):
    source, _ = await runtime.seed("谢谢你，我对天文学感兴趣")
    assert (await runtime.chat.activity.wake(event_id=source))["status"] == "completed"
    private = await runtime.chat.activity.context(OWNER, PRIVATE)
    assert private["goals"] and private["relationship"]["affection"] > 50
    for owner, scope in ((OWNER, "group:1"), ("qq:456", PRIVATE), ("qq:456", "group:1")):
        other = await runtime.chat.activity.context(owner, scope)
        assert "天文学" not in json.dumps(other, ensure_ascii=False)
        assert other["memories"] == [] and other["goals"] == [] and other["history"] == []
        assert other["emotion"]["intensity"] == 0
        assert other["relationship"]["affection"] == 50


async def test_serious_relationship_experience_changes_autonomous_activity_selection(runtime):
    source, _ = await runtime.seed()
    assert (await runtime.chat.activity.wake(event_id=source))["status"] == "completed"
    await runtime.seed("我之前故意欺骗了你，这是严重的信任问题")
    snapshot = await runtime.chat.activity.context(OWNER, PRIVATE)
    assert snapshot["relationship"]["trust"] < 50
    assert snapshot["emotion"]["intensity"] > 0
    runtime.advance()
    result = await runtime.chat.activity.wake()
    assert result["status"] == "completed"
    row = runtime.rows("SELECT kind FROM activities WHERE id=?", (result["activity_id"],))[0]
    assert row["kind"] == "reflect"
    assert len(await runtime.chat.goals.list(OWNER, PRIVATE)) == 1
    # Internal reflection does not itself repair a person's trust breach.
    assert (await runtime.chat.social.relationship(OWNER, PRIVATE)).trust == snapshot[
        "relationship"
    ]["trust"]


async def test_overdue_goal_can_be_explicitly_replanned_after_restart_without_faking_progress(
    runtime,
):
    source, _ = await runtime.seed()
    assert (await runtime.chat.activity.wake(event_id=source))["status"] == "completed"
    goal = (await runtime.chat.goals.list(OWNER, PRIVATE))[0]
    assert await runtime.chat.goals.revise(
        goal.id,
        OWNER,
        PRIVATE,
        source,
        {"due_at": runtime.now + timedelta(hours=1)},
    )
    await runtime.chat.close()
    runtime.advance(days=3)
    await runtime.start()
    paused = await runtime.chat.goals.get(goal.id, OWNER, PRIVATE)
    assert paused.status == "paused" and paused.progress == goal.progress
    assert (await runtime.chat.activity.wake())["status"] == "completed"
    replanned = await runtime.chat.goals.get(goal.id, OWNER, PRIVATE)
    assert replanned.status == "in_progress" and replanned.due_at > runtime.now
    assert replanned.progress == goal.progress
    assert len(runtime.rows("SELECT * FROM goals")) == 1
    assert (
        runtime.rows("SELECT kind FROM activities ORDER BY rowid DESC LIMIT 1")[0]["kind"]
        == "replan_goal"
    )


async def test_model_cannot_turn_unrelated_evidence_into_an_invented_interest(runtime):
    _, memories = await runtime.seed()
    before = await runtime.chat.persona.get()
    runtime.planner("develop_interest", topic="古代炼金术", evidence_ids=[memories[0]["id"]])
    result = await runtime.chat.activity.wake()
    assert result["status"] != "completed"
    assert await runtime.chat.persona.get() == before
    assert await runtime.chat.goals.list(OWNER, PRIVATE) == []
    assert runtime.rows("SELECT * FROM memories WHERE kind='self_experience'") == []


async def test_goal_prompt_reaches_actual_chat_generation_with_existing_p2_p3_context(runtime):
    source, _ = await runtime.seed("谢谢你，我对天文学感兴趣")
    assert (await runtime.chat.activity.wake(event_id=source))["status"] == "completed"
    captured = []

    async def provider(context):
        captured.append(context)
        assert "持续研究天文学" in context.activity_prompt
        assert "天文学" in context.persona_prompt
        assert "天文" in context.memory_prompt
        assert context.social_prompt
        assert any(turn["role"] == "user" for turn in context.history)
        return "我们可以继续整理天文学的研究问题，并为新知识寻找可靠来源。"

    response = await runtime.chat.respond(
        event_id="goal-context-reply",
        scope=PRIVATE,
        actor=OWNER,
        prompt="继续聊聊我们的兴趣和研究计划",
        generate_contextual=provider,
    )
    assert response == "我们可以继续整理天文学的研究问题，并为新知识寻找可靠来源。"
    assert len(captured) == 1


async def test_model_cannot_choose_a_goal_from_another_contact_or_scope(runtime):
    source, _ = await runtime.seed()
    assert (await runtime.chat.activity.wake(event_id=source))["status"] == "completed"
    private_goal = (await runtime.chat.goals.list(OWNER, PRIVATE))[0]
    # A different real contact supplies the pending trigger selected by the next wake.
    await runtime.seed("我对绘画感兴趣", owner="qq:456", scope="group:7")
    runtime.planner("cancel_goal", goal_id=private_goal.id)
    runtime.advance()
    result = await runtime.chat.activity.wake()
    assert result["status"] != "completed"
    assert (
        await runtime.chat.goals.get(private_goal.id, OWNER, PRIVATE)
    ).status == private_goal.status
    assert await runtime.chat.goals.list("qq:456", "group:7") == []
    assert runtime.rows("SELECT * FROM activities WHERE owner='qq:456'") == []


async def test_no_message_loop_eventually_rests_instead_of_repeating_meaningless_work(runtime):
    assert (await runtime.chat.activity.wake())["status"] == "completed"
    for _ in range(4):
        runtime.advance()
        assert (await runtime.chat.activity.wake())["status"] == "rest"
    assert len(runtime.rows("SELECT * FROM activities")) == 1
    assert len(await runtime.chat.memory.list(INTERNAL_OWNER, INTERNAL_SCOPE)) == 1


async def test_chosen_rest_consumes_only_selected_trigger_so_other_contact_is_not_starved(runtime):
    first, _ = await runtime.seed()
    second, _ = await runtime.seed("我对绘画感兴趣", owner="qq:456", scope="group:7")
    planner = runtime.planner()
    assert (await runtime.chat.activity.wake())["status"] == "rest"
    assert json.loads(planner.call_args.args[0])["relationship"]["actor"] == OWNER
    states = {
        row["event_id"]: row["processed_at"]
        for row in runtime.rows("SELECT * FROM activity_triggers")
    }
    assert states[first] is not None and states[second] is None
    runtime.advance()
    assert (await runtime.chat.activity.wake())["status"] == "rest"
    assert json.loads(planner.call_args.args[0])["relationship"]["actor"] == "qq:456"


async def test_paused_goal_does_not_starve_another_contacts_active_goal(runtime):
    source, _ = await runtime.seed()
    assert (await runtime.chat.activity.wake(event_id=source))["status"] == "completed"
    first = (await runtime.chat.goals.list(OWNER, PRIVATE))[0]
    await runtime.chat.goals.transition(
        first.id, OWNER, PRIVATE, "paused", source, reason="等待资料"
    )
    source, _ = await runtime.seed("我对绘画感兴趣", owner="qq:456", scope="group:7")
    runtime.advance()
    assert (await runtime.chat.activity.wake(event_id=source))["status"] == "completed"
    target = await runtime.chat.activity._choose_scope(None)
    assert target["owner"] == "qq:456" and target["scope"] == "group:7"


@pytest.mark.parametrize(
    "text", ["假设我对天文学感兴趣", "他说我对天文学感兴趣", "我对天文学感兴趣？"]
)
async def test_fiction_quotation_and_questions_do_not_become_autonomous_interest_evidence(
    runtime, text
):
    await runtime.seed(text)
    assert runtime.rows("SELECT * FROM activity_triggers") == []
    assert (await runtime.chat.activity.wake())["status"] == "completed"
    assert await runtime.chat.goals.list(OWNER, PRIVATE) == []
    assert "天文学" not in json.dumps(
        await runtime.chat.persona.project(OWNER, PRIVATE), ensure_ascii=False
    )


async def test_sqlite_enqueue_failure_preserves_prior_memory_persona_and_social_data(
    runtime, monkeypatch
):
    _, memories = await runtime.seed("谢谢你，我对天文学感兴趣")
    persona = await runtime.chat.persona.get()
    relation = await runtime.chat.social.relationship(OWNER, PRIVATE)
    original_connect = runtime.chat.store._connect
    failed = False

    class FailingConnection:
        def __init__(self, wrapped):
            self.wrapped = wrapped

        def __getattr__(self, name):
            return getattr(self.wrapped, name)

        def execute(self, sql, *args):
            nonlocal failed
            if sql.startswith("INSERT INTO activities") and not failed:
                failed = True
                raise sqlite3.OperationalError("injected enqueue storage failure")
            return self.wrapped.execute(sql, *args)

    monkeypatch.setattr(
        runtime.chat.store, "_connect", lambda: FailingConnection(original_connect())
    )
    result = await runtime.chat.activity.wake()
    assert failed and result["status"] == "failed"
    assert await runtime.chat.memory.list(OWNER, PRIVATE) == memories
    assert await runtime.chat.persona.get() == persona
    assert await runtime.chat.social.relationship(OWNER, PRIVATE) == relation
    assert runtime.rows("SELECT * FROM activities") == []
    assert await runtime.chat.goals.list(OWNER, PRIVATE) == []
    assert runtime.rows("SELECT * FROM activity_decisions")[-1]["executed"] == 0
