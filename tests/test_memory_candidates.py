"""M3-A1 local, bounded candidate recall over synthetic SQLite only."""

import json
from datetime import UTC, datetime
from uuid import uuid4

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
from test_episode_memory import append, head, query, start
from test_event_progress import independent, metadata_only

from nianqing.config import Settings
from nianqing.memory_episodes import ROOT_WRITER
from nianqing.memory_v2 import integrity_check
from nianqing.memory_versions import before_update, capture
from nianqing.vision import VisionService, VisualGuess

OTHER = "qq:candidates-other"


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "memory-candidates.sqlite3")


async def recall(
    repository,
    text="",
    identifier="recall",
    *,
    owner=OWNER,
    scope=PRIVATE,
    **kwargs,
):
    if "episode_ids" in kwargs:
        kwargs["episode_ids"] = tuple(kwargs["episode_ids"])
    event = request(repository, identifier, owner=owner, scope=scope)
    result = await repository.memory.candidates(
        owner,
        scope,
        text,
        request_event=event,
        run_id=repository.run,
        **kwargs,
    )
    finish(repository, event)
    return result


def selected(result, memory_id, revision_id=None):
    return next(
        item
        for item in result["items"]
        if item["memory_id"] == memory_id
        and (revision_id is None or item["revision_id"] == revision_id)
    )


def identifiers(result):
    return {item["memory_id"] for item in result["items"]}


def when(repository, memory_id, value, *, revision=None):
    precision = "day" if len(value) == 10 else "instant"
    instant = value + "T00:00:00+00:00" if precision == "day" else value
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE memory_revisions SET event_time_start=?,event_time_precision=?,"
            "event_time_basis='reported' WHERE id=?",
            (instant, precision, revision or head(repository, memory_id)),
        )


def about(repository, memory_id, *, person=OWNER, revision=None, status="active"):
    revision = revision or head(repository, memory_id)
    with repository.store._connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO persons VALUES(?,?)", (person, datetime.now(UTC).isoformat())
        )
        conn.execute(
            "INSERT INTO memory_associations(id,source_revision,relation_type,target_person,"
            "evidence_revision,status) VALUES(?,?,'about_person',?,?,?)",
            (uuid4().hex, revision, person, revision, status),
        )


def no_payload(value):
    if isinstance(value, dict):
        assert (
            not {"content", "evidence", "statement", "tokens", "payload", "images"} & value.keys()
        )
        for nested in value.values():
            no_payload(nested)
    elif isinstance(value, list):
        for nested in value:
            no_payload(nested)


async def rejected(repository, identifier, **kwargs):
    try:
        result = await recall(repository, identifier=identifier, **kwargs)
    except (TypeError, ValueError):
        return
    assert result["status"] == "unavailable"
    assert result.get("items", []) == result.get("events", []) == []


async def test_keyword_returns_current_exact_revision_with_bounded_plain_snippet(repository):
    memory_id = await repository.put("tea", "我喜欢山茶\x1b\x7f" + "清香" * 150, confidence=0.43)
    result = await recall(repository, "山茶")
    item = selected(result, memory_id)
    assert result["status"] == "available"
    assert result["local_only"] is result["read_only"] is True
    assert isinstance(result["epoch"], int)
    assert result["coverage"] and isinstance(result["truncated"], bool)
    assert item["revision_id"] == item["current_revision_id"] == head(repository, memory_id)
    assert item["is_current"] is True and item["revision_status"] == "current"
    assert item["status"] == "current_fact" and item["epistemic"] == "reported"
    assert item["source_kind"] == "user_direct" and item["source_event"] == "tea"
    assert item["confidence"] == 0.43
    assert "keyword" in item["relevance_sources"]
    assert isinstance(item["snippet"], str) and 0 < len(item["snippet"]) <= 240
    assert all(ord(char) >= 32 and ord(char) != 127 for char in item["snippet"])
    assert {
        "kind",
        "episode_ids",
        "role",
        "eligible",
        "supports_current",
        "event_context_ids",
        "conflict",
        "pending",
        "gap",
        "coverage",
        "truncated",
        "event_time",
    } <= item.keys()
    no_payload(result)


