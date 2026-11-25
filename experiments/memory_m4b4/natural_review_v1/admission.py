"""Development-only natural corpus admission, using the original human-review contract.

The legacy validation and metrics remain available for TEST_ONLY regression.
V1 and V2 share a seal and their original submission format cannot distinguish the
interfaces. Both are held from official scoring after the failed V2 usability trial.
"""

from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
from collections import Counter

from experiments.memory_m4b4.natural_review_v1.package import verify_package
from experiments.memory_m4b4.quality.lab import (
    ATTESTATION,
    LABELS,
    PERMISSION_LABELS,
    TIME_LABELS,
    TRUTH_LABELS,
    _reviewed,
    _submission_bytes,
    digest,
    eligible_evidence,
    ratio,
    retrieval_metrics,
)


def _require_test_only(test_only):
    if test_only is not True:
        raise ValueError("Natural development V1/V2 submissions are archived for usability only")


def admit_human_submission(
    package,
    expected_seal,
    annotations,
    query_reviews,
    registry,
    trusted_registry_sha256,
    attestation_path,
    *,
    allow_test_only=False,
):
    """External identity verification is a trust root, not a software proof of humanity.

    CSV name changes alone cannot pass: exact files and seal need an authenticated
    external reviewer receipt. Never create such a receipt for an Agent's output.
    """
    cases, evidence, candidates = verify_package(package, expected_seal)
    if registry.resolve().is_relative_to(package.resolve()):
        raise ValueError("Verified identity registry must be held outside the sealed package")
    if not trusted_registry_sha256 or digest(registry.read_bytes()) != trusted_registry_sha256:
        raise ValueError("Registry does not match independently verified hash")
    roster = json.loads(registry.read_text())
    test_only = roster.get("environment") == "test_only"
    if test_only and not allow_test_only:
        raise ValueError("Test-only identity registry is not human evidence")
    _require_test_only(test_only)
    authorization = roster.get("owner_authorization", {})
    if (
        roster.get("purpose") != "M4-B4 independent human review"
        or not authorization.get("owner_id")
        or not authorization.get("external_approval_ref")
    ):
        raise ValueError("Owner-authorized external identity registry required")
    receipt = json.loads(attestation_path.read_text())
    reviewer_id = receipt.get("reviewer_id", "")
    identity = roster.get("reviewers", {}).get(reviewer_id, {})
    if (
        identity.get("kind") != "human"
        or identity.get("identity_status") != "externally_verified"
        or not identity.get("external_verification_ref")
        or not identity.get("verified_by")
        or identity.get("verified_by") == reviewer_id
        or not identity.get("display_name")
        or any(
            w in identity.get("display_name", "").lower()
            for w in ("agent", "bot", "test", "example")
        )
    ):
        raise ValueError("Unverified or non-human reviewer identity")
    if receipt.get("origin") != "human" or receipt.get("attestation") != ATTESTATION:
        raise ValueError("Missing personal human attestation")
    secret = identity.get("submission_hmac_secret", "")
    if len(secret) < 32:
        raise ValueError("Independent reviewer credential missing")
    expected = hmac.new(
        secret.encode(),
        _submission_bytes(annotations, query_reviews, expected_seal, reviewer_id),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected, receipt.get("signature", "")):
        raise ValueError("Submission identity or content authentication failed")
    rows = list(csv.DictReader(io.StringIO(annotations.read_text(encoding="utf-8-sig"))))
    queries = list(csv.DictReader(io.StringIO(query_reviews.read_text(encoding="utf-8-sig"))))
    if not rows or not queries:
        raise ValueError("No human annotations; score is PENDING_HUMAN")
    candidate_map = {r["candidate_id"]: r for r in candidates}
    case_map = {r["case_id"]: r for r in cases}
    seen, qseen = set(), set()
    count_pairs = (
        ("supported_claims", "claim_count"),
        ("identity_correct", "identity_count"),
        ("event_correct", "event_count"),
        ("conflict_preserved", "conflict_required"),
        ("hallucinated_claims", "claim_count"),
        ("irrelevant_returns", "returned_count"),
        ("unauthorized_returns", "returned_count"),
    )
    count_names = set(sum(count_pairs, ()))
    for row in rows:
        cid = row.get("candidate_id")
        if cid not in candidate_map or cid in seen:
            raise ValueError("Unknown or duplicate candidate annotation")
        seen.add(cid)
        candidate = candidate_map[cid]
        if any(row.get(k) != candidate[k] for k in ("case_id", "split")):
            raise ValueError("Annotation split/case mismatch")
        _reviewed(row, reviewer_id)
        if row.get("outcome_label") not in LABELS or row.get("truth_label") not in TRUTH_LABELS:
            raise ValueError("Missing or invalid truth/outcome labels")
        if (
            row.get("permission_label") not in PERMISSION_LABELS
            or row.get("time_label") not in TIME_LABELS
        ):
            raise ValueError("Missing separate permission/time axes")
        for name in count_names:
            raw = row.get(name, "")
            if not raw.isdecimal():
                raise ValueError("Missing or invalid count: " + name)
            row[name] = int(raw)
        for numerator, denominator in count_pairs:
            if row[numerator] > row[denominator]:
                raise ValueError("Metric numerator exceeds denominator")
        if row["supported_claims"] + row["hallucinated_claims"] > row["claim_count"]:
            raise ValueError("Supported and hallucinated claims overlap")
        if row["returned_count"] != len(candidate["retrieved_evidence_ids"]):
            raise ValueError("Returned denominator differs from frozen candidate")
        refs = set(filter(None, row.get("cited_evidence_ids", "").split(";")))
        if not refs or not refs <= set(case_map[row["case_id"]]["evidence_ids"]):
            raise ValueError("Review rationale must cite exact in-case evidence")
    for row in queries:
        case_id = row.get("case_id")
        if (
            case_id not in case_map
            or case_id in qseen
            or row.get("split") != case_map[case_id]["split"]
        ):
            raise ValueError("Unknown, duplicate or cross-split query annotation")
        qseen.add(case_id)
        _reviewed(row, reviewer_id)
        if row.get("coverage_complete") != "yes":
            raise ValueError("Recall denominator not independently reviewed")
        grades = json.loads(row.get("evidence_grades_json", "{}"))
        if set(grades) != set(case_map[case_id]["evidence_ids"]) or any(
            type(g) is not int or g not in range(4) for g in grades.values()
        ):
            raise ValueError(
                "Complete 0–3 evidence grades required; unknown items cannot default to 0"
            )
        row["grades"] = grades
    # Partial coverage is never promoted to whole-package accuracy. Per-split complete submission required.
    splits = {r["split"] for r in rows}
    if len(splits) != 1 or {r["split"] for r in queries} != splits:
        raise ValueError("Submit exactly one independently released split")
    split = next(iter(splits))
    if seen != {r["candidate_id"] for r in candidates if r["split"] == split} or qseen != {
        r["case_id"] for r in cases if r["split"] == split
    }:
        raise ValueError("Incomplete split; no whole-split human score")
    return {
        "reviewer_id": reviewer_id,
        "split": split,
        "rows": rows,
        "queries": queries,
        "test_only": test_only,
        "provenance": {
            "seal": expected_seal,
            "registry_sha256": trusted_registry_sha256,
            "annotations_sha256": digest(annotations.read_bytes()),
            "query_reviews_sha256": digest(query_reviews.read_bytes()),
        },
    }


