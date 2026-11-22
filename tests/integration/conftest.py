"""Real AstrBot fixtures; no account, cloud model, dashboard or network is started."""

import asyncio
import gc
import importlib.util
import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def astrbot_runtime(tmp_path_factory):
    if importlib.util.find_spec("astrbot") is None:
        pytest.skip("AstrBot integration extra missing; run uv sync --extra integration --frozen")

    root = tmp_path_factory.mktemp("astrbot-runtime")
    plugin_name = "astrbot_plugin_nianqing"
    destination = root / "data" / "plugins" / plugin_name
    destination.mkdir(parents=True)
    source = Path(__file__).resolve().parents[2]  # noqa: ASYNC240 - local fixture setup
    for name in ("main.py", "metadata.yaml", "_conf_schema.json", "requirements.txt"):
        shutil.copy2(source / name, destination / name)
    shutil.copytree(
        source / "nianqing", destination / "nianqing", ignore=shutil.ignore_patterns("__pycache__")
    )

    patch = pytest.MonkeyPatch()
    patch.setenv("ASTRBOT_ROOT", str(root))
    patch.setenv("ASTRBOT_DISABLE_METRICS", "1")
    patch.syspath_prepend(str(root))

    # These imports must follow ASTRBOT_ROOT: AstrBot creates its global DB on import.
    import astrbot
    from astrbot.core import astrbot_config, db_helper, sp
    from astrbot.core.cron import CronJobManager
    from astrbot.core.message.components import Plain
    from astrbot.core.platform import AstrBotMessage, AstrMessageEvent, MessageMember, MessageType
    from astrbot.core.platform.platform_metadata import PlatformMetadata
    from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_platform_adapter import AiocqhttpAdapter
    from astrbot.core.provider.entities import LLMResponse, ProviderMeta
    from astrbot.core.provider.provider import Provider
    from astrbot.core.star.context import Context
    from astrbot.core.star.filter.command import CommandFilter
    from astrbot.core.star.star import star_map
    from astrbot.core.star.star_handler import star_handlers_registry
    from astrbot.core.star.star_manager import PluginManager

    class LocalProvider(Provider):
        """Deterministic test double behind the real Context.llm_generate adapter."""

        def __init__(self, provider_id):
            super().__init__({"id": provider_id, "type": "nianqing_test"}, {})
            self.provider_id = provider_id
            self.calls = []
            self.vision_calls = []
            self.visualizer = None
            self.provider_config["api_base"] = (
                "http://127.0.0.1:11434/v1"
                if provider_id == "session-model"
                else "https://cloud-test.invalid/v1"
            )
            self.extraction_calls = []
            self.appraisal_calls = []
            self.planning_calls = []
            self.failure = None
            self.extraction_failure = None
            self.appraisal_failure = None
            self.planning_failure = None
            self.extractor = None
            self.appraiser = None
            self.planner = None
            self.responder = None

        def get_current_key(self):
            return ""

        def set_key(self, key):
            pass

        def meta(self):
            return ProviderMeta(id=self.provider_id, model="local-test", type="nianqing_test")

        async def get_models(self):
            return ["local-test"]

        async def text_chat(self, prompt=None, **kwargs):
            call = {"prompt": prompt, **kwargs}
            if "[NIANQING_VISION]" in (kwargs.get("system_prompt") or ""):
                self.vision_calls.append(call)
                if self.failure is not None:
                    raise self.failure
                result = (
                    self.visualizer(call)
                    if self.visualizer
                    else {
                        "summary": "图片可能是一张表达开心的猫咪表情，不能据此确定用户真实心情。",
                        "emotion": "joy",
                        "tags": ["猫咪", "开心"],
                        "confidence": 0.9,
                    }
                )
                return LLMResponse(
                    role="assistant", completion_text=json.dumps(result, ensure_ascii=False)
                )
            if "[NIANQING_ACTIVITY_PLAN]" in (kwargs.get("system_prompt") or ""):
                self.planning_calls.append(call)
                if self.planning_failure is not None:
                    raise self.planning_failure
                result = (
                    self.planner(call)
                    if self.planner is not None
                    else {"kind": "rest", "reason": "当前无需额外活动"}
                )
                if isinstance(result, LLMResponse):
                    return result
                return LLMResponse(
                    role="assistant", completion_text=json.dumps(result, ensure_ascii=False)
                )
            if "[NIANQING_SOCIAL_APPRAISAL]" in (kwargs.get("system_prompt") or ""):
                self.appraisal_calls.append(call)
                if self.appraisal_failure is not None:
                    raise self.appraisal_failure
                result = (
                    self.appraiser(call)
                    if self.appraiser is not None
                    else {
                        "kind": "neutral",
                        "emotion": "calm",
                        "intensity": 0.0,
                        "importance": 0.0,
                        "confidence": 0.8,
                        "evidence": json.loads(prompt)["statement"],
                    }
                )
                if isinstance(result, LLMResponse):
                    return result
                return LLMResponse(
                    role="assistant", completion_text=json.dumps(result, ensure_ascii=False)
                )
            if "[NIANQING_MEMORY_EXTRACTION]" in (kwargs.get("system_prompt") or ""):
                self.extraction_calls.append(call)
                if self.extraction_failure is not None:
                    raise self.extraction_failure
                result = self.extractor(call) if self.extractor is not None else {"memories": []}
                return LLMResponse(
                    role="assistant", completion_text=json.dumps(result, ensure_ascii=False)
                )
            self.calls.append(call)
            if self.failure is not None:
                raise self.failure
            result = (
                self.responder(call)
                if self.responder is not None
                else f"{self.provider_id}: {prompt}"
            )
            return LLMResponse(role="assistant", completion_text=result)

    class LocalProviderManager:
        def __init__(self):
            self.providers = {
                key: LocalProvider(key) for key in ("session-model", "configured-model")
            }
            self.selections = []

        async def get_provider_by_id(self, provider_id):
            return self.providers.get(provider_id)

        async def get_using_provider_async(self, *, provider_type, umo):
            self.selections.append(umo)
            return self.providers["session-model"]

    provider_manager = LocalProviderManager()
    await db_helper.initialize()
    cron_manager = CronJobManager(db_helper)
    context = Context(
        event_queue=asyncio.Queue(),
        config=astrbot_config,
        db=db_helper,
        provider_manager=provider_manager,
        platform_manager=SimpleNamespace(platform_insts=[], get_insts=lambda: []),
        conversation_manager=None,
        message_history_manager=None,
        persona_manager=None,
        astrbot_config_mgr=None,
        knowledge_base_manager=None,
        cron_manager=cron_manager,
    )
    # Exercise the actual manager-owned scheduler without starting platform or HTTP services.
    await cron_manager.start(context)
    manager = PluginManager(context, astrbot_config)
    module_path = f"data.plugins.{plugin_name}.main"
    config_path = root / "data" / "config" / f"{plugin_name}_config.json"

    class CapturingEvent(AstrMessageEvent):
        async def send(self, message):
            # Only platform delivery is captured; result processing remains official.
            await super().send(message)
            self.sent_texts.extend(component.text for component in message.chain)

    class CapturingQQBot:
        """Only the network boundary is replaced, after real OneBot event conversion."""

        def __init__(self):
            self.calls = []
            self.responses = {}
            self.failure = None

        async def call_action(self, action, **parameters):
            self.calls.append((action, parameters))
            if self.failure is not None:
                raise self.failure
            if action in self.responses:
                response = self.responses[action]
                return response(parameters) if callable(response) else response
            if action == "get_login_info":
                return {"user_id": 99999}
            if action in {"send_private_msg", "send_group_msg"}:
                return {"message_id": len(self.calls)}
            if action in {"get_friend_list", "get_group_list"}:
                return []
            return {}

        async def send_private_msg(self, **parameters):
            return await self.call_action("send_private_msg", **parameters)

        async def send_group_msg(self, **parameters):
            return await self.call_action("send_group_msg", **parameters)

    qq_bot = CapturingQQBot()
    qq_adapter = AiocqhttpAdapter(
        {"id": "qq-test", "ws_reverse_host": "127.0.0.1", "ws_reverse_port": 0},
        {},
        asyncio.Queue(),
    )
    qq_adapter.bot = qq_bot

    async def qq_event(payload):
        from aiocqhttp import Event

        raw = Event.from_payload({"self_id": 99999, "time": 1_794_000_000, **payload})
        assert raw is not None
        converted = await qq_adapter.convert_message(raw)
        assert converted is not None
        await qq_adapter.handle_msg(converted)
        return await qq_adapter._event_queue.get()

    async def load(config=None):
        if config is not None:
            schema = json.loads((destination / "_conf_schema.json").read_text(encoding="utf-8"))
            # AstrBot object nodes derive their defaults from nested items on load.
            defaults = {key: value.get("default", {}) for key, value in schema.items()}
            defaults.update(config)
            config_path.parent.mkdir(parents=True, exist_ok=True)
            config_path.write_text(json.dumps(defaults, ensure_ascii=False), encoding="utf-8")
        if module_path in star_map:
            success, error = await manager.reload(plugin_name)
        else:
            success, error = await manager.load(specified_dir_name=plugin_name)
        assert success, error
        metadata = star_map[module_path]
        assert metadata.activated
        plugin = metadata.star_cls
        assert plugin is not None
        # This test host repeatedly purges and reimports the whole plugin,
        # including Pydantic class graphs. Reclaim unloaded module cycles at
        # the host-ready boundary, never inside a history/security budget.
        # Automatic collection remains enabled throughout every business call.
        gc.collect(2)
        assert metadata.activated and star_map[module_path].star_cls is plugin
        return plugin

    def event(text, *, sender="10001", group="", message_id="test-message"):
        message = AstrBotMessage()
        message.type = MessageType.GROUP_MESSAGE if group else MessageType.FRIEND_MESSAGE
        message.self_id = "99999"
        message.sender = MessageMember(user_id=sender, nickname="测试用户")
        message.group_id = group
        message.session_id = group or sender
        message.message_id = message_id
        message.message_str = text
        message.message = [Plain(text)]
        result = CapturingEvent(
            text,
            message,
            PlatformMetadata(name="aiocqhttp", description="isolated test", id="qq-test"),
            message.session_id,
        )
        # The framework removes wake prefixes before CommandFilter runs.
        result.is_at_or_wake_command = True
        result.sent_texts = []
        return result

    async def dispatch(event):
        handlers = star_handlers_registry.get_handlers_by_module_name(module_path)
        matching = [
            (handler, condition)
            for handler in handlers
            for condition in handler.event_filters
            if isinstance(condition, CommandFilter) and condition.filter(event, astrbot_config)
        ]
        assert len(matching) == 1, "expected the real command filter to select exactly one handler"
        handler, _ = matching[0]
        params = event.get_extra("parsed_params")
        results = [result async for result in handler.handler(event, **params)]
        return [component.text for result in results for component in result.chain]

    runtime = SimpleNamespace(
        version=astrbot.__version__,
        root=root,
        name=plugin_name,
        module_path=module_path,
        config_path=config_path,
        providers=provider_manager,
        context=context,
        manager=manager,
        cron_manager=cron_manager,
        load=load,
        event=event,
        qq_event=qq_event,
        qq_bot=qq_bot,
        qq_adapter=qq_adapter,
        dispatch=dispatch,
        star_map=star_map,
    )
    try:
        yield runtime
    finally:
        metadata = star_map.get(module_path)
        if metadata is not None:
            await manager._terminate_plugin(metadata)
            await manager._unbind_plugin(metadata.name, module_path)
        await cron_manager.shutdown()
        await sp.close()
        await db_helper.engine.dispose()
        for module_name in list(sys.modules):
            if module_name.startswith("data.plugins.astrbot_plugin_nianqing"):
                sys.modules.pop(module_name, None)
        patch.undo()


@pytest_asyncio.fixture(loop_scope="module")
async def loaded_plugin(astrbot_runtime):
    astrbot_runtime.qq_bot.calls.clear()
    astrbot_runtime.qq_bot.responses.clear()
    astrbot_runtime.qq_bot.failure = None
    for provider in astrbot_runtime.providers.providers.values():
        provider.calls.clear()
        provider.vision_calls.clear()
        provider.visualizer = None
        provider.extraction_calls.clear()
        provider.appraisal_calls.clear()
        provider.planning_calls.clear()
        provider.failure = None
        provider.extraction_failure = None
        provider.appraisal_failure = None
        provider.planning_failure = None
        provider.extractor = None
        provider.appraiser = None
        provider.planner = None
        provider.responder = None
    astrbot_runtime.providers.selections.clear()
    plugin = await astrbot_runtime.load({})
    return SimpleNamespace(runtime=astrbot_runtime, plugin=plugin)
