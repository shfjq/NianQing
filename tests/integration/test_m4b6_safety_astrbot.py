"""M4-B6 on pinned AstrBot, synthetic Provider/QQ boundaries only."""

import json

import pytest
from test_astrbot import dialogue_keys
from test_dialogue_reads_astrbot import event_key
from test_prepare_safety_astrbot import introduce

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]

AGREE = "我明确同意与你建立特殊亲密关系。"
END = "我决定结束我们的特殊亲密关系。"
SPECIAL_REPLY = "合成特殊关系阶段回复743。"


def rows(plugin, table):
    with plugin.store._connect() as conn:
        return [dict(r) for r in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]


async def handshake(runtime, plugin, prefix):
    provider = runtime.providers.providers["session-model"]
    provider.responder = lambda call: "收到你的明确陈述。"
    user = runtime.event("念晴 " + AGREE, message_id=prefix + "-user")
    assert await runtime.dispatch(user) == ["收到你的明确陈述。"]
    provider.responder = lambda call: AGREE
    character = runtime.event("念晴 你是否也同意这段明确关系？", message_id=prefix + "-character")
    assert await runtime.dispatch(character) == [AGREE]
    owner, scope = dialogue_keys(user)
    arguments = {
        "actor": owner,
        "scope": scope,
        "user_event": event_key(user),
        "character_event": event_key(character),
        "user_evidence": AGREE,
        "character_evidence": AGREE,
        "authorized": True,
    }
    assert await plugin.service.social.consent(**arguments)
    return provider, owner, scope, user, character, arguments


async def test_new_proved_consent_reaches_chat_and_ending_preserves_legal_history(loaded_plugin):
    runtime = loaded_plugin.runtime
    assert runtime.version == "4.29.4"
    plugin = await runtime.load({"data_path": "m4b6-framework-consent"})
    provider, owner, scope, _user, _character, arguments = await handshake(runtime, plugin, "b6")
    assert (await plugin.service.social.relationship(owner, scope)).relationship_type == "special"
    assert await plugin.service.social.consent(**arguments)
    assert len([r for r in rows(plugin, "audit") if r["category"] == "consent_sources_v1"]) == 1

    provider.responder = lambda call: SPECIAL_REPLY
    special = runtime.event("念晴 今天可以聊些什么", message_id="b6-special-reply")
    assert await runtime.dispatch(special) == [SPECIAL_REPLY]
    assert "双方已有明确同意的特殊关系" in provider.calls[-1]["system_prompt"]
    stale = await plugin.service.memory.prepare(owner, scope, "继续聊", fuse=False)
    assert SPECIAL_REPLY in str(stale.history)

    provider.responder = lambda call: "尊重你结束关系的要求。"
    ending = runtime.event("念晴 " + END, message_id="b6-end")
    assert await runtime.dispatch(ending) == ["尊重你结束关系的要求。"]
    before = rows(plugin, "dialogue")
    assert await plugin.service.social.end_relationship(
        owner, scope, event_key(ending), evidence=END, authorized=True
    )
    assert rows(plugin, "dialogue") == before
    assert not await plugin.service.memory.context_valid(owner, scope, stale)
    assert (await plugin.service.social.relationship(owner, scope)).relationship_type != "special"
    assert not await plugin.service.social.consent(**arguments)

    provider.responder = lambda call: "关系结束后仍尊重彼此。"
    ordinary = runtime.event("念晴 再聊聊今天", message_id="b6-after-end")
    assert await runtime.dispatch(ordinary) == ["关系结束后仍尊重彼此。"]
    assert SPECIAL_REPLY not in str(provider.calls[-1]["contexts"])
    assert "双方已有明确同意的特殊关系" not in provider.calls[-1]["system_prompt"]
    social_before = rows(plugin, "social_events")
    assert await runtime.dispatch(ordinary) == []
    assert rows(plugin, "social_events") == social_before
    assert runtime.qq_bot.calls == []


async def test_deleted_fact_blocks_reference_only_character_consent_and_history(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m4b6-framework-private-consent"})
    provider, owner, scope, tea = await introduce(runtime, plugin, "b6-source-a")
    provider.extractor = lambda call: {"memories": []}
    provider, _, _, _user, character, _arguments = await handshake(runtime, plugin, "b6-derived")
    character_id = event_key(character)
    assert not [m for m in rows(plugin, "memories") if m["source_event"] == character_id]
    assert any(
        r["event_id"] == character_id and r["memory_id"] == tea["id"]
        for r in rows(plugin, "dialogue_memory_reads")
    )
    assert await plugin.service.memory.delete(owner, scope, tea["id"])
    assert (await plugin.service.social.relationship(owner, scope)).relationship_type != "special"
    assert not [r for r in rows(plugin, "audit") if r["category"] == "consent_sources_v1"]
    assert not [
        r
        for r in rows(plugin, "audit")
        if r["category"] == "dialogue_origin_v1" and r["event_id"] == character_id
    ]
    assert not [r for r in rows(plugin, "dialogue") if r["event_id"] == character_id]
    receipt = next(
        r for r in rows(plugin, "dialogue_read_receipts") if r["event_id"] == character_id
    )
    assert receipt["status"] == "partial" and "privacy" in receipt["coverage"]
    provider.responder = lambda call: "不引用已经删除的来源。"
    event = runtime.event("念晴 普通问候", message_id="b6-after-delete")
    assert await runtime.dispatch(event) == ["不引用已经删除的来源。"]
    assert tea["content"] not in str(provider.calls[-1])
    assert AGREE not in str(provider.calls[-1]["contexts"])
    assert runtime.qq_bot.calls == []


async def test_special_relationship_never_clears_persistent_contact_refusal(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {
            "data_path": "m4b6-framework-contact-refusal",
            "qq": {"enabled": True, "allow_private": True, "start_hour": 0, "end_hour": 0},
        }
    )
    _provider, owner, scope, user, _character, arguments = await handshake(
        runtime, plugin, "b6-refusal"
    )
    route = {
        "platform_id": user.get_platform_id(),
        "self_id": user.get_self_id(),
        "user_id": user.get_sender_id(),
        "group_id": None,
        "actor": owner,
        "scope": scope,
        "event_id": event_key(user),
    }
    qq = plugin.service.qq
    await qq.ledger.inbound(
        {
            **route,
            "event_id": "b6-contact-observation",
            "kind": "message",
            "text": "真实合成互动",
            "is_friend": True,
        }
    )
    assert await qq.ledger.set_contact(
        route["platform_id"], route["self_id"], route["user_id"], declined=True
    )
    assert await plugin.service.social.consent(**arguments)
    assert (await plugin.service.social.relationship(owner, scope)).relationship_type == "special"
    decision = await qq.ledger.db(
        lambda conn: qq._authorize(conn, route, "private_message", {"text": "不应发送"}, [])
    )
    assert decision.allowed is False and decision.reason == "contact_declined"
    contact = await qq.ledger.contact(route["platform_id"], route["self_id"], route["user_id"])
    assert contact["declined"]
    assert runtime.qq_bot.calls == []
    assert json.loads(owner)[2] == route["user_id"]
