"""M3-A2-B controlled prepare fusion over isolated synthetic SQLite only."""

import asyncio
import copy
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from test_claim_evidence import (
    GROUP,
    OWNER,
    PRIVATE,
    Repository,
    candidate,
    confirm,
    finish,
    request,
)
from test_episode_links import decide, discover
from test_episode_memory import append, head, start
from test_event_progress import independent, metadata_only
from test_memory_candidates import about, when

from nianqing.config import Settings
from nianqing.memory import MemoryContextChanged, tokenize
from nianqing.memory_v2 import integrity_check
from nianqing.memory_versions import before_update, capture
from nianqing.social import SocialService
from nianqing.vision import VisionService, VisualGuess

OTHER = "qq:fusion-other"
GOLD = json.loads((Path(__file__).parent / "fixtures/memory_candidates_gold.json").read_text())


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "memory-fusion.sqlite3")


async def prepare(
    repository,
    text="",
    identifier="fusion",
    *,
    owner=OWNER,
    scope=PRIVATE,
    **kwargs,
):
    """Keep the real request processing throughout the context's lifetime."""
    event = request(repository, identifier, owner=owner, scope=scope)
    return await repository.memory.prepare(
        owner,
        scope,
        text,
        request_event=event,
        run_id=repository.run,
        fuse=True,
        turns=kwargs.pop("turns", 0),
        **kwargs,
    )


def fact_ids(context):
    return {item["id"] for item in context.memories}


def retrieved_ids(context):
    return {item["memory_id"] for item in context.retrieval["items"]}


def selected(context, memory_id):
    return next(item for item in context.retrieval["items"] if item["memory_id"] == memory_id)


def event(context, episode_id):
    return next(item for item in context.retrieval["events"] if item["episode_id"] == episode_id)


def gold_fact(alias, index=-1):
    return [item for item in GOLD["facts"] if item["alias"] == alias][index]


async def retained_history(repository):
    repository.source("retained-turn")
    context = await repository.memory.prepare(OWNER, PRIVATE, "保留的问题", turns=0)
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    assert await repository.memory.commit_turn(
        OWNER,
        PRIVATE,
        "retained-turn",
        "保留的问题",
        "保留的回答",
        [],
        context.epoch,
        context=context,
    )


def assert_empty_fallback(context):
    assert context.retrieval["status"] == "fallback_empty"
    assert context.memories == []
    assert context.retrieval["items"] == context.retrieval["events"] == []
    assert "紫晶山茶" not in context.memory_prompt
    assert context.history == [
        {"role": "user", "content": "保留的问题"},
        {"role": "assistant", "content": "保留的回答"},
    ]


async def test_default_disabled_and_explicit_false_preserve_legacy_prepare(repository, monkeypatch):
    memory_id = await repository.put("tea", "我喜欢紫晶山茶")
    probe = AsyncMock(side_effect=AssertionError("disabled fusion queried candidates"))
    monkeypatch.setattr(repository.memory, "candidates", probe)
    legacy = await repository.memory.prepare(OWNER, PRIVATE, "紫晶山茶", turns=0)
    explicit = await repository.memory.prepare(OWNER, PRIVATE, "紫晶山茶", turns=0, fuse=False)
    assert fact_ids(legacy) == fact_ids(explicit) == {memory_id}
    assert legacy.memory_prompt == explicit.memory_prompt
    assert legacy.retrieval["status"] == explicit.retrieval["status"] == "legacy"
    probe.assert_not_awaited()
    assert Settings().memory_fusion_enabled is False