async def test_fts_uses_terms_without_interpolating_query_syntax(repository):
    memory_id = await repository.put("mountain-tea", "我喜欢山茶", key="tea")
    await repository.put("other", "我喜欢葡萄", key="fruit")
    result = await recall(repository, '山茶 " OR * - : ( )')
    assert memory_id in identifiers(result)
    assert len(result["items"]) == 1


async def test_deep_source_acl_filters_before_keyword_ranking_and_limit(repository):
    blocked = []
    for index in range(36):
        identifier = f"blocked-{index}"
        blocked.append(
            await repository.put(
                identifier, "我喜欢" + "山茶 " * 20 + f"第{index}种", key=identifier
            )
        )
    allowed = await repository.put("allowed", "我喜欢山茶和散步", key="allowed", confidence=0.31)
    with repository.store._connect() as conn:
        conn.executemany(
            "UPDATE events SET actor=? WHERE id=?",
            [(OTHER, f"blocked-{index}") for index in range(36)],
        )
    result = await recall(repository, "山茶", limit=1)
    assert result["status"] == "available" and identifiers(result) == {allowed}
    assert not set(blocked) & identifiers(result)
    assert selected(result, allowed)["confidence"] == 0.31


async def test_frozen_revision_acl_is_checked_before_keyword_limit(repository):
    for index in range(34):
        memory_id = await repository.put(
            f"frozen-{index}", "我喜欢" + "山茶 " * 20 + f"第{index}种", key=f"frozen:{index}"
        )
        with repository.store._connect() as conn:
            conn.execute(
                "UPDATE memory_revisions SET owner_snapshot=? WHERE id=?",
                (OTHER, head(repository, memory_id)),
            )
    allowed = await repository.put("visible", "我喜欢山茶", key="visible")
    result = await recall(repository, "山茶", limit=1)
    assert identifiers(result) == {allowed}


async def test_person_route_requires_current_owner_person_or_explicit_about_person(repository):
    person = await repository.put("name", "我叫小林", kind="person", key="name")
    linked = await repository.put("linked", "我喜欢天文", key="interest")
    unrelated = await repository.put("unlinked", "我喜欢音乐", key="music")
    about(repository, linked)
    result = await recall(repository, person_id=OWNER)
    assert {person, linked} <= identifiers(result)
    assert unrelated not in identifiers(result)
    assert all("person" in selected(result, item)["relevance_sources"] for item in (person, linked))


async def test_person_route_ignores_withdrawn_and_superseded_about_person(repository):
    withdrawn = await repository.put("withdrawn", "我喜欢天文", key="withdrawn")
    about(repository, withdrawn, status="withdrawn")
    outdated = await repository.put("old-link", "我喜欢山茶", key="outdated")
    about(repository, outdated)
    await repository.put("new-link", "我喜欢咖啡", key="outdated")
    result = await recall(repository, person_id=OWNER)
    assert not {withdrawn, outdated} & identifiers(result)


async def test_person_id_never_maps_nickname_or_another_actual_owner(repository):
    own = await repository.put("own-name", "我叫小林", kind="person", key="name")
    other = await repository.put("other-name", "我叫小林", kind="person", key="name", owner=OTHER)
    about(repository, own, person=OTHER)
    for index, person in enumerate(("小林", OTHER)):
        result = await recall(repository, person_id=person, identifier=f"wrong-person-{index}")
        assert result["status"] == "unavailable" and result.get("items", []) == []
        assert other not in identifiers(result)
    assert selected(await recall(repository, person_id=OWNER), own)["memory_id"] == own


async def test_same_name_does_not_merge_memories_between_owners(repository):
    own = await repository.put("own-name", "我叫小林", kind="person", key="name")
    other = await repository.put("other-name", "我叫小林", kind="person", key="name", owner=OTHER)
    result = await recall(repository, "小林")
    assert identifiers(result) == {own} and other not in identifiers(result)


async def test_explicit_event_roots_stay_separate_even_for_identical_topics(repository):
    first = await start(repository, "exam-one", topic="英语考试", when="2026-11-01")
    second = await start(repository, "exam-two", topic="英语考试", when="2026-11-02")
    result = await recall(repository, episode_ids=[first["episode_id"]])
    assert {event["episode_id"] for event in result["events"]} == {first["episode_id"]}
    assert second["step_id"] not in identifiers(result)
    assert first["step_id"] in identifiers(result)
    result = await recall(
        repository,
        episode_ids=[first["episode_id"], second["episode_id"]],
        identifier="two-roots",
    )
    assert {event["episode_id"] for event in result["events"]} == {
        first["episode_id"],
        second["episode_id"],
    }


