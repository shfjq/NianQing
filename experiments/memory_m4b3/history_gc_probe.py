"""Opt-in pytest GC/gate timing observer; native SQLite and all security budgets stay intact."""

import contextvars
import gc
import json
import sys
import time
from pathlib import Path

import pytest
from history_diagnostics import HistoryDiagnostics

_active = contextvars.ContextVar("nq_latency_window", default=None)
_windows = []
_gc = []
_gc_starts = {}
_case = None
_truncated = False
MAX_GC_EVENTS = 20000
MAX_WINDOWS = 10000
MAX_CHECKPOINTS = 4096


def gc_callback(phase, info):
    global _truncated
    gen = info["generation"]
    if phase == "start":
        _gc_starts[gen] = (
            time.monotonic_ns(),
            time.thread_time_ns(),
            time.process_time_ns(),
            _active.get() is not None,
        )
    else:
        start = _gc_starts.pop(gen, None)
        if start is not None and len(_gc) < MAX_GC_EVENTS:
            end = time.monotonic_ns()
            _gc.append(
                {
                    "start_ns": start[0],
                    "end_ns": end,
                    "generation": gen,
                    "wall_ms": (end - start[0]) / 1e6,
                    "trigger_thread_cpu_ms": (time.thread_time_ns() - start[1]) / 1e6,
                    "process_cpu_ms": (time.process_time_ns() - start[2]) / 1e6,
                    "triggered_in_validation_thread": start[3],
                    "collected": info.get("collected", 0),
                    "uncollectable": info.get("uncollectable", 0),
                }
            )
        elif start is not None:
            _truncated = True


_original_install = HistoryDiagnostics._install


def install(self):
    _original_install(self)
    history = self.history
    original_budget = history.HistoryValidator.budget

    def budget(reader, *, reads=0):
        global _truncated
        window = _active.get()
        if window is not None and len(window["checkpoints"]) < MAX_CHECKPOINTS:
            now = time.monotonic_ns()
            cpu = time.thread_time_ns()
            caller = sys._getframe(1)
            window["checkpoints"].append(
                {
                    "method": caller.f_code.co_name,
                    "line": caller.f_lineno,
                    "age_ms": (now / 1e9 - reader.started) * 1000 if window["real_clock"] else None,
                    "wall_since_last_ms": (now - window["last_wall"]) / 1e6,
                    "cpu_since_last_ms": (cpu - window["last_cpu"]) / 1e6,
                    "nodes": reader.nodes,
                    "reads_before": reader.reads,
                    "read_increment": reads,
                }
            )
            window["last_wall"] = now
            window["last_cpu"] = cpu
        elif window is not None:
            _truncated = True
        return original_budget(reader, reads=reads)

    self.patch(history.HistoryValidator, "budget", budget)
    original_validate = history.HistoryValidator.validate
    if getattr(original_validate, "_nq_latency_validate", False):
        return

    def validate(reader, event_id):
        global _truncated
        start = time.monotonic_ns()
        cpu = time.thread_time_ns()
        proc = time.process_time_ns()
        window = {
            "case": _case,
            "start_ns": start,
            "reader_start_ns": int(reader.started * 1e9),
            "last_wall": start,
            "last_cpu": cpu,
            "checkpoints": [],
            "real_clock": history.monotonic is time.monotonic,
        }
        token = _active.set(window)
        result = None
        try:
            result = original_validate(reader, event_id)
            return result
        finally:
            end = time.monotonic_ns()
            _active.reset(token)
            window.update(
                end_ns=end,
                accepted=result is not None,
                wall_ms=(end - start) / 1e6,
                thread_cpu_ms=(time.thread_time_ns() - cpu) / 1e6,
                process_cpu_ms=(time.process_time_ns() - proc) / 1e6,
                reader_age_ms=(end / 1e9 - reader.started) * 1000 if window["real_clock"] else None,
                nodes=reader.nodes,
                reads=reader.reads,
            )
            if len(_windows) < MAX_WINDOWS:
                _windows.append(window)
            else:
                _truncated = True

    validate._nq_latency_validate = True
    target = history.HistoryValidator
    key = (id(target), "validate")
    prior = self._patches[key]
    # Explicitly extend this observer's existing layer once while retaining
    # its original restoration target. Ordinary patch correctly skips nesting.
    self._patches[key] = (target, "validate", prior[2], validate)
    target.validate = validate


def pytest_addoption(parser):
    parser.addoption("--history-latency-json", default=None)


def pytest_configure(config):
    if config.getoption("--history-latency-json"):
        HistoryDiagnostics._install = install
        gc.callbacks.append(gc_callback)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    global _case
    _case = item.nodeid
    try:
        return (yield)
    finally:
        _case = None


def pytest_sessionfinish(session):
    if gc_callback in gc.callbacks:
        gc.callbacks.remove(gc_callback)
    if HistoryDiagnostics._install is install:
        HistoryDiagnostics._install = _original_install
    path = session.config.getoption("--history-latency-json", default=None)
    if not path:
        return
    rows = []
    for w in _windows:
        overlaps = []
        for g in _gc:
            if not w["real_clock"]:
                break  # Synthetic-clock budget tests do not share this timeline.
            overlap = (
                max(0, min(w["end_ns"], g["end_ns"]) - max(w["reader_start_ns"], g["start_ns"]))
                / 1e6
            )
            if overlap:
                overlaps.append(
                    {
                        k: g[k]
                        for k in [
                            "generation",
                            "wall_ms",
                            "trigger_thread_cpu_ms",
                            "process_cpu_ms",
                            "triggered_in_validation_thread",
                            "collected",
                        ]
                    }
                    | {"overlap_with_reader_age_ms": overlap}
                )
        rows.append(
            {
                k: v
                for k, v in w.items()
                if k not in {"start_ns", "end_ns", "reader_start_ns", "last_wall", "last_cpu"}
            }
            | {"gc_overlaps": overlaps}
        )
    result = {
        "test_only": True,
        "no_gate_or_gc_policy_changes": True,
        "diagnostic_truncated": _truncated,
        "sql_cost_note": "SQL proxy disabled: native SQLite connection untouched; GC, budget caller and CPU only",
        "python": sys.version,
        "gc_thresholds": gc.get_threshold(),
        "gc_stats": gc.get_stats(),
        "gc_events": [{k: v for k, v in g.items() if k not in {"start_ns", "end_ns"}} for g in _gc],
        "windows": rows,
        "window_count": len(rows),
        "rejections": sum(not r["accepted"] for r in rows),
        "slow_over_50ms": sum(r["reader_age_ms"] > 50 for r in rows if r["real_clock"]),
        "max_reader_age_ms": max((r["reader_age_ms"] for r in rows if r["real_clock"]), default=0),
    }
    Path(path).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    assert rows and any(w["checkpoints"] for w in rows), "Timing probe was not actually connected"
    # Some original cases intentionally retain zero history and never call
    # HistoryValidator. Non-zero checkpoints prove real wiring.
