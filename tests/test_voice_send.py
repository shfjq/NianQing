"""P5 queue/policy with real TTS artifacts and a captured QQ write boundary."""

import asyncio
import json
import stat
from pathlib import Path

import pytest
from test_qq_social import Runtime
from test_tts import Backend

from nianqing.qq_adapter import QQResult


@pytest.fixture
async def rig(tmp_path):
    runtime = Runtime(tmp_path / "voice.sqlite3")
    await runtime.start()
    chat = runtime.chat
    policy = chat.settings.tts
    policy.enabled = policy.voice_authorized = policy.send_enabled = True
    policy.local_provider_id, policy.voice_id = "local-tts", "authorized-voice"
    tools = chat.settings.tools
    tools.enabled = tools.allow_side_effects = True
    tools.allowed_names = ["speech.synthesize", "speech.send"]
    tools.daily_limit = 30
    backend = Backend()
    yield runtime, backend
    for service in reversed(runtime.services):
        await service.close()


async def artifact(runtime, backend, *, user="12345", group=None):
    route, _ = await runtime.seed("你好", user=user, group=group)
    runtime.chat.settings.tools.allowed_scopes = list(
        set([*runtime.chat.settings.tools.allowed_scopes, route["scope"]])
    )
    revision = await runtime.chat.tools._db(
        lambda conn: runtime.chat.memory._epoch(conn, route["actor"])
    )
    result = await runtime.chat.tts.synthesize(
        backend,
        "仅此场景的语音文字",
        actor=route["actor"],
        scope=route["scope"],
        event_id=route["event_id"],
        revision=revision,
    )
    assert result.status == "generated"
    return route, result


async def send(runtime, backend, route, result, **values):
    return await runtime.chat.voice_sender.send(backend, result, route=route, **values)


async def operations(runtime):
    return await runtime.chat.tools._db(
        lambda conn: [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM qq_operations WHERE kind='voice_message' ORDER BY rowid"
            )
        ]
    )


@pytest.mark.parametrize("group", [None, "70001"])
async def test_private_and_group_targets_secure_file_and_separate_receipt(rig, group):
    runtime, backend = rig
    route, result = await artifact(runtime, backend, group=group)
    original = runtime.adapter.execute
    paths = []

    async def capture(kind, target, **kwargs):
        path = Path(kwargs["record_path"])
        paths.append(path)

        def inspect_file():
            assert stat.S_IMODE(path.stat().st_mode) == 0o600
            assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
            assert path.read_bytes() == result.audio.data

        await asyncio.to_thread(inspect_file)
        return await original(kind, target, **kwargs)

    runtime.adapter.execute = capture
    outcome = await send(runtime, backend, route, result)
    assert outcome.status == "returned" and outcome.reason == "api_receipt_delivery_unconfirmed"
    kind, target, arguments = runtime.adapter.calls[0]
    assert kind == ("group_message" if group else "private_message")
    assert target == (group or route["user_id"]) and arguments["group_id"] == group
    assert result.delivery_status == "not_attempted"  # Immutable generation-stage result.
    assert not paths[0].exists() and not paths[0].parent.exists()
    rows = await operations(runtime)
    assert rows[0]["status"] == "sent"
    assert json.loads(rows[0]["result"])["external_id"] == "receipt-1"
    assert "仅此场景" not in str(rows) and str(paths[0]) not in str(rows)


@pytest.mark.parametrize(
    "change",
    ["switch", "tool", "side_effects", "qq", "private", "dnd", "halt", "revision", "budget"],
)
async def test_permission_budget_dnd_and_halt_block_dispatch(rig, change):
    runtime, backend = rig
    route, result = await artifact(runtime, backend)
    chat = runtime.chat
    if change == "switch":
        chat.settings.tts.send_enabled = False
    elif change == "tool":
        chat.settings.tools.allowed_names.remove("speech.send")
    elif change == "side_effects":
        chat.settings.tools.allow_side_effects = False
    elif change == "qq":
        chat.settings.qq.enabled = False
    elif change == "private":
        chat.settings.qq.allow_private = False
    elif change == "dnd":
        await chat.qq.ledger.set_contact(
            route["platform_id"], route["self_id"], route["user_id"], dnd=True
        )
    elif change == "halt":
        await chat.activity.halt()
    elif change == "revision":
        await chat.tools._db(lambda conn: chat.memory._invalidate(conn, route["actor"]))
    else:
        chat.settings.tools.request_limit = 1  # TTS consumed the first call.
    outcome = await send(runtime, backend, route, result)
    assert outcome.status == "denied" and runtime.adapter.calls == []


async def test_repeat_is_blocked_even_when_receipt_is_unknown(rig):
    runtime, backend = rig
    route, result = await artifact(runtime, backend)
    runtime.adapter.result = QQResult(status="unknown", error="missing_message_id")
    assert (await send(runtime, backend, route, result)).status == "unknown"
    assert (await send(runtime, backend, route, result)).status == "denied"
    assert len(runtime.adapter.calls) == 1
    assert (await operations(runtime))[0]["status"] == "unknown"


