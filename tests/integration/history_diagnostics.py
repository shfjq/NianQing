"""Opt-in, test-only history rejection observer; never imported by the plugin.

Use as a context manager, or load this pytest plugin with
``PYTHONPATH=tests/integration pytest -p history_diagnostics
--history-diagnostics-json=/tmp/report.json ...``. It calls each original gate
exactly once, retains all limits, and restores every patched object on exit.
Only fixed categories, code locations, timings, counts and equality booleans
are exported. IDs, text, exception messages and digest values stay out of logs.
"""

from __future__ import annotations

import contextvars
import importlib
import json
import sys
import threading
from collections import Counter, OrderedDict
from contextlib import ExitStack, contextmanager
from pathlib import Path

import pytest

MAX_RECORDS = 2048
MAX_SIGNATURES = 64
SIGNATURE_SECTIONS = (
    "receipt",
    "memory_reads",
    "history_reads",
    "memory_bindings",
    "canonical_sources",
    "upstream_signatures",
)
FIXED_CONTEXT_REASONS = frozenset(
    {
        "auxiliary_projection_or_proof",
        "auxiliary_render_changed",
        "binding_epoch_or_policy",
        "history_dependency",
        "memory_version_or_permission",
    }
)


class HistoryDiagnostics:
    """Observe either normal modules or the actual copied AstrBot plugin modules."""

    def __init__(self, memory_module):
        self._modules(memory_module)
        self.records = []
        self.truncated = False
        self._parts = OrderedDict()
        self._lock = threading.RLock()
        self._patches = OrderedDict()
        self._module_sets = set()
        self.plugin_loads = 0
        self.signature_computations = 0
        self.attribute_installations = 0
        self.accepted_validations = 0
        self.rejected_validations = 0
        self.canonical_source_lengths = Counter()
        self._expected = contextvars.ContextVar("nq_test_history_expected", default=None)

    def _modules(self, memory_module, memory_type=None):
        self.prefix = memory_module.rsplit(".", 1)[0]
        self.history = importlib.import_module(self.prefix + ".history_validation")
        self.recall = importlib.import_module(self.prefix + ".memory_recall")
        self.memory = importlib.import_module(self.prefix + ".memory")
        self.auxiliary = importlib.import_module(self.prefix + ".dialogue_auxiliary")
        self.memory_type = memory_type or self.memory.MemoryStore

    @classmethod
    def for_plugin(cls, plugin):
        result = cls(plugin.service.memory.__class__.__module__)
        result.memory_type = type(plugin.service.memory)
        return result

    def observe_plugin(self, plugin):
        """A reload may replace modules/classes even under the same module name."""
        memory_type = type(plugin.service.memory)
        self._modules(memory_type.__module__, memory_type)
        self.plugin_loads += 1
        self._install()

    def record(self, kind, **fields):
        with self._lock:
            if len(self.records) >= MAX_RECORDS:
                self.truncated = True
                return
            self.records.append({"kind": kind, **fields})

    def patch(self, target, name, replacement):
        key = (id(target), name)
        current = getattr(target, name)
        previous = self._patches.get(key)
        if previous is not None and current is previous[3]:
            return  # Never nest observers on an already observed attribute.
        # If importlib.reload reused the module object but replaced its value,
        # restore that latest unobserved value, not an obsolete earlier class.
        self._patches[key] = (target, name, current, replacement)
        setattr(target, name, replacement)
        self.attribute_installations += 1

    def __enter__(self):
        self.plugin_loads += 1
        self._install()
        return self

    def _install(self):
        self._module_sets.add(
            tuple(
                id(value)
                for value in (
                    self.history,
                    self.history.HistoryValidator,
                    self.recall,
                    self.recall.RecallView,
                    self.memory,
                    self.memory_type,
                    self.auxiliary,
                )
            )
        )
        diagnostic = self
        history = self.history
        original_rejection = history.RejectedHistory

        class ObservedRejection(original_rejection):
            def __init__(self, *args):
                frame = sys._getframe(1)
                reader = frame.f_locals.get("self")
                elapsed = (
                    (history.monotonic() - reader.started) * 1000
                    if reader is not None and hasattr(reader, "started")
                    else None
                )
                reason = "condition_rejected"
                if frame.f_code.co_name == "budget" and reader:
                    if reader.nodes > history.MAX_NODES:
                        reason = "node_budget"
                    elif reader.reads > history.MAX_READS:
                        reason = "read_budget"
                    elif elapsed >= history.MAX_SECONDS * 1000:
                        reason = "time_budget"
                diagnostic.record(
                    "history_rejection",
                    reason=reason,
                    method=frame.f_code.co_name,
                    line=frame.f_lineno,
                    elapsed_ms=elapsed,
                    nodes=getattr(reader, "nodes", None),
                    reads=getattr(reader, "reads", None),
                )
                super().__init__(*args)

        self.patch(history, "RejectedHistory", ObservedRejection)
        original_digest = history.digest

        def digest(value):
            result = original_digest(value)
            if (
                isinstance(value, list)
                and len(value) == len(SIGNATURE_SECTIONS)
                and isinstance(value[4], (list, tuple))
            ):
                # RAM only, to identify which section drifted. No values or
                # digest strings are exported, including on failure.
                with diagnostic._lock:
                    diagnostic.signature_computations += 1
                    diagnostic.canonical_source_lengths[len(value[4])] += 1
                    diagnostic._parts[result] = tuple(value)
                    diagnostic._parts.move_to_end(result)
                    while len(diagnostic._parts) > MAX_SIGNATURES:
                        diagnostic._parts.popitem(last=False)
            return result

        self.patch(history, "digest", digest)
        original_visit = history.HistoryValidator._visit

        def visit(reader, event_id, depth):
            try:
                return original_visit(reader, event_id, depth)
            except (ValueError, TypeError, KeyError) as exc:
                trace = exc.__traceback__
                line, method = None, None
                while trace:
                    if trace.tb_frame.f_globals.get("__name__") == history.__name__:
                        line, method = trace.tb_lineno, trace.tb_frame.f_code.co_name
                    trace = trace.tb_next
                diagnostic.record(
                    "malformed_dependency",
                    exception_class=type(exc).__name__,
                    method=method,
                    line=line,
                )
                raise

        self.patch(history.HistoryValidator, "_visit", visit)
        original_validate = history.HistoryValidator.validate

        def validate(reader, event_id):
            result = original_validate(reader, event_id)
            with diagnostic._lock:
                if result is None:
                    diagnostic.rejected_validations += 1
                else:
                    diagnostic.accepted_validations += 1
            return result

        self.patch(history.HistoryValidator, "validate", validate)
        original_auxiliary = self.auxiliary.validate

        def auxiliary(*args, **kwargs):
            result = original_auxiliary(*args, **kwargs)
            if not result:
                diagnostic.record("auxiliary_rejected")
            return result

        self.patch(self.auxiliary, "validate", auxiliary)
        original_reject_context = self.memory._context_rejected

        def reject_context(reason):
            diagnostic.record(
                "context_fixed_rejection",
                reason=reason if reason in FIXED_CONTEXT_REASONS else "unlisted_fixed_reason",
            )
            return original_reject_context(reason)

        self.patch(self.memory, "_context_rejected", reject_context)
        original_context_valid = self.memory_type._context_valid

        def context_valid(store, conn, owner, scope, context):
            state = getattr(context, "recall_state", None)
            originals = state.get("history", []) if isinstance(state, dict) else []
            if not isinstance(originals, list):
                originals = []
            expected = {
                item["row"]["event_id"]: item
                for item in originals
                if isinstance(item, dict)
                and isinstance(item.get("row"), dict)
                and isinstance(item["row"].get("event_id"), str)
            }
            token = diagnostic._expected.set(expected)
            try:
                result = original_context_valid(store, conn, owner, scope, context)
                if not result:
                    diagnostic.record("context_rejected", history_count=len(expected))
                return result
            finally:
                diagnostic._expected.reset(token)

        self.patch(self.memory_type, "_context_valid", context_valid)
        original_dialogue = self.recall.RecallView.dialogue

        def dialogue(view, event_id, include_speech):
            checked = original_dialogue(view, event_id, include_speech)
            expected = diagnostic._expected.get()
            original = expected.get(event_id) if expected else None
            if original is not None:
                if checked is None:
                    diagnostic.record("history_recheck_unavailable")
                else:
                    same = (
                        checked[0] == original["row"],
                        checked[2] == original["sources"],
                        checked[3] == original.get("reads"),
                    )
                    if not all(same):
                        with diagnostic._lock:
                            before = diagnostic._parts.get(original.get("reads"))
                            after = diagnostic._parts.get(checked[3])
                        sections = (
                            [
                                name
                                for name, left, right in zip(
                                    SIGNATURE_SECTIONS, before, after, strict=True
                                )
                                if left != right
                            ]
                            if before is not None and after is not None
                            else None
                        )
                        diagnostic.record(
                            "history_recheck_drift",
                            row_equal=same[0],
                            sources_equal=same[1],
                            signature_equal=same[2],
                            changed_sections=sections,
                        )
            return checked

        self.patch(self.recall.RecallView, "dialogue", dialogue)

    def __exit__(self, *_exc):
        for target, name, original, replacement in reversed(self._patches.values()):
            if getattr(target, name) is replacement:
                setattr(target, name, original)
        self._patches.clear()
        self._parts.clear()

    def report(self):
        return {
            "test_only": True,
            "copied_astrbot_modules": self.prefix.startswith("data.plugins."),
            "module_sets_observed": len(self._module_sets),
            "plugin_loads_observed": self.plugin_loads,
            "patched_attributes": len(self._patches),
            "attribute_installations": self.attribute_installations,
            "signature_computations": self.signature_computations,
            "accepted_validations": self.accepted_validations,
            "rejected_validations": self.rejected_validations,
            "canonical_source_lengths": dict(sorted(self.canonical_source_lengths.items())),
            "limits": {
                "seconds": self.history.MAX_SECONDS,
                "nodes": self.history.MAX_NODES,
                "depth": self.history.MAX_DEPTH,
                "reads": self.history.MAX_READS,
            },
            "records": list(self.records),
            "truncated": self.truncated,
            "no_ids_text_exception_messages_or_digest_values": True,
        }


