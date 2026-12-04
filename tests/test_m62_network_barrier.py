"""Fresh-process zero-network boundary tests; no AstrBot response is fabricated."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def child_environment(source):
    env = {
        name: source[name]
        for name in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LD_LIBRARY_PATH")
        if name in source
    }
    env.update(
        PYTHONPATH=str(ROOT),
        PYTHONUTF8="1",
        PYTHONIOENCODING="utf-8",
        PYTHONDONTWRITEBYTECODE="1",
    )
    if os.name != "nt":
        env["LD_LIBRARY_PATH"] = str(Path(sys.base_prefix) / "lib")
    return env


def isolated(body):
    source = r"""
import asyncio, json, os, socket, sys
import httpx
from experiments.memory_m6.network_barrier import (
    BarrierViolation, ExpectedHTTPStop, FAKE_API_KEY, NetworkBarrier,
)
loop = asyncio.new_event_loop()
def payload():
    return {'model':'deepseek-flash', 'max_tokens':400, 'stream':False,
            'messages':[{'role':'user','content':'合成私有正文_SYNTHETIC_BODY_NOT_IN_DIAGNOSTICS'}]}
def headers():
    return {'authorization':'Bearer '+FAKE_API_KEY}
async def exercise():
"""
    source += "\n".join("    " + line for line in body.splitlines())
    source += r"""
result = asyncio.run(exercise(), loop_factory=lambda: loop)
print(json.dumps(result, ensure_ascii=False, sort_keys=True))
"""
    done = subprocess.run(
        [sys.executable, "-c", source],
        cwd=ROOT,
        env=child_environment(os.environ),
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_launcher_reads_only_named_safe_values_without_enumerating_environment():
    class Trap:
        def __init__(self):
            self.membership = []
            self.reads = []

        def __contains__(self, name):
            self.membership.append(name)
            return name in {"PATH", "TEMP"}

        def __getitem__(self, name):
            assert name in {"PATH", "TEMP"}
            self.reads.append(name)
            return "synthetic-" + name

        def __iter__(self):
            raise AssertionError("Do not enumerate environment names or values")

        def items(self):
            raise AssertionError("Do not read all environment values before filtering")

        def values(self):
            raise AssertionError("Do not read all environment values")

    trap = Trap()
    env = child_environment(trap)
    assert trap.membership == ["PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LD_LIBRARY_PATH"]
    assert trap.reads == ["PATH", "TEMP"]
    assert env["PATH"] == "synthetic-PATH" and env["TEMP"] == "synthetic-TEMP"
    assert set(env) <= {
        "PATH",
        "SYSTEMROOT",
        "WINDIR",
        "TEMP",
        "TMP",
        "LD_LIBRARY_PATH",
        "PYTHONPATH",
        "PYTHONUTF8",
        "PYTHONIOENCODING",
        "PYTHONDONTWRITEBYTECODE",
    }


@pytest.mark.parametrize("value", ["False", "None", "1", "'true'"])
def test_scope_must_be_explicit_true(value):
    result = isolated(
        f"""
try:
    NetworkBarrier(synthetic_only={value})
except BarrierViolation as exc:
    return {{'reason':exc.code, 'args':list(exc.args)}}
raise AssertionError('scope accepted')
"""
    )
    assert result == {"reason": "M62_SYNTHETIC_ONLY_REQUIRED", "args": []}


def test_signal_is_not_a_retryable_exception_or_cancellation():
    result = isolated(
        """
barrier = NetworkBarrier(synthetic_only=True)
assert isinstance(barrier.stop, BaseException)
assert not isinstance(barrier.stop, (Exception, asyncio.CancelledError))
assert str(barrier.stop) == '' and barrier.stop.args == ()
assert barrier.stop is not NetworkBarrier(synthetic_only=True).stop
return {'args':list(barrier.stop.args)}
"""
    )
    assert result == {"args": []}


def test_install_numeric_self_checks_and_repeat_check_are_body_free():
    result = isolated(
        """
barrier = NetworkBarrier(synthetic_only=True).install()
before = barrier.snapshot()
assert barrier.self_check() == before['self_check']
assert barrier.snapshot() == before
try:
    barrier.install()
except BarrierViolation as exc:
    assert exc.code == 'M62_BARRIER_ALREADY_INSTALLED'
