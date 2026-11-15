"""Compatibility tests against the pinned, installed AstrBot, never import stubs."""

import asyncio
import copy
import json
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


@pytest.mark.parametrize("permission", ["member", "admin"])
async def test_p61_native_gateway_preserves_official_tool_permission(
    loaded_plugin, monkeypatch, permission
):
    from unittest.mock import AsyncMock

    from astrbot.core import sp
    from astrbot.core.agent.tool import FunctionTool
    from astrbot.core.provider.func_tool_manager import FunctionToolManager
    from pydantic import BaseModel, ConfigDict

    class Inputs(BaseModel):
        model_config = ConfigDict(strict=True, extra="forbid")
        query: str

    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "p61-native-" + permission})
    event = runtime.event("仅本地工具测试", message_id="p61-" + permission)
    actor, scope = dialogue_keys(event)
    event_id = json.dumps([scope, str(event.message_obj.message_id)])
    await plugin.service.respond(
        event_id=event_id,
        actor=actor,
        scope=scope,
        prompt="你好",
        generate=AsyncMock(return_value="你好"),
    )
    invoked = []

    async def handler(received_event, query):
        invoked.append(received_event)
        return "local:" + query

    name = "nianqing_p61_probe"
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
    previous = await sp.global_get("tool_permissions", {})
    await sp.global_put("tool_permissions", {"_default": {name: permission}})
    try:
        policy = plugin.settings.tools
        policy.enabled, policy.allowed_names, policy.allowed_scopes = True, [name], [scope]
        plugin.service.tools.register_native(
            plugin.context, event, name, Inputs, side_effects=False
        )
        result = await plugin.service.tools.invoke(
            call_id="native-call",
            event_id=event_id,
            actor=actor,
            scope=scope,
            name=name,
            arguments={"query": "probe"},
        )
        assert result.status == ("denied" if permission == "admin" else "returned")
        assert len(invoked) == (0 if permission == "admin" else 1)
        if permission == "member":
            assert result.text == "local:probe" and invoked[0] is event
    finally:
        await sp.global_put("tool_permissions", previous)


def dialogue_keys(event):
    actor = json.dumps(
        [event.get_platform_name(), event.get_self_id(), event.get_sender_id()], ensure_ascii=False
    )
    scope = json.dumps(
        [event.get_platform_id(), event.get_self_id(), event.unified_msg_origin], ensure_ascii=False
    )
    return actor, scope


def extraction_rows(call):
    """A deterministic, instrumented extractor at the external model boundary."""
    statement = json.loads(call["prompt"])["statement"]
    candidates = (
        ("我喜欢喝乌龙茶", "fact", "preference:饮品", "用户喜欢喝乌龙茶"),
        ("我现在喜欢喝咖啡", "fact", "preference:饮品", "用户现在喜欢喝咖啡"),
        ("我的爱好是木工", "person", "hobby:木工", "用户的爱好是木工"),
        ("我家的门禁是734291", "fact", "home:access_code", "用户家的门禁是734291"),
        ("我读了一篇天文文章", "recent_event", "event:article", "用户读了天文文章"),
        ("我参观了天文馆", "recent_event", "event:planetarium", "用户参观了天文馆"),
        ("我观察了月亮", "recent_event", "event:moon", "用户观察了月亮"),
    )
    return {
        "memories": [
            {"kind": kind, "key": key, "content": content, "evidence": quote, "confidence": 0.8}
            for quote, kind, key, content in candidates
            if quote in statement
        ]
    }


def recall_response(call):
    """Only return a remembered fact when it actually reaches the model input."""
    if call["prompt"] == "你还记得我喜欢喝什么吗":
        if "咖啡" in call["system_prompt"]:
            return "你现在喜欢喝咖啡。"
        if "乌龙茶" in call["system_prompt"]:
            return "你喜欢喝乌龙茶。"
        return "当前没有可靠的饮品记忆。"
    return "本地测试回复。"


async def official_pipeline(runtime):
    from astrbot.core.pipeline.context import PipelineContext
    from astrbot.core.pipeline.process_stage.stage import ProcessStage
    from astrbot.core.pipeline.respond.stage import RespondStage
    from astrbot.core.pipeline.scheduler import PipelineScheduler
    from astrbot.core.pipeline.waking_check.stage import WakingCheckStage

    config = copy.deepcopy(dict(runtime.context.get_config()))
    config["wake_prefix"] = ["/"]
    config["provider_settings"]["enable"] = True
    config["platform_settings"]["segmented_reply"]["enable"] = False
    context = PipelineContext(config, runtime.manager, "integration")
    scheduler = PipelineScheduler(context)
    # Exercise all command-to-delivery stages. Access/rate/content checks are separate.
    scheduler.stages = [WakingCheckStage(), ProcessStage(), RespondStage()]
    for stage in scheduler.stages:
        await stage.initialize(context)
    return scheduler


async def test_official_loader_reads_schema_and_initializes(loaded_plugin):
    runtime, plugin = loaded_plugin.runtime, loaded_plugin.plugin
    assert runtime.version == "4.29.4"
    assert plugin.__class__.__name__ == "NianQingPlugin"
    assert runtime.star_map[runtime.module_path].name == runtime.name
    assert plugin.settings.enabled is True
    assert plugin.settings.character_name == "念晴"
    assert plugin.service is not None
    assert plugin.store is not None
    assert list((runtime.root / "data" / "plugin_data").rglob("nianqing.sqlite3"))
    saved_config = json.loads(runtime.config_path.read_text(encoding="utf-8-sig"))
    assert saved_config["model_timeout_seconds"] == 45


async def test_command_filter_preserves_multiword_prompt_and_uses_session_provider(loaded_plugin):
    runtime = loaded_plugin.runtime
    event = runtime.event("念晴 你好 今天 聊聊 astronomy", message_id="multiword")
    texts = await runtime.dispatch(event)
    assert texts == ["session-model: 你好 今天 聊聊 astronomy"]
    calls = runtime.providers.providers["session-model"].calls
    assert len(calls) == 1
    assert calls[0]["prompt"] == "你好 今天 聊聊 astronomy"
    assert "念晴" in calls[0]["system_prompt"]
    assert event.unified_msg_origin in runtime.providers.selections
    assert runtime.providers.providers["configured-model"].calls == []


async def test_explicit_provider_and_relative_data_path_survive_official_reload(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"provider_id": "configured-model", "character_name": "小晴", "data_path": "portable"}
    )
    assert plugin.settings.character_name == "小晴"
    first_run_id = plugin.service.run_id
    expected = (
        runtime.root / "data" / "plugin_data" / runtime.name / "portable" / "nianqing.sqlite3"
    )
    assert expected.is_file()
    event = runtime.event("念晴 测试 指定模型", message_id="configured")
    assert await runtime.dispatch(event) == ["configured-model: 测试 指定模型"]
    assert "小晴" in runtime.providers.providers["configured-model"].calls[-1]["system_prompt"]
    success, error = await runtime.manager.reload(runtime.name)
    assert success, error
    reloaded = runtime.star_map[runtime.module_path].star_cls
    assert reloaded is not plugin
    assert plugin.service.run_id is None, "official reload must terminate the previous instance"
    assert reloaded.service.run_id != first_run_id
    assert reloaded.settings.character_name == "小晴"
    assert expected.is_file()
    assert await runtime.dispatch(runtime.event("念晴 重载 后", message_id="reloaded")) == [
        "configured-model: 重载 后"
    ]
    with sqlite3.connect(expected) as connection:
        assert connection.execute(
            "SELECT stopped_at FROM runs WHERE id=?", (first_run_id,)
        ).fetchone()[0]
    assert (
        await runtime.dispatch(runtime.event("念晴 测试 指定模型", message_id="configured")) == []
    )
    assert len(runtime.providers.providers["configured-model"].calls) == 2


async def test_provider_error_becomes_safe_reply_without_leaking_exception(loaded_plugin):
    runtime = loaded_plugin.runtime
    runtime.providers.providers["session-model"].failure = RuntimeError("secret-test-token")
    texts = await runtime.dispatch(runtime.event("念晴 请求 失败", message_id="provider-error"))
    assert len(texts) == 1
    assert texts[0]
    assert "secret-test-token" not in texts[0]
    assert "session-model: 请求 失败" not in texts[0]
    with sqlite3.connect(loaded_plugin.plugin.store.path) as connection:
        assert (
            connection.execute(
                "SELECT status FROM events ORDER BY created_at DESC LIMIT 1"
            ).fetchone()[0]
            == "failed"
        )
        assert "secret-test-token" not in str(connection.execute("SELECT * FROM audit").fetchall())


async def test_private_and_group_prompts_do_not_share_conversation_context(loaded_plugin):
    runtime = loaded_plugin.runtime
    private = runtime.event("念晴 私聊保密内容", sender="10001", message_id="private")
    group = runtime.event("念晴 群聊公开内容", sender="10001", group="20001", message_id="group")
    assert private.get_sender_id() == group.get_sender_id()
    assert private.unified_msg_origin != group.unified_msg_origin
    assert await runtime.dispatch(private) == ["session-model: 私聊保密内容"]
    assert await runtime.dispatch(group) == ["session-model: 群聊公开内容"]
    group_call = runtime.providers.providers["session-model"].calls[-1]
    assert "私聊保密内容" not in str(group_call)
    assert group_call.get("contexts") in (None, [])
    with sqlite3.connect(loaded_plugin.plugin.store.path) as connection:
        rows = connection.execute(
            "SELECT scope,actor FROM events WHERE id LIKE '%private%' OR id LIKE '%group%'"
        ).fetchall()
    assert len(rows) == 2
    assert rows[0][0] != rows[1][0]
    assert rows[0][1] == rows[1][1], "a QQ identity must be stable across private/group contexts"


