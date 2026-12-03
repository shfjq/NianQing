"""Replay an already validated M6 clone without a model or parent mutation.

Application imports are deliberately delayed: the caller can place a verified
older source tree first on sys.path while executing this newer observer by path.
This module neither guesses missing parent evidence nor authorizes continuation.
"""

from __future__ import annotations

import ast
import asyncio
import copy
import importlib
import importlib.util
import inspect
import re
import sys
from pathlib import Path
from threading import Lock

_REPLAY_LOCK = Lock()


def _diagnostics_module():
    """Use this tool's reviewed labels, without changing the selected source."""
    path = Path(__file__).resolve().parents[2] / "nianqing" / "chat_diagnostics.py"
    name = "_nianqing_m61_replay_safe_diagnostics"
    module = sys.modules.get(name)
    if module is None:
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            raise ValueError("M61_DIAGNOSTIC_OBSERVER_UNAVAILABLE")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop(name, None)
            raise
    return module


def _exception_handler(function):
    """Locate only respond's known outer catch, never harvest stack frames."""
    code = function.__func__.__code__
    path = Path(inspect.getsourcefile(function)).resolve()
    tree = ast.parse(path.read_text(encoding="utf-8"))
    classes = [
        node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "ChatService"
    ]
    functions = [
        node
        for cls in classes
        for node in cls.body
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "respond"
    ]
    handlers = [
        node
        for function in functions
        for node in ast.walk(function)
        if isinstance(node, ast.ExceptHandler)
        and isinstance(node.type, ast.Name)
        and node.type.id == "Exception"
        and node.name == "exc"
    ]
    if (
        len(handlers) != 1
        or not handlers[0].body
        or code.co_name != "respond"
        or Path(code.co_filename).resolve() != path
    ):
        raise ValueError("M61_DIAGNOSTIC_OBSERVER_UNAVAILABLE")
    line = handlers[0].body[0].lineno
    if line not in {number for _, _, number in code.co_lines()}:
        raise ValueError("M61_DIAGNOSTIC_OBSERVER_UNAVAILABLE")
    return code, line


class _DispatchContext:
    """Observe assignments made by _turn, including its late callback install."""

    def __init__(self, inner, diagnostics):
        object.__setattr__(self, "_inner", inner)
        object.__setattr__(self, "_diagnostics", diagnostics)
        object.__setattr__(self, "_original_generate", inner.llm_generate)
        object.__setattr__(self, "_assigned", False)

    def __getattr__(self, name):
        if name == "llm_generate" and not self._assigned:

            async def refused(**_kwargs):
                raise PermissionError("M61_OFFLINE_DISPATCH_NOT_INSTALLED")

            return refused
        return getattr(self._inner, name)

    def __setattr__(self, name, value):
        if name == "llm_generate":
            if not callable(value):
                raise ValueError("M61_OFFLINE_DISPATCH_INVALID")

            async def observed(**kwargs):
                self._diagnostics.mark_dispatch()
                return await value(**kwargs)

            setattr(self._inner, name, observed)
            object.__setattr__(self, "_assigned", True)
        else:
            setattr(self._inner, name, value)

    def restore(self):
        self._inner.llm_generate = self._original_generate


