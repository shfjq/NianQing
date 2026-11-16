"""M3-A2-C service observations on synthetic SQLite; fusion remains opt-in.

The final diagnostic records the existing incomplete dialogue read ledger. Its
assertions demonstrate a known limitation, not a privacy fix or privacy pass.
"""

import asyncio
import threading
from time import monotonic
from unittest.mock import AsyncMock

import pytest
from test_claim_evidence import GROUP, OWNER, PRIVATE, Repository, candidate, confirm, request

from nianqing.config import Settings
from nianqing.memory_v2 import integrity_check
from nianqing.service import ChatService
from nianqing.storage import Storage

OTHER = "qq:observation-other"
ELSEWHERE = "group:observation-elsewhere"
SECRET = "紫晶山茶"


class LiveRepository(Repository):
    """Reuse the C3/evidence fixtures with the real running service's store."""

    def __init__(self, service):
        self.store = service.store
        self.memory = service.memory
        self.run = service.run_id


@pytest.fixture
async def chat(tmp_path):
    service = ChatService(Settings(autonomy_enabled=False), Storage(tmp_path / "observe.sqlite3"))
    await service.start()
    try:
        yield service
    finally:
        await service.close()


def rows(store, table):
    with store._connect() as conn:
        return sorted(
            (dict(row) for row in conn.execute(f'SELECT * FROM "{table}"')),
            key=lambda row: repr(tuple(row.values())),
        )


def database(store):
    with store._connect() as conn:
        tables = [
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        ]
    return {table: rows(store, table) for table in tables}


def facts(context):
    return {item["id"] for item in context.memories}


def retained(context):
    return "\n".join(item["content"] for item in context.history)


async def say(chat, identifier, prompt, *, actor=OWNER, scope=PRIVATE, reply="收到。", **kwargs):
    return await chat.respond(
        event_id=identifier,
        actor=actor,
        scope=scope,
        prompt=prompt,
        generate_contextual=kwargs.pop("generate_contextual", AsyncMock(return_value=reply)),
        **kwargs,
    )


async def observe(
    chat, identifier, prompt=SECRET, *, actor=OWNER, scope=PRIVATE, fuse=None, turns=6
):
    event = request(LiveRepository(chat), identifier, owner=actor, scope=scope)
    return await chat.memory.prepare(
        actor,
        scope,
        prompt,
        turns=turns,
        request_event=event,
        run_id=chat.run_id,
        fuse=fuse,
    )


async def quoted_turns(chat):
    assert await say(chat, "secret-source", "我喜欢喝" + SECRET) == "收到。"
    memory_id = next(
        row["id"] for row in rows(chat.store, "memories") if row["source_event"] == "secret-source"
    )

    async def quote(context):
        assert memory_id in facts(context)
        return "你喜欢喝" + SECRET + "。"

    assert (
        await say(chat, "quote-only-turn", "请再说一遍我的饮品偏好", generate_contextual=quote)
        == "你喜欢喝" + SECRET + "。"
    )
    assert not any(row["source_event"] == "quote-only-turn" for row in rows(chat.store, "memories"))
    return memory_id


async def test_default_off_and_multi_turn_enable_disable_keep_real_dialogue(chat, monkeypatch):
    assert chat.settings.memory_fusion_enabled is Settings().memory_fusion_enabled is False
    await say(chat, "name", "我叫林澈")
    await say(chat, "tea", "我喜欢喝" + SECRET)
    seen = []

    async def inspect(context):
        seen.append(context)
        assert SECRET in context.memory_prompt
        return "这是合成观察的回答。"

    candidates = AsyncMock(wraps=chat.memory.candidates)
    monkeypatch.setattr(chat.memory, "candidates", candidates)
    for index, enabled in enumerate((False, True, False)):
        chat.settings.memory_fusion_enabled = enabled
        assert (
            await say(chat, f"turn-{index}", "我的饮品偏好", generate_contextual=inspect)
            == "这是合成观察的回答。"
        )
        assert seen[-1].retrieval["status"] == ("fused" if enabled else "legacy")
        assert "我叫林澈" in retained(seen[-1])
    assert candidates.await_count == 1
    assert len(rows(chat.store, "dialogue")) == 5
    assert len(rows(chat.store, "memories")) == 2