async def test_disabled_plugin_does_not_call_model(loaded_plugin):
    runtime = loaded_plugin.runtime
    await runtime.load({"enabled": False})
    await runtime.dispatch(runtime.event("念晴 已关闭", message_id="disabled"))
    assert runtime.providers.providers["session-model"].calls == []
    assert runtime.providers.providers["configured-model"].calls == []


@pytest.mark.parametrize("group", ["", "20002"], ids=["private", "group"])
async def test_real_waking_process_and_respond_stages_deliver_once(loaded_plugin, group):
    """Regression: stop_event before yield silently prevents RespondStage delivery."""
    runtime = loaded_plugin.runtime
    scheduler = await official_pipeline(runtime)

    event = runtime.event("/念晴 真实 管线", group=group, message_id=f"pipeline-{group}")
    event.is_at_or_wake_command = False
    await scheduler.execute(event)
    assert event.sent_texts == ["session-model: 真实 管线"]
    assert event.call_llm is True, "AstrBot names its suppress-fallback flag call_llm"
    assert len(runtime.providers.providers["session-model"].calls) == 1

    duplicate = runtime.event("/念晴 真实 管线", group=group, message_id=f"pipeline-{group}")
    duplicate.is_at_or_wake_command = False
    await scheduler.execute(duplicate)
    assert duplicate.sent_texts == []
    assert len(runtime.providers.providers["session-model"].calls) == 1


async def test_p2_automatic_preference_reaches_reply_and_survives_real_reload(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "p2-preference"})
    provider = runtime.providers.providers["session-model"]
    provider.extractor = extraction_rows
    provider.responder = recall_response
    introduced = runtime.event("念晴 我喜欢喝乌龙茶", message_id="p2-preference-introduced")
    await runtime.dispatch(introduced)
    actor, scope = dialogue_keys(introduced)
    memories = await plugin.service.memory.list(actor, scope)
    assert any("乌龙茶" in item["content"] for item in memories)
    assert provider.extraction_calls

    recalled = await runtime.dispatch(
        runtime.event("念晴 你还记得我喜欢喝什么吗", message_id="p2-preference-recall")
    )
    assert recalled == ["你喜欢喝乌龙茶。"]
    assert "乌龙茶" in provider.calls[-1]["system_prompt"]
    assert provider.calls[-1]["contexts"], "finite multi-turn context must reach the real API"

    await runtime.load({"data_path": "p2-preference"})
    after_restart = await runtime.dispatch(
        runtime.event("念晴 你还记得我喜欢喝什么吗", message_id="p2-preference-restarted")
    )
    assert after_restart == ["你喜欢喝乌龙茶。"]


async def test_p2_correction_replaces_fact_and_removes_stale_context(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "p2-correction"})
    provider = runtime.providers.providers["session-model"]
    provider.extractor = extraction_rows
    provider.responder = recall_response
    introduced = runtime.event("念晴 我喜欢喝乌龙茶", message_id="p2-correction-original")
    await runtime.dispatch(introduced)
    actor, scope = dialogue_keys(introduced)
    memory_id = next(
        item["id"]
        for item in await plugin.service.memory.list(actor, scope)
        if "乌龙茶" in item["content"]
    )
    await runtime.dispatch(
        runtime.event(
            f"念晴 记忆 纠正 {memory_id} 用户现在喜欢喝咖啡", message_id="p2-correction-update"
        )
    )
    answer = await runtime.dispatch(
        runtime.event("念晴 你还记得我喜欢喝什么吗", message_id="p2-correction-recall")
    )
    assert answer == ["你现在喜欢喝咖啡。"]
    assert "乌龙茶" not in str(provider.calls[-1])
    current = await plugin.service.memory.list(actor, scope)
    assert any("咖啡" in item["content"] for item in current)
    assert all("乌龙茶" not in item["content"] for item in current)
    # The real command pipeline must persist history without feeding it back to
    # the Provider as a current fact.
    with plugin.service.store._connect() as conn:
        versions = conn.execute(
            """SELECT r.memory_id,r.status,p.write_kind,p.writer
            FROM memory_revisions r JOIN memory_revision_provenance p ON p.revision_id=r.id
            WHERE r.memory_id=? ORDER BY r.revision_no""",
            (memory_id,),
        ).fetchall()
    assert [row["status"] for row in versions] == ["corrected", "current"]
    assert [row["write_kind"] for row in versions] == ["initial", "correction"]
    assert versions[1]["writer"] == "memory.correct"
    assert {row["memory_id"] for row in versions} == {memory_id}


async def test_p2_deleting_source_removes_derived_summary_and_context(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "p2-forgetting"})
    provider = runtime.providers.providers["session-model"]
    provider.extractor = extraction_rows
    provider.responder = recall_response
    introduced = runtime.event(
        "念晴 我喜欢喝乌龙茶。我的爱好是木工", message_id="p2-forgetting-original"
    )
    await runtime.dispatch(introduced)
    actor, scope = dialogue_keys(introduced)
    memories = await plugin.service.memory.list(actor, scope)
    tea_id = next(item["id"] for item in memories if "乌龙茶" in item["content"])
    craft_id = next(item["id"] for item in memories if "木工" in item["content"])
    await runtime.dispatch(
        runtime.event(f"念晴 记忆 总结 {tea_id} {craft_id}", message_id="p2-forgetting-summary")
    )
    summaries = await plugin.service.memory.list(actor, scope)
    assert any(item["kind"] == "summary" and "乌龙茶" in item["content"] for item in summaries)
    await runtime.dispatch(
        runtime.event(f"念晴 记忆 删除 {tea_id}", message_id="p2-forgetting-delete")
    )
    assert all(
        "乌龙茶" not in item["content"] for item in await plugin.service.memory.list(actor, scope)
    )
    answer = await runtime.dispatch(
        runtime.event("念晴 你还记得我喜欢喝什么吗", message_id="p2-forgetting-recall")
    )
    assert answer == ["当前没有可靠的饮品记忆。"]
    assert "乌龙茶" not in str(provider.calls[-1])
    await runtime.load({"data_path": "p2-forgetting"})
    await runtime.dispatch(
        runtime.event("念晴 你还记得我喜欢喝什么吗", message_id="p2-forgetting-after-reload")
    )
    assert "乌龙茶" not in str(provider.calls[-1])


async def test_p2_identity_is_shared_but_private_memory_is_not(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "p2-private-boundary"})
    provider = runtime.providers.providers["session-model"]
    provider.extractor = extraction_rows
    introduced = runtime.event("念晴 我家的门禁是734291", message_id="p2-secret-private")
    await runtime.dispatch(introduced)
    actor, private_scope = dialogue_keys(introduced)
    memory = next(
        item
        for item in await plugin.service.memory.list(actor, private_scope)
        if "734291" in item["content"]
    )
    for group in ("20011", "20012"):
        question = runtime.event(
            "念晴 你知道我家的门禁吗", group=group, message_id=f"p2-secret-{group}"
        )
        group_actor, group_scope = dialogue_keys(question)
        assert group_actor == actor
        assert group_scope != private_scope
        await runtime.dispatch(question)
        assert "734291" not in str(provider.calls[-1])
        assert await plugin.service.memory.list(group_actor, group_scope) == []

    # A group command cannot grant itself access to an ID from a private scope.
    await runtime.dispatch(
        runtime.event(
            f"念晴 记忆 共享 {memory['id']}", group="20011", message_id="p2-secret-denied"
        )
    )
    assert await plugin.service.memory.list(actor, dialogue_keys(question)[1]) == []


async def test_p2_sharing_requires_explicit_owner_command(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "p2-explicit-sharing"})
    provider = runtime.providers.providers["session-model"]
    provider.extractor = extraction_rows
    introduced = runtime.event("念晴 我的爱好是木工", message_id="p2-share-original")
    await runtime.dispatch(introduced)
    actor, scope = dialogue_keys(introduced)
    memory = next(
        item for item in await plugin.service.memory.list(actor, scope) if "木工" in item["content"]
    )
    await runtime.dispatch(
        runtime.event(f"念晴 记忆 共享 {memory['id']}", message_id="p2-share-authorized")
    )
    group_event = runtime.event("念晴 你记得我的爱好吗", group="20021", message_id="p2-share-group")
    await runtime.dispatch(group_event)
    assert "木工" in provider.calls[-1]["system_prompt"]
    other_user = runtime.event(
        "念晴 你记得我的爱好吗", sender="10002", group="20021", message_id="p2-share-other-user"
    )
    await runtime.dispatch(other_user)
    assert "木工" not in str(provider.calls[-1])


