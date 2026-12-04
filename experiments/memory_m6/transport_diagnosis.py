"""M6.2: real native host routing, fake credentials, zero network or model calls.

Only this independent diagnostic entrypoint imports the terminal HTTP barrier.
Original business sources and original parent data are never patched in place.
No command enables the remaining real-request authorization.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import hashlib
import importlib
import importlib.metadata
import json
import logging
import os
import platform
import re
import sqlite3
import stat
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath
from types import ModuleType
from uuid import uuid4

TOOLS = Path(__file__).resolve().parent
REPOSITORY = TOOLS.parents[1]
LEGACY_SOURCE = "64e8cf41a62b9e7d15931202a3f9f8830fe9365d"
CANDIDATE_SOURCE = "2d4bd579491f1cea2e05b1236fbc06c501d44d40"
PARENT_DELIVERY = "227cb949574ab5aa7a3f93f4b5d6ef96b0a05cdc"
PREVIOUS_DIAGNOSTIC_DELIVERY = "c8701e30e900bea7dd5d1fd01c98135f5bc675ee"
_TOOL_NAMESPACE = "_nianqing_m62_tools"
A = "A_PRE_HTTP_PLUGIN_EXCEPTION"
B = "B_EXPECTED_HTTP_INTERCEPT_NO_REPRODUCTION"
C = "C_EXACT_RECONSTRUCTION_UNVERIFIED"
D = "D_CANDIDATE_ONLY_PRE_HTTP_FAILURE"
_ARCHIVES = {
    "legacy": (
        "legacy-source64.zip",
        "legacy-source-map.json",
        "b555954f674aa303a928223a1c92b269c90b8107c32604063c75a4129ab734cf",
        "9d1a84e5d0f490396338c2c44750653da70a4ca7a6b035320bc8089983958b77",
        LEGACY_SOURCE,
        124,
    ),
    "candidate": (
        "candidate-source2d.zip",
        "candidate-source-map.json",
        "a437c9ae0ccffa776fca1e17047d82001be466d0992ba91585877ded409affef",
        "6280c1a374c0a7306bfd3295353d58d1dd5964958b1b3385b0e6ccf9d83a0f3f",
        CANDIDATE_SOURCE,
        99,
    ),
}
_SOURCE_FIELDS = frozenset(
    {
        "format",
        "classification",
        "diagnostic_code",
        "diagnostics",
        "expected_interception",
        "last_observed_stage",
        "observed_failure_origin",
        "input_evidence_match",
        "identity_match",
        "unchanged_cognitive_state",
        "old_events_unchanged",
        "cleanup_verified",
        "component_entries",
        "transport",
        "route",
        "real_model_calls",
        "original_root_cause_confirmed",
        "paid_continuation_enabled",
    }
)
_CODES = frozenset(
    {
        "M62_NOT_EXACT",
        "M62_INPUT_OR_IDENTITY_UNVERIFIED",
        "M62_NETWORK_GUARD_REFUSED",
        "M62_UNHANDLED_OR_CANCELLED",
        "M62_RUNTIME_OR_OBSERVER_UNVERIFIED",
        "M62_EXPECTED_HTTP_STOP_NOT_ORIGINAL_FAILURE",
        "M62_PLUGIN_FAILURE_OBSERVED_BEFORE_HTTP",
        "M62_EVIDENCE_OR_TERMINATION_UNVERIFIED",
        "M62_CHILD_SETUP_OR_RUNTIME_UNVERIFIED",
    }
)
_REFUSALS = frozenset(
    {
        "M62_INVALID_ARGUMENTS",
        "M62_TOOL_NAMESPACE_CHANGED",
        "M62_UNKNOWN_BUSINESS_SOURCE",
        "M62_FROZEN_SOURCE_CHANGED",
        "M62_SOURCE_MAP_INVALID",
        "M62_SOURCE_DESTINATION_EXISTS",
        "M62_CHILD_RESULT_UNVERIFIED",
        "M62_PARENT_CHANGED",
        "M62_CHILD_TIMEOUT_NO_RETRY",
        "M62_CHILD_EXIT_UNVERIFIED",
        "M62_RUNTIME_NOT_QUALIFIED",
        "M62_REAL_REQUESTS_NOT_AUTHORIZED",
        "M62_DIAGNOSTIC_EVIDENCE_UNVERIFIED",
    }
)


class Refused(ValueError):
    def __init__(self, code):
        self.code = (
            code
            if type(code) is str and code in _REFUSALS
            else "M62_DIAGNOSTIC_EVIDENCE_UNVERIFIED"
        )
        super().__init__(self.code)


class Parser(argparse.ArgumentParser):
    def error(self, _message):
        raise Refused("M62_INVALID_ARGUMENTS")


def _sha(blob):
    return hashlib.sha256(blob).hexdigest()


def contract():
    return {
        "format": "nianqing-m62-zero-network-plan/1",
        "business_version": "v0.6.0a41",
        "schema": 9,
        "parent_delivery_commit": PARENT_DELIVERY,
        "previous_diagnostic_delivery_commit": PREVIOUS_DIAGNOSTIC_DELIVERY,
        "legacy_source_commit": LEGACY_SOURCE,
        "candidate_source_commit": CANDIDATE_SOURCE,
        "astrbot_version": "4.29.4",
        "original_runtime": {
            "system": "Windows",
            "python": "3.12.10",
            "astrbot": "4.29.4",
            "sqlite": "3.49.1",
        },
        "historical_openai_httpx_identity": "NOT_RECORDED_NOT_BACKFILLED",
        "model": "deepseek-flash",
        "provider_id": "nianqing-deepseek-flash",
        "maximum_real_requests": 0,
        "maximum_http_interceptions_per_source": 1,
        "automatic_retry": False,
        "fake_credentials_only": True,
        "production_configuration_read": False,
        "original_maximum_requests": 37,
        "reported_parent_requests": 9,
        "remaining_maximum_requests": 28,
        "remaining_reply_requests": 15,
        "remaining_extraction_requests": 13,
        "max_output_tokens_per_request": 400,
        "paid_calls_enabled": False,
        "first_five_replayed_to_model": False,
        "original_root_cause_confirmed": False,
        "qualification": "NATIVE_ROUTE_DIAGNOSTIC_NOT_A_FIX_OR_PAID_CONTINUATION",
        "production_changes": False,
    }


def _load_tool(name):
    package = sys.modules.get(_TOOL_NAMESPACE)
    if package is None:
        package = ModuleType(_TOOL_NAMESPACE)
        package.__path__ = [str(TOOLS)]
        sys.modules[_TOOL_NAMESPACE] = package
    elif list(package.__path__) != [str(TOOLS)]:
        raise Refused("M62_TOOL_NAMESPACE_CHANGED")
    return importlib.import_module(_TOOL_NAMESPACE + "." + name)


def _write(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def _runtime():
    try:
        astrbot = importlib.metadata.version("astrbot")
    except importlib.metadata.PackageNotFoundError:
        astrbot = None
    system = platform.system()
    return {
        "system": system,
        "python": platform.python_version(),
        "astrbot": astrbot,
        "sqlite": sqlite3.sqlite_version,
        "qualified_software_runtime": sys.version_info[:2] == (3, 12)
        and astrbot == "4.29.4"
        and system in {"Windows", "Linux"},
        "scope": "NATIVE_WINDOWS_DIAGNOSTIC_NOT_HARDWARE_QUALIFICATION"
        if system == "Windows"
        else "LINUX_SOFTWARE_VALIDATION_ONLY",
        "physical_ssd_verified": False,
        "hardware_power_loss_verified": False,
    }


def _copy_business_source(kind, destination):
    if kind not in _ARCHIVES:
        raise Refused("M62_UNKNOWN_BUSINESS_SOURCE")
    archive_name, map_name, archive_sha, map_sha, source_commit, count = _ARCHIVES[kind]
    map_bytes = (TOOLS / map_name).read_bytes()
    archive_bytes = (TOOLS / archive_name).read_bytes()
    if _sha(map_bytes) != map_sha or _sha(archive_bytes) != archive_sha:
        raise Refused("M62_FROZEN_SOURCE_CHANGED")
    index = json.loads(map_bytes)
    files = index["files"]
    if (
        index.get("source_commit") != source_commit
        or index.get("archive_sha256") != archive_sha
        or type(files) is not dict
        or len(files) != count
    ):
        raise Refused("M62_SOURCE_MAP_INVALID")
    destination = Path(destination)
    if destination.exists():
        raise Refused("M62_SOURCE_DESTINATION_EXISTS")
    # Archive hashes pin all bytes before any extraction. Only map-listed plain
    # source files are copied; never a compiled cache, old runtime DB or symlink.
    with zipfile.ZipFile(TOOLS / archive_name) as archive:
        if len(archive.namelist()) != count or set(archive.namelist()) != set(files):
            raise Refused("M62_SOURCE_MAP_INVALID")
        payload = {}
        for name, digest in files.items():
            path = PurePosixPath(name)
            info = archive.getinfo(name)
            if (
                path.is_absolute()
                or ".." in path.parts
                or "\\" in name
                or "__pycache__" in path.parts
                or name.endswith((".pyc", ".sqlite3", ".db"))
                or info.file_size > 8 * 1024 * 1024
                or stat.S_IFMT(info.external_attr >> 16) not in {0, stat.S_IFREG}
            ):
                raise Refused("M62_SOURCE_MAP_INVALID")
            blob = archive.read(name)
            if _sha(blob) != digest or blob.startswith(b"SQLite format 3\x00"):
                raise Refused("M62_FROZEN_SOURCE_CHANGED")
            payload[name] = blob
    destination.mkdir(mode=0o700, exist_ok=False)
    for name, blob in payload.items():
        target = destination / name
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(blob)
    return {
        "source_commit": source_commit,
        "file_count": count,
        "archive_sha256": archive_sha,
        "source_map_sha256": _sha(json.dumps(files, sort_keys=True).encode()),
        "compiled_cache_copied": False,
        "tool_files_inserted_into_business_source": False,
    }


def _empty_case():
    return {
        "format": "nianqing-m62-source-diagnosis/1",
        "classification": C,
        "diagnostic_code": "M62_CHILD_SETUP_OR_RUNTIME_UNVERIFIED",
        "diagnostics": {
            "exception_type": None,
            "failure_stage": None,
            "primary_failure": None,
            "dispatch_started": False,
            "provider_request_count": 0,
        },
        "expected_interception": False,
        "last_observed_stage": "retrieval",
        "observed_failure_origin": None,
        "input_evidence_match": False,
        "identity_match": False,
        "unchanged_cognitive_state": False,
        "old_events_unchanged": False,
        "cleanup_verified": False,
        "component_entries": {"context": False, "provider": False},
        "transport": {},
        "route": {},
        "real_model_calls": 0,
        "original_root_cause_confirmed": False,
        "paid_continuation_enabled": False,
    }


def _require(condition):
    if not condition:
        raise Refused("M62_CHILD_RESULT_UNVERIFIED")


def _integer(value, minimum, maximum):
    return type(value) is int and minimum <= value <= maximum


def _metadata_transport(value):
    if value == {}:
        return
    _require(
        set(value)
        == {
            "format",
            "synthetic_only",
            "installed",
            "self_check",
            "process_matches",
            "guarded_clients_created",
            "constructor_patch_active",
            "http_transport_interceptions",
            "expected_http_stops",
            "network_denial_count",
            "network_denial_events",
            "counter_overflow",
            "violation_codes",
            "provider_request_count",
            "http_envelope",
            "qualification",
        }
    )
    for key in (
        "synthetic_only",
        "installed",
        "process_matches",
        "constructor_patch_active",
        "counter_overflow",
    ):
        _require(type(value[key]) is bool)
    _require(value["format"] == "nianqing-m62-network-barrier/1")
    _require(value["qualification"] == "PINNED_COOPERATING_PROCESS_NOT_HOSTILE_NATIVE_CODE_SANDBOX")
    _require(value["synthetic_only"] and value["installed"] and value["process_matches"])
    _require(
        type(value["self_check"]) is dict
        and set(value["self_check"])
        == {
            "socket_creation_blocked",
            "resolver_entry_blocked",
            "self_check_denials",
            "numeric_host_only",
        }
    )
    check = value["self_check"]
    _require(
        all(
            check[k] is True
            for k in ("socket_creation_blocked", "resolver_entry_blocked", "numeric_host_only")
        )
    )
    _require(_integer(check["self_check_denials"], 2, 2))
    for key, maximum in (
        ("guarded_clients_created", 16),
        ("http_transport_interceptions", 4096),
        ("expected_http_stops", 1),
        ("network_denial_count", 4096),
        ("provider_request_count", 0),
    ):
        _require(_integer(value[key], 0, maximum))
    network = _load_tool("network_barrier")
    for key, allowed in (
        ("network_denial_events", network._NETWORK_EVENTS),
        ("violation_codes", network._VIOLATIONS),
    ):
        entries = value[key]
        _require(type(entries) is list and len(entries) <= 64)
        _require(all(type(item) is str and item in allowed for item in entries))
    envelope = value["http_envelope"]
    if envelope is not None:
        _require(
            type(envelope) is dict
            and set(envelope)
            == {
                "boundary",
                "method",
                "origin",
                "path",
                "model",
                "max_output_tokens",
                "body_bytes",
                "payload_sha256",
                "message_count",
                "message_roles",
            }
        )
        _require(envelope["boundary"] == "HTTPX_ASYNC_TRANSPORT" and envelope["method"] == "POST")
        _require(
            envelope["origin"] == "https://api.deepseek.com"
            and envelope["model"] == "deepseek-flash"
        )
        _require(envelope["path"] in {"/chat/completions", "/v1/chat/completions"})
        _require(
            _integer(envelope["max_output_tokens"], 1, 400)
            and _integer(envelope["body_bytes"], 1, 200000)
        )
        _require(
            type(envelope["payload_sha256"]) is str
            and re.fullmatch(r"[0-9a-f]{64}", envelope["payload_sha256"]) is not None
        )
        _require(_integer(envelope["message_count"], 1, 64))
        roles = envelope["message_roles"]
        _require(type(roles) is list and len(roles) == envelope["message_count"])
        _require(
            all(type(role) is str and role in {"system", "user", "assistant"} for role in roles)
        )


def _metadata_route(value):
    if value == {}:
        return
    _require(
        set(value)
        == {
            "format",
            "astrbot_version",
            "openai_version",
            "httpx_version",
            "context_class",
            "provider_manager_class",
            "provider_class",
            "provider_id",
            "model",
            "fake_credentials_only",
            "production_configuration_read",
            "native_context_calls",
            "native_outer_error_handler_calls",
            "sdk_max_retries",
            "native_inner_max_attempts",
            "maximum_output_tokens",
            "real_model_requests",
            "real_model_responses",
            "source_sha256",
            "controlled_differences_from_original_m6",
            "inactive_subsystems",
            "closed",
        }
    )
    for key, literal in {
        "format": "nianqing-m62-native-route/1",
        "astrbot_version": "4.29.4",
        "context_class": "astrbot.core.star.context.Context",
        "provider_manager_class": "astrbot.core.provider.manager.ProviderManager",
        "provider_class": "astrbot.core.provider.sources.openai_source.ProviderOpenAIOfficial",
        "provider_id": "nianqing-deepseek-flash",
        "model": "deepseek-flash",
    }.items():
        _require(type(value[key]) is str and value[key] == literal)
    for key in ("openai_version", "httpx_version"):
        _require(
            type(value[key]) is str
            and re.fullmatch(r"[0-9][0-9A-Za-z.+-]{0,31}", value[key]) is not None
        )
    _require(
        value["fake_credentials_only"] is True and value["production_configuration_read"] is False
    )
    _require(type(value["closed"]) is bool)
    for key, minimum, maximum in (
        ("native_context_calls", 0, 1),
        ("native_outer_error_handler_calls", 0, 1),
        ("sdk_max_retries", 0, 0),
        ("native_inner_max_attempts", 1, 1),
        ("maximum_output_tokens", 400, 400),
        ("real_model_requests", 0, 0),
        ("real_model_responses", 0, 0),
    ):
        _require(_integer(value[key], minimum, maximum))
    hashes = value["source_sha256"]
    _require(
        type(hashes) is dict
        and set(hashes)
        == {
            "Context.llm_generate",
            "ProviderManager.get_provider_by_id",
            "ProviderOpenAIOfficial.text_chat",
            "ProviderOpenAIOfficial._query",
            "OpenAI.AsyncOpenAI.__init__",
            "OpenAI.AsyncAPIClient.request",
            "HTTPX.AsyncClient.send",
        }
    )
    _require(
        all(
            type(h) is str and re.fullmatch(r"[0-9a-f]{64}", h) is not None for h in hashes.values()
        )
    )
    _require(
        value["controlled_differences_from_original_m6"]
        == [
            "Native Context.llm_generate now executes; M6 already used a real Context instance but replaced its route with the observation callback.",
            "Context forwards explicit image_urls=None, audio_urls=None and tools=None to the real Provider.",
            "The isolated Provider outer error handler re-raises the first original exception instead of retrying.",
            "Only a static fake credential is configured; HTTP transport always stops before DNS or sockets.",
        ]
    )
    _require(
        value["inactive_subsystems"]
        == [
            "qq_platforms",
            "conversation_storage",
            "message_history_manager",
            "knowledge_base_manager",
            "cron_manager",
            "subagent_orchestrator",
            "provider_manager_initialize",
            "persona_manager_initialize",
        ]
    )


def _validate_case(value):
    if type(value) is not dict or set(value) != _SOURCE_FIELDS:
        raise Refused("M62_CHILD_RESULT_UNVERIFIED")
    if (
        value["format"] != "nianqing-m62-source-diagnosis/1"
        or type(value["classification"]) is not str
        or value["classification"] not in {A, B, C}
        or type(value["diagnostic_code"]) is not str
        or value["diagnostic_code"] not in _CODES
        or type(value["last_observed_stage"]) is not str
        or value["last_observed_stage"]
        not in {"retrieval", "prompt", "dispatch", "provider", "commit"}
        or type(value["observed_failure_origin"]) not in {str, type(None)}
        or value["observed_failure_origin"] not in {None, "CHAT_SERVICE_OUTER_HANDLER"}
    ):
        raise Refused("M62_CHILD_RESULT_UNVERIFIED")
    for name in (
        "expected_interception",
        "input_evidence_match",
        "identity_match",
        "unchanged_cognitive_state",
        "old_events_unchanged",
        "cleanup_verified",
        "original_root_cause_confirmed",
        "paid_continuation_enabled",
    ):
        if type(value[name]) is not bool:
            raise Refused("M62_CHILD_RESULT_UNVERIFIED")
    if (
        type(value["real_model_calls"]) is not int
        or value["real_model_calls"] != 0
        or value["original_root_cause_confirmed"]
        or value["paid_continuation_enabled"]
        or type(value["transport"]) is not dict
        or type(value["route"]) is not dict
        or type(value["component_entries"]) is not dict
        or set(value["component_entries"]) != {"context", "provider"}
        or any(type(v) is not bool for v in value["component_entries"].values())
    ):
        raise Refused("M62_CHILD_RESULT_UNVERIFIED")
    safe = _load_tool("offline_replay")._diagnostics_module()
    safe.validate_snapshot(value["diagnostics"])
    _metadata_transport(value["transport"])
    _metadata_route(value["route"])
    if value["diagnostics"]["provider_request_count"] != 0:
        raise Refused("M62_CHILD_RESULT_UNVERIFIED")
    if value["classification"] in {A, B}:
        if not all(
            value[key] is True
            for key in (
                "input_evidence_match",
                "identity_match",
                "unchanged_cognitive_state",
                "old_events_unchanged",
                "cleanup_verified",
            )
        ):
            raise Refused("M62_CHILD_RESULT_UNVERIFIED")
        transport, route = value["transport"], value["route"]
        if (
            transport.get("installed") is not True
            or transport.get("process_matches") is not True
            or transport.get("counter_overflow") is not False
            or transport.get("network_denial_count") != 0
            or transport.get("violation_codes") != []
            or transport.get("provider_request_count") != 0
            or route.get("fake_credentials_only") is not True
            or route.get("production_configuration_read") is not False
            or route.get("real_model_requests") != 0
            or route.get("real_model_responses") != 0
            or route.get("closed") is not True
            or route.get("astrbot_version") != "4.29.4"
            or type(route.get("source_sha256")) is not dict
            or len(route["source_sha256"]) != 7
            or any(
                re.fullmatch(r"[0-9a-f]{64}", h) is None for h in route["source_sha256"].values()
            )
        ):
            raise Refused("M62_CHILD_RESULT_UNVERIFIED")
        if value["classification"] == B:
            if (
                value["expected_interception"] is not True
                or transport.get("http_transport_interceptions") != 1
                or transport.get("expected_http_stops") != 1
                or route.get("native_context_calls") != 1
                or not all(value["component_entries"].values())
                or value["diagnostics"]["exception_type"] is not None
                or value["diagnostics"]["dispatch_started"] is not True
                or value["last_observed_stage"] != "provider"
                or value["observed_failure_origin"] is not None
                or transport.get("http_envelope") is None
            ):
                raise Refused("M62_CHILD_RESULT_UNVERIFIED")
        elif (
            value["expected_interception"] is not False
            or transport.get("http_transport_interceptions") != 0
            or transport.get("expected_http_stops") != 0
            or transport.get("http_envelope") is not None
            or value["diagnostics"]["exception_type"] is None
            or value["observed_failure_origin"] != "CHAT_SERVICE_OUTER_HANDLER"
            or value["last_observed_stage"] != value["diagnostics"]["failure_stage"]
        ):
            raise Refused("M62_CHILD_RESULT_UNVERIFIED")
    return value


def classify_pair(legacy, candidate):
    _validate_case(legacy)
    _validate_case(candidate)
    qualified = legacy["classification"] != C and candidate["classification"] != C
    signatures = [
        {
            k: item["route"].get(k)
            for k in ("astrbot_version", "openai_version", "httpx_version", "source_sha256")
        }
        for item in (legacy, candidate)
    ]
    same_environment = qualified and signatures[0] == signatures[1]
    category = C
    if same_environment:
        category = (
            D
            if legacy["classification"] == B and candidate["classification"] == A
            else B
            if legacy["classification"] == candidate["classification"] == B
            else A
            if legacy["classification"] == candidate["classification"] == A
            else "SOURCE_DIFFERENCE_REQUIRES_CAUSAL_REVIEW"
        )
    return {
        "classification": category,
        "same_pinned_sdk_sources": same_environment,
        "legacy": legacy["classification"],
        "candidate": candidate["classification"],
        "compatibility_difference_observed": category == D,
        "original_root_cause_confirmed": False,
        "source_fix_qualified": False,
        "paid_continuation_enabled": False,
        "real_model_calls": 0,
        "interpretation": "OBSERVATION_ONLY_NEVER_RETROSPECTIVE_PROOF_OR_PAID_QUALIFICATION",
    }


def _child(parent, output, attempt, *, observation=None):
    observation = {} if observation is None else observation
    observation["stage"] = "BOOTSTRAP"
    output.mkdir(mode=0o700, exist_ok=False)
    host = output / "host"
    host.mkdir(mode=0o700)
    os.environ["ASTRBOT_ROOT"] = str(host)
    os.environ["ASTRBOT_DISABLE_METRICS"] = "1"
    logging.disable(10000)
    # Native event-loop internal pipes must exist before denying new sockets.
    loop = asyncio.new_event_loop()
    observation["stage"] = "NETWORK_BARRIER_INSTALL"
    barrier = _load_tool("network_barrier").NetworkBarrier(synthetic_only=True).install()

    async def execute():
        observation["stage"] = "NATIVE_SDK_ROUTE"
        native = _load_tool("native_route")
        route = await native.create_route(host, barrier)
        observation["stage"] = "PARENT_VALIDATION"
        snapshot = _load_tool("parent_snapshot")
        evidence = snapshot.inspect_parent(parent)
        harness = importlib.import_module("experiments.memory_m6.harness")
        plugin_class = harness._plugin_class()
        storage_class = sys.modules[plugin_class.__module__].Storage
        data = output / "state"
        data.mkdir(mode=0o700)
        observation["stage"] = "SQLITE_BACKUP"
        clone = snapshot.clone_parent(
            evidence, data / "nianqing.sqlite3", storage_factory=storage_class.for_synthetic_test
        )
        _write(output / "snapshot-verification.json", clone.report)
        try:
            observation["stage"] = "PLUGIN_CHAIN"
            result = await _load_tool("real_chain").diagnose_clone(
                store=clone.store,
                previous_turns=list(evidence.completed_turns),
                expected_input=evidence.failed_turn["input"],
                expected_identity=evidence.failed_turn["identity"],
                output_dir=output / "diagnostic",
                attempt_id=attempt,
                route=route,
                barrier=barrier,
            )
        finally:
            await route.close()
        observation["stage"] = "PARENT_RECHECK"
        if snapshot.inspect_parent(parent).anchor_sha256 != evidence.anchor_sha256:
            raise Refused("M62_PARENT_CHANGED")
        return result

    with (
        open(os.devnull, "w", encoding="utf-8") as sink,
        contextlib.redirect_stdout(sink),
        contextlib.redirect_stderr(sink),
        barrier.client_construction(),
    ):
        result = asyncio.run(execute(), loop_factory=lambda: loop)
    return result


def _child_entry(argv):
    output = Path(argv[1])
    observation = {"stage": "BOOTSTRAP"}
    try:
        result = _child(Path(argv[0]), output, argv[2], observation=observation)
    except BaseException as error:
        result = _empty_case()
        if output.is_dir() and not (output / "setup-unverified.json").exists():
            try:
                _write(output / "setup-unverified.json", result)
                kind = _load_tool("offline_replay")._diagnostics_module().safe_exception_type(error)
                _write(
                    output / "setup-safe-diagnostic.json",
                    {
                        "format": "nianqing-m62-setup-observation/1",
                        "exception_type": kind,
                        "setup_stage": observation["stage"],
                        "is_original_plugin_failure": False,
                    },
                )
            except BaseException:
                pass
    print(json.dumps(result, sort_keys=True))


def _run_child(source, parent, output, attempt):
    environment = {
        key: os.environ[key]
        for key in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LD_LIBRARY_PATH")
        if key in os.environ
    }
    environment.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    bootstrap = (
        "import importlib.util,sys;sys.path.insert(0,sys.argv[1]);"
        "s=importlib.util.spec_from_file_location('_m62_child',sys.argv[2]);"
        "m=importlib.util.module_from_spec(s);s.loader.exec_module(m);m._child_entry(sys.argv[3:])"
    )
    try:
        run = subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                bootstrap,
                str(source),
                str(Path(__file__).resolve()),
                str(parent),
                str(output),
                attempt,
            ],
            cwd=source,
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=180,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise Refused("M62_CHILD_TIMEOUT_NO_RETRY") from None
    if run.returncode != 0:
        raise Refused("M62_CHILD_EXIT_UNVERIFIED")
    try:
        if len(run.stdout) > 32768:
            raise ValueError
        return _validate_case(json.loads(run.stdout))
    except (ValueError, TypeError, KeyError):
        raise Refused("M62_CHILD_RESULT_UNVERIFIED") from None


def diagnose(parent_run, output):
    runtime = _runtime()
    if not runtime["qualified_software_runtime"]:
        raise Refused("M62_RUNTIME_NOT_QUALIFIED")
    helper = _load_tool("continuation")
    snapshot = _load_tool("parent_snapshot")
    parent = helper._unlinked(parent_run)
    evidence = snapshot.inspect_parent(parent)
    output = helper._fresh_output(output, parent)
    _write(output / "runtime.json", runtime)
    campaign = "m62-zero-network-" + uuid4().hex
    control = output / "control"
    control.mkdir(mode=0o700)
    _write(
        control / "diagnostic.started.json",
        {
            "format": "nianqing-m62-started/1",
            "campaign_id": campaign,
            "parent_campaign_id": evidence.campaign_id,
            "parent_anchor_sha256": evidence.anchor_sha256,
            "maximum_real_requests": 0,
            "paid_continuation_enabled": False,
        },
    )
    try:
        _write(output / "parent-verification.json", evidence.verification)
        sources = output / "verified-business-source"
        sources.mkdir(mode=0o700)
        source_receipt = {
            kind: _copy_business_source(kind, sources / kind) for kind in ("legacy", "candidate")
        }
        _write(output / "source-verification.json", source_receipt)
        results = {
            kind: _run_child(sources / kind, parent, output / kind, campaign + "-" + kind)
            for kind in ("legacy", "candidate")
        }
        if snapshot.inspect_parent(parent).anchor_sha256 != evidence.anchor_sha256:
            raise Refused("M62_PARENT_CHANGED")
        pair = classify_pair(results["legacy"], results["candidate"])
        reconstruction_gaps = []
        if not evidence.verified:
            reconstruction_gaps.append("PARENT_NOT_VERIFIED")
        if evidence.gaps:
            reconstruction_gaps.append("PARENT_EVIDENCE_GAPS")
        if runtime["system"] != "Windows":
            reconstruction_gaps.append("RUNTIME_NOT_ORIGINAL_WINDOWS")
        if runtime["python"] != "3.12.10":
            reconstruction_gaps.append("PYTHON_RUNTIME_DIFFERENT_FROM_PARENT")
        if runtime["sqlite"] != "3.49.1":
            reconstruction_gaps.append("SQLITE_RUNTIME_DIFFERENT_FROM_PARENT")
        classification = pair["classification"] if not reconstruction_gaps else C
        summary = {
            "format": "nianqing-m62-zero-network-investigation/1",
            "status": "ZERO_NETWORK_DIAGNOSTIC_RECORDED_NOT_QUALIFIED",
            "campaign_id": campaign,
            "parent_campaign_id": evidence.campaign_id,
            "parent_anchor_sha256": evidence.anchor_sha256,
            "parent_unchanged": True,
            "parent_verified": evidence.verified,
            "parent_gaps": list(evidence.gaps),
            "classification": classification,
            "reconstruction_gaps": reconstruction_gaps,
            "acceptance_scope": "DSH_SYNTHETIC_REAL_PARENT_DIAGNOSTIC"
            if not reconstruction_gaps and pair["classification"] != C
            else "SOFTWARE_TEST_ONLY",
            "runtime": runtime,
            "pair": pair,
            "results": results,
            "remaining_authorized_requests": 28,
            "real_model_calls": 0,
            "original_root_cause_confirmed": False,
            "source_fix_qualified": False,
            "paid_continuation_enabled": False,
            "next_action": "RETURN_PRIVATE_EVIDENCE_AND_STOP_NO_MODEL_REQUESTS",
        }
        _write(output / "summary.json", summary)
        _write(
            control / "diagnostic.finished.json",
            {
                "status": summary["status"],
                "real_model_calls": 0,
                "paid_continuation_enabled": False,
                "classification": classification,
            },
        )
        return {
            "status": summary["status"],
            "classification": classification,
            "parent_unchanged": True,
            "parent_verified": evidence.verified,
            "real_model_calls": 0,
            "paid_continuation_enabled": False,
        }
    except BaseException:
        _write(
            control / "diagnostic.finished.json",
            {
                "status": "DIAGNOSTIC_FAILED_NO_RETRY",
                "real_model_calls": 0,
                "paid_continuation_enabled": False,
            },
        )
        raise


def main(argv=None):
    parser = Parser(prog="python -m experiments.memory_m6.transport_diagnosis", allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True, parser_class=Parser)
    sub.add_parser("plan", allow_abbrev=False)
    diag = sub.add_parser("diagnose", allow_abbrev=False)
    diag.add_argument("--parent-run", type=Path, required=True)
    diag.add_argument("--output", type=Path, required=True)
    sub.add_parser("run", allow_abbrev=False)
    try:
        args = parser.parse_args(argv)
        if args.command == "run":
            raise Refused("M62_REAL_REQUESTS_NOT_AUTHORIZED")
        value = contract() if args.command == "plan" else diagnose(args.parent_run, args.output)
        print(json.dumps(value, ensure_ascii=False, sort_keys=True))
        return 0
    except Refused as error:
        reason = error.code
    except BaseException:
        reason = "M62_DIAGNOSTIC_EVIDENCE_UNVERIFIED"
    print(
        json.dumps(
            {
                "status": "REFUSED",
                "reason": reason,
                "real_model_calls": 0,
                "paid_continuation_enabled": False,
            }
        )
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
