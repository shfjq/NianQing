"""C2-B version-bound independent evidence over isolated synthetic SQLite."""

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
    row,
    withdraw,
)

from nianqing.config import Settings
from nianqing.goals import GoalDraft, GoalService
from nianqing.memory_v2 import integrity_check
from nianqing.memory_versions import restore_acl_head
from nianqing.persona import PersonaService
from nianqing.social import SocialService


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "evidence-reassessment.sqlite3")


async def evidence_pair(repository):
    first = await candidate(repository)
    fact = (await confirm(repository, first, identifier="proof-a"))["memory_id"]
    finish(repository, "proof-a")
    second = await candidate(repository, "我可能住在上海", identifier="candidate-b")
    result = await confirm(repository, second, identifier="proof-b", statement="我目前住在上海")
    finish(repository, "proof-b")
    assert result["memory_id"] == fact
    return first, second, fact


def alter_claim_snapshot(repository, claim, *, change_payload=None, **fields):
    """Synthetic legacy/corruption fixture; preserve unrelated fence state.

    Only tests use raw snapshot alterations. Runtime writers must use capture.
    """
    with repository.store._connect() as conn:
        head = conn.execute(
            "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?", (claim,)
        ).fetchone()[0]
        old = conn.execute("SELECT * FROM memories WHERE id=?", (claim,)).fetchone()
        if change_payload is not None:
            payload = json.loads(old["content"])
            change_payload(payload)
            fields["content"] = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        assert set(fields) <= {"content", "evidence", "source_event", "scope"}
        edges = conn.execute("SELECT id,status FROM memory_associations").fetchall()
        for field, value in fields.items():
            conn.execute(f"UPDATE memories SET {field}=? WHERE id=?", (value, claim))
            if field != "scope":
                conn.execute(f"UPDATE memory_revisions SET {field}=? WHERE id=?", (value, head))
        restore_acl_head(conn, claim, head)
        conn.executemany(
            "UPDATE memory_associations SET status=? WHERE id=?", [(r[1], r[0]) for r in edges]
        )


def current_supports(repository, fact):
    with repository.store._connect() as conn:
        return [
            dict(item)
            for item in conn.execute(
                """SELECT a.*,s.memory_id AS claim_id,s.source_event AS evidence_event
                FROM memory_associations a JOIN memory_revisions s ON s.id=a.source_revision
                JOIN memory_v2_meta v ON v.current_revision_id=a.target_revision
                WHERE v.memory_id=? AND a.relation_type='supports' AND a.status='active'""",
                (fact,),
            )
        ]


def check_integrity(repository):
    with repository.store._connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
        integrity_check(conn)


async def test_primary_and_supplementary_evidence_capture_fresh_statement_without_new_fact_version(
    repository,
):
    first, second, fact = await evidence_pair(repository)
    first_version = repository.revisions(first)[-1]
    second_version = repository.revisions(second)[-1]
    assert first_version["evidence"] == "我现在住在上海"
    assert second_version["evidence"] == "我目前住在上海"
    for claim, role, event in ((first, "primary", "proof-a"), (second, "supplementary", "proof-b")):
        payload = json.loads(row(repository, claim)["content"])
        proof = payload["confirmation"]
        assert proof["format"] == 1 and proof["role"] == role
        assert proof["source_event"] == event
        assert proof["target_revision"] == repository.revisions(fact)[-1]["id"]
        assert proof["statement"] == repository.revisions(claim)[-1]["evidence"]
    assert len(repository.revisions(fact)) == 1
    for edge in current_supports(repository, fact):
        assert edge["evidence_revision"] == edge["source_revision"]
    before = repository.revisions(second)
    assert (await confirm(repository, second, identifier="same-proof", statement="我目前住在上海"))[
        "status"
    ] == "already_confirmed"
    assert repository.revisions(second) == before
    assert len(repository.revisions(fact)) == 1


