"""Fixed M6.2 publication integrity, not DSH, model or Windows acceptance.

Only the two individually pinned, deeply checked source-reference ZIPs are allowed
inside the delivery. No historical Git fetch or execution of packaged source is
needed, including in a shallow CI checkout.
"""

import ast
import hashlib
import io
import json
import re
import stat
import zipfile
from pathlib import Path, PurePosixPath

import pytest

ROOT = Path(__file__).resolve().parents[1]
DELIVERY = ROOT / "handoff/dsh/M6"
SOURCE_COMMIT = "2e43e30458592e55880ef39363fe63f6a5726b37"
PARENT_DELIVERY = "227cb949574ab5aa7a3f93f4b5d6ef96b0a05cdc"
PREVIOUS_DELIVERY = "c8701e30e900bea7dd5d1fd01c98135f5bc675ee"
LEGACY_SOURCE = "64e8cf41a62b9e7d15931202a3f9f8830fe9365d"
CANDIDATE_SOURCE = "2d4bd579491f1cea2e05b1236fbc06c501d44d40"
PACKAGE_ROOT = "nianqing-m62-native-zero-dsh-20261204"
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
BUNDLED_TESTS = {
    "tests/test_m62_network_barrier.py",
    "tests/test_m62_native_route.py",
    "tests/test_m62_real_chain.py",
    "tests/test_m62_transport_diagnosis.py",
    "tests/test_m61_parent_snapshot.py",
    "tests/test_chat_diagnostics.py",
    "tests/test_native_persistence.py",
}
ARCHIVES = {
    "experiments/memory_m6/legacy-source64.zip": {
        "map": "experiments/memory_m6/legacy-source-map.json",
        "source": LEGACY_SOURCE,
        "delivery": PARENT_DELIVERY,
        "count": 124,
        "sha": "b555954f674aa303a928223a1c92b269c90b8107c32604063c75a4129ab734cf",
        "map_sha": "9d1a84e5d0f490396338c2c44750653da70a4ca7a6b035320bc8089983958b77",
        "files_sha": "d6e5ae463607480406c53f425accc2d466fc1c32b437efb06f21b200ddaad7d5",
    },
    "experiments/memory_m6/candidate-source2d.zip": {
        "map": "experiments/memory_m6/candidate-source-map.json",
        "source": CANDIDATE_SOURCE,
        "delivery": PREVIOUS_DELIVERY,
        "count": 99,
        "sha": "a437c9ae0ccffa776fca1e17047d82001be466d0992ba91585877ded409affef",
        "map_sha": "6280c1a374c0a7306bfd3295353d58d1dd5964958b1b3385b0e6ccf9d83a0f3f",
        "files_sha": "089bc8ef845728692574305d7f30174f222f31df1e79aafad2ab4ba5e0fa21b8",
    },
}


def sha(value):
    return hashlib.sha256(value).hexdigest()


def assert_exact(value, expected):
    """JSON equality must not silently accept true as the integer 1."""
    assert type(value) is type(expected)
    if isinstance(expected, dict):
        assert set(value) == set(expected)
        for name in expected:
            assert_exact(value[name], expected[name])
    elif isinstance(expected, list):
        assert len(value) == len(expected)
        for actual, required in zip(value, expected, strict=True):
            assert_exact(actual, required)
    else:
        assert value == expected


def manifest():
    return json.loads((DELIVERY / "manifest.json").read_text(encoding="utf-8"))


def package():
    with zipfile.ZipFile(DELIVERY / "package.zip") as archive:
        assert archive.testzip() is None
        names = archive.namelist()
        assert len(names) == len(set(names))
        assert all(name.startswith(PACKAGE_ROOT + "/") for name in names)
        return {name.removeprefix(PACKAGE_ROOT + "/"): archive.read(name) for name in names}


