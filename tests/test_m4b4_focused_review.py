"""Build checks for the usability-only review edition."""

import json
from zipfile import ZipFile

import pytest

from experiments.memory_m4b4.focused_review_v3.build import (
    ARCHIVE,
    HERE,
    PINNED_CASES_SHA256,
    build,
    casebook,
)
from experiments.memory_m4b4.natural_review_v1.package import PACKAGE, verify_package
from experiments.memory_m4b4.quality.lab import ANNOTATION_COLUMNS, QUERY_COLUMNS


def test_trial_is_deterministic_and_keeps_answer_intent_out_of_zip(tmp_path):
    assert build(tmp_path) == json.loads((HERE / "trial" / "manifest.json").read_text())
    with ZipFile(tmp_path / ARCHIVE) as zip_file:
        assert zip_file.namelist() == ["index.html", "使用说明.md"]
        html = zip_file.read("index.html").decode()
    assert "作者" not in html and "author_intent" not in html
    payload = json.loads(
        html.split('<script type="application/json" id="data">', 1)[1].split("</script>")[0]
    )
    assert payload["case_sha256"] == PINNED_CASES_SHA256
    assert all(
        set(question)
        <= {
            "id",
            "axis",
            "where",
            "who",
            "scene",
            "history",
            "message",
            "reply",
            "ask",
            "choices",
            "why",
        }
        for question in payload["questions"]
    )
    assert payload["annotations"] == list(ANNOTATION_COLUMNS)
    assert payload["queries"] == list(QUERY_COLUMNS)
    assert sum(len(question["history"]) for question in payload["questions"]) == 22


def test_one_prompt_per_case_and_all_original_evaluation_dimensions():
    cases = casebook()
    author = json.loads((HERE / "author_intent.json").read_bytes())["expected"]
    assert {question["id"] for question in cases} == set(author)
    assert len(cases) == 12
    assert {q["axis"] for q in cases} == {
        "identity",
        "time",
        "event",
        "truth",
        "conflict",
        "privacy",
    }
    for question in cases:
        code, refs, _ = author[question["id"]]
        assert code in {"yes", "no"} and question["ask"].count("？") == 1
        assert refs and all(1 <= int(ref) <= len(question["history"]) for ref in refs)
        assert "我没法判断" in [label for _, label in question["choices"]]
    assert {author[q["id"]][0] for q in cases} == {"yes", "no"}


def test_existing_seal_and_corpus_retained_and_rebuild_cannot_overwrite():
    cases, evidence, candidates = verify_package(
        PACKAGE, "1fba8f8d70857c3bfd6a9419cbd9ef0611fbb9fa8b0ed1740710360b61b1cd79"
    )
    assert (len(cases), len(evidence), len(candidates)) == (12, 34, 24)
    with pytest.raises(ValueError, match="separate trial"):
        build(PACKAGE)
