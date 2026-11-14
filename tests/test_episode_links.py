"""C3-C bounded event membership evidence over synthetic SQLite only."""

import asyncio
import json

import pytest
from test_claim_evidence import GROUP, OWNER, PRIVATE, Repository, finish, request, row, withdraw
from test_episode_memory import head, start
from test_evidence_reassessment import evidence_pair

from nianqing.config import Settings
from nianqing.memory import MemoryDraft, tokenize
from nianqing.memory_v2 import integrity_check
from nianqing.memory_versions import before_update, capture
from nianqing.social import SocialService
from nianqing.vision import VisionService, VisualGuess


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "episode-links.sqlite3")


async def source(repository, identifier="progress-source", **kwargs):
    return await repository.put(
        identifier,
        "我之前跟你说的那场英语考试已经结束了",
        key="english-exam-progress:" + identifier,
        kind="recent_event",
        **kwargs,
    )


async def discover(
    repository, memory_id, identifier="discover", *, owner=OWNER, scope=PRIVATE, **kw
):
    event = request(repository, identifier, owner=owner, scope=scope)
    result = await repository.memory.episode_candidates(
        owner, scope, memory_id, request_event=event, run_id=repository.run, **kw
    )
    finish(repository, event)
    return result


async def inspect(repository, candidate_id, identifier="inspect", *, owner=OWNER, scope=PRIVATE):
    event = request(repository, identifier, owner=owner, scope=scope)
    result = await repository.memory.episode_link(
        owner, scope, candidate_id, request_event=event, run_id=repository.run
    )
    finish(repository, event)
    return result


def statement(item, action="confirm"):
    memory_id, episode = item["memory_id"], item["episode_id"]
    return {
        "confirm": f"我确认记忆 {memory_id} 属于事件 {episode}",
        "reject": f"我确认记忆 {memory_id} 不属于事件 {episode}",
        "withdraw": f"我撤销记忆 {memory_id} 与事件 {episode} 的关联",
    }[action]


async def decide(repository, item, action="confirm", identifier="decision", *, text=None, **kw):
    owner, scope = kw.pop("owner", OWNER), kw.pop("scope", PRIVATE)
    event = request(repository, identifier, owner=owner, scope=scope)
    result = await repository.memory.decide_episode_link(
        owner,
        scope,
        item["candidate_id"],
        action,
        text if text is not None else statement(item, action),
        request_event=event,
        run_id=repository.run,
        **kw,
    )
    finish(repository, event)
    return result


async def setup_link(repository):
    episode = await start(repository, topic="英语考试")
    memory_id = await source(repository)
    found = await discover(repository, memory_id)
    assert found["status"] == "available"
    item = next(item for item in found["items"] if item["episode_id"] == episode["episode_id"])
    return episode, memory_id, item


def formal_edges(repository, *, active=True):
    return [
        edge
        for edge in repository.rows("memory_associations")
        if edge["relation_type"] == "co_occurs" and (not active or edge["status"] == "active")
    ]


def metadata_only(item):
    assert not any(key in item for key in ("content", "evidence", "statement", "tokens"))
    assert "那场英语考试已经结束" not in str(item)


async def test_candidate_is_metadata_only_and_does_not_merge_or_change_sources(repository):
    episode, memory_id, item = await setup_link(repository)
    assert item["status"] == "possible"
    assert item["source_revision_id"] == head(repository, memory_id)
    assert item["episode_revision_id"] == head(repository, episode["episode_id"])
    assert formal_edges(repository) == []
    assert (
        len(repository.revisions(memory_id))
        == len(repository.revisions(episode["episode_id"]))
        == 1
    )
    assert row(repository, item["candidate_id"])["epistemic"] == "inferred"
    metadata_only(item)


async def test_two_similar_exams_produce_separate_possible_candidates(repository):
    first = await start(repository, "exam-one", topic="英语考试")
    second = await start(repository, "exam-two", topic="英语考试")
    memory_id = await source(repository)
    result = await discover(repository, memory_id)
    assert {item["episode_id"] for item in result["items"]} == {
        first["episode_id"],
        second["episode_id"],
    }
    assert all(item["status"] == "possible" for item in result["items"])
    assert formal_edges(repository) == []