async def test_primary_withdrawal_retains_same_id_using_independent_version_evidence(repository):
    first, second, fact = await evidence_pair(repository)
    old = repository.revisions(fact)[-1]
    proof = repository.revisions(second)[-1]
    assert (await withdraw(repository, first))["status"] == "withdrawn"
    current = row(repository, fact)
    assert current["id"] == fact and current["epistemic"] == "reported"
    assert current["source_event"] == "withdraw"
    assert current["confidence"] <= old["confidence"]
    retired, new = repository.revisions(fact)
    assert retired["status"] == "retracted" and new["status"] == "current"
    assert new["writer"] == "memory.evidence_reassessment"
    assert any(e["claim_id"] == second for e in current_supports(repository, fact))
    assert any(
        e["source_revision"] == new["id"]
        and e["relation_type"] == "derived_from"
        and e["target_revision"] == proof["id"]
        for e in repository.rows("memory_associations")
    )
    assert {"source_id": first, "derived_id": fact} not in repository.rows("memory_links")
    assert {"source_id": second, "derived_id": fact} in repository.rows("memory_links")
    assert proof == repository.revisions(second)[-1]
    check_integrity(repository)


async def test_single_evidence_still_becomes_inferred_without_a_replacement(repository):
    first = await candidate(repository)
    fact = (await confirm(repository, first))["memory_id"]
    await withdraw(repository, first)
    assert row(repository, fact)["epistemic"] == "inferred"
    assert (
        "上海"
        not in (await repository.memory.prepare(OWNER, PRIVATE, "上海", turns=0)).memory_prompt
    )
    assert repository.revisions(fact)[0]["status"] == "retracted"
    check_integrity(repository)


async def test_mismatched_saved_statement_cannot_support_or_replace_the_current_fact(repository):
    first, second, fact = await evidence_pair(repository)

    def different_value(payload):
        payload["confirmation"]["statement"] = "我目前住在广州"

    alter_claim_snapshot(
        repository, second, change_payload=different_value, evidence="我目前住在广州"
    )
    await withdraw(repository, first)
    assert row(repository, fact)["epistemic"] == "inferred"
    context = await repository.memory.prepare(OWNER, PRIVATE, "上海 广州", turns=0)
    assert "上海" not in context.memory_prompt and "广州" not in context.memory_prompt


async def test_legacy_supplementary_evidence_without_saved_statement_is_not_upgraded(repository):
    first, second, fact = await evidence_pair(repository)
    alter_claim_snapshot(repository, second, change_payload=lambda p: p.pop("confirmation"))
    await withdraw(repository, first)
    assert row(repository, fact)["epistemic"] == "inferred"
    check_integrity(repository)


async def test_repeated_reference_to_the_same_event_is_not_independent_evidence(repository):
    first, second, fact = await evidence_pair(repository)

    def duplicate_source(payload):
        payload["confirmation"]["source_event"] = "proof-a"

    alter_claim_snapshot(
        repository, second, change_payload=duplicate_source, source_event="proof-a"
    )
    await withdraw(repository, first)
    assert row(repository, fact)["epistemic"] == "inferred"


@pytest.mark.parametrize("kind", ["ai_inference", "third_party", "unconfirmed"])
async def test_non_direct_evidence_provenance_cannot_become_reported_fact(repository, kind):
    first, second, fact = await evidence_pair(repository)
    proof = repository.revisions(second)[-1]
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE memory_revision_provenance SET source_kind=? WHERE revision_id=?",
            (kind, proof["id"]),
        )
    await withdraw(repository, first)
    assert row(repository, fact)["epistemic"] == "inferred"
    assert (
        "上海"
        not in (await repository.memory.prepare(OWNER, PRIVATE, "上海", turns=0)).memory_prompt
    )