def _input_comparison(expected, actual):
    """Compare stable pre-dispatch evidence without copying any private text."""
    if expected is None:
        return {
            "status": "NOT_REQUESTED",
            "stable_inputs_match": None,
            "original_dispatch_arguments": "UNKNOWN_NOT_RECORDED",
            "gaps": [],
            "checks": {},
            "counts": {},
        }
    checks, gaps, counts = {}, [], {}
    expected = expected if type(expected) is dict else {}
    actual = actual if type(actual) is dict else {}

    def check(name, left, right, complete):
        if not complete:
            checks[name] = "MISSING_OR_INVALID"
            gaps.append(name.upper() + "_UNAVAILABLE")
        elif left != right:
            checks[name] = "DIFFERENT"
            gaps.append(name.upper() + "_DIFFERENT")
        else:
            checks[name] = "MATCHED"

    def history(value):
        if type(value) is not list:
            return None
        result = []
        for row in value:
            if (
                type(row) is not dict
                or type(row.get("role")) is not str
                or row["role"] not in {"user", "assistant"}
                or type(row.get("content")) is not str
            ):
                return None
            result.append((row["role"], row["content"]))
        return result

    left, right = history(expected.get("history")), history(actual.get("history"))
    counts["original_history_messages"] = len(left) if left is not None else None
    counts["replay_history_messages"] = len(right) if right is not None else None
    check("history", left, right, left is not None and right is not None)

    def retained(value):
        if type(value) is not list:
            return None
        result = []
        for item in value:
            row = item.get("row") if type(item) is dict else None
            if type(row) is not dict or any(
                type(row.get(key)) is not str for key in ("event_id", "prompt", "response")
            ):
                return None
            if "id" in row and type(row["id"]) not in {str, int}:
                return None
            result.append(row)
        if len({row["event_id"] for row in result}) != len(result):
            return None
        return result

    left, right = (
        retained(expected.get("retained_history_rows")),
        retained(actual.get("retained_history_rows")),
    )
    complete = left is not None and right is not None
    left_base = (
        [tuple(row[key] for key in ("event_id", "prompt", "response")) for row in left]
        if complete
        else None
    )
    right_base = (
        [tuple(row[key] for key in ("event_id", "prompt", "response")) for row in right]
        if complete
        else None
    )
    ids_match = (
        complete
        and len(left) == len(right)
        and all(
            "id" not in a or "id" not in b or a["id"] == b["id"]
            for a, b in zip(left, right, strict=True)
        )
    )
    check("retained_history", left_base, right_base, complete)
    if complete and not ids_match:
        checks["retained_history"] = "DIFFERENT"
        if "RETAINED_HISTORY_DIFFERENT" not in gaps:
            gaps.append("RETAINED_HISTORY_DIFFERENT")
    counts["original_retained_pairs"] = len(left) if left is not None else None
    counts["replay_retained_pairs"] = len(right) if right is not None else None

    def memory_reads(value):
        rows = value.get("memories") if type(value) is dict else None
        if type(rows) not in {list, tuple}:
            return None
        result = set()
        for row in rows:
            if (
                type(row) not in {list, tuple}
                or len(row) < 3
                or any(type(item) is not str or not item for item in row[:3])
            ):
                return None
            result.add(tuple(row[:3]))
        return result

    left, right = (
        memory_reads(expected.get("read_receipt")),
        memory_reads(actual.get("read_receipt")),
    )
    check("memory_versions", left, right, left is not None and right is not None)
    counts["original_exact_sources"] = len(left) if left is not None else None
    counts["replay_exact_sources"] = len(right) if right is not None else None
    left, right = expected.get("memory_prompt"), actual.get("memory_prompt")
    check("memory_prompt", left, right, type(left) is str and type(right) is str)
    left, right = expected.get("auxiliary_prompts"), actual.get("auxiliary_prompts")
    complete = (
        type(left) is dict
        and type(right) is dict
        and all(
            type(value.get(key)) is str
            for value in (left, right)
            for key in ("persona_prompt", "social_prompt", "activity_prompt")
        )
    )
    check(
        "auxiliary_prompts",
        tuple(left[key] for key in ("persona_prompt", "social_prompt", "activity_prompt"))
        if complete
        else None,
        tuple(right[key] for key in ("persona_prompt", "social_prompt", "activity_prompt"))
        if complete
        else None,
        complete,
    )
    return {
        "status": "MATCHED_STABLE_PRE_DISPATCH_INPUT" if not gaps else "DIFFERENT_OR_INCOMPLETE",
        "stable_inputs_match": not gaps,
        "original_dispatch_arguments": "RECORDED_NOT_RECONSTRUCTED"
        if type(expected.get("actual_llm_kwargs")) is dict
        else "UNKNOWN_NOT_RECORDED",
        "gaps": gaps,
        "checks": checks,
        "counts": counts,
    }


def _turn_row(spec, previous_turns):
    return {
        "ordinal": 6,
        "question": spec.statement,
        "purpose": spec.purpose,
        "expected_behavior": list(spec.expected_behavior),
        "failure_criteria": list(spec.failure_criteria),
        "status": "NOT_EXECUTED_AWAITING_PRIOR_REAL_REPLY",
        "response_origin": "not_run",
        "event_id": None,
        "input": None,
        "calls": [],
        "raw_reply": None,
        "final_reply": None,
        "event_status": None,
        "post_state": None,
        "failure": None,
        "review": copy.deepcopy(previous_turns[0].get("review", {})),
    }


