"""Observe real plugin conversations without manufacturing earlier replies.

Preparation stops before the first submission in each fresh database. Test
doubles are supported only as an explicitly labeled test execution kind. The
real entry binds the existing native AstrBot backend, never a scripted callback.
"""

from __future__ import annotations

import asyncio
import copy
import json
import sys
from pathlib import Path

from experiments.daily_provider_eval.harness import (
    PreparationFinished,
    _CaseFile,
    _context,
    _event,
    _json_value,
    _plugin_class,
)
from experiments.memory_m5.harness import _event_result, _observed_input, _settings, _state
from nianqing.memory import Extraction, ambiguous_statement

from .config import PERSISTENCE_PROFILES, persistence_contract
from .scenarios import REVIEW_DIMENSIONS, sequences

PROVIDER = "nianqing-deepseek-flash"
KINDS = {"not_run", "test_double", "real_provider"}


class _InitializationError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _initialization_reason(exc):
    """Accept only native fixed codes/messages, including qualified host imports."""
    code = getattr(exc, "code", None)
    if isinstance(code, str) and code in {
        "directory_durability_unavailable",
        "M6_SCHEMA_UNSUPPORTED",
        "M6_WAL_INCOMPATIBLE",
        "M6_JOURNAL_UNAVAILABLE",
        "M6_PERSISTENCE_LEVEL_NOT_ALLOWED",
        "M6_INITIALIZATION_INCOMPLETE",
    }:
        return code
    if any(base.__name__ == "JournalError" for base in type(exc).__mro__):
        message = exc.args[0] if exc.args and isinstance(exc.args[0], str) else None
        if message in {
            "synthetic_persistence_scope_invalid",
            "synthetic_persistence_scope_mismatch",
        }:
            return "M6_PERSISTENCE_LEVEL_NOT_ALLOWED"
        return "M6_JOURNAL_UNAVAILABLE"
    if exc.args == ("Database schema is newer than this plugin",):
        return "M6_SCHEMA_UNSUPPORTED"
    return "M6_INITIALIZATION_INCOMPLETE"


def _persistence_report(plugin, fallback=None):
    store = getattr(plugin, "store", None) or fallback
    if store is None:
        return None
    report = getattr(store, "persistence_report", None)
    return _json_value(report()) if callable(report) else None


def _bind_synthetic_storage(plugin, database, policy_store=None):
    """Bind only this instance using its host module's Storage and exact dataset."""
    module = sys.modules[type(plugin).__module__]
    storage_class = module.Storage
    first = policy_store is None
    store = storage_class.for_synthetic_test(database) if first else policy_store
    policy = store.persistence

    def make_storage(path):
        if Path(path).resolve() != database.resolve():
            raise _InitializationError("M6_PERSISTENCE_LEVEL_NOT_ALLOWED")
        return store if first else storage_class(path, persistence=policy)

    plugin._make_storage = make_storage
    return store


def _check_initialized(plugin, expected_profile, initialization):
    """Check each prerequisite without hiding the earlier initialization error."""
    checks = initialization["checks"]
    store = getattr(plugin, "store", None)
    if store is None or getattr(plugin, "service", None) is None:
        raise _InitializationError("M6_INITIALIZATION_INCOMPLETE")
    report = _persistence_report(plugin)
    allowed = report is not None and report.get("profile") == expected_profile
    checks["persistence_policy"] = {"status": "PASSED" if allowed else "FAILED"}
    if not allowed:
        raise _InitializationError("M6_PERSISTENCE_LEVEL_NOT_ALLOWED")
    with store._connect() as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        checks["sqlite_schema"] = {
            "status": "PASSED" if version == 9 else "FAILED",
            "observed": version,
        }
        if version != 9:
            raise _InitializationError("M6_SCHEMA_UNSUPPORTED")
        mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
        checks["sqlite_wal"] = {"status": "PASSED" if mode == "wal" else "FAILED", "observed": mode}
        if mode != "wal":
            raise _InitializationError("M6_WAL_INCOMPATIBLE")
        try:
            journal = store.privacy_journal
            journal.load()
            checkpoint = journal.checkpoint()
            row = connection.execute(
                "SELECT outcome FROM audit WHERE category='privacy_registry' ORDER BY id DESC LIMIT 1"
            ).fetchone()
            binding = json.loads(row[0]) if row else None
            bound = (
                isinstance(binding, dict)
                and set(binding) == {"ledger_id", "format"}
                and binding["format"] == 1
                and binding["ledger_id"] == checkpoint["ledger_id"]
            )
        except Exception:
            checks["privacy_journal"] = {
                "status": "FAILED",
                "initialized": False,
                "binding_verified": False,
            }
            raise _InitializationError("M6_JOURNAL_UNAVAILABLE") from None
        checks["privacy_journal"] = {
            "status": "PASSED" if bound else "FAILED",
            "initialized": True,
            "binding_verified": bound,
        }
        if not bound:
            raise _InitializationError("M6_JOURNAL_UNAVAILABLE")


