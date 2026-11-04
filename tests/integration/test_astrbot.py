"""Compatibility tests against the pinned, installed AstrBot, never import stubs."""

import copy
import json
import sqlite3

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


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
    saved_config = json.loads(runtime.config_path.read_text(encoding="utf-8"))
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
    from astrbot.core.pipeline.context import PipelineContext
    from astrbot.core.pipeline.process_stage.stage import ProcessStage
    from astrbot.core.pipeline.respond.stage import RespondStage
    from astrbot.core.pipeline.scheduler import PipelineScheduler
    from astrbot.core.pipeline.waking_check.stage import WakingCheckStage

    runtime = loaded_plugin.runtime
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
