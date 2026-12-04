"""Exact-byte Windows checkout regression; entirely synthetic temporary Git trees.

Git core.autocrlf=true exercises checkout conversion on Linux as well as Windows.
It does not claim native Windows runtime or physical SSD qualification.
"""

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from experiments.memory_m6 import transport_diagnosis as cli
from scripts import build_m62_handoff as builder

ROOT = Path(__file__).resolve().parents[1]

ASSETS = {
    "legacy": (
        "experiments/memory_m6/legacy-source64.zip",
        "experiments/memory_m6/legacy-source-map.json",
        124,
    ),
    "candidate": (
        "experiments/memory_m6/candidate-source2d.zip",
        "experiments/memory_m6/candidate-source-map.json",
        99,
    ),
}


def git(repo, *args):
    return subprocess.check_output(
        ["git", "-c", "core.safecrlf=false", *args], cwd=repo, stderr=subprocess.PIPE
    )


def checkout(tmp_path, protected):
    seed = tmp_path / "seed"
    seed.mkdir()
    git(seed, "init", "-q")
    git(seed, "config", "core.autocrlf", "false")
    git(seed, "config", "core.eol", "lf")
    for archive, mapping, _ in ASSETS.values():
        for name in (archive, mapping):
            dest = seed / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes((ROOT / name).read_bytes())
    (seed / "ordinary.txt").write_bytes(b"ordinary source line\nnext line\n")
    if protected:
        (seed / ".gitattributes").write_bytes((ROOT / ".gitattributes").read_bytes())
    git(seed, "add", ".")
    git(
        seed,
        "-c",
        "user.name=Synthetic Checkout Test",
        "-c",
        "user.email=synthetic@example.invalid",
        "commit",
        "-qm",
        "Synthetic exact-byte source artifacts only",
    )
    work = tmp_path / "checkout"
    subprocess.run(
        ["git", "clone", "-q", "--no-hardlinks", "--no-checkout", str(seed), str(work)],
        check=True,
        capture_output=True,
    )
    git(work, "config", "core.autocrlf", "true")
    git(work, "config", "core.eol", "crlf")
    git(work, "checkout", "--force", "HEAD")
    return seed, work


def test_autocrlf_without_exact_byte_attributes_reproduces_fail_closed_refusal(
    tmp_path, monkeypatch
):
    seed, work = checkout(tmp_path, protected=False)
    monkeypatch.setattr(cli, "TOOLS", work / "experiments/memory_m6")
    for kind, (archive, mapping, _count) in ASSETS.items():
        committed = git(seed, "show", "HEAD:" + mapping)
        changed = (work / mapping).read_bytes()
        assert b"\r\n" not in committed and b"\r\n" in changed
        assert committed.replace(b"\n", b"\r\n") == changed
        assert (work / archive).read_bytes() == git(seed, "show", "HEAD:" + archive)
        target = tmp_path / ("must-not-extract-" + kind)
        with pytest.raises(cli.Refused, match="^M62_FROZEN_SOURCE_CHANGED$"):
            cli._copy_business_source(kind, target)
        assert not target.exists()
        with pytest.raises(builder.BuildRefused, match="^M62_PACKAGE_ARCHIVE_BYTES_CHANGED$"):
            builder.inspect_archive(archive, (work / archive).read_bytes(), changed)


@pytest.mark.parametrize("kind", list(ASSETS))
def test_exact_byte_attributes_survive_windows_checkout_and_all_leaf_checks(
    tmp_path, monkeypatch, kind
):
    seed, work = checkout(tmp_path, protected=True)
    archive, mapping, count = ASSETS[kind]
    committed = git(seed, "show", "HEAD:" + mapping)
    actual = (work / mapping).read_bytes()
    assert actual == committed == (ROOT / mapping).read_bytes()
    assert (work / archive).read_bytes() == git(seed, "show", "HEAD:" + archive)
    attrs = git(work, "check-attr", "text", "--", mapping).decode()
    assert attrs.strip().endswith(": text: unset")
    # This is a targeted rule. Other ordinary text still takes Windows CRLF.
    assert (work / "ordinary.txt").read_bytes() == b"ordinary source line\r\nnext line\r\n"
    monkeypatch.setattr(cli, "TOOLS", work / "experiments/memory_m6")
    target = tmp_path / ("exact-source-" + kind)
    cli._copy_business_source(kind, target)
    files = {
        p.relative_to(target).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in target.rglob("*")
        if p.is_file()
    }
    assert len(files) == count and files == json.loads(actual)["files"]
    report = builder.inspect_archive(archive, (work / archive).read_bytes(), actual)
    assert report["file_count"] == count
    assert report["every_file_hash_verified"] is True
