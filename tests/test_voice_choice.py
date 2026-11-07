"""State choice and contact-policy boundaries over the existing SQLite services."""

import copy
import json

import pytest
from test_qq_social import Runtime
from test_tts import Backend

from nianqing.qq_adapter import QQResult
from nianqing.voice_choice import PREFERENCE_KEY, preference_statement


@pytest.fixture
async def rig(tmp_path):
    runtime = Runtime(tmp_path / "choice.sqlite3")
    await runtime.start()
    s = runtime.chat.settings
    s.tts.enabled = s.tts.chat_enabled = s.tts.send_enabled = s.tts.voice_authorized = (
        s.tts.auto_select
    ) = True
    s.tts.voice_id, s.tts.local_provider_id = "authorized-voice", "local-tts"
    s.tools.enabled = s.tools.allow_side_effects = True
    s.tools.allowed_names = ["speech.synthesize", "speech.send"]
    s.tools.daily_limit = 30
    route, _ = await runtime.seed("你好")
    s.tools.allowed_scopes = [route["scope"]]
    yield runtime, route, Backend()
    for chat in reversed(runtime.services):
        await chat.close()


@pytest.mark.parametrize(
    "text,expected",
    [
        ("不要给我发语音", "never"),
        ("以后只用文字", "never"),
        ("以后优先用语音", "prefer"),
        ("可以发语音了", "auto"),
        ("他说“以后优先用语音”", None),
        ("如果以后优先用语音", None),
        ("可以发语音吗？", None),
        ("我今天很开心", None),
    ],
)
def test_only_clear_real_user_preferences_change_policy(text, expected):
    assert preference_statement(text) == expected


async def test_preference_single_authority_other_contacts_and_deletion(rig):
    runtime, route, _ = rig
    chat = runtime.chat
    event = runtime.event("不要给我发语音")
    await chat.qq.observe(event)
    assert not await chat.voice_choice.allowed(event.actor)
    rows = [
        m for m in await chat.memory.list(event.actor, event.scope) if m["key"] == PREFERENCE_KEY
    ]
    assert len(rows) == 1
    with chat.store._connect() as conn:
        revisions = conn.execute(
            """SELECT r.id,p.source_kind FROM memory_revisions r
            JOIN memory_revision_provenance p ON p.revision_id=r.id WHERE r.memory_id=?""",
            (rows[0]["id"],),
        ).fetchall()
    assert len(revisions) == 1 and revisions[0]["source_kind"] == "user_direct"
    await chat.qq.observe(event)
    assert (
        len(
            [
                m
                for m in await chat.memory.list(event.actor, event.scope)
                if m["key"] == PREFERENCE_KEY
            ]
        )
        == 1
    )
    other = runtime.event("你好", user="12346")
    await chat.qq.observe(other)
    assert await chat.voice_choice.allowed(other.actor)
    group = runtime.event("请用语音回答", group="70001")
    await chat.qq.observe(group)
    assert not await chat.voice_choice.allowed(group.actor)
    context = await chat.memory.prepare(group.actor, group.scope, "语音")
    assert "不要给我" not in str(context.memories)
    assert await chat.memory.delete(event.actor, event.scope, rows[0]["id"])
    with chat.store._connect() as conn:
        assert not conn.execute(
            "SELECT 1 FROM memory_revisions WHERE memory_id=?", (rows[0]["id"],)
        ).fetchone()
    assert await chat.voice_choice.allowed(event.actor)
    await chat.qq.observe(event)  # Old event cannot resurrect a deleted preference.
    assert await chat.voice_choice.allowed(event.actor)
    restore = runtime.event("恢复语音")
    await chat.qq.observe(restore)
    assert await chat.voice_choice.allowed(event.actor)
    assert route["actor"] == event.actor


@pytest.mark.parametrize(
    "condition,expected",
    [
        ("default", "text"),
        ("request", "voice"),
        ("anger", "text"),
        ("trust", "text"),
        ("persona", "text"),
        ("code", "text"),
        ("budget", "text"),
        ("dnd", "text"),
    ],
)
async def test_rules_combine_actual_context_with_content_and_permissions(rig, condition, expected):
    runtime, route, _ = rig
    chat = runtime.chat
    snapshot = copy.deepcopy(await chat.activity.context(route["actor"], route["scope"]))
    statement, reply = "请用语音回答", "我们慢慢聊。"
    if condition == "default":
        statement = "今天聊什么"
    elif condition == "anger":
        snapshot["emotion"]["emotion"] = "anger"
    elif condition == "trust":
        snapshot["relationship"]["trust"] = 30
    elif condition == "persona":
        snapshot["persona"]["core"]["traits"] = "只用文字交流"
    elif condition == "code":
        reply = "运行命令 python app.py"
    elif condition == "budget":
        chat.settings.tools.request_limit = 1
    elif condition == "dnd":
        await chat.qq.ledger.set_contact(
            route["platform_id"], route["self_id"], route["user_id"], dnd=True
        )
    decision = await chat.voice_choice.decide(route, statement, reply, snapshot=snapshot)
    assert decision.transport == expected
    assert runtime.adapter.calls == []


