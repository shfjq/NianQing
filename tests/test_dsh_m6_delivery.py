"""Fixed M6.1 public delivery integrity; not a model, Windows or parent acceptance."""

import hashlib
import io
import json
import re
import stat
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
DELIVERY = ROOT / "handoff/dsh/M6"
SOURCE_COMMIT = "2d4bd579491f1cea2e05b1236fbc06c501d44d40"
PARENT_DELIVERY = "227cb949574ab5aa7a3f93f4b5d6ef96b0a05cdc"
PARENT_SOURCE = "64e8cf41a62b9e7d15931202a3f9f8830fe9365d"
PACKAGE_ROOT = "nianqing-m61-diagnostic-dsh-20261203"
LEGACY_PATH = "experiments/memory_m6/legacy-source64.zip"
LEGACY_SHA = "b555954f674aa303a928223a1c92b269c90b8107c32604063c75a4129ab734cf"
FILES = [
    "README.md",
    "manifest.json",
    "SHA256SUMS",
    "package.zip",
    "Get-M6.ps1",
    "WINDOWS-LIMITATIONS.md",
    "TEST-REPORT.md",
    "INVESTIGATION.md",
    "OFFLINE-REPORT.md",
    "CONTINUATION.md",
]
DOCS = (
    "README.md",
    "WINDOWS-LIMITATIONS.md",
    "TEST-REPORT.md",
    "INVESTIGATION.md",
    "OFFLINE-REPORT.md",
    "CONTINUATION.md",
)


def sha(value):
    return hashlib.sha256(value).hexdigest()


def manifest():
    return json.loads((DELIVERY / "manifest.json").read_text(encoding="utf-8"))


def package():
    with zipfile.ZipFile(DELIVERY / "package.zip") as archive:
        assert archive.testzip() is None
        names = archive.namelist()
        assert len(names) == len(set(names))
        return {name.removeprefix(PACKAGE_ROOT + "/"): archive.read(name) for name in names}


def test_delivery_inventory_and_every_non_recursive_checksum():
    assert {p.name for p in DELIVERY.iterdir() if p.is_file()} == set(FILES)
    assert not any(p.is_dir() or p.is_symlink() for p in DELIVERY.iterdir())
    seen = set()
    for line in (DELIVERY / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        match = re.fullmatch(r"([a-f0-9]{64})  ([A-Za-z0-9_.-]+)", line)
        assert match is not None
        digest, name = match.groups()
        assert name not in seen and name != "SHA256SUMS"
        seen.add(name)
        assert sha((DELIVERY / name).read_bytes()) == digest
    assert seen == set(FILES) - {"SHA256SUMS"}
    assert manifest()["files"] == FILES


def test_source_commit_and_budget_do_not_create_new_authority():
    record = manifest()
    assert set(record) == {
        "task",
        "sourceCommit",
        "packageSha256",
        "packageRoot",
        "model",
        "requestLimit",
        "maxOutputTokens",
        "format",
        "files",
        "requirements",
        "budget",
        "security",
        "status",
        "persistence",
        "parentDeliveryCommit",
        "continuation",
    }
    assert re.fullmatch(r"[a-f0-9]{40}", SOURCE_COMMIT) and SOURCE_COMMIT != "0" * 40
    assert record["task"] == "M6.1"
    assert record["sourceCommit"] == SOURCE_COMMIT
    assert record["parentDeliveryCommit"] == PARENT_DELIVERY
    assert record["packageRoot"] == PACKAGE_ROOT
    assert record["format"] == "nianqing-dsh-handoff/3"
    assert record["model"] == "deepseek-flash"
    assert type(record["requestLimit"]) is int and record["requestLimit"] == 0
    assert type(record["maxOutputTokens"]) is int and record["maxOutputTokens"] == 400
    assert record["status"] == "DIAGNOSTIC_ONLY_ORIGINAL_EXCEPTION_UNRESOLVED"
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
        "originalCap": 37,
        "parentSpent": 9,
        "remaining": 28,
        "replies": 15,
        "extractions": 13,
        "realRequestsInThisPackage": 0,
        "outputTokensPerRequest": 400,
        "automaticRetry": False,
        "probeRequests": 0,
    }
    assert record["continuation"] == {
        "originalException": "UNKNOWN",
        "sourceFixQualified": False,
        "paidEnabled": False,
        "parentCalls": 9,
        "maxRemaining": 28,
    }
    assert record["security"] == {
        "noSecrets": True,
        "noPrivateUserData": True,
        "noProductionDatabase": True,
        "noProductionChanges": True,
        "noRealQQ": True,
        "noRealModelCalls": True,
    }