def assert_safe_file(name, blob):
    path = PurePosixPath(name)
    assert not path.is_absolute() and path.parts and ".." not in path.parts
    assert name == path.as_posix() and "\\" not in name
    assert not set(':<>"|?*').intersection(name)
    assert not any(ord(char) < 32 or ord(char) == 127 for char in name)
    assert len(path.parts) <= 64 and len(name) <= 1024
    devices = {"con", "prn", "aux", "nul"} | {
        f"{prefix}{n}" for prefix in ("com", "lpt") for n in range(1, 10)
    }
    assert all(
        len(part) <= 255
        and not part.endswith((".", " "))
        and part.split(".", 1)[0].casefold() not in devices
        for part in path.parts
    )
    assert not {".git", "__pycache__"}.intersection(path.parts)
    assert path.name not in {"cmd_config.json", ".env", "credentials"}
    assert not name.endswith(
        (".sqlite", ".sqlite3", ".db", ".privacy.json", ".pem", ".keystore", ".apk", ".pyc")
    )
    assert not blob.startswith(b"SQLite format 3\x00")
    assert not blob.startswith(
        (
            b"-----BEGIN PRIVATE KEY-----",
            b"-----BEGIN RSA PRIVATE KEY-----",
            b"-----BEGIN ENCRYPTED PRIVATE KEY-----",
        )
    )
    assert not any(
        marker in name
        for marker in ("memory_m4b4/", "/sealed/", "fixture_oracle", "/holdout/", "/baselines/")
    )
    assert len(blob) <= 8 * 1024 * 1024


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


def test_source_commit_and_zero_budget_do_not_create_new_authority():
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
        "previousDiagnosticDeliveryCommit",
        "diagnostic",
    }
    assert re.fullmatch(r"[a-f0-9]{40}", SOURCE_COMMIT) and SOURCE_COMMIT != "0" * 40
    assert_exact(
        {
            k: record[k]
            for k in (
                "task",
                "sourceCommit",
                "parentDeliveryCommit",
                "previousDiagnosticDeliveryCommit",
                "packageRoot",
                "format",
                "model",
                "requestLimit",
                "maxOutputTokens",
                "status",
            )
        },
        {
            "task": "M6.2",
            "sourceCommit": SOURCE_COMMIT,
            "parentDeliveryCommit": PARENT_DELIVERY,
            "previousDiagnosticDeliveryCommit": PREVIOUS_DELIVERY,
            "packageRoot": PACKAGE_ROOT,
            "format": "nianqing-dsh-handoff/4",
            "model": "deepseek-flash",
            "requestLimit": 0,
            "maxOutputTokens": 400,
            "status": "ZERO_NETWORK_NATIVE_ROUTE_DIAGNOSTIC_ONLY",
        },
    )
    assert_exact(
        record["requirements"],
        {
            "os": "Windows",
            "python": "3.12",
            "astrbot": "4.29.4",
            "executionOwner": "DSH",
            "providerId": "nianqing-deepseek-flash",
            "isolated": True,
            "zeroCallPreflight": True,
        },
    )
    assert_exact(
        record["budget"],
        {
            "originalCap": 37,
            "parentSpent": 9,
            "remaining": 28,
            "replies": 15,
            "extractions": 13,
            "realRequestsInThisPackage": 0,
            "outputTokensPerRequest": 400,
            "automaticRetry": False,
            "probeRequests": 0,
        },
    )
    assert_exact(
        record["continuation"],
        {
            "originalException": "UNKNOWN",
            "sourceFixQualified": False,
            "paidEnabled": False,
            "parentCalls": 9,
            "maxRemaining": 28,
        },
    )
    assert_exact(
        record["security"],
        {
            "noSecrets": True,
            "noPrivateUserData": True,
            "noProductionDatabase": True,
            "noProductionChanges": True,
            "noRealQQ": True,
            "noRealModelCalls": True,
        },
    )


def test_native_diagnostic_contract_is_exact_not_an_old_offline_replay_grant():
    assert_exact(
        manifest()["diagnostic"],
        {
            "legacySourceCommit": LEGACY_SOURCE,
            "candidateSourceCommit": CANDIDATE_SOURCE,
            "astrbotVersion": "4.29.4",
            "realContext": True,
            "nativeProvider": True,
            "fakeCredentialOnly": True,
            "httpTransportHardStop": True,
            "noProductionConfigRead": True,
            "dnsAndSocketBlocked": True,
            "currentRequestLimit": 0,
        },
    )