async def test_confirmation_binds_exact_root_source_and_confirmation_revisions(repository):
    episode, memory_id, item = await setup_link(repository)
    result = await decide(repository, item)
    assert result["status"] == "confirmed"
    info = (await inspect(repository, item["candidate_id"]))["item"]
    assert info["status"] == "confirmed"
    assert info["source_revision_id"] == item["source_revision_id"]
    assert info["decision_event"] == "decision"
    (edge,) = formal_edges(repository)
    assert edge["source_revision"] == head(repository, episode["episode_id"])
    assert edge["target_revision"] == head(repository, memory_id)
    assert edge["evidence_revision"] == head(repository, item["candidate_id"])
    assert row(repository, item["candidate_id"])["epistemic"] == "inferred"
    metadata_only(info)


async def test_repeated_new_message_confirmation_does_not_add_versions_or_confidence(repository):
    episode, memory_id, item = await setup_link(repository)
    assert (await decide(repository, item))["status"] == "confirmed"
    candidate_versions = repository.revisions(item["candidate_id"])
    source_versions, root_versions = (
        repository.revisions(memory_id),
        repository.revisions(episode["episode_id"]),
    )
    result = await decide(repository, item, identifier="repeat-confirmation")
    assert result["status"] == "already_recorded"
    assert repository.revisions(item["candidate_id"]) == candidate_versions
    assert repository.revisions(memory_id) == source_versions
    assert repository.revisions(episode["episode_id"]) == root_versions
    assert len(formal_edges(repository)) == 1


async def test_concurrent_same_confirmation_event_only_creates_one_membership(repository):
    _, _, item = await setup_link(repository)
    event = request(repository, "concurrent-confirm")
    results = await asyncio.gather(
        *(
            repository.memory.decide_episode_link(
                OWNER,
                PRIVATE,
                item["candidate_id"],
                "confirm",
                statement(item),
                request_event=event,
                run_id=repository.run,
            )
            for _ in range(3)
        )
    )
    finish(repository, event)
    assert sum(result["status"] == "confirmed" for result in results) == 1
    assert len(formal_edges(repository)) == 1
    assert len(repository.revisions(item["candidate_id"])) == 2


async def test_same_source_cannot_silently_confirm_membership_in_two_exams(repository):
    await start(repository, "exam-one", topic="英语考试")
    await start(repository, "exam-two", topic="英语考试")
    memory_id = await source(repository)
    first, second = (await discover(repository, memory_id))["items"]
    assert (await decide(repository, first))["status"] == "confirmed"
    result = await decide(repository, second, identifier="ambiguous-second-confirm")
    assert result["status"] in {"denied", "insufficient"}
    assert len(formal_edges(repository)) == 1


async def test_explicit_different_event_decision_is_not_membership(repository):
    _, _, item = await setup_link(repository)
    assert (await decide(repository, item, "reject"))["status"] == "different"
    report = await inspect(repository, item["candidate_id"])
    assert report["item"]["status"] == "different"
    assert formal_edges(repository) == []
    assert (await discover(repository, item["memory_id"], "rediscover-rejection"))["items"][0][
        "status"
    ] == "different"


async def test_wrong_membership_can_be_withdrawn_without_deleting_independent_sources(repository):
    episode, memory_id, item = await setup_link(repository)
    await decide(repository, item)
    originals = repository.revisions(memory_id), repository.revisions(episode["episode_id"])
    assert (await decide(repository, item, "withdraw", "withdraw"))["status"] == "withdrawn"
    assert (await inspect(repository, item["candidate_id"]))["item"]["status"] == "withdrawn"
    assert formal_edges(repository) == []
    assert (
        repository.revisions(memory_id),
        repository.revisions(episode["episode_id"]),
    ) == originals
    assert len(repository.revisions(item["candidate_id"])) == 3


