"""Regression checks for autonomy cancellation, runtime ownership and source withdrawal."""

import asyncio
import json
import threading
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from nianqing.activity import ActivityProposal
from nianqing.config import Settings
from nianqing.goals import GoalDraft
from nianqing.service import ChatService
from nianqing.storage import Storage

OWNER = "qq:123"
PRIVATE = "private:123"
SECRET = "私聊秘密代号星河"


class FenceRuntime:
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
        service = ChatService(settings, Storage(self.path))
        service.activity.clock = lambda: self.now
        service.social.clock = lambda: self.now
        await service.start()
        self.services.append(service)
        return service

    def rows(self, sql, args=()):
        conn = self.services[-1].store._connect()
        try:
            return [dict(row) for row in conn.execute(sql, args).fetchall()]
        finally:
            conn.close()

    async def chat(self, service, text="我对天文学感兴趣"):
        self.counter += 1
        event_id = f"fence-real-chat-{self.counter}"
        assert (
            await service.respond(
                event_id=event_id,
                actor=OWNER,
                scope=PRIVATE,
                prompt=text,
                generate=AsyncMock(return_value="我会认真对待这次真实交流。"),
            )
            == "我会认真对待这次真实交流。"
        )
        return event_id


@pytest.fixture
async def fence_runtime(tmp_path):
    runtime = FenceRuntime(tmp_path / "activity-fences.sqlite3")
    yield runtime
    for service in reversed(runtime.services):
        if service.run_id is not None:
            await service.close()


@pytest.mark.parametrize("stop", ["cancel", "halt", "close", "timeout"])
async def test_stopped_activity_cannot_commit_a_dispatched_persona_thread(
    fence_runtime, monkeypatch, stop
):
    """The thread has been dispatched but has not begun its write transaction."""
    runtime = fence_runtime
    service = await runtime.start(activity_max_runtime_seconds=1 if stop == "timeout" else 30)
    await runtime.chat(service)
    before = await service.persona.get()
    before_memories = await service.memory.list(OWNER, PRIVATE)
    entered, finished = asyncio.Event(), asyncio.Event()
    release = threading.Event()
    loop = asyncio.get_running_loop()
    original = service.persona._change

    def delayed_change(*args, **kwargs):
        loop.call_soon_threadsafe(entered.set)
        try:
            if not release.wait(5):
                raise TimeoutError("The regression test did not release the worker")
            return original(*args, **kwargs)
        finally:
            loop.call_soon_threadsafe(finished.set)

    monkeypatch.setattr(service.persona, "_change", delayed_change)
    wake = asyncio.create_task(service.activity.wake())
    closing = None
    try:
        await asyncio.wait_for(entered.wait(), 2)
        activity = runtime.rows("SELECT id FROM activities WHERE status='running'")[0]
        if stop == "cancel":
            assert await service.activity.cancel(activity["id"], OWNER, PRIVATE)
        elif stop == "halt":
            await service.activity.halt()
        elif stop == "close":
            closing = asyncio.create_task(service.close())
            await asyncio.sleep(0)
            assert service.activity._closing is True
        else:
            # asyncio.to_thread keeps running after the await is cancelled by timeout.
            result = await asyncio.wait_for(wake, 3)
            assert result["status"] == "failed"
        release.set()
        await asyncio.wait_for(finished.wait(), 2)
        result = await asyncio.wait_for(wake, 2)
        assert result["status"] != "completed"
        if closing is not None:
            await asyncio.wait_for(closing, 2)
    finally:
        release.set()
        await asyncio.gather(wake, return_exceptions=True)
        if closing is not None:
            await asyncio.gather(closing, return_exceptions=True)
    assert await service.persona.get() == before
    assert await service.goals.list(OWNER, PRIVATE, include_closed=True) == []
    assert await service.memory.list(OWNER, PRIVATE) == before_memories
    assert runtime.rows("SELECT * FROM memories WHERE kind='self_experience'") == []


async def test_a_new_runtime_fences_a_waiting_old_planner_and_old_shutdown(fence_runtime):
    runtime = fence_runtime
    old = await runtime.start(llm_activity_planning=True)
    old_run_id = old.run_id
    entered, release = asyncio.Event(), asyncio.Event()

    async def planner(_):
        entered.set()
        await release.wait()
        return ActivityProposal(kind="review", reason="回顾授权资料。").model_dump_json()

    old.activity.planner = planner
    wake = asyncio.create_task(old.activity.wake())
    try:
        await asyncio.wait_for(entered.wait(), 2)
        current = await runtime.start()
        assert current.run_id != old_run_id
        release.set()
        result = await asyncio.wait_for(wake, 2)
        assert result["status"] != "completed"
        assert runtime.rows("SELECT * FROM activities") == []
        assert runtime.rows("SELECT * FROM events WHERE run_id=?", (old_run_id,)) == []
        await old.close()
        state = runtime.rows("SELECT run_id,stopped_at FROM runtime_state")[0]
        assert state == {"run_id": current.run_id, "stopped_at": None}
        runtime.now += timedelta(minutes=2)
        assert (await current.activity.wake())["status"] == "completed"
        rows = runtime.rows(
            "SELECT e.run_id FROM activities a JOIN events e ON e.id=a.source_event"
        )
        assert rows == [{"run_id": current.run_id}]
    finally:
        release.set()
        await asyncio.gather(wake, return_exceptions=True)


