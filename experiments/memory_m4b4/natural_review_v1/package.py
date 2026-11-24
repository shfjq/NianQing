"""Strict file and reference verification for the development-only new corpus."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from experiments.memory_m4b4.quality.scenarios import DOMAINS

HERE = Path(__file__).resolve().parent
PACKAGE = HERE / "package"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify_package(path, expected_seal):
    path = Path(path)
    if not expected_seal or digest((path / "seal_manifest.json").read_bytes()) != expected_seal:
        raise ValueError("Seal differs from independently pinned digest")
    manifest = json.loads((path / "seal_manifest.json").read_text())
    if manifest.get("dataset") != "nq-natural-zh-v1" or manifest.get("released_splits") != [
        "development"
    ]:
        raise ValueError("Only the new development release is supported")
    actual = {p.relative_to(path).as_posix() for p in path.rglob("*") if p.is_file()}
    if actual != set(manifest["files"]) | {"seal_manifest.json", "seal.sha256"}:
        raise ValueError("Package has added or missing files")
    if path.joinpath("seal.sha256").read_text().strip() != expected_seal:
        raise ValueError("Seal receipt differs")
    for rel, sha in manifest["files"].items():
        p = path / rel
        if (
            p.is_symlink()
            or not p.resolve().is_relative_to(path.resolve())
            or digest(p.read_bytes()) != sha
        ):
            raise ValueError("Tampered or escaping package file: " + rel)
    base = path / "reviewer" / "development"
    cases, evidence, candidates = (
        [json.loads(line) for line in (base / name).read_text().splitlines()]
        for name in ("cases.jsonl", "evidence.jsonl", "candidates.jsonl")
    )
    if (len(cases), len(evidence), len(candidates)) != (12, 34, 24):
        raise ValueError("Natural corpus count mismatch")
    if {c["domain"] for c in cases} != set(DOMAINS):
        raise ValueError("Incomplete domain coverage")
    seen = set()
    for rows, field in (
        (cases, "case_id"),
        (evidence, "evidence_id"),
        (candidates, "candidate_id"),
    ):
        for r in rows:
            if r["split"] != "development" or r[field] in seen:
                raise ValueError("Duplicate or unreleased record")
            seen.add(r[field])
    cmap = {c["case_id"]: c for c in cases}
    emap = {e["evidence_id"]: e for e in evidence}
    revisions = set()
    for e in evidence:
        c = cmap[e["case_id"]]
        if (
            e["evidence_id"] not in c["evidence_ids"]
            or digest(e["text"].encode()) != e["source_text_sha256"]
            or (e["span_start"], e["span_end"]) != (0, len(e["text"]))
        ):
            raise ValueError("Evidence body or reference mismatch")
        if e["revision_id"] in revisions:
            raise ValueError("Duplicate exact revision")
        revisions.add(e["revision_id"])
        if (
            not all(
                e[k] in c["display"]["people"] for k in ("owner_id", "speaker_id", "subject_id")
            )
            or e["scope_id"] not in c["display"]["scopes"]
        ):
            raise ValueError("Unknown person or scene")
        for ref in e["depends_on"]:
            if ref not in c["evidence_ids"] or ref == e["evidence_id"]:
                raise ValueError("Invalid evidence dependency")
    for c in cases:
        if set(c["evidence_ids"]) != {
            e["evidence_id"] for e in evidence if e["case_id"] == c["case_id"]
        } or len(c["evidence_ids"]) != len(set(c["evidence_ids"])):
            raise ValueError("Case evidence scope mismatch")
    for candidate in candidates:
        refs = candidate["retrieved_evidence_ids"]
        if len(refs) != len(set(refs)) or not set(refs) <= set(
            cmap[candidate["case_id"]]["evidence_ids"]
        ):
            raise ValueError("Cross-case or duplicate citation")
        for claim in candidate["claims"]:
            if not set(claim["cited_evidence_ids"]) <= set(refs):
                raise ValueError("Unbound claim source")
        # Every citation resolves to an exact source/revision row in this sealed corpus.
        if any(not emap[ref]["revision_id"] or not emap[ref]["source_revision"] for ref in refs):
            raise ValueError("Missing exact evidence version")
    return cases, evidence, candidates