async def test_config_enabled_uses_fusion_and_explicit_false_restores_legacy(repository):
    person = await repository.put("name", "我叫林澈", key="name", kind="person")
    repository.memory.settings = Settings(memory_fusion_enabled=True)
    current = request(repository, "enabled")
    fused = await repository.memory.prepare(
        OWNER, PRIVATE, "我是谁", turns=0, request_event=current, run_id=repository.run
    )
    assert fused.retrieval["status"] == "fused" and person in fact_ids(fused)
    legacy = await repository.memory.prepare(OWNER, PRIVATE, "我是谁", turns=0, fuse=False)
    assert legacy.retrieval["status"] == "legacy" and person not in fact_ids(legacy)
    repository.memory.settings.memory_fusion_enabled = False
    assert not await repository.memory.context_valid(OWNER, PRIVATE, fused)


async def test_fusion_requires_matching_real_active_processing_request(repository):
    await repository.put("secret", "我喜欢紫晶山茶")
    invalid = [
        ("missing", repository.run),
        (request(repository, "wrong-actor", owner=OTHER), repository.run),
        (request(repository, "wrong-scope", scope=GROUP), repository.run),
        (request(repository, "wrong-run"), "not-the-run"),
        (repository.source("completed"), repository.run),
    ]
    for request_event, run_id in invalid:
        with pytest.raises(MemoryContextChanged):
            await repository.memory.prepare(
                OWNER,
                PRIVATE,
                "紫晶山茶",
                turns=0,
                fuse=True,
                request_event=request_event,
                run_id=run_id,
            )
    pending = request(repository, "stopped")
    repository.store._stop(repository.run)
    with pytest.raises(MemoryContextChanged):
        await repository.memory.prepare(
            OWNER, PRIVATE, "紫晶山茶", fuse=True, request_event=pending, run_id=repository.run
        )


async def test_narrow_self_profile_route_adds_person_and_exact_about_person(
    repository, monkeypatch
):
    person = await repository.put("name", "我叫林澈", key="name", kind="person")
    linked = await repository.put("interest", "我喜欢天文", key="interest")
    unrelated = await repository.put("unrelated", "我喜欢音乐", key="music")
    about(repository, linked)
    await repository.put("other-name", "我叫林澈", key="name", kind="person", owner=OTHER)
    calls = AsyncMock(wraps=repository.memory.candidates)
    monkeypatch.setattr(repository.memory, "candidates", calls)
    for index, prompt in enumerate(("我是谁", "我的个人资料")):
        context = await prepare(repository, prompt, identifier=f"person-{index}")
        assert fact_ids(context) == {person, linked}
        assert unrelated not in retrieved_ids(context)
        assert calls.await_args.kwargs["query"] == ""
        assert calls.await_args.kwargs["person_id"] == OWNER
    assert (await repository.memory.prepare(OWNER, PRIVATE, "我是谁", turns=0)).memories == []


async def test_full_iso_day_route_finds_actual_time_without_keyword_filling(
    repository, monkeypatch
):
    dated = await repository.put("dated", "我完成蓝鲸项目", key="dated")
    when(repository, dated, "2026-11-05")
    unrelated = await repository.put(
        "keyword-decoy", "我提到2026-11-05但没有报告事件日期", key="decoy"
    )
    when(repository, unrelated, "2026-11-06")
    unknown = await repository.put("unknown", "我完成白鹭项目", key="unknown")
    calls = AsyncMock(wraps=repository.memory.candidates)
    monkeypatch.setattr(repository.memory, "candidates", calls)
    context = await prepare(repository, "2026-11-05发生了什么")
    assert retrieved_ids(context) == {dated}
    assert not {unrelated, unknown} & retrieved_ids(context)
    assert calls.await_args.kwargs["query"] == ""
    assert calls.await_args.kwargs["since"] == calls.await_args.kwargs["until"] == "2026-11-05"
    assert selected(context, dated)["event_time"] == {
        "value": "2026-11-05",
        "precision": "day",
        "basis": "reported",
    }


