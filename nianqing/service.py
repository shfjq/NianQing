"""P2 scoped dialogue, validated extraction and explicit memory administration."""

import asyncio
import hashlib
import json
import re
from collections.abc import Awaitable, Callable

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .activity import ActivityEngine
from .appraisal import Appraisal, ambiguous, rule_appraise, validate_proposal
from .chat_diagnostics import TurnDiagnostics
from .config import Settings
from .emote_send import EmoteSendService
from .memory import (
    DialogueContext,
    Extraction,
    MemoryContextChanged,
    MemoryDraft,
    MemoryStore,
    ambiguous_statement,
    rule_extract,
)
from .memory_changes import controlled_drafts
from .persona import PersonaService
from .privacy_journal import JournalError
from .qq import QQSocialService
from .social import SocialService
from .speech import SpeechService, SpeechUnavailable
from .storage import Storage, utc_now
from .tools import ToolService
from .tts import TTSService
from .vision import VisionService, VisualUnavailable
from .voice_choice import VoiceChoiceService
from .voice_send import VoiceSendService


class Reply(BaseModel):
    model_config = ConfigDict(strict=True)
    text: str = Field(min_length=1, max_length=20000)

    @field_validator("text")
    @classmethod
    def nonblank(cls, text: str) -> str:
        if not text.strip():
            raise ValueError("Model returned blank text")
        return text.strip()