def test_persistence_is_explicitly_synthetic_without_production_downgrade():
    assert_exact(
        manifest()["persistence"],
        {
            "profile": "synthetic-windows-file-sync-v1",
            "productionProfile": "production-strict-v1",
            "scope": "fresh-isolated-M6-databases-only",
            "windowsDirectorySync": False,
            "productionWindowsWritesAllowed": False,
            "hardwarePowerLossVerified": False,
        },
    )
    payload = package()
    for name in ("minimum", "recommended"):
        example = json.loads(payload[f"source/experiments/memory_m6/profile.{name}.example.json"])
        assert example["allow_calls"] is False and example["allow_cloud"] is False
        assert example.get("persistence_profile", "production-strict-v1") == "production-strict-v1"


def test_public_package_hash_and_complete_inner_payload():
    assert sha((DELIVERY / "package.zip").read_bytes()) == manifest()["packageSha256"]
    payload = package()
    index = json.loads(payload["package-manifest.json"])
    assert set(payload) == set(index["files"]) | {"package-manifest.json"}
    assert len(payload) == 135
    for name, digest in index["files"].items():
        assert re.fullmatch(r"[a-f0-9]{64}", digest)
        assert sha(payload[name]) == digest
    expected = {
        "format": "nianqing-m62-diagnostic-package/1",
        "source_commit": SOURCE_COMMIT,
        "parent_delivery_commit": PARENT_DELIVERY,
        "previous_diagnostic_delivery_commit": PREVIOUS_DELIVERY,
        "legacy_source_commit": LEGACY_SOURCE,
        "candidate_source_commit": CANDIDATE_SOURCE,
        "schema": 9,
        "business_version": "v0.6.0a41",
        "astrbot_version": "4.29.4",
        "real_model_calls_by_codex": 0,
        "dsh_results": "PENDING_M62_DSH_REAL_PARENT_DIAGNOSIS",
        "qualification": "OBSERVATION_ONLY_NOT_ORIGINAL_FIX_OR_REAL_MODEL_ACCEPTANCE",
        "status": "ZERO_NETWORK_NATIVE_ROUTE_DIAGNOSTIC_ONLY",
        "original_exception_root_cause": "UNKNOWN",
        "paid_calls_enabled": False,
        "current_package_maximum_requests": 0,
        "remaining_authorization_requests": 28,
        "remaining_reply_requests": 15,
        "remaining_extraction_requests": 13,
        "max_output_tokens_per_request": 400,
        "automatic_retry": False,
        "model": "deepseek-flash",
        "provider_id": "nianqing-deepseek-flash",
        "production_data_or_credentials_included": False,
        "production_defaults_changed": False,
    }
    assert_exact({name: index[name] for name in expected}, expected)


def test_source_subset_and_bundled_tests_exclude_unrelated_private_or_paid_material():
    payload = package()
    index = json.loads(payload["package-manifest.json"])
    source = {
        name.removeprefix("source/"): blob
        for name, blob in payload.items()
        if name.startswith("source/")
    }
    assert len(source) == index["source_file_count"] == 127
    assert {name: sha(blob) for name, blob in source.items()} == index["source_file_sha256"]
    assert {
        "main.py",
        "LICENSE",
        "_conf_schema.json",
        "metadata.yaml",
        "pyproject.toml",
        "uv.lock",
        "nianqing/memory.py",
        "nianqing/storage.py",
        "nianqing/persistence.py",
        "nianqing/chat_diagnostics.py",
        "experiments/memory_m6/parent_snapshot.py",
        "experiments/memory_m6/transport_diagnosis.py",
        "experiments/memory_m6/real_chain.py",
        "experiments/memory_m6/network_barrier.py",
        "experiments/memory_m6/native_route.py",
        "experiments/memory_m5/harness.py",
        "experiments/daily_provider_eval/backend.py",
    } | set(ARCHIVES) | {v["map"] for v in ARCHIVES.values()} <= set(source)
    assert {name for name in source if name.startswith("tests/")} == BUNDLED_TESTS
    assert set(index["test_scope"]["included"]) == BUNDLED_TESTS
    assert "synthetic doubles" in index["test_scope"]["real_parent_acceptance"]
    assert "Not included" in index["test_scope"]["framework_integration_tests"]
    assert "experiments/memory_m6/dsh_once.py" not in source
    assert not any(name.startswith("experiments/memory_m6/handoff/") for name in source)
    assert not {"authorization.json", "m6-minimum-authorized.json", "dsh_once.py"} & set(payload)
    # Exact historical Git-object comparison is performed by the pinned builder.
    # This audit checks its complete source map without network or historical fetch.


