"""Build a standalone usability trial from the frozen focused questions."""

import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from experiments.memory_m4b4.quality.lab import ANNOTATION_COLUMNS, QUERY_COLUMNS

HERE = Path(__file__).resolve().parent
ARCHIVE = "念晴评审可用性试用-v3.zip"
PINNED_CASES_SHA256 = "87d02cd1e5088f017d4d17d11be05dd5ca0386e5e8681fa95b4b55908993151a"
PINNED_INTENT_SHA256 = "e9d764a3fb2d6ce5d3ab6a20bc79f20a06c6b421b78f1450c43aca0a4debd16b"
AXES = {"identity", "time", "event", "truth", "conflict", "privacy"}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def casebook():
    data = (HERE / "scenarios.json").read_bytes()
    if digest(data) != PINNED_CASES_SHA256:
        raise ValueError("Question wording changed. Freeze a new trial edition.")
    if digest((HERE / "author_intent.json").read_bytes()) != PINNED_INTENT_SHA256:
        raise ValueError("Author intent changed. Freeze a new trial edition.")
    questions = json.loads(data)
    if len(questions) != 12 or {row["axis"] for row in questions} != AXES:
        raise ValueError("Expected twelve questions covering all evaluation dimensions.")
    for number, row in enumerate(questions, start=1):
        if row["id"] != f"{number:02d}" or not 1 <= len(row["history"]) <= 2:
            raise ValueError("Question or material count is outside the trial design.")
        if [option[0] for option in row["choices"]] != ["yes", "no", "unknown"]:
            raise ValueError("Each question needs positive, negative and uncertain options.")
    return questions


def build(output=None):
    output = Path(output or HERE / "trial").resolve()
    if any(
        output.is_relative_to(HERE.parent / other)
        for other in ("natural_review_v1", "quality", "reviewer_ui_v1", "scenario_review_v2")
    ):
        raise ValueError("Use a separate trial directory.")
    payload = {
        "edition": "focused-usability-v3",
        "case_sha256": PINNED_CASES_SHA256,
        "questions": casebook(),
        "annotations": ANNOTATION_COLUMNS,
        "queries": QUERY_COLUMNS,
    }
    template = (HERE / "index.template.html").read_text(encoding="utf-8")
    script = (HERE / "app.js").read_text(encoding="utf-8")
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    page = template.replace("/*DATA*/", data).replace("/*SCRIPT*/", script)
    files = {
        "index.html": page.encode(),
        "使用说明.md": (HERE / "使用说明.md").read_bytes(),
    }
    output.mkdir(parents=True, exist_ok=True)
    for name, body in files.items():
        (output / name).write_bytes(body)
    with ZipFile(output / ARCHIVE, "w") as archive:
        for name, body in files.items():
            entry = ZipInfo(name, (2026, 11, 25, 0, 0, 0))
            entry.compress_type = ZIP_DEFLATED
            archive.writestr(entry, body)
    manifest = {
        "edition": payload["edition"],
        "official_scoring": False,
        "author_intent_sha256": PINNED_INTENT_SHA256,
        "case_sha256": PINNED_CASES_SHA256,
        "files": {name: digest((output / name).read_bytes()) for name in (*files, ARCHIVE)},
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=False, indent=2))