async def test_same_person_cross_group_identity_keeps_scopes_and_other_people_separate(chat):
    chat.settings.memory_fusion_enabled = True
    await say(chat, "group-name", "我叫林澈", scope=GROUP)
    await say(chat, "elsewhere-name", "我叫林澈", scope=ELSEWHERE)
    await say(chat, "private-secret", "我喜欢喝" + SECRET)
    await say(chat, "group-colour", "我喜欢靛蓝色", scope=GROUP)
    await say(chat, "elsewhere-colour", "我喜欢琥珀黄色", scope=ELSEWHERE)
    await say(chat, "other-name", "我叫林澈", actor=OTHER, scope=GROUP)
    assert {row["id"] for row in rows(chat.store, "persons")} == {OWNER, OTHER}
    for index, scope in enumerate((GROUP, ELSEWHERE)):
        context = await observe(chat, f"identity-{index}", "我是谁", scope=scope)
        assert len(context.memories) == 1
        assert context.memories[0]["source_event"] == (
            "group-name" if scope == GROUP else "elsewhere-name"
        )
        scoped = await observe(chat, f"scoped-{index}", "我的偏好", scope=scope)
        assert SECRET not in scoped.memory_prompt + retained(scoped)
        assert ("靛蓝色" in scoped.memory_prompt) is (scope == GROUP)
        assert ("琥珀黄色" in scoped.memory_prompt) is (scope == ELSEWHERE)
    other = await observe(chat, "other-identity", "我是谁", actor=OTHER, scope=GROUP)
    assert {item["source_event"] for item in other.memories} == {"other-name"}
    assert "靛蓝色" not in other.memory_prompt + retained(other)


async def test_confirmed_preference_update_never_recalls_the_superseded_value(chat):
    chat.settings.memory_fusion_enabled = True
    await say(chat, "old-tea", "我喜欢喝乌龙茶")
    repository = LiveRepository(chat)
    old = next(row for row in repository.rows("memories") if row["source_event"] == "old-tea")
    claim = await candidate(
        repository, "我可能现在喜欢喝咖啡", identifier="uncertain-coffee", key="preference:饮品"
    )
    pending = await observe(chat, "pending-read", "我的饮品偏好")
    assert old["id"] in facts(pending)
    assert all("咖啡" not in item["content"] for item in pending.memories)
    result = await confirm(
        repository, claim, identifier="confirmed-coffee", statement="我现在喜欢喝咖啡"
    )
    assert result["status"] == "confirmed" and result["memory_id"] == old["id"]
    for index, enabled in enumerate((True, False, True)):
        chat.settings.memory_fusion_enabled = enabled
        context = await observe(chat, f"updated-{index}", "我的饮品偏好")
        assert "我现在喜欢喝咖啡" in context.memory_prompt
        assert "乌龙茶" not in context.memory_prompt + retained(context)
    revisions = repository.revisions(old["id"])
    assert [row["status"] for row in revisions] == ["superseded", "current"]


async def test_extra_prepare_and_validation_do_not_reapply_real_social_or_growth_changes(chat):
    chat.settings.memory_fusion_enabled = True
    await say(chat, "friendly", "谢谢你认真帮助我")
    social = rows(chat.store, "social_events")
    assert len(social) == 1 and social[0]["event_id"] == "friendly"
    assert social[0]["kind"] != "neutral" and social[0]["memory_id"]
    relationship = await chat.social.relationship(OWNER)
    assert [event.event_id for event in relationship.history] == ["friendly"]
    active = request(LiveRepository(chat), "read-only-growth")
    before = database(chat.store)
    for enabled in (True, False, True):
        context = await chat.memory.prepare(
            OWNER,
            PRIVATE,
            "近期经历 帮助",
            request_event=active,
            run_id=chat.run_id,
            fuse=enabled,
        )
        assert await chat.memory.context_valid(OWNER, PRIVATE, context)
        assert await chat.memory.context_valid(OWNER, PRIVATE, context)
    assert database(chat.store) == before
    assert await chat.social.relationship(OWNER) == relationship


