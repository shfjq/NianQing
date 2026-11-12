"""T1-B1 ingress through real AstrBot objects; QQ delivery/model calls are captured."""

import hashlib
import importlib
import json
from types import SimpleNamespace

import pytest
from test_astrbot import dialogue_keys, extraction_rows, official_pipeline, qq_message

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


def bridge_module(runtime):
    # PluginManager reload replaces its package: never retain classes across loads.
    package = runtime.module_path.rsplit(".", 1)[0]
    return importlib.import_module(package + ".nianqing.host_bridge")


@pytest.mark.parametrize("group,mention", [(None, False), (20001, False), (20001, True)])
async def test_ingress_native_message_keeps_legacy_and_neutral_contracts(
    loaded_plugin, group, mention
):
    runtime, plugin = loaded_plugin.runtime, loaded_plugin.plugin
    assert isinstance(plugin._ingress, bridge_module(runtime).TrustedMessageBridge)
    event = await qq_message(runtime, "原生消息", group=group, at_self=mention, message_id=19001)
    converted = plugin._ingress.qq_event(event, text="受信宿主处理后的文字")
    assert converted is not None
    row, message = converted.legacy, converted.message
    actor, scope = dialogue_keys(event)
    assert row == plugin._qq_inbound(event, "受信宿主处理后的文字")
    assert (row.actor, row.scope) == (actor, scope)
    assert row.event_id == json.dumps([scope, "19001"])
    assert row.at_self is mention and row.group_id == (str(group) if group else None)
    assert message.source.driver_id == "astrbot.onebot11"
    assert message.source.account.namespace == "qq.uin"
    assert message.sender.subject_id == "10001"
    assert message.privacy.actor_key == actor and message.privacy.scope_key == scope
    assert message.event_id == row.event_id and message.native_id == "19001"
    assert message.content[0].text == "受信宿主处理后的文字"
    assert any(part.kind == "mention" for part in message.content) is mention
    assert converted.provider_origin == event.unified_msg_origin
    context = plugin._ingress.reply_context(event)
    assert (context.actor, context.scope, context.event_id) == (actor, scope, row.event_id)
    assert context.personal_qq is True


async def test_ingress_no_raw_host_message_preserves_existing_command_path(loaded_plugin):
    runtime, plugin = loaded_plugin.runtime, loaded_plugin.plugin
    event = runtime.event("念晴 宿主标准消息", message_id="host-opaque-id")
    assert getattr(event.message_obj, "raw_message", None) is None
    assert plugin._ingress.is_personal_qq(event)
    assert plugin._ingress.is_command(event)
    assert plugin._qq_inbound(event).message_id == "host-opaque-id"
    result = await runtime.dispatch(event)
    assert "宿主标准消息" in str(result)
    assert len(runtime.providers.providers["session-model"].calls) == 1


async def test_ingress_person_cross_group_identity_and_temporary_private_scope(loaded_plugin):
    runtime, plugin = loaded_plugin.runtime, loaded_plugin.plugin
    first = await qq_message(runtime, "群一", group=20001, message_id=19002)
    second = await qq_message(runtime, "群二", group=20002, message_id=19003)
    private = await qq_message(runtime, "临时私聊", message_id=19004)
    # OneBot temporary private messages may retain the source group as context.
    private.message_obj.raw_message["group_id"] = 20001
    private.message_obj.raw_message["sub_type"] = "group"
    rows = [plugin._ingress.qq_event(event) for event in (first, second, private)]
    assert all(row is not None for row in rows)
    assert len({row.legacy.actor for row in rows}) == 1
    assert len({row.legacy.scope for row in rows}) == 3
    assert rows[-1].legacy.group_id is None
    assert rows[-1].message.conversation.kind == "private"
    assert rows[-1].message.conversation.conversation_id == "10001"
    assert rows[-1].legacy.scope == dialogue_keys(private)[1]


async def test_ingress_friend_request_preserves_flag_fingerprint(loaded_plugin):
    runtime, plugin = loaded_plugin.runtime, loaded_plugin.plugin
    payload = {
        "post_type": "request",
        "request_type": "friend",
        "user_id": 10002,
        "flag": "stable-sensitive-handle",
        "comment": "真实申请说明",
    }
    first, second = await runtime.qq_event(payload), await runtime.qq_event(payload)
    assert first.message_obj.message_id != second.message_obj.message_id
    a, b = plugin._ingress.qq_event(first), plugin._ingress.qq_event(second)
    assert (
        a.legacy.event_id
        == b.legacy.event_id
        == json.dumps(["qq-request", "qq-test", "99999", payload["flag"]])
    )
    assert a.legacy.kind == a.message.kind == "friend_request"
    assert a.legacy.text == payload["comment"] and a.message.request_handle == payload["flag"]
    assert plugin._ingress.reply_context(first) is None
    first.message_obj.raw_message["flag"] = True
    assert plugin._qq_inbound(first) is None


