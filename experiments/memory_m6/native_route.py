"""Private, fake-credential AstrBot route ending at the M6.2 HTTP hard stop.

This is not NativeBackend.open()/complete(), a real request authorization, or an
alternative production client. It constructs the pinned host's actual Context,
ProviderManager, Provider and OpenAI SDK under the diagnostic network barrier.
The saved bound Context.llm_generate is called after the M6 observer wrapper.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import importlib.metadata
import inspect
import json
import logging
import os
import sys
from pathlib import Path
from types import MethodType

from .network_barrier import FAKE_API_KEY, NetworkBarrier

PROVIDER_ID = "nianqing-deepseek-flash"
MODEL = "deepseek-flash"
API_BASE = "https://api.deepseek.com"
OUTPUT_LIMIT = 400
_CREDENTIAL_ENV_NAMES = frozenset(
    {
        "OPENAI_API_KEY",
        "OPENAI_ORG_ID",
        "OPENAI_ORGANIZATION",
        "OPENAI_PROJECT_ID",
        "OPENAI_BASE_URL",
        "AZURE_OPENAI_API_KEY",
        "AZURE_OPENAI_AD_TOKEN",
        "AZURE_OPENAI_ENDPOINT",
        "DEEPSEEK_API_KEY",
        "ASTRBOT_DASHBOARD_INITIAL_PASSWORD",
        "ASTRBOT_RESET_DASHBOARD_PASSWORD",
    }
)


class RouteRefused(ValueError):
    """Only literal codes, never a host or Provider exception message."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


class _NoPlatforms:
    """No platform is constructed or connected by this diagnostic host."""

    platform_insts = ()

    def get_insts(self):
        return []


@contextlib.contextmanager
def _silent_sdk():
    # The caller also suppresses process output before SDK import. Keep this
    # boundary safe when exercised directly in a diagnostic-only subprocess.
    previous = logging.root.manager.disable
    logging.disable(10000)
    try:
        with (
            open(os.devnull, "w", encoding="utf-8") as sink,
            contextlib.redirect_stdout(sink),
            contextlib.redirect_stderr(sink),
        ):
            yield
    finally:
        logging.disable(previous)


def _within(path, root):
    try:
        return Path(path).resolve().is_relative_to(root)
    except (OSError, TypeError, ValueError):
        return False


def _bootstrap_root(private_root):
    root = Path(private_root)
    if not root.is_absolute() or root.drive.startswith("\\\\"):
        raise RouteRefused("M62_PRIVATE_HOST_ROOT_REQUIRED")
    for current in (root, *root.parents):
        if current.is_symlink() or current.is_junction():
            raise RouteRefused("M62_PRIVATE_HOST_ROOT_REQUIRED")
    if not root.is_dir():
        raise RouteRefused("M62_PRIVATE_HOST_ROOT_REQUIRED")
    root = root.resolve()
    if (
        not os.environ.get("ASTRBOT_ROOT")
        or Path(os.environ["ASTRBOT_ROOT"]).resolve() != root
        or os.environ.get("ASTRBOT_DISABLE_METRICS") != "1"
    ):
        raise RouteRefused("M62_PRIVATE_HOST_ENVIRONMENT_REQUIRED")
    # Inspect names only; never load or copy a possibly real credential value.
    if _CREDENTIAL_ENV_NAMES.intersection(os.environ):
        raise RouteRefused("M62_AMBIENT_PROVIDER_CREDENTIALS_REFUSED")
    if importlib.metadata.version("astrbot") != "4.29.4":
        raise RouteRefused("M62_ASTRBOT_VERSION_NOT_QUALIFIED")
    existing = sys.modules.get("astrbot.core")
    if existing is not None and (
        not _within(getattr(existing.astrbot_config, "config_path", None), root)
        or not _within(getattr(existing.db_helper, "db_path", None), root)
    ):
        raise RouteRefused("M62_SDK_ALREADY_BOUND_TO_ANOTHER_ROOT")
    return root


def _source_hash(callable_):
    return hashlib.sha256(inspect.getsource(callable_).encode("utf-8")).hexdigest()


