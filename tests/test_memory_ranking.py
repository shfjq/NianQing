"""M3-B ranking safety properties over isolated synthetic Schema 9 databases."""

import asyncio
import json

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
    withdraw,
)
from test_episode_memory import append, head, start
from test_event_progress import independent
from test_memory_candidates import about, identifiers, selected, when

from nianqing.config import Settings
from nianqing.memory import MemoryStore
from nianqing.memory_v2 import integrity_check

OTHER = "qq:ranking-other"
CONTACT_A = "qq:ranking-contact-a"
CONTACT_B = "qq:ranking-contact-b"
OTHER_GROUP = "group:ranking-other"


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "memory-ranking.sqlite3")


async def rank(
    repository,
    text="",
    identifier="rank",
    *,
    owner=OWNER,
    scope=PRIVATE,
    **kwargs,
):
    event = request(repository, identifier, owner=owner, scope=scope)
    result = await repository.memory.ranked_candidates(
        owner,
        scope,
        text,
        request_event=event,
        run_id=repository.run,
        **kwargs,
    )
    finish(repository, event)
    return result


def table_snapshot(repository):
    with repository.store._connect() as conn:
        names = [
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        ]
    return {name: repository.rows(name) for name in names}


async def test_ranked_current_fact_retains_exact_evidence_and_explanation(repository):
    memory_id = await repository.put("tea", "我喜欢山茶", confidence=0.31)
    before = repository.revisions(memory_id)
    result = await rank(repository, "山茶")
    item = selected(result, memory_id)

    assert result["status"] == "available"
    assert result["read_only"] is result["local_only"] is True
    assert result.get("ranking")
    assert item["revision_id"] == item["current_revision_id"] == head(repository, memory_id)
    assert item["source_event"] == "tea" and item["source_kind"] == "user_direct"
    assert item["confidence"] == 0.31 and item["fact_eligible"] is True
    assert item["status"] == "current_fact" and item["snippet"] == "我喜欢山茶"
    explanation = next(
        entry
        for entry in result["ranking"]
        if (entry["memory_id"], entry["revision_id"]) == (memory_id, item["revision_id"])
    )
    assert {"topic", "evidence", "confidence"} <= explanation["features"].keys()
    assert explanation["features"]["confidence"] == item["confidence"]
    assert explanation["truth_probability"] is None
    assert explanation["evidence_qualifier"] == "self_report_not_independent_verification"
    assert repository.revisions(memory_id) == before


async def test_ranked_no_match_is_empty_instead_of_recent_fallback(repository):
    irrelevant = await repository.put("irrelevant", "我保管星空观测记录", key="astronomy")
    result = await rank(repository, "紫晶山茶旧记录")
    assert result["status"] == "available" and result["items"] == []
    assert irrelevant not in str(result) and "星空观测" not in str(result)


@pytest.mark.parametrize("query", ["资料", "记录", "有关的信息", "已经失效的旧记录"])
async def test_generic_wrappers_alone_do_not_create_relevance(repository, query):
    await repository.put("irrelevant", "我保管星空观测记录", key="astronomy")
    result = await rank(repository, query)
    assert result["status"] == "available" and result["items"] == []


async def test_short_slot_keeps_valuable_current_fact(repository):
    wanted = await repository.put("color", "我喜欢蓝色", key="preference:颜色")
    await repository.put("noise", "我保管天文观测资料", key="noise")
    result = await rank(repository, "我喜欢的颜色")
    assert identifiers(result) == {wanted}


async def test_ranked_source_permission_is_before_limit(repository):
    blocked = []
    for index in range(34):
        identifier = f"blocked-{index}"
        blocked.append(
            await repository.put(
                identifier, "我喜欢" + "山茶 " * 8 + f"第{index}种", key=identifier
            )
        )
    allowed = await repository.put("allowed", "我喜欢山茶", key="allowed", confidence=0.2)
    with repository.store._connect() as conn:
        conn.executemany(
            "UPDATE events SET actor=? WHERE id=?",
            [(OTHER, f"blocked-{index}") for index in range(34)],
        )

    result = await rank(repository, "山茶", limit=1)
    assert identifiers(result) == {allowed}
    assert not set(blocked) & identifiers(result)
    assert selected(result, allowed)["confidence"] == 0.2


async def test_frozen_owner_permission_is_before_rank_limit(repository):
    blocked = await repository.put("blocked", "我喜欢山茶", key="blocked")
    allowed = await repository.put("allowed", "我喜欢山茶和散步", key="allowed")
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE memory_revisions SET owner_snapshot=? WHERE id=?",
            (OTHER, head(repository, blocked)),
        )
    assert identifiers(await rank(repository, "山茶", limit=1)) == {allowed}


