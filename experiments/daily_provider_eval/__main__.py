"""Explicit, isolated Provider experiments. Default: no credentials or model calls."""

import argparse
import asyncio
import contextlib
import hashlib
import importlib.metadata
import json
import logging
import os
import sys
import tempfile
from pathlib import Path

from . import TOOL_VERSION
from .backend import NativeBackend, resolve_config
from .cases import cases, corpus_sha256
from .config import ConfigurationError, load_profile

REPOSITORY = Path(__file__).resolve().parents[2]


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, "Invalid experiment arguments; no supplied values echoed.\n")


def save_json(path, value):
    descriptor, name = tempfile.mkstemp(prefix=".provider-eval-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def fresh_output(path):
    path = path.expanduser().resolve()
    if path.is_relative_to(REPOSITORY) or path.exists():
        raise ConfigurationError("FRESH_OUTPUT_OUTSIDE_REPOSITORY_REQUIRED")
    path.mkdir(mode=0o700, parents=True, exist_ok=False)
    os.chmod(path, 0o700)
    return path


async def execute(args, output, profile=None, configuration=None):
    from .harness import evaluate

    backend = None
    manifest = {
        "tool_version": TOOL_VERSION,
        "business_version": "v0.6.0a41",
        "schema": 9,
        "synthetic_only": True,
        "corpus_sha256": corpus_sha256(),
        "status": "PREPARING",
        "real_model_status": "NOT_RUN",
        "real_model_calls": 0,
        "facts": "NOT_REVIEWED",
        "naturalness": "NOT_REVIEWED",
        "real_qq_delivery": "NOT_TESTED",
        "actual_cost": None,
    }
    save_json(output / "manifest.json", manifest)
    try:
        if args.command == "run":
            backend = NativeBackend(
                profile,
                configuration,
                save_wire=lambda rows: save_json(output / "native-wire-requests.json", rows),
            )
            await backend.open(cases=args.max_cases)
        result = await evaluate(
            output_dir=output,
            provider_id=profile.provider_id if profile else "preparation-only",
            complete=backend.complete if backend else None,
            execution_kind="real_provider" if backend else "not_run",
            max_cases=args.max_cases,
        )
        # Raw assistant text and final Plain remain per-case artifacts. This
        # summary never prints them or substitutes model self-grades for review.
        summary = {k: v for k, v in result.items() if k != "records"}
        summary["case_statuses"] = [
            {"id": r["id"], "status": r["status"], "failure": r["failure"]}
            for r in result["records"]
        ]
        summary["provider_binding"] = profile.model_dump() if profile else None
        if backend:
            summary["wire_request_attempts"] = len(backend.wire_requests)
            summary["responses_received"] = backend.responses
            summary["backend_failure"] = backend.failure_code
            summary["real_model_calls"] = None
            summary["real_model_status"] = (
                "ATTEMPTED_UNREVIEWED" if backend.wire_requests else "NOT_RUN"
            )
            summary["inference_overrides"] = {
                "max_tokens": profile.max_output_tokens,
                "temperature": 0,
                "timeout_seconds": profile.timeout_seconds,
                "request_max_retries": 1,
                "wire_attempts_per_case": 1,
            }
            summary["wire_semantics"] = (
                "HTTP request-hook reservations, not recipient/endpoint authenticity or billing proof; unknown outcomes are not retried"
            )
        save_json(output / "summary.json", summary)
        manifest.update(
            {
                "status": "RECORDED_UNREVIEWED" if backend else "PREPARED_ONLY",
                "real_model_status": summary["real_model_status"],
                "real_model_calls": summary["real_model_calls"],
                "case_count": len(result["records"]),
                "files": {
                    p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in sorted(output.iterdir())
                    if p.is_file() and p.name != "manifest.json"
                },
            }
        )
        if any(r["failure"] is not None for r in result["records"]):
            manifest["status"] = "INCOMPLETE_WITH_FAILURE"
        save_json(output / "manifest.json", manifest)
        return manifest
    except BaseException:
        manifest["status"] = "INTERRUPTED_OR_REFUSED"
        if backend:
            manifest["real_model_calls"] = None if backend.wire_requests else 0
            manifest["real_model_status"] = (
                "OUTCOME_UNKNOWN" if backend.wire_requests else "NOT_RUN"
            )
        save_json(output / "manifest.json", manifest)
        raise
    finally:
        if backend:
            await backend.close()


def main(argv=None):
    parser = SafeParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", parser_class=SafeParser)
    for name in ("prepare", "check", "run"):
        command = commands.add_parser(name)
        if name != "prepare":
            command.add_argument("--profile", type=Path, required=True)
            command.add_argument("--astrbot-config", type=Path, required=True)
        if name != "check":
            command.add_argument("--output", type=Path, required=True)
            command.add_argument("--max-cases", type=int, default=12, choices=range(1, 13))
    args = parser.parse_args(argv)
    if args.command is None:
        print(
            json.dumps(
                {
                    "status": "NOT_RUN_NO_PROVIDER_SELECTED",
                    "real_model_calls": 0,
                    "corpus_sha256": corpus_sha256(),
                    "cases": len(cases()),
                    "next": "prepare --output <new directory outside repository>",
                },
                ensure_ascii=False,
            )
        )
        return 0
    try:
        profile = configuration = None
        if args.command != "prepare":
            profile = load_profile(args.profile)
            if args.command == "run":
                profile.require_authorized(corpus_sha256(), cases=args.max_cases)
            configuration = resolve_config(args.astrbot_config, profile)
        if args.command == "check":
            print(
                json.dumps(
                    {
                        "status": "CONFIGURATION_CHECKED_NOT_TESTED",
                        "real_model_calls": 0,
                        "provider_id": profile.provider_id,
                        "model": profile.model,
                        "destination_matches": True,
                        "profile_allows_calls": profile.allow_calls,
                        "secret_values_exported": False,
                    },
                    ensure_ascii=False,
                )
            )
            return 0
        if importlib.metadata.version("astrbot") != "4.29.4":
            raise ConfigurationError("PINNED_ASTRBOT_REQUIRED")
        if "astrbot.core" in sys.modules:
            raise ConfigurationError("FRESH_ISOLATED_PROCESS_REQUIRED")
        output = fresh_output(args.output)
        previous_root = os.environ.get("ASTRBOT_ROOT")
        previous_logging = logging.root.manager.disable
        try:
            with tempfile.TemporaryDirectory(prefix="nianqing-provider-host-") as root:
                os.environ["ASTRBOT_ROOT"] = root
                # Native SDK warnings can contain key prefixes and completions.
                # No host/SDK logs or traceback are retained, even on failure.
                logging.disable(10_000)
                with open(os.devnull, "w", encoding="utf-8") as sink:
                    with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                        result = asyncio.run(execute(args, output, profile, configuration))
        finally:
            logging.disable(previous_logging)
            if previous_root is None:
                os.environ.pop("ASTRBOT_ROOT", None)
            else:
                os.environ["ASTRBOT_ROOT"] = previous_root
        print(
            json.dumps(
                {
                    "status": result["status"],
                    "cases": result.get("case_count", 0),
                    "real_model_status": result["real_model_status"],
                    "real_model_calls": result["real_model_calls"],
                    "facts": "NOT_REVIEWED",
                    "naturalness": "NOT_REVIEWED",
                },
                ensure_ascii=False,
            )
        )
        return 0 if result["status"] in {"PREPARED_ONLY", "RECORDED_UNREVIEWED"} else 2
    except (KeyboardInterrupt, asyncio.CancelledError):
        print('{"status":"INTERRUPTED","reason":"NO_AUTOMATIC_RETRY"}')
        return 2
    except Exception as exc:
        reason = "ENTRY_REFUSED_OR_FAILED"
        if type(exc) is ConfigurationError or type(exc) is PermissionError:
            candidate = exc.args[0] if exc.args else ""
            if (
                isinstance(candidate, str)
                and candidate.replace("_", "").isupper()
                and len(candidate) < 100
            ):
                reason = candidate
        print(json.dumps({"status": "REFUSED", "reason": reason}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
