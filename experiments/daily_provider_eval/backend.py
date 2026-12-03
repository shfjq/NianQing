"""AstrBot-native OpenAI-compatible adapter, outside every production import path.

Credentials remain in the explicitly selected existing host configuration or its
referenced environment variables. Neither configuration nor headers are exported.
"""

import asyncio
import copy
import json
import os
import re
from types import SimpleNamespace
from urllib.request import getproxies, proxy_bypass

from .config import ConfigurationError, endpoint, read_json


def resolve_config(path, profile):
    """Read one enabled native binding without importing or starting AstrBot."""
    document = read_json(path)
    if not isinstance(document, dict):
        raise ConfigurationError("INVALID_HOST_CONFIGURATION")
    providers, sources = document.get("provider", []), document.get("provider_sources", [])
    for group in (providers, sources):
        if not isinstance(group, list) or any(not isinstance(x, dict) for x in group):
            raise ConfigurationError("INVALID_PROVIDER_LIST")
        ids = [x.get("id") for x in group]
        if any(not isinstance(x, str) or not x for x in ids) or len(ids) != len(set(ids)):
            raise ConfigurationError("AMBIGUOUS_PROVIDER_IDENTITY")
    matches = [x for x in providers if x["id"] == profile.provider_id]
    if len(matches) != 1:
        raise ConfigurationError("PROVIDER_NOT_CONFIGURED")
    selected = copy.deepcopy(matches[0])
    source_id = selected.get("provider_source_id")
    if source_id:
        matches = [x for x in sources if x["id"] == source_id]
        if len(matches) != 1 or matches[0].get("enable", True) is not True:
            raise ConfigurationError("SOURCE_UNAVAILABLE")
        selected = {**copy.deepcopy(matches[0]), **selected}
    if selected.get("enable") is not True:
        raise ConfigurationError("PROVIDER_DISABLED")
    if (
        selected.get("type") != "openai_chat_completion"
        or selected.get("provider_type", "chat_completion") != "chat_completion"
    ):
        raise ConfigurationError("PROVIDER_TYPE_NOT_SUPPORTED")
    if (
        selected.get("model") != profile.model
        or endpoint(selected.get("api_base", "")) != profile.api_base
    ):
        raise ConfigurationError("MODEL_OR_DESTINATION_MISMATCH")
    if (
        "api_version" in selected
        or selected.get("custom_extra_body")
        or selected.get("custom_headers")
    ):
        raise ConfigurationError("ADVANCED_PROVIDER_OPTIONS_NOT_QUALIFIED")
    if selected.get("proxy"):
        raise ConfigurationError("EXPLICIT_PROVIDER_PROXY_NOT_QUALIFIED")
    keys = selected.get("key", [])
    if not isinstance(keys, list) or len(keys) > 1 or any(not isinstance(k, str) for k in keys):
        raise ConfigurationError("SINGLE_CREDENTIAL_REQUIRED")
    keys = keys or [""]
    if keys[0].startswith("$"):
        variable = keys[0][1:].removeprefix("{").removesuffix("}")
        value = os.environ.get(variable) if variable else None
        if not value:
            raise ConfigurationError("CREDENTIAL_BINDING_MISSING")
        keys = [value]
    # ProviderManager also resolves environment references. Never allow our
    # resolved secret to become a second, unselected reference inside the SDK.
    if keys[0].startswith("$"):
        raise ConfigurationError("NESTED_CREDENTIAL_REFERENCE_NOT_SUPPORTED")
    if profile.deployment == "cloud" and not keys[0]:
        raise ConfigurationError("CREDENTIAL_BINDING_MISSING")
    if keys[0] and any(
        keys[0] in value
        for value in (
            profile.provider_id,
            profile.model,
            profile.api_base,
            profile.approval_reference,
        )
    ):
        raise ConfigurationError("SECRET_IN_NON_SECRET_PROFILE")
    selected["key"] = keys
    selected["api_base"] = profile.api_base
    selected["provider_type"] = "chat_completion"
    selected.pop("provider_source_id", None)  # Already resolved; no fallback source search.
    return selected