def _initialization():
    return {
        "status": "NOT_STARTED",
        "stage": "not_started",
        "reason": None,
        "checks": {
            name: {"status": "NOT_CHECKED"}
            for name in ("sqlite_schema", "sqlite_wal", "privacy_journal", "persistence_policy")
        },
    }


async def _initialize_plugin(
    plugin, database, record, artifact, persistence_profile, policy_store=None
):
    initialization = _initialization()
    record["initialization"] = initialization
    record["initialization_attempts"].append(initialization)
    initialization.update(status="INITIALIZING", stage="storage_policy_binding", reason=None)
    try:
        if persistence_profile == "synthetic-windows-file-sync-v1":
            policy_store = _bind_synthetic_storage(plugin, database, policy_store)
            record["persistence"] = _persistence_report(plugin, policy_store)
        initialization["stage"] = "plugin_initialize"
        artifact.save(record)
        await plugin.initialize()
        record["persistence"] = _persistence_report(plugin, policy_store)
        initialization["stage"] = "state_compatibility"
        _check_initialized(plugin, persistence_profile, initialization)
        initialization["persistence"] = copy.deepcopy(record["persistence"])
        initialization.update(status="INITIALIZED", stage="ready")
        return policy_store
    except Exception as exc:
        initialization.update(status="FAILED", reason=_initialization_reason(exc))
        record["persistence"] = _persistence_report(plugin, policy_store)
        initialization["persistence"] = copy.deepcopy(record["persistence"])
        raise


def _review():
    return dict.fromkeys(REVIEW_DIMENSIONS, "NOT_REVIEWED")


def _writes(plugin, event_id, owner, scope):
    """Actual database rows after commit, not inferred from a model's words."""
    with plugin.store._connect() as conn:
        conn.execute("BEGIN")
        if conn.execute("PRAGMA user_version").fetchone()[0] != 9:
            raise ValueError("M6_SCHEMA_MISMATCH")
        memories = [
            dict(row)
            for row in conn.execute(
                "SELECT m.*,v.current_revision_id FROM memories m "
                "LEFT JOIN memory_v2_meta v ON v.memory_id=m.id "
                "WHERE m.owner=? AND m.origin_scope=? ORDER BY m.id LIMIT 513",
                (owner, scope),
            )
        ]
        versions = [
            dict(row)
            for row in conn.execute(
                "SELECT r.*,p.source_kind,p.writer FROM memory_revisions r "
                "JOIN memory_revision_provenance p ON p.revision_id=r.id "
                "WHERE r.owner_snapshot=? AND r.origin_scope_snapshot=? "
                "ORDER BY r.memory_id,r.revision_no LIMIT 513",
                (owner, scope),
            )
        ]
        if len(memories) > 512 or len(versions) > 512:
            raise ValueError("M6_OBSERVATION_BUDGET_EXHAUSTED")
        current_versions = {row["id"]: row for row in versions}
        episode_records = [
            row
            for row in memories
            if current_versions.get(row["current_revision_id"], {}).get("writer")
            in {"memory.episode_identity", "memory.episode_step", "memory.episode_link"}
        ]
        associations = [
            dict(row)
            for row in conn.execute(
                "SELECT a.* FROM memory_associations a "
                "JOIN memory_revisions r ON r.id=a.source_revision "
                "WHERE r.owner_snapshot=? AND r.origin_scope_snapshot=? "
                "ORDER BY a.id LIMIT 129",
                (owner, scope),
            )
        ]
        links = [
            dict(row)
            for row in conn.execute(
                "SELECT l.* FROM memory_links l JOIN memories m ON m.id=l.derived_id "
                "WHERE m.owner=? AND m.origin_scope=? "
                "ORDER BY l.source_id,l.derived_id LIMIT 513",
                (owner, scope),
            )
        ]
        return {
            "schema": 9,
            "memories": memories,
            "versions": versions,
            "versions_written_by_this_event": [
                v for v in versions if v["source_event"] == event_id
            ],
            "natural_event_rows": [row for row in memories if row["kind"] == "recent_event"],
            "structured_episode_records": episode_records,
            "structured_event_graph": (
                "RECORDS_PRESENT_REQUIRE_TRUSTED_QUERY" if episode_records else "NOT_OBSERVED"
            ),
            "memory_associations": associations,
            "association_observation_truncated": len(associations) >= 129,
            "dependency_links": links,
            "dependency_observation_truncated": len(links) >= 513,
            "observation_is_not_fact_confirmation": True,
        }


