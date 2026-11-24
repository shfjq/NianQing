"""Rebuild the offline UI from the existing pinned natural-language corpus."""

import json
import zipfile
from pathlib import Path

from experiments.memory_m4b4.natural_review_v1.package import PACKAGE, digest, verify_package
from experiments.memory_m4b4.quality.lab import ANNOTATION_COLUMNS, QUERY_COLUMNS, canonical
from experiments.memory_m4b4.scenario_review_v2.segments import excerpts

HERE = Path(__file__).resolve().parent
SEAL = "1fba8f8d70857c3bfd6a9419cbd9ef0611fbb9fa8b0ed1740710360b61b1cd79"
ARCHIVE = "念晴情境评审-开发组-v2.zip"
FILES = ("cases.jsonl", "evidence.jsonl", "candidates.jsonl")


def build(output=None):
    output = Path(output or HERE / "release").resolve()
    if output.exists() and set(p.name for p in output.iterdir()) - {
        "index.html",
        "使用说明.md",
        "试用反馈表.md",
        ARCHIVE,
        "manifest.json",
    }:
        raise ValueError("Use a separate output directory for the scenario UI")
    for parent in ("natural_review_v1", "quality", "reviewer_ui_v1"):
        if output.is_relative_to(HERE.parent / parent):
            raise ValueError("Cannot write into the existing review packages")
    cases, evidence, candidates = verify_package(PACKAGE, SEAL)
    source = PACKAGE / "reviewer" / "development"
    source_manifest = json.loads((PACKAGE / "seal_manifest.json").read_bytes())
    payload = {
        "seal": SEAL,
        "files": {name: (source / name).read_bytes().decode() for name in FILES},
        "excerpts": excerpts(candidates),
        "annotations": ANNOTATION_COLUMNS,
        "queries": QUERY_COLUMNS,
    }
    data = canonical(payload).decode().replace("<", "\\u003c")
    # Reuse the existing local SHA implementation for file:// and managed browsers.
    old_js = (HERE.parent / "natural_review_v1" / "app.js").read_text(encoding="utf-8")
    sha = old_js[old_js.index("function sha256(") : old_js.index("\nlet data,")]
    hashes = {name: source_manifest["files"][f"reviewer/development/{name}"] for name in FILES}
    app = (HERE / "app.js").read_text(encoding="utf-8")
    script = f"const SOURCE_HASHES = Object.freeze({json.dumps(hashes)});\n{sha}\n{app}"
    page = (
        (HERE / "index.template.html")
        .read_text(encoding="utf-8")
        .replace("/*DATA*/", data)
        .replace("/*SCRIPT*/", script)
    )
    files = {"index.html": page.encode()}
    for name in ("使用说明.md", "试用反馈表.md"):
        files[name] = (HERE / name).read_bytes()
    output.mkdir(parents=True, exist_ok=True)
    for name, body in files.items():
        (output / name).write_bytes(body)
    with zipfile.ZipFile(output / ARCHIVE, "w") as archive:
        for name, body in files.items():
            item = zipfile.ZipInfo(name, (2026, 11, 24, 0, 0, 0))
            item.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(item, body)
    result = {
        "source_seal": SEAL,
        "counts": {"cases": len(cases), "evidence": len(evidence), "candidates": len(candidates)},
        "files": {name: digest((output / name).read_bytes()) for name in (*files, ARCHIVE)},
    }
    (output / "manifest.json").write_bytes(canonical(result) + b"\n")
    return result


if __name__ == "__main__":
    print(json.dumps(build(), indent=2, ensure_ascii=False))