async def test_scope_and_other_owner_remain_isolated(repository):
    own = await repository.put("own", "我保管白鹭记录", key="own")
    group = await repository.put("group", "我保管白鹭记录", key="group", scope=GROUP)
    other_group = await repository.put(
        "other-group", "我保管白鹭记录", key="other-group", scope=OTHER_GROUP
    )
    other = await repository.put("other", "我保管白鹭记录", key="other", owner=OTHER)
    assert identifiers(await rank(repository, "白鹭记录")) == {own}
    result = await rank(repository, "白鹭记录", identifier="group-read", scope=GROUP)
    assert identifiers(result) == {group}
    assert not {own, other_group, other} & identifiers(result)


async def test_subject_is_explicit_typed_identity_not_target_private_owner(repository):
    a = await repository.put("a", "小林喜欢天文", key="contact-a")
    b = await repository.put("b", "小林喜欢音乐", key="contact-b")
    unlinked = await repository.put("unlinked", "小林喜欢绘画", key="unlinked")
    private = await repository.put(
        "private-contact", "小林保管紫晶钥匙", key="private-contact", owner=CONTACT_A
    )
    about(repository, a, person=CONTACT_A)
    about(repository, b, person=CONTACT_B)

    result = await rank(repository, subject_id=CONTACT_A)
    assert identifiers(result) == {a}
    assert not {b, unlinked, private} & identifiers(result)
    assert "紫晶钥匙" not in str(result)


async def test_nickname_does_not_resolve_subject_identity(repository):
    a = await repository.put("a", "小林喜欢天文", key="contact-a")
    about(repository, a, person=CONTACT_A)
    try:
        result = await rank(repository, subject_id="小林")
    except (TypeError, ValueError):
        return
    assert result["items"] == []


async def test_subject_association_must_bind_current_active_revision(repository):
    withdrawn = await repository.put("withdrawn", "小林喜欢天文", key="withdrawn")
    about(repository, withdrawn, person=CONTACT_A, status="withdrawn")
    replaced = await repository.put("old", "小林喜欢山茶", key="replaced")
    about(repository, replaced, person=CONTACT_A)
    assert await repository.correct("new", replaced, "小林喜欢咖啡")
    assert len(repository.revisions(replaced)) == 2
    current = await repository.put("current", "小林喜欢散步", key="current")
    about(repository, current, person=CONTACT_A)
    result = await rank(repository, subject_id=CONTACT_A)
    assert identifiers(result) == {current}


async def test_subject_association_does_not_grant_access_to_another_scope(repository):
    private = await repository.put("private", "小林喜欢天文", key="private")
    about(repository, private, person=CONTACT_A)
    assert (await rank(repository, subject_id=CONTACT_A, scope=GROUP))["items"] == []


async def test_unknown_event_time_is_not_replaced_with_recording_time(repository):
    unknown = await repository.put("unknown", "我以前参加英语考试", key="unknown")
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE memory_revisions SET recorded_at=?,received_at=?,asserted_at=? WHERE id=?",
            ("2026-11-05T00:00:00+00:00",) * 3 + (head(repository, unknown),),
        )
    known = await repository.put("known", "我参加英语考试", key="known")
    when(repository, known, "2026-11-05")

    bounded = await rank(repository, since="2026-11-05", until="2026-11-05")
    assert identifiers(bounded) == {known}
    result = await rank(repository, "英语考试", identifier="undated")
    assert selected(result, unknown)["event_time"] == {
        "value": None,
        "precision": "unknown",
        "basis": "unknown",
    }


async def test_history_is_opt_in_metadata_not_a_current_fact(repository):
    memory_id = await repository.put("old", "我喜欢紫晶山茶")
    old_revision = head(repository, memory_id)
    await repository.put("current", "我喜欢白开水")
    ordinary = await rank(repository, "紫晶山茶")
    assert ordinary["items"] == []

    result = await rank(
        repository, "紫晶山茶", identifier="history", include_history=True, intent="historical"
    )
    item = selected(result, memory_id, old_revision)
    assert item["is_current"] is False and item["status"] == "historical"
    assert item["snippet"] is None and item["supports_current"] is False
    assert "紫晶山茶" not in json.dumps(item, ensure_ascii=False)


async def test_corrected_history_never_becomes_current_again(repository):
    memory_id = await repository.put("wrong", "我喜欢紫晶山茶")
    old_revision = head(repository, memory_id)
    assert await repository.correct("correct", memory_id, "我只喜欢白开水")
    result = await rank(repository, "紫晶山茶", include_history=True, intent="historical")
    item = selected(result, memory_id, old_revision)
    assert item["status"] == item["revision_status"] == "corrected"
    assert item["is_current"] is False and item["fact_eligible"] is False
    assert item["snippet"] is None