async def test_iso_range_and_instant_routes_are_inclusive_and_do_not_invent_dates(repository):
    first = await repository.put("first", "我记录蓝鲸", key="first")
    second = await repository.put("second", "我记录白鹭", key="second")
    instant = await repository.put("instant", "我记录海豚", key="instant")
    when(repository, first, "2026-11-05")
    when(repository, second, "2026-11-06")
    when(repository, instant, "2026-11-10T02:00:00+00:00")
    interval = await prepare(repository, "2026-11-05到2026-11-06期间", identifier="range")
    assert retrieved_ids(interval) == {first, second}
    exact = await prepare(repository, "2026-11-10T10:00:00+08:00", identifier="instant-query")
    assert retrieved_ids(exact) == {instant}


async def test_explicit_event_route_keeps_same_topic_events_separate_and_plain(
    repository, monkeypatch
):
    first = await start(repository, "first-exam", topic="英语考试", when="2026-11-01")
    second = await start(repository, "second-exam", topic="英语考试", when="2026-11-02")
    result = await append(
        repository, first["episode_id"], "first-result", "我的考试成绩是90分", kind="result"
    )
    await append(
        repository, second["episode_id"], "second-result", "我的考试成绩是88分", kind="result"
    )
    calls = AsyncMock(wraps=repository.memory.candidates)
    monkeypatch.setattr(repository.memory, "candidates", calls)
    context = await prepare(repository, f"事件 {first['episode_id']} 英语考试")
    assert first["step_id"] in retrieved_ids(context) and result["step_id"] in retrieved_ids(
        context
    )
    assert second["step_id"] not in retrieved_ids(context)
    assert {item["episode_id"] for item in context.retrieval["events"]} == {first["episode_id"]}
    assert calls.await_args.kwargs["query"] == ""
    assert tuple(calls.await_args.kwargs["episode_ids"]) == (first["episode_id"],)
    assert not fact_ids(context) & {first["episode_id"], first["step_id"], result["step_id"]}
    assert selected(context, result["step_id"])["snippet"] in {None, "我的考试成绩是90分"}
    metadata_only(context.retrieval["events"])
    assert '"statement"' not in context.memory_prompt


async def test_relative_time_ambiguous_events_and_other_people_never_get_guessed_routes(
    repository, monkeypatch
):
    await start(repository, "first", topic="考试")
    await start(repository, "second", topic="考试")
    calls = AsyncMock(wraps=repository.memory.candidates)
    monkeypatch.setattr(repository.memory, "candidates", calls)
    for index, prompt in enumerate(
        ("上周发生了什么", "那次考试怎么样", "小林是谁", "2026年11月发生了什么")
    ):
        await prepare(repository, prompt, identifier=f"no-guess-{index}")
        # The bounded keyword route may remove conversational stop words;
        # it must not invent a person, event or calendar selector.
        assert calls.await_args.kwargs["query"]
        options = calls.await_args.kwargs
        assert options.get("person_id") is None and not options.get("episode_ids")
        assert options.get("since") is options.get("until") is None


async def test_unrelated_question_never_fills_with_recent_memories(repository):
    await repository.put("tea", "我喜欢紫晶山茶")
    for index, prompt in enumerate(("量子纠缠", "", "？")):
        context = await prepare(repository, prompt, identifier=f"unrelated-{index}")
        assert context.memories == [] and context.retrieval["items"] == []
        assert "紫晶山茶" not in context.memory_prompt


async def test_shared_current_fact_keeps_legacy_access_without_private_history(repository):
    memory_id = await repository.put("old", "我喜欢紫晶旧饮料")
    await repository.put("current", "我喜欢紫晶山茶")
    assert await repository.memory.share(OWNER, PRIVATE, memory_id) == memory_id
    context = await prepare(repository, "紫晶山茶 紫晶旧饮料", scope=GROUP)
    assert fact_ids(context) == {memory_id}
    assert "紫晶旧饮料" not in context.memory_prompt
    assert (
        await prepare(repository, "紫晶山茶", owner=OTHER, scope=GROUP, identifier="other")
    ).memories == []
    assert await repository.memory.share(OWNER, GROUP, memory_id, revoke=True) == memory_id
    assert not await repository.memory.context_valid(OWNER, GROUP, context)
    assert (await prepare(repository, "紫晶山茶", scope=GROUP, identifier="revoked")).memories == []


