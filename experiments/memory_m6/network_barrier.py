"""Test-only HTTPX terminal boundary plus a process-lifetime socket/DNS deny gate.

This module never delegates to a real transport, emits a response, reads a host
configuration, or authorizes a model call. Install it only in the dedicated
diagnostic subprocess, after creating that subprocess's native event loop.
Python audit hooks are not an operating-system sandbox against hostile native
code; the contract is the pinned, cooperating AstrBot/OpenAI/HTTPX call chain.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import socket
import sys
import threading
import weakref
from contextlib import contextmanager

import httpx

FAKE_API_KEY = "M62-OFFLINE-NOT-A-REAL-CREDENTIAL"
MAX_BODY_BYTES = 200_000
MAX_BODY_NODES = 8192
MAX_BODY_DEPTH = 64
MAX_RECORDED_DENIALS = 64
MAX_RECORDED_COUNT = 4096
MAX_GUARDED_CLIENTS = 16
_ACTIVE_GUARD = None
_NETWORK_EVENTS = frozenset(
    {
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
    }
)
_VIOLATIONS = frozenset(
    {
        "M62_SYNTHETIC_ONLY_REQUIRED",
        "M62_BARRIER_ALREADY_INSTALLED",
        "M62_BARRIER_NOT_INSTALLED",
        "M62_BARRIER_PROCESS_CHANGED",
        "M62_BARRIER_SELF_CHECK_FAILED",
        "M62_NETWORK_ATTEMPT_BLOCKED",
        "M62_CONSTRUCTOR_SCOPE_INVALID",
        "M62_CLIENT_OPTIONS_REFUSED",
        "M62_CLIENT_NOT_GUARDED",
        "M62_HTTP_DESTINATION_REFUSED",
        "M62_HTTP_CREDENTIAL_REFUSED",
        "M62_HTTP_PAYLOAD_REFUSED",
        "M62_MULTIPLE_HTTP_ATTEMPTS",
    }
)


class ExpectedHTTPStop(BaseException):
    """Unique in-memory stop identity, deliberately outside SDK Exception loops."""


class BarrierViolation(BaseException):
    """A fixed safety reason, never request/exception text or a normal HTTP stop."""

    def __init__(self, code: str):
        self.code = (
            code if type(code) is str and code in _VIOLATIONS else "M62_HTTP_PAYLOAD_REFUSED"
        )
        super().__init__()


class _StopTransport(httpx.AsyncBaseTransport):
    def __init__(self, owner):
        self.owner = owner

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.owner._intercept(request)
        raise AssertionError("Unreachable non-delegating boundary")


def _reject_constant(_value):
    raise ValueError


def _bounded_json(blob):
    value = json.loads(blob.decode("utf-8"), parse_constant=_reject_constant)
    pending, count = [(value, 0)], 0
    while pending:
        item, depth = pending.pop()
        count += 1
        if count > MAX_BODY_NODES or depth > MAX_BODY_DEPTH:
            raise ValueError
        kind = type(item)
        if kind is dict:
            pending.extend((key, depth + 1) for key in item)
            pending.extend((child, depth + 1) for child in item.values())
        elif kind is list:
            pending.extend((child, depth + 1) for child in item)
        elif kind is float:
            if not math.isfinite(item):
                raise ValueError
        elif kind not in {str, int, bool, type(None)}:
            raise ValueError
    return value


class NetworkBarrier:
    """A single diagnostic process and at most one intercepted HTTP attempt.

    ``install`` includes harmless numeric-resolver/socket-construction probes.
    It is intentionally irreversible. ``client_construction`` is a temporary
    constructor patch; guarded clients retain their non-delegating transport
    after the patch is restored. No production code imports this module.
    """

    fake_api_key = FAKE_API_KEY

    def __init__(self, *, synthetic_only: bool):
        if synthetic_only is not True:
            raise BarrierViolation("M62_SYNTHETIC_ONLY_REQUIRED")
        self._lock = threading.RLock()
        self._owner_pid = os.getpid()
        self._installed = False
        self._self_checked = False
        self._probe_event = None
        self._probe_thread = None
        self._probe_events = []
        self._network_count = 0
        self._network_events = []
        self._overflow = False
        self._violations = []
        self._constructor_active = False
        self._constructor_depth = 0
        self._constructor_thread = None
        self._original_constructor = None
        self._guarded_constructor = None
        self._constructed = 0
        self._clients = weakref.WeakSet()
        self._transport = _StopTransport(self)
        self._transport_count = 0
        self._expected_stops = 0
        self._envelope = None
        self._payload = None
        self.stop = ExpectedHTTPStop()

    def _refuse(self, code):
        if type(code) is not str or code not in _VIOLATIONS:
            code = "M62_HTTP_PAYLOAD_REFUSED"
        if code not in self._violations:
            self._violations.append(code)
        raise BarrierViolation(code)

    def _audit(self, event, _arguments):
        if event not in _NETWORK_EVENTS:
            return
        with self._lock:
            if (
                self._probe_event == event
                and self._probe_thread == threading.get_ident()
                and os.getpid() == self._owner_pid
            ):
                self._probe_events.append(event)
                raise BarrierViolation("M62_NETWORK_ATTEMPT_BLOCKED")
            if self._network_count < MAX_RECORDED_COUNT:
                self._network_count += 1
            else:
                self._overflow = True
            if len(self._network_events) < MAX_RECORDED_DENIALS:
                self._network_events.append(event)
            self._refuse("M62_NETWORK_ATTEMPT_BLOCKED")

    def install(self):
        global _ACTIVE_GUARD
        with self._lock:
            if self._installed or _ACTIVE_GUARD is not None:
                self._refuse("M62_BARRIER_ALREADY_INSTALLED")
            if os.getpid() != self._owner_pid:
                self._refuse("M62_BARRIER_PROCESS_CHANGED")
            sys.addaudithook(self._audit)
            self._installed = True
            _ACTIVE_GUARD = self
        self.self_check()
        return self

    def self_check(self):
        with self._lock:
            if not self._installed or os.getpid() != self._owner_pid:
                self._refuse("M62_BARRIER_NOT_INSTALLED")
            if self._self_checked:
                return self._probe_report()
            self._probe_thread = threading.get_ident()
            try:
                self._probe_event = "socket.__new__"
                try:
                    candidate = socket.socket()
                except BarrierViolation:
                    pass
                else:
                    candidate.close()
                    self._refuse("M62_BARRIER_SELF_CHECK_FAILED")
                self._probe_event = "socket.getaddrinfo"
                try:
                    # AI_NUMERICHOST never sends a DNS query, even if a broken
                    # hook unexpectedly lets this check reach the resolver.
                    socket.getaddrinfo("127.0.0.1", 9, flags=socket.AI_NUMERICHOST)
                except BarrierViolation:
                    pass
                else:
                    self._refuse("M62_BARRIER_SELF_CHECK_FAILED")
            finally:
                self._probe_event = self._probe_thread = None
            if self._probe_events != ["socket.__new__", "socket.getaddrinfo"]:
                self._refuse("M62_BARRIER_SELF_CHECK_FAILED")
            self._self_checked = True
            return self._probe_report()

    def _probe_report(self):
        return {
            "socket_creation_blocked": self._self_checked,
            "resolver_entry_blocked": self._self_checked,
            "self_check_denials": len(self._probe_events),
            "numeric_host_only": True,
        }

    def assert_installed(self):
        if (
            not self._installed
            or not self._self_checked
            or _ACTIVE_GUARD is not self
            or os.getpid() != self._owner_pid
        ):
            self._refuse("M62_BARRIER_NOT_INSTALLED")

    @contextmanager
    def client_construction(self):
        self.assert_installed()
        if self._constructor_active:
            if (
                self._constructor_thread != threading.get_ident()
                or httpx.AsyncClient.__init__ is not self._guarded_constructor
            ):
                self._refuse("M62_CONSTRUCTOR_SCOPE_INVALID")
            self._constructor_depth += 1
            try:
                yield self
            finally:
                self._constructor_depth -= 1
                if httpx.AsyncClient.__init__ is not self._guarded_constructor:
                    self._refuse("M62_CONSTRUCTOR_SCOPE_INVALID")
            return
        original = httpx.AsyncClient.__init__

        def guarded_init(client, *args, **kwargs):
            self.assert_installed()
            mounts = kwargs.get("mounts")
            if (
                args
                or kwargs.get("transport") is not None
                or kwargs.get("proxy") is not None
                or self._constructed >= MAX_GUARDED_CLIENTS
                or mounts is not None
                and (type(mounts) is not dict or len(mounts) != 0)
            ):
                self._refuse("M62_CLIENT_OPTIONS_REFUSED")
            kwargs["transport"] = self._transport
            kwargs["trust_env"] = False
            original(client, **kwargs)
            self._constructed += 1
            self._clients.add(client)
            self.assert_guarded_client(client)

        self._constructor_active = True
        self._constructor_depth = 1
        self._constructor_thread = threading.get_ident()
        self._original_constructor = original
        self._guarded_constructor = guarded_init
        httpx.AsyncClient.__init__ = guarded_init
        try:
            yield self
        finally:
            changed = httpx.AsyncClient.__init__ is not guarded_init
            httpx.AsyncClient.__init__ = original
            self._constructor_active = False
            self._constructor_depth = 0
            self._constructor_thread = None
            self._original_constructor = self._guarded_constructor = None
            if changed:
                self._refuse("M62_CONSTRUCTOR_SCOPE_INVALID")

    def assert_guarded_client(self, client):
        self.assert_installed()
        if (
            type(client) is not httpx.AsyncClient
            or client not in self._clients
            or client._transport is not self._transport
            or client._mounts
            or client._trust_env is not False
        ):
            self._refuse("M62_CLIENT_NOT_GUARDED")

    def _intercept(self, request):
        self.assert_installed()
        if self._transport_count < MAX_RECORDED_COUNT:
            self._transport_count += 1
        else:
            self._overflow = True
        if self._transport_count != 1:
            self._refuse("M62_MULTIPLE_HTTP_ATTEMPTS")
        url = request.url
        if (
            request.method != "POST"
            or url.scheme != "https"
            or url.host != "api.deepseek.com"
            or url.port not in (None, 443)
            or url.path not in {"/chat/completions", "/v1/chat/completions"}
            or url.raw_path not in {b"/chat/completions", b"/v1/chat/completions"}
            or url.query
            or url.fragment
            or url.userinfo
        ):
            self._refuse("M62_HTTP_DESTINATION_REFUSED")
        if request.headers.get("authorization") != "Bearer " + FAKE_API_KEY or any(
            name in request.headers for name in ("proxy-authorization", "x-api-key", "api-key")
        ):
            self._refuse("M62_HTTP_CREDENTIAL_REFUSED")
        try:
            blob = request.content
            if not 0 < len(blob) <= MAX_BODY_BYTES or FAKE_API_KEY.encode() in blob:
                raise ValueError
            payload = _bounded_json(blob)
            messages = payload.get("messages") if type(payload) is dict else None
            if (
                payload.get("model") != "deepseek-flash"
                or type(payload.get("max_tokens")) is not int
                or not 1 <= payload["max_tokens"] <= 400
                or payload.get("stream") is not False
                or payload.get("tools")
                or payload.get("functions")
                or payload.get("tool_choice") not in (None, "none")
                or payload.get("function_call") not in (None, "none")
                or type(messages) is not list
                or not 1 <= len(messages) <= 64
                or any(
                    type(message) is not dict
                    or message.get("role") not in {"system", "user", "assistant"}
                    or message.get("tool_calls")
                    or message.get("function_call")
                    for message in messages
                )
            ):
                raise ValueError
        except (
            AttributeError,
            KeyError,
            TypeError,
            ValueError,
            UnicodeError,
            RecursionError,
            httpx.RequestNotRead,
        ):
            self._refuse("M62_HTTP_PAYLOAD_REFUSED")
        self._payload = payload
        self._envelope = {
            "boundary": "HTTPX_ASYNC_TRANSPORT",
            "method": "POST",
            "origin": "https://api.deepseek.com",
            "path": url.path,
            "model": "deepseek-flash",
            "max_output_tokens": payload["max_tokens"],
            "body_bytes": len(blob),
            "payload_sha256": hashlib.sha256(blob).hexdigest(),
            "message_count": len(messages),
            "message_roles": [message["role"] for message in messages],
        }
        self._expected_stops = 1
        raise self.stop

    @property
    def private_payload(self):
        return copy.deepcopy(self._payload)

    @property
    def transport_count(self):
        return self._transport_count

    @property
    def network_denials(self):
        return tuple(self._network_events)

    @property
    def network_denial_count(self):
        return self._network_count

    def snapshot(self):
        return {
            "format": "nianqing-m62-network-barrier/1",
            "synthetic_only": True,
            "installed": self._installed,
            "self_check": self._probe_report(),
            "process_matches": os.getpid() == self._owner_pid,
            "guarded_clients_created": self._constructed,
            "constructor_patch_active": self._constructor_active,
            "http_transport_interceptions": self._transport_count,
            "expected_http_stops": self._expected_stops,
            "network_denial_count": self._network_count,
            "network_denial_events": list(self._network_events),
            "counter_overflow": self._overflow,
            "violation_codes": list(self._violations),
            "provider_request_count": 0,
            "http_envelope": copy.deepcopy(self._envelope),
            "qualification": "PINNED_COOPERATING_PROCESS_NOT_HOSTILE_NATIVE_CODE_SANDBOX",
        }
