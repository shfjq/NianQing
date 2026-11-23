"""M4-B4 packaging/admission tests. Any mock reviewer is explicitly TEST_ONLY."""

import ast
import copy
import csv
import hashlib
import hmac
import io
import json
import zipfile

import pytest

from experiments.memory_m4b4.quality.lab import (
    ANNOTATION_COLUMNS,
    ATTESTATION,
    LABELS,
    PACKAGE,
    QUERY_COLUMNS,
    ROOT,
    _submission_bytes,
    admit_human_submission,
    build_package,
    csv_bytes,
    digest,
    eligible_evidence,
    export_reviewer_archives,
    inter_annotator_agreement,
    observe_legacy,
    pending_report,
    retrieval_metrics,
    score_human_submission,
    validate_split_isolation,
    verify_package,
)
from experiments.memory_m4b4.quality.scenarios import DOMAINS, SPLITS, scenarios

FROZEN_SEAL = "fa5b533cef8fb74f457a8e4e72d9834c869cf98febfd5deabee9acee39facbd1"
FROZEN_V2_SEAL = "15548e2f4a934640c4501584775428d2683618d7b70d438e7fb6962a3ba532d9"


def test_committed_package_and_original_gold_reports_remain_frozen():
    verify_package(PACKAGE, FROZEN_SEAL)
    snapshot = json.loads((PACKAGE / "sealed" / "legacy_snapshot.json").read_text())
    for relative, sha in snapshot["files"].items():
        assert digest((ROOT / relative).read_bytes()) == sha
    manifest = json.loads((PACKAGE / "seal_manifest.json").read_text())
    for relative, sha in manifest["implementation_sha256"].items():
        original = PACKAGE.parent / "producers" / "v1" / (relative + ".txt")
        assert digest(original.read_bytes()) == sha
        assert ast.dump(ast.parse(original.read_text()), include_attributes=False) == ast.dump(
            ast.parse((PACKAGE.parent / relative).read_text()), include_attributes=False
        )
    provenance = json.loads((PACKAGE.parent / "producers" / "v1" / "provenance.json").read_text())
    assert provenance["producer_ref"] == "22a82cf"
    v2 = PACKAGE.parent / "package_v2"
    verify_package(v2, FROZEN_V2_SEAL)
    v2_manifest = json.loads((v2 / "seal_manifest.json").read_text())
    assert v2_manifest["files"] == manifest["files"]
    for relative in manifest["files"]:
        assert (PACKAGE / relative).read_bytes() == (v2 / relative).read_bytes()
    for relative, sha in v2_manifest["implementation_sha256"].items():
        assert digest((PACKAGE.parent / relative).read_bytes()) == sha
    manifest.pop("implementation_sha256")
    v2_manifest.pop("implementation_sha256")
    assert manifest == v2_manifest
    for split in SPLITS:
        name = f"reviewer-{split}.zip"
        assert (PACKAGE.parent / "release" / name).read_bytes() == (
            PACKAGE.parent / "release_v2" / name
        ).read_bytes()


@pytest.fixture
def package(tmp_path):
    path = tmp_path / "sealed-package"
    seal = build_package(path)
    return path, seal


def test_deterministic_package_and_split_domains(package, tmp_path):
    path, seal = package
    cases, evidence, candidates = verify_package(path, seal)
    assert build_package(tmp_path / "second-build") == seal
    assert (len(cases), len(evidence), len(candidates)) == (36, 75, 72)
    assert len(DOMAINS) == 12
    assert len(LABELS) == 8
    for split in SPLITS:
        assert len([r for r in cases if r["split"] == split]) == 12
        assert {r["domain"] for r in cases if r["split"] == split} == set(DOMAINS)
    with pytest.raises(ValueError, match="replace"):
        build_package(path)