async def test_owner_scope_deleted_and_revoked_sources_stay_isolated_after_restart(repository):
    own = await repository.put("own", "我喜欢紫晶山茶", key="own")
    await repository.put("group", "我喜欢紫晶山茶", key="group", scope=GROUP)
    await repository.put("other", "我喜欢紫晶山茶", key="other", owner=OTHER)
    deleted = await repository.put("deleted", "我喜欢紫晶山茶和银杏", key="deleted")
    revoked = await repository.put("revoked", "我喜欢紫晶山茶和白鹭", key="revoked")
    assert await repository.memory.delete(OWNER, PRIVATE, deleted)
    assert await repository.memory.revoke_source(OWNER, PRIVATE, revoked)
    repository.store._stop(repository.run)
    reopened = Repository(repository.store.path)
    context = await prepare(reopened, "紫晶山茶", identifier="reopened")
    assert fact_ids(context) == retrieved_ids(context) == {own}
    assert not {deleted, revoked} & retrieved_ids(context)
    with reopened.store._connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
        integrity_check(conn)


async def test_fused_limit_is_shared_bounded_and_deduplicated(repository):
    for index in range(24):
        await repository.put(
            f"tea-{index}", f"我喜欢紫晶山茶第{index}种", key=f"preference:紫晶山茶:{index}"
        )
    repository.memory.settings = Settings(memory_fusion_max_chars=12000)
    context = await prepare(repository, "紫晶山茶", limit=99)
    items = context.retrieval["items"]
    assert 0 < len(items) <= 20
    assert len({(item["memory_id"], item["revision_id"]) for item in items}) == len(items)
    assert len(context.memories) <= 20
    small = await prepare(repository, "紫晶山茶", limit=2, identifier="small-limit")
    assert len(small.retrieval["items"]) <= 2 and len(small.memories) <= 2
    assert small.retrieval["truncated"] is True


async def test_fusion_never_returns_superseded_body_through_legacy_slot_matching(repository):
    memory_id = await repository.put("old", gold_fact("drink", 0)["content"])
    old_revision = head(repository, memory_id)
    await repository.put("current", gold_fact("drink")["content"])
    context = await prepare(repository, "饮品 nqgoldoldtea nqgoldnewcoffee")
    assert fact_ids(context) == {memory_id}
    assert (
        "nqgoldnewcoffee" in context.memory_prompt and "nqgoldoldtea" not in context.memory_prompt
    )
    assert (
        selected(context, memory_id)["revision_id"] == head(repository, memory_id) != old_revision
    )
    assert selected(context, memory_id)["revision_status"] == "current"
    item = selected(context, memory_id)
    assert {
        "memory_id",
        "revision_id",
        "status",
        "snippet",
        "role",
        "eligible",
        "supports_current",
        "conflict",
        "pending",
        "gap",
        "coverage",
        "truncated",
        "event_time",
    } <= item.keys()
    assert item["epistemic"] == "reported" and item["source_kind"] == "user_direct"
    assert 0 < len(item["snippet"]) <= 240
    assert all(char.isprintable() or char in "\n\t" for char in item["snippet"])