async def test_repeated_withdrawal_is_idempotent(repository):
    _, _, item = await setup_link(repository)
    await decide(repository, item)
    await decide(repository, item, "withdraw", "withdraw")
    before = repository.revisions(item["candidate_id"])
    assert (await decide(repository, item, "withdraw", "withdraw-again"))[
        "status"
    ] == "already_recorded"
    assert repository.revisions(item["candidate_id"]) == before


@pytest.mark.parametrize("text", ["模型建议关联", "我猜属于同一场考试"])
async def test_model_suggestion_or_guess_cannot_confirm_membership(repository, text):
    _, _, item = await setup_link(repository)
    before = repository.revisions(item["candidate_id"])
    result = await decide(repository, item, text=text)
    assert result["status"] in {"denied", "insufficient"}
    assert formal_edges(repository) == []
    assert repository.revisions(item["candidate_id"]) == before


async def test_confirmation_cannot_bind_different_ids_than_the_candidate(repository):
    _, _, item = await setup_link(repository)
    result = await decide(repository, item, text=statement({**item, "episode_id": "0" * 32}))
    assert result["status"] in {"denied", "insufficient"}
    assert formal_edges(repository) == []


async def test_nonprocessing_request_cannot_discover_or_confirm(repository):
    _, memory_id, item = await setup_link(repository)
    event = repository.source("already-finished")
    before = repository.rows("memories")
    found = await repository.memory.episode_candidates(
        OWNER, PRIVATE, memory_id, request_event=event, run_id=repository.run
    )
    result = await repository.memory.decide_episode_link(
        OWNER,
        PRIVATE,
        item["candidate_id"],
        "confirm",
        statement(item),
        request_event=event,
        run_id=repository.run,
    )
    assert found["status"] in {"denied", "unavailable"}
    assert result["status"] == "denied"
    assert repository.rows("memories") == before


@pytest.mark.parametrize("owner,scope", [("qq:another", PRIVATE), (OWNER, GROUP)])
async def test_private_candidate_lookup_confirmation_and_discovery_are_scene_bound(
    repository, owner, scope
):
    _, memory_id, item = await setup_link(repository)
    assert (await inspect(repository, item["candidate_id"], owner=owner, scope=scope))[
        "status"
    ] == "unavailable"
    assert (
        await decide(repository, item, identifier="wrong-scene-decision", owner=owner, scope=scope)
    )["status"] == "denied"
    found = await discover(repository, memory_id, "wrong-scene-discovery", owner=owner, scope=scope)
    assert found["status"] in {"unavailable", "denied"}
    assert formal_edges(repository) == []


async def test_unrelated_topic_does_not_create_unbounded_candidates(repository):
    await start(repository, topic="旅行计划", statement="我准备参加旅行")
    memory_id = await source(repository)
    report = await discover(repository, memory_id)
    assert report["status"] == "available" and report["items"] == []


@pytest.mark.parametrize("limit", [0, 6, True])
async def test_candidate_limit_is_explicit_and_strict(repository, limit):
    await start(repository, topic="英语考试")
    memory_id = await source(repository)
    event = request(repository, "invalid-limit")
    before = repository.rows("memories")
    with pytest.raises((ValueError, TypeError)):
        await repository.memory.episode_candidates(
            OWNER, PRIVATE, memory_id, request_event=event, run_id=repository.run, limit=limit
        )
    assert repository.rows("memories") == before


async def test_candidate_output_limit_preserves_ambiguity_and_marks_truncation(repository):
    for number in range(7):
        await start(repository, f"exam-{number}", topic="英语考试")
    memory_id = await source(repository)
    report = await discover(repository, memory_id, limit=2)
    assert len(report["items"]) == 2 and report["truncated"]
    assert all(item["status"] == "possible" for item in report["items"])
    assert formal_edges(repository) == []