async def test_private_delete_clears_quoted_history_and_long_term_recall(chat):
    chat.settings.memory_fusion_enabled = True
    memory_id = await quoted_turns(chat)
    assert SECRET in retained(await observe(chat, "before-delete"))
    assert await chat.memory.delete(OWNER, PRIVATE, memory_id)
    assert rows(chat.store, "dialogue") == []
    for index, enabled in enumerate((True, False)):
        context = await observe(chat, f"deleted-{index}", fuse=enabled)
        assert context.memories == [] and context.history == []
        assert SECRET not in context.memory_prompt
    with chat.store._connect() as conn:
        integrity_check(conn)


async def test_shared_revocation_blocks_group_quotes_and_keeps_private_permission(chat):
    chat.settings.memory_fusion_enabled = True
    await say(chat, "private-tea", "我喜欢喝" + SECRET)
    memory_id = rows(chat.store, "memories")[0]["id"]
    assert await chat.memory.share(OWNER, PRIVATE, memory_id) == memory_id

    async def quote(context):
        assert memory_id in facts(context)
        return SECRET + "是你共享的饮品偏好。"

    await say(chat, "group-quote", "我的饮品偏好", scope=GROUP, generate_contextual=quote)
    assert SECRET in retained(await observe(chat, "before-revoke", scope=GROUP))
    assert await chat.memory.share(OWNER, GROUP, memory_id, revoke=True) == memory_id
    # Permission withdrawal is not physical privacy deletion: the retained
    # original quote must fail the live history gate on both retrieval paths.
    assert any(row["event_id"] == "group-quote" for row in rows(chat.store, "dialogue"))
    for index, enabled in enumerate((True, False)):
        context = await observe(chat, f"revoked-{index}", scope=GROUP, fuse=enabled)
        assert context.memories == [] and context.history == []
        assert SECRET not in context.memory_prompt
        private = await observe(chat, f"still-private-{index}", fuse=enabled)
        assert facts(private) == {memory_id}
        other = await observe(chat, f"still-other-{index}", actor=OTHER, scope=GROUP, fuse=enabled)
        assert other.memories == []


async def test_restart_preserves_facts_and_history_without_enabling_the_default(chat):
    chat.settings.memory_fusion_enabled = True
    await say(chat, "restart-tea", "我喜欢喝" + SECRET)
    await say(chat, "restart-neutral", "这一轮用于保留历史", reply="重启后仍然保留。")
    before = await observe(chat, "before-restart")
    memories, history = before.memories, before.history
    stored = rows(chat.store, "memories")
    dialogue = rows(chat.store, "dialogue")
    await chat.close()
    restarted = ChatService(Settings(autonomy_enabled=False), Storage(chat.store.path))
    await restarted.start()
    try:
        assert restarted.settings.memory_fusion_enabled is False
        assert rows(restarted.store, "memories") == stored
        assert rows(restarted.store, "dialogue") == dialogue
        after = await observe(restarted, "after-restart")
        assert after.retrieval["status"] == "legacy"
        assert after.memories == memories and after.history == history
        assert "重启后仍然保留。" in retained(after)
    finally:
        await restarted.close()


async def test_explicit_rollback_reads_leave_every_persistent_table_unchanged(chat):
    chat.settings.memory_fusion_enabled = True
    await say(chat, "rollback-tea", "我喜欢喝" + SECRET)
    event = request(LiveRepository(chat), "rollback-read")
    before = database(chat.store)
    contexts = []
    for enabled in (True, False, True, False):
        contexts.append(
            await chat.memory.prepare(
                OWNER, PRIVATE, SECRET, request_event=event, run_id=chat.run_id, fuse=enabled
            )
        )
        assert await chat.memory.context_valid(OWNER, PRIVATE, contexts[-1])
    assert [item.retrieval["status"] for item in contexts] == ["fused", "legacy"] * 2
    assert all(facts(item) == facts(contexts[0]) for item in contexts)
    assert database(chat.store) == before
    with chat.store._connect() as conn:
        integrity_check(conn)