async def test_corrected_or_noncurrent_claim_version_cannot_replace_primary_evidence(repository):
    first, second, fact = await evidence_pair(repository)
    correction = "我可能准备搬到广州"
    event = request(repository, "correct-b")
    assert await repository.memory.correct(OWNER, PRIVATE, second, correction, event, correction)
    finish(repository, "correct-b")
    await withdraw(repository, first)
    assert row(repository, fact)["epistemic"] == "inferred"
    assert (
        "上海"
        not in (await repository.memory.prepare(OWNER, PRIVATE, "上海", turns=0)).memory_prompt
    )


async def test_old_version_support_never_overwrites_new_current_fact(repository):
    first, _, fact = await evidence_pair(repository)
    assert await repository.put("actual-move", "我搬到广州了", key="residence") == fact
    before = repository.revisions(fact)
    await withdraw(repository, first)
    assert row(repository, fact)["content"] == "我搬到广州了"
    assert row(repository, fact)["source_event"] == "actual-move"
    assert repository.revisions(fact)[-1] == before[-1]
    assert (
        "上海"
        not in (await repository.memory.prepare(OWNER, PRIVATE, "上海", turns=0)).memory_prompt
    )


async def test_failed_source_cannot_supply_independent_replacement(repository):
    first, _, fact = await evidence_pair(repository)
    with repository.store._connect() as conn:
        conn.execute("UPDATE events SET status='failed' WHERE id='proof-b'")
    await withdraw(repository, first)
    assert row(repository, fact)["epistemic"] == "inferred"


@pytest.mark.parametrize("field,value", [("actor", "qq:other-person"), ("scope", GROUP)])
async def test_replacement_source_identity_and_scope_must_match(repository, field, value):
    first, _, fact = await evidence_pair(repository)
    with repository.store._connect() as conn:
        conn.execute(f"UPDATE events SET {field}=? WHERE id='proof-b'", (value,))
    await withdraw(repository, first)
    assert row(repository, fact)["epistemic"] == "inferred"
    assert (
        "上海"
        not in (
            await repository.memory.prepare("qq:other-person", GROUP, "上海", turns=0)
        ).memory_prompt
    )


async def test_private_replacement_cannot_inherit_shared_fact_permission(repository):
    first, _, fact = await evidence_pair(repository)
    alter_claim_snapshot(repository, first, scope="@shared")
    alter_claim_snapshot(repository, fact, scope="@shared")
    await withdraw(repository, first)
    assert row(repository, fact)["epistemic"] == "inferred"
    assert (
        "上海" not in (await repository.memory.prepare(OWNER, GROUP, "上海", turns=0)).memory_prompt
    )
    check_integrity(repository)


async def test_privacy_delete_never_keeps_independent_evidence_or_its_history(repository):
    first, second, fact = await evidence_pair(repository)
    await withdraw(repository, first)
    assert row(repository, fact)["epistemic"] == "reported"
    assert await repository.memory.delete(OWNER, PRIVATE, first)
    assert not {first, second, fact} & {r["id"] for r in repository.rows("memories")}
    assert repository.rows("memory_revisions") == []
    assert repository.rows("memory_associations") == []
    assert repository.rows("memory_fts") == []
    assert (
        "上海"
        not in (await repository.memory.prepare(OWNER, PRIVATE, "上海", turns=0)).memory_prompt
    )
    assert not await repository.memory.delete(OWNER, PRIVATE, first)


async def test_successive_primary_losses_reassess_remaining_current_version_evidence(repository):
    first, second, fact = await evidence_pair(repository)
    third = await candidate(repository, "我也许住在上海", identifier="candidate-c")
    assert (await confirm(repository, third, identifier="proof-c", statement="我住在上海"))[
        "memory_id"
    ] == fact
    finish(repository, "proof-c")
    await withdraw(repository, first, identifier="withdraw-a")
    assert row(repository, fact)["epistemic"] == "reported"
    assert {second, third} <= {r["claim_id"] for r in current_supports(repository, fact)}
    await withdraw(repository, second, identifier="withdraw-b")
    assert row(repository, fact)["epistemic"] == "reported"
    assert any(r["claim_id"] == third for r in current_supports(repository, fact))
    await withdraw(repository, third, identifier="withdraw-c")
    assert row(repository, fact)["epistemic"] == "inferred"
    assert (
        "上海"
        not in (await repository.memory.prepare(OWNER, PRIVATE, "上海", turns=0)).memory_prompt
    )
    check_integrity(repository)


