"""Prepare M5 locally; real requests require a separate explicit campaign grant."""

import asyncio
import contextlib
import copy
import hashlib
import importlib.metadata
import json
import logging
import os
import sys
import tempfile
from pathlib import Path

from experiments.daily_provider_eval.__main__ import SafeParser, fresh_output, save_json
from experiments.daily_provider_eval.backend import NativeBackend, resolve_config
from experiments.daily_provider_eval.config import ConfigurationError

from .config import campaign_sha256, load_profile
from .prompts import compose_system_prompt, variants_manifest


def plan(variant="baseline"):
    return {
        "status": "PLANNED_NOT_AUTHORIZED",
        "campaign": "M5",
        "corpus_sha256": campaign_sha256(variant),
        "provider_id": "nianqing-deepseek-flash",
        "model": "deepseek-flash",
        "prompt_variant": variant,
        "context_turns": 6,
        "max_real_requests": 8,
        "max_output_tokens_per_request": 400,
        "max_output_tokens_total": 3200,
        "real_model_calls": 0,
        "automatic_retry": False,
        "connectivity_probe_requests": 0,
        "full_paired_ab_requests": 16,
        "full_paired_ab_authorized": False,
        "input_tokens": None,
        "actual_cost": None,
        "history_semantics": "Synthetic fixture dialogue followed by one terminal request per scenario; not continuous real-model multi-turn qualification",
    }


@contextlib.contextmanager
def private_host():
    if importlib.metadata.version("astrbot") != "4.29.4":
        raise ConfigurationError("PINNED_ASTRBOT_REQUIRED")
    if "astrbot.core" in sys.modules:
        raise ConfigurationError("FRESH_ISOLATED_PROCESS_REQUIRED")
    prior_root, prior_logging = os.environ.get("ASTRBOT_ROOT"), logging.root.manager.disable
    try:
        with tempfile.TemporaryDirectory(prefix="nianqing-m5-host-") as root:
            os.environ["ASTRBOT_ROOT"] = root
            logging.disable(10000)
            with open(os.devnull, "w", encoding="utf-8") as sink:
                with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                    yield
    finally:
        logging.disable(prior_logging)
        if prior_root is None:
            os.environ.pop("ASTRBOT_ROOT", None)
        else:
            os.environ["ASTRBOT_ROOT"] = prior_root


def offline_style_comparison(records):
    """One frozen input, two display variants; never a second model request."""
    rows = []
    for record in records:
        original = (record.get("input") or {}).get("main_llm_kwargs")
        if not original:
            rows.append({"id": record["id"], "status": "NO_PREPARED_INPUT"})
            continue
        baseline, candidate = copy.deepcopy(original), copy.deepcopy(original)
        candidate["system_prompt"] = compose_system_prompt(original["system_prompt"], "candidate")
        assert {k: v for k, v in baseline.items() if k != "system_prompt"} == {
            k: v for k, v in candidate.items() if k != "system_prompt"
        }
        rows.append(
            {
                "id": record["id"],
                "status": "OFFLINE_INPUTS_ONLY",
                "baseline": baseline,
                "candidate": candidate,
                "same_evidence_and_history": True,
                "only_change": "appended_candidate_style_suffix",
                "raw_reply": None,
                "final_reply": None,
                "facts": "NOT_REVIEWED",
                "naturalness": "NOT_REVIEWED",
                "real_model_calls": 0,
            }
        )
    return {
        "status": "OFFLINE_NOT_A_MODEL_COMPARISON",
        "real_model_calls": 0,
        "source_snapshots_revalidated_for_submission": False,
        "variants": variants_manifest(),
        "records": rows,
    }