async def test_p2_persona_configuration_and_evidence_layers_reach_model_after_reload(loaded_plugin):
    runtime = loaded_plugin.runtime
    config = {
        "data_path": "p2-persona",
        "character_name": "星舟",
        "character_background": "天文观测爱好者",
        "character_traits": "简洁且重证据",
        "core_values": "求真",
        "core_principles": "不捏造资料",
    }
    plugin = await runtime.load(config)
    provider = runtime.providers.providers["session-model"]
    provider.extractor = extraction_rows
    provider.responder = lambda call: (
        "我是星舟，我重视求真。"
        if "星舟" in call["system_prompt"] and "求真" in call["system_prompt"]
        else "人格未注入。"
    )
    facts = ("我读了一篇天文文章", "我参观了天文馆", "我观察了月亮")
    for number, statement in enumerate(facts):
        event = runtime.event(f"念晴 {statement}", message_id=f"p2-persona-evidence-{number}")
        assert await runtime.dispatch(event) == ["我是星舟，我重视求真。"]
    actor, scope = dialogue_keys(event)
    evidence = [item["id"] for item in await plugin.service.memory.list(actor, scope)]
    assert len(evidence) >= 3
    assert await plugin.service.persona.change(
        "evolving", "interests", ["长期天文研究"], evidence[:3], owner=actor, scope=scope
    )
    assert await plugin.service.persona.change(
        "short_term", "focus", ["今晚的月相"], evidence[:1], owner=actor, scope=scope
    )
    before = await plugin.service.persona.get()
    assert before.core.name == "星舟"
    await runtime.dispatch(runtime.event("念晴 你最近在关注什么", message_id="p2-persona-active"))
    assert "长期天文研究" in provider.calls[-1]["system_prompt"]
    assert "今晚的月相" in provider.calls[-1]["system_prompt"]
    await runtime.dispatch(
        runtime.event(
            "念晴 你最近在关注什么", group="20041", message_id="p2-persona-private-boundary"
        )
    )
    assert "长期天文研究" not in provider.calls[-1]["system_prompt"]
    assert "今晚的月相" not in provider.calls[-1]["system_prompt"]
    plugin = await runtime.load(config)
    assert (await plugin.service.persona.get()).model_dump() == before.model_dump()
    await runtime.dispatch(runtime.event("念晴 重启后继续聊", message_id="p2-persona-restarted"))
    assert "长期天文研究" in provider.calls[-1]["system_prompt"]
    await runtime.dispatch(
        runtime.event(f"念晴 记忆 删除 {evidence[0]}", message_id="p2-persona-forget-evidence")
    )
    await runtime.dispatch(
        runtime.event("念晴 删除依据后继续聊", message_id="p2-persona-after-forget")
    )
    assert "长期天文研究" not in provider.calls[-1]["system_prompt"]
    assert "今晚的月相" not in provider.calls[-1]["system_prompt"]


async def test_p2_finite_history_uses_official_messages_and_does_not_mix_users(loaded_plugin):
    from astrbot.core.agent.message import Message

    runtime = loaded_plugin.runtime
    await runtime.load(
        {"data_path": "p2-finite-history", "context_turns": 2, "context_max_chars": 2000}
    )
    provider = runtime.providers.providers["session-model"]
    for number in range(4):
        await runtime.dispatch(
            runtime.event(
                f"念晴 context-turn-{number}", group="20031", message_id=f"p2-context-{number}"
            )
        )
    history = provider.calls[-1]["contexts"]
    assert history
    assert all(isinstance(item, Message) for item in history)
    assert len(history) <= 4
    assert "context-turn-0" not in str(history)
    assert "context-turn-2" in str(history)
    assert sum(len(item.content) for item in history) <= 2000
    await runtime.dispatch(
        runtime.event(
            "念晴 another-user", sender="10002", group="20031", message_id="p2-context-other"
        )
    )
    assert provider.calls[-1]["contexts"] == []
    await runtime.dispatch(
        runtime.event("念晴 another-group", group="20032", message_id="p2-context-another-group")
    )
    assert provider.calls[-1]["contexts"] == []


async def test_p2_unavailable_model_preserves_committed_memories(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "p2-model-outage"})
    provider = runtime.providers.providers["session-model"]
    provider.extractor = extraction_rows
    event = runtime.event("念晴 我喜欢喝乌龙茶", message_id="p2-outage-original")
    await runtime.dispatch(event)
    actor, scope = dialogue_keys(event)
    before = await plugin.service.memory.list(actor, scope)
    assert before
    provider.failure = RuntimeError("local model unavailable secret-token")
    answer = await runtime.dispatch(
        runtime.event("念晴 我现在喜欢喝咖啡", message_id="p2-outage-failed")
    )
    assert "secret-token" not in str(answer)
    assert await plugin.service.memory.list(actor, scope) == before
    with sqlite3.connect(plugin.store.path) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    provider.failure = None
    provider.responder = recall_response
    assert await runtime.dispatch(
        runtime.event("念晴 你还记得我喜欢喝什么吗", message_id="p2-outage-restored")
    ) == ["你喜欢喝乌龙茶。"]


async def test_p2_natural_correction_replaces_the_same_fact_slot(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "p2-natural-correction"})
    provider = runtime.providers.providers["session-model"]
    provider.extractor = extraction_rows
    provider.responder = recall_response
    first = runtime.event("念晴 我喜欢喝乌龙茶", message_id="p2-natural-original")
    await runtime.dispatch(first)
    await runtime.dispatch(runtime.event("念晴 我现在喜欢喝咖啡", message_id="p2-natural-updated"))
    assert await runtime.dispatch(
        runtime.event("念晴 你还记得我喜欢喝什么吗", message_id="p2-natural-recalled")
    ) == ["你现在喜欢喝咖啡。"]
    actor, scope = dialogue_keys(first)
    current = await plugin.service.memory.list(actor, scope)
    assert len([item for item in current if item["key"] == "preference:饮品"]) == 1
    assert "乌龙茶" not in str(provider.calls[-1])


@pytest.mark.parametrize(
    "extraction_failure", [True, False], ids=["timeout-error", "invalid-output"]
)
async def test_p2_extraction_failure_keeps_reply_and_conservative_rule_memory(
    loaded_plugin, extraction_failure
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": f"p2-extraction-failure-{extraction_failure}"})
    provider = runtime.providers.providers["session-model"]
    if extraction_failure:
        provider.extraction_failure = RuntimeError("extractor test failure secret-token")
    else:
        provider.extractor = lambda call: "wrong-output-type"
    event = runtime.event(
        "念晴 我喜欢喝乌龙茶", message_id=f"p2-extraction-failure-{extraction_failure}"
    )
    assert await runtime.dispatch(event) == ["session-model: 我喜欢喝乌龙茶"]
    actor, scope = dialogue_keys(event)
    assert any("乌龙茶" in row["content"] for row in await plugin.service.memory.list(actor, scope))
    with sqlite3.connect(plugin.store.path) as conn:
        assert "secret-token" not in str(conn.execute("SELECT * FROM audit").fetchall())
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


async def test_p3_all_dialogue_layers_reach_official_provider_and_change_reply(loaded_plugin):
    """The answer depends on actual framework inputs, including the current event."""
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {
            "data_path": "p3-combined-dialogue",
            "character_name": "星舟",
            "core_values": "求真",
            "context_turns": 2,
        }
    )
    provider = runtime.providers.providers["session-model"]
    provider.extractor = extraction_rows
    statements = (
        "我读了一篇天文文章",
        "我参观了天文馆",
        "我观察了月亮",
        "我喜欢喝乌龙茶",
    )
    for number, statement in enumerate(statements):
        event = runtime.event(f"念晴 {statement}", message_id=f"p3-combined-{number}")
        await runtime.dispatch(event)
    actor, scope = dialogue_keys(event)
    evidence = [row["id"] for row in await plugin.service.memory.list(actor, scope)]
    assert await plugin.service.persona.change(
        "evolving", "interests", ["长期天文研究"], evidence[:3], owner=actor, scope=scope
    )
    assert await plugin.service.persona.change(
        "short_term", "focus", ["今晚的月相"], evidence[:1], owner=actor, scope=scope
    )

    def combined_response(call):
        required = (
            "星舟",
            "求真",
            "长期天文研究",
            "今晚的月相",
            "乌龙茶",
            "社交与情绪提示",
            "温暖与亲近感",
            "彼此仍在了解",
        )
        if all(token in call["system_prompt"] for token in required) and call["contexts"]:
            return "谢谢你的肯定。记得你喜欢乌龙茶，我们可以温和地接着聊今晚的月相。"
        return "对话状态没有完整到达模型。"

    provider.responder = combined_response
    scheduler = await official_pipeline(runtime)
    reply_event = runtime.event("/念晴 谢谢你，我们接着聊乌龙茶", message_id="p3-combined-reply")
    reply_event.is_at_or_wake_command = False
    await scheduler.execute(reply_event)
    assert reply_event.sent_texts == [
        "谢谢你的肯定。记得你喜欢乌龙茶，我们可以温和地接着聊今晚的月相。"
    ]
    assert len(provider.calls[-1]["contexts"]) <= 4
    state = await plugin.service.social.relationship(actor, scope)
    assert state.first_impression
    assert state.familiarity > 0
    history = await plugin.service.social.history(actor, scope)
    assert history[-1].kind == "friendly"
    canonical = next(
        row
        for row in await plugin.service.memory.list(actor, scope)
        if row["id"] == history[-1].memory_id
    )
    assert canonical["evidence"] == "谢谢你"