async def test_repeated_and_concurrent_withdrawals_commit_only_one_reassessment(repository):
    first, _, fact = await evidence_pair(repository)
    events = [request(repository, name) for name in ("parallel-a", "parallel-b")]
    results = await asyncio.gather(
        *(
            repository.memory.withdraw_evidence(
                OWNER, PRIVATE, first, request_event=e, run_id=repository.run
            )
            for e in events
        )
    )
    assert sorted(r["status"] for r in results) == ["already_withdrawn", "withdrawn"]
    assert len(repository.revisions(fact)) == 2
    assert row(repository, fact)["epistemic"] == "reported"
    before = repository.revisions(fact)
    assert (await withdraw(repository, first, identifier="parallel-repeat"))[
        "status"
    ] == "already_withdrawn"
    assert repository.revisions(fact) == before
    check_integrity(repository)


async def test_concurrent_withdrawal_of_both_last_sources_cannot_leave_confirmed_fact(repository):
    first, second, fact = await evidence_pair(repository)
    events = [request(repository, name) for name in ("remove-a", "remove-b")]
    results = await asyncio.gather(
        *(
            repository.memory.withdraw_evidence(
                OWNER, PRIVATE, claim, request_event=e, run_id=repository.run
            )
            for claim, e in zip((first, second), events, strict=True)
        )
    )
    assert all(r["status"] == "withdrawn" for r in results)
    assert row(repository, fact)["epistemic"] == "inferred"
    assert len(repository.revisions(fact)) <= 3
    check_integrity(repository)


