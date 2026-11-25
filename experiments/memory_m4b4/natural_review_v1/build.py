"""Build only a new natural-Chinese development package and offline reviewer ZIP."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from experiments.memory_m4b4.natural_review_v1.materials import PREFIX, SEED, dataset
from experiments.memory_m4b4.natural_review_v1.package import digest, verify_package
from experiments.memory_m4b4.quality.lab import (
    ANNOTATION_COLUMNS,
    QUERY_COLUMNS,
    canonical,
    csv_bytes,
)

HERE = Path(__file__).resolve().parent
# These files gained an administrative hold after the original edition was sealed.
# The manifest still identifies the producer revisions that shipped that edition.
FROZEN_PRODUCERS = {
    "admission.py": "379964f0152949bf939b1c913a06d242668b2760290e1ca79ccdd4a96770509b",
    "build.py": "c7a4685e5d7988d2f2b5a92d5341dce671eab9a7dabbbf1ec525a5989a011d5a",
}
FILES = (
    "cases.jsonl",
    "evidence.jsonl",
    "candidates.jsonl",
    "annotations.csv",
    "query_reviews.csv",
)


def build(package=None, release=None):
    package = Path(package or HERE / "package")
    release = Path(release or HERE / "release")
    forbidden = (HERE.parent / "quality", HERE.parent / "reviewer_ui_v1")
    for path in (package, release):
        if any(path.resolve().is_relative_to(p.resolve()) for p in forbidden):
            raise ValueError("Never overwrite an old sealed corpus or interface")
    cases, evidence, candidates, notes = dataset()
    base = package / "reviewer" / "development"
    base.mkdir(parents=True, exist_ok=True)
    for name, rows in (
        ("cases.jsonl", cases),
        ("evidence.jsonl", evidence),
        ("candidates.jsonl", candidates),
    ):
        (base / name).write_bytes(b"".join(canonical(r) + b"\n" for r in rows))
    (base / "annotations.csv").write_bytes(
        csv_bytes(
            ANNOTATION_COLUMNS,
            [
                {"candidate_id": r["candidate_id"], "case_id": r["case_id"], "split": "development"}
                for r in candidates
            ],
        )
    )
    (base / "query_reviews.csv").write_bytes(
        csv_bytes(QUERY_COLUMNS, [{"case_id": r["case_id"], "split": "development"} for r in cases])
    )
    readme = (HERE / "使用说明.md").read_bytes()
    (base / "使用说明.md").write_bytes(readme)
    (package / "sealed").mkdir(exist_ok=True)
    (package / "sealed" / "author_intent_not_human_gold.json").write_bytes(
        canonical(
            {
                "notice": "Agent-authored design intent, not independent human labels; never distribute to reviewers",
                "notes": notes,
            }
        )
        + b"\n"
    )
    manifest = {
        "dataset": PREFIX,
        "version": 1,
        "released_splits": ["development"],
        "deferred_splits": ["validation", "holdout"],
        "counts": {"cases": len(cases), "evidence": len(evidence), "candidates": len(candidates)},
        "seed": SEED,
        "human_status": "PENDING_HUMAN",
        "human_reviewers": 0,
        "human_annotations": 0,
        "files": {
            p.relative_to(package).as_posix(): digest(p.read_bytes())
            for p in sorted(package.rglob("*"))
            if p.is_file() and p.name not in {"seal_manifest.json", "seal.sha256"}
        },
        "producer_sha256": {
            **FROZEN_PRODUCERS,
            **{name: digest((HERE / name).read_bytes()) for name in ("materials.py", "package.py")},
        },
    }
    raw_manifest = canonical(manifest) + b"\n"
    (package / "seal_manifest.json").write_bytes(raw_manifest)
    seal = digest(raw_manifest)
    (package / "seal.sha256").write_text(seal + "\n")
    verify_package(package, seal)
    payload = {
        "ui_version": 2,
        "dataset": PREFIX,
        "split": "development",
        "seal": seal,
        "manifest": raw_manifest.decode(),
        "files": {name: (base / name).read_bytes().decode() for name in FILES},
        "annotation_columns": ANNOTATION_COLUMNS,
        "query_columns": QUERY_COLUMNS,
    }
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    script = (HERE / "app.js").read_text().replace("__PINNED_NATURAL_SEAL__", seal)
    page = (
        (HERE / "template.html")
        .read_text()
        .replace("/*__DATA__*/", f"const PACKAGE = {data};")
        .replace("/*__APP__*/", script)
    )
    release.mkdir(parents=True, exist_ok=True)
    (release / "development").mkdir(exist_ok=True)
    target = release / "development"
    (target / "index.html").write_text(page)
    (target / "使用说明.md").write_bytes(readme)
    # Data may be audited outside the page; no author intent or other split is shipped.
    raw_dir = target / "原始材料（请勿修改）"
    raw_dir.mkdir(exist_ok=True)
    for name in FILES:
        (raw_dir / name).write_bytes((base / name).read_bytes())
    archive = release / "念晴自然中文评审-开发组.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(target.rglob("*")):
            if p.is_file():
                item = zipfile.ZipInfo(p.relative_to(target).as_posix(), (2026, 11, 24, 0, 0, 0))
                item.compress_type = zipfile.ZIP_DEFLATED
                item.external_attr = 0o100644 << 16
                z.writestr(item, p.read_bytes())
    result = {
        "dataset": PREFIX,
        "seal": seal,
        "counts": manifest["counts"],
        "files": {
            p.relative_to(release).as_posix(): digest(p.read_bytes())
            for p in sorted(release.rglob("*"))
            if p.is_file() and p.name != "release_manifest.json"
        },
    }
    (release / "release_manifest.json").write_bytes(canonical(result) + b"\n")
    return result


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=False, indent=2))
