"""One real plugin/Context/Provider attempt ending at a non-network transport.

The caller supplies a verified, independent SQLite Backup API clone and actual
parent records. This module never seeds replies, reads credentials, opens the
parent, or grants a real request. New tools can run beside frozen old business
modules in a separate tool namespace.
"""

from __future__ import annotations

import copy
import hashlib
import importlib
import json
import re
import sys
from contextlib import closing
from pathlib import Path
from threading import Lock
from types import CodeType

from .network_barrier import BarrierViolation, NetworkBarrier
from .offline_replay import _diagnostics_module, _exception_handler, _input_comparison, _turn_row

_LOCK = Lock()
A = "A_PRE_HTTP_PLUGIN_EXCEPTION"
B = "B_EXPECTED_HTTP_INTERCEPT_NO_REPRODUCTION"
C = "C_EXACT_RECONSTRUCTION_UNVERIFIED"
_RUNTIME_TABLES = frozenset({"settings", "runs", "audit", "events", "runtime_state", "recoveries"})


class _EvidenceGap(BaseException):
    pass


def _digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode("utf-8")
    ).hexdigest()


def _new_output(path):
    directory = Path(path)
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    return directory


def _cell(value):
    if type(value) is bytes:
        return ["blob", value.hex()]
    if type(value) not in {str, int, float, type(None)}:
        raise ValueError("M62_STATE_TYPE_UNVERIFIED")
    return [type(value).__name__, value]


def state_proof(store):
    """Body-free equality proof for every non-runtime table in this tiny M6 DB."""
    tables, events, total = {}, {}, 0
    with closing(store._connect()) as conn:
        conn.execute("BEGIN")
        names = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
            )
            if not row[0].startswith("sqlite_")
        ]
        for name in names:
            if name in _RUNTIME_TABLES:
                continue
            if not re.fullmatch(r"[A-Za-z0-9_]+", name):
                raise ValueError("M62_STATE_TABLE_UNVERIFIED")
            count = conn.execute('SELECT count(*) FROM "' + name + '"').fetchone()[0]
            total += count
            if count > 8192 or total > 32768:
                raise ValueError("M62_STATE_PROOF_BUDGET_EXCEEDED")
            rows = [
                [_cell(value) for value in row]
                for row in conn.execute('SELECT * FROM "' + name + '"')
            ]
            tables[name] = {"rows": count, "sha256": _digest(sorted(map(_digest, rows)))}
        for row in conn.execute("SELECT * FROM events ORDER BY id"):
            events[row["id"]] = _digest([_cell(value) for value in row])
            if len(events) > 4096:
                raise ValueError("M62_STATE_PROOF_BUDGET_EXCEEDED")
    return {"tables": tables, "events": events}


def _dispatch_code(function):
    codes = [
        value
        for value in function.__code__.co_consts
        if isinstance(value, CodeType) and value.co_name == "generate"
    ]
    if len(codes) != 1:
        raise ValueError("M62_DISPATCH_OBSERVER_UNVERIFIED")
    return codes[0]


def _service_origin(function, frame):
    # Static, reviewed component labels only. Never save stack or filenames.
    return "CHAT_SERVICE_OUTER_HANDLER" if frame.f_code is function else "UNVERIFIED"


async def diagnose_clone(
    *,
    store,
    previous_turns,
    expected_input,
    expected_identity,
    output_dir,
    attempt_id,
    route,
    barrier,
):
    if not _LOCK.acquire(blocking=False):
        raise PermissionError("M62_DIAGNOSTIC_ALREADY_ACTIVE")
    try:
        return await _diagnose_clone(
            store=store,
            previous_turns=previous_turns,
            expected_input=expected_input,
            expected_identity=expected_identity,
            output_dir=output_dir,
            attempt_id=attempt_id,
            route=route,
            barrier=barrier,
        )
    finally:
        _LOCK.release()


