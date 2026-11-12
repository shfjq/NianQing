"""P6.3-B2 ephemeral TTS artifacts through the existing QQ queue and adapter."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from pydantic import BaseModel, ConfigDict, Field

from .audio import AudioPolicy, AudioRejected, extract_audio
from .qq import QQInbound
from .qq_port import dispatch_qq
from .tools import ToolBinding, ToolResult


class VoiceSendInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class VoiceSendService:
    def __init__(self, settings, tools, tts, qq, activity):
        self.settings, self.tools, self.tts, self.qq, self.activity = (
            settings,
            tools,
            tts,
            qq,
            activity,
        )

    def _policy(self, conn, route, result, proactive, *, reserved=False):
        if getattr(self, "preference_check", None) is not None and not self.preference_check(
            conn, route["actor"]
        ):
            return False
        if not self.settings.tts.send_enabled or not self.activity._run_guard(conn, result.run_id):
            return False
        # The source must be a real generated artifact, never an arbitrary file with
        # a copied voice label. Existing ledgers already carry this provenance.
        call_id = hashlib.sha256(
            json.dumps([result.event_id, result.provider_id, "tts"]).encode()
        ).hexdigest()
        source = conn.execute(
            "SELECT finished_at FROM tool_calls WHERE id=? AND actor=? AND scope=? AND name='speech.synthesize' AND status='returned' AND run_id=?",
            (call_id, route["actor"], route["scope"], result.run_id),
        ).fetchone()
        if source is None or not source[0]:
            return False
        age = (self.activity.now() - datetime.fromisoformat(source[0])).total_seconds()
        if not 0 <= age < self.settings.tts.send_ttl_seconds:
            return False
        verified = False
        for row in conn.execute(
            "SELECT outcome FROM audit WHERE category='tts' AND event_id=? ORDER BY rowid DESC",
            (route["event_id"],),
        ):
            metadata = json.loads(row[0])
            if (
                metadata.get("status") == "generated"
                and metadata.get("sha256") == result.audio.sha256
                and metadata.get("provider_id") == result.provider_id
                and metadata.get("voice_id") == result.voice_id
            ):
                verified = True
                break
        if not verified:
            return False
        if not conn.execute(
            "SELECT 1 FROM qq_contacts WHERE platform_id=? AND self_id=? AND user_id=? AND group_id=? AND actor=? AND scope=?",
            (
                route["platform_id"],
                route["self_id"],
                route["user_id"],
                route.get("group_id") or "",
                route["actor"],
                route["scope"],
            ),
        ).fetchone():
            return False
        if (
            not proactive
            and not conn.execute(
                "SELECT 1 FROM qq_inbound WHERE event_id=? AND kind='message'", (route["event_id"],)
            ).fetchone()
        ):
            return False
        kind = "group_message" if route.get("group_id") else "private_message"
        return self.qq._authorize(
            conn, route, kind, {"explicit_request": not proactive}, [], reserved=reserved
        ).allowed

    async def send(self, backend, result, *, route, proactive=False):
        async def denied(reason):
            await self.qq.ledger.audit("voice", reason, getattr(result, "event_id", None))
            return ToolResult(status="denied", reason=reason)

        try:
            route = QQInbound.model_validate(route).model_dump()
            actor, scope = json.loads(route["actor"]), json.loads(route["scope"])
            if (
                type(proactive) is not bool
                or actor != ["aiocqhttp", route["self_id"], route["user_id"]]
                or len(scope) != 3
                or scope[:2] != [route["platform_id"], route["self_id"]]
                or (result.actor, result.scope, result.event_id)
                != (route["actor"], route["scope"], route["event_id"])
                or result.status != "generated"
                or result.audio is None
                or route["user_id"] == route["self_id"]
            ):
                return await denied("voice_context_mismatch")
        except (ValueError, TypeError, AttributeError):
            return await denied("voice_context_mismatch")
        adapter = self.qq.adapters.get((route["platform_id"], route["self_id"]))
        if adapter is None or (adapter.platform_id, adapter.self_id) != (
            route["platform_id"],
            route["self_id"],
        ):
            return await denied("voice_platform_unavailable")
        identifier = hashlib.sha256((route["event_id"] + ":voice-send").encode()).hexdigest()

        async def execute(values):
            audio = await self.tts.prepare_handoff(
                backend,
                result,
                actor=route["actor"],
                scope=route["scope"],
                event_id=route["event_id"],
            )
            if audio is None:
                return await denied("voice_artifact_withdrawn")
            try:
                policy = self.settings.tts
                fresh = await extract_audio(
                    [
                        SimpleNamespace(
                            type="Record", file="base64://" + base64.b64encode(audio.data).decode()
                        )
                    ],
                    [],
                    AudioPolicy(
                        enabled=True, max_bytes=policy.max_bytes, max_seconds=policy.max_seconds
                    ),
                )
                if fresh.sha256 != values["sha256"]:
                    raise AudioRejected("audio_digest_changed")
            except AudioRejected:
                return ToolResult(status="failed", reason="voice_invalid_audio")
            # No text, bytes, original path or URL enters the durable queue.
            operation_id = await self.qq.ledger.enqueue(
                {
                    **route,
                    "kind": "voice_message",
                    "evidence": [],
                    "dedup_key": "voice:" + identifier,
                    "expires_at": self.activity.now() + timedelta(seconds=policy.send_ttl_seconds),
                    "payload": {
                        "audio_sha256": fresh.sha256,
                        "voice_id": result.voice_id,
                        "provider_id": result.provider_id,
                        "privacy_revision": result.revision,
                        "explicit_request": not proactive,
                    },
                }
            )

            def guard(conn, reserved=False):
                if (
                    self.qq.adapters.get((route["platform_id"], route["self_id"])) is not adapter
                    or not self._policy(conn, route, result, proactive, reserved=reserved)
                    or self.tools._denial(
                        conn,
                        binding,
                        route["actor"],
                        route["scope"],
                        route["event_id"],
                        result.run_id,
                    )
                ):
                    return False
                current = conn.execute(
                    "SELECT status FROM qq_operations WHERE id=?", (operation_id,)
                ).fetchone()
                if current is None or current[0] != ("running" if reserved else "pending"):
                    return False
                cutoff = (
                    self.activity.now() - timedelta(seconds=self.settings.tts.send_interval_seconds)
                ).isoformat()
                return not conn.execute(
                    "SELECT 1 FROM qq_operations WHERE id<>? AND platform_id=? AND self_id=? AND scope=? AND kind='voice_message' AND started_at>=? LIMIT 1",
                    (operation_id, route["platform_id"], route["self_id"], route["scope"], cutoff),
                ).fetchone()

            try:
                claimed = await self.qq.ledger.claim(operation_id, guard=guard)
                if claimed is None:
                    await self.tools._db(
                        lambda conn: (
                            conn.execute(
                                "UPDATE qq_operations SET status='denied',finished_at=?,result=? WHERE id=? AND status='pending'",
                                (
                                    self.activity.now().isoformat(),
                                    '{"status":"denied","error":"permission_or_frequency"}',
                                    operation_id,
                                ),
                            ).rowcount
                        )
                    )
                    return await denied("voice_permission_or_frequency")

                async def before_dispatch():
                    if (
                        await self.tts.prepare_handoff(
                            backend,
                            result,
                            actor=route["actor"],
                            scope=route["scope"],
                            event_id=route["event_id"],
                        )
                        is None
                    ):
                        return False
                    return await self.tools._db(lambda conn: guard(conn, reserved=True))

                # Only this freshly verified private WAV goes to AstrBot Record.
                # SDK resolves it to base64 before the shared OneBot write returns.
                with tempfile.TemporaryDirectory(prefix="nianqing-voice-") as directory:
                    os.chmod(directory, 0o700)
                    path = Path(directory) / "reply.wav"
                    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    with os.fdopen(descriptor, "wb") as stream:
                        stream.write(fresh.data)
                    if not await before_dispatch():
                        await self.qq.ledger.finish(
                            operation_id,
                            {"status": "cancelled", "error": "voice_withdrawn_before_dispatch"},
                        )
                        return ToolResult(status="denied", reason="voice_withdrawn_before_dispatch")
                    group = route.get("group_id")
                    receipt = await dispatch_qq(
                        adapter,
                        route,
                        "group_message" if group else "private_message",
                        group or route["user_id"],
                        {"record_path": str(path)},
                        operation_id,
                        before_dispatch,
                    )
            except asyncio.CancelledError:
                current = await self.qq.ledger.operation(operation_id)
                status = "unknown" if current and current["status"] == "running" else "cancelled"
                await self.qq.ledger.finish(
                    operation_id, {"status": status, "error": "voice_cancelled_no_replay"}
                )
                raise
            except Exception:
                await self.qq.ledger.finish(
                    operation_id, {"status": "unknown", "error": "voice_transport_unconfirmed"}
                )
                return ToolResult(status="unknown", reason="voice_transport_unconfirmed")
            finished = await self.qq.ledger.finish(operation_id, receipt)
            if not finished:
                return ToolResult(status="unknown", reason="voice_receipt_not_committed")
            if receipt.status in {"sent", "accepted"}:
                return ToolResult(
                    status="returned",
                    reason="api_receipt_delivery_unconfirmed",
                    text=receipt.external_id or "",
                )
            status = {"cancelled": "denied", "failed": "failed", "unsupported": "unsupported"}.get(
                receipt.status, "unknown"
            )
            return ToolResult(status=status, reason=receipt.error or "voice_delivery_unconfirmed")

        binding = ToolBinding(
            "speech.send",
            VoiceSendInput,
            execute,
            side_effects=True,
            actor=route["actor"],
            scope=route["scope"],
            event_id=route["event_id"],
            revision=result.revision,
            available=lambda: self.settings.tts.send_enabled and self.settings.tts.enabled,
        )
        outcome = await self.tools.invoke(
            call_id=identifier,
            event_id=route["event_id"],
            actor=route["actor"],
            scope=route["scope"],
            name=binding.name,
            arguments={"sha256": result.audio.sha256},
            binding=binding,
        )
        await self.qq.ledger.audit("voice", outcome.reason or outcome.status, route["event_id"])
        return outcome