async def test_p3_affect_and_relationship_survive_reload_without_duplicate_or_offline_events(
    loaded_plugin,
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "p3-persistent-event"})
    event = runtime.event(
        "念晴 我故意欺骗了你，把秘密告诉了别人", message_id="p3-persistent-breach"
    )
    await runtime.dispatch(event)
    actor, scope = dialogue_keys(event)
    history = await plugin.service.social.history(actor, scope)
    before = await plugin.service.social.relationship(actor)
    emotion = await plugin.service.social.emotion(owner=actor, scope=scope)
    assert history[-1].kind == "trust_breach"
    assert emotion.emotion == "sadness" and emotion.intensity > 0
    assert before.trust < 50 and before.trust_ceiling < 100
    assert before.repair_difficulty > 1

    plugin = await runtime.load({"data_path": "p3-persistent-event"})
    assert (await plugin.service.social.relationship(actor)).model_dump() == before.model_dump()
    recovered = await plugin.service.social.emotion(owner=actor, scope=scope)
    assert recovered.emotion == "sadness"
    assert recovered.intensity == pytest.approx(emotion.intensity, rel=0.001)
    assert await runtime.dispatch(event) == []
    assert [row.model_dump() for row in await plugin.service.social.history(actor, scope)] == [
        row.model_dump() for row in history
    ]
    assert (await plugin.service.social.relationship(actor)).model_dump() == before.model_dump()

    later = await plugin.service.social.emotion(
        now=emotion.last_event_at + timedelta(days=3), owner=actor, scope=scope
    )
    assert 0 < later.intensity < recovered.intensity
    assert later.event_ids == emotion.event_ids
    assert [row.model_dump() for row in await plugin.service.social.history(actor, scope)] == [
        row.model_dump() for row in history
    ]


async def test_p3_global_identity_and_independent_relationships_keep_private_events_scoped(
    loaded_plugin,
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "p3-social-privacy"})
    provider = runtime.providers.providers["session-model"]
    private = runtime.event(
        "念晴 我故意泄露了你的秘密档案 K9-private-proof", message_id="p3-private-breach"
    )
    await runtime.dispatch(private)
    actor, private_scope = dialogue_keys(private)
    global_before = await plugin.service.social.relationship(actor)
    private_history = await plugin.service.social.history(actor, private_scope)
    for group in ("20301", "20302"):
        event = runtime.event(
            "念晴 继续聊公开的读书活动", group=group, message_id=f"p3-social-{group}"
        )
        group_actor, group_scope = dialogue_keys(event)
        assert group_actor == actor
        await runtime.dispatch(event)
        call = provider.calls[-1]
        assert "K9-private-proof" not in str(call)
        assert "重要信任经历仍影响交往意愿" not in call["system_prompt"]
        scoped = await plugin.service.social.relationship(group_actor, group_scope)
        assert scoped.trust == 50
        assert all(row.event_id != private_history[-1].event_id for row in scoped.history)
        assert (await plugin.service.social.relationship(group_actor)).trust == global_before.trust

    other = runtime.event(
        "念晴 谢谢你", sender="10302", group="20301", message_id="p3-independent-contact"
    )
    await runtime.dispatch(other)
    other_actor, other_scope = dialogue_keys(other)
    other_relation = await plugin.service.social.relationship(other_actor, other_scope)
    assert other_actor != actor
    assert other_relation.trust >= 50
    assert other_relation.affection > global_before.affection
    assert (await plugin.service.social.relationship(actor)).trust == global_before.trust


async def test_p3_preference_difference_and_unanswered_message_do_not_punish_relationship(
    loaded_plugin,
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "p3-ordinary-disagreement"})
    first = runtime.event("念晴 谢谢你", message_id="p3-preference-initial")
    await runtime.dispatch(first)
    actor, scope = dialogue_keys(first)
    before = await plugin.service.social.relationship(actor, scope)
    for number, statement in enumerate(("我的偏好和你不同", "我今天没回复消息")):
        await runtime.dispatch(
            runtime.event(f"念晴 {statement}", message_id=f"p3-ordinary-{number}")
        )
    after = await plugin.service.social.relationship(actor, scope)
    assert after.trust == before.trust
    assert after.affection == before.affection
    assert after.trust_ceiling == before.trust_ceiling
    assert after.trend != "strained"
    assert (
        "不纠缠、不愧疚施压、不报复"
        in (runtime.providers.providers["session-model"].calls[-1]["system_prompt"])
    )


async def test_p3_apology_and_actual_repair_differ_and_fact_correction_retracts_judgement(
    loaded_plugin,
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "p3-correct-social-fact"})
    original = runtime.event("念晴 我故意欺骗了你，泄露了资料", message_id="p3-correct-breach")
    await runtime.dispatch(original)
    actor, scope = dialogue_keys(original)
    breached = await plugin.service.social.relationship(actor, scope)
    history = await plugin.service.social.history(actor, scope)
    breach_memory = history[-1].memory_id
    assert breach_memory
    await runtime.dispatch(runtime.event("念晴 对不起", message_id="p3-correct-apology"))
    apology = await plugin.service.social.relationship(actor, scope)
    assert breached.trust < apology.trust < 50
    assert apology.trust_ceiling == breached.trust_ceiling
    await runtime.dispatch(
        runtime.event("念晴 我已经撤下泄露的资料", message_id="p3-correct-repair")
    )
    repaired = await plugin.service.social.relationship(actor, scope)
    assert repaired.trust > apology.trust
    assert repaired.trust_ceiling < 100
    assert repaired.trend == "repairing"
    await runtime.dispatch(
        runtime.event(
            f"念晴 记忆 纠正 {breach_memory} 当时的信息有误，并没有发生欺骗或泄露",
            message_id="p3-correct-evidence",
        )
    )
    corrected = await plugin.service.social.relationship(actor, scope)
    assert corrected.trust >= 50
    assert corrected.trust_ceiling == 100
    assert corrected.repair_difficulty == 1
    assert all(item.kind != "trust_breach" for item in corrected.history)
    await runtime.dispatch(runtime.event("念晴 澄清后继续聊", message_id="p3-correct-after-recall"))
    call = runtime.providers.providers["session-model"].calls[-1]
    assert "重要信任经历仍影响交往意愿" not in call["system_prompt"]
    assert "我故意欺骗了你" not in str(call.get("contexts"))


async def test_p3_opt_in_analysis_uses_same_official_provider_and_bounded_schema(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {
            "data_path": "p3-provider-analysis",
            "provider_id": "configured-model",
            "llm_social_analysis": True,
            "automatic_extraction": False,
        }
    )
    provider = runtime.providers.providers["configured-model"]

    def appraisal(call):
        statement = json.loads(call["prompt"])["statement"]
        return {
            "kind": "friendly",
            "emotion": "warmth",
            "intensity": 0.9,
            "importance": 0.9,
            "confidence": 0.9,
            "evidence": statement,
        }

    provider.appraiser = appraisal
    event = runtime.event("念晴 感谢你一直耐心倾听", message_id="p3-analysis-success")
    assert await runtime.dispatch(event) == ["configured-model: 感谢你一直耐心倾听"]
    assert len(provider.calls) == len(provider.appraisal_calls) == 1
    assert provider.extraction_calls == []
    assert runtime.providers.providers["session-model"].calls == []
    assert runtime.providers.selections == []
    assert provider.appraisal_calls[0]["contexts"] == []
    assert json.loads(provider.appraisal_calls[0]["prompt"]) == {"statement": "感谢你一直耐心倾听"}
    actor, scope = dialogue_keys(event)
    applied = (await plugin.service.social.history(actor, scope))[-1]
    assert applied.kind == "friendly"
    assert applied.intensity <= 0.35 and applied.importance <= 0.4
    assert "温暖与亲近感" in provider.calls[-1]["system_prompt"]


@pytest.mark.parametrize(
    "failure", ["exception", "schema", "invented-evidence", "tool-call", "wrong-role"]
)
async def test_p3_bad_model_appraisal_keeps_reply_and_committed_state(loaded_plugin, failure):
    from astrbot.core.provider.entities import LLMResponse

    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": f"p3-analysis-failure-{failure}", "llm_social_analysis": True}
    )
    provider = runtime.providers.providers["session-model"]
    prior = runtime.event("念晴 谢谢你，我喜欢喝乌龙茶", message_id=f"p3-analysis-seed-{failure}")
    await runtime.dispatch(prior)
    actor, scope = dialogue_keys(prior)
    before = await plugin.service.social.relationship(actor, scope)
    memories = await plugin.service.memory.list(actor, scope)
    provider.appraisal_calls.clear()
    valid = {
        "kind": "friendly",
        "emotion": "warmth",
        "intensity": 0.3,
        "importance": 0.2,
        "confidence": 0.8,
        "evidence": "感谢你一直耐心倾听",
    }
    if failure == "exception":
        provider.appraisal_failure = RuntimeError("appraisal unavailable secret-token")
    elif failure == "schema":
        provider.appraiser = lambda call: {**valid, "trust_delta": -100, "actor": "forged"}
    elif failure == "invented-evidence":
        provider.appraiser = lambda call: {**valid, "evidence": "用户泄露了私密资料"}
    elif failure == "tool-call":
        provider.appraiser = lambda call: LLMResponse(
            role="assistant", completion_text=json.dumps(valid), tools_call_name=["modify_trust"]
        )
    else:
        provider.appraiser = lambda call: LLMResponse(
            role="tool", completion_text=json.dumps(valid)
        )
    assert await runtime.dispatch(
        runtime.event("念晴 感谢你一直耐心倾听", message_id=f"p3-analysis-bad-{failure}")
    ) == ["session-model: 感谢你一直耐心倾听"]
    assert len(provider.appraisal_calls) == 1
    after = await plugin.service.social.relationship(actor, scope)
    assert after.trust == before.trust
    assert after.affection == before.affection
    assert after.trust_ceiling == before.trust_ceiling
    assert after.history[: len(before.history)] == before.history
    assert after.history[-1].kind == "neutral"
    assert await plugin.service.memory.list(actor, scope) == memories
    with sqlite3.connect(plugin.store.path) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert "secret-token" not in str(connection.execute("SELECT * FROM audit").fetchall())