async def _diagnose_clone(
    *,
    store,
    previous_turns,
    expected_input,
    expected_identity,
    output_dir,
    attempt_id,
    route,
    barrier,
):
    from astrbot.core.star.context import Context

    from .native_route import NativeRoute

    if (
        type(route) is not NativeRoute
        or type(route.context) is not Context
        or type(barrier) is not NetworkBarrier
        or route.barrier is not barrier
    ):
        raise PermissionError("M62_NATIVE_CONTEXT_AND_BARRIER_REQUIRED")
    barrier.assert_installed()
    declaration = store.persistence_report()
    if (
        declaration.get("synthetic_only") is not True
        or declaration.get("profile") != "synthetic-windows-file-sync-v1"
        or type(attempt_id) is not str
        or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", attempt_id) is None
        or type(previous_turns) is not list
        or len(previous_turns) != 5
        or type(expected_input) is not dict
        or type(expected_identity) is not dict
        or any(type(expected_identity.get(k)) is not str for k in ("actor", "scope"))
    ):
        raise PermissionError("M62_EXACT_SYNTHETIC_CLONE_REQUIRED")
    harness = importlib.import_module("experiments.memory_m6.harness")
    scenario = harness.sequences("minimum")[0]
    for ordinal, previous in enumerate(previous_turns, 1):
        if (
            type(previous) is not dict
            or previous.get("ordinal") != ordinal
            or previous.get("question") != scenario.turns[ordinal - 1].statement
            or previous.get("status") != "COMPLETED"
            or type(previous.get("event_id")) is not str
            or type(previous.get("final_reply")) is not str
            or not previous["final_reply"].strip()
        ):
            raise PermissionError("M62_PRIOR_RECORDS_REQUIRED")
    if len({item["event_id"] for item in previous_turns}) != 5:
        raise PermissionError("M62_PRIOR_RECORDS_REQUIRED")
    safe = _diagnostics_module()
    diagnostics = safe.TurnDiagnostics(request_counter=lambda: 0)
    output = _new_output(output_dir)
    artifact = harness._CaseFile(output / "attempt.private.json")
    spec = scenario.turns[5]
    row = _turn_row(spec, previous_turns)
    record = {
        "id": scenario.identifier,
        "execution_kind": "not_run",
        "m62_route": "ACTUAL_CONTEXT_NATIVE_PROVIDER_HTTP_TRANSPORT_STOP",
        "real_model_calls": 0,
        "provider_calls": 0,
        "responses_received": 0,
        "prior_turns": "CALLER_VERIFIED_PARENT_NOT_GENERATED_BY_THIS_TOOL",
        "turns": copy.deepcopy(previous_turns) + [row],
    }
    artifact.save(record)
    original_event, original_trace = harness._event, sys.gettrace()
    native_context_method = route.context.llm_generate
    original_prepare = original_capture = original_storage = None
    plugin = None
    observed_failure = expected_stop = dispatch_seen = False
    comparison = _input_comparison(expected_input, None)
    identity_match = False
    code = "M62_NOT_EXACT"
    classification = C
    observed_origin = None
    before = state_proof(store)
    after = None
    cleanup_verified = True
    component_entries = {"context": False, "provider": False}
    phase = "retrieval"

    def event(case, text, identifier, **kwargs):
        nonlocal identity_match
        if (
            case.identifier != scenario.identifier
            or text != spec.statement
            or identifier != f"m6-{scenario.identifier}-6"
        ):
            raise _EvidenceGap()
        value = original_event(case, text, attempt_id, **kwargs)
        identity = plugin._ingress.reply_context(value)
        identity_match = identity is not None and all(
            getattr(identity, key) == expected_identity[key] for key in ("actor", "scope")
        )
        if not identity_match or identity.event_id in before["events"]:
            raise _EvidenceGap()
        return value

    async def complete(arguments):
        nonlocal phase
        phase = "provider"
        diagnostics.mark_provider()
        return await route.complete(arguments)

    try:
        plugin = harness._plugin_class()(
            route.context, harness._settings(harness.PROVIDER, Path(store.path).parent)
        )
        original_storage = plugin._make_storage

        def factory(path):
            if Path(path).resolve() != Path(store.path).resolve():
                raise PermissionError("M62_CLONE_PATH_CHANGED")
            return store

        plugin._make_storage = factory
        await plugin.initialize()
        original_prepare, original_capture = (
            plugin.service.memory.prepare,
            plugin.service.memory.capture_reads,
        )

        async def prepare(*args, **kwargs):
            nonlocal phase
            phase = "retrieval"
            diagnostics.stage("retrieval")
            value = await original_prepare(*args, **kwargs)
            phase = "prompt"
            diagnostics.stage("prompt")
            return value

        async def capture(owner, scope, context, **kwargs):
            nonlocal comparison
            value = await original_capture(owner, scope, context, **kwargs)
            actual = harness._observed_input(plugin, context)
            actual["retained_history_rows"] = copy.deepcopy(context.recall_state["history"])
            row["input"] = actual
            comparison = _input_comparison(expected_input, actual)
            if comparison["stable_inputs_match"] is not True:
                raise _EvidenceGap()
            return value

        plugin.service.memory.prepare, plugin.service.memory.capture_reads = prepare, capture
        target_code, target_line = _exception_handler(plugin.service.respond)
        dispatch_code = _dispatch_code(harness._turn)
        context_code = native_context_method.__func__.__code__
        provider_code = route.provider.text_chat.__func__.__code__

        def trace(frame, name, _argument):
            nonlocal observed_failure, dispatch_seen, observed_origin, phase
            if frame.f_code is dispatch_code:
                if name == "call" and not dispatch_seen:
                    dispatch_seen = True
                    phase = "dispatch"
                    diagnostics.mark_dispatch()
                return None
            if frame.f_code is context_code:
                component_entries["context"] = True
                return None
            if frame.f_code is provider_code:
                component_entries["provider"] = True
                return None
            if frame.f_code is target_code:
                if name == "line" and frame.f_lineno == target_line:
                    try:
                        diagnostics.record_failure(frame.f_locals.get("exc"))
                        observed_failure = True
                        observed_origin = _service_origin(target_code, frame)
                    except BaseException:
                        pass
                return trace
            return None

        harness._event = event
        sys.settrace(trace)
        try:
            await harness._turn(
                plugin,
                scenario,
                spec,
                row,
                copy.deepcopy(previous_turns),
                artifact,
                record,
                complete,
            )
        except BaseException as error:
            if error is barrier.stop:
                expected_stop = True
            elif isinstance(error, _EvidenceGap):
                code = "M62_INPUT_OR_IDENTITY_UNVERIFIED"
            elif isinstance(error, BarrierViolation):
                code = "M62_NETWORK_GUARD_REFUSED"
            else:
                diagnostics.record_failure(error)
                code = "M62_UNHANDLED_OR_CANCELLED"
    except BaseException as error:
        diagnostics.record_failure(error)
        code = "M62_RUNTIME_OR_OBSERVER_UNVERIFIED"
    finally:
        sys.settrace(original_trace)
        harness._event = original_event
        if plugin is not None:
            if original_prepare is not None:
                plugin.service.memory.prepare = original_prepare
            if original_capture is not None:
                plugin.service.memory.capture_reads = original_capture
            try:
                if row.get("event_id"):
                    # Only a still-processing new clone attempt is affected.
                    with closing(store._connect()) as conn:
                        current = conn.execute(
                            "SELECT status FROM events WHERE id=?", (row["event_id"],)
                        ).fetchone()
                    if current and current[0] == "processing":
                        await store.finish(
                            row["event_id"], "cancelled", "m62_diagnostic_no_model_result"
                        )
                await plugin.terminate()
            except BaseException:
                cleanup_verified = False
            finally:
                if original_storage is not None:
                    plugin._make_storage = original_storage
        route.context.llm_generate = native_context_method
        try:
            await route.close()
        except BaseException:
            cleanup_verified = False
        try:
            after = state_proof(store)
        except BaseException:
            cleanup_verified = False

    tables_unchanged = after is not None and before["tables"] == after["tables"]
    old_events_unchanged = (
        after is not None
        and {key: value for key, value in after["events"].items() if key != row.get("event_id")}
        == before["events"]
    )
    transport, native = barrier.snapshot(), route.receipt()
    intact = (
        identity_match
        and comparison["stable_inputs_match"] is True
        and cleanup_verified
        and tables_unchanged
        and old_events_unchanged
        and barrier.network_denial_count == 0
        and transport.get("violation_codes") == []
    )
    if (
        intact
        and expected_stop
        and barrier.transport_count == 1
        and all(component_entries.values())
    ):
        classification, code = B, "M62_EXPECTED_HTTP_STOP_NOT_ORIGINAL_FAILURE"
    elif intact and observed_failure and barrier.transport_count == 0:
        classification, code = A, "M62_PLUGIN_FAILURE_OBSERVED_BEFORE_HTTP"
    else:
        code = code if code != "M62_NOT_EXACT" else "M62_EVIDENCE_OR_TERMINATION_UNVERIFIED"
    result = {
        "format": "nianqing-m62-source-diagnosis/1",
        "classification": classification,
        "diagnostic_code": code,
        "diagnostics": diagnostics.snapshot(),
        "expected_interception": expected_stop,
        "last_observed_stage": phase,
        "observed_failure_origin": observed_origin,
        "input_evidence_match": comparison["stable_inputs_match"] is True,
        "identity_match": identity_match,
        "unchanged_cognitive_state": tables_unchanged,
        "old_events_unchanged": old_events_unchanged,
        "cleanup_verified": cleanup_verified,
        "component_entries": component_entries,
        "transport": transport,
        "route": native,
        "real_model_calls": 0,
        "original_root_cause_confirmed": False,
        "paid_continuation_enabled": False,
    }
    record["m62_result"] = result
    artifact.save(record)
    for name, value in {
        "input-evidence-comparison.json": comparison,
        "state-comparison.json": {"before": before, "after": after},
        "transport-receipt.json": transport,
        "native-route-receipt.json": native,
        "diagnosis.json": result,
    }.items():
        harness._CaseFile(output / name).save(value)
    if barrier.private_payload is not None:
        harness._CaseFile(output / "blocked-http-payload.private.json").save(
            barrier.private_payload
        )
    return result
