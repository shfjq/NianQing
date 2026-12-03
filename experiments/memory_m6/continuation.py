"""M6.1 read-only-parent diagnostics. Paid continuation remains unqualified.

Run the legacy and candidate probes on separate Backup API snapshots. Never
retry the first five model replies or let diagnostics consume the remaining 28.
All CLI output is metadata; private replay materials stay in the new directory.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import hashlib
import importlib.util
import json
import logging
import os
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath
from uuid import uuid4

REPOSITORY = Path(__file__).resolve().parents[2]
TOOLS = Path(__file__).resolve().parent
LEGACY_SOURCE = "64e8cf41a62b9e7d15931202a3f9f8830fe9365d"
PARENT_DELIVERY = "227cb949574ab5aa7a3f93f4b5d6ef96b0a05cdc"
DEFAULT_PARENT = (
    r"D:\NianQingEnv\M6\r2\delivery\extracted\nianqing-m6-minimum-dsh-20261203"
    r"\results\m6-minimum-20261203"
)
PROBE_STATUSES = {"REPRODUCED_EXCEPTION", "NO_REPRODUCTION", "UNKNOWN"}


class Refused(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


class Parser(argparse.ArgumentParser):
    def error(self, _message):
        raise Refused("M61_INVALID_ARGUMENTS")


def contract():
    return {
        "format": "nianqing-m61-continuation-plan/1",
        "parent_delivery_commit": PARENT_DELIVERY,
        "parent_source_commit": LEGACY_SOURCE,
        "original_maximum_requests": 37,
        "reported_parent_requests": 9,
        "reported_parent_reply_requests": 5,
        "reported_parent_extraction_requests": 4,
        "remaining_maximum_requests": 28,
        "remaining_reply_requests": 15,
        "remaining_extraction_requests": 13,
        "max_output_tokens_per_request": 400,
        "maximum_remaining_output_tokens": 11200,
        "model": "deepseek-flash",
        "provider_id": "nianqing-deepseek-flash",
        "automatic_retry": False,
        "connectivity_probe_requests": 0,
        "first_five_replayed_to_model": False,
        "paid_calls_enabled": False,
        "qualification": "ORIGINAL_EXCEPTION_AND_FIX_NOT_YET_VERIFIED",
        "counter_scope": "cooperative_local_evidence_not_cross_rollback_freshness",
        "production_changes": False,
    }


def _sha(blob):
    return hashlib.sha256(blob).hexdigest()


def _load_tool(name):
    # A legacy subprocess chooses the *old* business modules on sys.path. Load
    # only the new diagnostic tool by its verified, explicit file location.
    qualified = "experiments.memory_m6._m61_tool_" + name
    import experiments.memory_m6  # noqa: F401

    spec = importlib.util.spec_from_file_location(qualified, TOOLS / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[qualified] = module
    spec.loader.exec_module(module)
    return module


def _unlinked(path):
    from nianqing.persistence import check_unlinked_path

    path = Path(path).absolute()
    if path.drive.startswith("\\\\"):
        raise Refused("M61_CONTROLLED_LOCAL_FILESYSTEM_REQUIRED")
    check_unlinked_path(path)
    return path.resolve()


def _write(path, value):
    # New diagnostic-only files: file fsync, no claim of Windows directory flush.
    with path.open("x", encoding="utf-8") as output:
        json.dump(value, output, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        output.write("\n")
        output.flush()
        os.fsync(output.fileno())


def _fresh_output(path, parent):
    path = _unlinked(path)
    parent_bundle = parent.parent.parent
    if (
        path.exists()
        or path.is_relative_to(REPOSITORY)
        or path.is_relative_to(parent_bundle)
        or parent_bundle.is_relative_to(path)
    ):
        raise Refused("M61_FRESH_EXTERNAL_OUTPUT_REQUIRED")
    path.mkdir(mode=0o700, parents=True, exist_ok=False)
    return path


def _legacy_map():
    # This static map was generated from the SHA-256-pinned original public ZIP.
    value = json.loads((TOOLS / "legacy-source-map.json").read_text(encoding="utf-8"))
    if (
        value.get("format") != "nianqing-m61-legacy-source-map/1"
        or value.get("source_commit") != LEGACY_SOURCE
        or value.get("delivery_commit") != PARENT_DELIVERY
        or value.get("package_sha256")
        != "4f968378f678792959125042ed55074a84f6f72ff6e38f8d0d23f723715fa424"
        or len(value.get("files", {})) != 124
    ):
        raise Refused("M61_LEGACY_SOURCE_MAP_INVALID")
    return value["files"]


def _copy_source(source, destination, *, legacy):
    """Never execute an old tree's .pyc or unlisted extra modules."""
    source = _unlinked(source)
    if not source.is_dir():
        raise Refused("M61_SOURCE_UNAVAILABLE")
    if legacy:
        expected = _legacy_map()
    else:
        prefixes = (
            "nianqing",
            "experiments/daily_provider_eval",
            "experiments/memory_m5",
            "experiments/memory_m6",
        )
        selected = [
            p
            for prefix in prefixes
            for p in (source / prefix).rglob("*.py")
            if "__pycache__" not in p.parts
        ]
        selected += [
            source / name
            for name in (
                "main.py",
                "_conf_schema.json",
                "metadata.yaml",
                "experiments/memory_m6/legacy-source-map.json",
            )
        ]
        expected = {
            p.relative_to(source).as_posix(): _sha(p.read_bytes()) for p in selected if p.is_file()
        }
        if "main.py" not in expected or len(expected) > 256:
            raise Refused("M61_SOURCE_UNAVAILABLE")
    destination.mkdir(mode=0o700, exist_ok=False)
    for name, digest in sorted(expected.items()):
        relative = PurePosixPath(name)
        if relative.is_absolute() or ".." in relative.parts or "\\" in name:
            raise Refused("M61_SOURCE_MAP_INVALID")
        original = _unlinked(source / name)
        if (
            not original.is_relative_to(source)
            or not original.is_file()
            or original.stat().st_size > 8 * 1024 * 1024
        ):
            raise Refused("M61_SOURCE_UNAVAILABLE")
        data = original.read_bytes()
        if _sha(data) != digest:
            raise Refused("M61_LEGACY_SOURCE_CHANGED" if legacy else "M61_SOURCE_CHANGED")
        target = destination / name
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(data)
    return {
        "files": len(expected),
        "source_map_sha256": _sha(json.dumps(expected, sort_keys=True).encode()),
        "legacy": legacy,
        "copied_only_verified_files": True,
        "compiled_cache_copied": False,
    }


