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
from .cases import cases, connectivity_question, connectivity_sha256, corpus_sha256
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


async def inspect_binding(profile, configuration):
    backend = NativeBackend(profile, configuration)
    try:
        await backend.open(inspect_only=True)
        return {
            "status": "NATIVE_BINDING_CHECKED_NO_REQUEST",
            "real_model_calls": 0,
            "provider_id": profile.provider_id,
            "model": backend.provider.get_model(),
            "destination_matches": True,
            "binding_implementation": "AstrBot 4.29.4 openai_chat_completion",
            "service_availability": "NOT_TESTED",
            "facts": "NOT_REVIEWED",
            "naturalness": "NOT_REVIEWED",
        }
    finally:
        await backend.close()


async def execute(args, output, profile=None, configuration=None):
    from .harness import evaluate

    backend = None
    manifest = {
        "tool_version": TOOL_VERSION,
        "business_version": "v0.6.0a41",
        "schema": 9,
        "synthetic_only": True,
        "corpus_sha256": connectivity_sha256() if args.command == "probe" else corpus_sha256(),
        "purpose": "connectivity" if args.command == "probe" else "evaluation",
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
        if args.command in {"run", "probe"}:
            backend = NativeBackend(
                profile,
                configuration,
                save_wire=lambda rows: save_json(output / "native-wire-requests.json", rows),
            )
            await backend.open(
                cases=args.max_cases,
                purpose="connectivity" if args.command == "probe" else "evaluation",
            )
        if args.command == "probe":
            arguments = {
                "chat_provider_id": profile.provider_id,
                "prompt": connectivity_question(),
                "system_prompt": "这是经授权的连通性检查，不是记忆质量评审，不执行工具或任何外部操作。",
                "contexts": [],
            }
            record = {
                "id": "connectivity",
                "status": "IN_FLIGHT",
                "failure": None,
                "input": arguments,
                "raw_reply": None,
                "final_reply": None,
                "usage_status": "NOT_MEASURED",
                "facts": "NOT_APPLICABLE",
                "naturalness": "NOT_REVIEWED",
                "purpose": "connectivity",
                "corpus_sha256": connectivity_sha256(),
            }
            manifest["facts"] = "NOT_APPLICABLE"
            save_json(output / "probe.json", record)
            try:
                response = await backend.complete(arguments)
                record.update(
                    raw_reply=response.completion_text,
                    has_tool_calls=bool(response.tools_call_name),
                    usage=vars(response.usage) if response.usage else None,
                    usage_status="PROVIDER_REPORTED"
                    if response.usage is not None
                    else "NOT_MEASURED",
                )
                save_json(output / "probe.json", record)
                if response.tools_call_name:
                    raise PermissionError("TOOL_RESPONSE_NOT_ACCEPTED")
                record.update(
                    status="RESPONSE_RECEIVED",
                    raw_reply=response.completion_text,
                    final_reply=response.completion_text.strip(),
                    usage=vars(response.usage) if response.usage else None,
                )
            except BaseException:
                record["status"], record["failure"] = (
                    "OUTCOME_UNKNOWN_OR_REFUSED",
                    backend.failure_code or "PROBE_FAILED",
                )
                raise
            finally:
                save_json(output / "probe.json", record)
            result = {
                "records": [record],
                "execution_kind": "real_provider",
                "real_model_status": "ATTEMPTED_UNREVIEWED",
                "real_model_calls": None,
                "provider_calls": backend.logical_calls,
                "purpose": "connectivity",
            }
        else:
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
            summary["response_counter_semantics"] = (
                "Native responses accepted by safe-field validation; invalid raw replies may be withheld"
            )
            summary["backend_failure"] = backend.failure_code
            summary["real_model_calls"] = None
            summary["real_model_status"] = (
                "ATTEMPTED_UNREVIEWED" if backend.wire_requests else "NOT_RUN"
            )
            summary["inference_overrides"] = {
                "max_tokens": backend._output_limit,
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
    commands.add_parser("plan")
    for name in ("prepare", "check", "startup-check", "probe", "run"):
        command = commands.add_parser(name)
        if name != "prepare":
            command.add_argument("--profile", type=Path, required=True)
            command.add_argument("--astrbot-config", type=Path, required=True)
        if name not in {"check", "startup-check"}:
            command.add_argument("--output", type=Path, required=True)
        if name in {"prepare", "run"}:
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
    if args.command == "plan":
        print(
            json.dumps(
                {
                    "status": "PLANNED_NOT_AUTHORIZED",
                    "real_model_calls": 0,
                    "preferred_model": "deepseek-flash",
                    "comparison_model": "deepseek-v4-pro",
                    "connectivity_calls": 1,
                    "evaluation_calls": len(cases()),
                    "total_calls": 1 + len(cases()),
                    "connectivity_output_tokens": 32,
                    "evaluation_output_tokens_per_call": 512,
                    "output_token_upper_bound": 32 + len(cases()) * 512,
                    "input_tokens": None,
                    "actual_cost": None,
                    "usage_status": "NOT_MEASURED",
                    "corpus_sha256": corpus_sha256(),
                    "connectivity_sha256": connectivity_sha256(),
                    "comparison_requires_separate_authorization": True,
                },
                ensure_ascii=False,
            )
        )
        return 0
    try:
        profile = configuration = None
        if args.command != "prepare":
            profile = load_profile(args.profile)
            if args.command in {"run", "probe"}:
                if args.command == "probe":
                    args.max_cases = 1
                profile.require_authorized(
                    connectivity_sha256() if args.command == "probe" else corpus_sha256(),
                    cases=args.max_cases,
                    purpose="connectivity" if args.command == "probe" else "evaluation",
                )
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
        output = None if args.command == "startup-check" else fresh_output(args.output)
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
                        if args.command == "startup-check":
                            result = asyncio.run(inspect_binding(profile, configuration))
                        else:
                            result = asyncio.run(execute(args, output, profile, configuration))
        finally:
            logging.disable(previous_logging)
            if previous_root is None:
                os.environ.pop("ASTRBOT_ROOT", None)
            else:
                os.environ["ASTRBOT_ROOT"] = previous_root
        if args.command == "startup-check":
            print(json.dumps(result, ensure_ascii=False))
            return 0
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
