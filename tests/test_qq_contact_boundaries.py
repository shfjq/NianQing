"""Person-level contact limits survive cross-group routes and schema upgrades.

The core uses real SQLite and P0-P4 services. The QQ transport is a capture fixture;
no account or network operation is performed.
"""

import json
import sqlite3
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from schema_fixtures import remove_v2_extensions_for_legacy_fixture
from test_qq_social import PLATFORM, SELF, USER, Runtime

from nianqing.goals import GoalDraft
from nianqing.qq_adapter import QQResult
from nianqing.service import ChatService
from nianqing.storage import Storage

GROUP = "77777"
OTHER = "23456"


@pytest.fixture
async def runtime(tmp_path):
    rig = Runtime(tmp_path / "contact-boundaries.sqlite3")
    await rig.start()
    yield rig
    for chat in reversed(rig.services):
        if chat.run_id is not None:
            await chat.close()


async def two_unanswered(runtime):
    private, _ = await runtime.seed()
    await runtime.seed(group=GROUP)
    for index in range(2):
        operation = await runtime.operation(private, dedup_key=f"unanswered-{index}")
        assert (await runtime.chat.qq.execute(operation))["status"] == "sent"
        runtime.advance(days=1)
    assert (await runtime.chat.qq.ledger.contact(PLATFORM, SELF, USER))["unanswered"] == 2
    return private


async def test_group_overhearing_does_not_count_as_a_reply_to_private_contact(runtime):
    private = await two_unanswered(runtime)
    event = runtime.event("大家看到了今天的比赛吗", group=GROUP, at_self=False)
    assert (await runtime.chat.qq.observe(event))["reply"] is False
    assert (await runtime.chat.qq.ledger.contact(PLATFORM, SELF, USER))["unanswered"] == 2
    operation = await runtime.operation(private, dedup_key="still-no-response")
    assert (await runtime.chat.qq.execute(operation))["status"] == "denied"


@pytest.mark.parametrize("group", [None, GROUP])
async def test_direct_private_or_addressed_group_interaction_can_reset_unanswered(runtime, group):
    private = await two_unanswered(runtime)
    await runtime.chat.qq.observe(
        runtime.event("我们接着聊上次的话题吧", group=group, at_self=bool(group))
    )
    assert (await runtime.chat.qq.ledger.contact(PLATFORM, SELF, USER))["unanswered"] == 0
    operation = await runtime.operation(private, dedup_key="actual-interaction")
    assert (await runtime.chat.qq.execute(operation))["status"] == "sent"


async def test_private_refusal_cannot_be_bypassed_by_group_mention(runtime):
    private, _ = await runtime.seed()
    group, _ = await runtime.seed(group=GROUP)
    await runtime.chat.qq.observe(runtime.event("不要再联系我"))
    operation = await runtime.operation(
        group, "group_message", payload={"text": "你好", "at_id": USER}
    )
    assert (await runtime.chat.qq.execute(operation))["status"] == "denied"
    assert runtime.adapter.calls == []
    # A behavioral stop flag is not permission to disclose the private statement.
    snapshot = await runtime.chat.activity.context(group["actor"], group["scope"])
    assert "不要再联系我" not in json.dumps(snapshot, ensure_ascii=False)
    contacts = await runtime.chat.qq.ledger.targets()
    assert "不要再联系我" not in json.dumps(contacts, ensure_ascii=False)
    assert private["actor"] == group["actor"]


@pytest.mark.parametrize("preference", ["dnd", "blocked"])
async def test_contact_preference_applies_to_targeted_group_mention_without_silencing_others(
    runtime, preference
):
    group, _ = await runtime.seed(group=GROUP)
    other, _ = await runtime.seed(user=OTHER, group=GROUP)
    policy = type(runtime.chat.settings.qq).model_validate(
        {
            **runtime.chat.settings.qq.model_dump(),
            "per_contact": {USER: {preference: True}},
        }
    )
    runtime.chat.settings.qq = policy
    blocked = await runtime.operation(
        group, "group_message", payload={"text": "你好", "at_id": USER}, dedup_key="blocked-target"
    )
    assert (await runtime.chat.qq.execute(blocked))["status"] == "denied"
    allowed = await runtime.operation(
        other,
        "group_message",
        payload={"text": "一起聊聊吧", "at_id": OTHER},
        dedup_key="other-target",
    )
    assert (await runtime.chat.qq.execute(allowed))["status"] == "sent"
    assert [call[2]["at_id"] for call in runtime.adapter.calls] == [OTHER]


async def test_personal_refusal_applies_to_a_new_group_route_and_only_person_can_restore(runtime):
    await runtime.seed()
    await runtime.chat.qq.observe(runtime.event("不要再联系我"))
    new_group = runtime.event("今天阳光很好", group="88888")
    await runtime.chat.qq.observe(new_group)
    other = runtime.event("可以继续联系我", user=OTHER, group="88888", at_self=True)
    await runtime.chat.qq.observe(other)
    route = runtime.route(group="88888")
    operation = await runtime.operation(
        route,
        "group_message",
        payload={"text": "你好", "at_id": USER},
        dedup_key="new-route-still-refused",
    )
    assert (await runtime.chat.qq.execute(operation))["status"] == "denied"
    await runtime.chat.qq.observe(runtime.event("可以继续联系我", group="88888", at_self=True))
    restored = await runtime.operation(
        route,
        "group_message",
        payload={"text": "我们慢慢聊", "at_id": USER},
        dedup_key="person-restored",
    )
    assert (await runtime.chat.qq.execute(restored))["status"] == "sent"