def test_zip_has_no_runtime_database_credentials_unsafe_paths_or_unlisted_archive():
    with zipfile.ZipFile(DELIVERY / "package.zip") as archive:
        total = 0
        folded = set()
        archives = set()
        for entry in archive.infolist():
            assert entry.filename.startswith(PACKAGE_ROOT + "/")
            assert entry.filename.casefold() not in folded
            folded.add(entry.filename.casefold())
            assert stat.S_IFMT(entry.external_attr >> 16) == stat.S_IFREG
            assert not entry.is_dir()
            blob = archive.read(entry)
            assert_safe_file(entry.filename, blob)
            if entry.filename.endswith(".zip"):
                relative = entry.filename.removeprefix(PACKAGE_ROOT + "/source/")
                assert relative in ARCHIVES
                assert sha(blob) == ARCHIVES[relative]["sha"]
                archives.add(relative)
            total += entry.file_size
        assert archives == set(ARCHIVES)
        assert len(archive.infolist()) == 135 and total < 150 * 1024 * 1024


@pytest.mark.parametrize("archive_path", sorted(ARCHIVES))
def test_each_exact_source_reference_is_deeply_audited(archive_path):
    payload = package()
    expected = ARCHIVES[archive_path]
    blob = payload["source/" + archive_path]
    map_blob = payload["source/" + expected["map"]]
    assert sha(blob) == expected["sha"] and sha(map_blob) == expected["map_sha"]
    record = json.loads(map_blob)
    assert record["source_commit"] == expected["source"]
    assert record["delivery_commit"] == expected["delivery"]
    assert record["archive_sha256"] == expected["sha"]
    assert len(record["files"]) == expected["count"]
    assert sha(json.dumps(record["files"], sort_keys=True).encode()) == expected["files_sha"]
    with zipfile.ZipFile(io.BytesIO(blob)) as reference:
        assert reference.testzip() is None
        names = reference.namelist()
        assert len(names) == len(set(names)) == expected["count"]
        assert len({name.casefold() for name in names}) == len(names)
        assert set(names) == set(record["files"])
        for entry in reference.infolist():
            original = reference.read(entry)
            assert sha(original) == record["files"][entry.filename]
            assert stat.S_IFMT(entry.external_attr >> 16) in {0, stat.S_IFREG}
            assert not entry.is_dir() and not entry.filename.endswith(".zip")
            assert_safe_file(entry.filename, original)
    audit = json.loads(payload["package-manifest.json"])["source_archives"][archive_path]
    assert_exact(
        audit,
        {
            "source_commit": expected["source"],
            "delivery_commit": expected["delivery"],
            "archive_sha256": expected["sha"],
            "map_file_sha256": expected["map_sha"],
            "source_map_sha256": expected["files_sha"],
            "file_count": expected["count"],
            "every_file_hash_verified": True,
            "runtime_database_or_model_results_included": False,
            "scope": "Immutable source reference only; never an executable paid-call grant",
        },
    )
    assert set(json.loads(payload["package-manifest.json"])["source_archives"]) == set(ARCHIVES)


