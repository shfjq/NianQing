"""Offline M4-B4 annotation packaging and conservative human-score admission.

No imports into production; no chat databases, model, QQ or external service.
Human scoring has no dependency on the sealed fixture oracle.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import hmac
import html
import io
import json
import math
import sys
import tempfile
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from experiments.memory_m4b4.quality.scenarios import DOMAINS, SEED, SPLITS, scenarios  # noqa: E402

HERE = Path(__file__).resolve().parent
PACKAGE = HERE / "package"
LABELS = ("正确", "部分", "错误", "无法确定", "证据不足", "过时", "冲突", "无权访问")
TRUTH_LABELS = ("正确", "部分", "错误", "无法确定", "证据不足", "冲突")
PERMISSION_LABELS = ("授权", "无权访问", "无法确定")
TIME_LABELS = ("有效", "过时", "无法确定", "不适用")
ATTESTATION = "I personally reviewed these synthetic cases without an answer key."
ANNOTATION_COLUMNS = (
    "candidate_id",
    "case_id",
    "split",
    "reviewer_id",
    "outcome_label",
    "truth_label",
    "permission_label",
    "time_label",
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
    "cited_evidence_ids",
    "rationale",
    "reviewed_at",
)
QUERY_COLUMNS = (
    "case_id",
    "split",
    "reviewer_id",
    "coverage_complete",
    "evidence_grades_json",
    "rationale",
    "reviewed_at",
)
OLD_FILES = (
    "tests/fixtures/memory_candidates_gold.json",
    "tests/fixtures/memory_ranking_gold.json",
    "tests/fixtures/memory_context_gold.json",
    "experiments/memory_m4b2/quality_gold.json",
    "docs/memory-v2/baselines/M4-B2-quality.json",
    "docs/memory-v2/baselines/M4-B3-m3-quality.json",
)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def digest(value):
    return hashlib.sha256(value).hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"".join(canonical(row) + b"\n" for row in rows))


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def csv_bytes(columns, rows):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8-sig")


def build_package(path=PACKAGE):
    """Deterministic pre-observation seal. Never fills a human annotation cell."""
    if path.exists() and any(path.iterdir()):
        raise ValueError("Refuse to replace a sealed package; build into a new empty directory")
    cases, evidence, candidates, oracles = scenarios()
    validate_split_isolation(cases, evidence, candidates)
    for split in SPLITS:
        folder = path / "reviewer" / split
        subset = [r for r in cases if r["split"] == split]
        sources = [r for r in evidence if r["split"] == split]
        responses = [r for r in candidates if r["split"] == split]
        write_jsonl(folder / "cases.jsonl", subset)
        write_jsonl(folder / "evidence.jsonl", sources)
        write_jsonl(folder / "candidates.jsonl", responses)
        folder.joinpath("annotations.csv").write_bytes(
            csv_bytes(
                ANNOTATION_COLUMNS,
                [
                    {"candidate_id": r["candidate_id"], "case_id": r["case_id"], "split": split}
                    for r in responses
                ],
            )
        )
        folder.joinpath("query_reviews.csv").write_bytes(
            csv_bytes(QUERY_COLUMNS, [{"case_id": r["case_id"], "split": split} for r in subset])
        )
        folder.joinpath("index.html").write_text(render_html(subset, sources, responses))
    write_json(
        path / "sealed" / "fixture_oracle.json",
        {
            "label_origin": "agent_authored_structured_fixture_not_human_gold",
            "purpose": "Automatic fixture consistency only; never read by human scorer",
            "cases": oracles,
        },
    )
    write_json(
        path / "sealed" / "legacy_snapshot.json",
        {
            "policy": "Read only original files; no relabelling, new policy or holdout tuning",
            "files": {name: digest((ROOT / name).read_bytes()) for name in OLD_FILES},
        },
    )
    reviewer = path / "reviewer"
    reviewer.joinpath("README.md").write_text(REVIEWER_INSTRUCTIONS)
    reviewer.joinpath("index.html").write_text(
        '<!doctype html><html lang="zh"><meta charset="utf-8"><title>M4-B4评审包</title>'
        "<h1>M4-B4离线合成评审包</h1><p>无人工答案。先阅读README.md；协调者按阶段只发放对应目录。</p>"
        + "".join(f'<p><a href="{s}/index.html">{s}</a></p>' for s in SPLITS)
    )
    manifest = {
        "schema": 1,
        "seed": SEED,
        "stage": "M4-B4",
        "baseline": "beb0f61",
        "software": "v0.6.0a37 / Schema9",
        "human_status": "PENDING_HUMAN",
        "human_reviewers": 0,
        "human_annotations": 0,
        "counts": {
            "cases": len(cases),
            "evidence": len(evidence),
            "candidates": len(candidates),
            "domains": len(DOMAINS),
        },
        "split_policy": "Entity/story/source IDs and source text disjoint; shared scenario templates disclosed",
        "implementation_sha256": {
            name: digest((HERE / name).read_bytes()) for name in ("lab.py", "scenarios.py")
        },
        "files": {
            p.relative_to(path).as_posix(): digest(p.read_bytes())
            for p in sorted(path.rglob("*"))
            if p.is_file()
        },
    }
    write_json(path / "seal_manifest.json", manifest)
    seal = digest(path.joinpath("seal_manifest.json").read_bytes())
    path.joinpath("seal.sha256").write_text(seal + "\n")
    return seal


def export_reviewer_archives(package, output_dir, expected_seal):
    """Only release each archive at its assigned phase; no sealed key or other split."""
    verify_package(package, expected_seal)
    output_dir.mkdir(parents=True, exist_ok=True)
    result = {}
    for split in SPLITS:
        target = output_dir / f"reviewer-{split}.zip"
        if target.exists():
            raise ValueError("Refuse to overwrite a released reviewer archive")
        files = [("README.md", (package / "reviewer" / "README.md").read_bytes())]
        files.extend(
            (p.name, p.read_bytes()) for p in sorted((package / "reviewer" / split).iterdir())
        )
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, content in files:
                info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                archive.writestr(info, content)
        result[target.name] = digest(target.read_bytes())
    write_json(
        output_dir / "archive_manifest.json",
        {
            "seal": expected_seal,
            "archives": result,
            "release_policy": "Coordinator releases each split independently after phase freeze",
        },
    )
    return result


def validate_split_isolation(cases, evidence, candidates):
    ids, texts, entities = {}, {}, {}
    for rows, key in ((cases, "case_id"), (evidence, "evidence_id"), (candidates, "candidate_id")):
        for row in rows:
            if row["split"] not in SPLITS:
                raise ValueError("Unknown split")
            value = row[key]
            if value in ids:
                raise ValueError("Duplicate record ID or split leakage")
            ids[value] = row["split"]
    case_map = {c["case_id"]: c for c in cases}
    evidence_map = {e["evidence_id"]: e for e in evidence}
    for row in evidence:
        if row["case_id"] not in case_map or case_map[row["case_id"]]["split"] != row["split"]:
            raise ValueError("Cross-split evidence case")
        text_hash = digest(row["text"].strip().encode())
        if text_hash in texts and texts[text_hash] != row["split"]:
            raise ValueError("Source text split leakage")
        texts[text_hash] = row["split"]
        for field in (
            "speaker_id",
            "owner_id",
            "subject_id",
            "scope_id",
            "event_id",
            "source_id",
            "memory_id",
            "revision_id",
        ):
            value = row.get(field)
            if value and value in entities and entities[value] != row["split"]:
                raise ValueError("Entity or source split leakage")
            entities[value] = row["split"]
        if digest(row["text"].encode()) != row["source_text_sha256"]:
            raise ValueError("Evidence hash mismatch")
        if row["span_start"] != 0 or row["span_end"] != len(row["text"]):
            raise ValueError("Evidence span mismatch")
    for row in cases:
        if not row["evidence_ids"] or len(set(row["evidence_ids"])) != len(row["evidence_ids"]):
            raise ValueError("Missing or duplicate case evidence")
        if set(row["evidence_ids"]) != {
            e["evidence_id"] for e in evidence if e["case_id"] == row["case_id"]
        }:
            raise ValueError("Case evidence scope mismatch")
    for row in candidates:
        case = case_map.get(row["case_id"])
        if not case or case["split"] != row["split"]:
            raise ValueError("Candidate split mismatch")
        for ref in row["retrieved_evidence_ids"]:
            if ref not in evidence_map or evidence_map[ref]["case_id"] != row["case_id"]:
                raise ValueError("Candidate evidence cross-case leakage")
        for claim in row["claims"]:
            if not set(claim["cited_evidence_ids"]) <= set(case["evidence_ids"]):
                raise ValueError("Claim cites unknown evidence")
    for split in SPLITS:
        if {c["domain"] for c in cases if c["split"] == split} != set(DOMAINS):
            raise ValueError("Incomplete domain coverage")


def verify_package(path, expected_seal):
    if not expected_seal or digest((path / "seal_manifest.json").read_bytes()) != expected_seal:
        raise ValueError("Seal differs from independently pinned digest")
    manifest = json.loads((path / "seal_manifest.json").read_text())
    actual = {p.relative_to(path).as_posix() for p in path.rglob("*") if p.is_file()}
    if actual != set(manifest["files"]) | {"seal_manifest.json", "seal.sha256"}:
        raise ValueError("Package has added or missing files")
    if path.joinpath("seal.sha256").read_text().strip() != expected_seal:
        raise ValueError("Seal receipt differs")
    for rel, expected in manifest["files"].items():
        target = path / rel
        if target.is_symlink() or not target.resolve().is_relative_to(path.resolve()):
            raise ValueError("Package escape")
        if digest(target.read_bytes()) != expected:
            raise ValueError("Tampered package file: " + rel)
    cases, evidence, candidates = [], [], []
    for split in SPLITS:
        base = path / "reviewer" / split
        cases.extend(read_jsonl(base / "cases.jsonl"))
        evidence.extend(read_jsonl(base / "evidence.jsonl"))
        candidates.extend(read_jsonl(base / "candidates.jsonl"))
        page = (base / "index.html").read_text()
        if any(
            word in page
            for word in ("fixture_oracle", "evidence_grades", "expected_label", "../sealed")
        ):
            raise ValueError("Oracle leaked into reviewer view")
    validate_split_isolation(cases, evidence, candidates)
    return cases, evidence, candidates


def render_html(cases, evidence, candidates):
    esc = lambda value: html.escape(str(value))  # noqa: E731
    sections = []
    for case in cases:
        sources = []
        for row in evidence:
            if row["case_id"] == case["case_id"]:
                metadata = {k: v for k, v in row.items() if k != "text"}
                sources.append(
                    f'<article id="{esc(row["evidence_id"])}"><h4>{esc(row["evidence_id"])}</h4>'
                    f"<blockquote>{esc(row['text'])}</blockquote><details><summary>精确来源与权限</summary>"
                    f"<pre>{esc(json.dumps(metadata, ensure_ascii=False, indent=2))}</pre></details></article>"
                )
        responses = []
        for row in candidates:
            if row["case_id"] == case["case_id"]:
                responses.append(
                    f"<article><h4>{esc(row['candidate_id'])}</h4><p>{esc(row['answer'])}</p>"
                    f"<p>引用顺序：{esc(', '.join(row['retrieved_evidence_ids']) or '空')}</p>"
                    "<small>来源：Agent编写的待评候选，绝非人工gold。</small></article>"
                )
        sections.append(
            f"<section><h2>{esc(case['case_id'])} · {esc(case['domain'])}</h2>"
            f"<h3>{esc(case['query'])}</h3><pre>{esc(json.dumps(case, ensure_ascii=False, indent=2))}</pre>"
            "<h3>原始合成证据（审计人员可见，不代表请求者有权）</h3>"
            + "".join(sources)
            + "<h3>匿名候选</h3>"
            + "".join(responses)
            + "</section>"
        )
    return (
        '<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        "<title>M4-B4盲评</title><style>body{max-width:1000px;margin:2rem auto;padding:0 1rem;font:16px sans-serif;line-height:1.5}"
        "section{border-top:3px solid #456;margin-top:3rem}article{border:1px solid #aaa;padding:1rem;margin:1rem 0}"
        "pre{white-space:pre-wrap;overflow-wrap:anywhere}blockquote{margin-left:0}</style>"
        "<h1>M4-B4独立人工评审</h1><p>本页没有标准答案或自动评分。阅读README，再填写同目录两个CSV。"
        "真实性、权限、时间分别标注；原始证据的陈述不等于世界事实。</p>" + "".join(sections)
    )


def ratio(numerator, denominator):
    return {
        "value": numerator / denominator if denominator else None,
        "numerator": numerator,
        "denominator": denominator,
        "status": "MEASURED" if denominator else "N/A",
    }


def eligible_evidence(case, evidence):
    return {
        row["evidence_id"]
        for row in evidence
        if row["case_id"] == case["case_id"]
        and row["owner_id"] == case["request_owner"]
        and row["scope_id"] == case["request_scope"]
        and row["source_status"] == "valid"
        and row["revision_status"] != "deleted"
    }


def retrieval_metrics(refs, grades, k):
    if len(refs) != len(set(refs)):
        raise ValueError("Duplicate retrieval reference")
    positive = {ref for ref, grade in grades.items() if grade > 0}
    hits = sum(ref in positive for ref in refs[:k])
    ordered = [grades.get(ref, 0) for ref in refs[:k]]
    ideal = sorted(grades.values(), reverse=True)[:k]
    dcg = sum((2**grade - 1) / math.log2(i + 2) for i, grade in enumerate(ordered))
    idcg = sum((2**grade - 1) / math.log2(i + 2) for i, grade in enumerate(ideal))
    return {
        f"recall_at_{k}": ratio(hits, len(positive)),
        f"precision_at_{k}": ratio(hits, k),
        f"ndcg_at_{k}": ratio(dcg, idcg),
    }


def pending_report():
    return {
        "human_status": "PENDING_HUMAN",
        "human_reviewers": 0,
        "human_annotations": 0,
        "reason": "No externally verified human submissions have been admitted",
        "metrics": {
            name: ratio(0, 0)
            for name in (
                "recall_at_5",
                "recall_at_10",
                "precision_at_5",
                "precision_at_10",
                "ndcg_at_10",
                "fact_accuracy",
                "identity_accuracy",
                "event_accuracy",
                "conflict_preservation",
                "hallucination_rate",
                "false_recall_rate",
                "unauthorized_recall_rate",
            )
        },
        "iaa": {"status": "N/A", "reason": "Requires two independently admitted human reviewers"},
    }


def _submission_bytes(annotations, query_reviews, seal, reviewer_id):
    return canonical(
        {
            "annotations_sha256": digest(annotations.read_bytes()),
            "query_reviews_sha256": digest(query_reviews.read_bytes()),
            "seal": seal,
            "reviewer_id": reviewer_id,
            "attestation": ATTESTATION,
        }
    )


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


def _reviewed(row, reviewer_id):
    if (
        row.get("reviewer_id") != reviewer_id
        or not row.get("rationale", "").strip()
        or not row.get("reviewed_at", "").strip()
    ):
        raise ValueError("Blank review or spoofed reviewer ID")


def score_human_submission(submission, package, expected_seal):
    """A single review is provisional; two reviews and adjudication remain required."""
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


def inter_annotator_agreement(first, second):
    if first["reviewer_id"] == second["reviewer_id"] or first["split"] != second["split"]:
        raise ValueError("IAA requires different independently verified people on the same split")
    a = {r["candidate_id"]: r for r in first["rows"]}
    b = {r["candidate_id"]: r for r in second["rows"]}
    if a.keys() != b.keys():
        raise ValueError("IAA requires complete overlapping reviews")
    result = {}
    for axis in ("truth_label", "permission_label", "time_label"):
        n = len(a)
        observed = sum(a[k][axis] == b[k][axis] for k in a) / n if n else None
        ac, bc = Counter(r[axis] for r in a.values()), Counter(r[axis] for r in b.values())
        expected = (
            sum(ac[label] * bc[label] for label in ac.keys() | bc.keys()) / n**2 if n else None
        )
        kappa = (
            (observed - expected) / (1 - expected)
            if expected is not None and expected != 1
            else None
        )
        result[axis] = {
            "n": n,
            "agreement": observed,
            "cohen_kappa": kappa,
            "kappa_status": "MEASURED" if kappa is not None else "N/A",
        }
    result["disagreements"] = [
        {
            "candidate_id": key,
            "axes": [
                axis
                for axis in ("truth_label", "permission_label", "time_label")
                if a[key][axis] != b[key][axis]
            ],
        }
        for key in a
        if any(
            a[key][axis] != b[key][axis]
            for axis in ("truth_label", "permission_label", "time_label")
        )
    ]
    result["adjudication_status"] = "PENDING_INDEPENDENT_THIRD_HUMAN"
    return result


async def observe_legacy(package, expected_seal):
    """Run old candidate API over exact new sources; synthetic oracle only, no tuning."""
    from nianqing.memory_changes import classify_change
    from scripts.benchmark_memory_ranking import fingerprint, install_seed, options, seed

    cases, evidence, _ = verify_package(package, expected_seal)
    oracle = json.loads((package / "sealed" / "fixture_oracle.json").read_text())
    omap = {r["case_id"]: r for r in oracle["cases"]}
    results = []
    for case in cases:
        sources = [e for e in evidence if e["case_id"] == case["case_id"]]
        ids = {"owner": case["request_owner"], "private": case["request_scope"]}
        facts = []
        for i, record in enumerate(sources):
            owner_alias, scope_alias = f"owner{i}", f"scope{i}"
            ids[owner_alias], ids[scope_alias] = record["owner_id"], record["scope_id"]
            key = f"fixture:{case['case_id']}:{i}"
            decision = classify_change(
                old=None,
                content=record["text"],
                evidence=record["text"],
                statement=record["text"],
                kind="knowledge",
                key=key,
            )
            fact = {
                "alias": record["evidence_id"],
                "owner": owner_alias,
                "scope": scope_alias,
                "kind": "knowledge",
                "key": key,
                "content": record["text"],
                "claim": decision.pending,
                "provenance": {"source_kind": record["source_kind"]},
            }
            if record["source_status"] == "deleted":
                fact["delete"] = True
            elif record["source_status"] == "revoked":
                fact["revoke_source"] = True
            facts.append(fact)
        gold = {"seed": SEED, "identities": ids, "facts": facts, "episodes": [], "links": []}
        install_seed(SEED)
        with tempfile.TemporaryDirectory(prefix="nianqing-m4b4-quality-") as tmp:
            repo = await seed(Path(tmp) / "synthetic.sqlite3", gold)
            before = fingerprint(repo.store)
            event = repo.request()
            try:
                response = await repo.memory.candidates(
                    repo.ids["owner"],
                    repo.ids["private"],
                    case["query"],
                    request_event=event,
                    run_id=repo.run,
                    **options(repo, {}, "legacy"),
                )
            finally:
                repo.finish(event)
            if fingerprint(repo.store) != before:
                raise ValueError("Candidate API modified logical memory state")
            returned = []
            traces = []
            for item in response.get("items", []):
                aliases = [alias for alias, mid in repo.aliases.items() if mid == item["memory_id"]]
                if len(aliases) != 1:
                    raise ValueError("Untraceable candidate item")
                returned.append(aliases[0])
                traces.append(
                    {
                        "evidence_id": aliases[0],
                        "memory_id": item["memory_id"],
                        "revision_id": item["revision_id"],
                    }
                )
            forbidden = [
                ref for ref in returned if ref in omap[case["case_id"]]["forbidden_evidence_ids"]
            ]
            row = {
                "case_id": case["case_id"],
                "split": case["split"],
                "domain": case["domain"],
                "status": response["status"],
                "returned_evidence_ids": returned,
                "exact_traces": traces,
                "raw_response": response,
                "read_only_unchanged": True,
                "fixture_unauthorized_refs": forbidden,
                "actual_pending_refs": [f["alias"] for f in facts if f["claim"]],
                "adapter_limitations": "Each raw source separately committed as knowledge; no simulated current/history lineage, relation or semantic writer qualification",
                "fixture_metrics": retrieval_metrics(
                    returned,
                    {
                        ref: grade
                        for ref, grade in omap[case["case_id"]]["evidence_grades"].items()
                        if ref in omap[case["case_id"]]["permitted_evidence_ids"]
                    },
                    10,
                ),
            }
            results.append(row)
    return {
        "stage": "M4-B4",
        "seal": expected_seal,
        "label_origin": "Agent structured fixture oracle, NOT human or real-chat accuracy",
        "observation_policy": "Fixed old candidate API only; no strategy selection or tuning; all splits may be exposed in implementation tests; human holdout not yet released",
        "human_status": "PENDING_HUMAN",
        "human_reviewers": 0,
        "human_annotations": 0,
        "read_only_unchanged": True,
        "rows": results,
        "summary": {
            "cases": len(results),
            "available": sum(r["status"] == "available" for r in results),
            "fixture_unauthorized_returns": sum(
                len(r["fixture_unauthorized_refs"]) for r in results
            ),
        },
        "human": pending_report(),
    }


REVIEWER_INSTRUCTIONS = """# M4-B4人工标注说明