def _format_probes(plugin, captured, question, harness, classifier):
    if captured is None:
        return {"status": "NO_CAPTURED_CONTEXT", "formal_history_admission": False}
    helper = getattr(plugin, "_chat_arguments", None)
    if not callable(helper):
        return {
            "status": "UNAVAILABLE_IN_SELECTED_SOURCE",
            "formal_history_admission": False,
            "source_formula_not_copied": True,
        }
    rows = []
    for window in range(1, 7):
        context = copy.copy(captured)
        context.history = copy.deepcopy(captured.history[-window:])
        entry = {
            "requested_messages": window,
            "actual_messages": len(context.history),
            "formal_history_admission": False,
            "purpose": "FORMAT_ONLY_NOT_A_D2_ADMISSION_OR_RETRIEVAL_TEST",
            "status": "NOT_TESTED",
            "exception_type": None,
        }
        try:
            arguments = helper(context, question, harness.PROVIDER)
            entry["actual_llm_kwargs"] = harness._json_value(arguments)
            entry["status"] = "FORMAT_VALID_NOT_SUBMITTED"
        except Exception as exc:
            entry["status"] = "FORMAT_REJECTED_NOT_SUBMITTED"
            entry["exception_type"] = classifier(exc)
        rows.append(entry)
    return {
        "status": "FORMAT_ONLY_NOT_SUBMITTED",
        "formal_history_admission": False,
        "windows": rows,
    }


async def replay_clone(*, store, previous_turns, output_dir, attempt_id, expected_input=None):
    """Observe source-selected turn six in a caller-validated fresh clone only.

    The caller must have verified and cloned the parent with SQLite Backup API,
    copied its checked independent journal, and installed its zero-network audit
    guard. This function never opens the parent and never supplies a completion.
    Its output directory is private evidence, not a public delivery artifact.
    """
    if not _REPLAY_LOCK.acquire(blocking=False):
        raise PermissionError("M61_REPLAY_ALREADY_ACTIVE")
    try:
        return await _replay_clone(
            store=store,
            previous_turns=previous_turns,
            output_dir=output_dir,
            attempt_id=attempt_id,
            expected_input=expected_input,
        )
    finally:
        _REPLAY_LOCK.release()