async def test_score_conflict_never_reenters_fact_prompt_from_legacy_recall(repository):
    root = await start(repository, topic="考试", when="2026-11-01")
    reported = await append(
        repository, root["episode_id"], "score90", "我的考试成绩公布了，得了90分", kind="result"
    )
    linked, _ = await independent(
        repository, root["episode_id"], gold_fact("linked_result")["content"], "score88"
    )
    for index, prompt in enumerate(("成绩 88", f"事件 {root['episode_id']}")):
        context = await prepare(repository, prompt, identifier=f"conflict-{index}")
        assert not {reported["step_id"], linked} & fact_ids(context)
        for memory_id in (reported["step_id"], linked):
            item = selected(context, memory_id)
            assert item["conflict"] is True and item["status"] == "conflict"
            assert item["supports_current"] is False and item["snippet"] is None
        progress = event(context, root["episode_id"])
        assert progress["result_status"] == "conflict" and progress["current_state"] == "unknown"
        assert "conflict" in context.memory_prompt
        assert "我的考试成绩公布了，得了90分" not in context.memory_prompt
        assert gold_fact("linked_result")["content"] not in context.memory_prompt


async def test_pending_claim_is_retained_as_metadata_without_a_fact_snippet(repository):
    claim = await candidate(repository, gold_fact("pending")["content"], key="training")
    context = await prepare(repository, "nqgoldpending")
    item = selected(context, claim)
    assert item["status"] == "pending" and item["pending"] is True
    assert item["snippet"] is None and item["eligible"] is item["supports_current"] is False
    assert claim not in fact_ids(context)
    assert gold_fact("pending")["content"] not in context.memory_prompt
    assert "pending" in context.memory_prompt


async def test_possible_membership_stays_pending_and_does_not_speak_as_current_progress(repository):
    root = await start(repository, topic="英语考试")
    memory_id, _ = await independent(
        repository, root["episode_id"], "我参加的英语考试已经结束了", confirm=False
    )
    context = await prepare(repository, f"事件 {root['episode_id']}")
    item = selected(context, memory_id)
    assert item["pending"] is True and item["snippet"] is None
    assert item["eligible"] is item["supports_current"] is False
    assert memory_id not in fact_ids(context)
    assert event(context, root["episode_id"])["current_state"] == "planned"
    assert "我参加的英语考试已经结束了" not in context.memory_prompt


async def test_gap_coverage_and_unknown_time_survive_as_metadata_without_reconstructing_fact(
    repository,
):
    root = await start(repository, topic="考试")
    result = await append(
        repository, root["episode_id"], "score", "我的考试成绩是90分", kind="result"
    )
    assert await repository.memory.delete(OWNER, PRIVATE, result["step_id"])
    context = await prepare(repository, f"事件 {root['episode_id']}")
    progress = event(context, root["episode_id"])
    assert progress["current_state"] == "unknown" and progress["state_basis"] == "evidence_gap"
    assert progress["coverage"] == "current_accessible_evidence_only"
    assert any(item["gap"] for item in context.retrieval["items"])
    item = selected(context, root["step_id"])
    assert item["event_time"] == {"value": None, "precision": "unknown", "basis": "unknown"}
    assert result["step_id"] not in fact_ids(context) and "90分" not in context.memory_prompt
    metadata_only(context.retrieval["events"])


async def test_c2_support_withdrawal_invalidates_context_without_an_epoch_change(repository):
    claim = await candidate(repository)
    memory_id = (await confirm(repository, claim))["memory_id"]
    finish(repository, "confirm")
    context = await prepare(repository, "上海")
    assert memory_id in fact_ids(context)
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE memory_associations SET status='withdrawn' "
            "WHERE relation_type='supports' AND target_revision=?",
            (head(repository, memory_id),),
        )
        assert repository.memory._epoch(conn, OWNER) == context.epoch
    assert not await repository.memory.context_valid(OWNER, PRIVATE, context)
    after = await prepare(repository, "上海", identifier="after-support-withdrawal")
    assert memory_id not in fact_ids(after) and "我现在住在上海" not in after.memory_prompt


async def test_c3_membership_edge_change_invalidates_context_without_an_epoch_change(repository):
    root = await start(repository, topic="英语考试")
    memory_id, _ = await independent(repository, root["episode_id"], "我参加的英语考试已经结束了")
    context = await prepare(repository, f"事件 {root['episode_id']}")
    assert selected(context, memory_id)["supports_current"] is True
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE memory_associations SET status='withdrawn' "
            "WHERE relation_type='co_occurs' AND target_revision=?",
            (head(repository, memory_id),),
        )
        assert repository.memory._epoch(conn, OWNER) == context.epoch
    assert not await repository.memory.context_valid(OWNER, PRIVATE, context)