class NativeRoute:
    """One diagnostic call through a saved real Context method, never a result."""

    def __init__(self, context, manager, provider, barrier, source_hashes):
        self.context = context
        self.manager = manager
        self.provider = provider
        self.barrier = barrier
        self._native_generate = context.llm_generate
        self._source_hashes = source_hashes
        self._calls = 0
        self._outer_error_count = 0
        self._closed = False
        self._original_error_handler = provider._handle_api_error

        async def fail_fast(_provider, error, *_args, **_kwargs):
            self._outer_error_count += 1
            # The SDK's ten-key retry loop catches Exception, not BaseException.
            # For ordinary pre-HTTP errors, preserve the very first object and
            # escape instead of retrying or converting it to a new exception.
            raise error

        provider._handle_api_error = MethodType(fail_fast, provider)

    async def complete(self, arguments):
        if self._closed:
            raise RouteRefused("M62_NATIVE_ROUTE_CLOSED")
        self.barrier.assert_installed()
        self.barrier.assert_guarded_client(self.provider.client._client)
        if (
            type(arguments) is not dict
            or any(type(key) is not str for key in arguments)
            or set(arguments) - {"chat_provider_id", "prompt", "system_prompt", "contexts"}
            or arguments.get("chat_provider_id") != PROVIDER_ID
        ):
            raise RouteRefused("M62_NATIVE_ARGUMENTS_NOT_QUALIFIED")
        if self._calls:
            raise RouteRefused("M62_NATIVE_SINGLE_ATTEMPT_ONLY")
        self._calls += 1
        with _silent_sdk():
            response = await self._native_generate(
                chat_provider_id=PROVIDER_ID,
                prompt=arguments.get("prompt"),
                system_prompt=arguments.get("system_prompt"),
                contexts=arguments.get("contexts", []),
                tools=None,
                image_urls=None,
                audio_urls=None,
                request_max_retries=1,
                max_tokens=OUTPUT_LIMIT,
                temperature=0,
            )
        # A guarded transport cannot return an LLM response. Never let an
        # accidentally substituted Provider fabricate a successful result.
        del response
        raise RouteRefused("M62_UNEXPECTED_PROVIDER_RESPONSE")

    def receipt(self):
        return {
            "format": "nianqing-m62-native-route/1",
            "astrbot_version": "4.29.4",
            "openai_version": importlib.metadata.version("openai"),
            "httpx_version": importlib.metadata.version("httpx"),
            "context_class": "astrbot.core.star.context.Context",
            "provider_manager_class": "astrbot.core.provider.manager.ProviderManager",
            "provider_class": "astrbot.core.provider.sources.openai_source.ProviderOpenAIOfficial",
            "provider_id": PROVIDER_ID,
            "model": MODEL,
            "fake_credentials_only": True,
            "production_configuration_read": False,
            "native_context_calls": self._calls,
            "native_outer_error_handler_calls": self._outer_error_count,
            "sdk_max_retries": 0,
            "native_inner_max_attempts": 1,
            "maximum_output_tokens": OUTPUT_LIMIT,
            "real_model_requests": 0,
            "real_model_responses": 0,
            "source_sha256": dict(self._source_hashes),
            "controlled_differences_from_original_m6": [
                "Native Context.llm_generate now executes; M6 already used a real Context instance but replaced its route with the observation callback.",
                "Context forwards explicit image_urls=None, audio_urls=None and tools=None to the real Provider.",
                "The isolated Provider outer error handler re-raises the first original exception instead of retrying.",
                "Only a static fake credential is configured; HTTP transport always stops before DNS or sockets.",
            ],
            "inactive_subsystems": [
                "qq_platforms",
                "conversation_storage",
                "message_history_manager",
                "knowledge_base_manager",
                "cron_manager",
                "subagent_orchestrator",
                "provider_manager_initialize",
                "persona_manager_initialize",
            ],
            "closed": self._closed,
        }

    async def close(self):
        if self._closed:
            return
        self._closed = True
        self.provider._handle_api_error = self._original_error_handler
        with _silent_sdk():
            await self.provider.terminate()