async def test_current_share_does_not_grant_private_history_access(repository):
    memory_id = await repository.put("old", "我喜欢紫晶山茶")
    await repository.put("current", "我喜欢白开水")
    await repository.memory.share(OWNER, PRIVATE, memory_id)
    result = await rank(
        repository,
        "紫晶山茶",
        scope=GROUP,
        include_history=True,
        intent="historical",
    )
    assert result["items"] == [] and memory_id not in str(result)


async def test_pending_claim_preserves_uncertainty_and_cannot_expose_body(repository):
    claim = await candidate(repository)
    result = await rank(repository, "上海")
    item = selected(result, claim)
    assert item["pending"] is True and item["status"] == "pending"
    assert item["epistemic"] == "inferred" and item["source_kind"] == "unconfirmed"
    assert item["fact_eligible"] is item["supports_current"] is False
    assert item["snippet"] is None


async def test_withdrawn_source_cannot_return_confirmed_fact(repository):
    claim = await candidate(repository)
    fact = (await confirm(repository, claim))["memory_id"]
    finish(repository, "confirm")
    assert (await withdraw(repository, claim))["status"] == "withdrawn"
    finish(repository, "withdraw")
    result = await rank(repository, "上海", include_history=True)
    for item in result["items"]:
        if item["memory_id"] == fact:
            assert item["fact_eligible"] is False
            assert item["snippet"] is None and item["supports_current"] is False


async def test_private_delete_cleans_rankable_current_history_and_fts(repository):
    memory_id = await repository.put("old", "我喜欢紫晶山茶")
    await repository.put("current", "我喜欢紫晶山茶和散步")
    assert await repository.memory.delete(OWNER, PRIVATE, memory_id)
    result = await rank(repository, "紫晶山茶", include_history=True)
    assert result["items"] == [] and memory_id not in str(result)
    assert repository.revisions(memory_id) == []
    assert not any(row["memory_id"] == memory_id for row in repository.rows("memory_fts"))


async def test_source_revocation_blocks_high_relevance_and_hard_dependency(repository):
    first = await repository.put("first", "我喜欢山茶", key="tea")
    second = await repository.put("second", "我喜欢天文", key="astronomy")
    summary = await repository.memory.summarize(OWNER, PRIVATE, [first, second])
    with repository.store._connect() as conn:
        conn.execute("UPDATE events SET status='model_failed' WHERE id='first'")
    result = await rank(repository, "山茶 天文")
    assert first not in identifiers(result) and summary not in identifiers(result)
    assert second in identifiers(result)


async def test_two_similar_events_do_not_merge_on_ranking(repository):
    a = await start(repository, "exam-a", topic="英语考试", when="2026-11-01")
    b = await start(repository, "exam-b", topic="英语考试", when="2026-11-02")
    result = await rank(repository, episode_ids=[a["episode_id"]], intent="event")
    assert a["step_id"] in identifiers(result)
    assert b["episode_id"] not in identifiers(result) and b["step_id"] not in identifiers(result)
    assert {event["episode_id"] for event in result["events"]} == {a["episode_id"]}