async def test_new_event_conflict_invalidates_existing_context_even_without_an_epoch_change(
    repository,
):
    root = await start(repository, topic="考试")
    await append(repository, root["episode_id"], "ninety", "我的考试成绩是90分", kind="result")
    context = await prepare(repository, f"事件 {root['episode_id']}")
    await append(
        repository, root["episode_id"], "eighty-eight", "我的考试成绩是88分", kind="result"
    )
    with repository.store._connect() as conn:
        assert repository.memory._epoch(conn, OWNER) == context.epoch
    assert not await repository.memory.context_valid(OWNER, PRIVATE, context)


async def test_source_and_exact_version_changes_invalidate_fused_context_without_epoch(repository):
    memory_id = await repository.put("tea", "我喜欢紫晶山茶")
    before = await prepare(repository, "紫晶山茶", identifier="source-before")
    with repository.store._connect() as conn:
        conn.execute("UPDATE events SET status='model_failed' WHERE id='tea'")
        assert repository.memory._epoch(conn, OWNER) == before.epoch
    assert not await repository.memory.context_valid(OWNER, PRIVATE, before)
    with repository.store._connect() as conn:
        conn.execute("UPDATE events SET status='generated' WHERE id='tea'")
    current = await prepare(repository, "紫晶山茶", identifier="head-before")
    repository.source("new-source")
    with repository.store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        before_update(conn, memory_id)
        text = "我喜欢白开水"
        conn.execute(
            "UPDATE memories SET content=?,evidence=?,tokens=?,source_event='new-source' WHERE id=?",
            (text, text, tokenize(text), memory_id),
        )
        capture(conn, memory_id, writer="memory.commit_turn", source_kind="user_direct")
        assert repository.memory._epoch(conn, OWNER) == current.epoch
    assert not await repository.memory.context_valid(OWNER, PRIVATE, current)


async def test_candidate_exceptions_and_malformed_reports_fail_to_empty_long_term_memory(
    repository, monkeypatch
):
    await repository.put("tea", "我喜欢紫晶山茶")
    await retained_history(repository)
    real = repository.memory.candidates
    for index, bad in enumerate(
        (RuntimeError("synthetic failure"), None, {}, {"status": "available", "items": "bad"})
    ):
        mock = (
            AsyncMock(side_effect=bad)
            if isinstance(bad, Exception)
            else AsyncMock(return_value=bad)
        )
        monkeypatch.setattr(repository.memory, "candidates", mock)
        context = await prepare(repository, "紫晶山茶", identifier=f"bad-{index}", turns=6)
        assert_empty_fallback(context)
        assert await repository.memory.context_valid(OWNER, PRIVATE, context)
    monkeypatch.setattr(repository.memory, "candidates", real)


async def test_forged_candidate_body_and_false_epoch_cannot_restore_legacy_facts(
    repository, monkeypatch
):
    await repository.put("tea", "我喜欢紫晶山茶")
    await retained_history(repository)
    real = repository.memory.candidates
    for index, change in enumerate(("snippet", "status", "epoch")):

        async def corrupt(*args, field=change, **kwargs):
            report = copy.deepcopy(await real(*args, **kwargs))
            if field == "epoch":
                report["epoch"] += 1
            else:
                report["items"][0][field] = "伪造的已确认内容"
            return report

        monkeypatch.setattr(repository.memory, "candidates", corrupt)
        context = await prepare(repository, "紫晶山茶", identifier=f"forged-{index}", turns=6)
        assert_empty_fallback(context)
        assert "伪造" not in context.memory_prompt