class ChatService:
    def __init__(self, settings: Settings, store: Storage):
        self.settings = settings
        self.store = store
        self.run_id: str | None = None
        self._lock = asyncio.Lock()
        self._closing = False
        self.memory = MemoryStore(store, settings)
        self.persona = PersonaService(store)
        self.social = SocialService(store)
        self.activity = ActivityEngine(settings, store, self.memory, self.persona, self.social)
        self.goals = self.activity.goals
        self.tools = ToolService(settings, store, self.activity)
        self.vision = VisionService(settings, store, self.tools)
        self.speech = SpeechService(settings, store, self.tools)
        self.tts = TTSService(settings, store, self.tools)
        self.qq = QQSocialService(
            settings, store, self.memory, self.persona, self.social, self.activity
        )
        self.emote_sender = EmoteSendService(settings, self.tools, self.qq, self.activity)
        self.voice_sender = VoiceSendService(settings, self.tools, self.tts, self.qq, self.activity)
        self.voice_choice = VoiceChoiceService(settings, store, self.memory, self.qq, self.activity)
        self.qq.voice_choice = self.voice_choice
        self.voice_sender.preference_check = self.voice_choice.allowed_in

    async def start(self) -> None:
        if self.run_id is not None:
            raise RuntimeError("Service is already started")
        self.run_id = await self.store.initialize(self.settings.model_dump())
        await self.persona.ensure(self.settings)
        await self.activity.start(self.run_id)
        await self.qq.start()
        await self.tools.start()
        self._closing = False

    async def respond(
        self,
        *,
        event_id: str,
        scope: str,
        actor: str,
        prompt: str,
        generate: Callable[[], Awaitable[str]] | None = None,
        generate_contextual: Callable[[DialogueContext], Awaitable[str]] | None = None,
        extract: Callable[[str], Awaitable[str]] | None = None,
        analyze: Callable[[str], Awaitable[str]] | None = None,
        is_admin: bool = False,
        inspect_visual: Callable[[DialogueContext], Awaitable[dict]] | None = None,
        send_emote: Callable[[str], Awaitable[object]] | None = None,
        transcribe_input: Callable[[], Awaitable[dict]] | None = None,
        synthesize_reply: Callable[[str, int], Awaitable[object]] | None = None,
        diagnostics: TurnDiagnostics | None = None,
    ) -> str | None:
        diagnostics = diagnostics if diagnostics is not None else TurnDiagnostics()
        diagnostics.stage("retrieval")
        async with self._lock:
            if self.run_id is None or self._closing:
                return "念晴正在关闭，请稍后再试。"
            if not self.settings.enabled:
                return "念晴已停用，可在 AstrBot 插件配置中启用。"
            if not prompt.strip():
                return "请使用 /念晴 想说的话，或 /念晴 记忆 查看、/念晴 人格 查看。"
            if len(prompt) > self.settings.max_input_chars:
                return f"消息过长，请控制在 {self.settings.max_input_chars} 字以内。"
            if not event_id or not scope or not actor:
                return "无法确认消息来源，本次未调用模型。"
            if not await self.store.claim(event_id, scope, actor, self.run_id):
                return None
            try:
                speech = await transcribe_input() if transcribe_input is not None else None
                input_prompt = prompt
                if speech is not None:
                    input_prompt = prompt + "\n[自动语音转写，可能有误]\n" + speech["text"]
                    if len(input_prompt) > self.settings.max_input_chars:
                        raise SpeechUnavailable("speech_combined_input_too_long")
                    managed = None
                elif prompt.strip().startswith("表情 发送 "):
                    result = (
                        await send_emote(prompt.strip().split(maxsplit=2)[2])
                        if send_emote
                        else None
                    )
                    managed = (
                        "已提交表情给AstrBot发送接口；QQ实际投递未确认。"
                        if result is not None and result.status == "returned"
                        else "表情未提交，或投递结果未确认；未自动重试。"
                    )
                else:
                    managed = await self._management(actor, scope, event_id, prompt, is_admin)
                if managed is not None:
                    await self.store.finish(event_id, "generated", "management_result_generated")
                    return managed
                context = await self.memory.prepare(
                    actor,
                    scope,
                    input_prompt,
                    self.settings.recall_limit,
                    self.settings.context_turns,
                    self.settings.context_max_chars,
                    include_speech=True,
                    request_event=event_id,
                    run_id=self.run_id,
                )
                context.input_prompt = input_prompt
                diagnostics.stage("prompt")
                if speech is not None:
                    if context.epoch != speech["revision"]:
                        raise SpeechUnavailable("speech_source_revision_changed")
                    context.speech_prompt = self.speech.prompt(speech)
                auxiliary = await self.memory.auxiliary_snapshot(actor, scope)
                static_only = auxiliary is not None and auxiliary.get("mode") == "static_only"
                context.persona_prompt = await self.persona.render(
                    owner=None if static_only else actor, scope=None if static_only else scope
                )
                context.activity_prompt = (
                    "" if static_only else await self.activity.render(actor, scope)
                )
                appraisal = Appraisal()
                analysis_outcome = "rules"
                if self.settings.affect_enabled:
                    appraisal = rule_appraise(prompt)
                    if (
                        self.settings.llm_social_analysis
                        and analyze is not None
                        and appraisal.kind == "neutral"
                        and not ambiguous(prompt)
                        and re.search(
                            r"感谢|帮助|理解|尊重|分歧|冲突|误解|道歉|信任|辱骂|原则|欺骗", prompt
                        )
                    ):
                        try:
                            async with asyncio.timeout(
                                min(10, self.settings.model_timeout_seconds)
                            ):
                                appraisal = validate_proposal(
                                    await analyze(
                                        json.dumps({"statement": prompt}, ensure_ascii=False)
                                    ),
                                    prompt,
                                    appraisal,
                                )
                            analysis_outcome = "validated_or_conservative_fallback"
                        except asyncio.CancelledError:
                            raise
                        except Exception:
                            analysis_outcome = "analysis_failed_rules_preserved"
                    if not static_only:
                        context.social_prompt = await self.social.preview(
                            actor, scope, appraisal, event_id
                        )
                await self.memory.bind_auxiliary(actor, scope, context, auxiliary)
                visual = await inspect_visual(context) if inspect_visual is not None else None
                if visual is not None:
                    context.visual_prompt = self.vision.prompt(visual)
                if not await self.memory.context_valid(actor, scope, context):
                    raise MemoryContextChanged
                await self.memory.capture_reads(
                    actor, scope, context, contextual=generate_contextual is not None
                )
                async with asyncio.timeout(self.settings.model_timeout_seconds):
                    if generate_contextual is not None:
                        # The host adapter marks dispatch only after constructing
                        # its actual arguments. Entering this callback is not wire proof.
                        reply = Reply(text=await generate_contextual(context)).text
                    elif generate is not None:
                        diagnostics.mark_dispatch()
                        reply = Reply(text=await generate()).text
                    else:
                        raise ValueError("No model adapter")
                # Do not upload stale known_memories to extraction, nor commit
                # a reply whose evidence was withdrawn during generation.
                diagnostics.stage("commit")
                if not await self.memory.context_valid(actor, scope, context):
                    raise MemoryContextChanged
                drafts = []
                if self.settings.automatic_extraction:
                    drafts = rule_extract(prompt)
                    by_slot = {(d.kind, d.key): d for d in drafts}
                    for values in controlled_drafts(prompt):
                        draft = MemoryDraft.model_validate(values)
                        by_slot[(draft.kind, draft.key)] = draft
                    drafts = list(by_slot.values())
                    if extract is not None and not ambiguous_statement(prompt):
                        try:
                            payload = json.dumps(
                                {"statement": prompt, "known_memories": context.memories},
                                ensure_ascii=False,
                            )
                            async with asyncio.timeout(
                                min(10, self.settings.model_timeout_seconds)
                            ):
                                raw = await extract(payload)
                                if len(raw) > 20000:
                                    raise ValueError("Extraction response too large")
                                extracted = Extraction.model_validate_json(raw)
                            # Store verbatim quoted evidence, never model-invented paraphrases.
                            # Conservative ambiguity filtering also applies to model proposals.
                            if not ambiguous_statement(prompt):
                                proposed = [
                                    MemoryDraft.model_validate(
                                        {**d.model_dump(), "content": d.evidence}
                                    )
                                    for d in extracted.memories
                                    if d.evidence in prompt and not d.key.startswith("social:")
                                ]
                                by_slot = {(d.kind, d.key): d for d in drafts}
                                seen_evidence = {d.evidence for d in drafts}
                                for draft in proposed:
                                    if not any(
                                        draft.evidence in seen or seen in draft.evidence
                                        for seen in seen_evidence
                                    ):
                                        by_slot[(draft.kind, draft.key)] = draft
                                        seen_evidence.add(draft.evidence)
                                drafts = list(by_slot.values())
                        except asyncio.CancelledError:
                            raise
                        except Exception:
                            # Bad extraction must not discard a valid reply or existing memories.
                            pass
                source_key = "social:" + hashlib.sha256(event_id.encode()).hexdigest()
                diagnostics.stage("commit")
                if self.settings.affect_enabled and appraisal.kind not in {"neutral", "unanswered"}:
                    # One canonical quote supports the social interpretation; no copied facts.
                    drafts = [
                        d
                        for d in drafts
                        if not (
                            d.evidence in appraisal.evidence or appraisal.evidence in d.evidence
                        )
                    ]
                    drafts.append(
                        MemoryDraft(
                            kind="recent_event",
                            key=source_key,
                            content=appraisal.evidence,
                            evidence=appraisal.evidence,
                            confidence=appraisal.confidence,
                        )
                    )

                committed_revision = context.epoch

                def commit_social(conn):
                    nonlocal committed_revision
                    # Corrections in this transaction may have advanced the revision.
                    # Bind TTS to this exact committed reply, never re-sign it later.
                    committed_revision = self.memory._epoch(conn, actor)
                    if speech is not None:
                        self.speech.persist(conn, speech)
                    if context.speech_sources:
                        self.speech.persist_history(
                            conn, actor, scope, event_id, context.speech_sources
                        )
                    if visual is not None:
                        self.vision.persist(conn, visual)
                    if not self.settings.affect_enabled:
                        return
                    source = conn.execute(
                        "SELECT id FROM memories WHERE owner=? AND scope=? AND key=?",
                        (actor, scope, source_key),
                    ).fetchone()
                    self.social.apply(
                        conn,
                        event_id,
                        actor,
                        scope,
                        appraisal,
                        memory_id=source[0] if source else None,
                    )
                    conn.execute(
                        "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
                        (utc_now(), "social_analysis", event_id, analysis_outcome),
                    )

                committed = await self.memory.commit_turn(
                    actor,
                    scope,
                    event_id,
                    input_prompt,
                    reply,
                    drafts,
                    context.epoch,
                    self.settings.context_turns,
                    self.settings.context_max_chars,
                    on_commit=commit_social,
                    context=context,
                )
                if not committed:
                    await self.store.finish(event_id, "interrupted", "privacy_revision_changed")
                    return "记忆权限或内容已变化，本次结果已撤回，请重新发送。"
                context.reply_committed = True
            except MemoryContextChanged as exc:
                diagnostics.record_failure(exc, reason="CONTEXT_CHANGED")
                await self.store.finish(
                    event_id,
                    "interrupted",
                    "privacy_revision_changed",
                    diagnostics=diagnostics.snapshot(),
                )
                return "记忆权限或内容已变化，本次结果已撤回，请重新发送。"
            except asyncio.CancelledError as exc:
                diagnostics.record_failure(exc, reason="CANCELLED")
                await self.store.finish(
                    event_id,
                    "interrupted",
                    "cancelled_no_replay",
                    diagnostics=diagnostics.snapshot(),
                )
                raise
            except VisualUnavailable as exc:
                diagnostics.record_failure(exc, reason="VISUAL_UNAVAILABLE")
                await self.store.finish(
                    event_id,
                    "failed",
                    "visual_unavailable_no_facts_saved",
                    diagnostics=diagnostics.snapshot(),
                )
                return "本次图片理解未完成或未获授权，未将图片推测保存为事实。"
            except SpeechUnavailable as exc:
                diagnostics.record_failure(exc, reason="SPEECH_UNAVAILABLE")
                await self.store.finish(
                    event_id,
                    "failed",
                    "speech_unavailable_no_facts_saved",
                    diagnostics=diagnostics.snapshot(),
                )
                return "本次语音处理未完成或未获授权，请检查格式、语音及回复模型配置，或改用文字。"
            except Exception as exc:
                # Provider errors can contain credentials or private text: never persist them.
                diagnostics.record_failure(exc)
                outcome = (
                    "timeout" if isinstance(exc, TimeoutError) else "invalid_or_failed_response"
                )
                await self.store.finish(
                    event_id, "failed", outcome, diagnostics=diagnostics.snapshot()
                )
                return "本次模型调用未完成，请稍后发送一条新消息重试。"
            await self.store.finish(event_id, "generated", "text_generated_delivery_unconfirmed")
            try:
                await self.activity.observe_chat(event_id, actor, scope, prompt)
            except Exception:
                # A failed event trigger must not discard a valid persisted chat reply.
                pass
            if synthesize_reply is not None:
                try:
                    await synthesize_reply(reply, committed_revision)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    # Audio generation is optional and cannot undo a committed text reply.
                    await self.tools._audit("tts_hook_failed_text_preserved")
            return reply

    async def _episode_management(self, actor, scope, event_id, prompt):
        """Explicit event IDs and authenticated messages, never model-selected links."""
        parts = prompt.strip().split(maxsplit=2)
        command = parts[1] if len(parts) > 1 else ""
        rest = parts[2] if len(parts) > 2 else ""

        def statement_time(body):
            body = body.strip()
            match = re.match(r"^\[([^\]]{1,80})\]\s*(.+)$", body, re.DOTALL)
            if body.startswith("[") and not match:
                raise ValueError("Invalid explicit event time")
            return (match[2], match[1]) if match else (body, None)

        try:
            if command in {"候选", "关联查看"} and rest and " " not in rest:
                if command == "候选":
                    report = await self.memory.episode_candidates(
                        actor, scope, rest, request_event=event_id, run_id=self.run_id
                    )
                    entries = report.get("items", [])
                else:
                    report = await self.memory.episode_link(
                        actor, scope, rest, request_event=event_id, run_id=self.run_id
                    )
                    entries = [report["item"]] if report["status"] == "available" else []
                if report["status"] != "available":
                    return "当前人物、场景或来源权限下没有可核验的事件关联。"
                lines = ["候选仅表示可能相关；确认关联不等于外部事实核实，也不自动推进事件结果。"]
                for entry in entries:
                    lines.append(
                        f"候选 {entry['candidate_id']} [{entry['status']}/{entry['reason']}]\n"
                        f"记忆 {entry['memory_id']}，事件 {entry['episode_id']}\n"
                        f"来源版本 {entry['source_revision_id']}，关联版本 {entry['revision_id']}"
                    )
                    if entry["status"] == "possible":
                        lines.append(
                            f"核对后可用：事件 关联确认 {entry['candidate_id']} "
                            f"我确认记忆 {entry['memory_id']} 属于事件 {entry['episode_id']}"
                        )
                if not entries:
                    lines.append("本次有限范围内没有找到可核验候选，未自动创建正式关联。")
                if report.get("truncated"):
                    lines.append("已达到本次候选预算，不代表已遍历全部记忆。")
                return "\n".join(lines)
            if command in {"关联确认", "不同事件", "撤销关联"}:
                identifier, statement = rest.split(maxsplit=1)
                report = await self.memory.decide_episode_link(
                    actor,
                    scope,
                    identifier,
                    {"关联确认": "confirm", "不同事件": "reject", "撤销关联": "withdraw"}[command],
                    statement,
                    request_event=event_id,
                    run_id=self.run_id,
                )
                return (
                    f"事件关联状态：{report['status']}；原因：{report.get('reason', 'recorded')}。"
                    "关联确认仅表示本人确认属于同一事件，不是外部独立验证；未重放情绪或关系。"
                )
            if command in {"查看", "进展查看"} and rest and " " not in rest:
                report = await self.memory.episode(
                    actor, scope, rest, request_event=event_id, run_id=self.run_id
                )
                if report["status"] != "available":
                    return "当前场景没有可查看的事件，或来源权限不可用。"
                progress = report["progress"]
                if command == "进展查看":
                    lines = [
                        f"事件 {report['episode_id']}：{report['topic']}",
                        f"可核验进展：{progress['current_state']}；依据：{progress['state_basis']}；"
                        f"结果：{progress['result_status']}。只读视图，本人陈述不等于外部核实。",
                    ]
                    for entry in progress["entries"]:
                        time = entry["event_time"]
                        lines.append(
                            f"{entry['id']} [{entry['role']}/{entry['evidence_status']}] "
                            f"{entry['state']}，{time['value'] or '发生时间未知'} [{time['precision']}]；"
                            f"来源 {entry['source_kind'] or '不可用'}，版本 {entry['revision_id'] or '不可用'}"
                            + ("；迟到记录" if entry["late"] else "")
                        )
                        if entry["corrects_revision_id"]:
                            lines.append(
                                f"更正版本：{entry['corrects_revision_id']}，旧版不作为当前依据。"
                            )
                    for conflict in progress["conflicts"]:
                        lines.append(
                            f"待解决冲突：{conflict['slot']} = {' / '.join(conflict['values'])}；未自动选取较晚消息。"
                        )
                    if progress["truncated"]:
                        lines.append("本次显示已达到上限或部分依据不可核验，不代表完整事件历史。")
                    return "\n".join(lines)
                lines = [
                    f"事件 {report['episode_id']}：{report['topic']}",
                    f"当前已知状态：{report['current_state']}；以下为本人陈述，非外部独立验证。",
                    f"进展视图：{progress['current_state']} [{progress['state_basis']}]；结果 {progress['result_status']}。",
                ]
                for entry in sorted(
                    report["confirmed"] + report["uncertain"], key=lambda e: e["sequence"]
                ):
                    lines.append(
                        f"#{entry['sequence']} [{entry['certainty']}/{entry['state']}] "
                        f"{entry['when'] or '发生时间未知'}：{entry['statement']}\n"
                        f"阶段 {entry['step_id']}，证据版本 {entry['revision_id']}"
                    )
                if report["invalidated"]:
                    lines.append("部分阶段已删除或依据失效，未从旧版本恢复其内容。")
                if report["truncated"]:
                    lines.append("已达到本次查询上限；录入顺序不代表现实时间或因果关系。")
                for link in report["associations"]["items"]:
                    lines.append(
                        f"关联 {link['candidate_id']} [{link['status']}/{link['reason']}]："
                        f"记忆 {link['memory_id']}，来源版本 {link['source_revision_id']}"
                    )
                if report["associations"]["truncated"]:
                    lines.append("关联清单已达到本次上限。")
                return "\n".join(lines)
            if command == "新建":
                topic, separator, body = rest.partition("|")
                if not separator:
                    raise ValueError("An event topic and statement are required")
                statement, when = statement_time(body)
                result = await self.memory.start_episode(
                    actor,
                    scope,
                    topic.strip(),
                    statement,
                    request_event=event_id,
                    run_id=self.run_id,
                    when=when,
                )
            elif command in {"进展", "结束", "结果"}:
                identifier, body = rest.split(maxsplit=1)
                statement, when = statement_time(body)
                result = await self.memory.append_episode(
                    actor,
                    scope,
                    identifier,
                    statement,
                    request_event=event_id,
                    run_id=self.run_id,
                    kind={"进展": "progress", "结束": "end", "结果": "result"}[command],
                    when=when,
                )
            elif command == "更正":
                identifier, step_id, body = rest.split(maxsplit=2)
                statement, when = statement_time(body)
                result = await self.memory.correct_episode_step(
                    actor,
                    scope,
                    identifier,
                    step_id,
                    statement,
                    request_event=event_id,
                    run_id=self.run_id,
                    when=when,
                )
            else:
                return (
                    "事件命令：新建 主题 | [完整ISO日期，可省略] 本人陈述；"
                    "进展/结束/结果 事件ID 本人陈述；更正 事件ID 阶段ID 本人陈述；查看/进展查看 事件ID；"
                    "候选 记忆ID；关联查看 候选ID；关联确认/不同事件/撤销关联 候选ID 明确本人陈述。"
                )
            if result["status"] == "denied":
                return "事件未写入：请核对当前人物、场景、事件ID及来源状态。"
            return (
                f"事件 ID：{result['episode_id']}\n阶段 ID：{result['step_id']}\n"
                f"证据版本：{result['revision_id']}\n记录状态：{result['status']}；未推断因果关系。"
            )
        except JournalError:
            return "隐私登记不可用，本次事件更正未完成。"
        except (ValueError, TypeError):
            return "事件操作未完成：请检查ID、原句和完整ISO日期或带时区时间；未知时间请省略。"

    async def _candidate_management(self, actor, scope, event_id, command, body):
        options = {}
        try:
            if command == "检索人物":
                options["person_id"] = actor
            elif command == "检索事件":
                identifier, _, body = body.partition(" ")
                options["episode_ids"] = (identifier,)
            elif command == "检索时间":
                fields = body.split(maxsplit=2)
                options["since"], options["until"] = fields[:2]
                body = fields[2] if len(fields) == 3 else ""
            elif command == "检索历史":
                options["include_history"] = True
            report = await self.memory.candidates(
                actor, scope, body, request_event=event_id, run_id=self.run_id, **options
            )
        except (ValueError, TypeError):
            return "候选检索未执行：请检查话题、准确事件ID或完整同精度日期/带时区时间；历史需显式请求。"
        if report["status"] != "available":
            return f"候选检索未交付：{report['status']}。权限、数据版本或预算不足时不返回部分事件结论。"
        lines = ["本地只读记忆候选；相关性不等于真实性，尚未接入自动回复筛选。"]
        for item in report["items"]:
            lines.append(
                f"{item['memory_id']} [{item['status']}/{item['role']}] "
                f"版本 {item['revision_id']}；召回来源 {'/'.join(item['relevance_sources'])}"
                + (f"\n{item['snippet']}" if item["snippet"] else "")
            )
        if not report["items"]:
            lines.append("当前授权范围和检索预算内没有匹配候选。")
        for event in report["events"]:
            progress = event["progress"]
            lines.append(
                f"事件 {event['episode_id']}：{progress['current_state']} [{progress['state_basis']}]，结果 {progress['result_status']}。"
            )
        if report["truncated"]:
            lines.append("本次结果有界或部分事件未展开，不代表检索了全部记忆。")
        return "\n".join(lines)

    async def _management(
        self, actor: str, scope: str, event_id: str, prompt: str, is_admin: bool = False
    ) -> str | None:
        if prompt.strip() == "事件" or prompt.strip().startswith("事件 "):
            return await self._episode_management(actor, scope, event_id, prompt)
        if prompt.strip().startswith("表情 查找 "):
            matches = await self.vision.search_emotes(
                prompt.strip().split(maxsplit=2)[2], actor=actor, scope=scope, event_id=event_id
            )
            return (
                "\n".join(f"{m['id']}：{'、'.join(m['tags'])}" for m in matches)
                or "当前没有已授权且匹配的表情资源，或检索权限/预算不可用。"
            )
        if prompt.strip() == "QQ 能力":
            return (
                "\n".join(
                    f"{a.platform_id}/{a.self_id}: {json.dumps(a.capabilities(), ensure_ascii=False)}"
                    for a in self.qq.adapters.values()
                )
                or "当前未连接可用 QQ 适配器。"
            )
        if prompt.strip() == "QQ 活动":
            rows = await self.qq.ledger.db(
                lambda conn: [
                    dict(r)
                    for r in conn.execute(
                        "SELECT id,kind,status FROM qq_operations WHERE actor=? AND scope=? ORDER BY created_at DESC LIMIT 20",
                        (actor, scope),
                    )
                ]
            )
            return (
                "\n".join(f"{r['id']} [{r['kind']}/{r['status']}]" for r in rows)
                or "当前场景暂无 QQ 操作。"
            )
        if prompt.strip().startswith("QQ 取消 "):
            cancelled = await self.qq.cancel(prompt.strip().split(maxsplit=2)[2], actor, scope)
            return "已取消后续执行。" if cancelled else "未找到有权取消的待执行操作。"
        if prompt.strip() == "目标 查看":
            goals = await self.goals.list(actor, scope, include_closed=True)
            return (
                "\n".join(f"{g.id} [{g.level}/{g.status}] {g.title}" for g in goals)
                or "当前场景没有目标。"
            )
        if prompt.strip() == "活动 查看":
            rows = await self.activity._db(
                lambda conn: [
                    dict(r)
                    for r in conn.execute(
                        "SELECT id,kind,status FROM activities WHERE owner=? AND scope=? ORDER BY planned_at DESC LIMIT 20",
                        (actor, scope),
                    )
                ]
            )
            return (
                "\n".join(f"{r['id']} [{r['kind']}/{r['status']}]" for r in rows)
                or "当前场景没有活动记录。"
            )
        if prompt.strip() in {"活动 唤醒", "活动 急停", "活动 恢复"}:
            if is_admin is not True:
                return "此操作需要 AstrBot 管理员权限。"
            if prompt.strip() == "活动 急停":
                await self.activity.halt()
                return "自主活动已急停，重启后仍保持停止。"
            if prompt.strip() == "活动 恢复":
                await self.activity.resume()
                return "已解除急停，仍遵守频率、权限和预算。"
            result = await self.activity.wake(trigger="manual")
            return f"自主唤醒结果：{result['status']}。"
        if prompt.startswith("活动 取消 "):
            cancelled = await self.activity.cancel(prompt.split(maxsplit=2)[2], actor, scope)
            return "已取消活动。" if cancelled else "没有当前场景可取消的活动。"
        if prompt.strip() in {"情绪 查看", "关系 查看", "关系 状态"}:
            return await self.social.render(actor, scope)
        if prompt.strip() == "关系 历史":
            history = await self.social.history(actor, scope)
            return (
                "\n".join(
                    f"{item.event_id} [{item.kind}] {item.occurred_at}" for item in history[-20:]
                )
                or "当前场景还没有可查看的关系事件。"
            )
        if prompt.strip() in {"人格 查看", "人格 状态"}:
            return await self.persona.render(owner=actor, scope=scope)
        if not (prompt.strip() == "记忆" or prompt.startswith("记忆 ")):
            return None
        parts = prompt.split(maxsplit=3)
        command = parts[1] if len(parts) > 1 else ""
        if command in {"检索", "检索人物", "检索事件", "检索时间", "检索历史"}:
            fields = prompt.split(maxsplit=2)
            return await self._candidate_management(
                actor, scope, event_id, command, fields[2] if len(fields) == 3 else ""
            )
        try:
            if command == "确认" and len(parts) == 4:
                result = await self.memory.confirm_claim(
                    actor, scope, parts[2], parts[3], request_event=event_id, run_id=self.run_id
                )
                if result["status"] in {"confirmed", "already_confirmed"}:
                    return "已记录本人的明确陈述及历史证据；这不是外部独立验证，也不授予操作权限。"
                return "证据不足或当前场景无权确认；继续保留待核实，未覆盖当前事实。"
            if command == "撤销证据" and len(parts) == 3:
                result = await self.memory.withdraw_evidence(
                    actor, scope, parts[2], request_event=event_id, run_id=self.run_id
                )
                if result.get("retained_memory_ids"):
                    return (
                        "已撤销证据；仍有独立有效本人陈述支持的认知已保留，历史和隐私限制继续生效。"
                    )
                return (
                    "已撤销证据，依赖该依据的当前认知已失效；受限历史保留，隐私删除请使用删除命令。"
                    if result["status"] in {"withdrawn", "already_withdrawn"}
                    else "未找到当前场景有权撤销的证据。"
                )
            if command == "依据" and len(parts) == 3:
                report = await self.memory.evidence(
                    actor, scope, parts[2], request_event=event_id, run_id=self.run_id
                )
                if report["status"] != "available":
                    return "当前场景没有可查询的证据，或来源权限不可用。"
                lines = [
                    "证据版本核对（元数据）；本人陈述不等于外部独立验证。",
                    f"当前版本：{report['current_revision_id']} [{report['epistemic']}]",
                    f"有效来源事件数：{report['independent_sources']}",
                ]
                lines.extend(
                    f"[{e['status']}/{e['role']}] {e['memory_id']} v{e['revision_no']} "
                    f"版本 {e['revision_id']}，当前支撑 {'是' if e['supports_current'] else '否'}，"
                    f"来源 {e['source_kind']}，事件 {e['source_event'][:200]}"
                    f"{'…' if len(e['source_event']) > 200 else ''}"
                    for e in report["sources"]
                )
                lines.extend(
                    f"派生 [{e['status']}] {e['memory_id']}，当前版本 {e['current_revision_id']}"
                    for e in report["derived"]
                )
                if report["truncated"]:
                    lines.append("已达到本次查询上限，结果不代表完整证据链。")
                return "\n".join(lines)
            if command == "历史" and len(parts) == 3:
                revisions = await self.memory.history(
                    actor,
                    scope,
                    parts[2],
                    request_event=event_id,
                    run_id=self.run_id,
                )
                return (
                    "历史记录仅供核对，不作为当前事实：\n"
                    + "\n".join(
                        f"v{r['revision_no']} [{r['status']}/{r['epistemic']}/{r['source_kind']}/{r['change_kind']}] {r['content']}"
                        for r in revisions
                    )
                    if revisions
                    else "当前场景没有可查看的历史版本，或来源权限不可用。"
                )
            if command in {"列表", "查看"}:
                memories = await self.memory.list(actor, scope)
                return (
                    "\n".join(
                        f"{row['id']} [{row['kind']}/{row['epistemic']}] {row['content']}"
                        for row in memories
                    )
                    or "当前场景没有可查看的记忆。"
                )
            if command == "删除" and len(parts) == 3:
                deleted = await self.memory.delete(actor, scope, parts[2])
                return (
                    "已删除记忆及已登记的派生内容和关联聊天。来源不明的旧历史继续禁止召回；离线备份不在本次清理范围内。"
                    if deleted
                    else "未找到当前场景有权操作的记忆。"
                )
            if command == "撤销来源" and len(parts) == 3:
                revoked = await self.memory.revoke_source(actor, scope, parts[2])
                return (
                    "已撤销来源并清理已登记的历史及派生内容；重新使用需要新的真实事件。来源不明的旧历史和离线备份仍需单独核验。"
                    if revoked
                    else "未找到当前场景有权操作的来源。"
                )
            if command == "纠正" and len(parts) == 4:
                corrected = await self.memory.correct(
                    actor, scope, parts[2], parts[3], event_id, parts[3]
                )
                return (
                    "已纠正记忆，清理旧摘要并阻止受影响历史进入上下文；允许保留的历史仍然保留。"
                    if corrected
                    else "未找到当前场景有权操作的记忆，或纠错信息仍需核实；当前事实未修改。"
                )
            if command in {"共享", "取消共享"} and len(parts) == 3:
                changed = await self.memory.share(
                    actor, scope, parts[2], revoke=command == "取消共享"
                )
                if not changed:
                    return "未找到当前场景有权操作的记忆。"
                return (
                    "已取消跨场景共享。"
                    if command == "取消共享"
                    else "已授权同一人物在其他场景使用此记忆。"
                )
            if command in {"总结", "合并"} and len(parts) >= 3:
                summary_id = await self.memory.summarize(actor, scope, prompt.split()[2:])
                return f"已生成带来源依赖的合并摘要：{summary_id}"
        except JournalError:
            return "隐私登记不可用或需要核验，本次操作未完成；请保留数据目录并检查登记状态。"
        except (ValueError, TypeError):
            return "操作未完成：请检查记忆 ID、权限和参数格式。"
        return "记忆命令：列表；依据 ID；历史 ID；确认 ID 本人明确陈述；撤销证据 ID；删除 ID；撤销来源 ID；纠正 ID 新内容；共享 ID；取消共享 ID；总结 ID1 ID2。"

    async def close(self) -> None:
        self._closing = True
        await self.activity.close()
        async with self._lock:
            if self.run_id is not None:
                await self.store.stop(self.run_id)
                self.run_id = None
