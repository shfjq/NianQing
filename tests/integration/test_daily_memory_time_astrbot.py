"""Daily default-chat evidence timing at the real AstrBot Provider boundary.

Every person, place, source and reply is synthetic. The Provider is deterministic;
these assertions establish the input contract and do not rate model naturalness.
"""

import json
from datetime import datetime

import pytest
from test_astrbot import dialogue_keys

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]

SOURCE = "我去年十二月去过银湾参加皮划艇课"


def recall_record(call, identifier):
    """Find the actual memory array, without depending on prompt heading wording."""
    text = call["system_prompt"]
    decoder = json.JSONDecoder()
    for offset, char in enumerate(text):
        if char != "[":
            continue
        try:
            value, _ = decoder.raw_decode(text[offset:])
        except ValueError:
            continue
        if isinstance(value, list):
            for item in value:
                if isinstance(item, dict) and item.get("id") == identifier:
                    return item
    raise AssertionError("Expected evidence was absent from the actual Provider input")


async def introduce(runtime, plugin, suffix):
    provider = runtime.providers.providers["session-model"]
    provider.responder = lambda call: "已收到这次合成留言。"
    provider.extractor = lambda call: {
        "memories": [
            {
                "kind": "recent_event",
                "key": "trip:kayak",
                "content": SOURCE,
                "evidence": SOURCE,
                "confidence": 0.8,
            }
        ]
        if json.loads(call["prompt"])["statement"] == SOURCE
        else []
    }
    event = runtime.event("念晴 " + SOURCE, message_id="daily-time-source-" + suffix)
    assert await runtime.dispatch(event) == ["已收到这次合成留言。"]
    owner, scope = dialogue_keys(event)
    memory = next(
        row for row in await plugin.service.memory.list(owner, scope) if row["key"] == "trip:kayak"
    )
    return provider, owner, scope, memory


def revision(plugin, identifier):
    with plugin.store._connect() as conn:
        return dict(
            conn.execute(
                "SELECT r.*,p.source_kind FROM memory_v2_meta v "
                "JOIN memory_revisions r ON r.id=v.current_revision_id "
                "JOIN memory_revision_provenance p ON p.revision_id=r.id "
                "WHERE v.memory_id=?",
                (identifier,),
            ).fetchone()
        )


@pytest.mark.parametrize("known_event_time", [False, True])
async def test_default_provider_distinguishes_real_event_time_from_receipt_time(
    loaded_plugin, known_event_time
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "daily-time-contract-" + str(known_event_time), "context_turns": 0}
    )
    provider, owner, scope, memory = await introduce(runtime, plugin, str(known_event_time))
    before = revision(plugin, memory["id"])
    assert before["event_time_start"] is None and before["event_time_precision"] == "unknown"
    assert datetime.fromisoformat(before["received_at"]) == datetime.fromisoformat(
        memory["occurred_at"]
    )
    if known_event_time:
        # A trusted, existing exact revision can have a reported event date. This
        # isolated fixture changes only its time metadata, never a legacy row.
        with plugin.store._connect() as conn:
            conn.execute(
                "UPDATE memory_revisions SET event_time_start=?,event_time_precision='day',"
                "event_time_basis='reported' WHERE id=?",
                ("2025-12-13T00:00:00+00:00", before["id"]),
            )
    exact = revision(plugin, memory["id"])
    assert exact["id"] == before["id"]
    provider.responder = lambda call: "我会保留已知时间，没确定的日期不会乱补。"
    reply = await runtime.dispatch(
        runtime.event(
            "念晴 你还记得皮划艇课的经历吗", message_id="daily-time-recall-" + str(known_event_time)
        )
    )
    assert reply == ["我会保留已知时间，没确定的日期不会乱补。"]
    item = recall_record(provider.calls[-1], memory["id"])
    assert item["revision_id"] == exact["id"]
    assert item["source_event"] == exact["source_event"]
    assert item["source_kind"] == "user_direct"
    assert item["epistemic"] == "reported"
    for name in (
        "event_time_start",
        "event_time_end",
        "event_time_precision",
        "event_time_basis",
        "asserted_at",
        "received_at",
        "recorded_at",
        "valid_from",
        "valid_to",
    ):
        assert item[name] == exact[name]
    assert item["occurred_at"] == memory["occurred_at"]
    with plugin.store._connect() as conn:
        unchanged = conn.execute("SELECT * FROM memories WHERE id=?", (memory["id"],)).fetchone()
        assert dict(unchanged) == memory
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
    assert revision(plugin, memory["id"]) == exact
    assert plugin.settings.memory_fusion_enabled is False
    assert runtime.qq_bot.calls == []


@pytest.mark.parametrize("changed_metadata", ["event_time", "source_kind"])
async def test_default_chat_rechecks_the_exact_metadata_actually_given_to_provider(
    loaded_plugin, changed_metadata
):
    from test_prepare_safety_astrbot import assert_uncommitted

    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": "daily-time-race-" + changed_metadata, "context_turns": 0}
    )
    provider, _, _, memory = await introduce(runtime, plugin, "race-" + changed_metadata)
    exact = revision(plugin, memory["id"])
    called = []
    extraction_calls = len(provider.extraction_calls)
    withheld = "这段基于旧时间或来源类型的回复不能送出。"

    def change_during_generation(call):
        called.append(recall_record(call, memory["id"]))
        # The exact revision ID and legacy memory row stay the same. These
        # metadata are newly visible model inputs and need their own recheck.
        with plugin.store._connect() as conn:
            if changed_metadata == "event_time":
                conn.execute(
                    "UPDATE memory_revisions SET event_time_start=?,event_time_precision='day',"
                    "event_time_basis='reported' WHERE id=?",
                    ("2025-12-14T00:00:00+00:00", exact["id"]),
                )
            else:
                conn.execute(
                    "UPDATE memory_revision_provenance SET source_kind='third_party' "
                    "WHERE revision_id=?",
                    (exact["id"],),
                )
        return withheld

    provider.responder = change_during_generation
    event = runtime.event(
        "念晴 你还记得那次皮划艇课吗", message_id="daily-time-race-query-" + changed_metadata
    )
    response = await runtime.dispatch(event)
    assert len(called) == 1 and called[0]["content"] == SOURCE
    assert response and withheld not in str(response)
    assert len(provider.extraction_calls) == extraction_calls
    assert_uncommitted(plugin, event)
    assert revision(plugin, memory["id"])["id"] == exact["id"]
    with plugin.store._connect() as conn:
        assert (
            dict(conn.execute("SELECT * FROM memories WHERE id=?", (memory["id"],)).fetchone())
            == memory
        )