class NativeBackend:
    """One native Provider with a per-attempt HTTP gate; never a QQ sender."""

    def __init__(self, profile, configuration, *, save_wire=None, evaluation_fingerprint=None):
        if evaluation_fingerprint is not None and (
            not isinstance(evaluation_fingerprint, str)
            or re.fullmatch(r"[a-f0-9]{64}", evaluation_fingerprint) is None
        ):
            raise ConfigurationError("INVALID_CORPUS_BINDING")
        self._evaluation_fingerprint = evaluation_fingerprint
        self.profile = profile
        self._configuration = copy.deepcopy(configuration)
        self._secrets = tuple(x for x in configuration.get("key", []) if x)
        self.save_wire = save_wire
        self.manager = self.provider = None
        self.logical_calls = self.responses = 0
        self.failure_code = None
        self.wire_requests = []
        self._case_sent = False
        self._busy = False
        self._opened_for_calls = False
        self._purpose = "evaluation"
        self._call_limit = profile.max_calls
        self._output_limit = profile.max_output_tokens

    def _fingerprint(self, purpose):
        from .cases import connectivity_sha256, corpus_sha256

        if purpose == "connectivity":
            return connectivity_sha256()
        return self._evaluation_fingerprint or corpus_sha256()

    async def open(self, cases=12, purpose="evaluation", inspect_only=False):
        if self.provider is not None or purpose not in {"evaluation", "connectivity"}:
            raise ConfigurationError("INVALID_PROVIDER_LIFECYCLE")
        if not inspect_only:
            self.profile.require_authorized(
                self._fingerprint(purpose), cases=cases, purpose=purpose
            )
        self._purpose, self._call_limit = purpose, cases
        self._output_limit = (
            min(32, self.profile.max_output_tokens)
            if purpose == "connectivity"
            else self.profile.max_output_tokens
        )
        # The CLI establishes a private ASTRBOT_ROOT and suppresses SDK logging
        # before this import. Never call ProviderManager.initialize().
        from astrbot.core import db_helper
        from astrbot.core.provider.manager import ProviderManager
        from astrbot.core.provider.sources.openai_source import ProviderOpenAIOfficial

        if self.profile.deployment == "local":
            from urllib.parse import urlsplit

            if getproxies() and not proxy_bypass(urlsplit(self.profile.api_base).hostname):
                raise ConfigurationError("LOCAL_PROXY_BYPASS_NOT_CONFIRMED")
        config = {
            "provider": [self._configuration],
            "provider_sources": [],
            "provider_settings": {"enable": True},
        }
        self.manager = ProviderManager(
            SimpleNamespace(confs={"default": config}),
            db_helper,
            SimpleNamespace(default_persona=None),
        )
        await self.manager.load_provider(self._configuration)
        self.provider = await self.manager.get_provider_by_id(self.profile.provider_id)
        if (
            type(self.provider) is not ProviderOpenAIOfficial
            or self.provider.get_model() != self.profile.model
            or endpoint(str(self.provider.client.base_url)) != self.profile.api_base
        ):
            raise ConfigurationError("NATIVE_BINDING_NOT_VERIFIED")
        # Pinned AstrBot already disables SDK retries. Assert that contract on
        # this isolated client as well; request_max_retries below controls a
        # different, native retry layer and is not an SDK retry setting.
        self.provider.client.max_retries = 0
        if (
            type(self.provider.client.max_retries) is not int
            or self.provider.client.max_retries != 0
        ):
            raise ConfigurationError("NATIVE_RETRY_POLICY_NOT_VERIFIED")
        # 4.29.4 ignores free kwargs while preparing chat payloads. Its native
        # _query merges this field into the request; change only this isolated
        # instance, never the user's configuration file or a running Provider.
        self.provider.provider_config["custom_extra_body"] = {
            "max_tokens": self._output_limit,
            "temperature": 0,
        }
        self.provider.client._client.event_hooks["request"].append(self.before_request)
        self._opened_for_calls = not inspect_only

    async def before_request(self, request):
        """Reserve an approved wire attempt before sending; no headers recorded."""
        if (
            not self._busy
            or self._case_sent
            or len(self.wire_requests) >= min(self.profile.max_calls, self._call_limit)
        ):
            raise PermissionError("WIRE_REQUEST_NOT_AUTHORIZED")
        expected = self.profile.api_base + "/chat/completions"
        if request.method != "POST" or str(request.url) != expected:
            raise PermissionError("WIRE_DESTINATION_CHANGED")
        try:
            payload = json.loads(request.content)
        except (TypeError, ValueError):
            raise PermissionError("INVALID_WIRE_PAYLOAD") from None
        if (
            payload.get("model") != self.profile.model
            or type(payload.get("max_tokens")) is not int
            or not 1 <= payload["max_tokens"] <= self._output_limit
            or payload.get("stream") is not False
            or payload.get("tools")
            or payload.get("functions")
            or len(request.content) > 200_000
        ):
            raise PermissionError("WIRE_PARAMETERS_NOT_AUTHORIZED")
        pending, visited = [payload], 0
        while pending:
            value = pending.pop()
            visited += 1
            if visited > 4096:
                raise PermissionError("WIRE_PARAMETERS_NOT_AUTHORIZED")
            if isinstance(value, str) and any(secret in value for secret in self._secrets):
                raise PermissionError("WIRE_PARAMETERS_NOT_AUTHORIZED")
            if isinstance(value, dict):
                pending.extend(value.keys())
                pending.extend(value.values())
            elif isinstance(value, list):
                pending.extend(value)
        self._case_sent = True
        self.wire_requests.append({"logical_call": self.logical_calls, "payload": payload})
        if self.save_wire:
            self.save_wire(self.wire_requests)

    async def complete(self, arguments):
        if not self._opened_for_calls:
            raise PermissionError("MODEL_CALLS_NOT_AUTHORIZED")
        self.profile.require_authorized(
            self._fingerprint(self._purpose),
            cases=self._call_limit,
            purpose=self._purpose,
        )
        if self._busy or self.logical_calls >= min(self.profile.max_calls, self._call_limit):
            raise PermissionError("MODEL_CALL_BUDGET_EXHAUSTED")
        if not self.provider or arguments.get("chat_provider_id") != self.profile.provider_id:
            raise PermissionError("PROVIDER_BINDING_CHANGED")
        if set(arguments) - {"chat_provider_id", "prompt", "system_prompt", "contexts"}:
            raise PermissionError("UNEXPECTED_PROVIDER_ARGUMENTS")
        self.logical_calls += 1
        self._case_sent, self._busy = False, True
        try:
            async with asyncio.timeout(self.profile.timeout_seconds):
                response = await self.provider.text_chat(
                    prompt=arguments.get("prompt"),
                    system_prompt=arguments.get("system_prompt"),
                    contexts=arguments.get("contexts", []),
                    func_tool=None,
                    request_max_retries=1,
                    max_tokens=self.profile.max_output_tokens,
                    temperature=0,
                )
            if not self._case_sent:
                raise PermissionError("NO_VERIFIED_REQUEST_ATTEMPT")
            # Native SDKs may construct response fields without runtime type
            # validation. Only these safe visible fields can reach artifacts.
            from astrbot.core.provider.entities import TokenUsage

            if response.role != "assistant" or not isinstance(response.completion_text, str):
                raise PermissionError("INVALID_VISIBLE_RESPONSE")
            if len(response.completion_text) > 20000:
                raise PermissionError("VISIBLE_RESPONSE_TOO_LARGE")
            # 4.29.4 substitutes TokenUsage() when the API omitted usage. Only
            # inspect its presence in memory; never serialize raw_completion.
            raw_usage = getattr(response.raw_completion, "usage", None)
            if raw_usage is None or any(
                getattr(raw_usage, field, None) is None
                for field in ("prompt_tokens", "completion_tokens")
            ):
                response.usage = None
            if response.usage is not None and (
                type(response.usage) is not TokenUsage
                or set(vars(response.usage)) != {"input_other", "input_cached", "output"}
                or any(type(x) is not int or x < 0 for x in vars(response.usage).values())
            ):
                raise PermissionError("INVALID_PROVIDER_USAGE")
            # Do not let a remote error/echo place a credential in a result file.
            if any(
                secret in value
                for secret in self._secrets
                for value in (response.role, response.completion_text)
            ):
                raise PermissionError("SENSITIVE_OUTPUT_WITHHELD")
            self.responses += 1
            return response
        except asyncio.CancelledError:
            raise
        except PermissionError as exc:
            approved_codes = {
                "SENSITIVE_OUTPUT_WITHHELD",
                "NO_VERIFIED_REQUEST_ATTEMPT",
                "INVALID_VISIBLE_RESPONSE",
                "VISIBLE_RESPONSE_TOO_LARGE",
                "INVALID_PROVIDER_USAGE",
                "WIRE_REQUEST_NOT_AUTHORIZED",
                "WIRE_DESTINATION_CHANGED",
                "INVALID_WIRE_PAYLOAD",
                "WIRE_PARAMETERS_NOT_AUTHORIZED",
            }
            self.failure_code = (
                exc.args[0]
                if exc.args and exc.args[0] in approved_codes
                else "PROVIDER_REQUEST_REFUSED"
            )
            raise PermissionError(self.failure_code) from None
        except Exception:
            self.failure_code = "PROVIDER_REQUEST_OUTCOME_UNKNOWN"
            raise RuntimeError("PROVIDER_REQUEST_OUTCOME_UNKNOWN") from None
        finally:
            self._busy = False

    async def close(self):
        self._opened_for_calls = False
        if self.provider is not None:
            await self.provider.terminate()
            self.provider = None