async def test_ingress_poke_preserves_raw_hash_and_ignores_echoes(loaded_plugin):
    runtime, plugin = loaded_plugin.runtime, loaded_plugin.plugin
    payload = {
        "post_type": "notice",
        "notice_type": "notify",
        "sub_type": "poke",
        "user_id": 10001,
        "target_id": 99999,
        "group_id": 20001,
        "time": 1_794_000_000,
    }
    first, second = await runtime.qq_event(payload), await runtime.qq_event(payload)
    key = {name: payload.get(name) for name in ("time", "seq", "user_id", "target_id", "group_id")}
    fingerprint = hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()
    row = plugin._ingress.qq_event(first)
    assert row.message.kind == "poke"
    assert row.legacy.event_id == json.dumps(["qq-poke", "qq-test", "99999", fingerprint])
    assert row.legacy.event_id == plugin._qq_inbound(second).event_id
    assert plugin._ingress.reply_context(first) is None
    assert plugin._qq_inbound(await runtime.qq_event({**payload, "target_id": 10003})) is None
    assert (
        plugin._qq_inbound(
            await runtime.qq_event({**payload, "user_id": 99999, "target_id": 10001})
        )
        is None
    )


@pytest.mark.parametrize(
    "patch",
    [
        {"post_type": "meta_event"},
        {"post_type": "message_sent"},
        {"post_type": "notice", "notice_type": "group_increase", "sub_type": "approve"},
    ],
)
async def test_ingress_unsupported_raw_event_cannot_fall_back_to_model(loaded_plugin, patch):
    runtime, plugin = loaded_plugin.runtime, loaded_plugin.plugin
    event = await qq_message(runtime, "/念晴 不应送给模型", message_id=19005)
    event.message_obj.raw_message.update(patch)
    assert plugin._qq_inbound(event) is None
    assert plugin._ingress.reply_context(event) is None
    assert [result async for result in plugin._reply(event, "不应送给模型")] == []
    assert runtime.providers.providers["session-model"].calls == []
    assert runtime.qq_bot.calls == []


@pytest.mark.parametrize(
    "patch",
    [
        {"self_id": 99998},
        {"user_id": 10002},
        {"sender": {"user_id": 10002}},
        {"group_id": 20002},
        {"message_type": "private"},
        {"message_id": 19007},
    ],
)
async def test_ingress_raw_and_host_identity_conflicts_are_rejected(loaded_plugin, patch):
    runtime, plugin = loaded_plugin.runtime, loaded_plugin.plugin
    event = await qq_message(runtime, "字段冲突", group=20001, message_id=19006)
    event.message_obj.raw_message.update(patch)
    assert plugin._qq_inbound(event) is None
    assert plugin._ingress.reply_context(event) is None
    plugin._register_qq_transport(event)
    assert not plugin.service.qq.adapters
    assert runtime.qq_bot.calls == []


@pytest.mark.parametrize("invalid", [None, True, 10001.0, "10001\n"])
async def test_ingress_invalid_ids_are_not_coerced_to_personal_uin(loaded_plugin, invalid):
    runtime, plugin = loaded_plugin.runtime, loaded_plugin.plugin
    raw_event = await qq_message(runtime, "无效原始身份", message_id=19008)
    raw_event.message_obj.raw_message["user_id"] = invalid
    assert plugin._qq_inbound(raw_event) is None
    for field in ("self_id", "sender", "message_id"):
        event = runtime.event("念晴 无效宿主身份", message_id="valid-host-id")
        if field == "sender":
            event.message_obj.sender.user_id = invalid
        else:
            setattr(event.message_obj, field, invalid)
        assert plugin._qq_inbound(event) is None
        assert plugin._ingress.reply_context(event) is None


async def test_ingress_requires_real_host_event_and_does_not_map_official_openid(loaded_plugin):
    from astrbot.core.platform.platform_metadata import PlatformMetadata

    runtime, plugin = loaded_plugin.runtime, loaded_plugin.plugin
    fake = SimpleNamespace(get_platform_name=lambda: "aiocqhttp")
    assert not plugin._ingress.is_personal_qq(fake)
    assert plugin._ingress.qq_event(fake) is None
    assert plugin._ingress.reply_context(fake) is None
    official = runtime.event("念晴 官方机器人", sender="openid-user")
    official.platform_meta = PlatformMetadata(
        name="qq_official", description="not a personal QQ account", id="qq-test"
    )
    official.message_obj.self_id = "application-openid"
    assert not plugin._ingress.is_personal_qq(official)
    assert plugin._qq_inbound(official) is None
    plugin._register_qq_transport(official)
    assert not plugin.service.qq.adapters
    context = plugin._ingress.reply_context(official)
    assert context is not None and context.personal_qq is False
    assert json.loads(context.actor) == ["qq_official", "application-openid", "openid-user"]


