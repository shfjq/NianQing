"""Cooperative local one-shot launcher for the approved M6 minimum campaign.

The permanent marker guards this workspace only. A trusted local operator can
copy or roll back a workspace, delete its marker, or invoke the original runner
directly; this is not a cryptographic or cross-workspace authorization boundary.
The original native transport remains responsible for the actual request cap.
"""

import asyncio
import contextlib
import importlib.metadata
import json
import os
import stat
import sys
from pathlib import Path

from experiments.daily_provider_eval.__main__ import SafeParser

from .config import load_profile, persistence_contract

REPOSITORY = Path(__file__).resolve().parents[2]
CAMPAIGN_SHA256 = "2c337ffa829594798b54d2c7b7fd9f8b65e2f48ac79531b9e3bf08a8b1cb1b8a"
APPROVAL_REFERENCE = "USER-M6-MINIMUM-DSH-20261203"
RUN_NAME = "m6-minimum-20261203"
PROFILE_NAME = "m6-minimum-authorized.json"


class _Refused(ValueError):
    pass


class _Parser(SafeParser):
    def error(self, message):
        raise _Refused("INVALID_ARGUMENTS")


def _guard_runtime():
    """Check metadata only; the original runner also checks its private host."""
    if os.name != "nt" or sys.version_info[:2] != (3, 12):
        raise _Refused("ISOLATED_WINDOWS_PYTHON312_REQUIRED")
    if importlib.metadata.version("astrbot") != "4.29.4":
        raise _Refused("PINNED_ASTRBOT_REQUIRED")


def _unlinked_path(path):
    """Inspect lexical ancestors before resolving away symlinks or junctions."""
    path = path.expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    for part in (*reversed(path.parents), path):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & getattr(
            stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400
        ):
            raise _Refused("LINKED_PATH_REFUSED")
    return path.resolve()


def _preflight(workspace, config):
    workspace = _unlinked_path(workspace)
    if not workspace.is_dir() or workspace.is_relative_to(REPOSITORY):
        raise _Refused("WORKSPACE_OUTSIDE_SOURCE_REQUIRED")
    config = _unlinked_path(config)
    if (
        not config.is_file()
        or config.is_relative_to(workspace)
        or config.is_relative_to(REPOSITORY)
    ):
        raise _Refused("EXTERNAL_CONFIGURATION_REQUIRED")
    profile_path = _unlinked_path(workspace / PROFILE_NAME)
    try:
        profile = load_profile(profile_path)
        if (
            profile.plan_name != "minimum"
            or profile.max_calls != 37
            or profile.max_output_tokens != 400
            or profile.approval_reference != APPROVAL_REFERENCE
        ):
            raise _Refused("EXACT_MINIMUM_GRANT_REQUIRED")
        profile.require_authorized(CAMPAIGN_SHA256, cases=37)
    except _Refused:
        raise
    except Exception:
        raise _Refused("EXACT_MINIMUM_GRANT_REQUIRED") from None
    output = _unlinked_path(workspace / "results" / RUN_NAME)
    control = _unlinked_path(workspace / "control")
    if output.exists():
        raise _Refused("FRESH_FIXED_OUTPUT_REQUIRED")
    for directory in (output.parent, control):
        if directory.exists() and not directory.is_dir():
            raise _Refused("WORKSPACE_DIRECTORY_REQUIRED")
    started = _unlinked_path(control / f"{RUN_NAME}.started.json")
    finished = _unlinked_path(control / f"{RUN_NAME}.finished.json")
    # Never parse or repair earlier markers, regardless of their format/content.
    if started.exists() or finished.exists():
        raise _Refused("ALREADY_STARTED_NO_RETRY")
    return profile, profile_path, config, output, control, started, finished


def _write_exclusive(path, record):
    """Any created file, including a partial or un-fsynced one, is retained."""
    with path.open("x", encoding="utf-8") as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def _dispatch(argv):
    from .__main__ import main

    return main(argv)


def _emit(status, reason):
    print(json.dumps({"status": status, "reason": reason}))


def _run_claimed(profile_path, config, output, finished):
    exit_code, dispatch_exit_code = 2, None
    status, reason = "FAILED_NO_RETRY", "RUN_FAILED_NO_RETRY"
    try:
        # The underlying CLI owns config reads and its existing isolated host.
        # Its output (including any dependency diagnostics) is never forwarded.
        with open(os.devnull, "w", encoding="utf-8") as sink:
            with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                result = _dispatch(
                    [
                        "run",
                        "--profile",
                        str(profile_path),
                        "--astrbot-config",
                        str(config),
                        "--output",
                        str(output),
                    ]
                )
        if type(result) is int:
            dispatch_exit_code = result
            if result == 0:
                exit_code, status, reason = 0, "EXITED_UNREVIEWED", "RUN_EXITED_UNREVIEWED"
    except (KeyboardInterrupt, asyncio.CancelledError):
        status, reason = "INTERRUPTED_NO_RETRY", "INTERRUPTED_NO_RETRY"
    except BaseException:
        pass
    try:
        _write_exclusive(
            finished,
            {
                "format": "nianqing-m6-dsh-once-finished/1",
                "status": status,
                "exit_code": exit_code,
                "dispatch_exit_code": dispatch_exit_code,
                "automatic_retry": False,
                "model_quality": "NOT_REVIEWED",
            },
        )
    except BaseException:
        _emit("FAILED_NO_RETRY", "FINISH_RECORD_FAILED_NO_RETRY")
        return 2
    _emit(status, reason)
    return exit_code


def main(argv=None):
    try:
        parser = _Parser(description=__doc__, allow_abbrev=False)
        parser.add_argument("--workspace", type=Path, required=True)
        parser.add_argument("--astrbot-config", type=Path, required=True)
        parser.add_argument("--confirm-isolated-windows", action="store_true", required=True)
        args = parser.parse_args(argv)
        _guard_runtime()
        profile, profile_path, config, output, control, started, finished = _preflight(
            args.workspace, args.astrbot_config
        )
        control.mkdir(mode=0o700, exist_ok=True)
        try:
            _write_exclusive(
                started,
                {
                    "format": "nianqing-m6-dsh-once-started/1",
                    "campaign": "M6",
                    "plan_name": "minimum",
                    "provider_id": profile.provider_id,
                    "model": profile.model,
                    "approval_reference": APPROVAL_REFERENCE,
                    "corpus_sha256": CAMPAIGN_SHA256,
                    "persistence_profile": profile.persistence_profile,
                    "persistence_contract": persistence_contract(profile.persistence_profile),
                    "allow_calls": True,
                    "allow_cloud": True,
                    "max_calls": 37,
                    "max_output_tokens_per_request": 400,
                    "maximum_output_tokens": 14800,
                    "automatic_retry": False,
                    "connectivity_probe_requests": 0,
                },
            )
        except FileExistsError:
            raise _Refused("ALREADY_STARTED_NO_RETRY") from None
        except BaseException:
            raise _Refused("CLAIM_NOT_DURABLE_NO_RETRY") from None
        return _run_claimed(profile_path, config, output, finished)
    except _Refused as exc:
        _emit("REFUSED", str(exc))
        return 2
    except (KeyboardInterrupt, asyncio.CancelledError):
        _emit("INTERRUPTED_NO_RETRY", "INTERRUPTED_NO_RETRY")
        return 2
    except Exception:
        _emit("REFUSED", "LAUNCHER_REFUSED_OR_FAILED")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