async def test_explicit_event_context_preserves_complete_c3d_metadata(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    memory_id, _ = await independent(
        repository, episode["episode_id"], "我参加的英语考试已经结束了", when="2026-11-05"
    )
    expected = (await query(repository, episode["episode_id"]))["progress"]
    result = await recall(repository, episode_ids=[episode["episode_id"]])
    event = result["events"][0]
    assert event["progress"] == expected
    assert len(event["progress"]["entries"]) <= 20
    item = selected(result, memory_id)
    assert "event" in item["relevance_sources"]
    assert episode["episode_id"] in item["episode_ids"]
    assert episode["episode_id"] in item["event_context_ids"]
    assert item["eligible"] is item["supports_current"] is True
    metadata_only(event["progress"])


async def test_possible_event_membership_stays_pending_without_fact_snippet(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    memory_id, _ = await independent(
        repository,
        episode["episode_id"],
        "我参加的英语考试已经结束了",
        confirm=False,
    )
    result = await recall(repository, episode_ids=[episode["episode_id"]])
    item = selected(result, memory_id)
    assert item["status"] == "pending" and item["pending"] is True
    assert item["eligible"] is item["supports_current"] is False
    assert item["snippet"] is None
    assert result["events"][0]["progress"]["current_state"] == "planned"


async def test_event_conflicts_propagate_without_selecting_a_winning_result(repository):
    episode = await start(repository, topic="考试成绩", when="2026-11-01")
    records = []
    for index, score in enumerate((90, 70)):
        memory_id, _ = await independent(
            repository,
            episode["episode_id"],
            f"我的考试成绩是{score}分",
            f"score-{index}",
            when="2026-11-05",
        )
        records.append(memory_id)
    result = await recall(repository, episode_ids=[episode["episode_id"]])
    progress = result["events"][0]["progress"]
    assert progress["result_status"] == "conflict" and progress["conflicts"]
    for memory_id in records:
        item = selected(result, memory_id)
        assert item["conflict"] is True and item["status"] == "conflict"
    assert progress["current_state"] == "unknown"


async def test_history_is_opt_in_and_does_not_search_old_text_by_default(repository):
    memory_id = await repository.put("old", "我喜欢紫晶秘密饮料")
    await repository.put("current", "我喜欢白开水")
    result = await recall(repository, "紫晶秘密饮料")
    assert memory_id not in identifiers(result)
    assert "紫晶秘密饮料" not in str(result)


async def test_explicit_history_returns_exact_old_metadata_without_old_body(repository):
    memory_id = await repository.put("old", "我喜欢紫晶秘密饮料")
    old = head(repository, memory_id)
    await repository.put("current", "我喜欢白开水")
    result = await recall(repository, "紫晶秘密饮料", include_history=True)
    item = selected(result, memory_id, old)
    assert item["revision_id"] == old and item["current_revision_id"] == head(repository, memory_id)
    assert item["status"] == "historical" and item["revision_status"] == "superseded"
    assert item["is_current"] is False and item["supports_current"] is False
    assert item["snippet"] is None and item["source_event"] == "old"
    assert "history_keyword" in item["relevance_sources"]
    assert "紫晶秘密饮料" not in str(result)
    no_payload(result)


async def test_corrected_revision_is_labeled_and_never_promoted_to_current(repository):
    memory_id = await repository.put("old", "我喜欢紫晶秘密饮料")
    old = head(repository, memory_id)
    assert await repository.correct("correct", memory_id, "我只喜欢白开水")
    result = await recall(repository, "紫晶秘密饮料", include_history=True)
    item = selected(result, memory_id, old)
    assert item["status"] == item["revision_status"] == "corrected"
    assert item["is_current"] is False and item["snippet"] is None
    assert item["eligible"] is item["supports_current"] is False


async def test_current_sharing_does_not_grant_private_candidate_or_history_access(repository):
    memory_id = await repository.put("old", "我喜欢紫晶秘密饮料")
    await repository.put("current", "我喜欢白开水")
    assert await repository.memory.share(OWNER, PRIVATE, memory_id) == memory_id
    result = await recall(repository, "紫晶秘密饮料 白开水", scope=GROUP, include_history=True)
    assert result.get("items", []) == []
    assert "紫晶" not in str(result) and "白开水" not in str(result)


async def test_privacy_deletion_removes_candidates_and_all_historical_hits(repository):
    memory_id = await repository.put("old", "我喜欢紫晶秘密饮料")
    await repository.put("current", "我喜欢紫晶饮料")
    assert await repository.memory.delete(OWNER, PRIVATE, memory_id)
    result = await recall(repository, "紫晶", include_history=True)
    assert result.get("items", []) == []
    assert memory_id not in str(result) and "紫晶" not in str(result)


async def test_day_range_is_inclusive_and_uses_actual_event_time(repository):
    ids = []
    for index, value in enumerate(("2026-11-01", "2026-11-02", "2026-11-03")):
        memory_id = await repository.put(
            f"dated-{index}", f"我参加第{index}场英语考试", key=f"dated:{index}"
        )
        when(repository, memory_id, value)
        ids.append(memory_id)
    result = await recall(repository, since="2026-11-01", until="2026-11-02")
    assert identifiers(result) == set(ids[:2])
    assert all("time" in item["relevance_sources"] for item in result["items"])
    assert {item["event_time"]["value"] for item in result["items"]} == {"2026-11-01", "2026-11-02"}


async def test_utc_instant_range_is_inclusive_without_mixing_day_precision(repository):
    instant = await repository.put("instant", "我参加英语考试", key="instant")
    when(repository, instant, "2026-11-01T02:00:00+00:00")
    day = await repository.put("day", "我参加数学考试", key="day")
    when(repository, day, "2026-11-01")
    result = await recall(
        repository, since="2026-11-01T02:00:00Z", until="2026-11-01T02:00:00+00:00"
    )
    assert identifiers(result) == {instant}
    assert selected(result, instant)["event_time"]["precision"] == "instant"
    normalized = await recall(
        repository,
        identifier="normalized-offset",
        since="2026-11-01T10:00:00+08:00",
        until="2026-11-01T02:00:00Z",
    )
    assert normalized["items"] == result["items"]


async def test_unknown_time_never_falls_back_to_received_recorded_or_legacy_time(repository):
    memory_id = await repository.put("unknown", "我以前参加英语考试", key="unknown")
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE memory_revisions SET received_at=?,recorded_at=?,asserted_at=?,legacy_occurred_at=? WHERE id=?",
            ("2026-11-02T00:00:00+00:00",) * 4 + (head(repository, memory_id),),
        )
    result = await recall(repository, since="2026-11-01", until="2026-11-03")
    assert memory_id not in identifiers(result)
    keyword = await recall(repository, "英语考试", identifier="unknown-keyword")
    assert selected(keyword, memory_id)["event_time"] == {
        "value": None,
        "precision": "unknown",
        "basis": "unknown",
    }


async def test_invalid_or_mixed_time_bounds_fail_closed(repository):
    for index, bounds in enumerate(
        (
            {"since": "2026-11"},
            {"until": "2026-02-30"},
            {"since": "2026-11-01T10:00:00"},
            {"since": "2026-11-02", "until": "2026-11-01"},
            {"since": "2026-11-01", "until": "2026-11-02T00:00:00Z"},
        )
    ):
        await rejected(repository, f"bad-time-{index}", **bounds)


async def test_query_and_final_limit_validation_and_twelve_token_cap(repository):
    for index, arguments in enumerate(
        (
            {"text": "茶" * 257},
            {"limit": 0},
            {"limit": 21},
            {"limit": True},
            {"text": 123},
            {"include_history": "yes"},
        )
    ):
        await rejected(repository, f"bad-query-{index}", **arguments)
    memories = []
    for index in range(13):
        memories.append(
            await repository.put(
                f"token-{index}", f"我喜欢candidateword{index:02}", key=f"token:{index}"
            )
        )
    result = await recall(repository, " ".join(f"candidateword{i:02}" for i in range(13)), limit=20)
    assert identifiers(result) == set(memories[:12])
    assert memories[-1] not in identifiers(result)


async def test_explicit_episode_ids_require_at_most_two_authorized_roots(repository):
    root = await start(repository)
    other = await start(repository, "other-root", owner=OTHER)
    await rejected(repository, "malformed-root", episode_ids=["not-a-uuid"])
    await rejected(
        repository,
        "too-many-roots",
        episode_ids=[root["episode_id"], uuid4().hex, uuid4().hex],
    )
    for index, episode_ids in enumerate(([root["step_id"]], [other["episode_id"]])):
        result = await recall(repository, episode_ids=episode_ids, identifier=f"bad-root-{index}")
        assert result["status"] == "unavailable" and result.get("items", []) == []
        assert result.get("events", []) == []


async def test_request_must_match_real_processing_actor_scope_and_run(repository):
    await repository.put("secret", "我喜欢紫晶秘密饮料")
    cases = [
        ("missing", OWNER, PRIVATE, repository.run),
        (request(repository, "wrong-actor", owner=OTHER), OWNER, PRIVATE, repository.run),
        (request(repository, "wrong-scope", scope=GROUP), OWNER, PRIVATE, repository.run),
        (request(repository, "wrong-run"), OWNER, PRIVATE, "not-the-run"),
        (repository.source("completed"), OWNER, PRIVATE, repository.run),
    ]
    for event, owner, scope, run_id in cases:
        result = await repository.memory.candidates(
            owner, scope, "紫晶", request_event=event, run_id=run_id
        )
        assert result["status"] == "unavailable" and result.get("items", []) == []
        assert "紫晶" not in str(result)
    stopped_event = request(repository, "stopped-request")
    repository.store._stop(repository.run)
    result = await repository.memory.candidates(
        OWNER, PRIVATE, "紫晶", request_event=stopped_event, run_id=repository.run
    )
    assert result["status"] == "unavailable" and result.get("items", []) == []


async def test_same_revision_is_deduplicated_across_keyword_person_event_and_time(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    memory_id, _ = await independent(
        repository, episode["episode_id"], "我参加的英语考试已经结束了", when="2026-11-05"
    )
    about(repository, memory_id)
    confidence = repository.revisions(memory_id)[-1]["confidence"]
    result = await recall(
        repository,
        "英语考试",
        person_id=OWNER,
        episode_ids=[episode["episode_id"]],
        since="2026-11-05",
        until="2026-11-05",
        limit=20,
    )
    keys = [(item["memory_id"], item["revision_id"]) for item in result["items"]]
    assert len(keys) == len(set(keys))
    item = selected(result, memory_id)
    assert {"keyword", "person", "event", "time"} <= set(item["relevance_sources"])
    assert item["confidence"] == confidence == repository.revisions(memory_id)[-1]["confidence"]


async def test_unconfirmed_claim_is_pending_and_never_exposes_json_as_fact(repository):
    claim = await candidate(repository)
    result = await recall(repository, "上海")
    item = selected(result, claim)
    assert item["status"] == "pending" and item["pending"] is True
    assert item["epistemic"] == "inferred" and item["source_kind"] == "unconfirmed"
    assert item["snippet"] is None and item["eligible"] is item["supports_current"] is False
    assert "我可能准备搬到上海" not in str(result)


async def test_withdrawn_proof_cannot_return_an_invalidated_fact_snippet(repository):
    claim = await candidate(repository)
    fact = (await confirm(repository, claim))["memory_id"]
    finish(repository, "confirm")
    assert (await withdraw(repository, claim))["status"] == "withdrawn"
    finish(repository, "withdraw")
    result = await recall(repository, "上海", include_history=True)
    for item in result["items"]:
        if item["memory_id"] == fact:
            assert item["status"] in {"invalidated", "historical", "corrected", "pending"}
            assert item["snippet"] is None and item["supports_current"] is False
    assert not any(
        item["memory_id"] == fact and item["status"] == "current_fact" for item in result["items"]
    )


async def test_inaccessible_hard_dependency_blocks_derived_candidate(repository):
    first = await repository.put("first", "我喜欢山茶", key="tea")
    second = await repository.put("second", "我喜欢天文", key="astronomy")
    summary = await repository.memory.summarize(OWNER, PRIVATE, [first, second])
    with repository.store._connect() as conn:
        conn.execute("UPDATE events SET actor=? WHERE id='first'", (OTHER,))
    result = await recall(repository, "山茶 天文", include_history=True)
    assert first not in identifiers(result) and summary not in identifiers(result)
    assert second in identifiers(result)


async def test_revoked_media_policy_hides_source_and_derived_candidates(repository):
    settings = Settings()
    settings.tools.enabled = settings.vision.enabled = True
    settings.tools.allowed_names = ["vision.analyze"]
    settings.tools.allowed_scopes = [PRIVATE]
    repository.memory.settings = settings
    derived = await repository.put("derived", "我喜欢天文", key="astronomy")
    source = repository.source("vision-source")
    digest = "b" * 64
    with repository.store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        VisionService.persist(
            conn,
            {
                "event_id": source,
                "actor": OWNER,
                "scope": PRIVATE,
                "provider_id": "synthetic-local-vision",
                "local": True,
                "guess": VisualGuess(summary="可能是天文图片", confidence=0.5),
                "images": [{"sha256": digest, "source": "qq-image:sha256:" + digest}],
            },
        )
    media = next(
        item["id"] for item in repository.rows("memories") if item["source_event"] == source
    )
    with repository.store._connect() as conn:
        conn.execute("INSERT INTO memory_links VALUES(?,?)", (media, derived))
    assert derived in identifiers(await recall(repository, "天文", identifier="media-on"))
    settings.vision.enabled = False
    result = await recall(repository, "天文", identifier="media-off", include_history=True)
    assert not {media, derived} & identifiers(result)
    assert "synthetic-local-vision" not in str(result) and digest not in str(result)


async def test_candidate_reads_do_not_mutate_any_table_or_write_episode_audit(repository):
    episode = await start(repository, when="2026-11-01")
    memory_id, _ = await independent(
        repository, episode["episode_id"], "我参加的英语考试已经结束了", when="2026-11-05"
    )
    event = request(repository, "read-only")
    with repository.store._connect() as conn:
        tables = [
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        ]
    before = {name: repository.rows(name) for name in tables}
    for _ in range(2):
        result = await repository.memory.candidates(
            OWNER,
            PRIVATE,
            "英语考试",
            episode_ids=[episode["episode_id"]],
            request_event=event,
            run_id=repository.run,
            include_history=True,
        )
        assert memory_id in identifiers(result) and result["read_only"] is True
    assert {name: repository.rows(name) for name in tables} == before


async def test_restart_preserves_exact_candidates_and_schema8(repository):
    memory_id = await repository.put("old", "我喜欢山茶", confidence=0.36)
    await repository.put("current", "我喜欢咖啡")
    before = await recall(repository, "山茶 咖啡", include_history=True)
    repository.store._stop(repository.run)
    restarted = Repository(repository.store.path)
    after = await recall(restarted, "山茶 咖啡", identifier="restarted", include_history=True)
    assert before["items"] == after["items"]
    assert {item["current_revision_id"] for item in after["items"]} == {head(restarted, memory_id)}
    assert json.dumps(before["events"], sort_keys=True) == json.dumps(
        after["events"], sort_keys=True
    )
    with restarted.store._connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
        integrity_check(conn)


async def test_final_limit_and_route_truncation_are_explicit(repository):
    for index in range(35):
        await repository.put(f"many-{index}", f"我喜欢山茶第{index}种", key=f"many:{index}")
    result = await recall(repository, "山茶", limit=3)
    assert result["status"] == "available" and len(result["items"]) == 3
    assert result["truncated"] is True
    assert result["coverage"]
    assert all(isinstance(item["truncated"], bool) for item in result["items"])
    assert result["metrics"]["route_candidates"]["keyword"] <= 32
    assert result["metrics"]["pool_candidates"] <= 96
    assert result["metrics"]["acl_checks"] <= 512
    assert result["metrics"]["vm_steps_sampled"] <= 2_000_000


async def test_truncated_event_context_does_not_claim_complete_current_state(repository):
    episode = await start(repository, when="2026-11-01")
    for index in range(21):
        await append(
            repository,
            episode["episode_id"],
            f"stage-{index}",
            f"我正在复习英语第{index + 1}章",
            when="2026-11-02",
        )
    result = await recall(repository, episode_ids=[episode["episode_id"]], limit=20)
    assert result["status"] in {"available", "budget_exhausted"}
    assert result["truncated"] is True
    if result["status"] == "available":
        progress = result["events"][0]["progress"]
        assert len(progress["entries"]) <= 20 and progress["truncated"] is True
        assert progress["coverage"] == "current_accessible_evidence_only"
        metadata_only(progress)


async def test_epoch_change_before_return_discards_snapshot_candidates(repository, monkeypatch):
    await repository.put("secret", "我喜欢紫晶山茶")
    event = request(repository, "stale-read")
    connect = repository.store._connect
    opened = 0

    def concurrent_writer():
        nonlocal opened
        opened += 1
        if opened == 2:
            with connect() as writer:
                repository.memory._invalidate(writer, OWNER)
        return connect()

    monkeypatch.setattr(repository.store, "_connect", concurrent_writer)
    result = await repository.memory.candidates(
        OWNER, PRIVATE, "紫晶山茶", request_event=event, run_id=repository.run
    )
    assert opened >= 2
    assert result["status"] == "stale" and result["truncated"] is True
    assert result["items"] == result["events"] == []
    assert "紫晶山茶" not in str(result)


async def test_shared_authorization_budget_exhaustion_fails_closed(repository, monkeypatch):
    from nianqing import memory_candidates

    await repository.put("first", "我喜欢紫晶山茶和散步", key="first")
    await repository.put("second", "我喜欢紫晶山茶和天文", key="second")
    monkeypatch.setattr(memory_candidates, "MAX_AUTH", 1)
    result = await recall(repository, "紫晶山茶")
    assert result["status"] == "budget_exhausted" and result["truncated"] is True
    assert result["items"] == result["events"] == []
    assert result["metrics"]["acl_checks"] > 0
    assert "紫晶山茶" not in str(result)


async def test_conflict_mask_survives_public_event_entry_truncation(repository):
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
    for index in range(21):
        await append(
            repository,
            episode["episode_id"],
            f"later-{index}",
            f"我正在复习英语第{index + 1}章",
            when="2026-11-06",
        )
    result = await recall(repository, "成绩")
    progress = result["events"][0]["progress"]
    assert progress["truncated"] is True and len(progress["entries"]) == 20
    assert not set(scores) & {entry["id"] for entry in progress["entries"]}
    assert progress["result_status"] == "conflict" and progress["current_state"] == "unknown"
    assert {head(repository, score) for score in scores} <= {
        revision for conflict in progress["conflicts"] for revision in conflict["revision_ids"]
    }
    for score in scores:
        item = selected(result, score)
        assert item["status"] == item["role"] == "conflict"
        assert item["conflict"] is True and item["supports_current"] is False
        assert item["fact_eligible"] is False
    metadata_only(progress)


async def test_possible_second_event_cannot_overwrite_confirmed_conflict_mask(repository):
    first = await start(repository, "first-exam", topic="英语考试", when="2026-11-01")
    second = await start(repository, "second-exam", topic="英语考试", when="2026-11-02")
    scores = []
    for index, score in enumerate((90, 70)):
        memory_id, _ = await independent(
            repository,
            first["episode_id"],
            f"我的考试成绩是{score}分",
            f"score-{index}",
            when="2026-11-05",
        )
        scores.append(memory_id)
    result = await recall(repository, "成绩")
    contexts = {event["episode_id"]: event["progress"] for event in result["events"]}
    assert contexts[first["episode_id"]]["result_status"] == "conflict"
    assert contexts[second["episode_id"]]["result_status"] == "pending"
    for score in scores:
        item = selected(result, score)
        assert item["episode_ids"] == [first["episode_id"]]
        assert item["possible_episode_ids"] == [second["episode_id"]]
        assert item["association_states"] == {
            first["episode_id"]: "confirmed",
            second["episode_id"]: "possible",
        }
        assert set(item["event_context_ids"]) == {first["episode_id"], second["episode_id"]}
        assert item["status"] == item["role"] == "conflict"
        assert item["conflict"] is item["pending"] is True
        assert item["eligible"] is item["supports_current"] is item["fact_eligible"] is False


async def test_inferred_and_legacy_invalid_heads_never_get_unmatched_context_snippets(repository):
    inferred = await start(repository, "inferred-root", topic="英语考试推断")
    invalid = await start(repository, "invalid-root", topic="英语考试失效")
    repository.source("ai-root-revision")
    with repository.store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        before_update(conn, inferred["episode_id"])
        conn.execute(
            "UPDATE memories SET epistemic='inferred',source_event='ai-root-revision' WHERE id=?",
            (inferred["episode_id"],),
        )
        capture(
            conn,
            inferred["episode_id"],
            writer=ROOT_WRITER,
            source_kind="ai_inference",
            write_kind="update",
        )
        conn.execute(
            "UPDATE memory_revisions SET status='legacy_invalidated' WHERE id=?",
            (head(repository, invalid["episode_id"]),),
        )
    result = await recall(repository, "英语考试")
    inferred_item = selected(result, inferred["episode_id"])
    invalid_item = selected(result, invalid["episode_id"])
    assert inferred_item["epistemic"] == "inferred" and inferred_item["pending"] is True
    assert invalid_item["revision_status"] == "legacy_invalidated"
    assert invalid_item["status"] == "invalidated"
    for item in (inferred_item, invalid_item):
        assert item["snippet"] is None
        assert item["eligible"] is item["supports_current"] is item["fact_eligible"] is False


async def test_selective_person_time_and_history_routes_skip_unrelated_acl_work(
    repository, monkeypatch
):
    from nianqing import memory_candidates

    for index in range(40):
        await repository.put(
            f"noise-{index}", f"我记录第{index + 1}份无关园艺资料", key=f"noise:{index}"
        )
    person = await repository.put("person", "我叫小林", key="name", kind="person")
    dated = await repository.put("dated", "我参加荧光英语考试", key="dated")
    when(repository, dated, "2026-11-10")
    historical = await repository.put("old-value", "我喜欢宝石旧饮料")
    old_revision = head(repository, historical)
    await repository.put("new-value", "我喜欢白开水")
    monkeypatch.setattr(memory_candidates, "MAX_AUTH", 8)
    person_result = await recall(repository, person_id=OWNER, identifier="select-person")
    time_result = await recall(
        repository, since="2026-11-10", until="2026-11-10", identifier="select-time"
    )
    history_result = await recall(
        repository, "宝石旧饮料", include_history=True, identifier="select-history"
    )
    assert identifiers(person_result) == {person}
    assert identifiers(time_result) == {dated}
    assert identifiers(history_result) == {historical}
    assert selected(history_result, historical, old_revision)["snippet"] is None
    for result in (person_result, time_result, history_result):
        assert result["status"] == "available" and result["truncated"] is False
        assert result["metrics"]["acl_checks"] <= 8


async def test_explicit_event_does_not_recall_source_confirmed_for_another_root(repository):
    first = await start(repository, "exam-a", topic="英语考试", when="2026-11-01")
    second = await start(repository, "exam-b", topic="英语考试", when="2026-11-02")
    memory_id, _ = await independent(
        repository,
        first["episode_id"],
        "我参加的英语考试已经结束了",
        when="2026-11-05",
    )
    second_result = await recall(
        repository, episode_ids=[second["episode_id"]], identifier="event-b"
    )
    assert second_result["status"] == "available" and memory_id not in identifiers(second_result)
    assert {event["episode_id"] for event in second_result["events"]} == {second["episode_id"]}
    pending = next(
        entry
        for entry in second_result["events"][0]["progress"]["entries"]
        if entry["id"] == memory_id
    )
    assert pending["association_status"] == "possible" and pending["evidence_status"] == "pending"
    assert pending["eligible"] is pending["supports_current"] is False
    first_result = await recall(repository, episode_ids=[first["episode_id"]], identifier="event-a")
    item = selected(first_result, memory_id)
    assert item["episode_ids"] == [first["episode_id"]]
    assert item["possible_episode_ids"] == [second["episode_id"]]
    assert item["association_states"] == {
        first["episode_id"]: "confirmed",
        second["episode_id"]: "possible",
    }
    assert "event" in item["relevance_sources"]
