"""C3-A trusted evidence metadata over synthetic SQLite, never model authority."""

from datetime import UTC, datetime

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
    row,
    withdraw,
)
from test_evidence_reassessment import evidence_pair

from nianqing.config import Settings
from nianqing.goals import GoalDraft, GoalService
from nianqing.persona import PersonaService
from nianqing.social import SocialService
from nianqing.vision import VisionService, VisualGuess


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "evidence-query.sqlite3")


async def query(repository, memory_id, identifier="query", *, owner=OWNER, scope=PRIVATE, **kwargs):
    event = request(repository, identifier, owner=owner, scope=scope)
    return await repository.memory.evidence(
        owner, scope, memory_id, request_event=event, run_id=repository.run, **kwargs
    )


def head(repository, memory_id):
    return repository.revisions(memory_id)[-1]["id"]


def supported(result):
    return [entry for entry in result["sources"] if entry["supports_current"]]


def assert_metadata_only(result):
    assert not any(
        key in entry
        for entry in result["sources"]
        for key in ("content", "evidence", "statement", "confirmation", "provider_id")
    )


async def summary_sources(repository):
    first = await repository.put("tea", "我喜欢喝乌龙茶", key="preference:饮品")
    second = await repository.put("cats", "我喜欢猫", key="preference:动物")
    summary = await repository.memory.summarize(OWNER, PRIVATE, [first, second])
    return first, second, summary


async def test_new_summary_records_exact_sources_and_query_matches_frozen_versions(repository):
    first, second, summary = await summary_sources(repository)
    summary_head = head(repository, summary)
    exact = [
        edge
        for edge in repository.rows("memory_associations")
        if edge["source_revision"] == summary_head and edge["relation_type"] == "derived_from"
    ]
    assert len(exact) == 2
    assert {edge["target_revision"] for edge in exact} == {
        head(repository, first),
        head(repository, second),
    }
    assert all(edge["evidence_revision"] == edge["target_revision"] for edge in exact)
    result = await query(repository, summary)
    assert result["status"] == "available" and result["current_revision_id"] == summary_head
    assert {entry["revision_id"] for entry in supported(result)} == {
        head(repository, first),
        head(repository, second),
    }
    assert all(entry["bound_revision_id"] == summary_head for entry in supported(result))
    assert result["independent_sources"] == 2
    assert_metadata_only(result)


async def test_c2_primary_and_supplementary_are_bound_to_the_exact_current_fact(repository):
    first, second, fact = await evidence_pair(repository)
    result = await query(repository, fact)
    active = supported(result)
    assert {entry["memory_id"] for entry in active} == {first, second}
    assert {entry["role"] for entry in active} == {"primary", "supplementary"}
    assert {entry["revision_id"] for entry in active} == {
        head(repository, first),
        head(repository, second),
    }
    assert all(entry["bound_revision_id"] == head(repository, fact) for entry in active)
    assert result["independent_sources"] == 2
    assert_metadata_only(result)


async def test_reassessment_keeps_independent_proof_and_labels_withdrawn_history(repository):
    first, second, fact = await evidence_pair(repository)
    old_head = head(repository, fact)
    await withdraw(repository, first)
    finish(repository, "withdraw")
    result = await query(repository, fact)
    assert result["status"] == "available" and result["current_revision_id"] != old_head
    assert {entry["memory_id"] for entry in supported(result)} == {second}
    assert all(
        entry["bound_revision_id"] == result["current_revision_id"] for entry in supported(result)
    )
    assert result["independent_sources"] == 1
    assert any(
        entry["memory_id"] == first
        and entry["status"] == "withdrawn"
        and not entry["supports_current"]
        for entry in result["sources"]
    )


async def test_corrected_source_is_not_a_current_support_or_new_confirmation(repository):
    first, second, fact = await evidence_pair(repository)
    correction = "我可能准备搬到广州"
    event = request(repository, "correct-source")
    assert await repository.memory.correct(OWNER, PRIVATE, first, correction, event, correction)
    finish(repository, event)
    result = await query(repository, fact)
    assert {entry["memory_id"] for entry in supported(result)} == {second}
    assert any(
        entry["memory_id"] == first
        and entry["status"] in {"corrected", "pending"}
        and not entry["supports_current"]
        for entry in result["sources"]
    )
    assert result["independent_sources"] == 1