async def test_positive_preference_does_not_make_group_private_scope_equivalent(rig):
    runtime, route, _ = rig
    chat = runtime.chat
    await chat.qq.observe(runtime.event("以后优先用语音"))
    snapshot = await chat.activity.context(route["actor"], route["scope"])
    snapshot["relationship"].update(trust=70, familiarity=20)
    snapshot["emotion"]["emotion"] = "warmth"
    assert (
        await chat.voice_choice.decide(route, "你好", "你好", snapshot=snapshot)
    ).transport == "voice"
    group = runtime.event("你好", group="70001")
    await chat.qq.observe(group)
    chat.settings.tools.allowed_scopes.append(group.scope)
    assert (
        await chat.voice_choice.decide(group.model_dump(), "你好", "你好", snapshot=snapshot)
    ).transport == "text"


async def test_private_policy_change_revokes_inflight_text_fallback(rig):
    runtime, route, _ = rig
    chat = runtime.chat
    revision = await chat.tools._db(lambda conn: chat.memory._epoch(conn, route["actor"]))
    assert await chat.voice_choice.text_allowed(route, revision=revision)
    await chat.qq.observe(runtime.event("不要给我发语音"))
    assert not await chat.voice_choice.text_allowed(route, revision=revision)


async def test_legacy_sender_cannot_ignore_a_saved_refusal(rig):
    runtime, route, backend = rig
    chat = runtime.chat
    chat.settings.tts.auto_select = False
    denied_route, _ = await runtime.seed("不要给我发语音")
    revision = await chat.tools._db(lambda conn: chat.memory._epoch(conn, route["actor"]))
    generated = await chat.tts.synthesize(
        backend,
        "测试文字",
        actor=route["actor"],
        scope=route["scope"],
        event_id=denied_route["event_id"],
        revision=revision,
    )
    assert generated.status == "generated"
    outcome = await chat.voice_sender.send(backend, generated, route=denied_route)
    assert outcome.status == "denied" and runtime.adapter.calls == []


@pytest.mark.parametrize("generation_fails", [False, True])
async def test_proactive_uses_one_existing_candidate_and_no_second_message(rig, generation_fails):
    runtime, route, backend = rig
    chat = runtime.chat
    await chat.qq.observe(runtime.event("以后优先用语音"))
    snapshot = await chat.activity.context(route["actor"], route["scope"])
    snapshot["relationship"].update(trust=70, familiarity=20)
    snapshot["emotion"]["emotion"] = "warmth"
    payload = {
        "text": "最近也在慢慢整理喜欢的话题。",
        "privacy_revision": snapshot["privacy_revision"],
    }
    identifier = await chat.qq.enqueue(
        route, "private_message", payload=payload, dedup_key="proactive-choice"
    )
    if generation_fails:
        backend.output = RuntimeError("private-model-error")
    else:
        runtime.adapter.result = QQResult(status="unknown", error="transport_timeout")
    outcome = await chat.voice_choice.proactive(
        backend, route, payload, snapshot, identifier, chat.tts, chat.voice_sender
    )
    assert len(runtime.adapter.calls) == 1
    if generation_fails:
        assert outcome["status"] == "sent"
        assert "record_path" not in runtime.adapter.calls[0][2]
    else:
        assert outcome["status"] == "unknown"
        assert "record_path" in runtime.adapter.calls[0][2]
        assert (await chat.qq.ledger.operation(identifier))["status"] == "cancelled"
    audit = await chat.tools._db(
        lambda conn: [
            dict(row)
            for row in conn.execute("SELECT * FROM audit WHERE category='qq:voice_choice'")
        ]
    )
    assert audit and "private-model-error" not in json.dumps(audit)


async def test_existing_pending_message_uses_same_choice_hook_without_resigning_draft(rig):
    runtime, route, _ = rig
    chat = runtime.chat
    original_revision = await chat.tools._db(lambda conn: chat.memory._epoch(conn, route["actor"]))
    identifier = await chat.qq.enqueue(
        route,
        "private_message",
        payload={"text": "先前已规划的文字", "privacy_revision": original_revision},
        dedup_key="pending-choice",
    )
    await chat.qq.observe(runtime.event("不要给我发语音"))
    seen = []

    async def dispatch(row, payload, snapshot, operation_id):
        seen.append((operation_id, snapshot["privacy_revision"]))
        return await chat.qq.execute(operation_id)

    chat.qq.voice_dispatch = dispatch
    await chat.qq.tick()
    assert seen == [(identifier, original_revision)]
    assert runtime.adapter.calls == []
