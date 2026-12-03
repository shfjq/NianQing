"""Original pinned native clients with in-memory HTTP; never real API calls."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SECRET = "nq-m6-synthetic-credential-never-export"


def isolated(tmp_path, mode):
    script = r"""
import asyncio
import contextlib
import json
import logging
import os
import sys

logging.disable(10000)
def deny_network(event, args):
    if event in {"socket.connect", "socket.connect_ex", "socket.getaddrinfo"}:
        raise AssertionError("Native transport tests cannot contact a network")
sys.addaudithook(deny_network)

from experiments.daily_provider_eval.backend import NativeBackend
from experiments.memory_m5.__main__ import private_host
from experiments.memory_m6.config import M6Profile, campaign_sha256

SECRET = "nq-m6-synthetic-credential-never-export"
mode = sys.argv[1]

async def exercise():
    import httpx
    from types import SimpleNamespace
    from astrbot.core.provider.manager import ProviderManager
    from astrbot.core.provider.sources import openai_source
    from astrbot.core.provider.sources.openai_source import ProviderOpenAIOfficial
    from openai import AsyncOpenAI
    from openai import _base_client as openai_base_client

    original_load = ProviderManager.load_provider
    created = []
    async def load_with_nonzero_sdk_default(self, configuration):
        await original_load(self, configuration)
        provider = await self.get_provider_by_id(configuration["id"])
        assert type(provider) is ProviderOpenAIOfficial
        assert type(provider.client) is AsyncOpenAI
        # A changed native default must not silently weaken the backend gate.
        # Preserve the original SDK object and its original HTTP client.
        created.append((provider.client, provider.client._client))
        provider.client.max_retries = 2
    ProviderManager.load_provider = load_with_nonzero_sdk_default

    profile = M6Profile(
        max_calls=37,
        allow_calls=mode != "startup",
        allow_cloud=mode != "startup",
        approval_reference="synthetic-native-transport-test-only" if mode != "startup" else "",
        corpus_sha256=campaign_sha256() if mode != "startup" else "",
    )
    configuration = {
        "id": profile.provider_id,
        "model": profile.model,
        "type": "openai_chat_completion",
        "provider_type": "chat_completion",
        "enable": True,
        "key": [SECRET],
        "api_base": profile.api_base,
    }
    saved = []
    backend = NativeBackend(
        profile, configuration, evaluation_fingerprint=campaign_sha256(),
        save_wire=lambda rows: saved.append(json.loads(json.dumps(rows))),
    )
    requests = []
    sleeps = []
    async def no_sleep(delay, *args, **kwargs):
        sleeps.append(delay)
    # The native 429 handler sleeps before discovering its sole key is exhausted.
    # Record that path without delaying the test; neither retry layer may send.
    native_asyncio, sdk_anyio = openai_source.asyncio, openai_base_client.anyio
    openai_source.asyncio = SimpleNamespace(sleep=no_sleep)
    openai_base_client.anyio = SimpleNamespace(sleep=no_sleep)

    async def transport(request):
        payload = json.loads(request.content)
        requests.append(payload)
        assert payload["model"] == profile.model
        assert payload["max_tokens"] == 400
        assert payload["stream"] is False
        assert not payload.get("tools") and not payload.get("functions")
        if mode == "connect_error":
            raise httpx.ConnectError(SECRET, request=request)
        return httpx.Response(int(mode), json={"error": {
            "message": SECRET, "type": "synthetic_failure", "code": mode,
        }})

    try:
        await backend.open(cases=37, inspect_only=mode == "startup")
        assert len(created) == 1
        native_client, http_client = created[0]
        assert backend.provider.client is native_client
        assert native_client._client is http_client
        assert type(native_client.max_retries) is int and native_client.max_retries == 0
        # Attach in-memory transport to the original HTTPX object, without
        # replacing the SDK client or constructing another with retry0.
        old_transports = [http_client._transport, *http_client._mounts.values()]
        for old in old_transports:
            if old is not None:
                await old.aclose()
        http_client._transport = httpx.MockTransport(transport)
        http_client._mounts = {}
        if mode == "startup":
            assert backend._opened_for_calls is False
            try:
                await backend.complete({"chat_provider_id": profile.provider_id})
            except PermissionError as error:
                assert str(error) == "MODEL_CALLS_NOT_AUTHORIZED"
            else:
                raise AssertionError("Inspection authorized a model request")
            assert backend.logical_calls == backend.responses == 0
            assert requests == backend.wire_requests == saved == sleeps == []
        else:
            try:
                await backend.complete({
                    "chat_provider_id": profile.provider_id,
                    "prompt": "合成测试文本。", "system_prompt": "独立传输测试。", "contexts": [],
                })
            except RuntimeError as error:
                assert str(error) == "PROVIDER_REQUEST_OUTCOME_UNKNOWN"
                assert SECRET not in str(error)
            else:
                raise AssertionError("A failed native request was accepted")
            assert len(requests) == len(backend.wire_requests) == len(saved) == 1
            assert backend.logical_calls == 1 and backend.responses == 0
            assert backend.failure_code == "PROVIDER_REQUEST_OUTCOME_UNKNOWN"
            assert native_client.max_retries == 0
            assert sleeps == ([1] if mode == "429" else [])
        assert SECRET not in json.dumps(saved)
        assert "headers" not in json.dumps(saved)
        return {
            "mode": "TEST_DOUBLE_ONLY", "real_model_calls": 0,
            "mock_requests": len(requests), "sdk_max_retries": native_client.max_retries,
            "original_sdk_and_http_clients": True,
        }
    finally:
        await backend.close()
        ProviderManager.load_provider = original_load
        openai_source.asyncio, openai_base_client.anyio = native_asyncio, sdk_anyio