else:
    raise AssertionError('hook reinstalled')
return before
"""
    )
    assert result["self_check"]["self_check_denials"] == 2
    assert result["network_denial_count"] == 0
    assert result["provider_request_count"] == 0
    assert result["http_transport_interceptions"] == 0
    assert result["self_check"]["socket_creation_blocked"] is True


@pytest.mark.parametrize(
    "event",
    [
        "socket.__new__",
        "socket.bind",
        "socket.connect",
        "socket.connect_ex",
        "socket.getaddrinfo",
        "socket.gethostbyaddr",
        "socket.gethostbyname",
        "socket.gethostbyname_ex",
        "socket.getnameinfo",
        "socket.sendto",
        "socket.sendmsg",
    ],
)
def test_network_events_are_denied_without_recording_arguments(event):
    result = isolated(
        f"""
barrier = NetworkBarrier(synthetic_only=True).install()
try:
    sys.audit({event!r}, 'SYNTHETIC_PRIVATE_ENDPOINT_NOT_EXPORTED', 'FAKE_SECRET_ARGUMENT')
except BarrierViolation as exc:
    assert exc.code == 'M62_NETWORK_ATTEMPT_BLOCKED'
    assert not exc.args
else:
    raise AssertionError('network audit permitted')
return barrier.snapshot()
"""
    )
    encoded = json.dumps(result)
    assert "SYNTHETIC_PRIVATE_ENDPOINT_NOT_EXPORTED" not in encoded
    assert "FAKE_SECRET_ARGUMENT" not in encoded
    assert result["network_denial_count"] == 1
    assert result["network_denial_events"] == [event]


def test_real_socket_and_numeric_resolver_entrypoints_are_blocked():
    result = isolated(
        """
precreated = socket.socket()
barrier = NetworkBarrier(synthetic_only=True).install()
for callback in (
    lambda: socket.socket(),
    lambda: socket.getaddrinfo('127.0.0.1', 9, flags=socket.AI_NUMERICHOST),
    lambda: precreated.connect(('127.0.0.1', 9)),
    lambda: precreated.bind(('127.0.0.1', 0)),
):
    try:
        callback()
    except BarrierViolation:
        pass
    else:
        raise AssertionError('socket operation reached OS')
precreated.close()
return barrier.snapshot()
"""
    )
    assert result["network_denial_count"] == 4
    assert result["provider_request_count"] == 0


def test_denial_observations_remain_bounded():
    result = isolated(
        """
barrier = NetworkBarrier(synthetic_only=True).install()
for _ in range(5000):
    try:
        sys.audit('socket.connect', 'DO_NOT_EXPORT_ENDPOINT')
    except BarrierViolation:
        pass
return barrier.snapshot()
"""
    )
    assert result["network_denial_count"] == 4096
    assert len(result["network_denial_events"]) == 64
    assert result["counter_overflow"] is True
    assert result["violation_codes"] == ["M62_NETWORK_ATTEMPT_BLOCKED"]


def test_nested_constructor_guard_has_no_real_pool_or_environment_proxy():
    result = isolated(
        """
barrier = NetworkBarrier(synthetic_only=True).install()
original = httpx.AsyncClient.__init__
os.environ['HTTPS_PROXY'] = 'http://SYNTHETIC_PRIVATE_PROXY:9'
with barrier.client_construction():
    patched = httpx.AsyncClient.__init__
    with barrier.client_construction():
        assert httpx.AsyncClient.__init__ is patched
        client = httpx.AsyncClient()
        barrier.assert_guarded_client(client)
    assert httpx.AsyncClient.__init__ is patched
    assert barrier.snapshot()['constructor_patch_active'] is True
assert httpx.AsyncClient.__init__ is original
barrier.assert_guarded_client(client)
assert client._mounts == {} and client._trust_env is False
assert not isinstance(client._transport, httpx.AsyncHTTPTransport)
await client.aclose()
return barrier.snapshot()
"""
    )
    assert result["guarded_clients_created"] == 1
    assert result["constructor_patch_active"] is False
    assert result["network_denial_count"] == 0
    assert "SYNTHETIC_PRIVATE_PROXY" not in json.dumps(result)


def test_default_and_proxy_pool_constructors_are_never_entered():
    result = isolated(
        """