def _copy_legacy_archive(destination):
    """Use the frozen offline reference even in shallow CI / no-Git Windows."""
    archive = TOOLS / "legacy-source64.zip"
    if _sha(archive.read_bytes()) != (
        "b555954f674aa303a928223a1c92b269c90b8107c32604063c75a4129ab734cf"
    ):
        raise Refused("M61_LEGACY_SOURCE_CHANGED")
    expected = _legacy_map()
    destination.mkdir(mode=0o700, exist_ok=False)
    with zipfile.ZipFile(archive) as handle:
        names = handle.namelist()
        if len(names) != len(expected) or set(names) != set(expected):
            raise Refused("M61_SOURCE_MAP_INVALID")
        for name, digest in sorted(expected.items()):
            relative = PurePosixPath(name)
            if relative.is_absolute() or ".." in relative.parts or "\\" in name:
                raise Refused("M61_SOURCE_MAP_INVALID")
            info = handle.getinfo(name)
            if info.file_size > 8 * 1024 * 1024:
                raise Refused("M61_SOURCE_MAP_INVALID")
            data = handle.read(name)
            if _sha(data) != digest:
                raise Refused("M61_LEGACY_SOURCE_CHANGED")
            path = destination / name
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with path.open("xb") as output:
                output.write(data)
    return {
        "files": len(expected),
        "source_map_sha256": _sha(json.dumps(expected, sort_keys=True).encode()),
        "legacy": True,
        "copied_only_verified_files": True,
        "compiled_cache_copied": False,
        "archive_sha256": _sha(archive.read_bytes()),
    }