def test_persistence_is_explicitly_synthetic_without_production_downgrade():
    assert manifest()["persistence"] == {
        "profile": "synthetic-windows-file-sync-v1",
        "productionProfile": "production-strict-v1",
        "scope": "fresh-isolated-M6-databases-only",
        "windowsDirectorySync": False,
        "productionWindowsWritesAllowed": False,
        "hardwarePowerLossVerified": False,
    }
    payload = package()
    for name in ("minimum", "recommended"):
        example = json.loads(payload[f"source/experiments/memory_m6/profile.{name}.example.json"])
        assert example["allow_calls"] is False and example["allow_cloud"] is False
        assert example.get("persistence_profile", "production-strict-v1") == "production-strict-v1"


def test_public_package_hash_and_complete_inner_payload():
    record = manifest()
    assert sha((DELIVERY / "package.zip").read_bytes()) == record["packageSha256"]
    payload = package()
    index = json.loads(payload["package-manifest.json"])
    assert set(payload) == set(index["files"]) | {"package-manifest.json"}
    for name, digest in index["files"].items():
        assert sha(payload[name]) == digest
    assert index["format"] == "nianqing-m61-diagnostic-package/1"
    assert index["source_commit"] == SOURCE_COMMIT
    assert index["parent_delivery_commit"] == PARENT_DELIVERY
    assert index["parent_source_commit"] == PARENT_SOURCE
    assert index["schema"] == 9 and index["business_version"] == "v0.6.0a41"
    assert index["real_model_calls_by_codex"] == 0
    assert index["dsh_results"] == "PENDING_DSH_EXACT_PARENT_RECORD"
    assert index["qualification"] == "ROOT_NOT_QUALIFIED"
    assert index["original_exception_root_cause"] == "UNKNOWN"
    assert index["paid_calls_enabled"] is False
    assert index["current_package_maximum_requests"] == 0
    assert index["remaining_authorization_requests"] == 28
    assert index["remaining_reply_requests"] == 15
    assert index["remaining_extraction_requests"] == 13
    assert index["production_data_or_credentials_included"] is False
    assert index["production_defaults_changed"] is False


def test_source_subset_is_precise_without_unrelated_blind_review_materials():
    payload = package()
    index = json.loads(payload["package-manifest.json"])
    source = {
        name.removeprefix("source/"): blob
        for name, blob in payload.items()
        if name.startswith("source/")
    }
    assert len(source) == index["source_file_count"]
    assert {name: sha(blob) for name, blob in source.items()} == index["source_file_sha256"]
    assert {
        "main.py",
        "nianqing/memory.py",
        "nianqing/persistence.py",
        "nianqing/chat_diagnostics.py",
        "experiments/memory_m6/__main__.py",
        "experiments/memory_m6/harness.py",
        "experiments/memory_m6/continuation.py",
        "experiments/memory_m6/parent_snapshot.py",
        "experiments/memory_m6/offline_replay.py",
        LEGACY_PATH,
        "experiments/memory_m6/legacy-source-map.json",
        "experiments/memory_m5/harness.py",
        "experiments/daily_provider_eval/backend.py",
    } <= set(source)
    assert "experiments/memory_m6/dsh_once.py" not in source
    assert not any(name.startswith("experiments/memory_m6/handoff/") for name in source)
    assert not any("memory_m4b4/" in name or "/sealed/" in name for name in source)
    assert not any("fixture_oracle" in name or "/holdout/" in name for name in source)
    assert not any(name in payload for name in ("authorization.json", "m6-minimum-authorized.json"))
    # This verifies packaged source-map integrity; exact Git-object byte comparison
    # is performed by the reproducible builder at the pinned source checkpoint.
    # A shallow CI checkout cannot independently fetch old commits without network.


def assert_safe_file(name, blob):
    path = PurePosixPath(name)
    assert not path.is_absolute() and ".." not in path.parts and "\\" not in name
    assert path.name not in {"cmd_config.json", ".env", "credentials"}
    assert not name.endswith(
        (".sqlite", ".sqlite3", ".db", ".privacy.json", ".pem", ".keystore", ".apk")
    )
    assert not blob.startswith(b"SQLite format 3\x00")


def test_zip_has_no_runtime_database_credentials_or_unsafe_paths():
    nested_archives = []
    with zipfile.ZipFile(DELIVERY / "package.zip") as archive:
        total = 0
        folded = set()
        for entry in archive.infolist():
            path = PurePosixPath(entry.filename)
            assert path.parts[0] == PACKAGE_ROOT
            assert entry.filename.casefold() not in folded
            folded.add(entry.filename.casefold())
            assert stat.S_IFMT(entry.external_attr >> 16) == stat.S_IFREG
            blob = archive.read(entry)
            assert_safe_file(entry.filename, blob)
            if entry.filename.endswith(".zip"):
                assert entry.filename == PACKAGE_ROOT + "/source/" + LEGACY_PATH
                assert sha(blob) == LEGACY_SHA
                nested_archives.append(entry.filename)
            total += entry.file_size
        assert len(nested_archives) == 1
        assert len(archive.infolist()) < 5000 and total < 150 * 1024 * 1024