async def test_source_new_head_cannot_borrow_its_old_confirmed_association(repository):
    _, memory_id, item = await setup_link(repository)
    await decide(repository, item)
    repository.source("revised-source")
    with repository.store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        before_update(conn, memory_id)
        text = "我参加的是另一场英语考试"
        conn.execute(
            "UPDATE memories SET content=?,evidence=?,source_event=?,tokens=? WHERE id=?",
            (text, text, "revised-source", tokenize(text), memory_id),
        )
        capture(
            conn,
            memory_id,
            writer="test.source_revision",
            source_kind="user_direct",
            write_kind="update",
        )
    report = await inspect(repository, item["candidate_id"])
    assert report["status"] == "available" and report["item"]["status"] == "invalidated"
    assert report["item"]["source_revision_id"] == item["source_revision_id"]
    assert report["item"]["source_revision_id"] != head(repository, memory_id)
    assert formal_edges(repository) == []


async def test_withdrawn_exact_association_is_not_treated_as_confirmed(repository):
    _, _, item = await setup_link(repository)
    await decide(repository, item)
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE memory_associations SET status='withdrawn' WHERE relation_type='co_occurs'"
        )
    report = await inspect(repository, item["candidate_id"])
    assert report["item"]["status"] == "invalidated"


@pytest.mark.parametrize("target", ["source", "episode", "candidate"])
async def test_privacy_deletion_cleans_link_history_and_fts_without_deleting_other_root(
    repository, target
):
    episode, memory_id, item = await setup_link(repository)
    await decide(repository, item)
    deleted = {
        "source": memory_id,
        "episode": episode["episode_id"],
        "candidate": item["candidate_id"],
    }[target]
    assert await repository.memory.delete(OWNER, PRIVATE, deleted)
    assert (await inspect(repository, item["candidate_id"]))["status"] == "unavailable"
    assert repository.revisions(item["candidate_id"]) == []
    assert not any(
        entry["memory_id"] == item["candidate_id"] for entry in repository.rows("memory_fts")
    )
    assert formal_edges(repository) == []
    remaining = {record["id"] for record in repository.rows("memories")}
    if target != "source":
        assert memory_id in remaining
    if target != "episode":
        assert episode["episode_id"] in remaining
    assert "那场英语考试已经结束" not in str(repository.rows("audit"))


async def test_revoking_confirmation_source_removes_relationship_but_keeps_original_memory(
    repository,
):
    episode, memory_id, item = await setup_link(repository)
    await decide(repository, item)
    assert await repository.memory.revoke_source(OWNER, PRIVATE, item["candidate_id"])
    assert formal_edges(repository) == []
    assert row(repository, memory_id) and row(repository, episode["episode_id"])
    assert (await inspect(repository, item["candidate_id"]))["status"] == "unavailable"


async def test_shared_source_does_not_authorize_private_event_link_history(repository):
    _, memory_id, item = await setup_link(repository)
    await decide(repository, item)
    assert await repository.memory.share(OWNER, PRIVATE, memory_id) == memory_id
    report = await inspect(repository, item["candidate_id"], scope=GROUP)
    assert report["status"] == "unavailable"
    assert await repository.memory.share(OWNER, PRIVATE, memory_id, revoke=True) == memory_id
    assert (await inspect(repository, item["candidate_id"], "after-unshare"))[
        "status"
    ] == "unavailable"


async def test_restart_preserves_confirmed_version_and_event_query_association(repository):
    episode, _, item = await setup_link(repository)
    await decide(repository, item)
    before = (await inspect(repository, item["candidate_id"]))["item"]
    reopened = Repository(repository.store.path)
    after = (await inspect(reopened, item["candidate_id"], "after-restart"))["item"]
    assert after["status"] == "confirmed"
    assert after["source_revision_id"] == before["source_revision_id"]
    event = request(reopened, "episode-after-restart")
    report = await reopened.memory.episode(
        OWNER, PRIVATE, episode["episode_id"], request_event=event, run_id=reopened.run
    )
    assert any(
        link["candidate_id"] == item["candidate_id"] and link["status"] == "confirmed"
        for link in report["associations"]["items"]
    )
    assert report["current_state"] == "planned"  # Membership is not a new outcome assertion.
    with reopened.store._connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 8
        integrity_check(conn)