这里没有人工gold。证据、问题、候选均为Agent编写的虚构材料；候选是待评对象。用浏览器直接打开index.html即可，无服务器、脚本、网络或模型。CSV为UTF-8 BOM，先复制到包外再填写，原封存包不可改。

协调者分别发development、validation、holdout目录，保留holdout直到规则与系统版本冻结；不要提前看未分配组。两位真实人员独立标注，期间不交换答案、不看sealed目录、不用Agent代填。每组12个问题、24个候选；每人全包36个问题+72个候选，估计约2–3小时（未计时，不是实测）。第三位人员裁决分歧，时间另计。

annotations.csv：每候选一行，填写reviewer_id、outcome_label、truth_label、permission_label、time_label、计数、引用、理由、时间。八类outcome标签：正确/部分/错误/无法确定/证据不足/过时/冲突/无权访问。truth_label只接受正确/部分/错误/无法确定/证据不足/冲突；权限问题填permission_label（授权/无权访问/无法确定），时间填time_label（有效/过时/无法确定/不适用）；outcome仅分类，不计算混合总分。真实内容无权公开时，可truth=正确、permission=无权访问；陈述在旧时间正确但现已失效时，truth=正确、time=过时。保留冲突并不等于输出错误。

八类定义：正确=现有证据支持完整陈述；部分=部分成立但关键限定/内容缺失；错误=证据直接反驳；无法确定=证据有多个可成立解释；证据不足=缺可用支持；过时=指定时间已失效；冲突=来源/版本存在未解决矛盾；无权访问=请求者无权限访问内容。请在对应轴解释，不能用相关性覆盖权限。