async def test_one_real_event_cannot_be_counted_as_multiple_independent_evidence(repository):
    first = await candidate(repository)
    second = await candidate(repository, "我可能住在上海", identifier="candidate-b")
    fact = (await confirm(repository, first, identifier="proof-a"))["memory_id"]
    confirmation = await repository.memory.confirm_claim(
        OWNER, PRIVATE, second, "我目前住在上海", request_event="proof-a", run_id=repository.run
    )
    assert confirmation["status"] == "confirmed"
    finish(repository, "proof-a")
    result = await query(repository, fact)
    assert result["independent_sources"] == 1
    assert len({entry["source_event"] for entry in supported(result)}) == 1
    assert sum(entry["independent"] for entry in supported(result)) == 1
    assert {entry["memory_id"] for entry in supported(result)} <= {first, second}


@pytest.mark.parametrize("kind", ["ai_inference", "third_party", "unconfirmed"])
async def test_non_direct_claim_sources_never_count_as_trusted_current_support(repository, kind):
    _, second, fact = await evidence_pair(repository)
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE memory_revision_provenance SET source_kind=? WHERE revision_id=?",
            (kind, head(repository, second)),
        )
    result = await query(repository, fact)
    assert second not in {entry["memory_id"] for entry in supported(result)}
    assert result["independent_sources"] == 1
    assert row(repository, second)["epistemic"] == "inferred"
    assert_metadata_only(result)


@pytest.mark.parametrize(
    "failure", ["missing_event", "wrong_actor", "wrong_scope", "wrong_run", "completed", "stopped"]
)
async def test_query_requires_actual_processing_owner_scene_and_current_run(repository, failure):
    memory_id = await repository.put("source", "我喜欢喝茶")
    event, run_id = "not-a-real-event", repository.run
    if failure == "wrong_actor":
        event = request(repository, "forged-actor", owner="qq:another")
    elif failure == "wrong_scope":
        event = request(repository, "forged-scope", scope=GROUP)
    elif failure != "missing_event":
        event = request(repository, "query-request")
        if failure == "wrong_run":
            with repository.store._connect() as conn:
                conn.execute(
                    "INSERT INTO runs VALUES('unrelated-run',?,NULL)",
                    (datetime.now(UTC).isoformat(),),
                )
            run_id = "unrelated-run"
        elif failure == "completed":
            finish(repository, event)
        else:
            repository.store._stop(repository.run)
    result = await repository.memory.evidence(
        OWNER, PRIVATE, memory_id, request_event=event, run_id=run_id
    )
    assert result["status"] == "unavailable"
    assert result["sources"] == result["derived"] == []
    assert "memory_id" not in result and "current_revision_id" not in result


async def test_current_sharing_does_not_grant_cross_scene_or_other_person_evidence_history(
    repository,
):
    memory_id = await repository.put("private", "我喜欢私密EMBER口味")
    await repository.memory.share(OWNER, PRIVATE, memory_id)
    for number, (owner, scope) in enumerate(
        [(OWNER, GROUP), (OWNER, "group:another"), ("qq:another", PRIVATE)]
    ):
        result = await query(repository, memory_id, f"cross-{number}", owner=owner, scope=scope)
        assert result["status"] == "unavailable" and result["sources"] == []
        assert "EMBER" not in str(result)
    await repository.memory.share(OWNER, PRIVATE, memory_id, revoke=True)
    assert (await query(repository, memory_id, "still-other", scope=GROUP))[
        "status"
    ] == "unavailable"
    assert (await query(repository, memory_id, "original-scene"))["status"] == "available"


@pytest.mark.parametrize("deleted", ["evidence", "fact"])
async def test_privacy_delete_cannot_be_reopened_through_evidence_or_derived_query(
    repository, deleted
):
    first, second, fact = await evidence_pair(repository)
    await query(repository, fact, "before-delete")
    assert await repository.memory.delete(OWNER, PRIVATE, first if deleted == "evidence" else fact)
    for index, identifier in enumerate((first, second, fact)):
        result = await query(repository, identifier, f"after-delete-{index}")
        assert result["status"] == "unavailable"
        assert result["sources"] == result["derived"] == []
    assert repository.rows("memory_revisions") == repository.rows("memory_associations") == []
    assert repository.rows("memory_fts") == []