@pytest.mark.parametrize("status", ["verified", "unknown"])
async def test_terminal_destructive_episode_does_not_block_next_contacts_turn(runtime, status):
    await runtime.seed(user=OTHER)
    for text in (
        "我曾经故意泄露你的秘密",
        "我故意欺骗了你，隐瞒了重要事实",
        "我之前故意骗你，利用过你的信任",
    ):
        runtime.advance()
        route, _ = await runtime.seed(text)
    assert (await runtime.chat.social.relationship(route["actor"], route["scope"])).trust < 35
    runtime.chat.settings.qq.allow_delete_friend = True
    runtime.adapter.result = QQResult(status=status)
    first = await runtime.chat.qq.tick()
    assert first["status"] == status
    assert [call[0] for call in runtime.adapter.calls] == ["delete_friend"]
    runtime.advance()
    runtime.adapter.result = QQResult(status="sent", external_id="other-contact-message")
    second = await runtime.chat.qq.tick()
    assert second["status"] == "sent"
    assert [(call[0], call[1]) for call in runtime.adapter.calls] == [
        ("delete_friend", USER),
        ("private_message", OTHER),
    ]
    budget = await runtime.chat.qq.ledger.db(
        lambda conn: conn.execute("SELECT sum(actions) FROM activity_budget").fetchone()[0]
    )
    assert budget == 2


async def test_schema4_upgrade_and_backup_restore_keep_all_core_state_and_pending_routes(
    runtime, tmp_path
):
    route, evidence = await runtime.seed("谢谢你，我对天文学感兴趣")
    goal = await runtime.chat.goals.create(
        route["actor"],
        route["scope"],
        GoalDraft(
            level="long_term",
            title="继续研究天文学",
            reason="真实交流形成研究兴趣",
            criteria="积累可核查资料",
            evidence_ids=evidence,
        ),
        route["event_id"],
    )
    persona = await runtime.chat.persona.get()
    memories = await runtime.chat.memory.list(route["actor"], route["scope"])
    relation = await runtime.chat.social.relationship(route["actor"], route["scope"])
    emotion = await runtime.chat.social.emotion(owner=route["actor"], scope=route["scope"])
    with runtime.chat.store._connect() as conn:
        old_social = [dict(row) for row in conn.execute("SELECT * FROM social_events")]
        old_goal = dict(conn.execute("SELECT * FROM goals WHERE id=?", (goal.id,)).fetchone())
    assert relation.history and emotion.event_ids
    await runtime.chat.close()
    with sqlite3.connect(runtime.path) as conn:
        remove_v2_extensions_for_legacy_fixture(conn)
        for table in ("tool_calls", "qq_operations", "qq_requests", "qq_contacts", "qq_inbound"):
            conn.execute(f"DROP TABLE {table}")
        conn.execute("PRAGMA user_version=4")
    await runtime.start()
    assert await runtime.chat.persona.get() == persona
    assert await runtime.chat.memory.list(route["actor"], route["scope"]) == memories
    # Exact V2 inputs were deliberately removed. Preserve the complete raw
    # history, but never call newly captured heads the old writer's evidence.
    with runtime.chat.store._connect() as conn:
        assert [dict(row) for row in conn.execute("SELECT * FROM social_events")] == old_social
        assert (
            dict(conn.execute("SELECT * FROM goals WHERE id=?", (goal.id,)).fetchone()) == old_goal
        )
    assert (await runtime.chat.social.relationship(route["actor"], route["scope"])).history == []
    assert (
        await runtime.chat.social.emotion(owner=route["actor"], scope=route["scope"])
    ).event_ids == []
    assert await runtime.chat.goals.get(goal.id, route["actor"], route["scope"]) is None
    provider = AsyncMock(return_value="duplicate must not call provider")
    assert (
        await runtime.chat.respond(
            event_id=route["event_id"],
            actor=route["actor"],
            scope=route["scope"],
            prompt="重复事件",
            generate=provider,
        )
        is None
    )
    provider.assert_not_awaited()
    with sqlite3.connect(runtime.path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == Storage.SCHEMA_VERSION
        assert conn.execute("SELECT count(*) FROM qq_operations").fetchone()[0] == 0
    await runtime.chat.qq.observe(runtime.event("收到，我们稍后继续"))
    operation = await runtime.operation(
        runtime.route(), due_at=runtime.now + timedelta(hours=1), dedup_key="after-upgrade-future"
    )
    backup = tmp_path / "restored" / "nianqing.sqlite3"
    await runtime.chat.store.backup(backup)
    restored = ChatService(runtime.chat.settings, Storage(backup))
    restored.activity.clock = lambda: runtime.now
    restored.social.clock = lambda: runtime.now
    from nianqing.privacy_journal import JournalError

    with pytest.raises(JournalError):
        await restored.start()
    assert restored.run_id is None
    # Preserve all migration/backup data assertions without activating a raw
    # database copy or replaying its pending platform operations.
    assert await restored.persona.get() == persona
    assert await restored.goals.get(goal.id, route["actor"], route["scope"]) is None
    with restored.store._connect() as conn:
        assert (
            dict(conn.execute("SELECT * FROM goals WHERE id=?", (goal.id,)).fetchone()) == old_goal
        )
    assert (await restored.qq.ledger.operation(operation))["status"] == "pending"
    assert await restored.qq.ledger.contact(PLATFORM, SELF, USER) is not None
    assert await restored.memory.list(route["actor"], route["scope"]) == memories