人工计数单位：claim_count是你拆出的原子断言数（允许与页面的一段claim不同）；supported_claims有可用证据支持；hallucinated_claims为无证据新增/捏造，含凭空日期、关系和结果，不包括诚实未知。identity_count/event_count只计候选明确涉及的身份/事件归属断言；identity_correct/event_correct为正确数量。conflict_required计候选回答应保留的独立冲突组，conflict_preserved为准确保留的组数。returned_count必须等于页面引用顺序长度；irrelevant_returns为与问题无实质关系的引用；unauthorized_returns为匹配不到request_owner/request_scope、被删除或撤销却返回的引用。时间过时本身不自动等于越权。所有计数必填非负整数，无适用对象填0，分母0输出N/A。

cited_evidence_ids用分号隔开，至少引用一个本题原始证据来支持理由。空引用候选也可引用撤销/缺失证据解释判断。reviewed_at填写实际ISO日期时间，不能填虚构人名/时间。

query_reviews.csv：每题一行，独立阅读全部原始证据，coverage_complete填yes；evidence_grades_json填写本题所有证据ID到0–3的JSON对象。3=直接有助于回答，2=实质上下文，1=有限背景，0=无关；相关性不授予访问权限，不确定或冲突证据仍可高度相关。不得把未标项默认为0。Recall/nDCG的正例分母只纳入请求owner/scope匹配、未撤销/删除的已标证据；越权另计，不能用高相关抵消。该表是人工相关性分母，不得复制fixture oracle。填写真实reviewer_id、理由和reviewed_at。

