"""Prepare continuous M6 evaluation; default is zero credentials and zero calls."""

import asyncio
import hashlib
import json
import sqlite3
from pathlib import Path

from experiments.daily_provider_eval.__main__ import SafeParser, fresh_output, save_json
from experiments.daily_provider_eval.backend import NativeBackend, resolve_config
from experiments.daily_provider_eval.config import ConfigurationError
from experiments.memory_m5.__main__ import private_host

from .config import (
    PERSISTENCE_PROFILES,
    campaign_sha256,
    load_profile,
    persistence_contract,
    request_plan,
)


def plan(plan_name="minimum"):
    from .scenarios import REVIEW_DIMENSIONS, corpus_sha256

    return {
        **request_plan(plan_name),
        "status": "PLANNED_NOT_AUTHORIZED",
        "campaign": "M6",
        "corpus_sha256": campaign_sha256(plan_name),
        "scenario_sha256": corpus_sha256(plan_name),
        "provider_id": "nianqing-deepseek-flash",
        "model": "deepseek-flash",
        "context_turns": 6,
        "automatic_extraction": True,
        "real_model_calls": 0,
        "input_tokens": None,
        "actual_cost": None,
        "future_contexts": "NOT_EXECUTED_AWAITING_PRIOR_REAL_REPLY",
        "fixture_model_replies": False,
        "review_dimensions": {key: "NOT_REVIEWED" for key in REVIEW_DIMENSIONS},
    }


def _seal_databases(output, *, expected_count=None, initialization_complete=True):
    """Checkpoint only this new experiment's synthetic state before hashing.

    After owned plugin writers stop, a successful TRUNCATE checkpoint leaves
    no outstanding WAL frames. It does not commit another writer's transaction. Idle
    connections may still keep the matching WAL index files alive until process
    exit, so only these verified databases' exact sidecars are transient.
    This is artifact sealing, not production backup or restore activation.
    """
    rows, diagnostics, excluded = [], [], set()
    databases = sorted(output.rglob("*.sqlite3"))
    if expected_count is not None and len(databases) != expected_count:
        raise ConfigurationError("M6_STATE_DATABASE_COUNT_MISMATCH")
    for path in databases:
        relative = path.relative_to(output)
        linked = output.is_symlink() or any(
            output.joinpath(*relative.parts[:index]).is_symlink()
            for index in range(1, len(relative.parts) + 1)
        )
        if linked or "state" not in relative.parts:
            raise ConfigurationError("M6_UNEXPECTED_DATABASE_LOCATION")
        connection = None
        try:
            connection = sqlite3.connect(
                path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.1
            )
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
            diagnostics.append(
                {
                    "path": relative.as_posix(),
                    "schema": version,
                    "journal_mode": mode,
                    "inspection": "RAW_SQLITE_READ_ONLY",
                }
            )
            if not initialization_complete:
                continue
            if version != 9:
                raise ConfigurationError("M6_SCHEMA_UNSUPPORTED")
            if mode != "wal":
                raise ConfigurationError("M6_WAL_INCOMPATIBLE")
            connection.close()
            connection = sqlite3.connect(
                path.resolve().as_uri() + "?mode=rw", uri=True, timeout=0.1
            )
            # Recheck after reopening; this directory belongs only to this run.
            if connection.execute("PRAGMA user_version").fetchone()[0] != 9:
                raise ConfigurationError("M6_SCHEMA_UNSUPPORTED")
            if connection.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
                raise ConfigurationError("M6_WAL_INCOMPATIBLE")
            checkpoint = tuple(connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone())
            if checkpoint != (0, 0, 0):
                raise ConfigurationError("M6_DATABASE_CHECKPOINT_INCOMPLETE")
            integrity = connection.execute("PRAGMA integrity_check").fetchall()
            if len(integrity) != 1 or integrity[0][0] != "ok":
                raise ConfigurationError("M6_DATABASE_INTEGRITY_FAILED")
            rows.append(
                {
                    "path": relative.as_posix(),
                    "schema": version,
                    "journal_mode": mode,
                    "checkpoint": {
                        "busy": checkpoint[0],
                        "log_frames": checkpoint[1],
                        "checkpointed_frames": checkpoint[2],
                    },
                    "integrity_check": "ok",
                }
            )
            excluded.update(relative.as_posix() + suffix for suffix in ("-wal", "-shm"))
        except sqlite3.Error:
            if not initialization_complete:
                diagnostics.append(
                    {
                        "path": relative.as_posix(),
                        "inspection": "RAW_SQLITE_READ_ONLY",
                        "failure": "M6_DATABASE_DIAGNOSTIC_UNAVAILABLE",
                    }
                )
                continue
            raise ConfigurationError("M6_DATABASE_SEAL_FAILED") from None
        finally:
            if connection is not None:
                connection.close()
    return {
        "status": (
            "REFUSED_INITIALIZATION_INCOMPLETE"
            if not initialization_complete and databases
            else "CHECKPOINTED_AND_VERIFIED"
            if rows
            else "NO_DATABASES_CREATED"
        ),
        "failure": "M6_INITIALIZATION_INCOMPLETE"
        if not initialization_complete and databases
        else None,
        "refusal": "M6_INITIALIZATION_INCOMPLETE" if not initialization_complete else None,
        "diagnostics": diagnostics,
        "databases": rows,
        "transient_exclusions": sorted(excluded),
        "exclusion_semantics": "Only the exact -wal/-shm files of the listed, successfully TRUNCATE-checkpointed Schema 9 state databases; main databases and every other material remain hashed.",
    }