async def test_conflicting_results_remain_conflicting_not_a_weighted_average(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    scores = []
    for index, score in enumerate((90, 70)):
        step = await append(
            repository,
            episode["episode_id"],
            f"score-{index}",
            f"我的考试成绩是{score}分",
            kind="result",
            when="2026-11-05",
        )
        scores.append(step["step_id"])
    result = await rank(repository, episode_ids=[episode["episode_id"]], intent="event")
    assert result["events"][0]["progress"]["result_status"] == "conflict"
    for memory_id in scores:
        item = selected(result, memory_id)
        assert item["conflict"] is True and item["status"] == "conflict"
        assert item["supports_current"] is item["fact_eligible"] is False


async def test_possible_membership_cannot_confirm_new_event_progress(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    memory_id, _ = await independent(
        repository, episode["episode_id"], "我参加的英语考试已经结束了", confirm=False
    )
    result = await rank(repository, episode_ids=[episode["episode_id"]], intent="event")
    item = selected(result, memory_id)
    assert item["pending"] is True and item["snippet"] is None
    assert item["supports_current"] is item["eligible"] is item["fact_eligible"] is False
    assert result["events"][0]["progress"]["current_state"] == "planned"


async def test_multiroute_duplicates_do_not_inflate_confidence(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    memory_id, _ = await independent(
        repository,
        episode["episode_id"],
        "我参加的英语考试已经结束了",
        when="2026-11-05",
    )
    about(repository, memory_id, person=CONTACT_A)
    before = repository.revisions(memory_id)
    result = await rank(
        repository,
        "英语考试",
        subject_id=CONTACT_A,
        episode_ids=[episode["episode_id"]],
        since="2026-11-05",
        until="2026-11-05",
    )
    keys = [(item["memory_id"], item["revision_id"]) for item in result["items"]]
    assert len(keys) == len(set(keys))
    item = selected(result, memory_id)
    assert item["confidence"] == before[-1]["confidence"]
    assert repository.revisions(memory_id) == before


async def test_repeated_and_concurrent_queries_are_strictly_read_only(repository):
    memory_id = await repository.put("tea", "我喜欢山茶", confidence=0.33)
    event = request(repository, "read-only")
    before = table_snapshot(repository)

    async def query():
        return await repository.memory.ranked_candidates(
            OWNER, PRIVATE, "山茶", request_event=event, run_id=repository.run
        )

    results = await asyncio.gather(query(), query())
    assert all(memory_id in identifiers(result) for result in results)
    assert results[0]["items"] == results[1]["items"]
    assert table_snapshot(repository) == before


async def test_ranked_recall_preserves_fusion_default_and_schema(repository):
    await repository.put("tea", "我喜欢山茶")
    assert Settings().memory_fusion_enabled is False
    await rank(repository, "山茶")
    assert Settings().memory_fusion_enabled is False
    with repository.store._connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
        integrity_check(conn)


async def test_restart_preserves_ranked_revision_identity(repository):
    memory_id = await repository.put("tea", "我喜欢山茶")
    before = await rank(repository, "山茶")
    repository.store._stop(repository.run)
    restarted = Repository(repository.store.path)
    after = await rank(restarted, "山茶", identifier="restarted")
    assert before["items"] == after["items"]
    assert selected(after, memory_id)["revision_id"] == head(restarted, memory_id)
    assert isinstance(restarted.memory, MemoryStore)


async def test_invalid_or_finished_request_cannot_get_ranked_private_data(repository):
    await repository.put("secret", "我喜欢紫晶山茶")
    cases = [
        ("missing", repository.run),
        (request(repository, "wrong-actor", owner=OTHER), repository.run),
        (request(repository, "wrong-scope", scope=GROUP), repository.run),
        (request(repository, "wrong-run"), "not-the-run"),
        (repository.source("completed"), repository.run),
    ]
    for event, run_id in cases:
        result = await repository.memory.ranked_candidates(
            OWNER, PRIVATE, "紫晶山茶", request_event=event, run_id=run_id
        )
        assert result["status"] == "unavailable"
        assert result.get("items", []) == result.get("events", []) == []


async def test_epoch_change_before_output_discards_ranked_snapshot(repository, monkeypatch):
    await repository.put("secret", "我喜欢紫晶山茶")
    event = request(repository, "concurrent-epoch")
    original = repository.store._connect
    opened = 0

    def changed():
        nonlocal opened
        opened += 1
        if opened == 2:
            with original() as conn:
                repository.memory._invalidate(conn, OWNER)
        return original()

    monkeypatch.setattr(repository.store, "_connect", changed)
    result = await repository.memory.ranked_candidates(
        OWNER, PRIVATE, "紫晶山茶", request_event=event, run_id=repository.run
    )
    assert result["status"] == "stale"
    assert result["items"] == result["events"] == []


async def test_source_change_without_epoch_cannot_escape_post_read_validation(
    repository, monkeypatch
):
    await repository.put("secret", "我喜欢紫晶山茶")
    event = request(repository, "concurrent-source")
    original = repository.store._connect
    opened = 0

    def changed():
        nonlocal opened
        opened += 1
        if opened == 2:
            with original() as conn:
                conn.execute("UPDATE events SET status='model_failed' WHERE id='secret'")
        return original()

    monkeypatch.setattr(repository.store, "_connect", changed)
    result = await repository.memory.ranked_candidates(
        OWNER, PRIVATE, "紫晶山茶", request_event=event, run_id=repository.run
    )
    assert result["status"] in {"stale", "unavailable"}
    assert result["items"] == result["events"] == []


async def test_budget_exhaustion_is_empty_not_a_partial_privacy_bypass(repository, monkeypatch):
    from nianqing import memory_candidates

    await repository.put("one", "我喜欢紫晶山茶", key="one")
    await repository.put("two", "我喜欢紫晶山茶和散步", key="two")
    monkeypatch.setattr(memory_candidates, "MAX_AUTH", 1)
    result = await rank(repository, "紫晶山茶")
    assert result["status"] == "budget_exhausted" and result["truncated"] is True
    assert result["items"] == result["events"] == []


@pytest.mark.parametrize(
    "options",
    [
        {"limit": 0},
        {"limit": 21},
        {"limit": True},
        {"include_history": "yes"},
        {"strategy": "not-a-strategy"},
        {"intent": "not-an-intent"},
        {"since": "2026-11-02", "until": "2026-11-01"},
        {"episode_ids": ["not-a-stable-episode"]},
    ],
)
async def test_ranked_invalid_contract_is_rejected(repository, options):
    try:
        result = await rank(repository, "山茶", **options)
    except (TypeError, ValueError):
        return
    assert result["status"] == "unavailable" and result.get("items", []) == []