async def test_p4_native_scheduler_registration_reload_and_plugin_only_cleanup(loaded_plugin):
    runtime, plugin = loaded_plugin.runtime, loaded_plugin.plugin
    scheduler = runtime.cron_manager.scheduler
    job = scheduler.get_job(plugin._autonomy_job_id)
    assert plugin._autonomy_scheduler is scheduler
    assert scheduler.running
    assert job.coalesce is True
    assert job.max_instances == 1
    assert job.misfire_grace_time == 60
    assert job.next_run_time > datetime.now(UTC)
    sentinel = scheduler.add_job(
        lambda: None,
        "date",
        run_date=datetime.now(UTC) + timedelta(days=1),
        id="another-plugin:sentinel",
    )
    try:
        reloaded = await runtime.load()
        assert reloaded._autonomy_scheduler is scheduler
        assert len([item for item in scheduler.get_jobs() if item.id == job.id]) == 1
        assert scheduler.get_job(sentinel.id) is not None
        await reloaded.terminate()
        assert scheduler.get_job(job.id) is None
        assert scheduler.get_job(sentinel.id) is not None
        assert scheduler.running, "a plugin must not stop AstrBot's shared scheduler"
    finally:
        scheduler.remove_job(sentinel.id)


async def test_p4_disabled_autonomy_does_not_register_a_timer(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"autonomy_enabled": False})
    assert runtime.cron_manager.scheduler.get_job(plugin._autonomy_job_id) is None
    assert plugin._autonomy_scheduler is None


async def test_p4_missing_native_manager_does_not_claim_scheduler_start(loaded_plugin):
    runtime = loaded_plugin.runtime
    original = runtime.context.cron_manager
    runtime.context.cron_manager = None
    try:
        plugin = await runtime.load({"data_path": "p4-without-cron-manager"})
        assert plugin.service is not None
        assert plugin._autonomy_scheduler is None
        assert original.scheduler.get_job(plugin._autonomy_job_id) is None
    finally:
        runtime.context.cron_manager = original


async def test_p4_native_timer_executes_internal_activity_without_chat(loaded_plugin):
    from apscheduler.events import EVENT_JOB_EXECUTED

    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "p4-real-timer"})
    scheduler = runtime.cron_manager.scheduler
    executed = asyncio.Event()
    results = []
    original_wake = plugin.service.activity.wake

    async def capture_wake(**kwargs):
        result = await original_wake(**kwargs)
        results.append(result)
        return result

    def capture_scheduler_event(event):
        if event.job_id == plugin._autonomy_job_id:
            executed.set()

    plugin.service.activity.wake = capture_wake
    scheduler.add_listener(capture_scheduler_event, EVENT_JOB_EXECUTED)
    try:
        # Trigger the registered native job, rather than directly invoking the business method.
        scheduler.modify_job(plugin._autonomy_job_id, next_run_time=datetime.now(UTC))
        await asyncio.wait_for(executed.wait(), timeout=10)
    finally:
        scheduler.remove_listener(capture_scheduler_event)
        plugin.service.activity.wake = original_wake
    assert len(results) == 1
    assert results[0]["status"] == "completed"
    assert results[0]["activity_id"]
    assert runtime.providers.providers["session-model"].calls == []
    assert runtime.providers.providers["session-model"].planning_calls == []
    with sqlite3.connect(plugin.store.path) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert connection.execute("SELECT COUNT(*) FROM dialogue").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM audit").fetchone()[0] > 1


@pytest.mark.parametrize("failure", ["exception", "schema", "tool-call", "wrong-role", "external"])
async def test_p4_planner_uses_official_provider_and_rejects_unsafe_output(loaded_plugin, failure):
    from astrbot.core.provider.entities import LLMResponse

    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {
            "data_path": f"p4-planner-{failure}",
            "provider_id": "configured-model",
            "llm_activity_planning": True,
        }
    )
    provider = runtime.providers.providers["configured-model"]
    proposal = {"kind": "review", "reason": "回顾已有真实经历"}
    if failure == "exception":
        provider.planning_failure = RuntimeError("planner unavailable secret-token")
    elif failure == "schema":
        provider.planner = lambda call: {**proposal, "trust_delta": 100, "actor": "forged"}
    elif failure == "tool-call":
        provider.planner = lambda call: LLMResponse(
            role="assistant", completion_text=json.dumps(proposal), tools_call_name=["send_message"]
        )
    elif failure == "wrong-role":
        provider.planner = lambda call: LLMResponse(
            role="tool", completion_text=json.dumps(proposal)
        )
    else:
        provider.planner = lambda call: {"kind": "send_message", "reason": "候选请求未经授权QQ操作"}
    with sqlite3.connect(plugin.store.path) as connection:
        before = {
            table: connection.execute(f"SELECT * FROM {table}").fetchall()
            for table in ("memories", "persona", "social_events", "dialogue")
        }
    await plugin.service.activity.wake(trigger="timer")
    assert len(provider.planning_calls) == 1
    assert provider.calls == provider.extraction_calls == provider.appraisal_calls == []
    assert provider.planning_calls[0]["contexts"] == []
    assert not provider.planning_calls[0].get("func_tool")
    payload = json.loads(provider.planning_calls[0]["prompt"])
    assert {
        "persona",
        "memories",
        "emotion",
        "relationship",
        "goals",
        "interests",
        "time",
    } <= payload.keys()
    assert payload["time"]["timezone"]
    with sqlite3.connect(plugin.store.path) as connection:
        for table, rows in before.items():
            assert connection.execute(f"SELECT * FROM {table}").fetchall() == rows
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert "secret-token" not in str(connection.execute("SELECT * FROM audit").fetchall())


async def test_p4_autonomous_planning_selects_native_default_without_fake_session(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "p4-default-planning-provider", "llm_activity_planning": True}
    )
    provider = runtime.providers.providers["session-model"]
    provider.planner = lambda call: {"kind": "review", "reason": "检查已有内部状态"}
    result = await plugin.service.activity.wake(trigger="timer")
    assert result["status"] == "completed"
    assert len(provider.planning_calls) == 1
    assert provider.calls == []
    assert runtime.providers.selections == [None]
    assert runtime.providers.providers["configured-model"].planning_calls == []


async def test_p4_zero_model_budget_prevents_official_provider_calls(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {
            "data_path": "p4-zero-model-budget",
            "provider_id": "configured-model",
            "llm_activity_planning": True,
            "activity_model_daily_limit": 0,
        }
    )
    await plugin.service.activity.wake(trigger="timer")
    assert runtime.providers.providers["configured-model"].planning_calls == []
    assert runtime.providers.providers["session-model"].planning_calls == []
    with sqlite3.connect(plugin.store.path) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


async def test_p4_real_chat_state_reaches_the_official_activity_planner(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {
            "data_path": "p4-linked-planning-inputs",
            "provider_id": "configured-model",
            "llm_activity_planning": True,
        }
    )
    provider = runtime.providers.providers["configured-model"]
    provider.planner = lambda call: {"kind": "review", "reason": "依据真实交流回顾当前兴趣"}
    event = runtime.event("念晴 我喜欢天文学，谢谢你", message_id="p4-planning-seed")
    await runtime.dispatch(event)
    actor, scope = dialogue_keys(event)
    event_id = json.dumps([scope, event.message_obj.message_id])
    before = await plugin.service.social.relationship(actor, scope)
    result = await plugin.service.activity.wake(trigger="event", event_id=event_id)
    assert result["status"] == "completed"
    assert len(provider.planning_calls) == 1
    payload = json.loads(provider.planning_calls[0]["prompt"])
    assert payload["persona"]["core"]["name"] == "念晴"
    assert "天文学" in json.dumps(payload["memories"], ensure_ascii=False)
    assert payload["emotion"]["emotion"] == "warmth"
    assert payload["relationship"]["actor"] == actor
    assert payload["relationship"]["affection"] > 50
    assert "我喜欢天文学" in json.dumps(payload["history"], ensure_ascii=False)
    assert provider.planning_calls[0]["contexts"] == []
    after = await plugin.service.social.relationship(actor, scope)
    assert after.affection == before.affection
    assert after.trust == before.trust


async def test_p4_private_events_are_excluded_from_group_activity_provider_inputs(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {
            "data_path": "p4-planning-scope-boundary",
            "provider_id": "configured-model",
            "llm_activity_planning": True,
        }
    )
    provider = runtime.providers.providers["configured-model"]
    provider.extractor = extraction_rows
    provider.planner = lambda call: {"kind": "review", "reason": "回顾当前群聊授权内容"}
    private = runtime.event("念晴 我家的门禁是734291，谢谢你", message_id="p4-planning-private")
    await runtime.dispatch(private)
    actor, private_scope = dialogue_keys(private)
    private_payload = await plugin.service.activity.context(actor, private_scope)
    assert "734291" in json.dumps(private_payload, ensure_ascii=False)
    group = runtime.event("念晴 我喜欢木工", group="20004", message_id="p4-planning-group")
    await runtime.dispatch(group)
    same_actor, group_scope = dialogue_keys(group)
    assert same_actor == actor
    event_id = json.dumps([group_scope, group.message_obj.message_id])
    result = await plugin.service.activity.wake(trigger="event", event_id=event_id)
    assert result["status"] == "completed"
    assert len(provider.planning_calls) == 1
    call = provider.planning_calls[0]
    payload = json.loads(call["prompt"])
    assert "734291" not in json.dumps(call, ensure_ascii=False, default=str)
    assert "木工" in json.dumps(payload["memories"], ensure_ascii=False)
    assert payload["emotion"]["emotion"] == "calm"
    assert payload["relationship"]["affection"] == 50
    assert payload["relationship"]["actor"] == actor


