"""CI67 raw-source fixture isolation; real Schema9 receipts, no live IO.

The sixteen B statements are independent source material, not a multiround
conversation. Only their test-only history window is zero. The ordinary chat
window and every permission/version/budget check remain unchanged.
"""

import asyncio
import json

import pytest
from test_activity import INTEREST, OWNER, PRIVATE
from test_activity import runtime as runtime
from test_m4b6_planning import failed_activity_with_extra_goal_basis

from nianqing import dialogue_auxiliary, history_validation, writer_sources
from nianqing.memory_recall import RecallView


async def test_independent_batch_preserves_actual_sources_versions_and_writer_receipts(
    runtime, monkeypatch
):
    original_seed = runtime.seed
    observed = []

    async def observed_seed(text=INTEREST, **kwargs):
        turns = runtime.chat.settings.context_turns
        assert turns == (0 if text.startswith("我喜欢天文学合成素材") else 6)
        event, memories = await original_seed(text, **kwargs)
        observed.append((event, memories, turns))
        return event, memories

    monkeypatch.setattr(runtime, "seed", observed_seed)
    a, task_id, effect, independent = await failed_activity_with_extra_goal_basis(
        runtime, monkeypatch
    )

    assert runtime.chat.settings.context_turns == 6
    assert len(observed) == 17 and [t for _, _, t in observed] == [6] + [0] * 16
    event_ids = [event for event, _, _ in observed]
    assert len(set(event_ids)) == 17
    with runtime.chat.store._connect() as conn:
        conn.execute("BEGIN")
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
        for event, memories, _turns in observed:
            source = conn.execute("SELECT * FROM events WHERE id=?", (event,)).fetchone()
            assert (source["actor"], source["scope"], source["status"]) == (
                OWNER,
                PRIVATE,
                "generated",
            )
            assert memories
            for memory in memories:
                head = conn.execute(
                    "SELECT r.* FROM memory_v2_meta v JOIN memory_revisions r "
                    "ON r.id=v.current_revision_id WHERE v.memory_id=?",
                    (memory["id"],),
                ).fetchone()
                assert (head["memory_id"], head["source_event"], head["status"]) == (
                    memory["id"],
                    event,
                    "current",
                )
            receipt = conn.execute(
                "SELECT * FROM dialogue_read_receipts WHERE event_id=?", (event,)
            ).fetchone()
            assert (receipt["owner"], receipt["scope"], receipt["status"]) == (
                OWNER,
                PRIVATE,
                "recorded",
            )
            coverage = json.loads(receipt["coverage"])
            auxiliary = [v["auxiliary_v1"] for v in coverage if isinstance(v, dict)]
            assert len(auxiliary) == 1
            assert dialogue_auxiliary.validate(
                conn, OWNER, PRIVATE, runtime.chat.settings, auxiliary[0]
            )
            assert not conn.execute(
                "SELECT 1 FROM dialogue_history_reads WHERE event_id=?", (event,)
            ).fetchone()
            for read in conn.execute(
                "SELECT * FROM dialogue_memory_reads WHERE event_id=?", (event,)
            ):
                assert read["role"] != "inherited" and read["via_event"] == ""
                revision = conn.execute(
                    "SELECT * FROM memory_revisions WHERE id=?", (read["revision_id"],)
                ).fetchone()
                assert (revision["memory_id"], revision["source_event"]) == (
                    read["memory_id"],
                    read["source_event"],
                )
        # The pre-existing turns=0 retention policy does not invent a dialogue
        # for these raw inputs. Their source records and receipts above survive.
        assert conn.execute("SELECT count(*) FROM dialogue").fetchone()[0] == 0
        goals = conn.execute("SELECT * FROM goals").fetchall()
        assert len(goals) == 3 and all(writer_sources.goal_valid(conn, goal) for goal in goals)
        proofs = conn.execute(
            "SELECT outcome FROM audit WHERE category=?", (writer_sources.GOAL,)
        ).fetchall()
        assert len(proofs) >= 3
        for (payload,) in proofs:
            proof = writer_sources.Proof.model_validate_json(payload)
            assert (proof.owner, proof.scope) == (OWNER, PRIVATE)
            for item in proof.inputs:
                revision = conn.execute(
                    "SELECT memory_id,source_event FROM memory_revisions WHERE id=?",
                    (item.revision_id,),
                ).fetchone()
                assert tuple(revision) == (item.memory_id, item.source_event)

    task = runtime.rows("SELECT * FROM activities WHERE id=?", (task_id,))[0]
    assert task["status"] == "failed"
    assert await runtime.chat.goals.get(effect["id"], OWNER, PRIVATE) is not None
    assert await runtime.chat.goals.get(independent.id, OWNER, PRIVATE) == independent
    assert a not in json.loads(effect["evidence"])