@pytest.mark.parametrize(
    "mismatch", ["session_target", "platform_instance", "host_scene", "unknown_scene"]
)
async def test_ingress_wrong_session_is_not_reinterpreted_by_reply(loaded_plugin, mismatch):
    from astrbot.core.platform import MessageType

    runtime, plugin = loaded_plugin.runtime, loaded_plugin.plugin
    event = await qq_message(runtime, "/念晴 不可信会话", group=20001, message_id=19009)
    if mismatch == "session_target":
        event.session_id = "20002"
    elif mismatch == "platform_instance":
        event.session.platform_id = "another-qq-instance"
    elif mismatch == "host_scene":
        event.message_obj.type = MessageType.FRIEND_MESSAGE
    else:
        event.message_obj.type = "unknown_scene"
    assert plugin._qq_inbound(event) is None
    assert plugin._ingress.reply_context(event) is None
    assert [result async for result in plugin._reply(event, "不可信会话")] == []
    assert runtime.providers.providers["session-model"].calls == []


async def test_ingress_real_host_session_isolation_keeps_original_storage_keys(loaded_plugin):
    from astrbot.core.event_bus import EventBus

    runtime, plugin = loaded_plugin.runtime, loaded_plugin.plugin
    event = await qq_message(runtime, "独立群会话", group=20001, message_id=19010)
    original_actor, original_scope = dialogue_keys(event)
    EventBus._apply_session_isolation(None, event, {"platform_settings": {"unique_session": True}})
    assert event.get_extra("_session_isolated") is True
    assert event.session_id == "10001_20001"
    converted = plugin._ingress.qq_event(event)
    actor, scope = dialogue_keys(event)
    assert converted is not None
    assert actor == original_actor and scope != original_scope
    assert (converted.legacy.actor, converted.legacy.scope) == (actor, scope)
    assert converted.legacy.event_id == json.dumps([scope, "19010"])
    assert converted.provider_origin == event.unified_msg_origin
    assert converted.message.conversation.conversation_id == "20001"
    event.set_extra("_session_isolated", False)
    assert plugin._qq_inbound(event) is None  # A composite session is not a model-supplied mapping.


async def test_ingress_nonqq_explicit_host_command_remains_available(loaded_plugin):
    from astrbot.core.platform.platform_metadata import PlatformMetadata

    runtime, plugin = loaded_plugin.runtime, loaded_plugin.plugin
    event = runtime.event("念晴 保留其他宿主平台", sender="telegram-user")
    event.platform_meta = PlatformMetadata(name="telegram", description="test", id="qq-test")
    assert plugin._qq_inbound(event) is None
    result = await runtime.dispatch(event)
    assert "保留其他宿主平台" in str(result)
    assert len(runtime.providers.providers["session-model"].calls) == 1
    assert runtime.qq_bot.calls == []


@pytest.mark.parametrize("changed", ["session", "group", "sender"])
async def test_ingress_model_wait_cannot_redirect_reply_or_provider_origin(loaded_plugin, changed):
    runtime, plugin = loaded_plugin.runtime, loaded_plugin.plugin
    event = runtime.event(
        "念晴 私密回复不应被改投", group="20001", message_id="route-before-model-" + changed
    )
    original_origin = event.unified_msg_origin
    provider = runtime.providers.providers["session-model"]

    def change_destination(_call):
        if changed == "session":
            event.session_id = "20002"
        elif changed == "group":
            event.message_obj.group_id = "20002"
        else:
            event.message_obj.sender.user_id = "10002"
        return "只属于原先场景的私密回复"

    provider.responder = change_destination
    assert [result async for result in plugin._reply(event, "私密回复不应被改投")] == []
    assert len(provider.calls) == 1
    assert runtime.providers.selections == [original_origin]
    assert event.sent_texts == [] and runtime.qq_bot.calls == []


async def test_ingress_durable_message_dedup_survives_plugin_restart(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "t1b1-dedup-restart", "qq": {"enabled": True, "allow_private": True}}
    )
    pipeline = await official_pipeline(runtime)
    original = await qq_message(runtime, "只回复一次并持久化", message_id=19011)
    original_id = plugin._qq_inbound(original).event_id
    await pipeline.execute(original)
    plugin = await runtime.load()
    duplicate = await qq_message(runtime, "只回复一次并持久化", message_id=19011)
    assert plugin._qq_inbound(duplicate).event_id == original_id
    await (await official_pipeline(runtime)).execute(duplicate)
    assert len(runtime.providers.providers["session-model"].calls) == 1
    assert len([call for call in runtime.qq_bot.calls if call[0] == "send_private_msg"]) == 1


