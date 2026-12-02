"""Isolated daily-chat preparation through the real plugin and AstrBot SDK.

No provider client, credential discovery, model download or default model call.
The CLI must choose a temporary ASTRBOT_ROOT before the first AstrBot import.
"""

from __future__ import annotations

import asyncio
import copy
import importlib
import json
import os
import sys
import tempfile
from dataclasses import asdict, is_dataclass
from pathlib import Path
from types import ModuleType, SimpleNamespace

from .cases import Case, SeedStep, cases, corpus_sha256

FIXTURE_REPLY = "合成案例准备阶段的固定回复；不是模型评测结果。"
EXECUTION_KINDS = {"not_run", "test_double", "real_provider"}


class PreparationFinished(asyncio.CancelledError):
    """Stop before submission, without fabricating an assistant response."""


class _CaseFile:
    def __init__(self, path: Path):
        self.path = path
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(descriptor)

    def save(self, value):
        descriptor, name = tempfile.mkstemp(prefix=".daily-case-", dir=self.path.parent)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
        finally:
            if os.path.exists(name):
                os.unlink(name)


def _json_value(value):
    if value is None or type(value) in (str, int, float, bool):
        return value
    if is_dataclass(value):
        return _json_value(asdict(value))
    if hasattr(value, "model_dump"):
        return _json_value(value.model_dump(mode="json"))
    if isinstance(value, dict):
        return {key: _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    raise TypeError("Unsupported artifact value")


def _plugin_class():
    # Lazy import is essential: the CLI sets ASTRBOT_ROOT and silences native
    # host logging before SDK initialization can create any global resources.
    if not os.environ.get("ASTRBOT_ROOT"):
        raise ValueError("A temporary ASTRBOT_ROOT must be set before evaluation")
    name = "_nianqing_daily_provider_eval_host"
    if name not in sys.modules:
        package = ModuleType(name)
        package.__path__ = [str(Path(__file__).resolve().parents[2])]
        sys.modules[name] = package
    return importlib.import_module(name + ".main").NianQingPlugin


def _context():
    from astrbot.core import astrbot_config
    from astrbot.core.star.context import Context

    class ProviderManager:
        async def get_provider_by_id(self, provider_id):
            raise RuntimeError("Only the explicitly supplied completion callback may submit")

    return Context(
        event_queue=asyncio.Queue(),
        config=astrbot_config,
        db=None,
        provider_manager=ProviderManager(),
        platform_manager=SimpleNamespace(platform_insts=[], get_insts=lambda: []),
        conversation_manager=None,
        message_history_manager=None,
        persona_manager=None,
        astrbot_config_mgr=None,
        knowledge_base_manager=None,
        cron_manager=None,
    )


def _event(case: Case, text: str, identifier: str, *, other=False, private=False):
    from astrbot.core.message.components import Plain
    from astrbot.core.platform import AstrBotMessage, AstrMessageEvent, MessageMember, MessageType
    from astrbot.core.platform.platform_metadata import PlatformMetadata

    sender = "synthetic-owner-" + case.identifier + ("-other" if other else "")
    group = (
        "synthetic-room-" + case.identifier
        if not private
        and case.category in {"identity", "same_name_identity", "cross_scope_privacy"}
        else ""
    )
    message = AstrBotMessage()
    message.type = MessageType.GROUP_MESSAGE if group else MessageType.FRIEND_MESSAGE
    message.self_id = "synthetic-bot"
    message.sender = MessageMember(user_id=sender, nickname="林禾" if group else "合成人物")
    message.group_id = group
    message.session_id = group or sender
    message.message_id = identifier
    message.message_str = text
    message.message = [Plain(text)]
    event = AstrMessageEvent(
        text,
        message,
        PlatformMetadata(
            name="nianqing_synthetic_eval",
            description="isolated synthetic evaluation; no platform delivery",
            id="daily-eval-" + case.identifier,
        ),
        group or sender,
    )
    event.is_at_or_wake_command = True
    return event


def _select_memory(rows, step: SeedStep):
    selected = [
        row
        for row in rows
        if (not step.quote or row["evidence"] == step.quote)
        and (
            not step.key
            or (step.key.endswith("*") and row["key"].startswith(step.key[:-1]))
            or row["key"] == step.key
        )
    ]
    if len(selected) != 1:
        raise ValueError("Synthetic seed target is unavailable or ambiguous")
    return selected[0]


async def _seed(plugin, case, identity):
    service, records, fixture_calls = plugin.service, [], 0
    other_memories = {}
    private_memories = {}

    async def fixture_generate(context):
        nonlocal fixture_calls
        fixture_calls += 1
        return FIXTURE_REPLY

    for index, step in enumerate(case.seeds, 1):
        source = identity
        if step.operation == "say_other":
            source = plugin._ingress.reply_context(
                _event(case, step.statement, f"seed-other-{index}", other=True)
            )
            if source is None or source.actor == identity.actor or source.scope != identity.scope:
                raise ValueError("Same-name control must have a distinct actor in the same scene")
        elif step.operation == "say_private":
            source = plugin._ingress.reply_context(
                _event(case, step.statement, f"seed-private-{index}", private=True)
            )
            if source is None or source.actor != identity.actor or source.scope == identity.scope:
                raise ValueError("Private control must retain the actor and change the scene")
        owner, scope = source.actor, source.scope
        target = None
        if step.operation in {"say", "say_other", "say_private"}:
            prompt = step.statement
        else:
            target = _select_memory(await service.memory.list(owner, scope), step)
            command = {"correct": "纠正", "revoke": "撤销来源", "delete": "删除"}[step.operation]
            prompt = f"记忆 {command} {target['id']}" + (
                " " + step.statement if step.operation == "correct" else ""
            )
        event_id = json.dumps([scope, f"seed-{case.identifier}-{index}"])
        before = fixture_calls
        reply = await service.respond(
            event_id=event_id,
            actor=owner,
            scope=scope,
            prompt=prompt,
            generate_contextual=fixture_generate,
        )
        with plugin.store._connect() as conn:
            status = conn.execute("SELECT status FROM events WHERE id=?", (event_id,)).fetchone()
        if status is None or status[0] != "generated":
            raise ValueError("Synthetic seed was not committed")
        current = await service.memory.list(owner, scope)
        if step.operation in {"say", "say_other", "say_private"}:
            seeded = _select_memory(current, SeedStep("say", key=step.key, quote=step.statement))
            if step.operation == "say_other":
                other_memories[seeded["id"]] = owner
            elif step.operation == "say_private":
                private_memories[seeded["id"]] = scope
        elif step.operation == "correct":
            if not any(
                row["id"] == target["id"] and row["evidence"] == step.statement for row in current
            ):
                raise ValueError("Synthetic correction was not applied")
        elif any(row["id"] == target["id"] for row in current):
            raise ValueError("Synthetic removal was not applied")
        records.append(
            {
                "operation": step.operation,
                "prompt": prompt,
                "actor": owner,
                "scope": scope,
                "source_event": event_id,
                "response_kind": "fixed_seed_fixture" if fixture_calls > before else "management",
                "fixture_reply": reply if fixture_calls > before else None,
                "event_status": status[0],
            }
        )
    return {
        "kind": "synthetic_fixture_not_model_result",
        "dummy_generations": fixture_calls,
        "steps": records,
        "other_memory_ids": sorted(other_memories),
        "other_actors": sorted(set(other_memories.values())),
        "private_memory_ids": sorted(private_memories),
        "private_scopes": sorted(set(private_memories.values())),
    }


def _record(case, execution_kind, provider_id):
    return {
        "id": case.identifier,
        "category": case.category,
        "question": case.question,
        "synthetic_only": True,
        "execution_kind": execution_kind,
        "provider_id": provider_id,
        "status": "PREPARING",
        "failure": None,
        "input": {"submission_status": "NOT_PREPARED"},
        "raw_reply": None,
        "raw_response": None,
        "final_reply": None,
        "seed_fixture": None,
        "provider_calls": 0,
        "real_model_calls": None if execution_kind == "real_provider" else 0,
        "call_count_semantics": "provider_calls counts completion callback invocations, not outbound requests or valid model responses",
        "review": {
            "facts": "NOT_REVIEWED",
            "naturalness": "NOT_REVIEWED",
            "notes": case.review_notes,
        },
    }


def _read_snapshot(plugin, context):
    receipt = context.read_receipt
    if receipt is None:
        raise ValueError("Actual submitted-input receipt was not frozen")
    versions, events = {}, {}
    with plugin.store._connect() as conn:
        for memory_id, revision_id, source_event, _, _ in receipt.memories:
            version = conn.execute(
                "SELECT * FROM memory_revisions WHERE id=?", (revision_id,)
            ).fetchone()
            source = conn.execute("SELECT * FROM events WHERE id=?", (source_event,)).fetchone()
            if version is None or source is None or version["memory_id"] != memory_id:
                raise ValueError("Frozen source identity is unavailable")
            versions[revision_id] = dict(version)
            events[source_event] = dict(source)
    return {
        "memory_prompt": context.memory_prompt,
        "retrieval": copy.deepcopy(context.retrieval),
        "history": copy.deepcopy(context.history),
        "memories": copy.deepcopy(context.memories),
        "epoch": context.epoch,
        "read_receipt": _json_value(receipt),
        "versions": [versions[key] for key in sorted(versions)],
        "source_events": [events[key] for key in sorted(events)],
    }


async def _evaluate_case(
    plugin_class, case, root, provider_id, complete, execution_kind, artifact, record
):
    from astrbot.core.message.components import Plain
    from astrbot.core.provider.entities import LLMResponse

    context = _context()
    plugin = plugin_class(
        context,
        {
            "provider_id": provider_id,
            "data_path": str(root / case.identifier),
            "context_turns": 0,
            "affect_enabled": False,
            "autonomy_enabled": False,
            "automatic_extraction": True,
            "llm_social_analysis": False,
            "llm_activity_planning": False,
            "qq": {"enabled": False},
            "tts": {"enabled": False, "chat_enabled": False, "send_enabled": False},
            "vision": {"enabled": False, "auto_emotes": False},
            "speech": {"enabled": False},
        },
    )
    event = _event(case, case.question, "query-" + case.identifier)
    identity = plugin._ingress.reply_context(event)
    if identity is None:
        raise ValueError("Synthetic host event was rejected")
    captured = []
    try:
        await plugin.initialize()
        record["seed_fixture"] = await _seed(plugin, case, identity)
        plugin.settings.automatic_extraction = False
        record["settings"] = {
            "context_turns": 0,
            "memory_fusion_enabled": plugin.settings.memory_fusion_enabled,
            "automatic_extraction": False,
            "affect_enabled": False,
            "autonomy_enabled": False,
            "qq_enabled": plugin.settings.qq.enabled,
            "tts_enabled": plugin.settings.tts.enabled,
        }
        record["identity"] = {
            "actor": identity.actor,
            "scope": identity.scope,
            "event_id": identity.event_id,
            "run_id": plugin.service.run_id,
        }
        original_capture = plugin.service.memory.capture_reads

        async def capture_reads(owner, scope, dialogue, **kwargs):
            await original_capture(owner, scope, dialogue, **kwargs)
            captured.append(dialogue)
            record["input"].update(_read_snapshot(plugin, dialogue))
            artifact.save(record)

        plugin.service.memory.capture_reads = capture_reads

        async def generate(**kwargs):
            if record["provider_calls"] or record["input"].get("actual_llm_kwargs") is not None:
                raise RuntimeError("An additional provider call is forbidden")
            if not captured:
                raise ValueError("Provider input has no actual read receipt")
            record["input"]["actual_llm_kwargs"] = _json_value(kwargs)
            record["input"]["submission_status"] = "PREPARED_NOT_SUBMITTED"
            if complete is None:
                record["status"] = "PREPARED_NOT_SUBMITTED"
                artifact.save(record)
                raise PreparationFinished
            record["status"] = "IN_FLIGHT"
            artifact.save(record)
            record["provider_calls"] = 1
            record["input"]["submission_status"] = "HANDED_TO_PROVIDER"
            artifact.save(record)
            try:
                response = await complete(dict(kwargs))
                if not isinstance(response, LLMResponse):
                    record["failure"] = "INVALID_PROVIDER_RESPONSE"
                    raise ValueError("Completion callback must return a real LLMResponse")
                record["raw_reply"] = (
                    response.completion_text if response.role == "assistant" else None
                )
                record["raw_response"] = {
                    "role": response.role,
                    "has_tool_calls": bool(response.tools_call_name),
                    "usage": _json_value(response.usage)
                    if execution_kind == "real_provider"
                    else None,
                    "usage_status": "PROVIDER_REPORTED"
                    if execution_kind == "real_provider" and response.usage is not None
                    else "NOT_MEASURED",
                }
                if response.role != "assistant" or response.tools_call_name:
                    record["failure"] = "INVALID_PROVIDER_RESPONSE"
                record["status"] = "PROVIDER_RETURNED"
                artifact.save(record)
                return response
            except asyncio.CancelledError:
                record["failure"] = "PROVIDER_INTERRUPTED"
                artifact.save(record)
                raise
            except Exception:
                record["failure"] = record["failure"] or "PROVIDER_ERROR"
                artifact.save(record)
                raise

        context.llm_generate = generate
        try:
            final = [
                component.text
                async for result in plugin.chat(event, case.question)
                for component in result.chain
                if isinstance(component, Plain)
            ]
        except PreparationFinished:
            if complete is not None:
                raise
            record["status"] = "PREPARED_NOT_SUBMITTED"
        else:
            record["final_reply"] = "\n".join(final) if final else None
            with plugin.store._connect() as conn:
                row = conn.execute(
                    "SELECT status FROM events WHERE id=?", (identity.event_id,)
                ).fetchone()
            record["event_status"] = row[0] if row else None
            if record["event_status"] == "generated" and record["final_reply"] is not None:
                record["status"] = "COMPLETED"
            else:
                record["status"] = (
                    "INTERRUPTED" if record["event_status"] == "interrupted" else "FAILED"
                )
                record["failure"] = record["failure"] or (
                    "CONTEXT_OR_DELIVERY_REJECTED"
                    if record["event_status"] == "interrupted" or not final
                    else "RESPONSE_NOT_COMMITTED"
                )
        with plugin.store._connect() as conn:
            row = conn.execute(
                "SELECT status FROM events WHERE id=?", (identity.event_id,)
            ).fetchone()
            record["event_status"] = row[0] if row else None
            record["persisted_reads"] = {
                table: [
                    dict(row)
                    for row in conn.execute(
                        f"SELECT * FROM {table} WHERE event_id=?", (identity.event_id,)
                    )
                ]
                for table in (
                    "dialogue_read_receipts",
                    "dialogue_memory_reads",
                    "dialogue_history_reads",
                )
            }
        artifact.save(record)
    finally:
        await plugin.terminate()


async def evaluate(
    output_dir: Path, provider_id: str, complete=None, execution_kind="not_run", max_cases=12
) -> dict:
    """Prepare or submit at most twelve isolated cases; never retry a model call.

    ``complete`` receives the actual unmodified kwargs constructed by main.py.
    It must return AstrBot's LLMResponse. A test double is always counted apart
    from a real provider. Native reasoning, raw HTTP responses and secrets are
    deliberately absent from these synthetic artifacts.
    """
    if execution_kind not in EXECUTION_KINDS or (complete is None) != (execution_kind == "not_run"):
        raise ValueError("Completion callback and explicit execution kind disagree")
    if complete is not None and not callable(complete):
        raise TypeError("Completion callback must be callable")
    if type(max_cases) is not int or not 1 <= max_cases <= 12:
        raise ValueError("max_cases must be an integer between one and twelve")
    if not isinstance(provider_id, str) or not provider_id.strip() or len(provider_id) > 200:
        raise ValueError("An explicit provider identifier is required")
    output_dir = Path(output_dir)
    output_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(output_dir, 0o700)
    selected = cases()[:max_cases]
    if any((output_dir / f"case-{case.identifier}.json").exists() for case in selected):
        raise FileExistsError("Case artifacts already exist; choose a fresh output directory")
    plugin_class = _plugin_class()
    records, halted = [], False
    with tempfile.TemporaryDirectory(prefix="nianqing-daily-cases-") as temporary:
        for case in selected:
            artifact = _CaseFile(output_dir / f"case-{case.identifier}.json")
            record = _record(case, execution_kind, provider_id)
            artifact.save(record)
            if halted:
                record["status"], record["failure"] = (
                    "NOT_RUN_AFTER_FAILURE",
                    "PREVIOUS_CASE_FAILED",
                )
            else:
                try:
                    await _evaluate_case(
                        plugin_class,
                        case,
                        Path(temporary),
                        provider_id,
                        complete,
                        execution_kind,
                        artifact,
                        record,
                    )
                except asyncio.CancelledError:
                    record["status"] = "INTERRUPTED"
                    record["failure"] = record["failure"] or "RUN_INTERRUPTED"
                    artifact.save(record)
                    raise
                except Exception:
                    record["status"] = "FAILED"
                    record["failure"] = record["failure"] or "PREPARATION_OR_HOST_FAILED"
                if complete is not None and record["failure"] is not None:
                    halted = True
            artifact.save(record)
            records.append(record)
    return {
        "synthetic_only": True,
        "corpus_sha256": corpus_sha256(),
        "execution_kind": execution_kind,
        "real_model_status": "ATTEMPTED_UNVERIFIED"
        if execution_kind == "real_provider" and any(row["provider_calls"] for row in records)
        else "NOT_RUN",
        "provider_calls": sum(row["provider_calls"] for row in records),
        "real_model_calls": None if execution_kind == "real_provider" else 0,
        "call_count_semantics": "provider_calls counts completion callback invocations; actual wire requests and received model responses require backend measurement",
        "facts": "NOT_REVIEWED",
        "naturalness": "NOT_REVIEWED",
        "actual_cost": None,
        "scope": "actual plugin chat, real AstrBot Context and synthetic event; command routing and platform delivery untested",
        "records": records,
    }