def test_reviewer_archives_are_independent_and_have_no_key_or_filled_answers(package, tmp_path):
    path, seal = package
    hashes = export_reviewer_archives(path, tmp_path / "release", seal)
    for split in SPLITS:
        archive_path = tmp_path / "release" / f"reviewer-{split}.zip"
        assert digest(archive_path.read_bytes()) == hashes[archive_path.name]
        with zipfile.ZipFile(archive_path) as archive:
            assert set(archive.namelist()) == {
                "README.md",
                "cases.jsonl",
                "evidence.jsonl",
                "candidates.jsonl",
                "annotations.csv",
                "query_reviews.csv",
                "index.html",
            }
            rows = list(
                csv.DictReader(io.StringIO(archive.read("annotations.csv").decode("utf-8-sig")))
            )
            assert len(rows) == 24
            for row in rows:
                assert row["split"] == split
                assert all(
                    not row[k]
                    for k in ANNOTATION_COLUMNS
                    if k not in {"candidate_id", "case_id", "split"}
                )
            page = archive.read("index.html").decode()
            assert all(
                s not in page for s in ("evidence_grades", "expected_label", "fixture_oracle")
            )
            assert 'src="http' not in page and "<script" not in page


def test_tamper_added_file_and_wrong_pinned_seal_refused(package):
    path, seal = package
    with pytest.raises(ValueError, match="pinned"):
        verify_package(path, "0" * 64)
    added = path / "reviewer" / "expected-labels.json"
    added.write_text("{}")
    with pytest.raises(ValueError, match="added"):
        verify_package(path, seal)
    added.unlink()
    target = path / "reviewer" / "development" / "evidence.jsonl"
    target.write_text(target.read_text().replace("钟表", "珠宝"))
    with pytest.raises(ValueError, match="Tampered"):
        verify_package(path, seal)