barrier = NetworkBarrier(synthetic_only=True).install()
original_transport = httpx.AsyncHTTPTransport.__init__
original_proxy = httpx.AsyncClient._init_proxy_transport
def no_real_pool(*args, **kwargs):
    raise AssertionError('a delegating pool was constructed')
httpx.AsyncHTTPTransport.__init__ = no_real_pool
httpx.AsyncClient._init_proxy_transport = no_real_pool
try:
    with barrier.client_construction():
        client = httpx.AsyncClient()
    barrier.assert_guarded_client(client)
    await client.aclose()
finally:
    httpx.AsyncHTTPTransport.__init__ = original_transport
    httpx.AsyncClient._init_proxy_transport = original_proxy
return barrier.snapshot()
"""
    )
    assert result["guarded_clients_created"] == 1
    assert result["network_denial_count"] == 0


def test_nested_constructor_tamper_is_detected_and_original_restored():
    result = isolated(
        """
barrier = NetworkBarrier(synthetic_only=True).install()
original = httpx.AsyncClient.__init__
try:
    with barrier.client_construction():
        with barrier.client_construction():
            httpx.AsyncClient.__init__ = lambda *_args, **_kwargs: None
except BarrierViolation as exc:
    assert exc.code == 'M62_CONSTRUCTOR_SCOPE_INVALID'
else:
    raise AssertionError('tamper accepted')
assert httpx.AsyncClient.__init__ is original
return barrier.snapshot()
"""
    )
    assert result["constructor_patch_active"] is False
    assert result["guarded_clients_created"] == 0


@pytest.mark.parametrize(
    "options",
    [
        "{'proxy':'http://127.0.0.1:9'}",
        "{'transport':httpx.MockTransport(lambda request: httpx.Response(200))}",
        "{'mounts':{'all://':httpx.MockTransport(lambda request: httpx.Response(200))}}",
    ],
)
def test_constructor_refuses_proxy_custom_transport_or_mounts(options):
    result = isolated(
        f"""
barrier = NetworkBarrier(synthetic_only=True).install()
original = httpx.AsyncClient.__init__
try:
    with barrier.client_construction():
        httpx.AsyncClient(**{options})
except BarrierViolation as exc:
    assert exc.code == 'M62_CLIENT_OPTIONS_REFUSED'
else:
    raise AssertionError('override accepted')
assert httpx.AsyncClient.__init__ is original
return barrier.snapshot()
"""
    )
    assert result["guarded_clients_created"] == 0
    assert result["network_denial_count"] == 0


def test_constructor_restores_after_body_exception():
    result = isolated(
        """
barrier = NetworkBarrier(synthetic_only=True).install()
original = httpx.AsyncClient.__init__
try:
    with barrier.client_construction():
        raise ValueError('SYNTHETIC_EXCEPTION_MESSAGE_NOT_IN_DIAGNOSTICS')
except ValueError:
    pass
assert httpx.AsyncClient.__init__ is original
return barrier.snapshot()
"""
    )
    assert result["constructor_patch_active"] is False
    assert "SYNTHETIC_EXCEPTION_MESSAGE_NOT_IN_DIAGNOSTICS" not in json.dumps(result)


def test_successful_http_boundary_never_returns_response_and_keeps_body_private():
    result = isolated(
        """
barrier = NetworkBarrier(synthetic_only=True).install()
with barrier.client_construction():
    client = httpx.AsyncClient()
try:
    try:
        await client.post('https://api.deepseek.com/chat/completions', json=payload(), headers=headers())
    except Exception:
        raise AssertionError('stop translated into ordinary retryable error')
except ExpectedHTTPStop as exc:
    assert exc is barrier.stop and exc.args == ()
else:
    raise AssertionError('fake successful response returned')
