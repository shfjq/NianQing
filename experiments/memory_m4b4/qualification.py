"""Read-only evidence checks for M4-B4; never grants production permission.

An artifact hash establishes integrity, not human identity, model understanding,
Windows execution, physical durability or trustworthy freshness. Those claims
remain subject to the independent review described in the accompanying report.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path, PurePosixPath

DOMAINS = (
    "performance",
    "memory_quality",
    "model_understanding",
    "privacy",
    "recovery",
    "windows",
    "portable",
    "architecture",
)
STATUSES = {"QUALIFIED", "PARTIAL", "NOT_QUALIFIED", "NOT_RUN", "NOT_VERIFIED", "PENDING_HUMAN"}
EXTERNAL_SCOPES = {
    "memory_quality": "independent_human_review",
    "model_understanding": "authorized_real_model",
    "windows": "actual_windows",
    "portable": "physical_ssd",
}
MAX_ARTIFACT_BYTES = 64 * 1024 * 1024


def digest(path: Path) -> str:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_ARTIFACT_BYTES:
        raise ValueError("Missing or oversized evidence artifact")
    result = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            result.update(block)
    return result.hexdigest()


def artifact(root: Path, relative: str, expected: str) -> dict:
    """Only a file in this report's repository may be cited; never fetch URLs."""
    if not isinstance(relative, str) or not isinstance(expected, str):
        raise ValueError("Invalid evidence reference")
    name = PurePosixPath(relative)
    if name.is_absolute() or ".." in name.parts or not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("Invalid evidence path or hash")
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()) or digest(path) != expected:
        raise ValueError("Evidence outside report or changed since measurement")
    return {"path": relative, "sha256": expected}


def protected(name: str) -> bool:
    return (
        name.startswith(("nianqing/", "tests/", "experiments/"))
        or name.startswith("docs/memory-v2/trusted-checkpoint-")
        or name.startswith("docs/memory-v2/baselines/")
        or name
        in {
            "main.py",
            "metadata.yaml",
            "pyproject.toml",
            "uv.lock",
            "_conf_schema.json",
            ".github/workflows/tests.yml",
        }
    )


def frozen_baseline(root: Path, commit: str) -> dict:
    """Compare original artifacts with immutable Git objects, not a guessed head."""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("A complete baseline commit is required")
    names = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", commit], cwd=root, text=True
    ).splitlines()
    before = {}
    for name in names:
        if protected(name):
            content = subprocess.check_output(["git", "show", f"{commit}:{name}"], cwd=root)
            before[name] = hashlib.sha256(content).hexdigest()
    if not before or "nianqing/storage.py" not in before:
        raise ValueError("Incomplete baseline repository")
    changed = [
        name
        for name, expected in before.items()
        if not (root / name).is_file() or digest(root / name) != expected
    ]
    # A new production source is prohibited too, even if it is untracked.
    added = [
        p.relative_to(root).as_posix()
        for p in (root / "nianqing").rglob("*")
        if p.is_file()
        and p.suffix in {".py", ".json", ".yaml", ".toml"}
        and p.relative_to(root).as_posix() not in before
    ]
    return {
        "baseline_commit": commit,
        "protected_hashes": before,
        "changed": changed,
        "new_production_files": added,
        "unchanged": not changed and not added,
    }


def evaluate(root: Path, report: dict) -> dict:
    """Validate evidence declarations; a passing declaration still needs review."""
    if (
        not isinstance(report, dict)
        or type(report.get("format")) is not int
        or report.get("format") != 1
        or report.get("stage") != "M4-B4"
        or report.get("schema") != 9
        or report.get("production_changes") is not False
        or report.get("production_flags")
        != {"fusion": False, "rank": False, "compact": False, "formal_restore": False}
        or any(type(v) is not bool for v in report.get("production_flags", {}).values())
    ):
        raise ValueError("Wrong stage or prohibited production policy")
    rows = report.get("domains")
    if (
        not isinstance(rows, list)
        or len(rows) != len(DOMAINS)
        or any(not isinstance(r, dict) for r in rows)
    ):
        raise ValueError("All eight domains are required")
    if {r.get("domain") for r in rows} != set(DOMAINS):
        raise ValueError("Duplicate, missing or unknown assessment domain")
    checked = []
    for row in rows:
        if (
            row.get("status") not in STATUSES
            or not isinstance(row.get("criteria"), list)
            or not 1 <= len(row["criteria"]) <= 64
            or any(not isinstance(c, str) or not c.strip() for c in row["criteria"])
        ):
            raise ValueError("Explicit domain status and criteria are required")
        evidence = row.get("evidence")
        if (
            not isinstance(evidence, list)
            or not 1 <= len(evidence) <= 16
            or any(not isinstance(e, dict) or set(e) != {"path", "sha256"} for e in evidence)
        ):
            raise ValueError("Even a NOT_RUN assessment must cite its plan or limitation")
        refs = [artifact(root, e["path"], e["sha256"]) for e in evidence]
        if row["status"] == "QUALIFIED":
            scope = EXTERNAL_SCOPES.get(row["domain"])
            if scope and scope not in row.get("observed_scopes", []):
                raise ValueError("Synthetic or agent-authored data cannot pass external gates")
            if row.get("unresolved") or row.get("censored_samples", 0):
                raise ValueError("Unresolved or censored evidence cannot qualify")
        checked.append({"domain": row["domain"], "status": row["status"], "evidence": refs})
    ready = all(row["status"] == "QUALIFIED" for row in rows)
    return {
        "stage": "M4-B4",
        "evidence_integrity_checked": True,
        "real_world_claims_independently_authenticated_by_this_tool": False,
        "assessment": "REVIEW_REQUIRED" if ready else "NOT_QUALIFIED",
        "production_enable_authorized": False,
        "automatic_migration_authorized": False,
        "domains": checked,
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    repository = Path(__file__).resolve().parents[2]
    result = evaluate(repository, json.loads(args.report.read_text()))
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