async def _replay_clone(*, store, previous_turns, output_dir, attempt_id, expected_input):
    if (
        type(attempt_id) is not str
        or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", attempt_id) is None
        or type(previous_turns) is not list
        or len(previous_turns) != 5
    ):
        raise ValueError("M61_REPLAY_INPUT_INVALID")
    try:
        declaration = store.persistence_report()
    except Exception:
        raise PermissionError("M61_REPLAY_SCOPE_NOT_ISOLATED") from None
    if (
        type(declaration) is not dict
        or declaration.get("synthetic_only") is not True
        or type(declaration.get("profile")) is not str
        or declaration["profile"] != "synthetic-windows-file-sync-v1"
    ):
        raise PermissionError("M61_REPLAY_SCOPE_NOT_ISOLATED")
    # This is only an accidental strict-store misuse guard. A synthetic profile
    # alone does not prove a clone: the parent/CLI must establish that boundary.
    harness = importlib.import_module("experiments.memory_m6.harness")
    scenario = harness.sequences("minimum")[0]
    for ordinal, row in enumerate(previous_turns, 1):
        if (
            type(row) is not dict
            or row.get("ordinal") != ordinal
            or row.get("question") != scenario.turns[ordinal - 1].statement
            or row.get("status") != "COMPLETED"
            or type(row.get("event_id")) is not str
            or not row["event_id"]
            or type(row.get("final_reply")) is not str
            or not row["final_reply"].strip()
        ):
            raise ValueError("M61_REPLAY_INPUT_INVALID")
    if len({row["event_id"] for row in previous_turns}) != 5:
        raise ValueError("M61_REPLAY_INPUT_INVALID")
    safe = _diagnostics_module()
    diagnostics = safe.TurnDiagnostics(request_counter=lambda: 0)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, mode=0o700, exist_ok=False)
    artifact = harness._CaseFile(output_dir / "replay-turn.json")
    metadata_artifact = harness._CaseFile(output_dir / "offline-replay-metadata.json")
    spec = scenario.turns[5]
    row = _turn_row(spec, previous_turns)
    record = {
        "id": scenario.identifier,
        "execution_kind": "not_run",
        "real_model_calls": 0,
        "provider_calls": 0,
        "responses_received": 0,
        "prior_turns": "CALLER_VALIDATED_PARENT_EVIDENCE_NOT_GENERATED_BY_THIS_REPLAY",
        "turns": copy.deepcopy(previous_turns) + [row],
    }
    artifact.save(record)
    plugin, proxy = None, None
    original_trace = sys.gettrace()
    original_event = harness._event
    original_prepare = original_capture = original_storage_factory = None
    captured = None
    observed_failure = False
    prepared = False
    result = None

    def event(case, text, identifier, **kwargs):
        if (
            case.identifier != scenario.identifier
            or text != spec.statement
            or identifier != f"m6-{scenario.identifier}-6"
        ):
            raise ValueError("M61_REPLAY_EVENT_MISMATCH")
        return original_event(case, text, attempt_id, **kwargs)

    try:
        proxy = _DispatchContext(harness._context(), diagnostics)
        plugin = harness._plugin_class()(
            proxy, harness._settings(harness.PROVIDER, Path(store.path).parent)
        )
        original_storage_factory = plugin._make_storage

        def storage_factory(path):
            if Path(path).resolve() != Path(store.path).resolve():
                raise PermissionError("M61_REPLAY_STORAGE_MISMATCH")
            return store

        plugin._make_storage = storage_factory
        await plugin.initialize()
        original_prepare = plugin.service.memory.prepare
        original_capture = plugin.service.memory.capture_reads

        async def prepare(*args, **kwargs):
            diagnostics.stage("retrieval")
            value = await original_prepare(*args, **kwargs)
            diagnostics.stage("prompt")
            return value

        async def capture(owner, scope, context, **kwargs):
            nonlocal captured
            value = await original_capture(owner, scope, context, **kwargs)
            captured = context
            return value

        plugin.service.memory.prepare = prepare
        plugin.service.memory.capture_reads = capture
        target_code, target_line = _exception_handler(plugin.service.respond)

        def trace(frame, event_name, _argument):
            nonlocal observed_failure
            if frame.f_code is not target_code:
                return None
            if event_name == "line" and frame.f_lineno == target_line:
                try:
                    exception = frame.f_locals.get("exc")
                    diagnostics.record_failure(exception)
                    observed_failure = True
                except BaseException:
                    # Observation failure cannot alter the business exception.
                    pass
            return trace

        harness._event = event
        sys.settrace(trace)
        await harness._turn(
            plugin, scenario, spec, row, copy.deepcopy(previous_turns), artifact, record, None
        )
        prepared = (
            row["status"] == "PREPARED_NOT_SUBMITTED"
            and len(row["calls"]) == 1
            and row["calls"][0]["submission_status"] == "NOT_SUBMITTED"
            and row["raw_reply"] is None
        )
    except Exception as exc:
        diagnostics.record_failure(exc)
    except asyncio.CancelledError as exc:
        diagnostics.record_failure(exc, reason="CANCELLED")
        raise
    finally:
        sys.settrace(original_trace)
        harness._event = original_event
        if plugin is not None:
            if original_prepare is not None:
                plugin.service.memory.prepare = original_prepare
            if original_capture is not None:
                plugin.service.memory.capture_reads = original_capture
            try:
                probes = _format_probes(
                    plugin, captured, spec.statement, harness, safe.safe_exception_type
                )
                harness._CaseFile(output_dir / "history-format-probes.json").save(probes)
            except Exception as exc:
                diagnostics.record_failure(exc)
                prepared = False
        try:
            if plugin is not None:
                try:
                    await plugin.terminate()
                except Exception as exc:
                    diagnostics.record_failure(exc)
                    prepared = False
        finally:
            if plugin is not None and original_storage_factory is not None:
                plugin._make_storage = original_storage_factory
            if proxy is not None:
                proxy.restore()
            comparison = _input_comparison(expected_input, row.get("input"))
            harness._CaseFile(output_dir / "input-evidence-comparison.json").save(comparison)
            result = {
                "status": "REPRODUCED_EXCEPTION"
                if observed_failure
                else "NO_REPRODUCTION"
                if prepared
                else "UNKNOWN",
                **diagnostics.snapshot(),
            }
            if expected_input is not None and comparison["stable_inputs_match"] is not True:
                result["status"] = "UNKNOWN"
            metadata_artifact.save(result)
            artifact.save(record)
    return result