async def test_discovery_confirmation_and_query_do_not_replay_social_or_goal_state(repository):
    episode = await start(repository, topic="英语考试")
    memory_id = await source(repository)
    with repository.store._connect() as conn:
        SocialService(repository.store).apply(
            conn,
            "progress-source",
            OWNER,
            PRIVATE,
            {
                "kind": "friendly",
                "emotion": "warmth",
                "intensity": 0.4,
                "importance": 0.4,
                "confidence": 1.0,
                "evidence": row(repository, memory_id)["content"],
            },
            memory_id,
        )
    tables = (
        "persona",
        "persona_history",
        "social_events",
        "goals",
        "goal_history",
        "activities",
        "activity_decisions",
        "qq_operations",
    )
    before = {name: repository.rows(name) for name in tables}
    item = (await discover(repository, memory_id))["items"][0]
    await decide(repository, item)
    await inspect(repository, item["candidate_id"])
    event = request(repository, "episode-view-no-replay")
    report = await repository.memory.episode(
        OWNER, PRIVATE, episode["episode_id"], request_event=event, run_id=repository.run
    )
    assert report["current_state"] == "planned"
    assert {name: repository.rows(name) for name in tables} == before
    assert len(repository.revisions(memory_id)) == 1


async def test_already_registered_episode_stage_does_not_become_another_event_candidate(repository):
    one = await start(repository, "exam-one", topic="英语考试")
    await start(repository, "exam-two", topic="英语考试")
    report = await discover(repository, one["step_id"])
    assert report["status"] in {"unavailable", "denied"} or report["items"] == []


@pytest.mark.parametrize("source_kind", ["ai_inference", "third_party"])
async def test_inference_or_third_party_source_cannot_be_upgraded_by_membership_confirmation(
    repository, source_kind
):
    await start(repository, topic="英语考试")
    memory_id = await source(repository)
    repository.source("unconfirmed-evidence")
    with repository.store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        before_update(conn, memory_id)
        conn.execute(
            "UPDATE memories SET epistemic='inferred',source_event=? WHERE id=?",
            ("unconfirmed-evidence", memory_id),
        )
        capture(
            conn,
            memory_id,
            writer="test.unconfirmed_source",
            source_kind=source_kind,
            write_kind="update",
        )
    before = repository.revisions(memory_id)
    item = (await discover(repository, memory_id))["items"][0]
    assert item["status"] == "insufficient"
    result = await decide(repository, item)
    assert result["status"] == "insufficient"
    assert repository.revisions(memory_id) == before
    assert formal_edges(repository) == []


async def test_two_records_from_one_source_event_do_not_count_as_multiple_confirmed_evidence(
    repository,
):
    await start(repository, topic="英语考试")
    event = repository.source("one-report-two-records")
    texts = ["我参加的英语考试已经结束了", "我的英语考试成绩公布了"]
    prompt = "。".join(texts)
    epoch = (await repository.memory.prepare(OWNER, PRIVATE, prompt)).epoch
    assert await repository.memory.commit_turn(
        OWNER,
        PRIVATE,
        event,
        prompt,
        "收到",
        [
            MemoryDraft(
                kind="recent_event", key=f"exam-report:{index}", content=text, evidence=text
            )
            for index, text in enumerate(texts)
        ],
        epoch,
        turns=0,
    )
    records = [
        record for record in repository.rows("memories") if record["key"].startswith("exam-report:")
    ]
    assert len(records) == 2
    first = (await discover(repository, records[0]["id"]))["items"][0]
    second = (await discover(repository, records[1]["id"], "second-discovery"))["items"][0]
    assert (await decide(repository, first))["status"] == "confirmed"
    result = await decide(repository, second, identifier="second-source-confirm")
    assert result["status"] in {"already_recorded", "insufficient", "denied"}
    assert len(formal_edges(repository)) == 1
    assert records[0]["source_event"] == records[1]["source_event"]
    assert json.loads(row(repository, first["candidate_id"])["content"])


