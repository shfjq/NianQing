"""Run only the M4-A synthetic model, emit honest scope and source hashes."""

import argparse
import hashlib
import io
import json
import socket
import sys
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import simulate


class Result(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.ids = []

    def startTest(self, test):
        self.ids.append(test.id())
        super().startTest(test)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    directory = Path(__file__).parent
    files = sorted([*directory.glob("*.py"), directory / "fixtures.json"])
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    started = time.perf_counter()
    stream = io.StringIO()
    suite = unittest.defaultTestLoader.discover(str(directory), pattern="test_model.py")
    with (
        patch.object(socket.socket, "connect", side_effect=AssertionError("no network")),
        patch.object(socket, "create_connection", side_effect=AssertionError("no network")),
    ):
        result = unittest.TextTestRunner(stream=stream, verbosity=2, resultclass=Result).run(suite)
        simulation = simulate.run() if result.wasSuccessful() else None
    after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    assert before == after
    assert not any(name == "nianqing" or name.startswith("nianqing.") for name in sys.modules)
    report = {
        "stage": "M4-A design and isolated simulation only",
        "business_version": "v0.6.0a36",
        "application_schema": 9,
        "baseline": "37e7ac9",
        "completed_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),
        "tests": result.testsRun,
        "passed": result.testsRun - len(result.failures) - len(result.errors) - len(result.skipped),
        "failed": len(result.failures),
        "errors": len(result.errors),
        "skipped": len(result.skipped),
        "case_ids": result.ids,
        "failure_details": [str(x) for x in result.failures + result.errors],
        "limitation_demonstration_cases": [i for i in result.ids if "explicit_limitation" in i],
        "limitation_is_not_protection_success": True,
        "model_source_sha256": before,
        "source_unchanged": before == after,
        "elapsed_seconds": time.perf_counter() - started,
        "simulation": simulation,
        "business_imported": False,
        "business_full_regression_run": False,
        "real_user_data_or_backups_accessed": False,
        "paid_provider_calls": 0,
        "real_cloud_resources": 0,
        "production_migrations": 0,
        "production_activation": False,
        "assumptions": [
            "Fixture identity, source, episode, origin-lineage and pin labels are injected trusted assumptions, not authentication.",
            "Copy-on-write and RLock model atomicity/serialization, not process or device durability.",
            "SQLite tests back up only an in-memory synthetic JSON carrier, not Schema9 recovery.",
            "Latest deletion fixture is assumed external and trusted; simultaneous rollback remains unprovable.",
            "No natural language inference or real model is evaluated; backend switch is a symbolic independence test.",
        ],
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(stream.getvalue())
    print(
        json.dumps(
            {
                k: report[k]
                for k in ("tests", "passed", "failed", "errors", "skipped", "elapsed_seconds")
            },
            indent=2,
        )
    )
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