async def execute(args, output, profile=None, configuration=None):
    from .analysis import USER_REPORTED_QUOTE, analyse_records
    from .harness import evaluate

    variant = profile.prompt_variant if profile else args.variant
    manifest = {
        **plan(variant),
        "status": "PREPARING",
        "business_version": "v0.6.0a41",
        "schema": 9,
        "synthetic_only": True,
        "real_model_status": "NOT_RUN",
        "facts": "NOT_REVIEWED",
        "naturalness": "NOT_REVIEWED",
        "real_qq_delivery": "NOT_TESTED",
    }
    save_json(output / "manifest.json", manifest)
    backend = None
    try:
        prepared = await evaluate(
            output_dir=output / "prepared",
            provider_id=profile.provider_id if profile else "nianqing-deepseek-flash",
            prompt_variant=variant,
            max_cases=args.max_cases,
        )
        save_json(
            output / "preparation-summary.json",
            {k: v for k, v in prepared.items() if k != "records"},
        )
        save_json(
            output / "planning-analysis.json",
            analyse_records(prepared["records"], prices=USER_REPORTED_QUOTE),
        )
        if args.command == "compare":
            comparison = offline_style_comparison(prepared["records"])
            save_json(output / "offline-style-comparison.json", comparison)
            transformed = copy.deepcopy(prepared["records"])
            for row, pair in zip(transformed, comparison["records"], strict=True):
                if row.get("input") is not None and "candidate" in pair:
                    row["input"]["actual_llm_kwargs"] = pair["candidate"]
            candidate_plan = analyse_records(transformed, prices=USER_REPORTED_QUOTE)
            candidate_plan["input_origin"] = "OFFLINE_STYLE_TRANSFORM_NOT_SUBMITTED"
            save_json(output / "candidate-planning-analysis.json", candidate_plan)
        ready = all(r.get("readiness", {}).get("status") == "READY" for r in prepared["records"])
        result = prepared
        if args.command == "run" and ready:
            backend = NativeBackend(
                profile,
                configuration,
                evaluation_fingerprint=campaign_sha256(variant),
                save_wire=lambda rows: save_json(output / "native-wire-requests.json", rows),
            )
            await backend.open(cases=args.max_cases)
            result = await evaluate(
                output_dir=output / "evaluation",
                provider_id=profile.provider_id,
                complete=backend.complete,
                execution_kind="real_provider",
                max_cases=args.max_cases,
                prompt_variant=variant,
            )
        summary = {k: v for k, v in result.items() if k != "records"}
        summary.update(
            corpus_sha256=campaign_sha256(variant),
            prompt_variant=variant,
            case_statuses=[
                {
                    "id": r["id"],
                    "status": r["status"],
                    "failure": r["failure"],
                    "readiness": r["readiness"],
                }
                for r in result["records"]
            ],
            wire_request_attempts=len(backend.wire_requests) if backend else 0,
            responses_received=backend.responses if backend else 0,
            real_model_calls=None if backend and backend.wire_requests else 0,
            actual_cost=None,
        )
        if backend:
            summary["backend_failure"] = backend.failure_code
            summary["inference_overrides"] = {
                "max_tokens": profile.max_output_tokens,
                "temperature": 0,
                "timeout_seconds": profile.timeout_seconds,
                "wire_attempts_per_case": 1,
            }
        save_json(output / "summary.json", summary)
        manifest.update(
            status="BLOCKED_INPUT_GAP" if not ready else "PREPARED_ONLY",
            case_count=len(result["records"]),
            real_model_calls=summary["real_model_calls"],
        )
        if backend:
            manifest["real_model_status"] = (
                "ATTEMPTED_UNREVIEWED" if backend.wire_requests else "NOT_RUN"
            )
            manifest["status"] = "RECORDED_UNREVIEWED"
        if any(r["failure"] is not None for r in result["records"]):
            manifest["status"] = "INCOMPLETE_WITH_FAILURE"
        manifest["files"] = {
            p.relative_to(output).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(output.rglob("*.json"))
            if p != output / "manifest.json"
        }
        save_json(output / "manifest.json", manifest)
        return manifest
    except BaseException:
        manifest["status"] = "INTERRUPTED_OR_REFUSED"
        if backend and backend.wire_requests:
            manifest.update(real_model_calls=None, real_model_status="OUTCOME_UNKNOWN")
        save_json(output / "manifest.json", manifest)
        raise
    finally:
        if backend:
            await backend.close()


def main(argv=None):
    parser = SafeParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", parser_class=SafeParser)
    p = commands.add_parser("plan")
    p.add_argument("--variant", choices=("baseline", "candidate"), default="baseline")
    for name in ("prepare", "compare", "check", "startup-check", "run"):
        p = commands.add_parser(name)
        if name in {"check", "startup-check", "run"}:
            p.add_argument("--profile", type=Path, required=True)
            p.add_argument("--astrbot-config", type=Path, required=True)
        else:
            p.add_argument("--variant", choices=("baseline", "candidate"), default="baseline")
        if name in {"prepare", "compare", "run"}:
            p.add_argument("--output", type=Path, required=True)
            p.add_argument("--max-cases", type=int, choices=range(1, 9), default=8)
    args = parser.parse_args(argv)
    try:
        if args.command in {None, "plan"}:
            result = plan(getattr(args, "variant", "baseline"))
            if args.command is None:
                result["status"] = "NOT_RUN_NO_AUTHORIZATION"
        else:
            profile = configuration = None
            if args.command in {"check", "startup-check", "run"}:
                profile = load_profile(args.profile)
                if args.command == "run":
                    profile.require_authorized(
                        campaign_sha256(profile.prompt_variant), cases=args.max_cases
                    )
                configuration = resolve_config(args.astrbot_config, profile)
            if args.command == "check":
                result = {
                    "status": "CONFIGURATION_CHECKED_NOT_TESTED",
                    "provider_id": profile.provider_id,
                    "model": profile.model,
                    "real_model_calls": 0,
                }
            else:
                output = None if args.command == "startup-check" else fresh_output(args.output)
                with private_host():
                    if args.command == "startup-check":
                        from experiments.daily_provider_eval.__main__ import inspect_binding

                        result = asyncio.run(inspect_binding(profile, configuration))
                    else:
                        result = asyncio.run(execute(args, output, profile, configuration))
            result = {
                k: result[k]
                for k in (
                    "status",
                    "case_count",
                    "corpus_sha256",
                    "real_model_calls",
                    "real_model_status",
                    "provider_id",
                    "model",
                    "service_availability",
                )
                if k in result
            }
        print(json.dumps(result, ensure_ascii=False))
        return (
            0
            if result["status"]
            in {
                "NOT_RUN_NO_AUTHORIZATION",
                "PLANNED_NOT_AUTHORIZED",
                "CONFIGURATION_CHECKED_NOT_TESTED",
                "NATIVE_BINDING_CHECKED_NO_REQUEST",
                "PREPARED_ONLY",
                "RECORDED_UNREVIEWED",
            }
            else 2
        )
    except (KeyboardInterrupt, asyncio.CancelledError):
        print('{"status":"INTERRUPTED","reason":"NO_AUTOMATIC_RETRY"}')
        return 2
    except Exception as exc:
        reason = "M5_ENTRY_REFUSED_OR_FAILED"
        if type(exc) in {ConfigurationError, PermissionError} and exc.args:
            code = exc.args[0]
            if isinstance(code, str) and len(code) < 100 and code.replace("_", "").isupper():
                reason = code
        print(json.dumps({"status": "REFUSED", "reason": reason}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