def test_only_exact_legacy_reference_is_allowed_and_every_inner_file_is_audited():
    payload = package()
    blob = payload["source/" + LEGACY_PATH]
    assert len(blob) == 771752 and sha(blob) == LEGACY_SHA
    record = json.loads(payload["source/experiments/memory_m6/legacy-source-map.json"])
    assert record["source_commit"] == PARENT_SOURCE
    assert record["delivery_commit"] == PARENT_DELIVERY
    assert record["archive_sha256"] == LEGACY_SHA
    assert len(record["files"]) == 124
    with zipfile.ZipFile(io.BytesIO(blob)) as legacy:
        assert legacy.testzip() is None
        assert len(legacy.namelist()) == len(set(legacy.namelist())) == 124
        assert set(legacy.namelist()) == set(record["files"])
        for entry in legacy.infolist():
            original = legacy.read(entry)
            assert sha(original) == record["files"][entry.filename]
            assert stat.S_IFMT(entry.external_attr >> 16) in {0, stat.S_IFREG}
            assert not entry.filename.endswith(".zip")
            assert_safe_file(entry.filename, original)
    reference = json.loads(payload["package-manifest.json"])["legacy_reference"]
    assert reference["archive_sha256"] == LEGACY_SHA
    assert reference["source_commit"] == PARENT_SOURCE
    assert reference["every_file_hash_verified"] is True
    assert reference["file_count"] == 124
    assert reference["automatically_executed_as_legacy_campaign"] is False
    assert reference["sqlite_runtime_files_found"] == 0


def test_continuation_plan_is_diagnostic_only_and_preserves_original_authorization():
    plan = json.loads(package()["plan.json"])
    assert plan["parent_delivery_commit"] == PARENT_DELIVERY
    assert plan["parent_source_commit"] == PARENT_SOURCE
    assert plan["original_maximum_requests"] == 37
    assert plan["reported_parent_requests"] == 9
    assert plan["reported_parent_reply_requests"] == 5
    assert plan["reported_parent_extraction_requests"] == 4
    assert plan["remaining_maximum_requests"] == 28
    assert plan["remaining_reply_requests"] == 15
    assert plan["remaining_extraction_requests"] == 13
    assert plan["max_output_tokens_per_request"] == 400
    assert plan["maximum_remaining_output_tokens"] == 11200
    assert plan["model"] == "deepseek-flash"
    assert plan["provider_id"] == "nianqing-deepseek-flash"
    assert plan["automatic_retry"] is False
    assert plan["connectivity_probe_requests"] == 0
    assert plan["first_five_replayed_to_model"] is False
    assert plan["paid_calls_enabled"] is False
    assert plan["qualification"] == "ORIGINAL_EXCEPTION_AND_FIX_NOT_YET_VERIFIED"
    assert plan["production_changes"] is False


def test_outer_and_inner_instructions_are_identical_and_resolve_to_local_files():
    payload = package()
    for name in DOCS:
        raw = (DELIVERY / name).read_bytes()
        assert payload[name] == raw
        text = raw.decode("utf-8")
        assert "TBD_FINAL_SOURCE_COMMIT" not in text
        for target in re.findall(r"\]\(([^)]+)\)", text):
            if target.startswith(("https://", "http://", "#")):
                continue
            file = target.split("#", 1)[0]
            if file:
                assert (DELIVERY / file).is_file(), (name, file)


def test_downloader_is_fixed_commit_and_does_not_execute_a_campaign():
    script = (DELIVERY / "Get-M6.ps1").read_text(encoding="utf-8-sig")
    assert "$sourceCommit = '" + SOURCE_COMMIT + "'" in script
    assert "$parentDeliveryCommit = '" + PARENT_DELIVERY + "'" in script
    assert "'/handoff/dsh/M6/'" in script
    assert "ExpectedSumsSha256" in script
    assert "AllowAutoRedirect = $false" in script
    assert "AutomaticRetry" not in script
    assert "M61" in script
    assert "'M6.1'" in script and "'nianqing-dsh-handoff/3'" in script
    assert "Assert-IntegerValue $manifest.requestLimit 0" in script
    assert "Assert-BooleanValue $manifest.continuation.paidEnabled $false" in script
    assert "START_EXECUTION" not in script and "Invoke-Expression" not in script
    assert "m6-minimum-authorized.json" in script and "ZIP_OLD_ROOT_GRANT_REFUSED" in script


def test_new_delivery_rule_is_persisted_for_future_agents():
    policy = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    for value in ("handoff/dsh/<任务编号>/", "manifest.json", "SHA256SUMS", "package.zip"):
        assert value in policy
    assert (ROOT / "handoff/dsh/README.md").is_file()