@contextmanager
def follow_plugin_reloads(runtime, plugin):
    """Share a bounded observer across fresh actual module identities after load."""
    with ExitStack() as stack:
        diagnostic = stack.enter_context(HistoryDiagnostics.for_plugin(plugin))
        original_load = runtime.load

        async def load(*args, **kwargs):
            current = await original_load(*args, **kwargs)
            diagnostic.observe_plugin(current)
            return current

        runtime.load = load
        stack.callback(setattr, runtime, "load", original_load)
        yield diagnostic


def pytest_addoption(parser):
    parser.addoption("--history-diagnostics-json", default=None)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    """Explicit pytest-plugin mode observes the unchanged original test body."""
    destination = item.config.getoption("--history-diagnostics-json", default=None)
    loaded = item.funcargs.get("loaded_plugin")
    if not destination or loaded is None:
        return (yield)
    diagnostic = None
    try:
        with follow_plugin_reloads(loaded.runtime, loaded.plugin) as diagnostic:
            return (yield)
    finally:
        if diagnostic is not None:
            reports = getattr(item.config, "_nianqing_history_diagnostics", [])
            reports.append({"test": item.nodeid, **diagnostic.report()})
            item.config._nianqing_history_diagnostics = reports


def pytest_sessionfinish(session):
    destination = session.config.getoption("--history-diagnostics-json", default=None)
    if destination:
        Path(destination).write_text(
            json.dumps(
                getattr(session.config, "_nianqing_history_diagnostics", []),
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )
