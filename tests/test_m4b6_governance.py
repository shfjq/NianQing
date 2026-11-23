"""Scene-bound old-state diagnostics and view-only archival; synthetic SQLite."""

import asyncio
import json

import pytest

from nianqing.goals import GoalService
from nianqing.source_governance import CATEGORY, SourceGovernance
from tests.test_m4b5_writer_sources import draft
from tests.test_memory_versions import GROUP, OWNER, PRIVATE, Repository


@pytest.fixture
def repo(tmp_path):
    return Repository(tmp_path / "governance.sqlite3")


def request(repo, identifier="inspect", *, owner=OWNER, scope=PRIVATE):
    assert repo.store._claim(identifier, scope, owner, repo.run)
    return {"request_event": identifier, "run_id": repo.run}


async def goal(repo):
    mid = await repo.put("source", "我喜欢研究星图", key="interest:星图")
    repo.source("plan")
    state = await GoalService(repo.store).create(OWNER, PRIVATE, draft([mid]), "plan")
    return state, mid


def forget_receipts(repo):
    with repo.store._connect() as c:
        c.execute("DELETE FROM audit WHERE category='goal_sources_v1'")


async def test_missing_old_proof_is_unknown_without_mutating_or_backfilling(repo):
    state, mid = await goal(repo)
    forget_receipts(repo)
    original = {t: repo.rows(t) for t in ("goals", "goal_history", "memories", "memory_revisions")}
    ctx = request(repo)
    result = await SourceGovernance(repo.store).inspect(OWNER, PRIVATE, "goal", state.id, **ctx)
    assert result["provenance"] == "missing_receipt" and not result["usable_current"]
    assert not result["historical_truth_confirmed"]
    assert "星图" not in json.dumps(result, ensure_ascii=False)
    assert {t: repo.rows(t) for t in original} == original
    assert await GoalService(repo.store).get(state.id, OWNER, PRIVATE) is None
    assert repo.revisions(mid)[0]["status"] == "current"


async def test_verified_and_corrected_frozen_sources_are_distinguished(repo):
    state, mid = await goal(repo)
    ctx = request(repo)
    service = SourceGovernance(repo.store)
    result = await service.inspect(OWNER, PRIVATE, "goal", state.id, **ctx)
    assert result["provenance"] == "verified" and result["usable_current"]
    assert (
        await service.archive_unknown(OWNER, PRIVATE, "goal", state.id, authorized=True, **ctx)
        is None
    )
    with repo.store._connect() as c:
        c.execute("UPDATE memory_revisions SET status='corrected' WHERE memory_id=?", (mid,))
    result = await service.inspect(OWNER, PRIVATE, "goal", state.id, **ctx)
    assert result["provenance"] == "corrected_source" and not result["usable_current"]
    assert len(repo.rows("goals")) == len(repo.rows("goal_history")) == 1


@pytest.mark.parametrize("actor,scope", [("qq:other", PRIVATE), (OWNER, GROUP)])
async def test_foreign_actor_and_scene_cannot_query_or_archive(repo, actor, scope):
    state, _ = await goal(repo)
    forget_receipts(repo)
    ctx = request(repo, owner=actor, scope=scope)
    service = SourceGovernance(repo.store)
    assert await service.inspect(actor, scope, "goal", state.id, **ctx) is None
    assert (
        await service.archive_unknown(actor, scope, "goal", state.id, authorized=True, **ctx)
        is None
    )
    assert not [x for x in repo.rows("audit") if x["category"] == CATEGORY]


async def test_unknown_archive_only_marks_view_and_is_concurrent_idempotent(repo):
    state, _ = await goal(repo)
    forget_receipts(repo)
    original = repo.rows("goals"), repo.rows("goal_history")
    ctx = request(repo)
    service = SourceGovernance(repo.store)
    assert await service.archive_unknown(OWNER, PRIVATE, "goal", state.id, **ctx) is None
    results = await asyncio.gather(
        *(
            service.archive_unknown(OWNER, PRIVATE, "goal", state.id, authorized=True, **ctx)
            for _ in range(5)
        )
    )
    assert all(r["review"] == "archived_unknown" for r in results)
    assert len([r for r in repo.rows("audit") if r["category"] == CATEGORY]) == 1
    assert (repo.rows("goals"), repo.rows("goal_history")) == original
    restored = SourceGovernance(repo.store)
    assert (await restored.inspect(OWNER, PRIVATE, "goal", state.id, **ctx))[
        "review"
    ] == "archived_unknown"
    assert await GoalService(repo.store).get(state.id, OWNER, PRIVATE) is None


async def test_governance_requires_active_authenticated_run_and_exact_request(repo):
    state, _ = await goal(repo)
    forget_receipts(repo)
    service = SourceGovernance(repo.store)
    ctx = request(repo)
    assert (
        await service.inspect(
            OWNER, PRIVATE, "goal", state.id, request_event="missing", run_id=repo.run
        )
        is None
    )
    with repo.store._connect() as c:
        c.execute("UPDATE runs SET stopped_at=started_at WHERE id=?", (repo.run,))
    assert await service.inspect(OWNER, PRIVATE, "goal", state.id, **ctx) is None


async def test_archive_transaction_failure_leaves_original_and_no_review(repo):
    state, _ = await goal(repo)
    forget_receipts(repo)
    ctx = request(repo)
    before = repo.rows("goals"), repo.rows("goal_history")
    with repo.store._connect() as c:
        c.execute(
            "CREATE TRIGGER fail_review BEFORE INSERT ON audit WHEN NEW.category='source_review_v1' BEGIN SELECT RAISE(ABORT,'review-failed'); END"
        )
    with pytest.raises(Exception, match="review-failed"):
        await SourceGovernance(repo.store).archive_unknown(
            OWNER, PRIVATE, "goal", state.id, authorized=True, **ctx
        )
    assert (repo.rows("goals"), repo.rows("goal_history")) == before
    assert not [x for x in repo.rows("audit") if x["category"] == CATEGORY]


async def test_source_privacy_delete_does_not_leave_inspectable_record(repo):
    state, mid = await goal(repo)
    ctx = request(repo)
    assert await repo.memory.delete(OWNER, PRIVATE, mid)
    assert (
        await SourceGovernance(repo.store).inspect(OWNER, PRIVATE, "goal", state.id, **ctx) is None
    )


async def test_missing_past_receipt_is_not_resigned_using_today_head(repo):
    state, mid = await goal(repo)
    forget_receipts(repo)
    assert await repo.put("change", "我喜欢研究植物", key="interest:星图") == mid
    ctx = request(repo)
    result = await SourceGovernance(repo.store).inspect(OWNER, PRIVATE, "goal", state.id, **ctx)
    assert result["provenance"] == "missing_receipt" and not result["usable_current"]
    assert not [r for r in repo.rows("audit") if r["category"] == "goal_sources_v1"]


async def test_reused_review_operation_cannot_archive_different_effect(repo):
    state, mid = await goal(repo)
    repo.source("plan-two")
    newer = draft([mid]).model_copy(update={"title": "另一个计划"})
    other = await GoalService(repo.store).create(OWNER, PRIVATE, newer, "plan-two")
    forget_receipts(repo)
    ctx = request(repo)
    service = SourceGovernance(repo.store)
    assert await service.archive_unknown(OWNER, PRIVATE, "goal", state.id, authorized=True, **ctx)
    assert (
        await service.archive_unknown(OWNER, PRIVATE, "goal", other.id, authorized=True, **ctx)
        is None
    )
    assert len([r for r in repo.rows("audit") if r["category"] == CATEGORY]) == 1
