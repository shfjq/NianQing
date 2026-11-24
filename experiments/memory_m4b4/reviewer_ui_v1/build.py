"""Build a separate, offline Chinese review UI; never rewrite sealed materials."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

from experiments.memory_m4b4.quality.lab import (
    ANNOTATION_COLUMNS,
    QUERY_COLUMNS,
    verify_package,
)

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "quality" / "package_v2"
SEAL = "15548e2f4a934640c4501584775428d2683618d7b70d438e7fb6962a3ba532d9"
SPLITS = ("development", "validation", "holdout")
FILES = (
    "cases.jsonl",
    "evidence.jsonl",
    "candidates.jsonl",
    "annotations.csv",
    "query_reviews.csv",
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def build(output=None):
    """A deterministic new release, not a new set of questions or human scores."""
    verify_package(SOURCE, SEAL)
    output = Path(output or HERE / "release")
    output.mkdir(parents=True, exist_ok=True)
    template = (HERE / "template.html").read_text()
    script = (HERE / "app.js").read_text()
    result = {"ui_version": 1, "original_seal": SEAL, "files": {}}
    for split in SPLITS:
        raw = {name: (SOURCE / "reviewer" / split / name).read_bytes() for name in FILES}
        payload = {
            "ui_version": 1,
            "split": split,
            "seal": SEAL,
            "manifest": (SOURCE / "seal_manifest.json").read_bytes().decode("utf-8"),
            "files": {name: body.decode("utf-8") for name, body in raw.items()},
            "annotation_columns": ANNOTATION_COLUMNS,
            "query_columns": QUERY_COLUMNS,
        }
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace(
            "<", "\\u003c"
        )
        page = template.replace("/*__DATA__*/", f"const PACKAGE = {data};").replace(
            "/*__APP__*/", script
        )
        folder = output / split
        folder.mkdir(exist_ok=True)
        folder.joinpath("index.html").write_text(page)
        readme = (HERE / "使用说明.md").read_bytes()
        folder.joinpath("使用说明.md").write_bytes(readme)
        source_dir = folder / "原始材料（请勿修改）"
        source_dir.mkdir(exist_ok=True)
        for name, body in raw.items():
            source_dir.joinpath(name).write_bytes(body)
        with zipfile.ZipFile(
            output / f"中文评审-{split}.zip", "w", zipfile.ZIP_DEFLATED
        ) as archive:
            for p in sorted(folder.rglob("*")):
                if p.is_file():
                    item = zipfile.ZipInfo(
                        p.relative_to(folder).as_posix(), (2026, 11, 24, 0, 0, 0)
                    )
                    item.compress_type = zipfile.ZIP_DEFLATED
                    item.external_attr = 0o100644 << 16
                    archive.writestr(item, p.read_bytes())
    for p in sorted(output.rglob("*")):
        if p.is_file() and p.name != "release_manifest.json":
            result["files"][p.relative_to(output).as_posix()] = sha(p.read_bytes())
    output.joinpath("release_manifest.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    )
    return result


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=False, indent=2))