async def test_revoked_media_dependency_blocks_link_query_and_confirmation_without_payload_leak(
    repository,
):
    settings = Settings()
    settings.tools.enabled = settings.vision.enabled = True
    settings.tools.allowed_names = ["vision.analyze"]
    settings.tools.allowed_scopes = [PRIVATE]
    repository.memory.settings = settings
    await start(repository, topic="英语考试")
    memory_id = await source(repository)
    media_event = repository.source("private-exam-media")
    digest = "a" * 64
    with repository.store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        VisionService.persist(
            conn,
            {
                "event_id": media_event,
                "actor": OWNER,
                "scope": PRIVATE,
                "provider_id": "private-vision-provider",
                "local": True,
                "guess": VisualGuess(summary="可能是私密EMBER英语考试图片", confidence=0.5),
                "images": [{"sha256": digest, "source": "qq-image:sha256:" + digest}],
            },
        )
    media_id = next(
        record["id"]
        for record in repository.rows("memories")
        if record["source_event"] == media_event
    )
    with repository.store._connect() as conn:
        conn.execute("INSERT INTO memory_links VALUES(?,?)", (media_id, memory_id))
    item = (await discover(repository, memory_id))["items"][0]
    assert (await decide(repository, item))["status"] == "confirmed"
    before = repository.revisions(item["candidate_id"])
    settings.vision.enabled = False
    hidden = await inspect(repository, item["candidate_id"])
    denied = await decide(repository, item, identifier="media-revoked-confirm")
    assert hidden["status"] == "unavailable" and denied["status"] == "denied"
    for result in (hidden, denied):
        assert "EMBER" not in str(result) and "private-vision-provider" not in str(result)
    assert repository.revisions(item["candidate_id"]) == before


async def test_c2_reprojected_fact_uses_primary_proof_and_loses_link_when_last_proof_withdrawn(
    repository,
):
    first, second, fact = await evidence_pair(repository)
    assert (await withdraw(repository, first))["status"] == "withdrawn"
    finish(repository, "withdraw")
    current = repository.revisions(fact)[-1]
    assert current["writer"] == "memory.evidence_reassessment"
    assert current["source_kind"] == "unconfirmed" and current["epistemic"] == "reported"
    await start(repository, topic="上海住所", statement="我准备搬到上海")
    item = (await discover(repository, fact))["items"][0]
    assert item["status"] == "possible"
    assert (await decide(repository, item))["status"] == "confirmed"
    assert (await withdraw(repository, second, identifier="withdraw-last-proof"))[
        "status"
    ] == "withdrawn"
    finish(repository, "withdraw-last-proof")
    info = await inspect(repository, item["candidate_id"])
    assert info["status"] == "unavailable" or info["item"]["status"] == "invalidated"
    assert (await decide(repository, item, identifier="try-stale-proof"))["status"] in {
        "denied",
        "insufficient",
    }
    assert formal_edges(repository) == []


async def test_distinct_concurrent_confirmation_messages_cannot_assign_source_to_two_events(
    repository,
):
    await start(repository, "exam-one", topic="英语考试")
    await start(repository, "exam-two", topic="英语考试")
    memory_id = await source(repository)
    items = (await discover(repository, memory_id))["items"]
    assert len(items) == 2
    events = [request(repository, f"competing-confirm-{index}") for index in range(2)]
    results = await asyncio.gather(
        *(
            repository.memory.decide_episode_link(
                OWNER,
                PRIVATE,
                item["candidate_id"],
                "confirm",
                statement(item),
                request_event=event,
                run_id=repository.run,
            )
            for item, event in zip(items, events, strict=True)
        )
    )
    for event in events:
        finish(repository, event)
    assert sum(result["status"] == "confirmed" for result in results) == 1
    assert len(formal_edges(repository)) == 1