@pytest.mark.parametrize("failure", [RuntimeError("synthetic query failure"), TimeoutError()])
async def test_candidate_failure_falls_back_empty_preserving_legal_history(
    chat, monkeypatch, failure
):
    chat.settings.memory_fusion_enabled = True
    await LiveRepository(chat).put("failure-tea", "我喜欢喝" + SECRET)
    await say(chat, "legal-history", "保留的问题", reply="保留的回答")
    event = request(LiveRepository(chat), "failed-query")
    before = database(chat.store)
    monkeypatch.setattr(chat.memory, "candidates", AsyncMock(side_effect=failure))
    context = await chat.memory.prepare(
        OWNER, PRIVATE, SECRET, request_event=event, run_id=chat.run_id
    )
    assert context.retrieval["status"] == "fallback_empty"
    assert context.memories == [] and context.retrieval["items"] == []
    assert SECRET not in context.memory_prompt
    assert context.history == [
        {"role": "user", "content": "保留的问题"},
        {"role": "assistant", "content": "保留的回答"},
    ]
    assert await chat.memory.context_valid(OWNER, PRIVATE, context)
    assert database(chat.store) == before


async def test_async_candidate_deadline_cancels_query_and_allows_empty_fallback(chat, monkeypatch):
    from nianqing import memory_candidates, memory_fusion

    chat.settings.memory_fusion_enabled = True
    await LiveRepository(chat).put("deadline-tea", "我喜欢喝" + SECRET)
    await say(chat, "deadline-history", "合法历史问题", reply="合法历史回答")
    cancelled = asyncio.Event()
    worker_finished = asyncio.Event()
    release = threading.Event()
    loop = asyncio.get_running_loop()
    original_search = memory_candidates.search
    original_candidates = chat.memory.candidates
    late_reports = []

    def delayed_search(*args, **kwargs):
        try:
            report = original_search(*args, **kwargs)
            late_reports.append(report)
            if not release.wait(timeout=2):
                raise AssertionError("synthetic read worker was not released")
            return report
        finally:
            loop.call_soon_threadsafe(worker_finished.set)

    async def delayed(*args, **kwargs):
        try:
            return await original_candidates(*args, **kwargs)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    monkeypatch.setattr(memory_fusion, "MAX_SECONDS", 0.03)
    monkeypatch.setattr(memory_candidates, "search", delayed_search)
    monkeypatch.setattr(chat.memory, "candidates", delayed)
    observed = []

    async def answer(context):
        observed.append(context)
        assert context.retrieval["status"] == "fallback_empty"
        assert context.retrieval["reason"] == "candidate_timeout"
        assert context.memories == [] and SECRET not in context.memory_prompt
        assert "合法历史回答" in retained(context)
        return "候选超时后的合成回答。"

    started = monotonic()
    try:
        result = await asyncio.wait_for(
            say(chat, "deadline-query", SECRET, generate_contextual=answer), timeout=2
        )
        assert result == "候选超时后的合成回答。"
        assert cancelled.is_set() and monotonic() - started < 2
        assert len(observed) == 1
        assert late_reports and late_reports[0]["items"]
        assert not worker_finished.is_set()
        before_late_return = database(chat.store)
        release.set()
        await asyncio.wait_for(worker_finished.wait(), timeout=2)
        assert observed[0].retrieval["status"] == "fallback_empty"
        assert observed[0].memories == [] and SECRET not in observed[0].memory_prompt
        assert database(chat.store) == before_late_return
        event = next(row for row in rows(chat.store, "events") if row["id"] == "deadline-query")
        assert event["status"] == "generated"
    finally:
        release.set()
        await asyncio.wait_for(worker_finished.wait(), timeout=2)


