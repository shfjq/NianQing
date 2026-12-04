"""Pinned real Context/Provider serialization ending before any network I/O."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SENSITIVE = "M62_SYNTHETIC_PRIVATE_EXCEPTION_DO_NOT_EXPORT"


def isolated(tmp_path, body, *, namespace=False):
    script = r"""
import asyncio, contextlib, importlib, json, logging, os, sys, types
from pathlib import Path
work = Path(sys.argv[1]); work.mkdir()
host = work/'host'; host.mkdir()
os.environ['ASTRBOT_ROOT'] = str(host)
os.environ['ASTRBOT_DISABLE_METRICS'] = '1'
logging.disable(10000)
loop = asyncio.new_event_loop()
asyncio.set_event_loop(loop)
if sys.argv[2] == 'namespace':
    package = types.ModuleType('_nianqing_m62_tools')
    package.__path__ = [str(Path.cwd()/'experiments/memory_m6')]
    sys.modules[package.__name__] = package
    module = importlib.import_module(package.__name__ + '.native_route')
    gate_module = importlib.import_module(package.__name__ + '.network_barrier')
else:
    module = importlib.import_module('experiments.memory_m6.native_route')
    gate_module = importlib.import_module('experiments.memory_m6.network_barrier')
barrier = gate_module.NetworkBarrier(synthetic_only=True).install()
async def execute():
BODY
with open(os.devnull, 'w', encoding='utf-8') as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
    result = asyncio.run(execute(), loop_factory=lambda: loop)
print(json.dumps(result, sort_keys=True))
""".replace("BODY", "\n".join("    " + line if line else "" for line in body.splitlines()))
    safe_names = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LD_LIBRARY_PATH")
    environment = {key: os.environ[key] for key in safe_names if key in os.environ}
    environment.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            script,
            str(tmp_path / "isolated"),
            "namespace" if namespace else "normal",
        ],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=80,
        check=False,
    )
    assert SENSITIVE not in result.stdout + result.stderr
    assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)
    return json.loads(result.stdout)


@pytest.mark.parametrize("namespace", [False, True])
@pytest.mark.parametrize("observer_replaces_instance_method", [False, True])
def test_actual_context_provider_sdk_reaches_only_hard_stop(
    tmp_path, namespace, observer_replaces_instance_method
):
    result = isolated(
        tmp_path,
        r"""
with barrier.client_construction():
    route = await module.create_route(host, barrier)
    from astrbot.core.star.context import Context
    from astrbot.core.provider.manager import ProviderManager
    from astrbot.core.provider.sources.openai_source import ProviderOpenAIOfficial
    from astrbot.core.agent.message import UserMessageSegment, AssistantMessageSegment
    assert type(route.context) is Context
    assert type(route.manager) is ProviderManager
    assert type(route.provider) is ProviderOpenAIOfficial
    assert route.context.llm_generate.__func__ is Context.llm_generate
    assert route.provider.client.api_key == gate_module.FAKE_API_KEY
    native_method = Context.llm_generate
    async def must_not_reenter_observer(**_kwargs):
        raise AssertionError('Observer must delegate to saved actual native Context method')
    if REPLACE_OBSERVER:
        route.context.llm_generate = must_not_reenter_observer
    arguments = {
        'chat_provider_id': module.PROVIDER_ID,
        'prompt': '台灯下面只留了正在看的书，其他东西明天再整理。',
        'system_prompt': '这是明确标注的合成单元测试，不是原M6真实回复或诊断结论。',
        'contexts': [
            UserMessageSegment(content='合成问题一'), AssistantMessageSegment(content='合成回复一'),
            UserMessageSegment(content='合成问题二'), AssistantMessageSegment(content='合成回复二'),
            UserMessageSegment(content='合成问题三'), AssistantMessageSegment(content='合成回复三'),
        ],
    }
    try:
        await route.complete(arguments)
    except BaseException as exc:
        assert exc is barrier.stop
    else:
        raise AssertionError('A real Provider response cannot be produced')
    before = route.receipt()
    payload = barrier.private_payload
    assert Context.llm_generate is native_method
    assert payload['model'] == 'deepseek-flash'
    assert payload['max_tokens'] == 400 and payload['stream'] is False
    assert not payload.get('tools') and not payload.get('functions')
    assert [x['role'] for x in payload['messages']] == [
        'system', 'user', 'assistant', 'user', 'assistant', 'user', 'assistant', 'user']
    assert payload['messages'][-1]['content'] == arguments['prompt']
    await route.close()
    await route.close()
    after = route.receipt()
    assert route.provider.client._client.is_closed
return {'before': before, 'after': after, 'barrier': barrier.snapshot(),
        'kind': 'EXPLICIT_SYNTHETIC_UNIT_INPUT_NOT_DSH_PARENT'}