async def test_ingress_keeps_permissions_private_scope_and_source_withdrawal(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "t1b1-source-withdrawal", "qq": {"enabled": True, "allow_private": False}}
    )
    provider = runtime.providers.providers["session-model"]
    provider.extractor = extraction_rows
    pipeline = await official_pipeline(runtime)
    await pipeline.execute(await qq_message(runtime, "未授权普通私聊", message_id=19012))
    assert provider.calls == [] and runtime.qq_bot.calls == []
    introduced = await qq_message(runtime, "/念晴 我喜欢喝乌龙茶", message_id=19013)
    await pipeline.execute(introduced)
    actor, scope = dialogue_keys(introduced)
    memory = (await plugin.service.memory.list(actor, scope))[0]
    calls = len(provider.calls)
    denied = await runtime.dispatch(
        runtime.event(f"念晴 记忆 撤销来源 {memory['id']}", group="20001", message_id="t1b1-denied")
    )
    assert "未找到当前场景有权" in str(denied)
    assert await plugin.service.memory.list(actor, scope)
    result = await runtime.dispatch(
        runtime.event(f"念晴 记忆 撤销来源 {memory['id']}", message_id="t1b1-withdraw")
    )
    assert "已撤销来源" in str(result)
    assert len(provider.calls) == calls
    reloaded = await runtime.load()
    remaining = await reloaded.service.memory.list(actor, scope)
    assert all(row["id"] != memory["id"] for row in remaining)
    assert "乌龙茶" not in str(remaining)
    with reloaded.store._connect() as conn:
        for table in ("memory_revisions", "memory_fts"):
            assert (
                conn.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE memory_id=?", (memory["id"],)
                ).fetchone()[0]
                == 0
            )


async def test_ingress_native_tool_binding_rejects_invalid_qq_source(loaded_plugin):
    from pydantic import BaseModel, ConfigDict

    class Inputs(BaseModel):
        model_config = ConfigDict(strict=True, extra="forbid")
        query: str

    runtime, plugin = loaded_plugin.runtime, loaded_plugin.plugin
    event = await qq_message(runtime, "无效工具绑定", message_id=19014)
    event.message_obj.raw_message["user_id"] = 10002
    with pytest.raises(ValueError, match="verified host message"):
        plugin.service.tools.register_native(
            plugin.context, event, "nianqing_t1b1_invalid", Inputs, side_effects=False
        )
    assert runtime.providers.providers["session-model"].calls == []
    assert runtime.qq_bot.calls == []


async def test_ingress_native_tool_execution_rechecks_frozen_host_scope(loaded_plugin, monkeypatch):
    from unittest.mock import AsyncMock

    from astrbot.core.agent.tool import FunctionTool
    from astrbot.core.provider.func_tool_manager import FunctionToolManager
    from pydantic import BaseModel, ConfigDict

    class Inputs(BaseModel):
        model_config = ConfigDict(strict=True, extra="forbid")
        query: str

    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "t1b1-native-changed-scope"})
    event = runtime.event("工具绑定场景", group="20001", message_id="t1b1-native-origin")
    context = plugin._ingress.reply_context(event)
    await plugin.service.respond(
        event_id=context.event_id,
        actor=context.actor,
        scope=context.scope,
        prompt="你好",
        generate=AsyncMock(return_value="你好"),
    )
    invoked = []

    async def handler(received_event, query):
        invoked.append((received_event, query))
        return "不应执行"

    name = "nianqing_t1b1_native"
    manager = FunctionToolManager()
    manager.func_list.append(
        FunctionTool(
            name=name,
            description="local test",
            parameters={
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
            handler=handler,
        )
    )
    monkeypatch.setattr(plugin.context.provider_manager, "llm_tools", manager, raising=False)
    policy = plugin.settings.tools
    policy.enabled, policy.allowed_names, policy.allowed_scopes = True, [name], [context.scope]
    plugin.service.tools.register_native(plugin.context, event, name, Inputs, side_effects=False)
    event.message_obj.group_id = "20002"
    event.message_obj.session_id = "20002"
    event.session_id = "20002"
    result = await plugin.service.tools.invoke(
        call_id="t1b1-native-route-changed",
        event_id=context.event_id,
        actor=context.actor,
        scope=context.scope,
        name=name,
        arguments={"query": "probe"},
    )
    assert result.status == "denied" and result.reason == "host_event_changed"
    assert invoked == [] and runtime.qq_bot.calls == []