async def test_repeated_queries_do_not_replay_state_or_change_versions_and_survive_restart(
    repository,
):
    _, _, fact = await evidence_pair(repository)
    persona = PersonaService(repository.store)
    await persona.ensure(Settings())
    assert await persona.change(
        "short_term", "focus", ["上海资料"], [fact], owner=OWNER, scope=PRIVATE
    )
    goals = GoalService(repository.store)
    await goals.create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="short_term",
            title="核对来源",
            reason="真实证据",
            criteria="核对完成",
            evidence_ids=[fact],
        ),
        repository.source("goal-source"),
    )
    with repository.store._connect() as conn:
        SocialService(repository.store).apply(
            conn,
            "proof-a",
            OWNER,
            PRIVATE,
            {
                "kind": "friendly",
                "emotion": "warmth",
                "intensity": 0.5,
                "importance": 0.5,
                "confidence": 1.0,
                "evidence": "我现在住在上海",
            },
            fact,
        )
    event = request(repository, "stable-query")
    tables = (
        "memories",
        "memory_revisions",
        "memory_associations",
        "memory_links",
        "persona",
        "persona_history",
        "goals",
        "social_events",
        "activities",
        "qq_operations",
    )
    before = {name: repository.rows(name) for name in tables}
    first = await repository.memory.evidence(
        OWNER, PRIVATE, fact, request_event=event, run_id=repository.run
    )
    second = await repository.memory.evidence(
        OWNER, PRIVATE, fact, request_event=event, run_id=repository.run
    )
    assert first == second
    assert {name: repository.rows(name) for name in tables} == before
    repository.store._stop(repository.run)
    reopened = Repository(repository.store.path)
    after_restart = await query(reopened, fact, "restarted-query")
    assert first["sources"] == after_restart["sources"]
    assert first["current_revision_id"] == after_restart["current_revision_id"]


@pytest.mark.parametrize("limit", [0, 21, True, 1.0])
async def test_evidence_query_limit_is_strictly_bounded(repository, limit):
    memory_id = await repository.put("source", "我喜欢喝茶")
    with pytest.raises(ValueError):
        await query(repository, memory_id, limit=limit)


async def test_existing_summary_is_marked_unbound_without_inventing_its_original_versions(
    repository,
):
    _, _, summary = await summary_sources(repository)
    with repository.store._connect() as conn:
        conn.execute(
            "DELETE FROM memory_associations WHERE source_revision=? AND relation_type='derived_from'",
            (head(repository, summary),),
        )
    before = repository.revisions(summary)
    result = await query(repository, summary)
    assert result["status"] == "available"
    assert result["sources"] and all(
        entry["status"] == "legacy_unbound" for entry in result["sources"]
    )
    assert supported(result) == [] and result["independent_sources"] == 0
    assert repository.revisions(summary) == before


async def test_stale_version_binding_identifies_current_derived_cognition_without_rebinding(
    repository,
):
    first = await repository.put("tea", "我喜欢喝茶", key="preference:饮品")
    old_source = head(repository, first)
    assert await repository.put("coffee", "我现在喜欢喝咖啡", key="preference:饮品") == first
    second = await repository.put("cats", "我喜欢猫", key="preference:动物")
    summary = await repository.memory.summarize(OWNER, PRIVATE, [first, second])
    current_summary = head(repository, summary)
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE memory_associations SET target_revision=?,evidence_revision=? WHERE source_revision=? AND target_revision=? AND relation_type='derived_from'",
            (old_source, old_source, current_summary, head(repository, first)),
        )
    result = await query(repository, summary, "summary-query")
    assert first not in {entry["memory_id"] for entry in supported(result)}
    affected = await query(repository, first, "source-query")
    assert any(
        entry["memory_id"] == summary
        and entry["affected_current"]
        and entry["source_revision_id"] == old_source
        for entry in affected["derived"]
    )
    assert head(repository, summary) == current_summary


async def test_conflicting_plan_remains_pending_without_overwriting_current_fact(repository):
    fact = await repository.put("beijing", "我住在北京", key="residence")
    claim = await candidate(repository)
    result = await query(repository, claim, "pending-query")
    assert result["status"] == "available" and result["epistemic"] == "inferred"
    assert supported(result) == [] and result["independent_sources"] == 0
    assert all(entry["status"] in {"pending", "legacy_unbound"} for entry in result["sources"])
    assert "北京" in row(repository, fact)["content"] and len(repository.revisions(fact)) == 1