@pytest.mark.parametrize(
    "receipt",
    [
        QQResult(status="failed", error="platform_rejected"),
        QQResult(status="unsupported", error="capability_unavailable"),
    ],
)
async def test_explicit_failures_are_not_reported_as_success_or_retried(rig, receipt):
    runtime, backend = rig
    route, result = await artifact(runtime, backend)
    runtime.adapter.result = receipt
    outcome = await send(runtime, backend, route, result)
    assert outcome.status == receipt.status
    assert (await send(runtime, backend, route, result)).status == "denied"
    assert (await operations(runtime))[0]["status"] == receipt.status


async def test_reactive_voice_interval_counts_attempts(rig):
    runtime, backend = rig
    route, result = await artifact(runtime, backend)
    assert (await send(runtime, backend, route, result)).status == "returned"
    another, audio = await artifact(runtime, backend)
    assert (await send(runtime, backend, another, audio)).status == "denied"
    assert len(runtime.adapter.calls) == 1


@pytest.mark.parametrize("group", [None, "70001"])
async def test_proactive_voice_shares_p5_daily_counters_and_unanswered(rig, group):
    runtime, backend = rig
    runtime.chat.settings.qq.private_daily_limit = 1
    runtime.chat.settings.qq.group_daily_limit = 1
    route, result = await artifact(runtime, backend, group=group)
    assert (await send(runtime, backend, route, result, proactive=True)).status == "returned"
    state = await runtime.chat.tools._db(lambda conn: runtime.chat.qq._state(conn, route))
    assert (state.group_today if group else state.private_today) == 1
    if not group:
        assert state.unanswered == 1
    runtime.advance(minutes=2)
    route2, result2 = await artifact(runtime, backend, group=group)
    assert (await send(runtime, backend, route2, result2, proactive=True)).status == "denied"
    assert len(runtime.adapter.calls) == 1


async def test_outside_proactive_window_is_denied(rig):
    runtime, backend = rig
    route, result = await artifact(runtime, backend)
    runtime.chat.settings.qq.start_hour, runtime.chat.settings.qq.end_hour = 12, 13
    assert (await send(runtime, backend, route, result, proactive=True)).status == "denied"
    assert runtime.adapter.calls == []


@pytest.mark.parametrize("tamper", ["bytes", "unproven_digest", "target"])
async def test_audio_integrity_and_source_bound_target_are_rechecked(rig, tamper):
    runtime, backend = rig
    route, result = await artifact(runtime, backend)
    if tamper == "bytes":
        result = result.model_copy(
            update={"audio": result.audio.model_copy(update={"data": b"invalid WAV"})}
        )
    elif tamper == "unproven_digest":
        result = result.model_copy(
            update={"audio": result.audio.model_copy(update={"sha256": "b" * 64})}
        )
    else:
        route = {**route, "group_id": "80002"}
    assert (await send(runtime, backend, route, result)).status in {"failed", "denied"}
    assert runtime.adapter.calls == []


async def test_stale_audio_cannot_be_sent_or_replayed_by_background_queue(rig):
    runtime, backend = rig
    route, result = await artifact(runtime, backend)
    runtime.advance(minutes=6)
    assert (await send(runtime, backend, route, result)).status == "denied"
    assert runtime.adapter.calls == []
    queued = await runtime.chat.qq.ledger.enqueue(
        {**route, "kind": "voice_message", "dedup_key": "missing-live-artifact", "payload": {}}
    )
    assert (await runtime.chat.qq.execute(queued))["reason"] == "live_voice_artifact_required"
    await runtime.chat.qq.ledger.recover()
    assert (await runtime.chat.qq.ledger.operation(queued))["status"] == "expired"
    assert runtime.adapter.calls == []


async def test_cancel_operation_while_waiting_prevents_actual_dispatch(rig):
    runtime, backend = rig
    route, result = await artifact(runtime, backend)
    started, release = asyncio.Event(), asyncio.Event()
    original = runtime.adapter.execute
    paths = []

    async def wait(kind, target, **kwargs):
        paths.append(Path(kwargs["record_path"]))
        started.set()
        await release.wait()
        return await original(kind, target, **kwargs)

    runtime.adapter.execute = wait
    task = asyncio.create_task(send(runtime, backend, route, result))
    await started.wait()
    row = (await operations(runtime))[0]
    assert await runtime.chat.qq.cancel(row["id"], route["actor"], route["scope"])
    release.set()
    outcome = await task
    assert outcome.status in {"denied", "unknown"} and runtime.adapter.calls == []
    assert not paths[0].exists()
    assert (await operations(runtime))[0]["status"] == "cancelled"


async def test_cancelled_transport_cleans_file_and_stays_unknown(rig):
    runtime, backend = rig
    route, result = await artifact(runtime, backend)
    started = asyncio.Event()
    paths = []

    async def waiting(kind, target, **kwargs):
        paths.append(Path(kwargs["record_path"]))
        started.set()
        await asyncio.Event().wait()

    runtime.adapter.execute = waiting
    task = asyncio.create_task(send(runtime, backend, route, result))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not paths[0].exists()
    assert (await operations(runtime))[0]["status"] == "unknown"
    assert (await send(runtime, backend, route, result)).status == "denied"
