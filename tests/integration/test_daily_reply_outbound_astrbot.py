"""Final text handoff against real AstrBot with isolated Provider/QQ doubles.

Only synthetic quotes are used. A persisted generation is not proof that its
sources remain usable after awaited activity or emote work.
"""

import pytest
from test_astrbot import dialogue_keys
from test_dialogue_reads_astrbot import event_key
from test_prepare_safety_astrbot import introduce

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]
QUOTE = "你喜欢喝乌龙茶。"


@pytest.mark.parametrize("change", ["revoke", "delete", "supersede", "failed_source"])
async def test_daily_reply_rechecks_evidence_after_activity_wait(
    loaded_plugin, monkeypatch, change
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "daily-outbound-after-activity-" + change})
    provider, owner, scope, memory = await introduce(runtime, plugin, "daily-source")
    provider.responder = lambda call: QUOTE
    changed = []

    async def change_after_commit(event_id, actor, scene, prompt):
        with plugin.store._connect() as conn:
            saved = conn.execute(
                "SELECT response FROM dialogue WHERE event_id=?", (event_id,)
            ).fetchone()
            assert saved and saved[0] == QUOTE
        assert (actor, scene) == (owner, scope)
        if change == "revoke":
            assert await plugin.service.memory.revoke_source(owner, scope, memory["id"])
        elif change == "delete":
            assert await plugin.service.memory.delete(owner, scope, memory["id"])
        else:
            with plugin.store._connect() as conn:
                if change == "supersede":
                    conn.execute(
                        "UPDATE memory_revisions SET status='superseded' "
                        "WHERE id=(SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?)",
                        (memory["id"],),
                    )
                else:
                    conn.execute(
                        "UPDATE events SET status='failed' WHERE id=?", (memory["source_event"],)
                    )
        changed.append(event_id)

    monkeypatch.setattr(plugin.service.activity, "observe_chat", change_after_commit)
    event = runtime.event("念晴 乌龙茶", message_id="daily-handoff-query")
    result = await runtime.dispatch(event)
    assert changed == [event_key(event)]
    assert memory["content"] in provider.calls[-1]["system_prompt"]
    assert QUOTE not in result, "Withdrawn evidence must not survive in the final reply"
    assert await runtime.dispatch(event) == []
    assert runtime.qq_bot.calls == []


async def test_daily_reply_valid_evidence_still_reaches_final_text(loaded_plugin, monkeypatch):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "daily-outbound-valid"})
    provider, _, _, memory = await introduce(runtime, plugin, "daily-valid-source")
    provider.responder = lambda call: QUOTE
    observed = []

    async def observe(event_id, actor, scope, prompt):
        observed.append(event_id)

    monkeypatch.setattr(plugin.service.activity, "observe_chat", observe)
    event = runtime.event("念晴 乌龙茶", message_id="daily-valid-query")
    assert await runtime.dispatch(event) == [QUOTE]
    assert observed == [event_key(event)]
    assert memory["content"] in provider.calls[-1]["system_prompt"]
    assert await runtime.dispatch(event) == []
    assert runtime.qq_bot.calls == []


@pytest.mark.parametrize("turns", [0, 6])
async def test_daily_reply_new_fact_without_retained_history_is_usable(loaded_plugin, turns):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {"data_path": f"daily-outbound-history-{turns}", "context_turns": turns}
    )
    provider = runtime.providers.providers["session-model"]
    provider.responder = lambda call: "好，我记住你喜欢看星星了。"
    event = runtime.event("念晴 我喜欢看星星", message_id="daily-new-fact")
    assert await runtime.dispatch(event) == ["好，我记住你喜欢看星星了。"]
    assert await runtime.dispatch(event) == []
    with plugin.store._connect() as conn:
        retained = conn.execute(
            "SELECT response FROM dialogue WHERE event_id=?", (event_key(event),)
        ).fetchone()
        assert bool(retained) is bool(turns)
    assert runtime.qq_bot.calls == []


