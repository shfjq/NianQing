"""Bounded emote delivery through the registered T1 communication port.

The shared QQ ledger records SDK submission, never claims verified QQ delivery.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import timedelta
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from . import queued_reads
from .emotes import EmoteCatalog
from .qq_port import dispatch_qq
from .tools import ToolBinding, ToolResult


class EmoteSendInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    query: str = Field(min_length=1, max_length=300)


class EmoteSendService:
    def __init__(self, settings, tools, qq, activity):
        self.settings, self.tools, self.qq, self.activity = settings, tools, qq, activity

    def _policy(self, conn, route, automatic, run_id):
        settings = self.settings
        try:
            actor, scope = json.loads(route["actor"]), json.loads(route["scope"])
            if (
                actor != ["aiocqhttp", route["self_id"], route["user_id"]]
                or scope[:2] != [route["platform_id"], route["self_id"]]
                or len(scope) != 3
            ):
                return False
        except (ValueError, KeyError, TypeError):
            return False
        if (
            not settings.vision.enabled
            or not settings.vision.emote_send_enabled
            or (automatic and not settings.vision.auto_emotes)
        ):
            return False
        if not self.activity._run_guard(conn, run_id):
            return False
        row = conn.execute(
            "SELECT actor,scope,status FROM events WHERE id=?", (route["event_id"],)
        ).fetchone()
        if (
            row is None
            or row["actor"] != route["actor"]
            or row["scope"] != route["scope"]
            or row["status"] not in {"processing", "generated"}
        ):
            return False
        if (
            automatic
            and not conn.execute(
                "SELECT 1 FROM audit WHERE event_id=? AND category='model' AND outcome='text_generated_delivery_unconfirmed'",
                (route["event_id"],),
            ).fetchone()
        ):
            return False
        kind = "group_message" if route.get("group_id") else "private_message"
        return self.qq._authorize(conn, route, kind, {"explicit_request": True}, []).allowed

    async def send(self, query, *, route, port, automatic=False):
        """Trusted host supplies the current route and a guarded communication port."""
        route = dict(route)
        run_id = self.activity.run_id
        name = "emote.send"
        epoch = await self.tools._db(
            lambda conn: (
                conn.execute(
                    "SELECT revision FROM memory_epochs WHERE owner=?", (route["actor"],)
                ).fetchone()
                or [0]
            )[0]
        )
        identifier = hashlib.sha256((route["event_id"] + ":emote-send").encode()).hexdigest()
        policy = self.settings.vision
        resource_config = (policy.emote_manifest, policy.emote_root)
        if not policy.emote_manifest or not policy.emote_root:
            await self.qq.ledger.audit("emote", "resource_not_configured", route["event_id"])
            return ToolResult(status="unsupported", reason="resource_not_configured")

        async def execute(values):
            snapshot = await self.activity.context(route["actor"], route["scope"], "emote_send")
            core = json.dumps(snapshot["persona"]["core"], ensure_ascii=False)
            if (
                "不用表情" in core
                or "不使用表情" in core
                or (
                    automatic
                    and (
                        snapshot["emotion"]["emotion"] == "anger"
                        or snapshot["relationship"]["trust"] < 45
                    )
                )
            ):
                await self.qq.ledger.audit("emote", "chosen_silence", route["event_id"])
                return ToolResult(status="denied", reason="chosen_silence")
            catalog = EmoteCatalog(Path(policy.emote_manifest), Path(policy.emote_root))
            selected = (
                None
                if automatic
                else await catalog.resolve(values["query"], route["actor"], route["scope"])
            )
            if selected is None:
                tone = {
                    "joy": "开心",
                    "warmth": "友好",
                    "sadness": "安慰",
                    "worry": "关心",
                    "calm": "平静",
                }.get(snapshot["emotion"]["emotion"], "")
                interests = snapshot["persona"]["evolving"].get("interests", [])[:3]
                hits = await catalog.search(
                    " ".join([values["query"], tone, *interests])[:500],
                    route["actor"],
                    route["scope"],
                )
                if hits:
                    selected = await catalog.resolve(
                        hits[0].id, route["actor"], route["scope"], expected_sha256=hits[0].sha256
                    )
            if selected is None:
                await self.qq.ledger.audit("emote", "no_authorized_match", route["event_id"])
                return ToolResult(status="denied", reason="no_authorized_match")
            payload = {
                "resource_id": selected.hit.id,
                "resource_sha256": selected.hit.sha256,
                "explicit_request": True,
                "privacy_revision": epoch,
            }
            operation_id = await self.qq.enqueue(
                route,
                "emote_message",
                payload=payload,
                dedup_key="emote:" + identifier,
                read_context=snapshot.recalled,
            )

            def guard(conn, reserved=False):
                if resource_config != (
                    self.settings.vision.emote_manifest,
                    self.settings.vision.emote_root,
                ):
                    return False
                if not self._policy(conn, route, automatic, run_id):
                    return False
                if self.tools._denial(
                    conn, binding, route["actor"], route["scope"], route["event_id"], run_id
                ):
                    return False
                current = conn.execute(
                    "SELECT status,payload FROM qq_operations WHERE id=?", (operation_id,)
                ).fetchone()
                if current is None or current[0] != ("running" if reserved else "pending"):
                    return False
                if not queued_reads.validate(
                    conn, route["actor"], route["scope"], current["payload"], self.settings
                ):
                    return False
                cutoff = (
                    self.activity.now() - timedelta(seconds=policy.emote_send_interval_seconds)
                ).isoformat()
                return not conn.execute(
                    "SELECT 1 FROM qq_operations WHERE id<>? AND platform_id=? AND self_id=? AND scope=? AND kind='emote_message' AND started_at>=? LIMIT 1",
                    (operation_id, route["platform_id"], route["self_id"], route["scope"], cutoff),
                ).fetchone()

            claimed = await self.qq.ledger.claim(operation_id, guard=guard)
            if claimed is None:
                # Never overwrite another caller's running/terminal operation.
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
                await self.qq.ledger.audit("emote", "permission_or_frequency", route["event_id"])
                return ToolResult(status="denied", reason="permission_or_frequency")
            try:
                # Search results are not capabilities. Re-read permission and bytes now.
                fresh = await catalog.resolve(
                    selected.hit.id,
                    route["actor"],
                    route["scope"],
                    expected_sha256=selected.hit.sha256,
                )
                if fresh is None or not await self.tools._db(
                    lambda conn: guard(conn, reserved=True)
                ):
                    await self.qq.ledger.finish(
                        operation_id,
                        {"status": "cancelled", "error": "resource_or_permission_withdrawn"},
                    )
                    return ToolResult(status="denied", reason="resource_or_permission_withdrawn")

                async def before_dispatch():
                    # Also run after native component conversion. Permission,
                    # the manifest and original file can change during any await.
                    live = await catalog.resolve(
                        selected.hit.id,
                        route["actor"],
                        route["scope"],
                        expected_sha256=selected.hit.sha256,
                    )
                    return (
                        live is not None
                        and live.image.sha256 == fresh.image.sha256
                        and await self.tools._db(lambda conn: guard(conn, reserved=True))
                    )

                result = await dispatch_qq(
                    port,
                    route,
                    "group_message" if route.get("group_id") else "private_message",
                    route.get("group_id") or route["user_id"],
                    {"image": fresh.image},
                    operation_id,
                    before_dispatch,
                )
            except asyncio.CancelledError:
                await self.qq.ledger.finish(
                    operation_id, {"status": "unknown", "error": "cancelled_delivery_unconfirmed"}
                )
                raise
            except Exception:
                await self.qq.ledger.finish(
                    operation_id, {"status": "unknown", "error": "sdk_delivery_unconfirmed"}
                )
                return ToolResult(status="unknown", reason="sdk_delivery_unconfirmed")
            # Persist only receipt metadata, never arbitrary driver data or bytes.
            receipt = {"status": result.status}
            if result.external_id:
                receipt["external_id"] = result.external_id
            if result.status == "accepted":
                receipt["error"] = "astrbot_returned_delivery_unconfirmed"
            elif result.status == "unknown":
                receipt["error"] = "sdk_delivery_unconfirmed"
            else:
                receipt["error"] = "image_" + result.status
            await self.qq.ledger.finish(operation_id, receipt)
            if result.status in {"accepted", "sent", "verified"}:
                return ToolResult(
                    status="returned", reason="sdk_submission_only", text=selected.hit.id
                )
            return ToolResult(
                status="denied" if result.status == "cancelled" else result.status,
                reason=receipt["error"],
            )

        binding = ToolBinding(
            name,
            EmoteSendInput,
            execute,
            side_effects=True,
            actor=route["actor"],
            scope=route["scope"],
            event_id=route["event_id"],
            revision=epoch,
            available=lambda: (
                self.settings.vision.emote_send_enabled
                and self.settings.vision.enabled
                and (not automatic or self.settings.vision.auto_emotes)
            ),
        )
        result = await self.tools.invoke(
            call_id=identifier,
            event_id=route["event_id"],
            actor=route["actor"],
            scope=route["scope"],
            name=name,
            arguments={"query": query[:300]},
            binding=binding,
        )
        await self.qq.ledger.audit("emote", result.reason or result.status, route["event_id"])
        return result