""".replace("REPLACE_OBSERVER", repr(observer_replaces_instance_method)),
        namespace=namespace,
    )
    assert result["before"]["native_context_calls"] == 1
    assert result["before"]["native_outer_error_handler_calls"] == 0
    assert result["before"]["fake_credentials_only"] is True
    assert result["before"]["production_configuration_read"] is False
    assert result["before"]["real_model_requests"] == 0
    assert result["before"]["real_model_responses"] == 0
    assert result["before"]["sdk_max_retries"] == 0
    assert result["before"]["native_inner_max_attempts"] == 1
    assert len(result["before"]["source_sha256"]) == 7
    assert all(len(value) == 64 for value in result["before"]["source_sha256"].values())
    assert result["after"]["closed"] is True
    assert result["barrier"]["http_transport_interceptions"] == 1
    assert result["barrier"]["expected_http_stops"] == 1
    assert result["barrier"]["network_denial_count"] == 0
    assert result["barrier"]["provider_request_count"] == 0
    serialized = json.dumps(result, ensure_ascii=False)
    assert "Bearer " not in serialized and "台灯" not in serialized


@pytest.mark.parametrize(
    "expression",
    [
        "None",
        "[]",
        "{'chat_provider_id': 'different-provider'}",
        "{'chat_provider_id': module.PROVIDER_ID, 'tools': ['not-authorized']}",
        "{'chat_provider_id': module.PROVIDER_ID, 1: 'not-a-string-key'}",
    ],
)
def test_invalid_route_input_is_refused_before_native_dispatch(tmp_path, expression):
    result = isolated(
        tmp_path,
        r"""
route = await module.create_route(host, barrier)
try:
    try:
        await route.complete(EXPRESSION)
    except module.RouteRefused as exc:
        code = exc.code
    else:
        raise AssertionError('Invalid route input accepted')
    receipt = route.receipt()
finally:
    await route.close()
return {'code':code, 'receipt':receipt, 'barrier':barrier.snapshot()}
""".replace("EXPRESSION", expression),
    )
    assert result["code"] == "M62_NATIVE_ARGUMENTS_NOT_QUALIFIED"
    assert result["receipt"]["native_context_calls"] == 0
    assert result["barrier"]["http_transport_interceptions"] == 0
    assert result["barrier"]["network_denial_count"] == 0


def test_pre_http_sdk_exception_keeps_identity_and_never_retries(tmp_path):
    result = isolated(
        tmp_path,
        r"""
route = await module.create_route(host, barrier)
query_calls = 0
sentinel = ValueError('M62_SYNTHETIC_PRIVATE_EXCEPTION_DO_NOT_EXPORT')
async def injected_query(*_args, **_kwargs):
    nonlocal query_calls
    query_calls += 1
    raise sentinel
route.provider._query = injected_query
try:
    try:
        await route.complete({'chat_provider_id': module.PROVIDER_ID,
                              'prompt': '合成输入', 'contexts': []})
    except ValueError as exc:
        same = exc is sentinel
    else:
        raise AssertionError('The pre-HTTP failure was replaced by success')
    receipt = route.receipt()
finally:
    await route.close()
return {'same_exception_instance': same, 'query_calls': query_calls,
        'receipt': receipt, 'barrier': barrier.snapshot()}
""",
    )
    assert result["same_exception_instance"] is True
    assert result["query_calls"] == 1
    assert result["receipt"]["native_context_calls"] == 1
    assert result["receipt"]["native_outer_error_handler_calls"] == 1
    assert result["barrier"]["http_transport_interceptions"] == 0
    assert result["barrier"]["network_denial_count"] == 0


def test_second_attempt_and_closed_route_are_refused(tmp_path):
    result = isolated(
        tmp_path,
        r"""
route = await module.create_route(host, barrier)
arguments = {'chat_provider_id': module.PROVIDER_ID, 'prompt': '合成输入', 'contexts': []}
try:
    await route.complete(arguments)
except BaseException as exc:
    assert exc is barrier.stop
try:
    await route.complete(arguments)
except module.RouteRefused as exc:
    repeated = exc.code
await route.close()
try:
    await route.complete(arguments)
except module.RouteRefused as exc:
    closed = exc.code
return {'repeated': repeated, 'closed': closed, 'barrier': barrier.snapshot()}
""",
    )
    assert result["repeated"] == "M62_NATIVE_SINGLE_ATTEMPT_ONLY"
    assert result["closed"] == "M62_NATIVE_ROUTE_CLOSED"
    assert result["barrier"]["http_transport_interceptions"] == 1
    assert result["barrier"]["network_denial_count"] == 0


@pytest.mark.parametrize(
    "name",
    [
        "OPENAI_API_KEY",
        "DEEPSEEK_API_KEY",
        "OPENAI_PROJECT_ID",
        "ASTRBOT_DASHBOARD_INITIAL_PASSWORD",
        "ASTRBOT_RESET_DASHBOARD_PASSWORD",
    ],
)
def test_ambient_credential_names_refuse_before_sdk_import(tmp_path, name):
    result = isolated(
        tmp_path,
        r"""