def _child(parent, output, attempt):
    """Zero-model child only. Stdout/stderr from SDKs are never persisted."""
    output.mkdir(mode=0o700, exist_ok=False)
    os.environ["ASTRBOT_ROOT"] = str(output / "host")
    os.environ["ASTRBOT_DISABLE_METRICS"] = "1"
    logging.disable(10000)
    loop = asyncio.new_event_loop() if os.name == "nt" else None
    denials = []

    def deny(event, _arguments):
        if event in {"socket.connect", "socket.connect_ex", "socket.getaddrinfo"}:
            denials.append(event)
            raise PermissionError("M61_OFFLINE_NETWORK_REFUSED")

    sys.addaudithook(deny)
    # Prove the guard remains installed after Windows creates its local loop.
    import socket

    with socket.socket() as probe:
        try:
            probe.connect(("127.0.0.1", 9))
        except PermissionError:
            pass
        else:
            raise Refused("M61_OFFLINE_GUARD_UNAVAILABLE")
    try:
        socket.getaddrinfo("invalid.invalid", 443)
    except PermissionError:
        pass
    else:
        raise Refused("M61_OFFLINE_GUARD_UNAVAILABLE")
    snapshot_tool = _load_tool("parent_snapshot")
    replay_tool = _load_tool("offline_replay")

    async def execute():
        evidence = snapshot_tool.inspect_parent(parent)
        from experiments.memory_m6.harness import _plugin_class

        plugin_class = _plugin_class()
        native_storage = sys.modules[plugin_class.__module__].Storage
        data = output / "state"
        data.mkdir(mode=0o700)
        clone = snapshot_tool.clone_parent(
            evidence, data / "nianqing.sqlite3", storage_factory=native_storage.for_synthetic_test
        )
        _write(output / "snapshot-verification.json", clone.report)
        result = await replay_tool.replay_clone(
            store=clone.store,
            previous_turns=list(evidence.completed_turns),
            expected_input=evidence.failed_turn["input"],
            output_dir=output / "replay",
            attempt_id=attempt,
        )
        after = snapshot_tool.inspect_parent(parent)
        if after.anchor_sha256 != evidence.anchor_sha256:
            raise Refused("M61_PARENT_CHANGED")
        if len(denials) != 2:
            raise Refused("M61_UNEXPECTED_NETWORK_ATTEMPT")
        return result

    with (
        open(os.devnull, "w", encoding="utf-8") as sink,
        contextlib.redirect_stdout(sink),
        contextlib.redirect_stderr(sink),
    ):
        return (
            asyncio.run(execute(), loop_factory=lambda: loop)
            if loop is not None
            else asyncio.run(execute())
        )


def _run_child(source, parent, output, attempt):
    # Clean environment; neither the Provider configuration nor credentials are
    # read. Do not leak child stderr/stdout on setup/JSON/timeout failure.
    environment = {
        k: v
        for k, v in os.environ.items()
        if k in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LD_LIBRARY_PATH"}
    }
    environment.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    bootstrap = (
        "import importlib.util,json,sys; "
        "sys.path.insert(0,sys.argv[1]); "
        "spec=importlib.util.spec_from_file_location('_m61_child_tool',sys.argv[2]); "
        "m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m); "
        "m._child_entry(sys.argv[3:])"
    )
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                bootstrap,
                str(source),
                str(Path(__file__).resolve()),
                str(parent),
                str(output),
                attempt,
            ],
            cwd=source,
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=180,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise Refused("M61_OFFLINE_CHILD_TIMEOUT") from None
    if result.returncode != 0:
        raise Refused("M61_OFFLINE_CHILD_FAILED")
    try:
        if len(result.stdout) > 16384:
            raise ValueError
        value = json.loads(result.stdout)
        if type(value) is not dict or value.get("status") not in PROBE_STATUSES:
            raise ValueError
        # The per-turn five-field contract remains strict across a process edge.
        from nianqing.chat_diagnostics import validate_snapshot

        validate_snapshot({k: v for k, v in value.items() if k != "status"})
    except (ValueError, TypeError, KeyError):
        raise Refused("M61_OFFLINE_CHILD_INVALID_RESULT") from None
    return value


def _child_entry(argv):
    try:
        value = _child(Path(argv[0]), Path(argv[1]), argv[2])
        print(json.dumps(value, sort_keys=True))
    except BaseException:
        # Do not publish class names or text from an untrusted setup error.
        print(json.dumps({"status": "CHILD_REFUSED"}))
        raise SystemExit(2) from None


