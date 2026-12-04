#!/usr/bin/env python3
"""Exercise the M6.2 zero-network native-route diagnostic delivery offline; never run package commands.

This is a standalone runner, not a pytest test or a Windows qualification claim.
Only Receive-FixedFile is replaced, using its PowerShell AST extent. All checksum,
manifest, archive, extraction and receipt code is the original source. Fixtures and
all failures remain under the fresh output directory for independent inspection.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
DELIVERY = REPOSITORY / "handoff" / "dsh" / "M6"
FILES = (
    "README.md",
    "manifest.json",
    "package.zip",
    "Get-M6.ps1",
    "WINDOWS-LIMITATIONS.md",
    "TEST-REPORT.md",
    "INVESTIGATION.md",
    "OFFLINE-REPORT.md",
    "CONTINUATION.md",
)
SOURCE_COMMIT = "2e43e30458592e55880ef39363fe63f6a5726b37"
PARENT_DELIVERY_COMMIT = "227cb949574ab5aa7a3f93f4b5d6ef96b0a05cdc"
PREVIOUS_DIAGNOSTIC_DELIVERY_COMMIT = "c8701e30e900bea7dd5d1fd01c98135f5bc675ee"
LEGACY_SOURCE_COMMIT = "64e8cf41a62b9e7d15931202a3f9f8830fe9365d"
CANDIDATE_SOURCE_COMMIT = "2d4bd579491f1cea2e05b1236fbc06c501d44d40"
PACKAGE_ROOT = "nianqing-m62-native-zero-dsh-20261204"
REQUIRED_PACKAGE_FILES = (
    "README.md",
    "WINDOWS-LIMITATIONS.md",
    "TEST-REPORT.md",
    "INVESTIGATION.md",
    "OFFLINE-REPORT.md",
    "CONTINUATION.md",
    "plan.json",
    "source/main.py",
    "source/nianqing/chat_diagnostics.py",
    "source/nianqing/persistence.py",
    "source/experiments/memory_m6/continuation.py",
    "source/experiments/memory_m6/parent_snapshot.py",
    "source/experiments/memory_m6/offline_replay.py",
    "source/experiments/memory_m6/transport_diagnosis.py",
    "source/experiments/memory_m6/real_chain.py",
    "source/experiments/memory_m6/network_barrier.py",
    "source/experiments/memory_m6/native_route.py",
    "source/experiments/memory_m6/candidate-source2d.zip",
    "source/experiments/memory_m6/candidate-source-map.json",
    "source/experiments/memory_m6/legacy-source64.zip",
    "source/experiments/memory_m6/legacy-source-map.json",
)
FORBIDDEN_ROOT_FILES = ("authorization.json", "m6-minimum-authorized.json")
FORBIDDEN_CURRENT_LAUNCHERS = ("dsh_once.py", "source/experiments/memory_m6/dsh_once.py")
FIXTURE_COMMIT = "0123456789abcdef0123456789abcdef01234567"
SENSITIVE_MARKER = "SYNTHETIC_SENSITIVE_ERROR_DO_NOT_SERIALIZE"

DRIVER = r"""param(
    [string]$SourceScript,
    [string]$FixtureDirectory,
    [string]$Destination,
    [string]$Commit,
    [string]$ExpectedSumsSha256,
    [string]$AstEvidence,
    [string]$DownloadAudit
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$utf8 = [System.Text.UTF8Encoding]::new($false, $true)
$source = [System.IO.File]::ReadAllText($SourceScript, $utf8)
$tokens = $null
$parseErrors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseInput(
    $source, $SourceScript, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count -ne 0) { throw 'ORIGINAL_POWERSHELL_PARSE_FAILED' }
$definitions = @($ast.FindAll({ param($node)
    $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
    $node.Name -ceq 'Receive-FixedFile'
}, $true))
if ($definitions.Count -ne 1) { throw 'DOWNLOAD_FUNCTION_NOT_UNIQUE' }
$extent = $definitions[0].Extent
$prefix = $source.Substring(0, $extent.StartOffset)
$suffix = $source.Substring($extent.EndOffset)
$mock = @'
function Receive-FixedFile {
    param([string]$Name, [long]$MaximumBytes)
    if (@('SHA256SUMS', 'README.md', 'manifest.json', 'package.zip', 'Get-M6.ps1', 'WINDOWS-LIMITATIONS.md', 'TEST-REPORT.md', 'INVESTIGATION.md', 'OFFLINE-REPORT.md', 'CONTINUATION.md') -cnotcontains $Name) {
        throw 'MOCK_UNEXPECTED_DOWNLOAD_NAME'
    }
    [System.IO.File]::AppendAllText($DownloadAudit, $Name + "`n", $utf8)
    $fixturePath = Join-Path $FixtureDirectory $Name
    if (-not (Test-Path -LiteralPath $fixturePath -PathType Leaf)) {
        throw 'SYNTHETIC_SENSITIVE_ERROR_DO_NOT_SERIALIZE https://fixture.invalid/private'
    }
    $inputStream = $null
    $outputStream = $null
    try {
        $inputStream = [System.IO.File]::OpenRead($fixturePath)
        if ($inputStream.Length -eq 0 -or $inputStream.Length -gt $MaximumBytes) {
            throw 'MOCK_DOWNLOAD_SIZE_REFUSED'
        }
        $outputStream = [System.IO.File]::Open(
            (Join-Path $fullDestination $Name), [System.IO.FileMode]::CreateNew,
            [System.IO.FileAccess]::Write, [System.IO.FileShare]::None)
        $inputStream.CopyTo($outputStream)
        $outputStream.Flush($true)
    }
    finally {
        if ($null -ne $outputStream) { $outputStream.Dispose() }
        if ($null -ne $inputStream) { $inputStream.Dispose() }
    }
}
'@
$modified = $prefix + $mock + $suffix
if ($modified.Substring(0, $prefix.Length) -cne $prefix -or
    $modified.Substring($prefix.Length + $mock.Length) -cne $suffix) {
    throw 'NON_DOWNLOAD_SOURCE_CHANGED'
}
$modifiedTokens = $null
$modifiedErrors = $null
[void][System.Management.Automation.Language.Parser]::ParseInput(
    $modified, [ref]$modifiedTokens, [ref]$modifiedErrors)
if ($modifiedErrors.Count -ne 0) { throw 'MOCKED_POWERSHELL_PARSE_FAILED' }

# A rejecting WebRequest creator prevents the production downloader's HTTP form
# from making a request if it is ever reached accidentally. No HTTP is sent by
# these checks; Create throws before DNS, connection or GetResponse.
Add-Type -TypeDefinition @"
#pragma warning disable SYSLIB0014
public sealed class M6OfflineRequestCreator : System.Net.IWebRequestCreate {
    public System.Net.WebRequest Create(System.Uri uri) {
        throw new System.InvalidOperationException("OFFLINE_HTTP_DENIED");
    }
}
"@
$creator = [M6OfflineRequestCreator]::new()
if (-not [System.Net.WebRequest]::RegisterPrefix('http://', $creator) -or
    -not [System.Net.WebRequest]::RegisterPrefix('https://', $creator)) {
    throw 'OFFLINE_HTTP_GUARD_REGISTRATION_FAILED'
}
foreach ($uri in @('http://fixture.invalid/', 'https://raw.githubusercontent.com/')) {
    $blocked = $false
    try { [void][System.Net.HttpWebRequest]::Create([Uri]$uri) }
    catch {
        if ($_.Exception.ToString().Contains('OFFLINE_HTTP_DENIED')) { $blocked = $true }
        else { throw }
    }
    if (-not $blocked) { throw 'OFFLINE_HTTP_GUARD_NOT_EFFECTIVE' }
}
$subjectPath = Join-Path ([System.IO.Path]::GetDirectoryName($AstEvidence)) 'mocked-subject.ps1'
[System.IO.File]::WriteAllText($subjectPath, $modified, $utf8)
$evidence = [ordered]@{
    parser = 'System.Management.Automation.Language.Parser'
    sourceSha256 = (Get-FileHash -LiteralPath $SourceScript -Algorithm SHA256).Hash.ToLowerInvariant()
    mockedSubjectSha256 = (Get-FileHash -LiteralPath $subjectPath -Algorithm SHA256).Hash.ToLowerInvariant()
    replacementFunction = 'Receive-FixedFile'
    originalFunctionStartOffset = $extent.StartOffset
    originalFunctionEndOffset = $extent.EndOffset
    unchangedPrefix = $true
    unchangedSuffix = $true
    originalParseErrors = $parseErrors.Count
    modifiedParseErrors = $modifiedErrors.Count
    networkGuard = 'HTTP/HTTPS WebRequest creators reject before any request'
    realModelCalls = 0
}
[System.IO.File]::WriteAllText(
    $AstEvidence, ($evidence | ConvertTo-Json -Depth 4) + "`n", $utf8)
$global:LASTEXITCODE = 0
& $subjectPath -Commit $Commit -Destination $Destination `
    -ExpectedSumsSha256 $ExpectedSumsSha256
exit $LASTEXITCODE
"""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as target:
        json.dump(value, target, ensure_ascii=True, indent=2)
        target.write("\n")


def read_manifest(directory: Path) -> dict:
    return json.loads((directory / "manifest.json").read_text(encoding="utf-8"))


def replace_manifest(directory: Path, manifest: dict) -> None:
    # Fixture mutation only: the public delivery is never modified.
    (directory / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=True, indent=2) + "\n", encoding="utf-8"
    )


def write_sums(directory: Path) -> str:
    (directory / "SHA256SUMS").write_text(
        "".join(f"{sha256(directory / name)}  {name}\n" for name in FILES),
        encoding="ascii",
    )
    # Independently computed Python digest becomes the script's command-line pin.
    return sha256(directory / "SHA256SUMS")


def append_zip(directory: Path, name: str, *, mode: int | None = None) -> None:
    entry = zipfile.ZipInfo(f"{PACKAGE_ROOT}/{name}")
    entry.create_system = 3
    entry.external_attr = (stat.S_IFREG | 0o644 if mode is None else mode) << 16
    with zipfile.ZipFile(directory / "package.zip", "a") as archive:
        archive.writestr(entry, b"synthetic offline fixture\n")


def remove_zip_entry(directory: Path, name: str) -> None:
    """Rebuild only a local fixture; leave the public archive untouched."""
    package = directory / "package.zip"
    rewritten = directory / "package-rebuilt.zip"
    target = f"{PACKAGE_ROOT}/{name}"
    with zipfile.ZipFile(package) as original:
        entries = original.infolist()
        if sum(entry.filename == target for entry in entries) != 1:
            raise AssertionError("Missing-document fixture needs one original document")
        with zipfile.ZipFile(rewritten, "x") as replacement:
            replacement.comment = original.comment
            for entry in entries:
                if entry.filename != target:
                    replacement.writestr(entry, original.read(entry))
    rewritten.replace(package)


def refresh_package_pin(directory: Path) -> None:
    manifest = read_manifest(directory)
    manifest["packageSha256"] = sha256(directory / "package.zip")
    replace_manifest(directory, manifest)


def snapshot(directory: Path) -> dict[str, str]:
    return {
        str(path.relative_to(directory)): sha256(path)
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def validate_success(destination: Path) -> dict:
    bundle = destination / "extracted" / PACKAGE_ROOT
    downloader = (destination / "Get-M6.ps1").read_text(encoding="utf-8")
    if "$Commit + '/handoff/dsh/M6/' + $Name" not in downloader:
        raise AssertionError("Diagnostic task must still download from the fixed M6 directory")
    if "/handoff/dsh/M6.2/" in downloader:
        raise AssertionError("Task identifier was incorrectly used as the delivery directory")
    # Compare every independently extracted byte with Python's read of the ZIP.
    # This inspects the archive; Python does not extract it or run package code.
    with zipfile.ZipFile(destination / "package.zip") as archive:
        entries = archive.infolist()
        expected = {}
        for entry in entries:
            if entry.is_dir():
                continue
            expected[entry.filename] = hashlib.sha256(archive.read(entry)).hexdigest()
        actual = snapshot(destination / "extracted")
        if actual != expected:
            raise AssertionError("Extracted files differ from independently read ZIP payload")
        manifest = read_manifest(destination)
        if manifest["sourceCommit"] != SOURCE_COMMIT:
            raise AssertionError("Success fixture changed the frozen source commit")
        if manifest["parentDeliveryCommit"] != PARENT_DELIVERY_COMMIT:
            raise AssertionError("Success fixture changed the parent delivery association")
        if manifest["previousDiagnosticDeliveryCommit"] != PREVIOUS_DIAGNOSTIC_DELIVERY_COMMIT:
            raise AssertionError("Success fixture changed the prior M6.1 diagnostic delivery")
        if manifest["diagnostic"] != {
            "legacySourceCommit": LEGACY_SOURCE_COMMIT,
            "candidateSourceCommit": CANDIDATE_SOURCE_COMMIT,
            "astrbotVersion": "4.29.4",
            "realContext": True,
            "nativeProvider": True,
            "fakeCredentialOnly": True,
            "httpTransportHardStop": True,
            "noProductionConfigRead": True,
            "dnsAndSocketBlocked": True,
            "currentRequestLimit": 0,
        }:
            raise AssertionError("Success fixture changed the native-route zero-network contract")
        if (
            manifest["task"] != "M6.2"
            or manifest["format"] != "nianqing-dsh-handoff/4"
            or manifest["requestLimit"] != 0
            or manifest["maxOutputTokens"] != 400
            or manifest["model"] != "deepseek-flash"
            or manifest["status"] != "ZERO_NETWORK_NATIVE_ROUTE_DIAGNOSTIC_ONLY"
        ):
            raise AssertionError(
                "Success fixture does not describe the zero-call diagnostic package"
            )
        expected_files = ["README.md", "manifest.json", "SHA256SUMS", *FILES[2:]]
        if manifest["files"] != expected_files:
            raise AssertionError("Success manifest does not list the ten fixed delivery files")
        if manifest["budget"] != {
            "originalCap": 37,
            "parentSpent": 9,
            "remaining": 28,
            "replies": 15,
            "extractions": 13,
            "realRequestsInThisPackage": 0,
            "outputTokensPerRequest": 400,
            "automaticRetry": False,
            "probeRequests": 0,
        }:
            raise AssertionError("Success fixture changed the recorded diagnostic budget")
        if manifest["continuation"] != {
            "originalException": "UNKNOWN",
            "sourceFixQualified": False,
            "paidEnabled": False,
            "parentCalls": 9,
            "maxRemaining": 28,
        }:
            raise AssertionError("Success fixture changed the unqualified continuation state")
        if manifest["security"]["noRealModelCalls"] is not True:
            raise AssertionError("Success fixture does not forbid real model calls")
        for required in REQUIRED_PACKAGE_FILES:
            if not (bundle / required).is_file():
                raise AssertionError(f"Expected diagnostic delivery file is missing: {required}")
        for forbidden in (*FORBIDDEN_ROOT_FILES, *FORBIDDEN_CURRENT_LAUNCHERS):
            if (bundle / forbidden).exists():
                raise AssertionError(
                    "Diagnostic package contains a current-tree legacy grant or launcher"
                )
        return {
            "zipEntries": len(entries),
            "zipUncompressedBytes": sum(entry.file_size for entry in entries),
            "independentlyMatchedExtractedFiles": len(expected),
        }


def exercise_case(
    name: str, output: Path, pwsh: Path, environment: dict[str, str], driver: Path, delivery: Path
) -> dict:
    case = output / name
    case.mkdir()
    fixture = case / "fixture"
    fixture.mkdir()
    for filename in (*FILES, "SHA256SUMS"):
        shutil.copyfile(delivery / filename, fixture / filename)
    destination = case / "destination"
    expected_stage = "COMPLETE"
    expected_status = "VERIFIED_EXTRACTED_NOT_RUN"
    expected_attempts = ["SHA256SUMS", *FILES]
    existing_snapshot = None

    if name == "wrong_expected_sums":
        expected_stage = "DOWNLOAD_PINNED_SUMS"
        expected_attempts = ["SHA256SUMS"]
    elif name == "file_hash_tamper":
        expected_stage = "DOWNLOAD_AND_VERIFY_README.md"
        expected_attempts = ["SHA256SUMS", "README.md"]
    elif name == "manifest_source_mismatch":
        manifest = read_manifest(fixture)
        manifest["sourceCommit"] = "f" * 40
        replace_manifest(fixture, manifest)
        expected_stage = "VALIDATE_MANIFEST"
    elif name == "manifest_budget_mismatch":
        manifest = read_manifest(fixture)
        manifest["budget"]["realRequestsInThisPackage"] = 1
        replace_manifest(fixture, manifest)
        expected_stage = "VALIDATE_MANIFEST"
    elif name == "manifest_continuation_paid_enabled":
        manifest = read_manifest(fixture)
        manifest["continuation"]["paidEnabled"] = True
        replace_manifest(fixture, manifest)
        expected_stage = "VALIDATE_MANIFEST"
    elif name == "manifest_remaining_mismatch":
        manifest = read_manifest(fixture)
        manifest["budget"]["remaining"] = 29
        replace_manifest(fixture, manifest)
        expected_stage = "VALIDATE_MANIFEST"
    elif name == "manifest_parent_association_mismatch":
        manifest = read_manifest(fixture)
        manifest["parentDeliveryCommit"] = "f" * 40
        replace_manifest(fixture, manifest)
        expected_stage = "VALIDATE_MANIFEST"
    elif name == "manifest_old_format_v2":
        manifest = read_manifest(fixture)
        manifest["format"] = "nianqing-dsh-handoff/2"
        replace_manifest(fixture, manifest)
        expected_stage = "VALIDATE_MANIFEST"
    elif name == "manifest_old_format_v3":
        manifest = read_manifest(fixture)
        manifest["format"] = "nianqing-dsh-handoff/3"
        replace_manifest(fixture, manifest)
        expected_stage = "VALIDATE_MANIFEST"
    elif name == "manifest_fake_credential_only_false":
        manifest = read_manifest(fixture)
        manifest["diagnostic"]["fakeCredentialOnly"] = False
        replace_manifest(fixture, manifest)
        expected_stage = "VALIDATE_MANIFEST"
    elif name == "manifest_http_hard_stop_false":
        manifest = read_manifest(fixture)
        manifest["diagnostic"]["httpTransportHardStop"] = False
        replace_manifest(fixture, manifest)
        expected_stage = "VALIDATE_MANIFEST"
    elif name == "manifest_previous_diagnostic_mismatch":
        manifest = read_manifest(fixture)
        manifest["previousDiagnosticDeliveryCommit"] = "f" * 40
        replace_manifest(fixture, manifest)
        expected_stage = "VALIDATE_MANIFEST"
    elif name == "manifest_candidate_source_mismatch":
        manifest = read_manifest(fixture)
        manifest["diagnostic"]["candidateSourceCommit"] = "f" * 40
        replace_manifest(fixture, manifest)
        expected_stage = "VALIDATE_MANIFEST"
    elif name == "manifest_request_cap_37":
        manifest = read_manifest(fixture)
        manifest["requestLimit"] = 37
        replace_manifest(fixture, manifest)
        expected_stage = "VALIDATE_MANIFEST"
    elif name in {"duplicate_sums", "missing_sums"}:
        expected_stage = "PARSE_PINNED_SUMS"
        expected_attempts = ["SHA256SUMS"]
    elif name.startswith("zip_"):
        expected_stage = "VALIDATE_AND_EXTRACT_ZIP"
        if name == "zip_traversal":
            append_zip(fixture, "../escape.txt")
        elif name == "zip_casefold_duplicate":
            append_zip(fixture, "source/MAIN.py")
        elif name == "zip_symlink":
            append_zip(fixture, "synthetic-link", mode=stat.S_IFLNK | 0o777)
        elif name == "zip_windows_device":
            append_zip(fixture, "NUL.txt")
        elif name == "zip_excessive_entries":
            with zipfile.ZipFile(fixture / "package.zip", "a") as archive:
                for index in range(5001):
                    archive.writestr(f"{PACKAGE_ROOT}/synthetic-count/{index}.txt", b"")
        elif name == "zip_missing_diagnostic_document":
            remove_zip_entry(fixture, "INVESTIGATION.md")
        elif name == "zip_root_legacy_launcher":
            append_zip(fixture, "dsh_once.py")
        elif name == "zip_source_legacy_launcher":
            append_zip(fixture, "source/experiments/memory_m6/dsh_once.py")
        else:
            raise AssertionError("Unknown ZIP case")
        refresh_package_pin(fixture)
    elif name == "existing_destination":
        destination.mkdir()
        (destination / "keep-existing.txt").write_bytes(b"preserve this exact evidence\n")
        existing_snapshot = snapshot(destination)
        expected_stage = "VALIDATE_DESTINATION"
        expected_attempts = []
    elif name == "download_missing_fixture":
        expected_stage = "DOWNLOAD_AND_VERIFY_package.zip"
        expected_attempts = ["SHA256SUMS", *FILES[:3]]
    elif name != "success_public_package":
        raise AssertionError("Unknown case")

    expected_sums = write_sums(fixture)
    if name == "wrong_expected_sums":
        expected_sums = "0" * 64
    elif name == "file_hash_tamper":
        with (fixture / "README.md").open("ab") as target:
            target.write(b"\nsynthetic tampering after the independent pin\n")
    elif name == "duplicate_sums":
        lines = (fixture / "SHA256SUMS").read_text(encoding="ascii").splitlines()
        (fixture / "SHA256SUMS").write_text(
            "\n".join([*lines[:-1], lines[0]]) + "\n", encoding="ascii"
        )
        expected_sums = sha256(fixture / "SHA256SUMS")
    elif name == "missing_sums":
        lines = (fixture / "SHA256SUMS").read_text(encoding="ascii").splitlines()
        (fixture / "SHA256SUMS").write_text("\n".join(lines[:-1]) + "\n", encoding="ascii")
        expected_sums = sha256(fixture / "SHA256SUMS")
    elif name == "download_missing_fixture":
        (fixture / "package.zip").unlink()

    expected_status = expected_status if name == "success_public_package" else "FAILED_NO_RETRY"
    audit = case / "download-attempts.txt"
    ast_evidence = case / "ast-evidence.json"
    command = [
        str(pwsh),
        "-NoLogo",
        "-NoProfile",
        "-NonInteractive",
        "-File",
        str(driver),
        "-SourceScript",
        str(delivery / "Get-M6.ps1"),
        "-FixtureDirectory",
        str(fixture),
        "-Destination",
        str(destination),
        "-Commit",
        FIXTURE_COMMIT,
        "-ExpectedSumsSha256",
        expected_sums,
        "-AstEvidence",
        str(ast_evidence),
        "-DownloadAudit",
        str(audit),
    ]
    result = {
        "case": name,
        "expectedStage": expected_stage,
        "expectedStatus": expected_status,
        "expectedSumsSha256": expected_sums,
        "fixtureHashes": snapshot(fixture),
        "realModelCalls": 0,
        "status": "FAILED",
    }
    try:
        process = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=environment,
            timeout=60,
            check=False,
        )
        (case / "stdout.txt").write_text(process.stdout, encoding="utf-8")
        (case / "stderr.txt").write_text(process.stderr, encoding="utf-8")
        result["exitCode"] = process.returncode
        expected_exit = 0 if name == "success_public_package" else 1
        if process.returncode != expected_exit:
            raise AssertionError(f"Expected exit {expected_exit}; got {process.returncode}")
        if SENSITIVE_MARKER in process.stdout + process.stderr:
            raise AssertionError("Synthetic sensitive exception leaked to console")
        ast = json.loads(ast_evidence.read_text(encoding="utf-8"))
        if not ast["unchangedPrefix"] or not ast["unchangedSuffix"]:
            raise AssertionError("Non-download source was changed")
        if ast["sourceSha256"] != sha256(delivery / "Get-M6.ps1"):
            raise AssertionError("Wrong original script was executed")
        attempts = audit.read_text(encoding="utf-8").splitlines() if audit.exists() else []
        result["downloadAttempts"] = attempts
        if attempts != expected_attempts:
            raise AssertionError("Unexpected download order or retry")

        receipt_path = destination / "delivery-receipt.json"
        if name == "existing_destination":
            if snapshot(destination) != existing_snapshot or receipt_path.exists():
                raise AssertionError("Existing destination was modified")
        else:
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            if receipt["status"] != expected_status or receipt["stage"] != expected_stage:
                raise AssertionError("Unexpected receipt status or stopping stage")
            if receipt["expectedSumsSha256"] != expected_sums:
                raise AssertionError("Receipt does not record the independent sums pin")
            if receipt["deliveryCommit"] != FIXTURE_COMMIT or receipt["realModelCalls"] != 0:
                raise AssertionError("Receipt misrecords delivery commit or zero calls")
            if receipt["sourceCommit"] != SOURCE_COMMIT:
                raise AssertionError("Receipt records the wrong frozen source commit")
            if receipt["parentDeliveryCommit"] != PARENT_DELIVERY_COMMIT:
                raise AssertionError("Receipt records the wrong parent delivery association")
            if receipt["previousDiagnosticDeliveryCommit"] != PREVIOUS_DIAGNOSTIC_DELIVERY_COMMIT:
                raise AssertionError("Receipt records the wrong M6.1 diagnostic delivery")
            if (
                receipt["legacySourceCommit"] != LEGACY_SOURCE_COMMIT
                or receipt["candidateSourceCommit"] != CANDIDATE_SOURCE_COMMIT
            ):
                raise AssertionError("Receipt confuses the business source versions")
            if receipt["format"] != "nianqing-m62-delivery-receipt/1":
                raise AssertionError("Receipt has the wrong diagnostic protocol")
            if receipt["diagnosticContractValidated"] is not (expected_stage == "COMPLETE"):
                raise AssertionError("Receipt grants validation without complete checks")
            if receipt["requestLimit"] != 0:
                raise AssertionError("Receipt permits model requests in the diagnostic package")
            if receipt["executionStatus"] != "PENDING_DSH_ZERO_NETWORK_NATIVE_DIAGNOSTIC":
                raise AssertionError("Receipt does not preserve the zero-call diagnostic state")
            if SENSITIVE_MARKER in receipt_path.read_text(encoding="utf-8"):
                raise AssertionError("Synthetic sensitive exception leaked to receipt")
            for filename, expected_hash in receipt["fileHashes"].items():
                if sha256(destination / filename) != expected_hash:
                    raise AssertionError("Receipt file hash differs from preserved file")
            if name == "success_public_package":
                if receipt["errorCode"] is not None:
                    raise AssertionError("Success receipt contains an error")
                extraction = validate_success(destination)
                if receipt["zipEntryCount"] != extraction["zipEntries"]:
                    raise AssertionError("Receipt entry count mismatch")
                if receipt["zipUncompressedBytes"] != extraction["zipUncompressedBytes"]:
                    raise AssertionError("Receipt archive length mismatch")
                if receipt["verifiedFiles"] != ["SHA256SUMS", *FILES]:
                    raise AssertionError("Success receipt omitted a verified file")
                lines = process.stdout.splitlines()
                if len(lines) != 3 or not all(
                    line.startswith(prefix)
                    for line, prefix in zip(lines, ("Source: ", "README: ", "Next: "), strict=True)
                ):
                    raise AssertionError(
                        "Success emitted output other than the three handoff lines"
                    )
                result.update(extraction)
            else:
                if receipt["errorCode"] != "M6_DELIVERY_FAILED":
                    raise AssertionError("Failure was not recorded with a sanitized code")
                if (destination / "extracted").exists():
                    raise AssertionError("Rejected input was extracted")
                if not (destination / "SHA256SUMS").is_file():
                    raise AssertionError("Partial downloaded evidence was deleted")
                if name == "file_hash_tamper" and not (destination / "README.md").is_file():
                    raise AssertionError("Hash-failing file evidence was deleted")
        if (case / "escape.txt").exists() or (destination / "escape.txt").exists():
            raise AssertionError("Archive traversal created an escaped file")
        result["status"] = "PASSED"
    except subprocess.TimeoutExpired as error:
        result["failure"] = "PowerShell exceeded 60 seconds; no retry attempted"
        for stream in ("stdout", "stderr"):
            value = getattr(error, stream)
            if isinstance(value, bytes):
                value = value.decode("utf-8", errors="replace")
            (case / f"{stream}.txt").write_text(value or "", encoding="utf-8")
    except Exception as error:  # Preserve all cases even if one verification fails.
        result["failure"] = f"{type(error).__name__}: {error}"
    write_json(case / "case-evidence.json", result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pwsh", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--delivery-dir", type=Path, default=DELIVERY)
    arguments = parser.parse_args()
    pwsh = arguments.pwsh.resolve(strict=True)
    delivery = arguments.delivery_dir.resolve(strict=True)
    output = arguments.output
    if not output.is_absolute():
        parser.error("--output must be an absolute fresh directory")
    if output.exists() or output.is_symlink():
        parser.error("--output already exists; preserve it and choose a fresh directory")
    for name in (*FILES, "SHA256SUMS"):
        if not (delivery / name).is_file():
            parser.error(f"Missing public delivery file: {name}")
    output.mkdir()
    driver = output / "offline-driver.ps1"
    driver.write_text(DRIVER, encoding="utf-8", newline="\n")
    environment = os.environ.copy()
    environment.update(
        {
            "XDG_CACHE_HOME": "/tmp/nianqing-pwsh-cache",
            "XDG_CONFIG_HOME": "/tmp/nianqing-pwsh-config",
            "XDG_DATA_HOME": "/tmp/nianqing-pwsh-data",
            "POWERSHELL_UPDATECHECK": "Off",
            "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
        }
    )
    for name in (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    ):
        environment[name] = "http://127.0.0.1:9"
    environment["NO_PROXY"] = ""
    environment["no_proxy"] = ""
    version = subprocess.run(
        [
            str(pwsh),
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "[ordered]@{version=$PSVersionTable.PSVersion.ToString();"
            "platform=$PSVersionTable.Platform;os=$PSVersionTable.OS}|ConvertTo-Json -Compress",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        env=environment,
        timeout=30,
    )
    if version.returncode != 0:
        write_json(
            output / "summary.json",
            {
                "status": "RUNTIME_START_FAILED",
                "realModelCalls": 0,
                "exitCode": version.returncode,
                "stderr": version.stderr,
            },
        )
        print(f"PowerShell could not start; evidence: {output / 'summary.json'}", file=sys.stderr)
        return 1
    runtime = json.loads(version.stdout)
    cases = (
        "success_public_package",
        "wrong_expected_sums",
        "file_hash_tamper",
        "manifest_source_mismatch",
        "manifest_budget_mismatch",
        "manifest_continuation_paid_enabled",
        "manifest_remaining_mismatch",
        "manifest_parent_association_mismatch",
        "manifest_old_format_v2",
        "manifest_old_format_v3",
        "manifest_fake_credential_only_false",
        "manifest_http_hard_stop_false",
        "manifest_previous_diagnostic_mismatch",
        "manifest_candidate_source_mismatch",
        "manifest_request_cap_37",
        "duplicate_sums",
        "missing_sums",
        "zip_traversal",
        "zip_casefold_duplicate",
        "zip_symlink",
        "zip_windows_device",
        "existing_destination",
        "download_missing_fixture",
        "zip_excessive_entries",
        "zip_missing_diagnostic_document",
        "zip_root_legacy_launcher",
        "zip_source_legacy_launcher",
    )
    results = []
    for name in cases:
        result = exercise_case(name, output, pwsh, environment, driver, delivery)
        results.append(result)
        print(f"{result['status']}: {name}", flush=True)
    failures = [result["case"] for result in results if result["status"] != "PASSED"]
    summary = {
        "format": "nianqing-m62-powershell-offline/1",
        "status": "PASSED" if not failures else "FAILED",
        "runtime": runtime,
        "qualification": "PowerShell runtime shown above only; not Windows PowerShell 5.1 qualification",
        "scope": "Original checksum/manifest/.NET ZIP/extraction/receipt code; local download fixtures only",
        "networkGuard": "Rejecting HTTP/HTTPS WebRequest creators; denied loopback proxy; no external downloads",
        "sourceScriptSha256": sha256(delivery / "Get-M6.ps1"),
        "publicDeliveryHashes": snapshot(delivery),
        "expectedSourceCommit": SOURCE_COMMIT,
        "expectedParentDeliveryCommit": PARENT_DELIVERY_COMMIT,
        "expectedPreviousDiagnosticDeliveryCommit": PREVIOUS_DIAGNOSTIC_DELIVERY_COMMIT,
        "expectedLegacySourceCommit": LEGACY_SOURCE_COMMIT,
        "expectedCandidateSourceCommit": CANDIDATE_SOURCE_COMMIT,
        "originalException": "UNKNOWN",
        "requestLimit": 0,
        "realModelCalls": 0,
        "dshExecutionStatus": "PENDING_DSH_ZERO_NETWORK_NATIVE_DIAGNOSTIC",
        "cases": len(results),
        "passed": len(results) - len(failures),
        "failedCases": failures,
        "results": results,
    }
    write_json(output / "summary.json", summary)
    print(f"{summary['status']}: {summary['passed']}/{len(results)}; {output / 'summary.json'}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