async def test_external_cancellation_propagates_without_generation_or_new_derived_state(
    chat, monkeypatch
):
    chat.settings.memory_fusion_enabled = True
    await LiveRepository(chat).put("cancel-tea", "我喜欢喝" + SECRET)
    entered, cancelled = asyncio.Event(), asyncio.Event()

    async def delayed(*args, **kwargs):
        entered.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise

    monkeypatch.setattr(chat.memory, "candidates", delayed)
    generate = AsyncMock(return_value="不应生成")
    task = asyncio.create_task(say(chat, "cancel-query", SECRET, generate_contextual=generate))
    try:
        await asyncio.wait_for(entered.wait(), timeout=2)
        before = database(chat.store)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert cancelled.is_set()
        generate.assert_not_awaited()
        after = database(chat.store)
        for table in before.keys() - {"events", "audit"}:
            assert after[table] == before[table], table
        event = next(row for row in after["events"] if row["id"] == "cancel-query")
        assert event["status"] == "interrupted"
        assert any(row["outcome"] == "cancelled_no_replay" for row in after["audit"])
    finally:
        if not task.done():
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task


async def test_source_status_race_rejects_stale_candidates_before_model_generation(
    chat, monkeypatch
):
    chat.settings.memory_fusion_enabled = True
    await LiveRepository(chat).put("race-source", "我喜欢喝" + SECRET)
    original = chat.memory.candidates

    async def rejected(*args, **kwargs):
        report = await original(*args, **kwargs)
        with chat.store._connect() as conn:
            conn.execute("UPDATE events SET status='failed' WHERE id='race-source'")
        return report

    monkeypatch.setattr(chat.memory, "candidates", rejected)
    generate = AsyncMock(return_value="不应生成")
    before = rows(chat.store, "memories")
    result = await say(chat, "source-race", SECRET, generate_contextual=generate)
    assert "本次结果已撤回" in result
    generate.assert_not_awaited()
    assert rows(chat.store, "memories") == before
    assert rows(chat.store, "dialogue") == rows(chat.store, "social_events") == []
    event = next(row for row in rows(chat.store, "events") if row["id"] == "source-race")
    assert event["status"] == "interrupted"


async def test_permission_race_after_generation_withdraws_reply_and_never_commits_it(chat):
    chat.settings.memory_fusion_enabled = True
    await LiveRepository(chat).put("shared-source", "我喜欢喝" + SECRET)
    memory_id = rows(chat.store, "memories")[0]["id"]
    assert await chat.memory.share(OWNER, PRIVATE, memory_id) == memory_id
    seen = []

    async def withdraw(context):
        seen.append(context)
        assert facts(context) == {memory_id}
        assert await chat.memory.share(OWNER, GROUP, memory_id, revoke=True) == memory_id
        return "这条含有" + SECRET + "的回复应被撤回。"

    result = await say(
        chat, "permission-race", "谢谢你，我的饮品偏好", scope=GROUP, generate_contextual=withdraw
    )
    assert "本次结果已撤回" in result and SECRET not in result
    assert len(seen) == 1 and not await chat.memory.context_valid(OWNER, GROUP, seen[0])
    assert rows(chat.store, "dialogue") == rows(chat.store, "social_events") == []
    assert len(rows(chat.store, "memories")) == 1
    event = next(row for row in rows(chat.store, "events") if row["id"] == "permission-race")
    assert event["status"] == "interrupted"


async def test_stale_history_quote_without_new_memory_is_blocked_by_read_ledger(chat):
    """Original raw-source defect is now an explicit read-time safety assertion."""
    chat.settings.memory_fusion_enabled = True
    memory_id = await quoted_turns(chat)
    before = await observe(chat, "before-raw-rejection")
    assert memory_id in facts(before)
    assert SECRET in str(before.history)
    original = rows(chat.store, "dialogue")
    with chat.store._connect() as conn:
        conn.execute("UPDATE events SET status='failed' WHERE id='secret-source'")
    after = await observe(chat, "after-raw-rejection")
    assert after.epoch == before.epoch
    assert memory_id not in facts(after) and SECRET not in after.memory_prompt
    assert after.history == []
    assert rows(chat.store, "dialogue") == original
    assert await chat.memory.context_valid(OWNER, PRIVATE, after)
    assert not await chat.memory.context_valid(OWNER, PRIVATE, before)
    # Only model consumption is blocked here. Full deletion propagation and
    # backup reconciliation remain separate D2-B2 work.
