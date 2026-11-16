"""The existing proactive voice branch must not bypass queued read receipts."""

import json

from test_voice_choice import rig as rig

from nianqing import queued_reads


async def planned(runtime, route):
    await runtime.chat.qq.observe(runtime.event("以后优先用语音"))
    snapshot = await runtime.chat.activity.context(route["actor"], route["scope"])
    snapshot["relationship"].update(trust=70, familiarity=20)
    snapshot["emotion"]["emotion"] = "warmth"
    payload = {
        "text": "根据已授权经历形成的合成语音草稿。",
        "privacy_revision": snapshot["privacy_revision"],
    }
    identifier = await runtime.chat.qq.enqueue(
        route,
        "private_message",
        payload=payload,
        read_context=snapshot.recalled,
        dedup_key="bound-proactive-voice",
    )
    return snapshot, payload, identifier


async def test_voice_branch_inherits_server_verified_original_receipt(rig):
    runtime, _route, backend = rig
    route, _ = await runtime.seed("我对天文学感兴趣")
    snapshot, payload, identifier = await planned(runtime, route)
    outcome = await runtime.chat.voice_choice.proactive(
        backend,
        route,
        payload,
        snapshot,
        identifier,
        runtime.chat.tts,
        runtime.chat.voice_sender,
    )
    assert outcome["status"] == "returned" and len(runtime.adapter.calls) == 1
    original = await runtime.chat.qq.ledger.operation(identifier)
    voice = next(
        row for row in await runtime.rows("qq_operations") if row["kind"] == "voice_message"
    )
    assert json.loads(voice["payload"])[queued_reads.KEY] == original["payload"][queued_reads.KEY]
    assert original["status"] == "cancelled" and voice["status"] == "sent"


async def test_invalid_original_source_prevents_voice_model_call(rig):
    runtime, _route, backend = rig
    route, _ = await runtime.seed("我对天文学感兴趣")
    snapshot, payload, identifier = await planned(runtime, route)
    with runtime.chat.store._connect() as conn:
        conn.execute("UPDATE events SET status='failed' WHERE id=?", (route["event_id"],))
    outcome = await runtime.chat.voice_choice.proactive(
        backend,
        route,
        payload,
        snapshot,
        identifier,
        runtime.chat.tts,
        runtime.chat.voice_sender,
    )
    assert outcome["status"] == "denied"
    assert backend.calls == [] and runtime.adapter.calls == []


async def test_source_failure_during_tts_cannot_be_resigned_as_literal_voice(rig):
    runtime, _route, backend = rig
    route, _ = await runtime.seed("我对天文学感兴趣")
    snapshot, payload, identifier = await planned(runtime, route)

    async def withdraw():
        with runtime.chat.store._connect() as conn:
            conn.execute("UPDATE events SET status='failed' WHERE id=?", (route["event_id"],))

    backend.on_call = withdraw
    outcome = await runtime.chat.voice_choice.proactive(
        backend,
        route,
        payload,
        snapshot,
        identifier,
        runtime.chat.tts,
        runtime.chat.voice_sender,
    )
    assert outcome["status"] != "sent" and len(backend.calls) == 1
    assert runtime.adapter.calls == []
    assert not any(row["kind"] == "voice_message" for row in await runtime.rows("qq_operations"))


async def test_voice_original_route_cannot_be_rebound_before_synthesis(rig):
    runtime, _route, backend = rig
    route, _ = await runtime.seed("我对天文学感兴趣")
    snapshot, payload, identifier = await planned(runtime, route)
    outcome = await runtime.chat.voice_choice.proactive(
        backend,
        {**route, "user_id": "23456"},
        payload,
        snapshot,
        identifier,
        runtime.chat.tts,
        runtime.chat.voice_sender,
    )
    assert outcome["status"] == "denied" and backend.calls == []
    assert runtime.adapter.calls == []