async def test_daily_reply_new_social_contribution_does_not_block_or_repeat(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "daily-outbound-social"})
    provider = runtime.providers.providers["session-model"]
    provider.responder = lambda call: "能帮上忙就好。"
    event = runtime.event("念晴 谢谢你帮我", message_id="daily-friendly")
    assert await runtime.dispatch(event) == ["能帮上忙就好。"]
    owner, scope = dialogue_keys(event)
    history = await plugin.service.social.history(owner, scope)
    assert len(history) == 1
    assert await runtime.dispatch(event) == []
    assert await plugin.service.social.history(owner, scope) == history
    assert runtime.qq_bot.calls == []


async def test_daily_reply_rechecks_after_optional_emote_wait(loaded_plugin, monkeypatch):
    from types import SimpleNamespace

    from test_astrbot import official_pipeline, qq_message
    from test_emote_astrbot import setup_emotes

    runtime = loaded_plugin.runtime
    event = await qq_message(runtime, "/念晴 乌龙茶", message_id=61101)
    plugin, _ = await setup_emotes(runtime, event, automatic=True)
    provider, owner, scope, memory = await introduce(runtime, plugin, "daily-emote-source")
    provider.responder = lambda call: QUOTE
    changed = []

    async def revoke_during_emote(query, *, route, port, automatic):
        assert automatic
        assert route["actor"] == owner and route["scope"] == scope
        assert await plugin.service.memory.revoke_source(owner, scope, memory["id"])
        changed.append(route["event_id"])
        return SimpleNamespace(status="denied", reason="synthetic_no_emote")

    monkeypatch.setattr(plugin.service.emote_sender, "send", revoke_during_emote)
    pipeline = await official_pipeline(runtime)
    await pipeline.execute(event)
    assert changed == [event_key(event)]
    duplicate = await qq_message(runtime, "/念晴 乌龙茶", message_id=61101)
    await pipeline.execute(duplicate)
    assert changed == [event_key(event)]
    assert all(
        action not in {"send_private_msg", "send_group_msg"} for action, _ in runtime.qq_bot.calls
    )


async def test_daily_reply_own_preference_update_preserves_normal_response(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "daily-outbound-own-update"})
    provider, owner, scope, memory = await introduce(runtime, plugin, "daily-update-source")
    reply = "好，我记住你现在更喜欢喝咖啡了。"
    provider.responder = lambda call: reply
    event = runtime.event("念晴 我现在喜欢喝咖啡", message_id="daily-update-current")
    assert await runtime.dispatch(event) == [reply]
    current = next(
        row for row in await plugin.service.memory.list(owner, scope) if row["id"] == memory["id"]
    )
    assert current["content"] == "我现在喜欢喝咖啡"
    assert current["source_event"] == event_key(event)
    assert await runtime.dispatch(event) == []
    assert runtime.qq_bot.calls == []