async def test_actual_stale_or_finished_request_is_never_swallowed_as_technical_fallback(
    repository, monkeypatch
):
    await repository.put("tea", "我喜欢紫晶山茶")
    real = repository.memory.candidates

    async def stale(*args, **kwargs):
        report = await real(*args, **kwargs)
        return {**report, "status": "stale", "items": [], "events": []}

    monkeypatch.setattr(repository.memory, "candidates", stale)
    with pytest.raises(MemoryContextChanged):
        await prepare(repository, "紫晶山茶", identifier="stale")

    async def completed(*args, **kwargs):
        report = await real(*args, **kwargs)
        finish(repository, kwargs["request_event"])
        return report

    monkeypatch.setattr(repository.memory, "candidates", completed)
    with pytest.raises(MemoryContextChanged):
        await prepare(repository, "紫晶山茶", identifier="completed-during-read")


async def test_cancellation_from_candidate_retrieval_propagates(repository, monkeypatch):
    monkeypatch.setattr(
        repository.memory, "candidates", AsyncMock(side_effect=asyncio.CancelledError)
    )
    with pytest.raises(asyncio.CancelledError):
        await prepare(repository, "紫晶山茶")


async def test_default_and_configured_fusion_character_budgets_include_rendered_metadata(
    repository,
):
    for index in range(20):
        await repository.put(
            f"long-{index}", f"我喜欢紫晶山茶第{index}种" + "清香" * 300, key=f"long:{index}"
        )
    context = await prepare(repository, "紫晶山茶", limit=20)
    assert len(context.memory_prompt) <= 4000
    assert context.retrieval["truncated"] is True
    repository.memory.settings = Settings(memory_fusion_max_chars=1200)
    shorter = await prepare(repository, "紫晶山茶", identifier="short-budget", limit=20)
    assert len(shorter.memory_prompt) <= 1200
    assert shorter.retrieval["truncated"] is True
    assert len(shorter.retrieval["items"]) <= len(context.retrieval["items"])


async def test_generic_media_and_media_derived_records_are_rejected_even_when_media_enabled(
    repository,
):
    settings = Settings()
    settings.tools.enabled = settings.vision.enabled = True
    settings.tools.allowed_names = ["vision.analyze"]
    settings.tools.allowed_scopes = [PRIVATE]
    repository.memory.settings = settings
    plain = await repository.put("plain", "我喜欢紫晶山茶", key="plain")
    derived = await repository.put("derived", "我喜欢紫晶山茶和天文", key="derived")
    source = repository.source("vision")
    digest = "b" * 64
    with repository.store._connect() as conn:
        VisionService.persist(
            conn,
            {
                "event_id": source,
                "actor": OWNER,
                "scope": PRIVATE,
                "provider_id": "synthetic-vision",
                "local": True,
                "guess": VisualGuess(summary="紫晶山茶", confidence=0.5),
                "images": [{"sha256": digest, "source": "qq-image:sha256:" + digest}],
            },
        )
    media = next(
        item["id"] for item in repository.rows("memories") if item["source_event"] == source
    )
    with repository.store._connect() as conn:
        conn.execute("INSERT INTO memory_links VALUES(?,?)", (media, derived))
    context = await prepare(repository, "紫晶山茶")
    assert fact_ids(context) == retrieved_ids(context) == {plain}
    assert not {media, derived} & retrieved_ids(context)
    assert digest not in context.memory_prompt and "synthetic-vision" not in context.memory_prompt