def _chain(snapshot, previous):
    """Match actual retained pairs to previously committed visible replies."""
    prior = {t["event_id"]: t for t in previous if t["status"] == "COMPLETED"}
    rows = snapshot["retained_history_rows"]
    used = []
    for item in rows:
        row = item["row"]
        original = prior.get(row["event_id"])
        if (
            original is None
            or original["question"] != row["prompt"]
            or original["final_reply"] != row["response"]
        ):
            raise ValueError("M6_UNVERIFIED_PRIOR_REPLY")
        used.append(row["event_id"])
    receipt_ids = {row[0] for row in snapshot["read_receipt"]["history"]}
    if set(used) != receipt_ids or len(snapshot["history"]) != 2 * len(used):
        raise ValueError("M6_HISTORY_RECEIPT_MISMATCH")
    arguments = snapshot["actual_llm_kwargs"]
    if arguments["contexts"] != snapshot["history"]:
        raise ValueError("M6_SUBMITTED_HISTORY_MISMATCH")
    return {
        "status": "VERIFIED_PLUGIN_ADMITTED_HISTORY",
        "used_prior_event_ids": used,
        "actual_history_turns": len(used),
        "prior_reply_kind": "NONE" if not previous else previous[-1]["response_origin"],
        "immediate_previous": (
            "NO_PREVIOUS_TURN"
            if not previous
            else "INCLUDED"
            if previous[-1]["event_id"] in used
            else "NOT_ADMITTED_OR_NOT_RETAINED_BY_PLUGIN"
        ),
        "filtered_or_evicted_prior_event_ids": sorted(set(prior) - set(used)),
        "missing_reason_is_not_guessed": True,
    }


def _long_term(spec, snapshot, previous, database):
    """Structural provenance check, never a factual/naturalness model score."""
    if not spec.long_term_probe:
        return {"status": "NOT_A_LONG_TERM_PROBE"}
    source_events = {
        previous[n - 1]["event_id"] for n in spec.source_turns if 0 < n <= len(previous)
    }
    used_events = set(snapshot["chain"]["used_prior_event_ids"])
    recent = "\n".join(str(item.get("content", "")) for item in snapshot["history"])
    exposed = [fragment for fragment in spec.evidence_fragments if fragment in recent]
    current = [
        row
        for row in database["memories"]
        if row["source_event"] in source_events
        and (spec.memory_key is None or row["key"] == spec.memory_key)
        and (
            not spec.evidence_fragments
            or any(part in row["content"] for part in spec.evidence_fragments)
        )
    ]
    direct_reads = {
        (row[0], row[1], row[2])
        for row in snapshot["read_receipt"]["memories"]
        if row[3] != "inherited"
    }
    supplied = [
        row
        for row in current
        if (row["id"], row["current_revision_id"], row["source_event"]) in direct_reads
        and any(
            item["id"] == row["id"]
            and item["content"] == row["content"]
            and item.get("revision_id") == row["current_revision_id"]
            for item in snapshot["memories"]
        )
        and snapshot["memory_prompt"] in snapshot["actual_llm_kwargs"]["system_prompt"]
    ]
    status = (
        "SHORT_TERM_CONTAMINATION"
        if exposed or source_events & used_events
        else "MISSING_LONG_TERM_WRITE"
        if not current
        else "INPUT_GAP"
        if not supplied
        else "LONG_TERM_EVIDENCE_PRESENT_NO_LITERAL_HISTORY_LEAK"
    )
    return {
        "status": status,
        "source_turns": list(spec.source_turns),
        "recent_answer_fragments": exposed,
        "current_memory_ids": [row["id"] for row in current],
        "actually_supplied_versions": [
            [row["id"], row["current_revision_id"], row["source_event"]] for row in supplied
        ],
        "semantic_paraphrase_contamination": "REQUIRES_HUMAN_REVIEW",
        "model_recall_accuracy": "NOT_REVIEWED",
    }


