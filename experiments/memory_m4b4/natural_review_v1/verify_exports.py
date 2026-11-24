"""TEST_ONLY admission check for browser-test exports; not a human attestation tool."""

from __future__ import annotations

import csv
import hashlib
import hmac
import json
import tempfile
from pathlib import Path

from experiments.memory_m4b4.natural_review_v1.admission import (
    admit_human_submission,
    score_human_submission,
)
from experiments.memory_m4b4.natural_review_v1.package import PACKAGE as SOURCE
from experiments.memory_m4b4.quality.lab import (
    ANNOTATION_COLUMNS,
    ATTESTATION,
    QUERY_COLUMNS,
    _submission_bytes,
)

SEAL = (SOURCE / "seal.sha256").read_text().strip()


def verify(folder):
    folder = Path(folder)
    annotations, queries = folder / "annotations.csv", folder / "query_reviews.csv"
    for p, columns, count in ((annotations, ANNOTATION_COLUMNS, 24), (queries, QUERY_COLUMNS, 12)):
        assert p.read_bytes().startswith(b"\xef\xbb\xbf")
        with p.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            assert reader.fieldnames == list(columns)
            rows = list(reader)
        assert len(rows) == count
        assert all(row["reviewer_id"] == "TEST_ONLY_UI" for row in rows)
        assert all("TEST_ONLY" in row["rationale"] for row in rows)
        assert all(row["reviewed_at"] for row in rows)
    # Deliberately fake controlled test credentials; never counts as a human.
    secret = "TEST_ONLY_UI_NOT_A_PERSON_NEVER_REAL_CREDENTIAL"
    with tempfile.TemporaryDirectory(prefix="review-ui-test-only-") as tmp:
        tmp = Path(tmp)
        registry = tmp / "TEST_ONLY-registry.json"
        registry.write_text(
            json.dumps(
                {
                    "environment": "test_only",
                    "purpose": "M4-B4 independent human review",
                    "owner_authorization": {
                        "owner_id": "mock-owner",
                        "external_approval_ref": "TEST_ONLY",
                    },
                    "reviewers": {
                        "TEST_ONLY_UI": {
                            "kind": "human",
                            "identity_status": "externally_verified",
                            "display_name": "Mock Person",
                            "verified_by": "mock-coordinator",
                            "external_verification_ref": "TEST_ONLY://not-a-person",
                            "submission_hmac_secret": secret,
                        }
                    },
                }
            )
        )
        receipt = tmp / "TEST_ONLY-receipt.json"
        receipt.write_text(
            json.dumps(
                {
                    "reviewer_id": "TEST_ONLY_UI",
                    "origin": "human",
                    "attestation": ATTESTATION,
                    "signature": hmac.new(
                        secret.encode(),
                        _submission_bytes(annotations, queries, SEAL, "TEST_ONLY_UI"),
                        hashlib.sha256,
                    ).hexdigest(),
                }
            )
        )
        registry_hash = hashlib.sha256(registry.read_bytes()).hexdigest()
        try:
            admit_human_submission(
                SOURCE, SEAL, annotations, queries, registry, registry_hash, receipt
            )
        except ValueError as exc:
            assert "Test-only" in str(exc)
        else:
            raise AssertionError("Fake browser fills must not become human evidence")
        admitted = admit_human_submission(
            SOURCE,
            SEAL,
            annotations,
            queries,
            registry,
            registry_hash,
            receipt,
            allow_test_only=True,
        )
        report = score_human_submission(admitted, SOURCE, SEAL)
        assert report["human_reviewers"] == report["human_annotations"] == 0
    return {
        "format": "PASS",
        "candidate_rows": 24,
        "query_rows": 12,
        "same_contract_admission": "PASS_TEST_ONLY",
        "production_admission": "REJECTS_TEST_ONLY",
        "human_reviewers": 0,
        "human_annotations": 0,
    }


if __name__ == "__main__":
    import sys

    print(json.dumps(verify(sys.argv[1]), ensure_ascii=False, indent=2))
