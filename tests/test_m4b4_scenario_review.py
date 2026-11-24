"""Protect the frozen natural Chinese corpus and the new presentation-only release."""

import copy
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from experiments.memory_m4b4.natural_review_v1.package import PACKAGE, digest, verify_package
from experiments.memory_m4b4.quality.lab import ANNOTATION_COLUMNS, QUERY_COLUMNS
from experiments.memory_m4b4.scenario_review_v2.build import ARCHIVE, FILES, HERE, SEAL, build
from experiments.memory_m4b4.scenario_review_v2.segments import excerpts


@pytest.fixture(scope="module")
def distribution(tmp_path_factory):
    folder = tmp_path_factory.mktemp("scenario-review")
    return folder, build(folder)


def payload(folder: Path):
    page = (folder / "index.html").read_text(encoding="utf-8")
    return json.loads(
        page.split('<script id="review-data" type="application/json">', 1)[1].split("</script>", 1)[
            0
        ]
    )


def test_original_corpus_and_all_candidate_claims_are_exact(distribution):
    folder, manifest = distribution
    cases, evidence, candidates = verify_package(PACKAGE, SEAL)
    assert (len(cases), len(evidence), len(candidates)) == (12, 34, 24)
    assert manifest["source_seal"] == SEAL
    data = payload(folder)
    for name in FILES:
        assert (
            data["files"][name].encode()
            == (PACKAGE / "reviewer" / "development" / name).read_bytes()
        )
    for candidate in candidates:
        pieces = data["excerpts"][candidate["candidate_id"]]
        assert set(pieces) == {"claim_id", "pieces"}  # no grading metadata
        original = candidate["claims"][0]
        assert pieces["claim_id"] == original["claim_id"]
        assert "".join(pieces["pieces"]) == original["text"] == candidate["answer"]
    assert len(data["excerpts"]) == 24


def test_different_candidate_or_edited_claim_cannot_reuse_original_excerpts():
    _, _, originals = verify_package(PACKAGE, SEAL)
    replies = copy.deepcopy(originals)
    replies[0]["claims"][0]["text"] += "。额外添加一句话。"
    with pytest.raises(ValueError, match="original reply and claim"):
        excerpts(replies)
    with pytest.raises(ValueError, match="cover the frozen candidates"):
        excerpts(originals[:-1])


def test_format_blindness_and_reproducibility(distribution):
    folder, manifest = distribution
    data = payload(folder)
    assert data["annotations"] == list(ANNOTATION_COLUMNS)
    assert data["queries"] == list(QUERY_COLUMNS)
    assert set(data) == {"seal", "files", "excerpts", "annotations", "queries"}
    with ZipFile(folder / ARCHIVE) as archive:
        assert set(archive.namelist()) == {"index.html", "使用说明.md", "试用反馈表.md"}
        for name in archive.namelist():
            assert archive.read(name) == (folder / name).read_bytes()
    for name, expected in manifest["files"].items():
        assert digest((folder / name).read_bytes()) == expected
        assert (folder / name).read_bytes() == (HERE / "release" / name).read_bytes()
    assert (folder / "manifest.json").read_bytes() == (
        HERE / "release" / "manifest.json"
    ).read_bytes()


def test_rejects_writing_into_frozen_release():
    with pytest.raises(ValueError):
        build(PACKAGE)