async def _turn(
    plugin, scenario, spec, row, previous, artifact, record, complete, *, attempt_prefix=None
):
    from astrbot.core.message.components import Plain
    from astrbot.core.provider.entities import LLMResponse

    original_message_id = f"m6-{scenario.identifier}-{row['ordinal']}"
    message_id = (
        original_message_id if attempt_prefix is None else f"{attempt_prefix}-{original_message_id}"
    )
    event = _event(scenario, spec.statement, message_id)
    identity = plugin._ingress.reply_context(event)
    if identity is None:
        raise ValueError("M6_IDENTITY_REJECTED")
    row.update(
        event_id=identity.event_id,
        identity={
            "actor": identity.actor,
            "scope": identity.scope,
            "run_id": plugin.service.run_id,
        },
        status="PREPARING",
    )
    row["state_before"] = await _state(plugin, identity)
    row["persona_before"] = _json_value(
        await plugin.service.persona.project(identity.actor, identity.scope)
    )
    original_diagnostic_factory = plugin._make_chat_diagnostics
    backend = getattr(complete, "__self__", None)
    if record["execution_kind"] == "real_provider":
        from experiments.daily_provider_eval.backend import NativeBackend

        if not isinstance(backend, NativeBackend):
            raise ValueError("M6_REAL_BACKEND_REQUIRED")

        def request_counter():
            return len(backend.wire_requests)
    else:
        # Explicit offline callbacks never measure a real model result.
        def request_counter():
            return 0

    diagnostics = type(original_diagnostic_factory())(request_counter=request_counter)
    plugin._make_chat_diagnostics = lambda: diagnostics
    original_capture = plugin.service.memory.capture_reads
    captured_context = None

    async def capture(owner, scope, context, **kwargs):
        nonlocal captured_context
        await original_capture(owner, scope, context, **kwargs)
        captured_context = context
        row["input"] = _observed_input(plugin, context)
        row["input"]["retained_history_rows"] = copy.deepcopy(context.recall_state["history"])
        artifact.save(record)

    plugin.service.memory.capture_reads = capture

    async def generate(**kwargs):
        kind = (
            "memory_extraction"
            if "[NIANQING_MEMORY_EXTRACTION]" in kwargs.get("system_prompt", "")
            else "reply"
        )
        if (
            kwargs.get("chat_provider_id") != PROVIDER
            or row["failure"] is not None
            or kind == "reply"
            and row["calls"]
            or kind == "memory_extraction"
            and (
                len(row["calls"]) != 1
                or row["calls"][0]["purpose"] != "reply"
                or ambiguous_statement(spec.statement)
            )
        ):
            raise ValueError("M6_UNEXPECTED_MODEL_CALL")
        call = {
            "purpose": kind,
            "actual_llm_kwargs": _json_value(kwargs),
            "submission_status": "NOT_SUBMITTED",
            "raw_reply": None,
            "usage": None,
            "usage_status": "NOT_MEASURED",
            "failure": None,
        }
        row["calls"].append(call)
        if kind == "reply":
            if row["input"] is None:
                raise ValueError("M6_INPUT_RECEIPT_MISSING")
            row["input"]["actual_llm_kwargs"] = call["actual_llm_kwargs"]
            row["input"]["chain"] = _chain(row["input"], previous)
            row["input"]["long_term_probe"] = _long_term(
                spec,
                row["input"],
                previous,
                _writes(plugin, identity.event_id, identity.actor, identity.scope),
            )
        artifact.save(record)
        if complete is None:
            row["status"] = "PREPARED_NOT_SUBMITTED"
            artifact.save(record)
            raise PreparationFinished
        diagnostics.mark_provider()
        record["provider_calls"] += 1
        call["submission_status"] = "HANDED_TO_PROVIDER"
        artifact.save(record)
        try:
            response = await complete(kwargs)
            if (
                not isinstance(response, LLMResponse)
                or response.role != "assistant"
                or response.tools_call_name
                or not isinstance(response.completion_text, str)
                or not response.completion_text.strip()
            ):
                raise ValueError("M6_INVALID_ASSISTANT_TEXT")
            call["raw_reply"] = response.completion_text
            call["submission_status"] = "RESPONSE_RETURNED"
            record["responses_received"] += 1
            if record["execution_kind"] == "real_provider":
                call["usage"] = _json_value(response.usage)
                call["usage_status"] = (
                    "PROVIDER_REPORTED" if response.usage is not None else "NOT_MEASURED"
                )
            if kind == "reply":
                row["raw_reply"] = response.completion_text
            else:
                try:
                    Extraction.model_validate_json(response.completion_text)
                    call["extraction_schema"] = "VALID"
                except ValueError:
                    call["extraction_schema"] = "INVALID_RULE_FALLBACK_MAY_COMMIT"
                    row["failure"] = call["failure"] = "EXTRACTION_SCHEMA_INVALID"
            artifact.save(record)
            return response
        except asyncio.CancelledError:
            row["failure"] = call["failure"] = "CANCELLED_OUTCOME_NOT_ASSUMED"
            artifact.save(record)
            raise
        except Exception:
            row["failure"] = call["failure"] = "PROVIDER_FAILED_OR_OUTCOME_UNKNOWN"
            artifact.save(record)
            raise

    plugin.context.llm_generate = generate
    try:
        try:
            replies = [
                part.text
                async for result in plugin.chat(event, spec.statement)
                for part in result.chain
                if isinstance(part, Plain)
            ]
            row["final_reply"] = "\n".join(replies)
        except PreparationFinished:
            if complete is not None:
                raise
            row["status"] = "PREPARED_NOT_SUBMITTED"
        row["event_status"], row["committed_reads"] = _event_result(plugin, identity.event_id)
        row["post_state"] = _writes(plugin, identity.event_id, identity.actor, identity.scope)
        row["state_after"] = await _state(plugin, identity)
        row["persona_after"] = _json_value(
            await plugin.service.persona.project(identity.actor, identity.scope)
        )
        if complete is not None:
            expected = 1 + int(not ambiguous_statement(spec.statement))
            row["delivery_proof_valid"] = (
                captured_context is not None
                and await plugin.service.memory.delivery_valid(
                    identity.actor,
                    identity.scope,
                    identity.event_id,
                    spec.statement,
                    row["final_reply"],
                    captured_context.delivery_receipt,
                )
            )
            if (
                row["failure"] is None
                and row["event_status"] == "generated"
                and row["raw_reply"] is not None
                and row["final_reply"]
                and len(row["calls"]) == expected
                and all(c["submission_status"] == "RESPONSE_RETURNED" for c in row["calls"])
                and row["delivery_proof_valid"]
            ):
                row["status"] = "COMPLETED"
            else:
                row["status"] = "STOPPED_UNVERIFIED_TURN"
                row["failure"] = row["failure"] or "PLUGIN_DID_NOT_COMMIT_EXPECTED_TURN"
    except asyncio.CancelledError:
        row["status"] = "INTERRUPTED_NO_AUTOMATIC_RESUME"
        row["failure"] = row["failure"] or "CANCELLED_OUTCOME_NOT_ASSUMED"
        row["event_status"], row["committed_reads"] = _event_result(plugin, identity.event_id)
        row["post_state"] = _writes(plugin, identity.event_id, identity.actor, identity.scope)
        raise
    except Exception:
        row["status"] = "STOPPED_UNVERIFIED_TURN"
        row["failure"] = row["failure"] or "TURN_FAILED_OR_EVIDENCE_UNAVAILABLE"
        raise
    finally:
        plugin.service.memory.capture_reads = original_capture
        plugin._make_chat_diagnostics = original_diagnostic_factory
        row["diagnostics"] = diagnostics.snapshot()
        row["dispatch_started"] = row["diagnostics"]["dispatch_started"]
        row["provider_request_count"] = row["diagnostics"]["provider_request_count"]
        if row.get("failure") is not None:
            row["primary_failure"] = {
                "stage": row["diagnostics"]["failure_stage"] or "commit",
                "reason": row["diagnostics"]["primary_failure"] or row["failure"],
                "exception_type": row["diagnostics"]["exception_type"],
            }
        artifact.save(record)


