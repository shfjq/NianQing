"""Opt-in refusal observer for the reported M4-B6 synthetic runtime test.

Only rejection construction and GC notifications are observed; successful
validation is not wrapped or repeated. No limits, fixtures or outcomes change.
"""

import gc
import json
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import pytest

TARGET = "test_failed_accepted_effect_is_erased_from_old_quarantined_backup"
REASONS = {
    "binding_epoch_or_policy",
    "auxiliary_projection_or_proof",
    "memory_version_or_permission",
    "memory_provenance_changed",
    "history_dependency",
    "auxiliary_render_changed",
}


@contextmanager
def observe():
    from nianqing import history_validation as history
    from nianqing import memory

    original_error, original_reject = history.RejectedHistory, memory._context_rejected
    report = {"rejections": [], "context_rejections": [], "gc": [], "limits_changed": False}
    started = {}

    class ObservedRejection(original_error):
        def __init__(self, *args):
            frame = sys._getframe(1)
            reader = frame.f_locals.get("self")
            method = frame.f_code.co_name
            elapsed = (
                (history.monotonic() - reader.started) * 1000
                if hasattr(reader, "started")
                else None
            )
            reason = "condition_rejected"
            if method == "budget":
                reason = (
                    "node_budget"
                    if reader.nodes > history.MAX_NODES
                    else "read_budget"
                    if reader.reads > history.MAX_READS
                    else "time_budget"
                    if elapsed >= history.MAX_SECONDS * 1000
                    else "unknown_budget"
                )
            if len(report["rejections"]) < 128:
                report["rejections"].append(
                    {
                        "method": method
                        if method in {"budget", "_memory", "_visit", "validate"}
                        else "other",
                        "line": frame.f_lineno,
                        "reason": reason,
                        "elapsed_ms": elapsed,
                        "nodes": getattr(reader, "nodes", None),
                        "reads": getattr(reader, "reads", None),
                    }
                )
            super().__init__(*args)

    def rejected(reason):
        if len(report["context_rejections"]) < 128:
            report["context_rejections"].append(reason if reason in REASONS else "other")
        return original_reject(reason)

    def observed_gc(phase, info):
        generation = info["generation"]
        if phase == "start":
            started[generation] = time.monotonic()
        elif generation in started and len(report["gc"]) < 128:
            report["gc"].append(
                {
                    "generation": generation,
                    "elapsed_ms": (time.monotonic() - started.pop(generation)) * 1000,
                }
            )

    history.RejectedHistory, memory._context_rejected = ObservedRejection, rejected
    gc.callbacks.append(observed_gc)
    try:
        yield report
    finally:
        gc.callbacks.remove(observed_gc)
        history.RejectedHistory, memory._context_rejected = original_error, original_reject


def pytest_addoption(parser):
    parser.addoption("--m5-runtime-diagnostics", default=None)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    destination = item.config.getoption("--m5-runtime-diagnostics")
    if not destination or TARGET not in item.nodeid:
        return (yield)
    report = None
    try:
        with observe() as report:
            return (yield)
    finally:
        if report is not None:
            Path(destination).write_text(
                json.dumps({"test": item.nodeid, "test_only": True, **report}, indent=2) + "\n",
                encoding="utf-8",
            )