@pytest.mark.parametrize("kind", ["replan_goal", "pause_goal", "cancel_goal"])
async def test_model_reason_cannot_leave_a_goal_shadow_after_source_deletion(fence_runtime, kind):
    runtime = fence_runtime
    service = await runtime.start()
    source = await runtime.chat(service)
    assert (await service.activity.wake(event_id=source))["status"] == "completed"
    goal = (await service.goals.list(OWNER, PRIVATE))[0]
    secret_event = await runtime.chat(service, f"我喜欢咖啡，{SECRET}")
    secret_memory = next(
        m
        for m in await service.memory.list(OWNER, PRIVATE)
        if m["source_event"] == secret_event and m["kind"] == "fact"
    )
    assert secret_memory["id"] not in goal.evidence_ids
    service.settings.llm_activity_planning = True
    service.activity.planner = AsyncMock(
        return_value=ActivityProposal(
            kind=kind,
            goal_id=goal.id,
            reason=f"因为{SECRET}，需要调整已有目标。",
        ).model_dump_json()
    )
    runtime.now += timedelta(minutes=2)
    assert (await service.activity.wake())["status"] == "completed"
    # Retain the real planner proposal until its own input source is withdrawn.
    assert SECRET in json.dumps(runtime.rows("SELECT * FROM activities"), ensure_ascii=False)
    assert await service.memory.delete(OWNER, PRIVATE, secret_memory["id"])
    remaining = await service.goals.get(goal.id, OWNER, PRIVATE)
    assert remaining is not None
    assert remaining.evidence_ids == goal.evidence_ids
    persisted = [
        remaining.model_dump(mode="json"),
        *runtime.rows("SELECT * FROM goal_history"),
        *runtime.rows("SELECT * FROM activities"),
        *runtime.rows("SELECT * FROM activity_decisions"),
    ]
    assert SECRET not in json.dumps(persisted, ensure_ascii=False)


async def test_same_named_children_under_different_parents_keep_their_own_links(fence_runtime):
    service = await fence_runtime.start()
    event = await fence_runtime.chat(service, "你好")

    async def create(title, level="long_term", parent_id=None):
        return await service.goals.create(
            OWNER,
            PRIVATE,
            GoalDraft(
                level=level,
                parent_id=parent_id,
                title=title,
                reason="根据实际交流安排内部工作。",
                criteria="完成子目标并复核结果",
            ),
            event,
        )

    parent_a, parent_b = await create("整理天文学"), await create("整理历史")
    child_a = await create("整理来源", "stage", parent_a.id)
    child_b = await create("整理来源", "stage", parent_b.id)
    assert child_a.id != child_b.id
    assert child_a.parent_id == parent_a.id
    assert child_b.parent_id == parent_b.id
    assert (await create("整理来源", "stage", parent_b.id)).id == child_b.id
    assert len(await service.goals.list(OWNER, PRIVATE)) == 4


async def test_renaming_a_child_only_checks_name_conflicts_within_its_parent(fence_runtime):
    service = await fence_runtime.start()
    event = await fence_runtime.chat(service, "你好")
    parents = []
    children = []
    for index in range(2):
        parent = await service.goals.create(
            OWNER,
            PRIVATE,
            GoalDraft(
                level="long_term",
                title=f"独立研究{index}",
                reason="实际交流后的内部计划。",
                criteria="完成子目标并复核结果",
            ),
            event,
        )
        parents.append(parent)
        children.append(
            await service.goals.create(
                OWNER,
                PRIVATE,
                GoalDraft(
                    level="stage",
                    parent_id=parent.id,
                    title=f"整理资料{index}",
                    reason="为当前目标整理已有资料。",
                    criteria="完成子目标并复核结果",
                ),
                event,
            )
        )
    assert await service.goals.revise(
        children[1].id, OWNER, PRIVATE, event, {"title": children[0].title}
    )
    revised = await service.goals.get(children[1].id, OWNER, PRIVATE)
    assert revised.title == children[0].title
    assert revised.parent_id == parents[1].id