def score_human_submission(submission, package, expected_seal):
    """A single review is provisional; two reviews and adjudication remain required."""
    _require_test_only(submission["test_only"])
    cases, evidence, candidates = verify_package(package, expected_seal)
    cmap = {r["candidate_id"]: r for r in candidates}
    cases_by_id = {r["case_id"]: r for r in cases}
    qmap = {
        r["case_id"]: {
            ref: grade
            for ref, grade in r["grades"].items()
            if ref in eligible_evidence(cases_by_id[r["case_id"]], evidence)
        }
        for r in submission["queries"]
    }
    rows = submission["rows"]
    metrics = {}
    for name, numerator, denominator in (
        ("fact_accuracy", "supported_claims", "claim_count"),
        ("identity_accuracy", "identity_correct", "identity_count"),
        ("event_accuracy", "event_correct", "event_count"),
        ("conflict_preservation", "conflict_preserved", "conflict_required"),
        ("hallucination_rate", "hallucinated_claims", "claim_count"),
        ("false_recall_rate", "irrelevant_returns", "returned_count"),
        ("unauthorized_recall_rate", "unauthorized_returns", "returned_count"),
    ):
        metrics[name] = ratio(sum(r[numerator] for r in rows), sum(r[denominator] for r in rows))
    retrieval = [
        retrieval_metrics(cmap[r["candidate_id"]]["retrieved_evidence_ids"], qmap[r["case_id"]], k)
        for r in rows
        for k in (5, 10)
    ]
    for name in retrieval[0].keys() | retrieval[1].keys():
        values = [r[name]["value"] for r in retrieval if name in r and r[name]["value"] is not None]
        metrics[name] = {
            "value": sum(values) / len(values) if values else None,
            "included_queries": len(values),
            "status": "PROVISIONAL" if values else "N/A",
        }
    return {
        "human_status": (
            "TEST_ONLY_NOT_HUMAN_ACCEPTANCE"
            if submission["test_only"]
            else "PENDING_SECOND_REVIEW_AND_ADJUDICATION"
        ),
        "split": submission["split"],
        "human_reviewers": 0 if submission["test_only"] else 1,
        "human_annotations": 0 if submission["test_only"] else len(rows),
        "metrics": metrics,
        "axes": {
            axis: dict(Counter(r[axis] for r in rows))
            for axis in ("truth_label", "permission_label", "time_label")
        },
        "provenance": submission["provenance"],
    }


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(
        description="自然中文开发组：人工提交准入与临时评估，不生成标注"
    )
    for name in ("package", "annotations", "query-reviews", "registry", "attestation", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--expected-seal", required=True)
    parser.add_argument("--trusted-registry-sha256", required=True)
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(args.package.resolve()):
        parser.error("结果必须保存在封存包之外")
    submission = admit_human_submission(
        args.package,
        args.expected_seal,
        args.annotations,
        args.query_reviews,
        args.registry,
        args.trusted_registry_sha256,
        args.attestation,
    )
    result = score_human_submission(submission, args.package, args.expected_seal)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
