"""C2-A evidence confirmation over synthetic SQLite; no external model or QQ."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest
from test_memory_versions import GROUP, OWNER, PRIVATE, Repository

from nianqing.config import Settings
from nianqing.goals import GoalDraft, GoalService
from nianqing.memory import MemoryDraft
from nianqing.memory_v2 import integrity_check
from nianqing.persona import PersonaService
from nianqing.social import SocialService
from nianqing.speech import SpeechService
from nianqing.vision import VisionService, VisualGuess


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "claim-evidence.sqlite3")


def row(repository, memory_id):
    return next(item for item in repository.rows("memories") if item["id"] == memory_id)


def request(repository, identifier, *, owner=OWNER, scope=PRIVATE):
    assert repository.store._claim(identifier, scope, owner, repository.run)
    return identifier


def finish(repository, identifier):
    repository.store._finish(identifier, "generated", "synthetic_fixture")


async def candidate(
    repository, statement="我可能准备搬到上海", *, identifier="proposal", key="residence"
):
    repository.source(identifier)
    epoch = (await repository.memory.prepare(OWNER, PRIVATE, statement)).epoch
    assert await repository.memory.commit_turn(
        OWNER,
        PRIVATE,
        identifier,
        statement,
        "收到这项待核实的信息。",
        [MemoryDraft(key=key, content=statement, evidence=statement, confidence=0.8)],
        epoch,
        turns=0,
    )
    return next(
        item["id"]
        for item in repository.rows("memories")
        if item["key"].startswith("claim:") and json.loads(item["content"])["claim"] == statement
    )


async def confirm(repository, claim_id, *, identifier="confirm", statement="我现在住在上海"):
    event = request(repository, identifier)
    return await repository.memory.confirm_claim(
        OWNER, PRIVATE, claim_id, statement, request_event=event, run_id=repository.run
    )


async def withdraw(repository, claim_id, *, identifier="withdraw"):
    event = request(repository, identifier)
    return await repository.memory.withdraw_evidence(
        OWNER, PRIVATE, claim_id, request_event=event, run_id=repository.run
    )


def current_facts(repository):
    return [
        item
        for item in repository.rows("memories")
        if item["kind"] == "fact" and item["epistemic"] in {"reported", "observed"}
    ]


def assert_integrity(repository):
    with repository.store._connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
        integrity_check(conn)


async def test_pending_claim_does_not_replace_or_recall_as_a_confirmed_fact(repository):
    fact = await repository.put("old-home", "我住在北京", key="residence")
    claim = await candidate(repository)
    assert "北京" in row(repository, fact)["content"]
    assert row(repository, claim)["epistemic"] == "inferred"
    assert (
        "上海" not in (await repository.memory.prepare(OWNER, PRIVATE, "居住地 上海")).memory_prompt
    )
    assert len(repository.revisions(fact)) == 1


async def test_self_confirmation_keeps_claim_identity_and_creates_reported_fact(repository):
    claim = await candidate(repository)
    original = repository.revisions(claim)[0]
    result = await confirm(repository, claim)
    assert result["status"] == "confirmed" and result["claim_id"] == claim
    fact = result["memory_id"]
    assert fact != claim
    assert row(repository, claim)["kind"] == "context"
    assert row(repository, claim)["key"] == "claim:" + claim
    assert row(repository, claim)["epistemic"] == "inferred"
    assert json.loads(row(repository, claim)["content"])["state"] == "confirmed"
    assert row(repository, fact)["epistemic"] == "reported"
    assert row(repository, fact)["source_event"] == "confirm"
    assert repository.revisions(fact)[-1]["source_kind"] == "user_direct"
    assert repository.revisions(claim)[-1]["previous_revision_id"] == original["id"]
    for revision in repository.revisions(fact):
        assert revision["event_time_start"] is None and revision["valid_from"] is None
        assert revision["asserted_at"] is None
    assert_integrity(repository)


async def test_confirmation_preserves_existing_fact_id_and_links_exact_revisions_without_cycle(
    repository,
):
    fact = await repository.put("old-home", "我住在北京", key="residence")
    claim = await candidate(repository)
    initial_claim = repository.revisions(claim)[0]
    result = await confirm(repository, claim)
    assert result["memory_id"] == fact
    old, latest = repository.revisions(fact)
    assert old["status"] == "superseded" and "北京" in old["content"]
    assert latest["status"] == "current" and latest["change_kind"] == "temporal_update"
    confirmed_claim = repository.revisions(claim)[-1]
    active = [item for item in repository.rows("memory_associations") if item["status"] == "active"]
    assert any(
        item["source_revision"] == confirmed_claim["id"]
        and item["relation_type"] == "supports"
        and item["target_revision"] == latest["id"]
        for item in active
    )
    assert any(
        item["source_revision"] == confirmed_claim["id"]
        and item["relation_type"] == "revises"
        and item["target_revision"] == initial_claim["id"]
        for item in active
    )
    with repository.store._connect() as conn:
        assert not conn.execute(
            """WITH RECURSIVE paths(start,id) AS (
            SELECT source_id,derived_id FROM memory_links UNION
            SELECT p.start,l.derived_id FROM paths p JOIN memory_links l ON l.source_id=p.id
            ) SELECT 1 FROM paths WHERE start=id LIMIT 1"""
        ).fetchone()
    assert_integrity(repository)


async def test_self_preference_confirmation_remains_a_report_not_external_verification(repository):
    claim = await candidate(repository, "我可能喜欢喝茶", key="preference:饮品")
    result = await confirm(repository, claim, statement="我喜欢喝茶")
    assert result["status"] == "confirmed"
    fact = row(repository, result["memory_id"])
    assert fact["key"] == "preference:饮品" and fact["epistemic"] == "reported"
    assert "茶" in (await repository.memory.prepare(OWNER, PRIVATE, "喜欢的饮品")).memory_prompt


async def test_unrelated_new_statement_cannot_confirm_a_different_claim_value(repository):
    claim = await candidate(repository)
    before = repository.revisions(claim)
    result = await confirm(repository, claim, statement="我现在住在广东")
    assert result["status"] in {"denied", "pending"}
    assert current_facts(repository) == []
    assert repository.revisions(claim) == before


async def test_uncertain_confirmation_keeps_uncertainty_and_cannot_replace_current_fact(repository):
    fact = await repository.put("old-home", "我住在北京", key="residence")
    claim = await candidate(repository)
    result = await confirm(repository, claim, statement="我可能现在住在上海")
    assert result["status"] in {"denied", "pending"}
    assert "北京" in row(repository, fact)["content"]
    assert len(repository.revisions(fact)) == 1


async def test_third_party_subject_cannot_become_the_authenticated_speaker(repository):
    claim = await candidate(repository, "我猜小李现在住在上海")
    assert json.loads(row(repository, claim)["content"])["source_kind"] == "third_party"
    result = await confirm(repository, claim)
    assert result["status"] in {"denied", "pending"}
    assert current_facts(repository) == []
    assert {item["id"] for item in repository.rows("persons")} == {OWNER}


async def test_unsupported_topic_stays_pending_instead_of_guessing_identity_or_value(repository):
    claim = await candidate(repository, "我可能是一名教师", key="profession")
    result = await confirm(repository, claim, statement="我是一名教师")
    assert result["status"] in {"denied", "pending"}
    assert current_facts(repository) == []
    assert len(repository.revisions(claim)) == 1


async def test_visual_and_speech_inference_cannot_self_confirm_through_claim_api(repository):
    await candidate(repository)
    digest = "a" * 64
    for kind in ("vision", "speech"):
        event = repository.source("media-" + kind)
        observation = {
            "event_id": event,
            "actor": OWNER,
            "scope": PRIVATE,
            "provider_id": "local-" + kind,
            "local": True,
        }
        if kind == "vision":
            observation.update(
                guess=VisualGuess(summary="我现在住在上海", confidence=0.5),
                images=[{"sha256": digest, "source": "qq-image:sha256:" + digest}],
            )
        else:
            observation.update(
                text="我现在住在上海",
                sha256=digest,
                source="qq-audio:sha256:" + digest,
                confidence=0.6,
            )
        with repository.store._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            (VisionService if kind == "vision" else SpeechService).persist(conn, observation)
            conn.commit()
        media = next(item for item in repository.rows("memories") if item["source_event"] == event)
        before = repository.revisions(media["id"])
        result = await confirm(repository, media["id"], identifier="confirm-" + kind)
        assert result["status"] == "denied"
        assert repository.revisions(media["id"]) == before
        assert row(repository, media["id"])["epistemic"] == "inferred"
    assert current_facts(repository) == []


async def test_commands_require_a_real_active_matching_processing_event(repository):
    claim = await candidate(repository)
    with repository.store._connect() as conn:
        conn.execute(
            "INSERT INTO runs VALUES('unrelated-run',?,NULL)", (datetime.now(UTC).isoformat(),)
        )
    for failure in ("missing", "actor", "scope", "run", "completed", "owner", "stopped"):
        event, owner, scope, run = "missing", OWNER, PRIVATE, repository.run
        if failure != "missing":
            actor = "qq:other" if failure in {"actor", "owner"} else OWNER
            event = request(
                repository,
                "bad-" + failure,
                owner=actor,
                scope=GROUP if failure == "scope" else PRIVATE,
            )
            if failure == "run":
                run = "unrelated-run"
            elif failure == "owner":
                owner = actor
            elif failure == "completed":
                finish(repository, event)
            elif failure == "stopped":
                repository.store._stop(repository.run)
        before = repository.revisions(claim)
        result = await repository.memory.confirm_claim(
            owner, scope, claim, "我现在住在上海", request_event=event, run_id=run
        )
        assert result["status"] == "denied", failure
        result = await repository.memory.withdraw_evidence(
            owner, scope, claim, request_event=event, run_id=run
        )
        assert result["status"] == "denied", failure
        assert repository.revisions(claim) == before
    assert current_facts(repository) == []


async def test_current_sharing_does_not_authorize_private_claim_confirmation_in_another_scope(
    repository,
):
    claim = await candidate(repository)
    assert await repository.memory.share(OWNER, PRIVATE, claim) == claim
    for scope in (GROUP, "group:unrelated"):
        event = request(repository, "cross-scope-" + scope, scope=scope)
        result = await repository.memory.confirm_claim(
            OWNER, scope, claim, "我现在住在上海", request_event=event, run_id=repository.run
        )
        assert result["status"] == "denied"
    assert current_facts(repository) == []
    assert len(repository.revisions(claim)) == 1


async def test_explicit_source_sharing_allows_current_fact_until_permission_is_revoked(repository):
    claim = await candidate(repository)
    assert await repository.memory.share(OWNER, PRIVATE, claim) == claim
    fact = (await confirm(repository, claim))["memory_id"]
    assert await repository.memory.share(OWNER, PRIVATE, fact) == fact
    assert "上海" in (await repository.memory.prepare(OWNER, GROUP, "上海")).memory_prompt
    assert (await confirm(repository, claim, identifier="repeat-shared-proof"))[
        "status"
    ] == "already_confirmed"
    assert await repository.memory.share(OWNER, PRIVATE, claim, revoke=True) == claim
    assert "上海" not in (await repository.memory.prepare(OWNER, GROUP, "上海")).memory_prompt


async def test_same_event_and_fresh_same_confirmation_do_not_repeat_versions_or_confidence(
    repository,
):
    claim = await candidate(repository)
    result = await confirm(repository, claim)
    fact = result["memory_id"]
    before = {
        table: repository.rows(table)
        for table in ("memory_revisions", "memory_associations", "social_events")
    }
    confidence = row(repository, fact)["confidence"]
    repeated = await repository.memory.confirm_claim(
        OWNER, PRIVATE, claim, "我现在住在上海", request_event="confirm", run_id=repository.run
    )
    assert repeated["status"] == "already_confirmed"
    assert (await confirm(repository, claim, identifier="confirm-again"))[
        "status"
    ] == "already_confirmed"
    assert {table: repository.rows(table) for table in before} == before
    assert row(repository, fact)["confidence"] == confidence


async def test_withdrawal_retracts_evidence_without_privacy_deleting_stable_roots(repository):
    claim = await candidate(repository)
    fact = (await confirm(repository, claim))["memory_id"]
    reported = repository.revisions(fact)[-1]
    result = await withdraw(repository, claim)
    assert result["status"] == "withdrawn"
    assert row(repository, claim)["kind"] == "context"
    assert row(repository, fact)["epistemic"] == "inferred"
    assert json.loads(row(repository, claim)["content"])["state"] == "revoked"
    versions = repository.revisions(fact)
    assert next(item for item in versions if item["id"] == reported["id"])["status"] == "retracted"
    assert versions[-1]["status"] == "current" and versions[-1]["change_kind"] == "revocation"
    assert "上海" not in (await repository.memory.prepare(OWNER, PRIVATE, "上海")).memory_prompt
    assert_integrity(repository)


async def test_same_event_and_repeated_withdrawal_are_idempotent(repository):
    claim = await candidate(repository)
    await confirm(repository, claim)
    assert (await withdraw(repository, claim))["status"] == "withdrawn"
    before = {
        table: repository.rows(table)
        for table in ("memory_revisions", "memory_associations", "social_events", "goals")
    }
    result = await repository.memory.withdraw_evidence(
        OWNER, PRIVATE, claim, request_event="withdraw", run_id=repository.run
    )
    assert result["status"] == "already_withdrawn"
    assert (await withdraw(repository, claim, identifier="withdraw-again"))[
        "status"
    ] == "already_withdrawn"
    assert {table: repository.rows(table) for table in before} == before


async def test_failed_original_source_is_not_usable_confirmation_evidence(repository):
    claim = await candidate(repository)
    with repository.store._connect() as conn:
        conn.execute("UPDATE events SET status='model_failed' WHERE id='proposal'")
    before = repository.revisions(claim)
    result = await confirm(repository, claim)
    assert result["status"] == "denied"
    assert repository.revisions(claim) == before and current_facts(repository) == []


async def test_withdrawing_old_evidence_does_not_revoke_a_later_independent_fact(repository):
    claim = await candidate(repository)
    fact = (await confirm(repository, claim))["memory_id"]
    await repository.put("independent-move", "我搬到广州了", key="residence")
    latest = repository.revisions(fact)[-1]
    assert (await withdraw(repository, claim))["status"] == "withdrawn"
    assert row(repository, fact)["epistemic"] == "reported"
    assert "广州" in row(repository, fact)["content"]
    assert repository.revisions(fact)[-1] == latest
    assert_integrity(repository)


async def test_reconfirmation_requires_new_evidence_and_preserves_retracted_history(repository):
    claim = await candidate(repository)
    fact = (await confirm(repository, claim))["memory_id"]
    reported = repository.revisions(fact)[-1]["id"]
    await withdraw(repository, claim)
    before = repository.revisions(fact)
    old = await repository.memory.confirm_claim(
        OWNER, PRIVATE, claim, "我现在住在上海", request_event="confirm", run_id=repository.run
    )
    assert old["status"] != "confirmed"
    assert repository.revisions(fact) == before
    result = await confirm(repository, claim, identifier="new-proof")
    assert result["status"] == "confirmed" and result["memory_id"] == fact
    assert row(repository, fact)["source_event"] == "new-proof"
    assert row(repository, fact)["epistemic"] == "reported"
    assert (
        next(item for item in repository.revisions(fact) if item["id"] == reported)["status"]
        == "retracted"
    )
    assert_integrity(repository)


async def test_withdrawal_invalidates_derived_states_without_replaying_social_events(repository):
    claim = await candidate(repository)
    fact = (await confirm(repository, claim))["memory_id"]
    finish(repository, "confirm")
    person = await repository.put("person", "我叫小林", key="name", kind="person")
    summary = await repository.memory.summarize(OWNER, PRIVATE, [fact, person])
    persona = PersonaService(repository.store)
    await persona.ensure(Settings())
    assert await persona.change(
        "short_term", "focus", ["上海话题"], [fact], owner=OWNER, scope=PRIVATE
    )
    goals = GoalService(repository.store)
    goal = await goals.create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="short_term",
            title="上海资料回顾",
            reason="来自陈述",
            criteria="核对资料",
            evidence_ids=[summary],
        ),
        repository.source("goal-source"),
    )
    social = SocialService(repository.store)
    with repository.store._connect() as conn:
        social.apply(
            conn,
            "confirm",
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
        now = datetime.now(UTC)
        conn.execute(
            """INSERT INTO activities
            (id,owner,scope,kind,goal_id,status,planned_at,due_at,expires_at,evidence,payload,result,decision,dedup_key)
            VALUES('derived-activity',?,?, 'review',?,'pending',?,?,?,?,?,'{}',?,'claim-proof-review')""",
            (
                OWNER,
                PRIVATE,
                goal.id,
                now.isoformat(),
                now.isoformat(),
                (now + timedelta(hours=1)).isoformat(),
                json.dumps([summary]),
                "{}",
                "来自证据",
            ),
        )
    assert len(await social.history(OWNER, PRIVATE)) == 1
    # Simulate an additional legacy dependency after valid source registration.
    # The new writer must not consume an already inconsistent summary.
    with repository.store._connect() as conn:
        conn.execute("INSERT INTO memory_links VALUES(?,?)", (claim, summary))
    assert (await withdraw(repository, claim))["status"] == "withdrawn"
    assert repository.revisions(summary) == []
    assert (await persona.get()).short_term.focus == []
    assert await goals.get(goal.id, OWNER, PRIVATE) is None
    assert repository.rows("activities") == []
    assert await social.history(OWNER, PRIVATE) == []
    assert (await social.relationship(OWNER, PRIVATE)).trust == 50
    snapshot = {
        table: repository.rows(table)
        for table in ("social_events", "persona", "goals", "activities")
    }
    await withdraw(repository, claim, identifier="withdraw-repeat")
    assert {table: repository.rows(table) for table in snapshot} == snapshot


async def test_correcting_confirmed_claim_withdraws_old_proof_and_captures_once(repository):
    claim = await candidate(repository)
    fact = (await confirm(repository, claim))["memory_id"]
    before = len(repository.revisions(claim))
    source = request(repository, "correct-proof")
    correction = "我之前说错了，我可能准备搬到广州"
    assert await repository.memory.correct(OWNER, PRIVATE, claim, correction, source, correction)
    assert (
        row(repository, claim)["kind"] == "context"
        and row(repository, claim)["epistemic"] == "inferred"
    )
    assert json.loads(row(repository, claim)["content"])["state"] == "pending"
    assert len(repository.revisions(claim)) == before + 1
    assert row(repository, fact)["epistemic"] == "inferred"
    assert "上海" not in (await repository.memory.prepare(OWNER, PRIVATE, "上海")).memory_prompt
    snapshot = repository.revisions(claim)
    assert await repository.memory.correct(OWNER, PRIVATE, claim, correction, source, correction)
    assert repository.revisions(claim) == snapshot
    assert_integrity(repository)


async def test_privacy_delete_of_claim_cleans_fact_history_fts_and_derived_summary(repository):
    claim = await candidate(repository)
    fact = (await confirm(repository, claim))["memory_id"]
    person = await repository.put("person", "我叫小林", key="name", kind="person")
    summary = await repository.memory.summarize(OWNER, PRIVATE, [fact, person])
    assert await repository.memory.delete(OWNER, PRIVATE, claim)
    removed = {claim, fact, summary}
    assert not removed & {item["id"] for item in repository.rows("memories")}
    assert not removed & {item["memory_id"] for item in repository.rows("memory_revisions")}
    assert not removed & {item["memory_id"] for item in repository.rows("memory_fts")}
    assert repository.rows("memory_associations") == []
    assert "上海" not in (await repository.memory.prepare(OWNER, PRIVATE, "上海")).memory_prompt
    assert "上海" not in json.dumps(repository.rows("audit"), ensure_ascii=False)
    assert not await repository.memory.delete(OWNER, PRIVATE, claim)
    assert_integrity(repository)


async def test_privacy_delete_of_confirmed_fact_also_cleans_its_linked_claim(repository):
    claim = await candidate(repository)
    fact = (await confirm(repository, claim))["memory_id"]
    assert await repository.memory.delete(OWNER, PRIVATE, fact)
    assert repository.revisions(claim) == repository.revisions(fact) == []
    assert not {claim, fact} & {item["memory_id"] for item in repository.rows("memory_fts")}
    assert repository.rows("memory_associations") == []
    assert_integrity(repository)


async def test_sharing_current_fact_never_grants_private_evidence_history_and_revoke_hides_it(
    repository,
):
    fact = await repository.put("old-home", "我住在北京", key="residence")
    claim = await candidate(repository)
    await confirm(repository, claim)
    finish(repository, "confirm")
    assert await repository.memory.share(OWNER, PRIVATE, fact) is None
    assert "上海" not in (await repository.memory.prepare(OWNER, GROUP, "居住地")).memory_prompt
    event = request(repository, "group-history", scope=GROUP)
    assert (
        await repository.memory.history(
            OWNER, GROUP, fact, request_event=event, run_id=repository.run
        )
        == []
    )
    assert (
        await repository.memory.history(
            OWNER, GROUP, claim, request_event=event, run_id=repository.run
        )
        == []
    )
    await repository.memory.share(OWNER, PRIVATE, fact, revoke=True)
    assert (await repository.memory.prepare(OWNER, GROUP, "上海")).memories == []
    assert row(repository, claim)["origin_scope"] == PRIVATE


async def test_restart_preserves_confirmed_then_withdrawn_heads_and_schema8_compatibility(
    repository,
):
    claim = await candidate(repository)
    fact = (await confirm(repository, claim))["memory_id"]
    finish(repository, "confirm")
    before = repository.revisions(fact)
    restarted = Repository(repository.store.path)
    assert restarted.revisions(fact) == before
    assert row(restarted, fact)["epistemic"] == "reported"
    await withdraw(restarted, claim)
    finish(restarted, "withdraw")
    withdrawn = restarted.revisions(fact)
    again = Repository(repository.store.path)
    assert again.revisions(fact) == withdrawn
    assert row(again, fact)["epistemic"] == "inferred"
    assert json.loads(row(again, claim)["content"])["state"] == "revoked"
    assert "上海" not in (await again.memory.prepare(OWNER, PRIVATE, "上海")).memory_prompt
    assert_integrity(again)


async def test_retracted_report_is_not_resurrected_through_trusted_history(repository):
    claim = await candidate(repository)
    fact = (await confirm(repository, claim))["memory_id"]
    finish(repository, "confirm")
    await withdraw(repository, claim)
    finish(repository, "withdraw")
    event = request(repository, "inspect-withdrawn")
    history = await repository.memory.history(
        OWNER, PRIVATE, fact, request_event=event, run_id=repository.run
    )
    assert not any(
        item["epistemic"] == "reported" and "上海" in item["content"] for item in history
    )
    assert (await repository.memory.prepare(OWNER, PRIVATE, "上海")).memories == []


async def test_withdrawing_redundant_support_keeps_independently_reported_fact(repository):
    fact = await repository.put("independent-home", "我现在住在上海", key="residence")
    before = repository.revisions(fact)
    claim = await candidate(repository)
    result = await confirm(repository, claim)
    assert result["status"] == "confirmed" and result["memory_id"] == fact
    assert repository.revisions(fact) == before
    assert (await withdraw(repository, claim))["status"] == "withdrawn"
    assert repository.revisions(fact) == before
    assert row(repository, fact)["source_event"] == "independent-home"
    assert row(repository, fact)["epistemic"] == "reported"
    assert "上海" in (await repository.memory.prepare(OWNER, PRIVATE, "居住地")).memory_prompt
    assert_integrity(repository)


async def test_noop_confirmation_receipt_cannot_resurrect_a_later_withdrawn_fact(repository):
    claim = await candidate(repository)
    fact = (await confirm(repository, claim))["memory_id"]
    assert (await confirm(repository, claim, identifier="duplicate-proof"))[
        "status"
    ] == "already_confirmed"
    await withdraw(repository, claim)
    before = {
        table: repository.rows(table)
        for table in ("memories", "memory_revisions", "memory_associations")
    }
    result = await repository.memory.confirm_claim(
        OWNER,
        PRIVATE,
        claim,
        "我现在住在上海",
        request_event="duplicate-proof",
        run_id=repository.run,
    )
    assert result["status"] != "confirmed"
    assert row(repository, fact)["epistemic"] == "inferred"
    assert {table: repository.rows(table) for table in before} == before


async def test_noop_withdrawal_receipt_cannot_revoke_a_later_fresh_confirmation(repository):
    claim = await candidate(repository)
    fact = (await confirm(repository, claim))["memory_id"]
    await withdraw(repository, claim)
    assert (await withdraw(repository, claim, identifier="duplicate-withdraw"))[
        "status"
    ] == "already_withdrawn"
    assert (await confirm(repository, claim, identifier="fresh-proof"))["status"] == "confirmed"
    before = {
        table: repository.rows(table)
        for table in ("memories", "memory_revisions", "memory_associations")
    }
    result = await repository.memory.withdraw_evidence(
        OWNER, PRIVATE, claim, request_event="duplicate-withdraw", run_id=repository.run
    )
    assert result["status"] != "withdrawn"
    assert row(repository, fact)["epistemic"] == "reported"
    assert row(repository, fact)["source_event"] == "fresh-proof"
    assert {table: repository.rows(table) for table in before} == before


async def test_concurrent_confirmations_have_one_fact_and_one_claim_revision_transition(repository):
    claim = await candidate(repository)
    first = request(repository, "concurrent-a")
    second = request(repository, "concurrent-b")
    results = await asyncio.gather(
        *(
            repository.memory.confirm_claim(
                OWNER, PRIVATE, claim, "我现在住在上海", request_event=event, run_id=repository.run
            )
            for event in (first, second)
        )
    )
    assert sorted(result["status"] for result in results) == ["already_confirmed", "confirmed"]
    assert len({result["memory_id"] for result in results}) == 1
    assert len(current_facts(repository)) == 1
    fact = results[0]["memory_id"]
    assert len(repository.revisions(fact)) == 1
    assert len(repository.revisions(claim)) == 2
    assert (
        len(
            [
                item
                for item in repository.rows("memory_associations")
                if item["relation_type"] == "supports"
            ]
        )
        == 1
    )
    assert_integrity(repository)


async def test_fact_and_summary_cannot_gain_sharing_bypassing_their_private_claim_source(
    repository,
):
    claim = await candidate(repository)
    fact = (await confirm(repository, claim))["memory_id"]
    finish(repository, "confirm")
    person = await repository.put("person", "我叫小林", key="name", kind="person")
    assert await repository.memory.share(OWNER, PRIVATE, fact) is None
    await repository.memory.share(OWNER, PRIVATE, person)
    summary = await repository.memory.summarize(OWNER, PRIVATE, [fact, person])
    assert row(repository, summary)["scope"] == PRIVATE
    assert await repository.memory.share(OWNER, PRIVATE, summary) is None
    assert row(repository, claim)["scope"] == PRIVATE
    assert "上海" in (await repository.memory.prepare(OWNER, PRIVATE, "上海")).memory_prompt
    for scope in (GROUP, "group:unrelated"):
        context = await repository.memory.prepare(OWNER, scope, "上海 居住地")
        assert "上海" not in context.memory_prompt
        assert not {fact, summary} & {item["id"] for item in context.memories}


async def test_corrected_evidence_keeps_privacy_delete_reachability_to_prior_fact_versions(
    repository,
):
    claim = await candidate(repository)
    fact = (await confirm(repository, claim))["memory_id"]
    source = request(repository, "correct-proof")
    correction = "我之前说错了，我可能准备搬到广州"
    assert await repository.memory.correct(OWNER, PRIVATE, claim, correction, source, correction)
    assert json.loads(row(repository, claim)["content"])["state"] == "pending"
    assert row(repository, fact)["epistemic"] == "inferred"
    assert await repository.memory.delete(OWNER, PRIVATE, claim)
    assert not {claim, fact} & {item["id"] for item in repository.rows("memories")}
    assert repository.revisions(claim) == repository.revisions(fact) == []
    assert not {claim, fact} & {item["memory_id"] for item in repository.rows("memory_fts")}
    assert repository.rows("memory_associations") == []
    assert (
        "上海" not in (await repository.memory.prepare(OWNER, PRIVATE, "上海 广州")).memory_prompt
    )
    assert_integrity(repository)


async def test_repeated_correction_from_new_event_keeps_one_pending_revision(repository):
    claim = await candidate(repository)
    await confirm(repository, claim)
    text = "我可能准备搬到广州"
    for event in ("correct-first", "correct-repeat"):
        source = request(repository, event)
        assert await repository.memory.correct(OWNER, PRIVATE, claim, text, source, text)
        if event == "correct-first":
            before = repository.revisions(claim)
    assert repository.revisions(claim) == before
    assert json.loads(row(repository, claim)["content"])["state"] == "pending"
    assert_integrity(repository)


async def test_confirmed_claim_does_not_acknowledge_a_different_new_statement(repository):
    claim = await candidate(repository)
    fact = (await confirm(repository, claim))["memory_id"]
    before = repository.revisions(fact)
    result = await confirm(
        repository, claim, identifier="wrong-new-value", statement="我现在住在广州"
    )
    assert result["status"] == "pending"
    assert repository.revisions(fact) == before


async def test_confirmation_preserves_other_real_source_delete_dependencies(repository):
    fact = await repository.put("old-home", "我住在北京", key="residence")
    claim = await candidate(repository)
    parent = await repository.put("other-source", "我叫小林", kind="person", key="name")
    with repository.store._connect() as conn:
        conn.execute("INSERT INTO memory_links VALUES(?,?)", (parent, claim))
    assert (await confirm(repository, claim))["memory_id"] == fact
    assert {"source_id": parent, "derived_id": claim} in repository.rows("memory_links")
    assert await repository.memory.delete(OWNER, PRIVATE, parent)
    assert repository.rows("memories") == []
    assert repository.rows("memory_revisions") == []
    assert_integrity(repository)


async def test_withdrawing_supplementary_claim_preserves_another_claims_primary_evidence(
    repository,
):
    primary = await candidate(repository)
    fact = (await confirm(repository, primary))["memory_id"]
    secondary = await candidate(repository, "我可能住在上海", identifier="another-proposal")
    assert (await confirm(repository, secondary, identifier="supplementary-proof"))[
        "memory_id"
    ] == fact
    before = repository.revisions(fact)
    assert (await withdraw(repository, secondary))["status"] == "withdrawn"
    assert repository.revisions(fact) == before
    assert row(repository, fact)["source_event"] == "confirm"
    assert row(repository, fact)["epistemic"] == "reported"
    assert_integrity(repository)
