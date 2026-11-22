"""Run only the isolated model, with no imports from the production plugin."""

import argparse
import hashlib
import json
import sys
import time
import unittest
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    suite = unittest.defaultTestLoader.discover(str(here), pattern="test_reference_model.py")

    def identities(tests):
        for test in tests:
            if isinstance(test, unittest.TestSuite):
                yield from identities(test)
            else:
                yield test.id()

    test_ids = list(identities(suite))
    source_hashes = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(here.glob("*.py"))
    }
    start = time.perf_counter()
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    assert not any(n == "nianqing" or n.startswith("nianqing.") for n in sys.modules)
    assert source_hashes == {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(here.glob("*.py"))
    }
    report = {
        "phase": "Trusted Checkpoint Phase 2-A",
        "scope": "synthetic in-memory reference model only",
        "passed": result.testsRun - len(result.failures) - len(result.errors) - len(result.skipped),
        "failed": len(result.failures),
        "errors": len(result.errors),
        "skipped": len(result.skipped),
        "duration_seconds": round(time.perf_counter() - start, 6),
        "test_ids": test_ids,
        "test_categories": {
            "model_positive_negative_checks": len(test_ids) - 1,
            "unsupported_guarantee_demonstrations": 1,
        },
        "actual_cloud_service_tests": 0,
        "business_full_regression_run": False,
        "cryptographic_conformance_tested": False,
        "fault_domain_independence_verified": False,
        "cloud_authentication_tested": False,
        "physical_durability_tested": False,
        "real_user_data_used": False,
        "unsupported_guarantee_counterexample": "All primary and witness trust domains rolled back together can admit an old state. This remains a LIMITATION, not a protective success.",
        "model_sha256": source_hashes,
    }
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        args.report.write_text(text)
    print(text, end="")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