credential_name = ENVIRONMENT_NAME
os.environ[credential_name] = 'M62_SYNTHETIC_PRIVATE_EXCEPTION_DO_NOT_EXPORT'
environment_type = type(os.environ)
original_getitem = environment_type.__getitem__
credential_reads = []
def refuse_credential_value_read(environment, key):
    if key == credential_name:
        credential_reads.append(True)
        raise AssertionError('Credential value access is forbidden')
    return original_getitem(environment, key)
environment_type.__getitem__ = refuse_credential_value_read
try:
    try:
        await module.create_route(host, barrier)
    except module.RouteRefused as exc:
        code = exc.code
    else:
        raise AssertionError('Ambient credential environment was accepted')
finally:
    environment_type.__getitem__ = original_getitem
return {'code': code, 'sdk_imported': 'astrbot.core' in sys.modules,
        'credential_value_reads': len(credential_reads), 'barrier': barrier.snapshot()}
""".replace("ENVIRONMENT_NAME", repr(name)),
    )
    assert result["code"] == "M62_AMBIENT_PROVIDER_CREDENTIALS_REFUSED"
    assert result["credential_value_reads"] == 0
    assert result["sdk_imported"] is False
    assert result["barrier"]["guarded_clients_created"] == 0
    assert result["barrier"]["http_transport_interceptions"] == 0


@pytest.mark.parametrize("problem", ["wrong_root", "metrics_not_disabled", "wrong_sdk_version"])
def test_unqualified_runtime_refuses_before_sdk_import(tmp_path, problem):
    changes = {
        "wrong_root": "os.environ['ASTRBOT_ROOT'] = str(work/'elsewhere')",
        "metrics_not_disabled": "os.environ.pop('ASTRBOT_DISABLE_METRICS')",
        "wrong_sdk_version": "original_version=module.importlib.metadata.version\nmodule.importlib.metadata.version=lambda name: '0.0.0' if name == 'astrbot' else original_version(name)",
    }
    result = isolated(
        tmp_path,
        changes[problem]
        + r"""
try:
    await module.create_route(host, barrier)
except module.RouteRefused as exc:
    code = exc.code
else:
    raise AssertionError('Unqualified runtime accepted')
return {'code': code, 'sdk_imported': 'astrbot.core' in sys.modules,
        'barrier': barrier.snapshot()}
""",
    )
    expected = (
        "M62_ASTRBOT_VERSION_NOT_QUALIFIED"
        if problem == "wrong_sdk_version"
        else "M62_PRIVATE_HOST_ENVIRONMENT_REQUIRED"
    )
    assert result["code"] == expected
    assert result["sdk_imported"] is False
    assert result["barrier"]["guarded_clients_created"] == 0


def test_missing_guard_cannot_construct_sdk_client(tmp_path):
    result = isolated(
        tmp_path,
        r"""
try:
    await module.create_route(host, None)
except module.RouteRefused as exc:
    code = exc.code
else:
    raise AssertionError('Missing network barrier accepted')
return {'code':code, 'sdk_imported':'astrbot.core' in sys.modules,
        'barrier':barrier.snapshot()}
""",
    )
    assert result["code"] == "M62_NETWORK_BARRIER_REQUIRED"
    assert result["sdk_imported"] is False
    assert result["barrier"]["guarded_clients_created"] == 0


def test_unexpected_provider_success_cannot_fabricate_a_model_reply(tmp_path):
    result = isolated(
        tmp_path,
        r"""
route = await module.create_route(host, barrier)
async def deliberately_invalid_test_response(**_kwargs):
    return object()
route._native_generate = deliberately_invalid_test_response
try:
    try:
        await route.complete({'chat_provider_id':module.PROVIDER_ID,'prompt':'合成输入'})
    except module.RouteRefused as exc:
        code = exc.code
    else:
        raise AssertionError('Unrequested response passed as a model result')
    receipt = route.receipt()
finally:
    await route.close()
return {'code':code,'receipt':receipt,'barrier':barrier.snapshot()}
""",
    )
    assert result["code"] == "M62_UNEXPECTED_PROVIDER_RESPONSE"
    assert result["receipt"]["real_model_responses"] == 0
    assert result["barrier"]["expected_http_stops"] == 0
    assert result["barrier"]["http_transport_interceptions"] == 0


def test_cached_sdk_from_another_root_is_not_rebound(tmp_path):
    result = isolated(
        tmp_path,
        r"""
route = await module.create_route(host, barrier)
await route.close()
other = work/'other-host'; other.mkdir()
os.environ['ASTRBOT_ROOT'] = str(other)
try:
    await module.create_route(other, barrier)
except module.RouteRefused as exc:
    code = exc.code
else:
    raise AssertionError('Cached SDK was rebound to another host')
return {'code':code,'new_host_untouched':not list(other.iterdir()),
        'barrier':barrier.snapshot()}
""",
    )
    assert result["code"] == "M62_SDK_ALREADY_BOUND_TO_ANOTHER_ROOT"
    assert result["new_host_untouched"] is True
    assert result["barrier"]["guarded_clients_created"] == 1