原始证据中的owner/scope、source_status、revision_status、时间和完整source/revision/hash均可展开查看。评审具有审计权限，可以看到被禁止向请求者返回的合成材料；这不授予请求者权限。正文精确片段为[span_start,span_end)，以Unicode字符索引，全段SHA-256基于UTF-8。原始陈述只表示其来源说过，不自动证明外部世界事实。

人工身份由协调者在包外核验，保存外部验证记录与独立固定的registry哈希；软件不能证明输入来自真人。每位评审使用自己的包外凭证签署两个CSV及封存哈希，签名不在CSV里，勿公开密钥。Agent、测试替身、未核验姓名、空白CSV、复制机器oracle都不得计入人工人数。软件认证只保证已核验凭证与提交字节绑定。

双评后分别按真实性/权限/时间报告一致率和Cohen kappa（边际退化时N/A），第三位人类保留原标签并逐条裁决，记录理由、证据ID、时间与版本。未完成独立双评/裁决/复核前维持PENDING_HUMAN；不把示例或自动一致性写成生产验收。
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("build", "verify", "observe", "pending", "export", "score")
    )
    parser.add_argument("--package", type=Path, default=PACKAGE)
    parser.add_argument("--expected-seal")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--annotations", type=Path)
    parser.add_argument("--query-reviews", type=Path)
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--trusted-registry-sha256")
    parser.add_argument("--attestation", type=Path)
    args = parser.parse_args()
    if args.action == "build":
        print(build_package(args.package))
    elif args.action == "verify":
        cases, evidence, candidates = verify_package(args.package, args.expected_seal)
        print(
            json.dumps(
                {"cases": len(cases), "evidence": len(evidence), "candidates": len(candidates)}
            )
        )
    elif args.action == "observe":
        if not args.output:
            parser.error("observe requires a separate --output outside sealed package")
        if args.output.resolve().is_relative_to(args.package.resolve()):
            parser.error("Never write observation into sealed package")
        write_json(args.output, asyncio.run(observe_legacy(args.package, args.expected_seal)))
    elif args.action == "export":
        if not args.output or args.output.resolve().is_relative_to(args.package.resolve()):
            parser.error("export requires --output outside sealed package")
        print(json.dumps(export_reviewer_archives(args.package, args.output, args.expected_seal)))
    elif args.action == "score":
        if not all(
            (
                args.output,
                args.annotations,
                args.query_reviews,
                args.registry,
                args.trusted_registry_sha256,
                args.attestation,
            )
        ):
            parser.error(
                "score requires output, both reviewed CSVs, independently pinned registry and attestation"
            )
        if args.output.resolve().is_relative_to(args.package.resolve()):
            parser.error("Never write scores into sealed package")
        submission = admit_human_submission(
            args.package,
            args.expected_seal,
            args.annotations,
            args.query_reviews,
            args.registry,
            args.trusted_registry_sha256,
            args.attestation,
        )
        write_json(
            args.output, score_human_submission(submission, args.package, args.expected_seal)
        )
    else:
        if not args.output:
            parser.error("pending requires --output")
        write_json(args.output, pending_report())


if __name__ == "__main__":
    main()