await client.aclose()
stored = barrier.private_payload
assert stored == payload()
stored['messages'][0]['content'] = 'MUTATED_COPY'
assert barrier.private_payload == payload()
snapshot = barrier.snapshot()
assert 'SYNTHETIC_BODY_NOT_IN_DIAGNOSTICS' not in json.dumps(snapshot)
assert FAKE_API_KEY not in json.dumps(snapshot)
return snapshot
"""
    )
    assert result["http_transport_interceptions"] == 1
    assert result["expected_http_stops"] == 1
    assert result["provider_request_count"] == result["network_denial_count"] == 0
    assert result["http_envelope"]["message_roles"] == ["user"]
    assert len(result["http_envelope"]["payload_sha256"]) == 64


@pytest.mark.parametrize(
    "url",
    [
        "http://api.deepseek.com/chat/completions",
        "https://other.invalid/chat/completions",
        "https://api.deepseek.com:444/chat/completions",
        "https://api.deepseek.com/chat/completions?PRIVATE_QUERY=1",
        "https://api.deepseek.com/chat/completions#PRIVATE_FRAGMENT",
        "https://PRIVATE_USER:PRIVATE_PASSWORD@api.deepseek.com/chat/completions",
        "https://api.deepseek.com/other",
        "https://api.deepseek.com/%63hat/completions",
    ],
)
def test_invalid_destination_never_yields_an_expected_stop(url):
    result = isolated(
        f"""
barrier = NetworkBarrier(synthetic_only=True).install()
with barrier.client_construction():
    client = httpx.AsyncClient()
request = httpx.Request('POST', {url!r}, json=payload(), headers=headers())
try:
    await client._transport.handle_async_request(request)
except BarrierViolation as exc:
    assert exc.code == 'M62_HTTP_DESTINATION_REFUSED'
else:
    raise AssertionError('target accepted')
await client.aclose()
assert barrier.private_payload is None
return barrier.snapshot()
"""
    )
    assert result["expected_http_stops"] == 0
    assert result["http_envelope"] is None
    assert "PRIVATE_" not in json.dumps(result)


@pytest.mark.parametrize(
    "credential", ["None", "'Bearer SYNTHETIC_UNSELECTED_KEY'", "'Basic fake'"]
)
def test_missing_or_different_credential_is_refused_without_recording_it(credential):
    result = isolated(
        f"""
barrier = NetworkBarrier(synthetic_only=True).install()
with barrier.client_construction():
    client = httpx.AsyncClient()
chosen = {credential}
request = httpx.Request('POST','https://api.deepseek.com/chat/completions',
    json=payload(), headers={{}} if chosen is None else {{'authorization':chosen}})
try:
    await client._transport.handle_async_request(request)
except BarrierViolation as exc:
    assert exc.code == 'M62_HTTP_CREDENTIAL_REFUSED'
else:
    raise AssertionError('credential accepted')
await client.aclose()
return barrier.snapshot()
"""
    )
    assert result["expected_http_stops"] == 0
    assert "UNSELECTED_KEY" not in json.dumps(result)


@pytest.mark.parametrize(
    "change",
    [
        "value['model']='other-model'",
        "value['max_tokens']=401",
        "value['max_tokens']=True",
        "value['stream']=True",
        "value['tools']=[{'type':'function'}]",
        "value['functions']=[{'name':'fake'}]",
        "value['tool_choice']='auto'",
        "value['messages']=[]",
        "value['messages'][0]['role']='tool'",
        "value['messages'][0]['tool_calls']=[{}]",
        "value['messages'][0]['content']=FAKE_API_KEY",
        "value['messages'][0]['content']='x'*200000",
        "value['extra']=[0]*9000",
        "value['extra']=float('nan')",
        "value['extra']=float('inf')",
    ],
)
def test_invalid_wire_parameters_refuse_before_traffic(change):
    result = isolated(
        f"""
barrier = NetworkBarrier(synthetic_only=True).install()
with barrier.client_construction():
    client = httpx.AsyncClient()
value = payload()
{change}
request = httpx.Request('POST','https://api.deepseek.com/chat/completions',
    content=json.dumps(value).encode(),headers=headers())
try:
    await client._transport.handle_async_request(request)
except BarrierViolation as exc:
    assert exc.code == 'M62_HTTP_PAYLOAD_REFUSED'
else:
    raise AssertionError('bad payload accepted')
await client.aclose()
assert barrier.private_payload is None
return barrier.snapshot()
"""
    )
    assert result["expected_http_stops"] == result["provider_request_count"] == 0


@pytest.mark.parametrize("blob", ["b'not json'", "b'\\xff'", "b'['*2000+b']'*2000", "b'1e100000'"])
def test_invalid_or_pathological_json_remains_a_fixed_violation(blob):
    result = isolated(
        f"""
barrier = NetworkBarrier(synthetic_only=True).install()
with barrier.client_construction():
    client = httpx.AsyncClient()