def diagnose(parent_run, legacy_source, output):
    from .parent_snapshot import inspect_parent

    parent = _unlinked(parent_run)
    evidence = inspect_parent(parent)
    output = _fresh_output(output, parent)
    campaign_id = "m61-diagnostic-" + uuid4().hex
    control = output / "control"
    control.mkdir(mode=0o700)
    _write(
        control / "diagnostic.started.json",
        {
            "format": "nianqing-m61-diagnostic-started/1",
            "campaign_id": campaign_id,
            "parent_campaign_id": evidence.campaign_id,
            "parent_anchor_sha256": evidence.anchor_sha256,
            "phase": "OFFLINE_ONLY",
            "maximum_real_requests": 0,
            "continuation_contract": contract(),
        },
    )
    try:
        _write(output / "parent-verification.json", evidence.verification)
        code = output / "verified-source"
        code.mkdir(mode=0o700)
        mappings = {
            "legacy": (
                _copy_source(legacy_source, code / "legacy", legacy=True)
                if legacy_source is not None
                else _copy_legacy_archive(code / "legacy")
            ),
            "candidate": _copy_source(REPOSITORY, code / "candidate", legacy=False),
        }
        _write(output / "source-verification.json", mappings)
        results = {
            kind: _run_child(code / kind, parent, output / kind, campaign_id + "-" + kind)
            for kind in ("legacy", "candidate")
        }
        after = inspect_parent(parent)
        if after.anchor_sha256 != evidence.anchor_sha256:
            raise Refused("M61_PARENT_CHANGED")
        summary = {
            "format": "nianqing-m61-offline-investigation/1",
            "status": "OFFLINE_RECORDED_NOT_QUALIFIED",
            "campaign_id": campaign_id,
            "parent_campaign_id": evidence.campaign_id,
            "parent_anchor_sha256": evidence.anchor_sha256,
            "parent_unchanged": True,
            "real_model_calls": 0,
            "original_exception_reproduced": results["legacy"]["status"] == "REPRODUCED_EXCEPTION",
            "root_cause_confirmed": False,
            "source_fix_qualified": False,
            "paid_continuation_enabled": False,
            "remaining_request_budget": 28,
            "results": results,
            "next_action": "RETURN_PRIVATE_METADATA_AND_REPLAY_EVIDENCE_FOR_SOURCE_REVIEW_NO_MODEL_CALLS",
        }
        _write(output / "summary.json", summary)
        _write(
            control / "diagnostic.finished.json",
            {
                "status": summary["status"],
                "real_model_calls": 0,
                "paid_continuation_enabled": False,
            },
        )
        return {
            "status": summary["status"],
            "real_model_calls": 0,
            "parent_unchanged": True,
            "paid_continuation_enabled": False,
            "results": results,
        }
    except BaseException:
        _write(
            control / "diagnostic.finished.json",
            {
                "status": "DIAGNOSTIC_FAILED_NO_RETRY",
                "real_model_calls": 0,
                "paid_continuation_enabled": False,
            },
        )
        raise


def main(argv=None):
    parser = Parser(prog="python -m experiments.memory_m6.continuation", allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True, parser_class=Parser)
    sub.add_parser("plan", allow_abbrev=False)
    diag = sub.add_parser("diagnose", allow_abbrev=False)
    diag.add_argument("--parent-run", type=Path, default=Path(DEFAULT_PARENT))
    diag.add_argument("--legacy-source", type=Path)
    diag.add_argument("--output", type=Path, required=True)
    # No --force, credential or runtime opt-in can bypass the undiagnosed fault.
    sub.add_parser("run", allow_abbrev=False)
    try:
        args = parser.parse_args(argv)
        if args.command == "run":
            raise Refused("M61_ORIGINAL_EXCEPTION_AND_FIX_NOT_QUALIFIED")
        value = (
            contract()
            if args.command == "plan"
            else diagnose(args.parent_run, args.legacy_source, args.output)
        )
        print(json.dumps(value, ensure_ascii=False, sort_keys=True))
        return 0
    except Refused as exc:
        print(
            json.dumps(
                {
                    "status": "REFUSED",
                    "reason": exc.code,
                    "real_model_calls": 0,
                    "paid_continuation_enabled": False,
                }
            )
        )
        return 2
    except BaseException:
        print(
            json.dumps(
                {
                    "status": "REFUSED",
                    "reason": "M61_DIAGNOSTIC_EVIDENCE_UNAVAILABLE",
                    "real_model_calls": 0,
                    "paid_continuation_enabled": False,
                }
            )
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
