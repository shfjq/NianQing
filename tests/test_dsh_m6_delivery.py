"""Public M6 delivery integrity, not a real model or Windows acceptance test."""

import hashlib
import json
import re
import stat
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
DELIVERY = ROOT / "handoff/dsh/M6"
SOURCE_COMMIT = "64e8cf41a62b9e7d15931202a3f9f8830fe9365d"
PACKAGE_ROOT = "nianqing-m6-minimum-dsh-20261203"


def sha(value):
    return hashlib.sha256(value).hexdigest()


def manifest():
    return json.loads((DELIVERY / "manifest.json").read_text(encoding="utf-8"))


def test_delivery_inventory_and_every_non_recursive_checksum():
    names = {p.name for p in DELIVERY.iterdir() if p.is_file()}
    assert names == {
        "README.md",
        "manifest.json",
        "SHA256SUMS",
        "Get-M6.ps1",
        "package.zip",
        "WINDOWS-LIMITATIONS.md",
        "TEST-REPORT.md",
    }
    seen = set()
    for line in (DELIVERY / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        match = re.fullmatch(r"([a-f0-9]{64})  ([A-Za-z0-9_.-]+)", line)
        assert match is not None
        digest, name = match.groups()
        assert name not in seen and name != "SHA256SUMS"
        seen.add(name)
        assert sha((DELIVERY / name).read_bytes()) == digest
    assert seen == names - {"SHA256SUMS"}
    assert set(manifest()["files"]) == names


def test_source_commit_and_budget_do_not_create_new_authority():
    record = manifest()
    assert record["task"] == "M6"
    assert record["sourceCommit"] == SOURCE_COMMIT
    assert record["format"] == "nianqing-dsh-handoff/2"
    assert record["persistence"] == {
        "profile": "synthetic-windows-file-sync-v1",
        "productionProfile": "production-strict-v1",
        "scope": "fresh-isolated-M6-databases-only",
        "windowsDirectorySync": False,
        "productionWindowsWritesAllowed": False,
        "hardwarePowerLossVerified": False,
    }
    assert record["model"] == "deepseek-flash"
    assert record["requestLimit"] == 37 and record["maxOutputTokens"] == 400
    assert record["status"] == "AUTHORIZED_FOR_DSH_AWAITING_EXECUTION"
    assert record["requirements"] == {
        "os": "Windows",
        "python": "3.12",
        "astrbot": "4.29.4",
        "executionOwner": "DSH",
        "providerId": "nianqing-deepseek-flash",
        "isolated": True,
        "zeroCallPreflight": True,
    }
    assert record["budget"] == {
        "conversationSequences": 2,
        "turnsPerSequence": 10,
        "replyRequests": 20,
        "extractionRequests": 17,
        "totalRequests": 37,
        "outputTokensPerRequest": 400,
        "totalOutputTokens": 14800,
        "automaticRetry": False,
        "probeRequests": 0,
        "recommendedAuthorized": False,
    }


def test_public_package_hash_and_complete_inner_payload():
    record = manifest()
    assert sha((DELIVERY / "package.zip").read_bytes()) == record["packageSha256"]
    with zipfile.ZipFile(DELIVERY / "package.zip") as archive:
        assert archive.testzip() is None
        index = json.loads(archive.read(PACKAGE_ROOT + "/package-manifest.json"))
        names = archive.namelist()
        assert len(names) == len(set(names))
        assert set(names) == {PACKAGE_ROOT + "/" + name for name in index["files"]} | {
            PACKAGE_ROOT + "/package-manifest.json"
        }
        for name, digest in index["files"].items():
            assert sha(archive.read(PACKAGE_ROOT + "/" + name)) == digest
        assert index["source_commit"] == SOURCE_COMMIT
        assert index["real_model_calls_by_codex"] == 0
        assert index["dsh_results"] == "PENDING_DSH_RESULT"


def test_source_subset_is_precise_without_unrelated_blind_review_materials():
    with zipfile.ZipFile(DELIVERY / "package.zip") as archive:
        index = json.loads(archive.read(PACKAGE_ROOT + "/package-manifest.json"))
        source = {
            name[len(PACKAGE_ROOT + "/source/") :]: archive.read(name)
            for name in archive.namelist()
            if name.startswith(PACKAGE_ROOT + "/source/")
        }
        assert len(source) == index["source_file_count"]
        assert {name: sha(blob) for name, blob in source.items()} == index["source_file_sha256"]
        assert {
            "main.py",
            "nianqing/memory.py",
            "nianqing/persistence.py",
            "experiments/memory_m6/__main__.py",
            "experiments/memory_m6/dsh_once.py",
            "experiments/memory_m6/harness.py",
            "experiments/memory_m5/harness.py",
            "experiments/daily_provider_eval/backend.py",
        } <= set(source)
        assert not any("memory_m4b4/" in name or "/sealed/" in name for name in source)
        assert not any("fixture_oracle" in name or "/holdout/" in name for name in source)


def test_zip_has_no_runtime_database_credentials_or_unsafe_paths():
    with zipfile.ZipFile(DELIVERY / "package.zip") as archive:
        total = 0
        for entry in archive.infolist():
            path = PurePosixPath(entry.filename)
            assert not path.is_absolute() and ".." not in path.parts
            assert path.parts[0] == PACKAGE_ROOT and "\\" not in entry.filename
            assert stat.S_IFMT(entry.external_attr >> 16) == stat.S_IFREG
            assert not entry.filename.endswith(
                (".sqlite", ".sqlite3", ".db", ".privacy.json", ".pem", ".keystore", ".apk", ".zip")
            )
            assert path.name not in {"cmd_config.json", ".env", "credentials"}
            assert not archive.read(entry).startswith(b"SQLite format 3\x00")
            total += entry.file_size
        assert len(archive.infolist()) < 5000 and total < 150 * 1024 * 1024


def test_authorized_profile_remains_exact_and_examples_remain_disabled():
    with zipfile.ZipFile(DELIVERY / "package.zip") as archive:
        grant = json.loads(archive.read(PACKAGE_ROOT + "/m6-minimum-authorized.json"))
        assert grant["plan_name"] == "minimum" and grant["max_calls"] == 37
        assert grant["max_output_tokens"] == 400 and grant["model"] == "deepseek-flash"
        assert grant["allow_calls"] is True and grant["allow_cloud"] is True
        assert grant["approval_reference"] == "USER-M6-MINIMUM-DSH-20261203"
        assert grant["persistence_profile"] == "synthetic-windows-file-sync-v1"
        assert grant["corpus_sha256"] == (
            "2c337ffa829594798b54d2c7b7fd9f8b65e2f48ac79531b9e3bf08a8b1cb1b8a"
        )
        assert not {"api_key", "key", "token", "password"} & set(grant)
        for name in ("minimum", "recommended"):
            example = json.loads(
                archive.read(
                    PACKAGE_ROOT + f"/source/experiments/memory_m6/profile.{name}.example.json"
                )
            )
            assert example["allow_calls"] is False and example["allow_cloud"] is False
            assert example.get("persistence_profile", "production-strict-v1") == (
                "production-strict-v1"
            )


def test_new_delivery_rule_is_persisted_for_future_agents():
    policy = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    for value in ("handoff/dsh/<任务编号>/", "manifest.json", "SHA256SUMS", "package.zip"):
        assert value in policy
    assert (ROOT / "handoff/dsh/README.md").is_file()