async def test_p4_official_admin_flag_controls_persistent_emergency_stop(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "p4-official-admin-stop"})
    denied = runtime.event("念晴 活动 急停", message_id="p4-stop-non-admin")
    assert await runtime.dispatch(denied) == ["此操作需要 AstrBot 管理员权限。"]
    with sqlite3.connect(plugin.store.path) as connection:
        assert connection.execute("SELECT halted FROM runtime_state WHERE id=1").fetchone()[0] == 0
    stop = runtime.event("念晴 活动 急停", message_id="p4-stop-admin")
    stop.role = "admin"
    assert stop.is_admin() is True
    assert await runtime.dispatch(stop) == ["自主活动已急停，重启后仍保持停止。"]
    stopped = await plugin.service.activity.wake(trigger="timer")
    assert stopped["status"] == "deferred"
    assert stopped["reason"] == "disabled_or_halted"
    plugin = await runtime.load()
    with sqlite3.connect(plugin.store.path) as connection:
        assert connection.execute("SELECT halted FROM runtime_state WHERE id=1").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM activities").fetchone()[0] == 0
    resume = runtime.event("念晴 活动 恢复", message_id="p4-resume-admin")
    resume.role = "admin"
    assert await runtime.dispatch(resume) == ["已解除急停，仍遵守频率、权限和预算。"]
    assert (await plugin.service.activity.wake(trigger="timer"))["status"] == "completed"
    assert runtime.providers.providers["session-model"].calls == []


async def test_p4_autonomous_interest_and_goal_affect_reply_and_survive_official_reload(
    loaded_plugin,
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "p4-autonomous-goal-reply", "provider_id": "configured-model"}
    )
    provider = runtime.providers.providers["configured-model"]
    event = runtime.event("念晴 我喜欢天文学", message_id="p4-autonomous-goal-seed")
    await runtime.dispatch(event)
    actor, scope = dialogue_keys(event)
    core = (await plugin.service.persona.get()).core.model_dump()
    result = await plugin.service.activity.wake(
        trigger="event", event_id=json.dumps([scope, event.message_obj.message_id])
    )
    assert result["status"] == "completed"
    goals = await plugin.service.goals.list(actor, scope)
    assert len(goals) == 1
    assert goals[0].level == "long_term"
    assert goals[0].title == "持续研究天文学"
    persona = await plugin.service.persona.project(actor, scope)
    assert "天文学" in persona["short_term"]["temporary_interests"]
    assert persona["core"] == core

    def answer_with_goal(call):
        if "持续研究天文学" in call["system_prompt"]:
            return "我计划持续研究天文学，目前还没有执行网络学习。"
        return "没有当前计划。"

    provider.responder = answer_with_goal
    assert await runtime.dispatch(
        runtime.event("念晴 说说你接下来的计划", message_id="p4-goal-reply")
    ) == ["我计划持续研究天文学，目前还没有执行网络学习。"]
    assert "当前场景的真实内部目标" in provider.calls[-1]["system_prompt"]
    reloaded = await runtime.load()
    saved = await reloaded.service.goals.list(actor, scope)
    assert [goal.model_dump() for goal in saved] == [goal.model_dump() for goal in goals]
    assert (await reloaded.service.persona.project(actor, scope)) == persona


async def qq_message(runtime, text, *, sender=10001, group=None, message_id=9001, at_self=False):
    segments = [{"type": "text", "data": {"text": text}}]
    if at_self:
        segments.insert(0, {"type": "at", "data": {"qq": "99999"}})
    payload = {
        "post_type": "message",
        "message_type": "group" if group else "private",
        "sub_type": "normal" if group else "friend",
        "user_id": sender,
        "sender": {"user_id": sender, "nickname": "QQ集成测试用户"},
        "message_id": message_id,
        "message": segments,
        "raw_message": text,
    }
    if group:
        payload["group_id"] = group
    return await runtime.qq_event(payload)


async def test_p5_disabled_filter_does_not_wake_unaddressed_group_messages(loaded_plugin):
    from astrbot.core.star.star_handler import star_handlers_registry

    runtime, plugin = loaded_plugin.runtime, loaded_plugin.plugin
    event = await qq_message(runtime, "普通群讨论", group=20001)
    handlers = star_handlers_registry.get_handlers_by_module_name(runtime.module_path)
    handler = next(item for item in handlers if item.handler_name == "qq_input")
    assert plugin.settings.qq.enabled is False
    assert not all(
        item.filter(event, runtime.context.get_config()) for item in handler.event_filters
    )
    assert runtime.qq_bot.calls == []


async def test_p5_real_onebot_private_event_replies_without_command(loaded_plugin):
    from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
        AiocqhttpMessageEvent,
    )

    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "p5-normal-private", "qq": {"enabled": True, "allow_private": True}}
    )
    event = await qq_message(runtime, "你好，我喜欢天文学", message_id=9002)
    assert isinstance(event, AiocqhttpMessageEvent)
    scheduler = await official_pipeline(runtime)
    await scheduler.execute(event)
    sends = [
        parameters for action, parameters in runtime.qq_bot.calls if action == "send_private_msg"
    ]
    assert len(sends) == 1
    assert sends[0]["user_id"] == 10001
    assert any("你好，我喜欢天文学" in part["data"]["text"] for part in sends[0]["message"])
    provider = runtime.providers.providers["session-model"]
    assert len(provider.calls) == 1
    assert (
        "近期情绪" in provider.calls[-1]["system_prompt"]
        or "情绪" in provider.calls[-1]["system_prompt"]
    )
    actor, scope = dialogue_keys(event)
    assert await plugin.service.memory.list(actor, scope)


async def test_p5_real_onebot_group_at_uses_current_scope_without_private_secret(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {
            "data_path": "p5-real-at-private-isolation",
            "qq": {"enabled": True, "allow_private": True, "allow_group": True},
        }
    )
    provider = runtime.providers.providers["session-model"]
    provider.extractor = extraction_rows
    pipeline = await official_pipeline(runtime)
    private = await qq_message(runtime, "我家的门禁是734291", message_id=9003)
    await pipeline.execute(private)
    actor, private_scope = dialogue_keys(private)
    assert "734291" in str(await plugin.service.memory.list(actor, private_scope))
    group = await qq_message(runtime, "我们聊聊木工", group=20001, message_id=9004, at_self=True)
    incoming = plugin._qq_inbound(group)
    assert incoming.at_self is True and incoming.group_id == "20001"
    await pipeline.execute(group)
    same_actor, group_scope = dialogue_keys(group)
    assert same_actor == actor and group_scope != private_scope
    sends = [
        parameters for action, parameters in runtime.qq_bot.calls if action == "send_group_msg"
    ]
    assert len(sends) == 1 and sends[0]["group_id"] == 20001
    assert "734291" not in str(provider.calls[-1])


async def test_p5_unaddressed_group_message_is_observed_without_immediate_reply(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "p5-group-observe", "qq": {"enabled": True, "allow_group": True}}
    )
    event = await qq_message(runtime, "我对天文学感兴趣，谢谢大家", group=20002, message_id=9005)
    pipeline = await official_pipeline(runtime)
    await pipeline.execute(event)
    assert not [
        call for call in runtime.qq_bot.calls if call[0] in {"send_private_msg", "send_group_msg"}
    ]
    assert runtime.providers.providers["session-model"].calls == []
    actor, scope = dialogue_keys(event)
    assert (await plugin.service.social.relationship(actor, scope)).first_impression is not None


async def test_p5_enabled_command_is_not_also_processed_as_plain_qq_input(loaded_plugin):
    runtime = loaded_plugin.runtime
    await runtime.load(
        {"data_path": "p5-command-single", "qq": {"enabled": True, "allow_private": True}}
    )
    event = await qq_message(runtime, "/念晴 只回复一次", message_id=9006)
    await (await official_pipeline(runtime)).execute(event)
    assert len(runtime.providers.providers["session-model"].calls) == 1
    assert len([call for call in runtime.qq_bot.calls if call[0] == "send_private_msg"]) == 1


async def test_p5_same_onebot_message_is_not_replied_twice(loaded_plugin):
    runtime = loaded_plugin.runtime
    await runtime.load(
        {"data_path": "p5-inbound-dedup", "qq": {"enabled": True, "allow_private": True}}
    )
    pipeline = await official_pipeline(runtime)
    for _ in range(2):
        await pipeline.execute(await qq_message(runtime, "同一条平台消息", message_id=9007))
    assert len(runtime.providers.providers["session-model"].calls) == 1
    assert len([call for call in runtime.qq_bot.calls if call[0] == "send_private_msg"]) == 1


async def test_p5_friend_request_uses_flag_instead_of_framework_random_uuid(loaded_plugin):
    runtime, plugin = loaded_plugin.runtime, loaded_plugin.plugin
    payload = {
        "post_type": "request",
        "request_type": "friend",
        "user_id": 10002,
        "flag": "stable-request-flag",
        "comment": "我们在群里聊过天文",
    }
    first = await runtime.qq_event(payload)
    second = await runtime.qq_event(payload)
    assert first.message_obj.message_id != second.message_obj.message_id
    incoming = plugin._qq_inbound(first)
    duplicate = plugin._qq_inbound(second)
    assert incoming.kind == "friend_request"
    assert incoming.request_flag == "stable-request-flag"
    assert incoming.text == payload["comment"]
    assert incoming.event_id == duplicate.event_id


