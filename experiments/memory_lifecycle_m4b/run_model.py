"""Execute only new M4-B model tests and seeded long simulation, no network."""

import argparse
import hashlib
import io
import json
import socket
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from experiments.memory_lifecycle_m4b import longrun  # noqa: E402


class Result(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.ids = []

    def startTest(self, test):
        self.ids.append(test.id())
        super().startTest(test)


def manifest():
    files = [
        *Path(__file__).parent.glob("*.py"),
        Path(__file__).with_name("spec.json"),
        ROOT / "experiments/memory_lifecycle_m4a/model.py",
    ]
    return {
        str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--report", type=Path, required=True)
    args = p.parse_args()
    start = time.perf_counter()
    before = manifest()
    output = io.StringIO()
    suite = unittest.defaultTestLoader.discover(str(Path(__file__).parent), pattern="test_lab.py")
    with patch.object(socket.socket, "connect", side_effect=AssertionError("no network")):
        result = unittest.TextTestRunner(stream=output, verbosity=2, resultclass=Result).run(suite)
        simulation = longrun.run() if result.wasSuccessful() else None
    assert manifest() == before and not any(
        n == "nianqing" or n.startswith("nianqing.") for n in sys.modules
    )
    report = {
        "stage": "M4-B isolated additional model",
        "synthetic_only": True,
        "tests": result.testsRun,
        "passed": result.testsRun - len(result.errors) - len(result.failures) - len(result.skipped),
        "failed": len(result.failures),
        "errors": len(result.errors),
        "skipped": len(result.skipped),
        "case_ids": result.ids,
        "failures": [str(x) for x in result.failures + result.errors],
        "source_manifest": before,
        "source_unchanged": True,
        "seconds": time.perf_counter() - start,
        "simulation": simulation,
        "production_activated": False,
        "real_qq_or_models": False,
        "warning": "Symbolic scopes/origins/pins are fixture assumptions, not production authentication or semantic truth.",
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(output.getvalue())
    print({k: report[k] for k in ("tests", "passed", "failed", "errors", "skipped", "seconds")})
    return int(not result.wasSuccessful())


if __name__ == "__main__":
    raise SystemExit(main())