@pytest.mark.parametrize("cancel", [False, True])
async def test_interrupted_raw_batch_restores_normal_history_without_fake_effects(
    runtime, monkeypatch, cancel
):
    original_seed = runtime.seed
    observed = []

    async def interrupted_seed(text=INTEREST, **kwargs):
        observed.append(runtime.chat.settings.context_turns)
        if text == "我喜欢天文学合成素材1":
            if cancel:
                raise asyncio.CancelledError
            raise RuntimeError("synthetic raw-input interruption")
        return await original_seed(text, **kwargs)

    monkeypatch.setattr(runtime, "seed", interrupted_seed)
    with pytest.raises(asyncio.CancelledError if cancel else RuntimeError):
        await failed_activity_with_extra_goal_basis(runtime, monkeypatch)
    assert runtime.chat.settings.context_turns == 6
    assert observed == [6, 0, 0]
    assert runtime.rows("SELECT * FROM activities") == []
    goals = runtime.rows("SELECT * FROM goals")
    assert len(goals) == 1 and goals[0]["title"] == "私人额外目标来源"
    assert runtime.rows("SELECT * FROM audit WHERE category='activity_execution_v1'") == []
    assert len(runtime.rows("SELECT * FROM dialogue_read_receipts")) == 2


async def test_ordinary_seed_keeps_six_turn_history_and_valid_upstream_receipts(runtime):
    assert runtime.chat.settings.context_turns == 6
    first, _ = await runtime.seed("我喜欢乌龙茶")
    second, _ = await runtime.seed("收到，我们继续聊吧")
    assert runtime.chat.settings.context_turns == 6
    context = await runtime.chat.memory.prepare(OWNER, PRIVATE, "乌龙茶", turns=6, fuse=False)
    assert len(context.history) == 4
    assert {v["row"]["event_id"] for v in context.recall_state["history"]} == {first, second}
    assert await runtime.chat.memory.context_valid(OWNER, PRIVATE, context)
    assert (
        len(runtime.rows("SELECT * FROM dialogue_history_reads WHERE event_id=?", (second,))) == 1
    )


@pytest.mark.parametrize("operation", ["delete", "revoke_source"])
async def test_raw_batch_never_authorizes_reuse_after_auxiliary_source_withdrawal(
    runtime, monkeypatch, operation
):
    a, _task, effect, independent = await failed_activity_with_extra_goal_basis(
        runtime, monkeypatch
    )
    assert runtime.chat.settings.context_turns == 6
    snapshot = await runtime.chat.activity.context(OWNER, PRIVATE)
    assert await runtime.chat.activity._context_current(OWNER, PRIVATE, snapshot)
    assert await getattr(runtime.chat.memory, operation)(OWNER, PRIVATE, a)
    assert not await runtime.chat.activity._context_current(OWNER, PRIVATE, snapshot)
    assert await runtime.chat.goals.get(effect["id"], OWNER, PRIVATE) is None
    assert await runtime.chat.goals.get(independent.id, OWNER, PRIVATE) == independent


async def test_normal_history_still_rejects_exhausted_time_budget(runtime, monkeypatch):
    event, _ = await runtime.seed("我喜欢乌龙茶")
    context = await runtime.chat.memory.prepare(OWNER, PRIVATE, "乌龙茶", turns=6, fuse=False)
    assert context.history
    before = runtime.rows("SELECT * FROM dialogue")
    clock = [100.0]
    monkeypatch.setattr(history_validation, "monotonic", lambda: clock[0])
    with runtime.chat.store._connect() as conn:
        conn.execute("BEGIN")
        view = RecallView(conn, OWNER, PRIVATE, runtime.chat.settings)
        reader = history_validation.HistoryValidator(view)
        clock[0] += 0.26
        assert reader.validate(event) is None
    assert runtime.chat.settings.context_turns == 6
    assert history_validation.MAX_SECONDS == 0.25
    assert (
        history_validation.MAX_NODES,
        history_validation.MAX_READS,
        history_validation.MAX_DEPTH,
    ) == (
        64,
        1024,
        16,
    )
    assert runtime.rows("SELECT * FROM dialogue") == before