request = httpx.Request('POST','https://api.deepseek.com/chat/completions',content={blob},headers=headers())
try:
    await client._transport.handle_async_request(request)
except BarrierViolation as exc:
    assert exc.code == 'M62_HTTP_PAYLOAD_REFUSED'
else:
    raise AssertionError('malformed JSON accepted')
await client.aclose()
return barrier.snapshot()
"""
    )
    assert result["expected_http_stops"] == 0


def test_second_attempt_is_refused_instead_of_replaying_or_returning_a_response():
    result = isolated(
        """
barrier = NetworkBarrier(synthetic_only=True).install()
with barrier.client_construction():
    client = httpx.AsyncClient()
for index in range(2):
    try:
        await client.post('https://api.deepseek.com/v1/chat/completions', json=payload(), headers=headers())
    except ExpectedHTTPStop as exc:
        assert index == 0 and exc is barrier.stop
    except BarrierViolation as exc:
        assert index == 1 and exc.code == 'M62_MULTIPLE_HTTP_ATTEMPTS'
    else:
        raise AssertionError('response returned')
await client.aclose()
return barrier.snapshot()
"""
    )
    assert result["http_transport_interceptions"] == 2
    assert result["expected_http_stops"] == 1
    assert result["provider_request_count"] == result["network_denial_count"] == 0


def test_concurrent_requests_can_only_reach_one_expected_stop():
    result = isolated(
        """
barrier = NetworkBarrier(synthetic_only=True).install()
with barrier.client_construction():
    client = httpx.AsyncClient()
requests = [client.post('https://api.deepseek.com/chat/completions', json=payload(), headers=headers())
            for _ in range(2)]
results = await asyncio.gather(*requests, return_exceptions=True)
assert sum(item is barrier.stop for item in results) == 1
assert sum(isinstance(item, BarrierViolation) for item in results) == 1
await client.aclose()
return barrier.snapshot()
"""
    )
    assert result["http_transport_interceptions"] == 2
    assert result["expected_http_stops"] == 1
    assert result["provider_request_count"] == result["network_denial_count"] == 0


def test_unknown_violation_reason_cannot_become_diagnostic_text():
    result = isolated(
        """
barrier = NetworkBarrier(synthetic_only=True).install()
try:
    barrier._refuse('SYNTHETIC_EXCEPTION_MESSAGE_DO_NOT_EXPORT')
except BarrierViolation as exc:
    assert exc.code == 'M62_HTTP_PAYLOAD_REFUSED' and not exc.args
return barrier.snapshot()
"""
    )
    assert "SYNTHETIC_EXCEPTION_MESSAGE_DO_NOT_EXPORT" not in json.dumps(result)
    assert result["violation_codes"] == ["M62_HTTP_PAYLOAD_REFUSED"]


def test_other_credential_header_is_refused_without_exporting_it():
    result = isolated(
        """
barrier = NetworkBarrier(synthetic_only=True).install()
with barrier.client_construction():
    client = httpx.AsyncClient()
chosen = headers()
chosen['x-api-key'] = 'SYNTHETIC_WRONG_HEADER_DO_NOT_EXPORT'
try:
    await client.post('https://api.deepseek.com/chat/completions', json=payload(), headers=chosen)
except BarrierViolation as exc:
    assert exc.code == 'M62_HTTP_CREDENTIAL_REFUSED'
else:
    raise AssertionError('additional credential accepted')
await client.aclose()
return barrier.snapshot()
"""
    )
    assert result["expected_http_stops"] == 0
    assert "SYNTHETIC_WRONG_HEADER_DO_NOT_EXPORT" not in json.dumps(result)


def test_client_transport_tamper_is_detected_without_using_fallback():
    result = isolated(
        """
barrier = NetworkBarrier(synthetic_only=True).install()
with barrier.client_construction():
    client = httpx.AsyncClient()
client._transport = httpx.MockTransport(lambda request: httpx.Response(200))
try:
    barrier.assert_guarded_client(client)
except BarrierViolation as exc:
    assert exc.code == 'M62_CLIENT_NOT_GUARDED'
else:
    raise AssertionError('replacement accepted')
await client.aclose()
return barrier.snapshot()
"""
    )
    assert result["expected_http_stops"] == 0