with open(os.devnull, "w", encoding="utf-8") as sink:
    with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink), private_host():
        result = asyncio.run(exercise())
print(json.dumps(result))
"""
    return subprocess.run(
        [sys.executable, "-c", script, mode],
        cwd=tmp_path,
        env={
            "LD_LIBRARY_PATH": str(Path(sys.base_prefix) / "lib"),
            "PYTHONPATH": str(ROOT),
            "PYTHONIOENCODING": "utf-8",
            "ASTRBOT_DISABLE_METRICS": "1",
        },
        text=True,
        capture_output=True,
        check=False,
        timeout=45,
    )


@pytest.mark.parametrize("failure", ["429", "500", "connect_error"])
def test_original_native_client_disables_both_retry_layers(tmp_path, failure):
    result = isolated(tmp_path, failure)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "mode": "TEST_DOUBLE_ONLY",
        "real_model_calls": 0,
        "mock_requests": 1,
        "sdk_max_retries": 0,
        "original_sdk_and_http_clients": True,
    }
    assert SECRET not in result.stdout + result.stderr


def test_original_native_startup_check_remains_zero_request_without_grant(tmp_path):
    result = isolated(tmp_path, "startup")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "mode": "TEST_DOUBLE_ONLY",
        "real_model_calls": 0,
        "mock_requests": 0,
        "sdk_max_retries": 0,
        "original_sdk_and_http_clients": True,
    }
    assert SECRET not in result.stdout + result.stderr


def test_m6_startup_check_cli_has_no_request_or_configuration_write(tmp_path):
    from experiments.memory_m6.config import M6Profile

    profile = tmp_path / "disabled-profile.json"
    profile.write_text(json.dumps(M6Profile(max_calls=37).model_dump()), encoding="utf-8")
    configuration = tmp_path / "synthetic-host.json"
    configuration.write_text(
        json.dumps(
            {
                "provider": [
                    {
                        "id": "nianqing-deepseek-flash",
                        "model": "deepseek-flash",
                        "type": "openai_chat_completion",
                        "enable": True,
                        "api_base": "https://api.deepseek.com",
                        "key": [SECRET],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    before = (profile.read_bytes(), configuration.read_bytes())
    script = r"""
import sys
def deny_network(event, args):
    if event in {"socket.connect", "socket.connect_ex", "socket.getaddrinfo"}:
        raise AssertionError("Startup inspection cannot contact a network")
sys.addaudithook(deny_network)

import httpx
from experiments.daily_provider_eval.backend import NativeBackend
from experiments.memory_m6.__main__ import main

original_open = NativeBackend.open
opened, requests = [], []
async def no_request(request):
    requests.append(True)
    raise AssertionError("Startup inspection attempted an HTTP request")
async def inspected_open(self, *args, **kwargs):
    assert kwargs == {"inspect_only": True}
    await original_open(self, *args, **kwargs)
    assert self.provider.client.max_retries == 0
    assert not self._opened_for_calls
    opened.append(self.provider.client)
    http_client = self.provider.client._client
    for transport in [http_client._transport, *http_client._mounts.values()]:
        if transport is not None:
            await transport.aclose()
    http_client._transport = httpx.MockTransport(no_request)
    http_client._mounts = {}
NativeBackend.open = inspected_open

result = main(["startup-check", "--profile", sys.argv[1], "--astrbot-config", sys.argv[2]])
assert result == 0
assert len(opened) == 1 and opened[0].max_retries == 0
assert requests == []
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(profile), str(configuration)],
        cwd=tmp_path,
        env={
            "LD_LIBRARY_PATH": str(Path(sys.base_prefix) / "lib"),
            "PYTHONPATH": str(ROOT),
            "PYTHONIOENCODING": "utf-8",
            "ASTRBOT_DISABLE_METRICS": "1",
        },
        text=True,
        capture_output=True,
        check=False,
        timeout=45,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "status": "NATIVE_BINDING_CHECKED_NO_REQUEST",
        "real_model_calls": 0,
        "provider_id": "nianqing-deepseek-flash",
        "model": "deepseek-flash",
        "service_availability": "NOT_TESTED",
    }
    assert SECRET not in result.stdout + result.stderr
    assert before == (profile.read_bytes(), configuration.read_bytes())