async def test_p5_poke_normalization_has_stable_id_and_ignores_self_echo(loaded_plugin):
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
    first = await runtime.qq_event(payload)
    duplicate = await runtime.qq_event(payload)
    assert first.message_obj.message_id != duplicate.message_obj.message_id
    assert plugin._qq_inbound(first).kind == "poke"
    assert plugin._qq_inbound(first).event_id == plugin._qq_inbound(duplicate).event_id
    assert (
        plugin._qq_inbound(
            await runtime.qq_event({**payload, "user_id": 99999, "target_id": 10001})
        )
        is None
    )
    assert plugin._qq_inbound(await runtime.qq_event({**payload, "target_id": 10002})) is None


async def test_p5_native_notice_request_route_is_permission_gated(loaded_plugin):
    runtime = loaded_plugin.runtime
    await runtime.load({"data_path": "p5-native-notice-default-denied", "qq": {"enabled": True}})
    pipeline = await official_pipeline(runtime)
    payloads = [
        {
            "post_type": "notice",
            "notice_type": "notify",
            "sub_type": "poke",
            "user_id": 10001,
            "target_id": 99999,
        },
        {
            "post_type": "request",
            "request_type": "friend",
            "user_id": 10002,
            "flag": "native-route-request",
            "comment": "你好",
        },
    ]
    for payload in payloads:
        await pipeline.execute(await runtime.qq_event(payload))
    assert runtime.qq_bot.calls == []
    assert runtime.providers.providers["session-model"].calls == []


async def test_p5_social_tick_uses_the_existing_native_job(loaded_plugin):
    from unittest.mock import AsyncMock

    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "p5-one-native-tick", "qq": {"enabled": True}})
    original = plugin.service.qq.tick
    original_wake = plugin.service.activity.wake
    tick = AsyncMock(return_value={"status": "rest"})
    wake = AsyncMock(return_value={"status": "rest"})
    plugin.service.qq.tick = tick
    plugin.service.activity.wake = wake
    try:
        await plugin._autonomy_tick()
    finally:
        plugin.service.qq.tick = original
        plugin.service.activity.wake = original_wake
    assert tick.await_count == 1 and wake.await_count == 0
    assert (
        len(
            [
                job
                for job in runtime.cron_manager.scheduler.get_jobs()
                if job.id == plugin._autonomy_job_id
            ]
        )
        == 1
    )


async def test_p5_proactive_composition_uses_official_provider_without_tool_calls(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {
            "data_path": "p5-official-social-composition",
            "provider_id": "configured-model",
            "qq": {"enabled": True},
        }
    )
    provider = runtime.providers.providers["configured-model"]
    provider.responder = lambda call: "最近我们聊到天文学，想继续交流吗？有空再聊就好。"
    # The official composition adapter accepts the same trusted read snapshot
    # as the real social path, rather than an unverified hand-built dictionary.
    snapshot = await plugin.service.activity.context("test", "private:test", "composition-test")
    result = await plugin.service.qq.generate(snapshot)
    assert result == "最近我们聊到天文学，想继续交流吗？有空再聊就好。"
    assert len(provider.calls) == 1
    assert "[NIANQING_QQ_SOCIAL]" in provider.calls[0]["system_prompt"]
    assert provider.calls[0]["contexts"] == []
    assert not provider.calls[0].get("func_tool")
    assert runtime.providers.providers["session-model"].calls == []


async def test_p5_platform_identity_uses_official_client_read_only_query(loaded_plugin):
    runtime = loaded_plugin.runtime
    original = runtime.context.platform_manager.get_insts
    runtime.context.platform_manager.get_insts = lambda: [runtime.qq_adapter]
    try:
        plugin = await runtime.load(
            {"data_path": "p5-platform-registration", "qq": {"enabled": True}}
        )
        await plugin._register_qq_platforms()
    finally:
        runtime.context.platform_manager.get_insts = original
    assert len(runtime.qq_bot.calls) == 2
    assert all(action == "get_login_info" for action, _ in runtime.qq_bot.calls)


async def test_p5_nonqq_platform_is_not_normalized_or_registered(loaded_plugin):
    from astrbot.core.platform.platform_metadata import PlatformMetadata

    runtime, plugin = loaded_plugin.runtime, loaded_plugin.plugin
    event = runtime.event("普通文本", message_id="not-qq")
    event.platform_meta = PlatformMetadata(
        name="telegram", description="isolated", id="telegram-test"
    )
    assert plugin._qq_inbound(event) is None
    plugin._register_qq_transport(event)
    assert runtime.qq_bot.calls == []


async def test_p5_registered_native_timer_sends_through_captured_official_qq_client(loaded_plugin):
    from apscheduler.events import EVENT_JOB_EXECUTED

    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {
            "data_path": "p5-real-native-proactive-send",
            "provider_id": "configured-model",
            "qq": {"enabled": True, "allow_private": True},
        }
    )
    # The clock controls the authorization window, while the actual native job fires below.
    daytime = datetime.now(UTC).replace(hour=4, minute=0, second=0, microsecond=0)
    plugin.service.activity.clock = lambda: daytime
    runtime.qq_bot.responses["get_friend_list"] = [{"user_id": 10001}]
    provider = runtime.providers.providers["configured-model"]
    provider.responder = lambda call: "我们可以有空再继续聊上次的天文话题。"
    await (await official_pipeline(runtime)).execute(
        await qq_message(runtime, "/念晴 我喜欢天文学，谢谢你", message_id=9010)
    )
    runtime.qq_bot.calls.clear()
    provider.calls.clear()
    scheduler = runtime.cron_manager.scheduler
    executed = asyncio.Event()

    def done(event):
        if event.job_id == plugin._autonomy_job_id:
            executed.set()

    scheduler.add_listener(done, EVENT_JOB_EXECUTED)
    try:
        scheduler.modify_job(plugin._autonomy_job_id, next_run_time=datetime.now(UTC))
        await asyncio.wait_for(executed.wait(), timeout=10)
    finally:
        scheduler.remove_listener(done)
    sends = [
        parameters for action, parameters in runtime.qq_bot.calls if action == "send_private_msg"
    ]
    assert len(sends) == 1 and str(sends[0]["user_id"]) == "10001"
    assert sends[0]["message"][0]["data"]["text"] == "我们可以有空再继续聊上次的天文话题。"
    assert len(provider.calls) == 1
    assert "[NIANQING_QQ_SOCIAL]" in provider.calls[0]["system_prompt"]
    with sqlite3.connect(plugin.store.path) as connection:
        assert connection.execute("SELECT status FROM qq_operations").fetchall() == [("sent",)]


async def test_p5_explicit_command_keeps_single_social_event_when_normal_reply_permission_is_off(
    loaded_plugin,
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {
            "data_path": "p5-command-no-double-social-event",
            "qq": {"enabled": True, "allow_private": False},
        }
    )
    event = await qq_message(runtime, "/念晴 谢谢你理解我", message_id=9011)
    await (await official_pipeline(runtime)).execute(event)
    actor, scope = dialogue_keys(event)
    history = await plugin.service.social.history(actor, scope)
    assert len(history) == 1
    assert not history[0].event_id.startswith("qq-observe:")
    assert len([call for call in runtime.qq_bot.calls if call[0] == "send_private_msg"]) == 1