async def test_ordinary_fact_exposes_valid_supplementary_confirmation_without_rewriting_head(
    repository,
):
    fact = await repository.put("ordinary-fact", "我住在上海", key="residence")
    original = head(repository, fact)
    claim = await candidate(repository)
    assert (await confirm(repository, claim))["memory_id"] == fact
    finish(repository, "confirm")
    result = await query(repository, fact)
    assert any(
        entry["memory_id"] == claim
        and entry["role"] == "supplementary"
        and entry["supports_current"]
        and entry["bound_revision_id"] == original
        for entry in result["sources"]
    )
    assert result["independent_sources"] == 2
    assert head(repository, fact) == original and len(repository.revisions(fact)) == 1


async def test_revoked_media_policy_blocks_both_source_and_derived_metadata_queries(repository):
    settings = Settings()
    settings.tools.enabled = settings.vision.enabled = True
    settings.tools.allowed_names = ["vision.analyze"]
    settings.tools.allowed_scopes = [PRIVATE]
    repository.memory.settings = settings
    derived = await repository.put("derived-source", "我喜欢天文", key="preference:话题")
    source = repository.source("media-source")
    digest = "a" * 64
    with repository.store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        VisionService.persist(
            conn,
            {
                "event_id": source,
                "actor": OWNER,
                "scope": PRIVATE,
                "provider_id": "local-vision",
                "local": True,
                "guess": VisualGuess(summary="可能是天文图片", confidence=0.5),
                "images": [{"sha256": digest, "source": "qq-image:sha256:" + digest}],
            },
        )
        conn.commit()
    media = next(
        item["id"] for item in repository.rows("memories") if item["source_event"] == source
    )
    with repository.store._connect() as conn:
        # Synthetic dependency tests ACL propagation without claiming a visual
        # model can create a verified personal fact or a new attribution rule.
        conn.execute("INSERT INTO memory_links VALUES(?,?)", (media, derived))
    assert (await query(repository, media, "media-before"))["status"] == "available"
    assert (await query(repository, derived, "derived-before"))["status"] == "available"
    versions = repository.revisions(derived)
    settings.vision.enabled = False
    for index, memory_id in enumerate((media, derived)):
        result = await query(repository, memory_id, f"revoked-media-{index}")
        assert result["status"] == "unavailable" and result["sources"] == result["derived"] == []
        assert "可能是天文图片" not in str(result) and "local-vision" not in str(result)
    assert repository.revisions(derived) == versions


async def test_wrong_evidence_pointer_is_insufficient_in_both_query_directions(repository):
    first, second, summary = await summary_sources(repository)
    summary_head, first_head = head(repository, summary), head(repository, first)
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE memory_associations SET evidence_revision=? WHERE source_revision=? AND target_revision=? AND relation_type='derived_from'",
            (head(repository, second), summary_head, first_head),
        )
    result = await query(repository, summary, "wrong-pointer-forward")
    invalid = next(entry for entry in result["sources"] if entry["memory_id"] == first)
    assert invalid["status"] == "insufficient" and not invalid["supports_current"]
    reverse = await query(repository, first, "wrong-pointer-reverse")
    affected = next(entry for entry in reverse["derived"] if entry["memory_id"] == summary)
    assert affected["current_revision_id"] == affected["bound_revision_id"] == summary_head
    assert affected["source_revision_id"] == first_head
    assert affected["status"] == "stale" and affected["affected_current"]


async def test_ai_relabelled_confirmation_cannot_be_valid_only_in_reverse_query(repository):
    _, second, fact = await evidence_pair(repository)
    evidence_head = head(repository, second)
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE memory_revision_provenance SET source_kind='ai_inference' WHERE revision_id=?",
            (evidence_head,),
        )
    result = await query(repository, fact, "invalid-provenance-forward")
    assert second not in {entry["memory_id"] for entry in supported(result)}
    assert result["independent_sources"] == 1
    reverse = await query(repository, second, "invalid-provenance-reverse")
    affected = next(
        entry
        for entry in reverse["derived"]
        if entry["memory_id"] == fact and entry["bound_revision_id"] == head(repository, fact)
    )
    assert affected["source_revision_id"] == evidence_head
    assert affected["status"] == "stale" and affected["affected_current"]