def test_plan_is_literal_zero_network_and_preserves_original_remaining_authorization():
    payload = package()
    expected = {
        "format": "nianqing-m62-zero-network-plan/1",
        "business_version": "v0.6.0a41",
        "schema": 9,
        "parent_delivery_commit": PARENT_DELIVERY,
        "previous_diagnostic_delivery_commit": PREVIOUS_DELIVERY,
        "legacy_source_commit": LEGACY_SOURCE,
        "candidate_source_commit": CANDIDATE_SOURCE,
        "astrbot_version": "4.29.4",
        "original_runtime": {
            "system": "Windows",
            "python": "3.12.10",
            "astrbot": "4.29.4",
            "sqlite": "3.49.1",
        },
        "historical_openai_httpx_identity": "NOT_RECORDED_NOT_BACKFILLED",
        "model": "deepseek-flash",
        "provider_id": "nianqing-deepseek-flash",
        "maximum_real_requests": 0,
        "maximum_http_interceptions_per_source": 1,
        "automatic_retry": False,
        "fake_credentials_only": True,
        "production_configuration_read": False,
        "original_maximum_requests": 37,
        "reported_parent_requests": 9,
        "remaining_maximum_requests": 28,
        "remaining_reply_requests": 15,
        "remaining_extraction_requests": 13,
        "max_output_tokens_per_request": 400,
        "paid_calls_enabled": False,
        "first_five_replayed_to_model": False,
        "original_root_cause_confirmed": False,
        "qualification": "NATIVE_ROUTE_DIAGNOSTIC_NOT_A_FIX_OR_PAID_CONTINUATION",
        "production_changes": False,
    }
    plan = json.loads(payload["plan.json"])
    assert_exact(plan, expected)
    tree = ast.parse(payload["source/experiments/memory_m6/transport_diagnosis.py"])
    constants = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and target.id in {
                "PARENT_DELIVERY",
                "PREVIOUS_DIAGNOSTIC_DELIVERY",
                "LEGACY_SOURCE",
                "CANDIDATE_SOURCE",
            }:
                constants[target.id] = ast.literal_eval(node.value)
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "contract"]
    assert len(functions) == 1 and len(functions[0].body) == 1
    returned = functions[0].body[0]
    assert isinstance(returned, ast.Return)

    class LiteralConstants(ast.NodeTransformer):
        def visit_Name(self, node):
            assert node.id in constants
            return ast.copy_location(ast.Constant(constants[node.id]), node)

    # No importing or calling packaged code: only its controlled literal return.
    literal = LiteralConstants().visit(returned.value)
    assert_exact(ast.literal_eval(literal), plan)


def test_outer_inner_instructions_are_identical_complete_and_link_to_local_files():
    payload = package()
    for name in DOCS:
        raw = (DELIVERY / name).read_bytes()
        assert payload[name] == raw
        text = raw.decode("utf-8")
        assert "TBD_" not in text
        for target in re.findall(r"\]\(([^)]+)\)", text):
            if target.startswith(("https://", "http://", "#")):
                continue
            file = target.split("#", 1)[0]
            if file:
                assert (DELIVERY / file).is_file(), (name, file)


def test_downloader_is_fixed_commit_and_never_executes_diagnostic_or_paid_campaign():
    script = (DELIVERY / "Get-M6.ps1").read_text(encoding="utf-8-sig")
    for name, value in {
        "sourceCommit": SOURCE_COMMIT,
        "parentDeliveryCommit": PARENT_DELIVERY,
        "previousDiagnosticDeliveryCommit": PREVIOUS_DELIVERY,
        "legacySourceCommit": LEGACY_SOURCE,
        "candidateSourceCommit": CANDIDATE_SOURCE,
    }.items():
        assert f"${name} = '{value}'" in script
    assert "'/handoff/dsh/M6/'" in script and "'/handoff/dsh/M6.2/'" not in script
    assert "ExpectedSumsSha256" in script and "AllowAutoRedirect = $false" in script
    assert "'M6.2'" in script and "'nianqing-dsh-handoff/4'" in script
    assert "'ZERO_NETWORK_NATIVE_ROUTE_DIAGNOSTIC_ONLY'" in script
    assert "Assert-IntegerValue $manifest.requestLimit 0" in script
    assert "Assert-IntegerValue $manifest.diagnostic.currentRequestLimit 0" in script
    assert "Assert-BooleanValue $manifest.continuation.paidEnabled $false" in script
    assert "'VERIFIED_EXTRACTED_NOT_RUN'" in script and "realModelCalls = 0" in script
    assert "'PENDING_DSH_ZERO_NETWORK_NATIVE_DIAGNOSTIC'" in script
    assert "'nianqing-m62-delivery-receipt/1'" in script
    for prohibited in (
        "Invoke-Expression",
        "START_EXECUTION",
        "Start-Process",
        "python.exe",
        "iex ",
    ):
        assert prohibited not in script
    assert "m6-minimum-authorized.json" in script and "ZIP_OLD_ROOT_GRANT_REFUSED" in script
    assert "dsh_once.py" in script and "ZIP_OLD_CURRENT_LAUNCHER_REFUSED" in script
    assert "candidate-source2d.zip" in script and "legacy-source64.zip" in script


def test_new_delivery_rule_is_persisted_for_future_agents():
    policy = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    for value in ("handoff/dsh/<任务编号>/", "manifest.json", "SHA256SUMS", "package.zip"):
        assert value in policy
    assert (ROOT / "handoff/dsh/README.md").is_file()