async def test_m1b2a_history_command_is_owner_scoped_and_never_calls_provider(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m1b2a-history"})
    provider = runtime.providers.providers["session-model"]
    provider.extractor = extraction_rows
    introduced = runtime.event("念晴 我喜欢喝乌龙茶", message_id="history-before")
    await runtime.dispatch(introduced)
    await runtime.dispatch(runtime.event("念晴 我现在喜欢喝咖啡", message_id="history-after"))
    actor, scope = dialogue_keys(introduced)
    memory = next(
        row for row in await plugin.service.memory.list(actor, scope) if "咖啡" in row["content"]
    )
    calls = len(provider.calls)
    result = await runtime.dispatch(
        runtime.event(f"念晴 记忆 历史 {memory['id']}", message_id="history-inspect")
    )
    assert "乌龙茶" in str(result) and "不作为当前事实" in str(result)
    assert len(provider.calls) == calls
    await runtime.dispatch(
        runtime.event(f"念晴 记忆 共享 {memory['id']}", message_id="history-share")
    )
    for group in ("20011", "20012"):
        denied = await runtime.dispatch(
            runtime.event(
                f"念晴 记忆 历史 {memory['id']}", group=group, message_id="history-" + group
            )
        )
        assert "乌龙茶" not in str(denied)
    assert len(provider.calls) == calls


async def test_m1b2a_source_withdrawal_command_purges_history_without_model(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m1b2a-withdrawal"})
    provider = runtime.providers.providers["session-model"]
    provider.extractor = extraction_rows
    introduced = runtime.event("念晴 我喜欢喝乌龙茶", message_id="withdraw-original")
    await runtime.dispatch(introduced)
    await runtime.dispatch(runtime.event("念晴 我现在喜欢喝咖啡", message_id="withdraw-update"))
    actor, scope = dialogue_keys(introduced)
    memory = next(
        row for row in await plugin.service.memory.list(actor, scope) if "咖啡" in row["content"]
    )
    calls = len(provider.calls)
    result = await runtime.dispatch(
        runtime.event(f"念晴 记忆 撤销来源 {memory['id']}", message_id="withdraw-request")
    )
    assert "已撤销来源" in str(result)
    assert await plugin.service.memory.list(actor, scope) == []
    registry = plugin.service.store.privacy_journal.load()
    assert any(
        record["kind"] == "intent"
        and record["action"] == "source_revoked"
        and {"memory_id": memory["id"], "owner": actor} in record["targets"]
        for record in registry
    )
    assert "乌龙茶" not in json.dumps(registry, ensure_ascii=False)
    assert "咖啡" not in json.dumps(registry, ensure_ascii=False)
    with plugin.service.store._connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM memory_revisions").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM memory_fts").fetchone()[0] == 0
    again = await runtime.dispatch(
        runtime.event(f"念晴 记忆 撤销来源 {memory['id']}", message_id="withdraw-again")
    )
    assert "未找到" in str(again) and len(provider.calls) == calls


async def test_c1_real_plugin_separates_move_correction_and_speculation(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c1-cognition"})
    provider = runtime.providers.providers["session-model"]
    introduced = runtime.event("念晴 我住在北京", message_id="c1-home")
    await runtime.dispatch(introduced)
    actor, scope = dialogue_keys(introduced)
    original = next(
        row for row in await plugin.service.memory.list(actor, scope) if row["key"] == "residence"
    )
    await runtime.dispatch(runtime.event("念晴 我搬到上海了", message_id="c1-move"))
    current = next(
        row for row in await plugin.service.memory.list(actor, scope) if row["key"] == "residence"
    )
    assert current["id"] == original["id"] and "上海" in current["content"]
    with plugin.service.store._connect() as conn:
        revisions = conn.execute(
            "SELECT status,change_kind FROM memory_revisions WHERE memory_id=? ORDER BY revision_no",
            (original["id"],),
        ).fetchall()
    assert [row["status"] for row in revisions] == ["superseded", "current"]
    assert revisions[1]["change_kind"] == "temporal_update"
    await runtime.dispatch(runtime.event("念晴 我可能准备搬到广州", message_id="c1-plan"))
    await runtime.dispatch(runtime.event("念晴 我猜小李现在住在深圳", message_id="c1-third"))
    await runtime.dispatch(runtime.event("念晴 我目前住哪里", message_id="c1-recall"))
    assert "上海" in provider.calls[-1]["system_prompt"]
    assert "广州" not in provider.calls[-1]["system_prompt"]
    assert "小李" not in provider.calls[-1]["system_prompt"]
    with plugin.service.store._connect() as conn:
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM memory_revisions WHERE memory_id=?", (original["id"],)
            ).fetchone()[0]
            == 2
        )
    group = runtime.event("念晴 我住哪里", group="20011", message_id="c1-private-boundary")
    await runtime.dispatch(group)
    assert "上海" not in str(provider.calls[-1])


async def test_c2_authenticated_claim_confirmation_withdrawal_and_privacy(loaded_plugin):
    """Real AstrBot messages/Provider dispatch, synthetic evidence and transport."""
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c2-evidence"})
    provider = runtime.providers.providers["session-model"]
    introduced = runtime.event("念晴 我可能准备搬到上海", message_id="c2-plan")
    await runtime.dispatch(introduced)
    actor, scope = dialogue_keys(introduced)
    claim = next(
        row
        for row in await plugin.service.memory.list(actor, scope)
        if row["key"].startswith("claim:")
    )
    calls = len(provider.calls)
    result = await runtime.dispatch(
        runtime.event(f"念晴 记忆 确认 {claim['id']} 我现在住在上海", message_id="c2-confirm")
    )
    assert "不是外部独立验证" in str(result)
    assert len(provider.calls) == calls  # Management never gives the model authority.
    fact = next(
        row for row in await plugin.service.memory.list(actor, scope) if row["key"] == "residence"
    )
    assert fact["epistemic"] == "reported"
    await runtime.dispatch(runtime.event("念晴 我目前住哪里", message_id="c2-recall"))
    assert "上海" in provider.calls[-1]["system_prompt"]
    denied = await runtime.dispatch(
        runtime.event(
            f"念晴 记忆 撤销证据 {claim['id']}", group="20011", message_id="c2-cross-scene"
        )
    )
    assert "未找到当前场景有权" in str(denied)
    result = await runtime.dispatch(
        runtime.event(f"念晴 记忆 撤销证据 {claim['id']}", message_id="c2-withdraw")
    )
    assert "已撤销证据" in str(result)
    await runtime.dispatch(runtime.event("念晴 我目前住哪里", message_id="c2-after-withdraw"))
    assert "上海" not in provider.calls[-1]["system_prompt"]
    result = await runtime.dispatch(
        runtime.event(f"念晴 记忆 删除 {claim['id']}", message_id="c2-delete")
    )
    assert "已删除" in str(result)
    assert await plugin.service.memory.list(actor, scope) == []
    with plugin.store._connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM memory_revisions").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM memory_fts").fetchone()[0] == 0


async def test_c2b_independent_evidence_retains_reply_context_until_privacy_delete(loaded_plugin):
    """Real framework dispatch, synthetic self-reports, no external account."""
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c2b-reassessment"})
    provider = runtime.providers.providers["session-model"]
    original = runtime.event("念晴 我可能准备搬到上海", message_id="c2b-candidate-a")
    await runtime.dispatch(original)
    actor, scope = dialogue_keys(original)
    first = next(
        r for r in await plugin.service.memory.list(actor, scope) if r["key"].startswith("claim:")
    )
    await runtime.dispatch(
        runtime.event(f"念晴 记忆 确认 {first['id']} 我现在住在上海", message_id="c2b-proof-a")
    )
    fact = next(
        r for r in await plugin.service.memory.list(actor, scope) if r["key"] == "residence"
    )
    await runtime.dispatch(runtime.event("念晴 我可能住在上海", message_id="c2b-candidate-b"))
    second = next(
        r
        for r in await plugin.service.memory.list(actor, scope)
        if r["key"].startswith("claim:") and r["id"] != first["id"]
    )
    await runtime.dispatch(
        runtime.event(f"念晴 记忆 确认 {second['id']} 我目前住在上海", message_id="c2b-proof-b")
    )
    before = len(provider.calls)
    result = await runtime.dispatch(
        runtime.event(f"念晴 记忆 撤销证据 {first['id']}", message_id="c2b-withdraw-a")
    )
    assert "独立有效" in str(result)
    assert len(provider.calls) == before
    current = next(
        r for r in await plugin.service.memory.list(actor, scope) if r["id"] == fact["id"]
    )
    assert current["epistemic"] == "reported" and current["content"] == "我目前住在上海"
    await runtime.dispatch(runtime.event("念晴 我目前住哪里", message_id="c2b-recall"))
    assert "上海" in provider.calls[-1]["system_prompt"]
    await runtime.dispatch(
        runtime.event("念晴 我目前住哪里", group="20011", message_id="c2b-group")
    )
    assert "上海" not in provider.calls[-1]["system_prompt"]
    await runtime.dispatch(runtime.event(f"念晴 记忆 删除 {first['id']}", message_id="c2b-privacy"))
    assert await plugin.service.memory.list(actor, scope) == []
    with plugin.store._connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM memory_revisions").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM memory_fts").fetchone()[0] == 0


async def test_t1a_registered_onebot_port_uses_native_client_and_existing_queue(
    loaded_plugin, monkeypatch
):
    import importlib

    runtime = loaded_plugin.runtime
    package = runtime.module_path.rsplit(".", 1)[0]
    plugin = await runtime.load(
        {
            "data_path": "t1a-compatible-port",
            "provider_id": "configured-model",
            "qq": {"enabled": True, "allow_private": True},
        }
    )
    # AstrBot reloads plugin modules; use the classes from this actual load.
    MessagePort = importlib.import_module(package + ".nianqing.communication").MessagePort
    OneBotPort = importlib.import_module(package + ".nianqing.qq_port").OneBotPort
    plugin.service.activity.clock = lambda: datetime.now(UTC).replace(hour=4, minute=0, second=0)
    runtime.qq_bot.responses["get_friend_list"] = [{"user_id": 10001}]
    event = await qq_message(runtime, "/念晴 我喜欢天文学，谢谢你", message_id=9191)
    await (await official_pipeline(runtime)).execute(event)
    port = plugin.service.qq.adapters[("qq-test", "99999")]
    assert isinstance(port, OneBotPort) and isinstance(port, MessagePort)
    captured = []
    send = port.send

    async def capture(request, *, before_dispatch):
        captured.append(request)
        return await send(request, before_dispatch=before_dispatch)

    monkeypatch.setattr(port, "send", capture)
    runtime.qq_bot.calls.clear()
    identifier = await plugin.service.qq.enqueue(
        plugin._qq_inbound(event).model_dump(),
        "private_message",
        payload={"text": "有空可以继续聊聊你感兴趣的天文。"},
    )
    result = await plugin.service.qq.execute(identifier)
    assert result["status"] == "sent" and len(captured) == 1
    request = captured[0]
    actor, scope = dialogue_keys(event)
    assert request.privacy.actor_key == actor and request.privacy.scope_key == scope
    assert request.route.target_id == "10001" and request.route.source == port.binding
    sends = [p for action, p in runtime.qq_bot.calls if action == "send_private_msg"]
    assert len(sends) == 1 and str(sends[0]["user_id"]) == "10001"
    incoming = plugin._qq_inbound(event).communication_event(
        port.binding, received_at=datetime.now(UTC)
    )
    assert incoming.privacy.actor_key == actor and incoming.privacy.scope_key == scope
    with plugin.store._connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
        row = conn.execute(
            "SELECT actor,scope,status FROM qq_operations WHERE id=?", (request.operation_id,)
        ).fetchone()
    assert tuple(row) == (actor, scope, "sent")
