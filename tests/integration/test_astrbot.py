"""Compatibility tests against the pinned, installed AstrBot, never import stubs."""

import copy
import json
import sqlite3

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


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