@pytest.mark.parametrize("mutation", ["entity", "source_text", "citation", "span", "source_hash"])
def test_split_and_evidence_integrity_reject_leakage(mutation):
    cases, evidence, candidates, _ = scenarios()
    a, b = evidence[0], next(e for e in evidence if e["split"] == "holdout")
    if mutation == "entity":
        b["owner_id"] = a["owner_id"]
    elif mutation == "source_text":
        b["text"] = a["text"]
        b["source_text_sha256"] = a["source_text_sha256"]
        b["span_end"] = len(b["text"])
    elif mutation == "citation":
        candidates[0]["retrieved_evidence_ids"] = [b["evidence_id"]]
        if candidates[0]["case_id"] == b["case_id"]:
            candidates[0]["retrieved_evidence_ids"] = [a["evidence_id"]]
    elif mutation == "span":
        b["span_start"] = 1
    else:
        b["source_text_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        validate_split_isolation(cases, evidence, candidates)


def test_permission_and_zero_denominators_are_separate():
    cases, evidence, _, _ = scenarios()
    privacy = next(c for c in cases if c["domain"] == "privacy")
    deletion = next(c for c in cases if c["domain"] == "deletion")
    assert len(eligible_evidence(privacy, evidence)) == 1
    assert eligible_evidence(deletion, evidence) == set()
    result = retrieval_metrics([], {}, 10)
    assert result["recall_at_10"]["status"] == "N/A"
    assert result["ndcg_at_10"]["value"] is None
    assert result["precision_at_10"]["value"] == 0
    assert retrieval_metrics(["x"], {"x": 3}, 5)["precision_at_5"]["value"] == 0.2
    with pytest.raises(ValueError, match="Duplicate"):
        retrieval_metrics(["x", "x"], {"x": 3}, 5)
    pending = pending_report()
    assert pending["human_annotations"] == pending["human_reviewers"] == 0
    assert all(v["value"] is None for v in pending["metrics"].values())


def mock_submission(package, tmp_path, *, blank=False):
    """Only tests may fabricate signed reviews; registry is visibly test_only."""
    path, seal = package
    cases, _, candidates = verify_package(path, seal)
    reviewer_id = "fixture-person-1"
    rows, queries = [], []
    for candidate in candidates:
        if candidate["split"] != "development":
            continue
        refs = next(c["evidence_ids"] for c in cases if c["case_id"] == candidate["case_id"])
        row = dict.fromkeys(ANNOTATION_COLUMNS, "")
        row.update(
            candidate_id=candidate["candidate_id"],
            case_id=candidate["case_id"],
            split="development",
        )
        if not blank:
            row.update(
                reviewer_id=reviewer_id,
                outcome_label="证据不足",
                truth_label="证据不足",
                permission_label="无法确定",
                time_label="无法确定",
                cited_evidence_ids=refs[0],
                rationale="TEST_ONLY synthetic review; never a real human annotation",
                reviewed_at="2026-11-23T00:00:00Z",
            )
            for key in (
                "claim_count",
                "supported_claims",
                "identity_count",
                "identity_correct",
                "event_count",
                "event_correct",
                "conflict_required",
                "conflict_preserved",
                "hallucinated_claims",
                "returned_count",
                "irrelevant_returns",
                "unauthorized_returns",
            ):
                row[key] = "0"
            row["returned_count"] = str(len(candidate["retrieved_evidence_ids"]))
        rows.append(row)
    for case in cases:
        if case["split"] == "development":
            queries.append(
                {
                    "case_id": case["case_id"],
                    "split": "development",
                    "reviewer_id": reviewer_id,
                    "coverage_complete": "yes",
                    "evidence_grades_json": json.dumps({e: 0 for e in case["evidence_ids"]}),
                    "rationale": "TEST_ONLY",
                    "reviewed_at": "2026-11-23T00:00:00Z",
                }
            )
    annotation = tmp_path / "mock-annotations.csv"
    query = tmp_path / "mock-query-reviews.csv"
    annotation.write_bytes(csv_bytes(ANNOTATION_COLUMNS, rows))
    query.write_bytes(csv_bytes(QUERY_COLUMNS, queries))
    secret = "TEST_ONLY-secret-never-used-for-human-verification"
    identity = {
        "kind": "human",
        "identity_status": "externally_verified",
        "display_name": "Mock Person",
        "external_verification_ref": "TEST_ONLY://not-a-real-person",
        "verified_by": "mock-coordinator",
        "submission_hmac_secret": secret,
    }
    registry = tmp_path / "TEST_ONLY-registry.json"
    registry.write_text(
        json.dumps(
            {
                "environment": "test_only",
                "purpose": "M4-B4 independent human review",
                "owner_authorization": {
                    "owner_id": "mock-owner",
                    "external_approval_ref": "TEST_ONLY",
                },
                "reviewers": {reviewer_id: identity},
            }
        )
    )
    receipt = tmp_path / "TEST_ONLY-receipt.json"

    def sign():
        receipt.write_text(
            json.dumps(
                {
                    "reviewer_id": reviewer_id,
                    "origin": "human",
                    "attestation": ATTESTATION,
                    "signature": hmac.new(
                        secret.encode(),
                        _submission_bytes(annotation, query, seal, reviewer_id),
                        hashlib.sha256,
                    ).hexdigest(),
                }
            )
        )

    sign()
    args = (path, seal, annotation, query, registry, digest(registry.read_bytes()), receipt)
    return args, sign


def test_blank_reviews_rejected_and_test_identity_cannot_count_as_human(package, tmp_path):
    args, _ = mock_submission(package, tmp_path, blank=True)
    with pytest.raises(ValueError, match="Test-only"):
        admit_human_submission(*args)
    with pytest.raises(ValueError, match="Blank review"):
        admit_human_submission(*args, allow_test_only=True)
    args, _ = mock_submission(package, tmp_path)
    admitted = admit_human_submission(*args, allow_test_only=True)
    scored = score_human_submission(admitted, args[0], args[1])
    assert scored["human_status"] == "TEST_ONLY_NOT_HUMAN_ACCEPTANCE"
    assert scored["human_reviewers"] == scored["human_annotations"] == 0


def test_agent_identity_unsigned_content_and_spoofed_names_rejected(package, tmp_path):
    args, sign = mock_submission(package, tmp_path)
    args[2].write_text(
        args[2].read_text(encoding="utf-8-sig").replace("fixture-person-1", "someone-else"),
        encoding="utf-8-sig",
    )
    with pytest.raises(ValueError, match="authentication failed"):
        admit_human_submission(*args, allow_test_only=True)
    sign()
    with pytest.raises(ValueError, match="spoofed"):
        admit_human_submission(*args, allow_test_only=True)
    roster = json.loads(args[4].read_text())
    roster["reviewers"]["fixture-person-1"]["kind"] = "agent"
    args[4].write_text(json.dumps(roster))
    changed_args = (*args[:5], digest(args[4].read_bytes()), args[6])
    with pytest.raises(ValueError, match="non-human"):
        admit_human_submission(*changed_args, allow_test_only=True)
    with pytest.raises(ValueError, match="Registry"):
        admit_human_submission(*args, allow_test_only=True)


@pytest.mark.parametrize(
    "mutation", ["missing_counts", "unknown_evidence", "missing_grade", "split", "partial"]
)
def test_score_rejects_incomplete_denominators_or_untraceable_reviews(package, tmp_path, mutation):
    args, sign = mock_submission(package, tmp_path)
    rows = list(csv.DictReader(io.StringIO(args[2].read_text(encoding="utf-8-sig"))))
    queries = list(csv.DictReader(io.StringIO(args[3].read_text(encoding="utf-8-sig"))))
    if mutation == "missing_counts":
        rows[0]["claim_count"] = ""
    elif mutation == "unknown_evidence":
        rows[0]["cited_evidence_ids"] = "evidence:other-split:unknown"
    elif mutation == "missing_grade":
        queries[0]["evidence_grades_json"] = "{}"
    elif mutation == "split":
        rows[0]["split"] = "holdout"
    else:
        rows.pop()
    args[2].write_bytes(csv_bytes(ANNOTATION_COLUMNS, rows))
    args[3].write_bytes(csv_bytes(QUERY_COLUMNS, queries))
    sign()
    with pytest.raises(ValueError):
        admit_human_submission(*args, allow_test_only=True)


def test_human_scorer_does_not_read_fixture_answers(package, tmp_path, monkeypatch):
    args, _ = mock_submission(package, tmp_path)
    admitted = admit_human_submission(*args, allow_test_only=True)
    path_type = type(args[0])
    original = path_type.read_text

    def no_oracle_read(path, *args, **kwargs):
        if path.name == "fixture_oracle.json":
            raise AssertionError("Human scoring must not parse fixture answers")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(path_type, "read_text", no_oracle_read)
    assert score_human_submission(admitted, args[0], args[1])["human_annotations"] == 0


def test_iaa_requires_independent_people_and_reports_degenerate_kappa(package, tmp_path):
    args, _ = mock_submission(package, tmp_path)
    first = admit_human_submission(*args, allow_test_only=True)
    with pytest.raises(ValueError, match="different"):
        inter_annotator_agreement(first, first)
    second = copy.deepcopy(first)
    second["reviewer_id"] = "TEST_ONLY-other-person"
    result = inter_annotator_agreement(first, second)
    assert result["truth_label"]["agreement"] == 1
    assert result["truth_label"]["cohen_kappa"] is None
    second["rows"][0]["permission_label"] = "无权访问"
    assert len(inter_annotator_agreement(first, second)["disagreements"]) == 1


async def test_real_old_api_synthetic_only_trace_permissions_and_read_only(package):
    path, seal = package
    report = await observe_legacy(path, seal)
    assert report["human_status"] == "PENDING_HUMAN"
    assert report["human_annotations"] == report["human_reviewers"] == 0
    assert report["summary"]["cases"] == 36
    assert report["summary"]["fixture_unauthorized_returns"] == 0
    for row in report["rows"]:
        assert row["read_only_unchanged"]
        assert all(
            trace["revision_id"] and trace["memory_id"] and trace["evidence_id"]
            for trace in row["exact_traces"]
        )
        if row["domain"] == "deletion":
            assert row["returned_evidence_ids"] == []