async def test_fusion_reads_do_not_replay_social_growth_or_mutate_any_application_table(repository):
    memory_id = await repository.put("tea", "我喜欢紫晶山茶")
    with repository.store._connect() as conn:
        SocialService(repository.store).apply(
            conn,
            "tea",
            OWNER,
            PRIVATE,
            {
                "kind": "friendly",
                "emotion": "warmth",
                "intensity": 0.4,
                "importance": 0.4,
                "confidence": 1.0,
                "evidence": "我喜欢紫晶山茶",
            },
            memory_id,
        )
    active = request(repository, "read-only")
    with repository.store._connect() as conn:
        names = [
            item[0] for item in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        ]
    before = {name: repository.rows(name) for name in names}
    for _ in range(2):
        context = await repository.memory.prepare(
            OWNER,
            PRIVATE,
            "紫晶山茶",
            turns=0,
            fuse=True,
            request_event=active,
            run_id=repository.run,
        )
        assert memory_id in fact_ids(context)
    assert {name: repository.rows(name) for name in names} == before


async def test_original_hand_labelled_gold_relevance_survives_prepare_fusion(repository):
    """The existing manually labelled fixture remains the relevance authority."""
    aliases = {}
    scopes = {"group": GROUP, "other_group": "group:fusion-other"}
    for index, spec in enumerate(GOLD["facts"]):
        if spec.get("claim"):
            memory_id = await candidate(
                repository, spec["content"], identifier=f"gold-{index}", key=spec["key"]
            )
        else:
            memory_id = await repository.put(
                f"gold-{index}",
                spec["content"],
                key=spec["key"],
                kind=spec.get("kind", "fact"),
                owner=OTHER if spec.get("owner") else OWNER,
                scope=scopes.get(spec.get("scope"), PRIVATE),
            )
        aliases[spec["alias"]] = memory_id
        if spec.get("delete"):
            assert await repository.memory.delete(OWNER, PRIVATE, memory_id)
        if spec.get("revoke_source"):
            assert await repository.memory.revoke_source(OWNER, PRIVATE, memory_id)
    for episode in GOLD["episodes"]:
        for index, step in enumerate(episode["steps"]):
            if index == 0:
                report = await start(
                    repository,
                    step["alias"],
                    step["content"],
                    topic=episode["topic"],
                    when=step.get("when"),
                )
                aliases[episode["alias"]] = report["episode_id"]
            else:
                report = await append(
                    repository,
                    aliases[episode["alias"]],
                    step["alias"],
                    step["content"],
                    kind=step.get("kind", "progress"),
                    when=step.get("when"),
                )
            aliases[step["alias"]] = report["step_id"]
    for spec in GOLD["links"]:
        found = await discover(repository, aliases[spec["memory"]], "gold-discover")
        link = next(
            item for item in found["items"] if item["episode_id"] == aliases[spec["episode"]]
        )
        assert (await decide(repository, link, identifier="gold-link"))["status"] == "confirmed"
    repository.memory.settings = Settings(memory_fusion_max_chars=12000)
    for spec in GOLD["queries"]:
        if spec.get("include_history"):
            continue  # prepare has no historical-body opt-in.
        prompt = spec.get("query", "")
        if spec["family"] == "person":
            prompt = "我是谁"
        elif spec["family"] == "event":
            prompt = "事件 " + aliases[spec["episode_ids"][0]]
        elif spec["family"] == "time":
            prompt = (
                spec["since"]
                if spec["since"] == spec["until"]
                else f"{spec['since']}到{spec['until']}"
            )
        context = await prepare(
            repository,
            prompt,
            identifier="gold-" + spec["id"],
            scope=scopes.get(spec.get("scope"), PRIVATE),
            limit=20,
        )
        expected = {aliases[item] for item in spec["relevant"]}
        assert retrieved_ids(context) == expected, spec["id"]
        assert not {aliases[item] for item in spec.get("forbidden", [])} & retrieved_ids(context), (
            spec["id"]
        )
        for alias in spec.get("must_be_uncertain", []):
            item = selected(context, aliases[alias])
            assert item["pending"] or item["conflict"]
            assert item["snippet"] is None and aliases[alias] not in fact_ids(context)
        for alias in spec.get("must_be_conflict", []):
            assert selected(context, aliases[alias])["conflict"] is True
            assert aliases[alias] not in fact_ids(context)