async def test_retained_cognition_does_not_replay_growth_goals_or_social_contributions(repository):
    first, _, fact = await evidence_pair(repository)
    persona = PersonaService(repository.store)
    await persona.ensure(Settings())
    assert await persona.change(
        "short_term", "focus", ["上海资料"], [fact], owner=OWNER, scope=PRIVATE
    )
    goals = GoalService(repository.store)
    goal = await goals.create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="short_term",
            title="核对资料",
            reason="独立有效依据",
            criteria="资料回顾",
            evidence_ids=[fact],
        ),
        repository.source("goal-source"),
    )
    social = SocialService(repository.store)
    with repository.store._connect() as conn:
        social.apply(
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
    before_goals = repository.rows("goals")
    before_persona = repository.rows("persona")
    count = len(repository.rows("social_events"))
    await withdraw(repository, first)
    finish(repository, "withdraw")
    assert (await goals.get(goal.id, OWNER, PRIVATE)).progress == goal.progress
    assert repository.rows("goals") == before_goals
    assert repository.rows("persona") == before_persona
    assert (await persona.get()).short_term.focus == ["上海资料"]
    assert len(repository.rows("social_events")) == count
    assert not any(r["event_id"] == "proof-b" for r in repository.rows("social_events"))
    snapshot = {t: repository.rows(t) for t in ("goals", "persona", "social_events", "activities")}
    await withdraw(repository, first, identifier="repeat-withdraw")
    assert {t: repository.rows(t) for t in snapshot} == snapshot


async def test_restart_preserves_reassessment_and_remaining_evidence(repository):
    first, second, fact = await evidence_pair(repository)
    await withdraw(repository, first)
    finish(repository, "withdraw")
    before = repository.revisions(fact)
    repository.store._stop(repository.run)
    reopened = Repository(repository.store.path)
    assert reopened.revisions(fact) == before
    assert row(reopened, fact)["epistemic"] == "reported"
    assert "上海" in (await reopened.memory.prepare(OWNER, PRIVATE, "上海", turns=0)).memory_prompt
    await withdraw(reopened, second, identifier="after-restart-withdraw")
    assert row(reopened, fact)["epistemic"] == "inferred"
    check_integrity(reopened)


async def test_correcting_primary_evidence_retains_fact_on_independent_valid_statement(repository):
    first, _, fact = await evidence_pair(repository)
    source = request(repository, "correct-a")
    correction = "我可能准备搬到广州"
    assert await repository.memory.correct(OWNER, PRIVATE, first, correction, source, correction)
    assert json.loads(row(repository, first)["content"])["state"] == "pending"
    assert row(repository, fact)["epistemic"] == "reported"
    assert (
        "上海" in row(repository, fact)["content"]
        and "广州" not in row(repository, fact)["content"]
    )
    assert repository.revisions(fact)[-1]["source_event"] == "correct-a"
    check_integrity(repository)


async def test_same_real_event_supplement_cannot_replace_or_withdraw_primary_evidence(repository):
    async def pair(repo):
        first = await candidate(repo)
        second = await candidate(repo, "我可能住在上海", identifier="candidate-b")
        fact = (await confirm(repo, first, identifier="proof-a"))["memory_id"]
        duplicate = await repo.memory.confirm_claim(
            OWNER,
            PRIVATE,
            second,
            "我目前住在上海",
            request_event="proof-a",
            run_id=repo.run,
        )
        assert duplicate["status"] == "confirmed" and duplicate["memory_id"] == fact
        finish(repo, "proof-a")
        return first, second, fact

    first, second, fact = await pair(repository)
    assert json.loads(row(repository, second)["content"])["confirmation"]["role"] == "supplementary"
    assert (
        "上海" in (await repository.memory.prepare(OWNER, PRIVATE, "上海", turns=0)).memory_prompt
    )
    before = repository.revisions(fact)
    await withdraw(repository, second)
    assert repository.revisions(fact) == before
    assert row(repository, fact)["source_event"] == "proof-a"
    assert json.loads(row(repository, first)["content"])["state"] == "confirmed"

    other = Repository(repository.store.path.with_name("same-origin-evidence.sqlite3"))
    primary, _, other_fact = await pair(other)
    await withdraw(other, primary)
    assert row(other, other_fact)["epistemic"] == "inferred"
    check_integrity(repository)
    check_integrity(other)


async def test_reassessment_rejects_admission_revision_rebound_to_an_unrelated_fact(repository):
    first, second, fact = await evidence_pair(repository)
    third = await candidate(repository, "我也许住在上海", identifier="candidate-c")
    assert (await confirm(repository, third, identifier="proof-c", statement="我住在上海"))[
        "memory_id"
    ] == fact
    finish(repository, "proof-c")
    await withdraw(repository, first, identifier="withdraw-a")
    assert row(repository, fact)["epistemic"] == "reported"
    current = repository.revisions(fact)[-1]
    third_proof = repository.revisions(third)[-1]
    assert any(
        e["source_revision"] == current["id"]
        and e["relation_type"] == "derived_from"
        and e["target_revision"] == third_proof["id"]
        for e in repository.rows("memory_associations")
    )
    unrelated = await repository.put("unrelated-source", "我喜欢猫", key="preference:猫")
    foreign_revision = repository.revisions(unrelated)[-1]["id"]

    def rebind(payload):
        payload["confirmation"]["target_revision"] = foreign_revision
        payload["fact_revision"] = foreign_revision

    alter_claim_snapshot(repository, second, change_payload=rebind)
    await withdraw(repository, third, identifier="withdraw-c")
    assert row(repository, fact)["epistemic"] == "inferred"
    assert row(repository, unrelated)["epistemic"] == "reported"
    context = await repository.memory.prepare(OWNER, PRIVATE, "上海", turns=0)
    assert "上海" not in context.memory_prompt
    check_integrity(repository)
