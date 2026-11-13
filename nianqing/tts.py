"""Fixed authorized voice generation; artifacts are never QQ delivery receipts."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from types import SimpleNamespace
from typing import Literal, Protocol
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

from .audio import AudioPolicy, AudioRejected, SafeAudio, extract_audio
from .media_provenance import source_access
from .tools import ToolBinding, ToolResult
from .vision import AstrBotVisualBackend


class TTSInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    text_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    text_length: int = Field(ge=1, le=3000)
    voice_id: str = Field(min_length=1, max_length=200)
    source_kind: Literal["text", "chat_reply"]


class TTSResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)
    status: Literal["generated", "denied", "failed", "unknown", "unsupported"]
    reason: str = ""
    audio: SafeAudio | None = Field(default=None, repr=False)
    provider_id: str = ""
    voice_id: str = ""
    actor: str = ""
    scope: str = ""
    event_id: str = ""
    revision: int = 0
    run_id: str = ""
    local: bool = True
    source_kind: Literal["text", "chat_reply"] = "text"
    privacy_sources: tuple[Literal["speech", "vision"], ...] = ()
    privacy_memory_ids: tuple[str, ...] = Field(default=(), max_length=128)
    delivery_status: Literal["not_attempted"] = "not_attempted"


class TTSBackend(Protocol):
    async def local_allowed(self, provider_id: str, allowed_hosts: list[str]) -> bool: ...
    async def voice_matches(self, provider_id: str, voice_id: str) -> bool: ...
    async def synthesize(self, provider_id: str, text: str, voice_id: str) -> str | bytes: ...


class AstrBotTTSBackend:
    """Verified official OpenAI-compatible TTS; no new API client or model load.

    Its endpoint can be a controlled local service or an authorized cloud service.
    Other SDK adapters need a verified voice/transport binding before opting in.
    """

    def __init__(self, context):
        self.context = context

    async def _provider(self, provider_id):
        from astrbot.core.provider.provider import TTSProvider

        provider = await self.context.provider_manager.get_provider_by_id(provider_id)
        if (
            not isinstance(provider, TTSProvider)
            or provider.provider_config.get("type") != "openai_tts_api"
        ):
            return None
        return provider

    async def voice_matches(self, provider_id, voice_id):
        provider = await self._provider(provider_id)
        return bool(
            provider is not None
            and voice_id
            and provider.provider_config.get("openai-tts-voice", "alloy") == voice_id
            and getattr(provider, "voice", None) == voice_id
        )

    async def local_allowed(self, provider_id, allowed_hosts):
        provider = await self._provider(provider_id)
        if provider is None or not await AstrBotVisualBackend(self.context).local_allowed(
            provider_id, allowed_hosts
        ):
            return False
        try:
            configured = urlsplit(provider.provider_config.get("api_base", ""))
            actual = urlsplit(str(provider.client.base_url))
            # Check the initialized transport too: editing config does not rebind a
            # shared SDK client. No secondary URL download in this verified adapter.
            return (
                (configured.scheme, configured.netloc, configured.path.rstrip("/"))
                == (actual.scheme, actual.netloc, actual.path.rstrip("/"))
                and not actual.query
                and not actual.fragment
            )
        except (AttributeError, TypeError, ValueError):
            return False

    async def synthesize(self, provider_id, text, voice_id):
        provider = await self._provider(provider_id)
        if provider is None:
            raise NotImplementedError("tts_provider_unsupported")
        if not await self.voice_matches(provider_id, voice_id):
            raise ValueError("tts_voice_mismatch")
        # AstrBot's API has no per-call voice argument; never mutate shared state.
        return await provider.get_audio(text)


class TTSService:
    def __init__(self, settings, store, tools):
        self.settings, self.store, self.tools = settings, store, tools

    def route_allowed(self, provider_id, local, voice_id, source_kind="text"):
        policy = self.settings.tts
        return bool(
            policy.enabled
            and (source_kind != "chat_reply" or policy.chat_enabled)
            and policy.voice_authorized
            and voice_id
            and voice_id == policy.voice_id
            and (
                (
                    local
                    and policy.mode in {"Local", "Auto"}
                    and provider_id == policy.local_provider_id
                )
                or (
                    not local
                    and policy.cloud_authorized
                    and provider_id == policy.cloud_provider_id
                    and (
                        policy.mode == "Cloud"
                        or (policy.mode == "Auto" and policy.allow_cloud_fallback)
                    )
                )
            )
        )

    def _binding(
        self,
        provider_id,
        local,
        voice_id,
        actor,
        scope,
        event_id,
        revision,
        execute,
        source_kind="text",
    ):
        return ToolBinding(
            "speech.synthesize",
            TTSInput,
            execute,
            available=lambda: self.route_allowed(provider_id, local, voice_id, source_kind),
            side_effects=not local,
            actor=actor,
            scope=scope,
            event_id=event_id,
            revision=revision,
        )

    def handoff_allowed(self, conn, result):
        """Current synchronous policy/source check for the final media write guard."""
        if not self.route_allowed(
            result.provider_id, result.local, result.voice_id, result.source_kind
        ):
            return False
        for source in result.privacy_sources:
            policy = getattr(self.settings, source)
            tool_name = "speech.transcribe" if source == "speech" else "vision.analyze"
            if not policy.enabled or tool_name not in self.settings.tools.allowed_names:
                return False
            if not result.local and not (
                policy.cloud_authorized
                and (
                    policy.mode == "Cloud"
                    or (policy.mode == "Auto" and policy.allow_cloud_fallback)
                )
            ):
                return False
        binding = self._binding(
            result.provider_id,
            result.local,
            result.voice_id,
            result.actor,
            result.scope,
            result.event_id,
            result.revision,
            None,
            result.source_kind,
        )
        return self.tools._denial(
            conn, binding, result.actor, result.scope, result.event_id, result.run_id
        ) is None and all(
            source_access(
                conn,
                source_id,
                result.actor,
                result.scope,
                cloud=not result.local,
                settings=self.settings,
            )
            for source_id in result.privacy_memory_ids
        )

    async def check_route(self, backend, result):
        if not self.route_allowed(
            result.provider_id, result.local, result.voice_id, result.source_kind
        ):
            return False
        if result.status == "generated" and not await self.artifact_matches(result):
            return False
        if not await backend.voice_matches(result.provider_id, result.voice_id):
            return False
        if result.local and not await backend.local_allowed(
            result.provider_id, self.settings.tts.local_hosts
        ):
            return False
        return await self.tools._db(lambda conn: self.handoff_allowed(conn, result))

    @staticmethod
    def _metadata(result, source_kind=None):
        # No text, audio, URL, local path, API key or raw provider error in this ledger.
        source_kind = result.source_kind if source_kind is None else source_kind
        metadata = {
            "status": result.status,
            "reason": result.reason,
            "provider_id": result.provider_id,
            "voice_id": result.voice_id,
            "source_kind": source_kind if source_kind in {"text", "chat_reply"} else "invalid",
            "delivery_status": "not_attempted",
            "privacy_sources": list(result.privacy_sources),
            "privacy_memory_ids": list(result.privacy_memory_ids),
            "actor": result.actor,
            "scope": result.scope,
            "event_id": result.event_id,
            "revision": result.revision,
            "run_id": result.run_id,
            "local": result.local,
        }
        if result.audio is not None:
            metadata.update(
                sha256=result.audio.sha256,
                format=result.audio.format,
                duration_seconds=result.audio.duration_seconds,
            )
        return metadata

    async def artifact_matches(self, result):
        """Bind immutable in-memory output metadata to its actual generation audit."""
        if (
            result.audio is None
            or result.status != "generated"
            or hashlib.sha256(result.audio.data).hexdigest() != result.audio.sha256
        ):
            return False
        expected = self._metadata(result)

        def matches(conn):
            for row in conn.execute(
                "SELECT outcome FROM audit WHERE category='tts' AND event_id=? ORDER BY id DESC",
                (result.event_id,),
            ):
                try:
                    if json.loads(row[0]) == expected:
                        return True
                except (ValueError, TypeError):
                    continue
            return False

        return await self.tools._db(matches)

    async def _audit(self, result, source_kind):
        metadata = self._metadata(result, source_kind)
        await self.tools._db(
            lambda conn: (
                conn.execute(
                    "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,'tts',?,?)",
                    (
                        self.tools.activity.now().isoformat(),
                        result.event_id,
                        json.dumps(metadata, ensure_ascii=False),
                    ),
                ).rowcount
            )
        )

    async def synthesize(
        self,
        backend: TTSBackend,
        text,
        *,
        actor,
        scope,
        event_id,
        revision,
        source_kind="text",
        privacy_sources=(),
        privacy_memory_ids=(),
    ):
        policy = self.settings.tts
        common = {
            "actor": actor,
            "scope": scope,
            "event_id": event_id,
            "revision": revision,
            "run_id": self.tools.activity.run_id or "",
            "voice_id": policy.voice_id,
            "source_kind": source_kind if source_kind in {"text", "chat_reply"} else "text",
            "privacy_sources": tuple(privacy_sources),
            "privacy_memory_ids": tuple(privacy_memory_ids),
        }

        async def finish(status, reason, **values):
            result = TTSResult(status=status, reason=reason, **{**common, **values})
            await self._audit(result, source_kind)
            return result

        if (
            source_kind not in {"text", "chat_reply"}
            or not isinstance(text, str)
            or not text.strip()
            or len(text) > policy.max_text_chars
            or any(ord(c) < 32 and c not in "\n\t\r" for c in text)
        ):
            return await finish("denied", "tts_invalid_text")
        candidates = []
        if policy.mode in {"Local", "Auto"} and policy.local_provider_id:
            candidates.append((policy.local_provider_id, True))
        if (
            policy.cloud_provider_id
            and policy.cloud_authorized
            and (policy.mode == "Cloud" or (policy.mode == "Auto" and policy.allow_cloud_fallback))
        ):
            candidates.append((policy.cloud_provider_id, False))
        failure = "tts_not_authorized_or_unavailable"
        last_status = "denied"
        for provider_id, local in candidates:
            request = TTSResult(status="denied", **common, provider_id=provider_id, local=local)
            try:
                async with asyncio.timeout(self.settings.tools.timeout_seconds):
                    allowed = await self.check_route(backend, request)
            except asyncio.CancelledError:
                raise
            except Exception:
                allowed = False
            if not allowed:
                await self._audit(
                    request.model_copy(update={"reason": "tts_route_or_voice_denied"}), source_kind
                )
                continue
            artifact = None

            async def execute(values, selected=request):
                nonlocal artifact
                if not await self.check_route(backend, selected):
                    return ToolResult(status="denied", reason="tts_permission_withdrawn")
                try:
                    output = await backend.synthesize(selected.provider_id, text, selected.voice_id)
                    if isinstance(output, bytes):
                        if len(output) > self.settings.tts.max_bytes:
                            raise AudioRejected("audio_too_large")
                        output = "base64://" + base64.b64encode(output).decode("ascii")
                    elif not isinstance(output, str) or urlsplit(output).scheme not in {"", "file"}:
                        # Native get_audio returns a local file, never an untrusted
                        # provider URL to fetch through another network client.
                        raise AudioRejected("audio_source_denied")
                    roots = list(self.settings.tts.allowed_roots)
                    if isinstance(backend, AstrBotTTSBackend):
                        from astrbot.core.utils.astrbot_path import get_astrbot_temp_path

                        roots.insert(0, get_astrbot_temp_path())
                    current = self.settings.tts
                    artifact = await extract_audio(
                        [SimpleNamespace(type="Record", file=output)],
                        roots,
                        AudioPolicy(
                            enabled=True,
                            max_bytes=current.max_bytes,
                            max_seconds=current.max_seconds,
                        ),
                    )
                    artifact = artifact.model_copy(
                        update={"source": "tts:sha256:" + artifact.sha256}
                    )
                except (asyncio.CancelledError, TimeoutError):
                    raise
                except NotImplementedError:
                    return ToolResult(status="unsupported", reason="tts_provider_unsupported")
                except AudioRejected:
                    return ToolResult(status="failed", reason="tts_invalid_audio")
                except Exception:
                    return ToolResult(status="failed", reason="tts_provider_failed")
                if not await self.check_route(backend, selected):
                    artifact = None
                    return ToolResult(status="denied", reason="tts_permission_withdrawn")
                return ToolResult(status="returned")

            binding = self._binding(
                provider_id,
                local,
                request.voice_id,
                actor,
                scope,
                event_id,
                revision,
                execute,
                source_kind,
            )
            try:
                result = await self.tools.invoke(
                    call_id=hashlib.sha256(
                        json.dumps([event_id, provider_id, "tts"]).encode()
                    ).hexdigest(),
                    actor=actor,
                    scope=scope,
                    event_id=event_id,
                    name=binding.name,
                    arguments={
                        "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
                        "text_length": len(text),
                        "voice_id": request.voice_id,
                        "source_kind": source_kind,
                    },
                    binding=binding,
                )
            except asyncio.CancelledError:
                await self._audit(
                    request.model_copy(
                        update={"status": "unknown", "reason": "cancelled_no_replay"}
                    ),
                    source_kind,
                )
                raise
            if result.status == "returned" and artifact is not None:
                return await finish(
                    "generated",
                    "audio_generated_delivery_not_attempted",
                    provider_id=provider_id,
                    local=local,
                    audio=artifact,
                )
            failure, last_status = result.reason, result.status
            await self._audit(
                request.model_copy(update={"status": result.status, "reason": result.reason}),
                source_kind,
            )
            if result.status in {"denied", "unknown"}:
                break  # A timeout may have incurred a charge; never duplicate it in fallback.
        return await finish(last_status, failure)

    async def prepare_handoff(self, backend, result, *, actor, scope, event_id):
        """Validate an in-memory artifact for a future sender; does not send/store audio."""
        if (
            result.status != "generated"
            or result.audio is None
            or (result.actor, result.scope, result.event_id) != (actor, scope, event_id)
        ):
            return None
        try:
            async with asyncio.timeout(self.settings.tools.timeout_seconds):
                if not await self.check_route(backend, result):
                    return None
        except asyncio.CancelledError:
            raise
        except Exception:
            return None
        return result.audio