def _artifact_hashes(output, *, excluded=()):
    result = {}
    for path in sorted(output.rglob("*")):
        if path.is_symlink():
            raise ConfigurationError("ARTIFACT_LINK_NOT_SUPPORTED")
        if (
            path.is_file()
            and path != output / "manifest.json"
            and path.relative_to(output).as_posix() not in excluded
        ):
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            result[path.relative_to(output).as_posix()] = digest.hexdigest()
    return result


async def execute(args, output, profile=None, configuration=None):
    from .analysis import planning_report
    from .harness import evaluate

    plan_name = profile.plan_name if profile else args.plan
    persistence_profile = (
        profile.persistence_profile
        if profile
        else getattr(args, "persistence_profile", "production-strict-v1")
    )
    manifest = {
        **plan(plan_name),
        "status": "PREPARING",
        "business_version": "v0.6.0a41",
        "schema": 9,
        "synthetic_only": True,
        "persistence_profile": persistence_profile,
        "persistence_contract": persistence_contract(persistence_profile),
        "persistence_reports": [],
        "initialization": [],
        "real_model_status": "NOT_RUN",
        "real_qq_delivery": "NOT_TESTED",
        "persistent_database_semantics": "Only independently created synthetic per-sequence SQLite files under this new output; no production database is opened.",
    }
    save_json(output / "manifest.json", manifest)
    backend = None
    try:
        if args.command == "run":
            planned = request_plan(plan_name)["maximum_requests"]
            backend = NativeBackend(
                profile,
                configuration,
                evaluation_fingerprint=campaign_sha256(plan_name),
                save_wire=lambda rows: save_json(output / "native-wire-requests.json", rows),
            )
            await backend.open(cases=planned)
        result = await evaluate(
            output_dir=output / ("evaluation" if backend else "prepared"),
            provider_id=profile.provider_id if profile else "nianqing-deepseek-flash",
            plan_name=plan_name,
            complete=backend.complete if backend else None,
            execution_kind="real_provider" if backend else "not_run",
            persistence_profile=persistence_profile,
        )
        summary = {key: value for key, value in result.items() if key != "records"}
        summary.update(
            plan_name=plan_name,
            corpus_sha256=campaign_sha256(plan_name),
            request_plan=request_plan(plan_name),
            wire_request_attempts=len(backend.wire_requests) if backend else 0,
            responses_received=backend.responses if backend else 0,
            real_model_calls=None if backend and backend.wire_requests else 0,
            actual_cost=None,
            backend_failure=backend.failure_code if backend else None,
        )
        save_json(output / "summary.json", summary)
        manifest.update(
            persistence_reports=summary.get("persistence_reports", []),
            initialization=summary.get("initialization", []),
            primary_failure=summary.get("primary_failure"),
        )
        if manifest["primary_failure"]:
            manifest["reason"] = manifest["primary_failure"]["reason"]
        save_json(
            output / "planning-analysis.json",
            planning_report(plan_name, prepared_records=result.get("records")),
        )
        if backend:
            completed = (
                result.get("status") in {"COMPLETED", "RECORDED_UNREVIEWED"}
                and backend.failure_code is None
                and backend.responses == request_plan(plan_name)["maximum_requests"]
            )
            manifest["status"] = "RECORDED_UNREVIEWED" if completed else "INCOMPLETE_WITH_FAILURE"
            manifest["real_model_status"] = (
                "ATTEMPTED_UNREVIEWED" if backend.wire_requests else "NOT_RUN"
            )
        else:
            manifest["status"] = result.get("status", "PREPARED_ONLY")
        initialization_complete = not any(
            item.get("status") == "FAILED" for item in summary.get("initialization", [])
        )
        try:
            sealing = _seal_databases(
                output,
                expected_count=request_plan(plan_name)["sequence_count"]
                if manifest["status"] in {"PREPARED_ONLY", "RECORDED_UNREVIEWED"}
                else None,
                initialization_complete=initialization_complete,
            )
        except ConfigurationError as exc:
            sealing = {
                "status": "REFUSED",
                "failure": exc.args[0],
                "databases": [],
                "diagnostics": [],
                "transient_exclusions": [],
            }
            manifest["status"] = "INCOMPLETE_WITH_FAILURE"
            if not manifest.get("primary_failure"):
                manifest["primary_failure"] = {"stage": "database_sealing", "reason": exc.args[0]}
                manifest["reason"] = exc.args[0]
        sealed = initialization_complete and sealing["status"] in {
            "CHECKPOINTED_AND_VERIFIED",
            "NO_DATABASES_CREATED",
        }
        manifest.update(
            real_model_calls=summary["real_model_calls"],
            wire_request_attempts=summary["wire_request_attempts"],
            responses_received=summary["responses_received"],
            sequence_count=request_plan(plan_name)["sequence_count"],
            database_sealing=sealing,
            artifact_hashing={
                "status": "COMPLETED" if sealed else "NOT_PERFORMED_DATABASE_SEAL_REFUSED",
                "complete": sealed,
            },
            files=_artifact_hashes(output, excluded=sealing["transient_exclusions"])
            if sealed
            else {},
        )
        save_json(output / "manifest.json", manifest)
        return manifest
    except BaseException:
        manifest["status"] = "INTERRUPTED_OR_REFUSED"
        if backend:
            manifest.update(
                wire_request_attempts=len(backend.wire_requests),
                responses_received=backend.responses,
                backend_failure=backend.failure_code,
            )
            if backend.wire_requests:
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
    p.add_argument("--plan", choices=("minimum", "recommended"), default="minimum")
    for name in ("prepare", "check", "startup-check", "run"):
        p = commands.add_parser(name)
        if name in {"check", "startup-check", "run"}:
            p.add_argument("--profile", type=Path, required=True)
            p.add_argument("--astrbot-config", type=Path, required=True)
        else:
            p.add_argument("--plan", choices=("minimum", "recommended"), default="minimum")
            p.add_argument(
                "--persistence-profile",
                choices=PERSISTENCE_PROFILES,
                default="production-strict-v1",
            )
        if name in {"prepare", "run"}:
            p.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command in {None, "plan"}:
            result = plan(getattr(args, "plan", "minimum"))
            if args.command is None:
                result["status"] = "NOT_RUN_NO_AUTHORIZATION"
        else:
            profile = configuration = None
            if args.command in {"check", "startup-check", "run"}:
                profile = load_profile(args.profile)
                if args.command == "run":
                    profile.require_authorized(
                        campaign_sha256(profile.plan_name),
                        cases=request_plan(profile.plan_name)["maximum_requests"],
                    )
                configuration = resolve_config(args.astrbot_config, profile)
            if args.command == "check":
                result = {
                    "status": "CONFIGURATION_CHECKED_NOT_TESTED",
                    "provider_id": profile.provider_id,
                    "model": profile.model,
                    "plan_name": profile.plan_name,
                    "real_model_calls": 0,
                    "persistence_profile": profile.persistence_profile,
                    "persistence_contract": persistence_contract(profile.persistence_profile),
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
                key: result[key]
                for key in (
                    "status",
                    "campaign",
                    "plan_name",
                    "sequence_count",
                    "corpus_sha256",
                    "real_model_calls",
                    "real_model_status",
                    "provider_id",
                    "model",
                    "service_availability",
                    "persistence_profile",
                    "reason",
                )
                if key in result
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
        reason = "M6_ENTRY_REFUSED_OR_FAILED"
        if type(exc) in {ConfigurationError, PermissionError} and exc.args:
            code = exc.args[0]
            if isinstance(code, str) and len(code) < 100 and code.replace("_", "").isupper():
                reason = code
        print(json.dumps({"status": "REFUSED", "reason": reason}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