async def create_route(private_root, barrier):
    """Create only under a private, already-installed M6.2 network barrier.

    No AstrBot provider configuration argument or environment credential can be
    supplied. This function must run in the dedicated diagnostic subprocess.
    Its optional host subsystems stay uninitialized and cannot emit QQ actions.
    """
    if type(barrier) is not NetworkBarrier:
        raise RouteRefused("M62_NETWORK_BARRIER_REQUIRED")
    barrier.assert_installed()
    root = _bootstrap_root(private_root)
    provider = None
    with _silent_sdk(), barrier.client_construction():
        # Match the plugin's public SDK entrypoint before importing individual
        # managers: importing PersonaManager first creates an SDK import cycle.
        import astrbot.api  # noqa: F401
        from astrbot.core import db_helper, sp
        from astrbot.core.astrbot_config_mgr import AstrBotConfigManager
        from astrbot.core.config.astrbot_config import AstrBotConfig
        from astrbot.core.persona_mgr import PersonaManager
        from astrbot.core.provider.manager import ProviderManager
        from astrbot.core.provider.sources.openai_source import ProviderOpenAIOfficial
        from astrbot.core.star.context import Context
        from httpx import AsyncClient
        from openai import AsyncOpenAI
        from openai._base_client import AsyncAPIClient

        if not _within(db_helper.db_path, root):
            raise RouteRefused("M62_SDK_ALREADY_BOUND_TO_ANOTHER_ROOT")
        configuration = {
            "id": PROVIDER_ID,
            "enable": True,
            "type": "openai_chat_completion",
            "provider_type": "chat_completion",
            "model": MODEL,
            "api_base": API_BASE,
            "key": [FAKE_API_KEY],
            "proxy": "",
            "timeout": 10,
            "custom_extra_body": {"max_tokens": OUTPUT_LIMIT, "temperature": 0},
        }
        config = {
            "provider": [configuration],
            "provider_sources": [],
            "provider_settings": {"enable": True},
            "agent_runner": {
                "runner_type": "local",
                "config": {"model": {"provider_id": PROVIDER_ID}},
            },
        }
        path = root / "m62-native-provider.json"
        with path.open("x", encoding="utf-8") as output:
            json.dump(config, output, sort_keys=True)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        # These are real framework classes, but no initialize() is invoked:
        # there is no config discovery, persona migration, MCP or platform load.
        native_config = AstrBotConfig(config_path=str(path), default_config=config)
        config_manager = AstrBotConfigManager(native_config, None, sp)
        persona_manager = PersonaManager(db_helper, config_manager)
        manager = ProviderManager(config_manager, db_helper, persona_manager)
        try:
            with barrier.client_construction():
                await manager.load_provider(configuration)
            provider = await manager.get_provider_by_id(PROVIDER_ID)
            if (
                type(provider) is not ProviderOpenAIOfficial
                or provider.get_model() != MODEL
                or str(provider.client.base_url).rstrip("/") != API_BASE
                or type(provider.client.max_retries) is not int
                or provider.client.max_retries != 0
                or set(manager.inst_map) != {PROVIDER_ID}
            ):
                raise RouteRefused("M62_NATIVE_BINDING_NOT_QUALIFIED")
            barrier.assert_guarded_client(provider.client._client)
            if barrier.transport_count:
                raise RouteRefused("M62_NATIVE_INITIALIZATION_TOUCHED_HTTP")
            context = Context(
                event_queue=asyncio.Queue(),
                config=native_config,
                db=db_helper,
                provider_manager=manager,
                platform_manager=_NoPlatforms(),
                conversation_manager=None,
                message_history_manager=None,
                persona_manager=persona_manager,
                astrbot_config_mgr=config_manager,
                knowledge_base_manager=None,
                cron_manager=None,
            )
            if (
                type(context) is not Context
                or context.llm_generate.__func__ is not Context.llm_generate
            ):
                raise RouteRefused("M62_NATIVE_CONTEXT_NOT_QUALIFIED")
            hashes = {
                "Context.llm_generate": _source_hash(Context.llm_generate),
                "ProviderManager.get_provider_by_id": _source_hash(
                    ProviderManager.get_provider_by_id
                ),
                "ProviderOpenAIOfficial.text_chat": _source_hash(ProviderOpenAIOfficial.text_chat),
                "ProviderOpenAIOfficial._query": _source_hash(ProviderOpenAIOfficial._query),
                "OpenAI.AsyncOpenAI.__init__": _source_hash(AsyncOpenAI.__init__),
                "OpenAI.AsyncAPIClient.request": _source_hash(AsyncAPIClient.request),
                "HTTPX.AsyncClient.send": _source_hash(AsyncClient.send),
            }
            return NativeRoute(context, manager, provider, barrier, hashes)
        except BaseException:
            if provider is not None:
                await provider.terminate()
            raise