async def test_daily_reply_history_auxiliary_source_is_rechecked_at_handoff(
    loaded_plugin, monkeypatch
):
    import json

    from test_astrbot import extraction_rows

    runtime = loaded_plugin.runtime
    plugin = await runtime.load(
        {
            "data_path": "daily-outbound-upstream-auxiliary",
            "context_turns": 0,
            "affect_enabled": False,
            "autonomy_enabled": False,
        }
    )
    provider = runtime.providers.providers["session-model"]
    provider.extractor = extraction_rows
    provider.responder = lambda call: "收到你的近况。"
    woodworking = runtime.event("念晴 我的爱好是木工", message_id="daily-aux-source-a")
    tea = runtime.event("念晴 我喜欢喝乌龙茶", message_id="daily-aux-source-d")
    assert await runtime.dispatch(woodworking) == ["收到你的近况。"]
    assert await runtime.dispatch(tea) == ["收到你的近况。"]
    owner, scope = dialogue_keys(woodworking)
    items = await plugin.service.memory.list(owner, scope)
    source_a = next(row for row in items if row["key"] == "hobby:木工")
    source_d = next(row for row in items if row["key"] == "preference:饮品")
    assert await plugin.service.persona.change(
        "short_term", "focus", ["木工"], [source_a["id"]], owner=owner, scope=scope
    )
    plugin.settings.context_turns = 6
    old_reply = "我刚才在想怎么把木头接得更牢。"
    provider.responder = lambda call: old_reply
    prior = runtime.event("念晴 今天想聊什么", message_id="daily-aux-reply-b")
    assert await runtime.dispatch(prior) == [old_reply]
    with plugin.store._connect() as conn:
        assert not conn.execute(
            "SELECT 1 FROM dialogue_memory_reads WHERE event_id=?", (event_key(prior),)
        ).fetchone()
        receipt = conn.execute(
            "SELECT coverage FROM dialogue_read_receipts WHERE event_id=?", (event_key(prior),)
        ).fetchone()
        auxiliary = next(
            entry["auxiliary_v1"] for entry in json.loads(receipt[0]) if isinstance(entry, dict)
        )
        assert any(row["memory_id"] == source_a["id"] for row in auxiliary["memories"])
    assert await plugin.service.persona.change(
        "short_term", "focus", ["乌龙茶"], [source_d["id"]], owner=owner, scope=scope
    )
    reply = "刚才说到的是木工里的接合方法。"
    provider.responder = lambda call: reply
    observed = []

    async def revoke_after_commit(event_id, actor, scene, prompt):
        assert (actor, scene) == (owner, scope)
        with plugin.store._connect() as conn:
            assert not conn.execute(
                "SELECT 1 FROM dialogue_memory_reads WHERE event_id=? AND memory_id=?",
                (event_id, source_a["id"]),
            ).fetchone()
            conn.execute(
                "UPDATE events SET status='failed' WHERE id=?", (source_a["source_event"],)
            )
        observed.append(event_id)

    monkeypatch.setattr(plugin.service.activity, "observe_chat", revoke_after_commit)
    event = runtime.event("念晴 把刚才说的再讲一遍", message_id="daily-aux-reply-c")
    result = await runtime.dispatch(event)
    assert observed == [event_key(event)]
    assert old_reply in str(provider.calls[-1]["contexts"])
    assert source_a["content"] not in provider.calls[-1]["system_prompt"]
    assert reply not in result
    assert runtime.qq_bot.calls == []


async def test_daily_reply_route_change_during_final_guard_never_yields(loaded_plugin, monkeypatch):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "daily-outbound-final-route"})
    provider, _, _, _ = await introduce(runtime, plugin, "daily-route-source")
    provider.responder = lambda call: QUOTE
    event = runtime.event("念晴 乌龙茶", message_id="daily-route-query")
    original = plugin.service.memory.delivery_valid
    checked = []

    async def change_route(*args, **kwargs):
        valid = await original(*args, **kwargs)
        assert valid
        event.message_obj.self_id = "99998"
        checked.append(True)
        return valid

    monkeypatch.setattr(plugin.service.memory, "delivery_valid", change_route)
    assert await runtime.dispatch(event) == []
    assert checked == [True]
    assert runtime.qq_bot.calls == []


async def test_daily_reply_delivery_freeze_failure_rolls_back_own_writes(
    loaded_plugin, monkeypatch
):
    import importlib

    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "daily-outbound-freeze-rollback"})
    module = importlib.import_module(
        plugin.service.memory.__class__.__module__.rsplit(".", 1)[0] + ".reply_delivery"
    )
    provider = runtime.providers.providers["session-model"]
    reply = "我会记住你喜欢星星。"
    provider.responder = lambda call: reply
    invoked = []

    def fail(*args):
        invoked.append(True)
        raise ValueError("synthetic_delivery_freeze_failure")

    monkeypatch.setattr(module, "freeze", fail)
    event = runtime.event("念晴 我喜欢看星星", message_id="daily-freeze-failure")
    result = await runtime.dispatch(event)
    assert invoked == [True] and reply not in result
    with plugin.store._connect() as conn:
        for table, column in (
            ("dialogue", "event_id"),
            ("dialogue_read_receipts", "event_id"),
            ("memory_turn_receipts", "event_id"),
            ("memories", "source_event"),
            ("memory_revisions", "source_event"),
        ):
            assert not conn.execute(
                f"SELECT 1 FROM {table} WHERE {column}=?", (event_key(event),)
            ).fetchone()
        assert not conn.execute(
            "SELECT 1 FROM audit WHERE category='dialogue_origin_v1' AND event_id=?",
            (event_key(event),),
        ).fetchone()
    assert await runtime.dispatch(event) == []
    assert runtime.qq_bot.calls == []