async def evaluate(
    *,
    output_dir,
    provider_id=PROVIDER,
    plan_name="minimum",
    complete=None,
    execution_kind="not_run",
    persistence_profile="production-strict-v1",
):
    if persistence_profile not in PERSISTENCE_PROFILES:
        raise ValueError("M6_PERSISTENCE_LEVEL_NOT_ALLOWED")
    if execution_kind not in KINDS or provider_id != PROVIDER:
        raise ValueError("M6_EXECUTION_BINDING_INVALID")
    if (execution_kind == "not_run") != (complete is None):
        raise ValueError("M6_CALLBACK_KIND_MISMATCH")
    if execution_kind == "real_provider":
        from experiments.daily_provider_eval.backend import NativeBackend

        from .config import campaign_sha256

        bound = getattr(complete, "__self__", None)
        if (
            not isinstance(bound, NativeBackend)
            or not bound._opened_for_calls
            or bound._fingerprint("evaluation") != campaign_sha256(plan_name)
        ):
            raise ValueError("M6_REAL_BACKEND_REQUIRED")
    chosen = sequences(plan_name)
    output_dir = Path(output_dir)
    output_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    plugin_class = _plugin_class()
    records, stop = [], False
    for scenario in chosen:
        record = {
            "id": scenario.identifier,
            "title": scenario.title,
            "execution_kind": execution_kind,
            "synthetic_only": True,
            "persistence_profile": persistence_profile,
            "persistence": None,
            "initialization": _initialization(),
            "initialization_attempts": [],
            "status": "NOT_EXECUTED_AFTER_CAMPAIGN_STOP" if stop else "PREPARING",
            "provider_id": provider_id,
            "provider_calls": 0,
            "responses_received": 0,
            "real_model_calls": 0 if execution_kind != "real_provider" else None,
            "review": _review(),
            "known_limits": list(scenario.known_limits),
            "restarts": [],
            "turns": [
                {
                    "ordinal": n,
                    "question": t.statement,
                    "purpose": t.purpose,
                    "expected_behavior": list(t.expected_behavior),
                    "failure_criteria": list(t.failure_criteria),
                    "status": "NOT_EXECUTED_AWAITING_PRIOR_REAL_REPLY",
                    "response_origin": execution_kind,
                    "event_id": None,
                    "input": None,
                    "calls": [],
                    "raw_reply": None,
                    "final_reply": None,
                    "event_status": None,
                    "post_state": None,
                    "failure": None,
                    "review": _review(),
                }
                for n, t in enumerate(scenario.turns, 1)
            ],
        }
        artifact = _CaseFile(output_dir / ("sequence-" + scenario.identifier + ".json"))
        records.append(record)
        artifact.save(record)
        if stop:
            continue
        data_path = output_dir / "state" / scenario.identifier
        data_path.parent.mkdir(mode=0o700, exist_ok=True)
        data_path.mkdir(mode=0o700, parents=True)
        record["dataset_path"] = str((data_path / "nianqing.sqlite3").relative_to(output_dir))
        plugin = plugin_class(_context(), _settings(provider_id, data_path))
        policy_store = None
        try:
            policy_store = await _initialize_plugin(
                plugin, data_path / "nianqing.sqlite3", record, artifact, persistence_profile
            )
            record["settings"] = {
                "context_turns": plugin.settings.context_turns,
                "automatic_extraction": plugin.settings.automatic_extraction,
                "llm_social_analysis": plugin.settings.llm_social_analysis,
                "autonomy_enabled": plugin.settings.autonomy_enabled,
                "fusion_rank_compact_enabled": False,
            }
            for index, spec in enumerate(scenario.turns):
                if complete is not None and scenario.restart_before_turn == index + 1:
                    old_run = plugin.service.run_id
                    await plugin.terminate()
                    plugin = plugin_class(_context(), _settings(provider_id, data_path))
                    policy_store = await _initialize_plugin(
                        plugin,
                        data_path / "nianqing.sqlite3",
                        record,
                        artifact,
                        persistence_profile,
                        policy_store,
                    )
                    record["restarts"].append(
                        {
                            "before_turn": index + 1,
                            "previous_run": old_run,
                            "new_run": plugin.service.run_id,
                            "same_dataset": True,
                            "initialization": copy.deepcopy(record["initialization"]),
                            "persistence": copy.deepcopy(record["persistence"]),
                        }
                    )
                row = record["turns"][index]
                await _turn(
                    plugin, scenario, spec, row, record["turns"][:index], artifact, record, complete
                )
                if complete is None:
                    if (
                        row["status"] == "PREPARED_NOT_SUBMITTED"
                        and row["input"] is not None
                        and len(row["calls"]) == 1
                        and row["calls"][0]["purpose"] == "reply"
                        and row["calls"][0]["submission_status"] == "NOT_SUBMITTED"
                    ):
                        record["status"] = "PREPARED_ONLY"
                    else:
                        record["status"], stop = "INCOMPLETE_STOPPED", True
                        row["status"] = "STOPPED_UNVERIFIED_TURN"
                        row["failure"] = row["failure"] or "FIRST_MODEL_INPUT_NOT_PREPARED"
                    break
                if row["status"] != "COMPLETED":
                    record["status"], stop = "INCOMPLETE_STOPPED", True
                    break
            else:
                record["status"] = "COMPLETED"
        except asyncio.CancelledError:
            record["status"] = "INTERRUPTED_NO_AUTOMATIC_RESUME"
            artifact.save(record)
            raise
        except Exception:
            record["status"], stop = "INCOMPLETE_STOPPED", True
            record["failure"] = (
                record["initialization"]["reason"]
                if record["initialization"]["status"] == "FAILED"
                else "SEQUENCE_FAILED_OR_EVIDENCE_UNAVAILABLE"
            )
        finally:
            record["persistence"] = (
                _persistence_report(plugin, policy_store) or record["persistence"]
            )
            try:
                await plugin.terminate()
            except Exception:
                record["termination_failure"] = "PLUGIN_TERMINATION_INCOMPLETE"
                record["status"], stop = "INCOMPLETE_STOPPED", True
            artifact.save(record)
    primary = None
    for record in records:
        for turn in record["turns"]:
            if turn.get("failure"):
                primary = {
                    "sequence_id": record["id"],
                    "turn": turn["ordinal"],
                    **turn.get("primary_failure", {"stage": "commit", "reason": turn["failure"]}),
                }
                break
        if primary:
            break
        if record.get("failure"):
            primary = {
                "sequence_id": record["id"],
                "stage": record["initialization"]["stage"],
                "reason": record["failure"],
            }
            break
    return {
        "status": "INCOMPLETE_WITH_FAILURE"
        if stop
        else "PREPARED_ONLY"
        if complete is None
        else "COMPLETED",
        "execution_kind": execution_kind,
        "persistence_profile": persistence_profile,
        "persistence_contract": persistence_contract(persistence_profile),
        "persistence_reports": [{"id": r["id"], "report": r["persistence"]} for r in records],
        "initialization": [
            {"id": r["id"], **r["initialization"], "attempts": r["initialization_attempts"]}
            for r in records
        ],
        "primary_failure": primary,
        "sequence_count": len(records),
        "provider_calls": sum(r["provider_calls"] for r in records),
        "responses_received": sum(r["responses_received"] for r in records),
        "completed_turns": sum(t["status"] == "COMPLETED" for r in records for t in r["turns"]),
        "real_model_calls": 0 if execution_kind != "real_provider" else None,
        "review": _review(),
        "records": records,
    }
