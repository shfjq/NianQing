"""Build the independent M6.2 handoff from immutable Git objects only.

No AstrBot modules, runtime databases, Provider configuration, network clients or
credentials are loaded. The six reviewed documents are supplied separately in a
flat, disposable build stage. A completed package is not a diagnostic result.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import os
import re
import stat
import subprocess
import zipfile
from pathlib import Path, PurePosixPath

REPOSITORY = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = "nianqing-m62-native-zero-dsh-20261204"
PARENT = "227cb949574ab5aa7a3f93f4b5d6ef96b0a05cdc"
PREVIOUS = "c8701e30e900bea7dd5d1fd01c98135f5bc675ee"
LEGACY = "64e8cf41a62b9e7d15931202a3f9f8830fe9365d"
CANDIDATE = "2d4bd579491f1cea2e05b1236fbc06c501d44d40"
DOCS = (
    "README.md",
    "WINDOWS-LIMITATIONS.md",
    "TEST-REPORT.md",
    "INVESTIGATION.md",
    "OFFLINE-REPORT.md",
    "CONTINUATION.md",
)
FILES = (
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
)
TOP = frozenset(
    {"main.py", "LICENSE", "metadata.yaml", "_conf_schema.json", "pyproject.toml", "uv.lock"}
)
PREFIXES = (
    "nianqing/",
    "experiments/daily_provider_eval/",
    "experiments/memory_m5/",
    "experiments/memory_m6/",
)
EXPLICIT_TESTS = frozenset(
    {
        "tests/test_m62_network_barrier.py",
        "tests/test_m62_native_route.py",
        "tests/test_m62_real_chain.py",
        "tests/test_m62_transport_diagnosis.py",
        "tests/test_m61_parent_snapshot.py",
        "tests/test_chat_diagnostics.py",
        "tests/test_native_persistence.py",
    }
)
REQUIRED_SOURCE = (
    TOP
    | EXPLICIT_TESTS
    | {
        "nianqing/storage.py",
        "nianqing/memory.py",
        "nianqing/persistence.py",
        "nianqing/chat_diagnostics.py",
        "experiments/memory_m6/parent_snapshot.py",
        "experiments/memory_m6/transport_diagnosis.py",
        "experiments/memory_m6/real_chain.py",
        "experiments/memory_m6/network_barrier.py",
        "experiments/memory_m6/native_route.py",
        "experiments/memory_m6/legacy-source64.zip",
        "experiments/memory_m6/legacy-source-map.json",
        "experiments/memory_m6/candidate-source2d.zip",
        "experiments/memory_m6/candidate-source-map.json",
    }
)
ARCHIVES = {
    "experiments/memory_m6/legacy-source64.zip": {
        "map": "experiments/memory_m6/legacy-source-map.json",
        "count": 124,
        "source": LEGACY,
        "delivery": PARENT,
        "archive_sha256": "b555954f674aa303a928223a1c92b269c90b8107c32604063c75a4129ab734cf",
        "map_sha256": "9d1a84e5d0f490396338c2c44750653da70a4ca7a6b035320bc8089983958b77",
    },
    "experiments/memory_m6/candidate-source2d.zip": {
        "map": "experiments/memory_m6/candidate-source-map.json",
        "count": 99,
        "source": CANDIDATE,
        "delivery": PREVIOUS,
        "archive_sha256": "a437c9ae0ccffa776fca1e17047d82001be466d0992ba91585877ded409affef",
        "map_sha256": "6280c1a374c0a7306bfd3295353d58d1dd5964958b1b3385b0e6ccf9d83a0f3f",
        "source_map_sha256": "089bc8ef845728692574305d7f30174f222f31df1e79aafad2ab4ba5e0fa21b8",
    },
}
_CONSTANTS = {
    "PARENT_DELIVERY": PARENT,
    "PREVIOUS_DIAGNOSTIC_DELIVERY": PREVIOUS,
    "LEGACY_SOURCE": LEGACY,
    "CANDIDATE_SOURCE": CANDIDATE,
}
_STAGE_FILES = frozenset(FILES) | {
    "manifest.template.json",
    "test_dsh_m6_powershell.py",
    "driver-preview.ps1",
    "plan.json",
    "package-build.json",
}


class BuildRefused(ValueError):
    """All messages are fixed builder reason codes, never file contents."""


class Parser(argparse.ArgumentParser):
    def error(self, _message):
        raise BuildRefused("M62_PACKAGE_INVALID_ARGUMENTS")


def require(condition, code):
    if not condition:
        raise BuildRefused(code)


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def encoded(value):
    return (
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"
    ).encode()


def valid_source(source):
    return (
        type(source) is str
        and re.fullmatch(r"[0-9a-f]{40}", source) is not None
        and source != "0" * 40
    )


def included(name):
    if (
        name.startswith("experiments/memory_m6/handoff/")
        or name == "experiments/memory_m6/dsh_once.py"
    ):
        return False
    return name in TOP or name in EXPLICIT_TESTS or name.startswith(PREFIXES)


def audit_blob(name, blob, *, allow_source_zip=False):
    path = PurePosixPath(name)
    require(
        not path.is_absolute() and path.parts and ".." not in path.parts and "\\" not in name,
        "M62_PACKAGE_PATH_REFUSED",
    )
    require(
        name == path.as_posix() and not set(':<>"|?*').intersection(name),
        "M62_PACKAGE_PATH_REFUSED",
    )
    devices = {"con", "prn", "aux", "nul"} | {
        f"{prefix}{n}" for prefix in ("com", "lpt") for n in range(1, 10)
    }
    require(
        not any(
            part.endswith((".", " ")) or part.split(".", 1)[0].casefold() in devices
            for part in path.parts
        ),
        "M62_PACKAGE_PATH_REFUSED",
    )
    require(not {".git", "__pycache__"}.intersection(path.parts), "M62_PACKAGE_PATH_REFUSED")
    require(len(blob) <= 8 * 1024 * 1024, "M62_PACKAGE_BLOB_BUDGET_REFUSED")
    require(not any(ord(char) < 32 for char in name), "M62_PACKAGE_PATH_REFUSED")
    require(
        path.name not in {".env", "credentials", "cmd_config.json"},
        "M62_PACKAGE_PRIVATE_FILE_REFUSED",
    )
    require(
        not name.endswith(
            (".sqlite", ".sqlite3", ".db", ".privacy.json", ".pem", ".apk", ".keystore", ".pyc")
        ),
        "M62_PACKAGE_PRIVATE_FILE_REFUSED",
    )
    require(not blob.startswith(b"SQLite format 3\x00"), "M62_PACKAGE_DATABASE_REFUSED")
    require(
        not blob.startswith(
            (
                b"-----BEGIN PRIVATE KEY-----",
                b"-----BEGIN RSA PRIVATE KEY-----",
                b"-----BEGIN ENCRYPTED PRIVATE KEY-----",
            )
        ),
        "M62_PACKAGE_PRIVATE_FILE_REFUSED",
    )
    require(
        not any(
            part in name
            for part in ("/holdout/", "/sealed/", "fixture_oracle", "memory_m4b4/", "/baselines/")
        ),
        "M62_PACKAGE_UNRELATED_MATERIAL_REFUSED",
    )
    require(not name.endswith(".zip") or allow_source_zip, "M62_PACKAGE_UNLISTED_ARCHIVE_REFUSED")


def inspect_archive(name, archive, source_map):
    require(name in ARCHIVES, "M62_PACKAGE_UNLISTED_ARCHIVE_REFUSED")
    contract = ARCHIVES[name]
    require(
        sha(archive) == contract["archive_sha256"] and sha(source_map) == contract["map_sha256"],
        "M62_PACKAGE_ARCHIVE_BYTES_CHANGED",
    )
    index = json.loads(source_map)
    files = index.get("files")
    require(
        type(files) is dict and len(files) == contract["count"], "M62_PACKAGE_ARCHIVE_MAP_REFUSED"
    )
    require(
        index.get("source_commit") == contract["source"]
        and index.get("delivery_commit") == contract["delivery"],
        "M62_PACKAGE_ARCHIVE_IDENTITY_REFUSED",
    )
    require(
        index.get("archive_sha256") == contract["archive_sha256"], "M62_PACKAGE_ARCHIVE_MAP_REFUSED"
    )
    canonical = sha(json.dumps(files, sort_keys=True).encode())
    require(
        "source_map_sha256" not in contract or canonical == contract["source_map_sha256"],
        "M62_PACKAGE_ARCHIVE_MAP_REFUSED",
    )
    with zipfile.ZipFile(io.BytesIO(archive)) as handle:
        names = handle.namelist()
        require(
            handle.testzip() is None and len(names) == len(set(names)) == contract["count"],
            "M62_PACKAGE_ARCHIVE_ENTRIES_REFUSED",
        )
        require(
            set(names) == set(files) and len({name.casefold() for name in names}) == len(names),
            "M62_PACKAGE_ARCHIVE_ENTRIES_REFUSED",
        )
        for entry in handle.infolist():
            require(
                stat.S_IFMT(entry.external_attr >> 16) in {0, stat.S_IFREG}
                and entry.file_size <= 8 * 1024 * 1024,
                "M62_PACKAGE_ARCHIVE_ENTRIES_REFUSED",
            )
            blob = handle.read(entry)
            audit_blob(entry.filename, blob)
            require(sha(blob) == files[entry.filename], "M62_PACKAGE_ARCHIVE_BYTES_CHANGED")
    return {
        "source_commit": contract["source"],
        "delivery_commit": contract["delivery"],
        "archive_sha256": sha(archive),
        "map_file_sha256": sha(source_map),
        "source_map_sha256": canonical,
        "file_count": len(files),
        "every_file_hash_verified": True,
        "runtime_database_or_model_results_included": False,
        "scope": "Immutable source reference only; never an executable paid-call grant",
    }


def _literal(node, constants):
    if isinstance(node, ast.Name) and node.id in constants:
        return constants[node.id]
    if isinstance(node, ast.Constant) and type(node.value) in {str, int, bool, type(None)}:
        return node.value
    if isinstance(node, ast.Dict):
        return {
            _literal(key, constants): _literal(value, constants)
            for key, value in zip(node.keys, node.values, strict=True)
        }
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_literal(value, constants) for value in node.elts]
    raise BuildRefused("M62_PACKAGE_PLAN_NOT_LITERAL")


def contract_from_source(blob):
    tree = ast.parse(blob.decode("utf-8"))
    constants = {}
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id in _CONSTANTS
        ):
            constants[node.targets[0].id] = ast.literal_eval(node.value)
    require(constants == _CONSTANTS, "M62_PACKAGE_PLAN_IDENTITY_REFUSED")
    functions = [
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "contract"
    ]
    require(
        len(functions) == 1
        and len(functions[0].body) == 1
        and isinstance(functions[0].body[0], ast.Return),
        "M62_PACKAGE_PLAN_NOT_LITERAL",
    )
    plan = _literal(functions[0].body[0].value, constants)
    expected = {
        "format": "nianqing-m62-zero-network-plan/1",
        "business_version": "v0.6.0a41",
        "schema": 9,
        "parent_delivery_commit": PARENT,
        "previous_diagnostic_delivery_commit": PREVIOUS,
        "legacy_source_commit": LEGACY,
        "candidate_source_commit": CANDIDATE,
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
    require(
        type(plan) is dict
        and plan == expected
        and all(type(plan[k]) is type(v) for k, v in expected.items()),
        "M62_PACKAGE_PLAN_BUDGET_REFUSED",
    )
    return plan


def outer_manifest(source, package_sha):
    require(valid_source(source), "M62_PACKAGE_FIXED_COMMIT_REQUIRED")
    return {
        "task": "M6.2",
        "sourceCommit": source,
        "packageSha256": package_sha,
        "packageRoot": PACKAGE_ROOT,
        "model": "deepseek-flash",
        "requestLimit": 0,
        "maxOutputTokens": 400,
        "format": "nianqing-dsh-handoff/4",
        "files": list(FILES),
        "requirements": {
            "os": "Windows",
            "python": "3.12",
            "astrbot": "4.29.4",
            "executionOwner": "DSH",
            "providerId": "nianqing-deepseek-flash",
            "isolated": True,
            "zeroCallPreflight": True,
        },
        "budget": {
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
        "security": {
            "noSecrets": True,
            "noPrivateUserData": True,
            "noProductionDatabase": True,
            "noProductionChanges": True,
            "noRealQQ": True,
            "noRealModelCalls": True,
        },
        "status": "ZERO_NETWORK_NATIVE_ROUTE_DIAGNOSTIC_ONLY",
        "persistence": {
            "profile": "synthetic-windows-file-sync-v1",
            "productionProfile": "production-strict-v1",
            "scope": "fresh-isolated-M6-databases-only",
            "windowsDirectorySync": False,
            "productionWindowsWritesAllowed": False,
            "hardwarePowerLossVerified": False,
        },
        "parentDeliveryCommit": PARENT,
        "continuation": {
            "originalException": "UNKNOWN",
            "sourceFixQualified": False,
            "paidEnabled": False,
            "parentCalls": 9,
            "maxRemaining": 28,
        },
        "previousDiagnosticDeliveryCommit": PREVIOUS,
        "diagnostic": {
            "legacySourceCommit": LEGACY,
            "candidateSourceCommit": CANDIDATE,
            "astrbotVersion": "4.29.4",
            "realContext": True,
            "nativeProvider": True,
            "fakeCredentialOnly": True,
            "httpTransportHardStop": True,
            "noProductionConfigRead": True,
            "dnsAndSocketBlocked": True,
            "currentRequestLimit": 0,
        },
    }


def _git(repo, *arguments):
    environment = {
        key: os.environ[key]
        for key in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG", "LC_ALL")
        if key in os.environ
    }
    environment.update(
        GIT_NO_LAZY_FETCH="1",
        GIT_ALLOW_PROTOCOL="",
        GIT_TERMINAL_PROMPT="0",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
    )
    return subprocess.check_output(
        ["git", "--no-replace-objects", *arguments],
        cwd=repo,
        stderr=subprocess.DEVNULL,
        env=environment,
    )


def read_source(repo, source):
    require(valid_source(source), "M62_PACKAGE_FIXED_COMMIT_REQUIRED")
    require(
        _git(repo, "cat-file", "-t", source).strip() == b"commit",
        "M62_PACKAGE_FIXED_COMMIT_REQUIRED",
    )
    selected = {}
    for entry in _git(repo, "ls-tree", "-rz", "--full-tree", source).split(b"\x00"):
        if not entry:
            continue
        head, name = entry.split(b"\t", 1)
        path = name.decode("utf-8")
        if not included(path):
            continue
        mode, kind, _object = head.split(b" ", 2)
        require(
            mode in {b"100644", b"100755"} and kind == b"blob", "M62_PACKAGE_SOURCE_MODE_REFUSED"
        )
        require(
            int(_git(repo, "cat-file", "-s", source + ":" + path)) <= 8 * 1024 * 1024,
            "M62_PACKAGE_BLOB_BUDGET_REFUSED",
        )
        blob = _git(repo, "show", source + ":" + path)
        audit_blob(path, blob, allow_source_zip=path in ARCHIVES)
        selected[path] = blob
    require(REQUIRED_SOURCE <= set(selected), "M62_PACKAGE_REQUIRED_SOURCE_MISSING")
    require(
        len(selected) <= 512 and len({p.casefold() for p in selected}) == len(selected),
        "M62_PACKAGE_SOURCE_BUDGET_REFUSED",
    )
    require(
        sum(map(len, selected.values())) <= 100 * 1024 * 1024, "M62_PACKAGE_SOURCE_BUDGET_REFUSED"
    )
    return selected


def _stage(stage, repo):
    stage = Path(stage).absolute()
    for path in (stage, *stage.parents):
        require(not path.is_symlink() and not path.is_junction(), "M62_PACKAGE_STAGE_REFUSED")
    require(
        stage.is_dir() and not stage.resolve().is_relative_to(repo.resolve()),
        "M62_PACKAGE_STAGE_REFUSED",
    )
    require(
        all(p.is_file() and not p.is_symlink() and p.name in _STAGE_FILES for p in stage.iterdir()),
        "M62_PACKAGE_STAGE_CONTENTS_REFUSED",
    )
    require(
        all((stage / name).is_file() for name in (*DOCS, "Get-M6.ps1")),
        "M62_PACKAGE_STAGE_DOCUMENTS_MISSING",
    )
    require(
        all((stage / name).stat().st_size <= 1024 * 1024 for name in (*DOCS, "Get-M6.ps1")),
        "M62_PACKAGE_BLOB_BUDGET_REFUSED",
    )
    return stage


def _atomic(path, blob):
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("xb") as stream:
        stream.write(blob)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def build(source, stage, *, outer=False, repo=REPOSITORY):
    stage = _stage(stage, Path(repo))
    selected = read_source(Path(repo), source)
    documents = {name: (stage / name).read_bytes() for name in DOCS}
    if outer:
        script = (stage / "Get-M6.ps1").read_text(encoding="utf-8-sig")
        require(f"$sourceCommit = '{source}'" in script, "M62_PACKAGE_DOWNLOADER_PIN_REFUSED")
        require(
            not any(re.search(rb"TBD_[A-Z_]*COMMIT", body) for body in documents.values()),
            "M62_PACKAGE_DOCUMENT_COMMIT_PENDING",
        )
    references = {
        name: inspect_archive(name, selected[name], selected[record["map"]])
        for name, record in ARCHIVES.items()
    }
    plan = contract_from_source(selected["experiments/memory_m6/transport_diagnosis.py"])
    payload = {"source/" + name: blob for name, blob in selected.items()}
    payload.update(documents)
    payload["plan.json"] = encoded(plan)
    for name, blob in payload.items():
        audit_blob(name, blob, allow_source_zip=name.removeprefix("source/") in ARCHIVES)
    index = {
        "format": "nianqing-m62-diagnostic-package/1",
        "source_commit": source,
        "business_version": "v0.6.0a41",
        "schema": 9,
        "astrbot_version": "4.29.4",
        "parent_delivery_commit": PARENT,
        "previous_diagnostic_delivery_commit": PREVIOUS,
        "legacy_source_commit": LEGACY,
        "candidate_source_commit": CANDIDATE,
        "status": "ZERO_NETWORK_NATIVE_ROUTE_DIAGNOSTIC_ONLY",
        "current_package_maximum_requests": 0,
        "remaining_authorization_requests": 28,
        "remaining_reply_requests": 15,
        "remaining_extraction_requests": 13,
        "max_output_tokens_per_request": 400,
        "provider_id": "nianqing-deepseek-flash",
        "model": "deepseek-flash",
        "paid_calls_enabled": False,
        "automatic_retry": False,
        "original_exception_root_cause": "UNKNOWN",
        "dsh_results": "PENDING_M62_DSH_REAL_PARENT_DIAGNOSIS",
        "real_model_calls_by_codex": 0,
        "production_data_or_credentials_included": False,
        "production_defaults_changed": False,
        "qualification": "OBSERVATION_ONLY_NOT_ORIGINAL_FIX_OR_REAL_MODEL_ACCEPTANCE",
        "source_scope": "Required immutable code subset, not the full repository or a production deployment.",
        "test_scope": {
            "included": sorted(EXPLICIT_TESTS),
            "framework_integration_tests": "Not included: no claim that this subset is the full regression suite.",
            "real_parent_acceptance": "No real DSH parent or responses are packaged; included tests explicitly use synthetic doubles.",
        },
        "source_archives": references,
        "source_file_count": len(selected),
        "source_file_sha256": {name: sha(blob) for name, blob in sorted(selected.items())},
        "files": {name: sha(blob) for name, blob in sorted(payload.items())},
        "hash_scope": "Every payload except this manifest itself; integrity is not cross-rollback freshness.",
        "omitted_materials": [
            "Current paid-call grants and dsh_once launcher",
            "Oracle/holdout/sealed review material",
            "Actual DSH databases, journals, contexts or replies",
            "Credentials and unrelated archives",
        ],
    }
    payload["package-manifest.json"] = encoded(index)
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as output:
        for name, blob in sorted(payload.items()):
            entry = zipfile.ZipInfo(PACKAGE_ROOT + "/" + name, date_time=(2026, 12, 4, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | 0o644) << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            output.writestr(entry, blob)
    packet = archive.getvalue()
    _atomic(stage / "package.zip", packet)
    _atomic(stage / "plan.json", payload["plan.json"])
    if outer:
        manifest = outer_manifest(source, sha(packet))
        _atomic(stage / "manifest.json", encoded(manifest))
        sums = "".join(
            sha((stage / name).read_bytes()) + "  " + name + "\n"
            for name in sorted(FILES)
            if name != "SHA256SUMS"
        )
        _atomic(stage / "SHA256SUMS", sums.encode("ascii"))
    report = {
        "format": "nianqing-m62-package-build/1",
        "source_commit": source,
        "package_sha256": sha(packet),
        "zip_bytes": len(packet),
        "source_file_count": len(selected),
        "payload_file_count": len(payload),
        "uncompressed_bytes": sum(map(len, payload.values())),
        "source_file_sha256": index["source_file_sha256"],
        "source_archives": references,
        "outer_manifest_written": outer,
        "outer_file_count": 10 if outer else None,
        "checksum_count": 9 if outer else None,
        "real_model_calls": 0,
        "production_data_read": False,
        "dsh_diagnostic_executed": False,
        "verification_scope": "Exact Git bytes, source archive maps, path/magic checks; not universal secret detection, Windows or model acceptance.",
    }
    _atomic(stage / "package-build.json", encoded(report))
    return report


def main(argv=None):
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--source", required=True, help="Exact 40-character immutable tool source Commit"
    )
    parser.add_argument("--stage", type=Path, default=Path("/tmp/m62-delivery-stage"))
    parser.add_argument(
        "--outer",
        action="store_true",
        help="Seal manifest and nine checksums after source pin/doc review",
    )
    try:
        args = parser.parse_args(argv)
        require(valid_source(args.source), "M62_PACKAGE_FIXED_COMMIT_REQUIRED")
        report = build(args.source, args.stage, outer=args.outer)
    except (
        BuildRefused,
        OSError,
        ValueError,
        SyntaxError,
        TypeError,
        subprocess.CalledProcessError,
        zipfile.BadZipFile,
    ) as error:
        code = error.args[0] if type(error) is BuildRefused else "M62_PACKAGE_BUILD_UNVERIFIED"
        print(json.dumps({"status": "REFUSED", "reason": code, "real_model_calls": 0}))
        return 2
    print(
        json.dumps(
            {key: value for key, value in report.items() if key != "source_file_sha256"}, indent=2
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
