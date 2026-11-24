"""Offline review UI packaging tests; no answers generated for human acceptance."""

import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from experiments.memory_m4b4.quality.lab import ANNOTATION_COLUMNS, QUERY_COLUMNS, verify_package
from experiments.memory_m4b4.reviewer_ui_v1.build import FILES, HERE, SEAL, SOURCE, SPLITS, build


def payload(page):
    raw = page.split("const PACKAGE = ", 1)[1].split(";</script>", 1)[0]
    return json.loads(raw)


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    folder = tmp_path_factory.mktemp("review-ui")
    manifest = build(folder)
    return folder, manifest


def test_original_v1_v2_seals_and_counts_unchanged():
    first = SOURCE.parent / "package"
    a = verify_package(first, "fa5b533cef8fb74f457a8e4e72d9834c869cf98febfd5deabee9acee39facbd1")
    b = verify_package(SOURCE, SEAL)
    assert tuple(map(len, a)) == tuple(map(len, b)) == (36, 75, 72)
    for split in SPLITS:
        for name in FILES:
            assert (first / "reviewer" / split / name).read_bytes() == (
                SOURCE / "reviewer" / split / name
            ).read_bytes()


@pytest.mark.parametrize("split", SPLITS)
def test_standalone_pages_preserve_exact_original_fields_and_bytes(generated, split):
    folder, manifest = generated
    page = (folder / split / "index.html").read_text()
    p = payload(page)
    assert p["split"] == split
    assert p["seal"] == SEAL
    assert hashlib.sha256(p["manifest"].encode()).hexdigest() == SEAL
    assert p["annotation_columns"] == list(ANNOTATION_COLUMNS)
    assert p["query_columns"] == list(QUERY_COLUMNS)
    for name in FILES:
        original = (SOURCE / "reviewer" / split / name).read_bytes()
        assert p["files"][name].encode() == original
        assert (folder / split / "原始材料（请勿修改）" / name).read_bytes() == original
    assert (
        len(p["files"]["cases.jsonl"].splitlines()),
        len(p["files"]["evidence.jsonl"].splitlines()),
        len(p["files"]["candidates.jsonl"].splitlines()),
    ) == (12, 25, 24)
    assert '<html lang="zh-CN">' in page
    assert "__DATA__" not in page and "__APP__" not in page
    assert not any(
        s in page
        for s in (
            "fetch(",
            "XMLHttpRequest",
            "<script src=",
            "<link rel=",
            "https://cdn",
            "expected_label",
            'evidence_grades":',
        )
    )
    assert "connect-src 'none'" in page
    assert 'class="technical"' in page and "<details open" not in page
    assert "submission_hmac_secret" not in page
    assert manifest["files"][f"{split}/index.html"] == hashlib.sha256(page.encode()).hexdigest()


@pytest.mark.parametrize("split", SPLITS)
def test_new_archives_contain_only_assigned_group_and_no_oracle(generated, split):
    folder, _ = generated
    with zipfile.ZipFile(folder / f"中文评审-{split}.zip") as archive:
        assert set(archive.namelist()) == {"index.html", "使用说明.md"} | {
            f"原始材料（请勿修改）/{n}" for n in FILES
        }
        for name in FILES:
            assert (
                archive.read(f"原始材料（请勿修改）/{name}")
                == (SOURCE / "reviewer" / split / name).read_bytes()
            )
        p = payload(archive.read("index.html").decode())
        records = [
            json.loads(line)
            for key in ("cases.jsonl", "evidence.jsonl", "candidates.jsonl")
            for line in p["files"][key].splitlines()
        ]
        assert {r["split"] for r in records} == {split}
        # A public manifest may list hashes, never the sealed answer content.
        assert "evidence_grades" not in p["files"]["cases.jsonl"]
        assert "expected_label" not in p["files"]["candidates.jsonl"]


def test_rebuild_is_reproducible_and_committed_release_current(generated, tmp_path):
    folder, manifest = generated
    second = build(tmp_path / "second")
    assert second == manifest
    committed = json.loads((HERE / "release" / "release_manifest.json").read_text())
    assert committed == manifest
    for name, digest in manifest["files"].items():
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest
        assert (folder / name).read_bytes() == (HERE / "release" / name).read_bytes()


def test_review_instructions_keep_identity_and_stage_boundaries():
    guide = (HERE / "使用说明.md").read_text()
    for text in (
        "36 题",
        "75 条",
        "72 个",
        "annotations.csv",
        "query_reviews.csv",
        "真人",
        "独立身份核验",
        "registry",
        "HMAC",
        "练习",
        "全部解压",
    ):
        assert text in guide
    assert "不生成 HMAC receipt" in guide
    assert "不提供正式题标准答案" in guide
    assert Path("nianqing/storage.py").exists()
