"""Actual Schema9 writer regressions. Synthetic only; no model or QQ calls."""

import asyncio
import json

import pytest

from nianqing.goals import GoalDraft, GoalService
from nianqing.social import SocialService
from nianqing.storage import Storage
from tests.test_memory_versions import GROUP, OWNER, PRIVATE, Repository


@pytest.fixture
def repo(tmp_path):
    return Repository(tmp_path / "writers.sqlite3")


def draft(ids):
    return GoalDraft(
        level="long_term",
        title="合成学习",
        reason="真实来源",
        criteria="完成复核",
        evidence_ids=ids,
    )


async def basis(repo):
    return await repo.put("source", "我喜欢研究星图", key="interest:星图")


async def social(repo):
    mid = await repo.put("social", "谢谢你一直认真听我说话", key="social:test")
    service = SocialService(repo.store)
    appraisal = dict(
        kind="friendly",
        emotion="warmth",
        intensity=0.4,
        importance=0.3,
        confidence=0.7,
        evidence="谢谢你一直认真听我说话",
    )
    with repo.store._connect() as conn:
        assert service.apply(conn, "social", OWNER, PRIVATE, appraisal, mid)
    return mid, service, appraisal


async def test_goal_retracted_revision_is_rejected_before_write(repo):
    mid = await basis(repo)
    with repo.store._connect() as conn:
        conn.execute("UPDATE memory_revisions SET status='retracted' WHERE memory_id=?", (mid,))
    repo.source("plan")
    with pytest.raises(ValueError):
        await GoalService(repo.store).create(OWNER, PRIVATE, draft([mid]), "plan")
    assert repo.rows("goals") == repo.rows("goal_history") == []


async def test_summary_missing_provenance_rejected_before_write(repo):
    a = await basis(repo)
    b = await repo.put("second", "我喜欢蓝色", key="preference:颜色")
    with repo.store._connect() as conn:
        conn.execute(
            "DELETE FROM memory_revision_provenance WHERE revision_id IN ("
            "SELECT id FROM memory_revisions WHERE memory_id=?)",
            (a,),
        )
    before = repo.rows("memories")
    with pytest.raises(ValueError):
        await repo.memory.summarize(OWNER, PRIVATE, [a, b])
    assert repo.rows("memories") == before
    assert repo.rows("memory_links") == []


async def test_social_mutable_memory_no_longer_contributes(repo):
    mid, service, _ = await social(repo)
    assert len(await service.history(OWNER, PRIVATE)) == 1
    with repo.store._connect() as conn:
        conn.execute("UPDATE memories SET content='未追踪改写' WHERE id=?", (mid,))
    assert await service.history(OWNER, PRIVATE) == []
    assert (await service.relationship(OWNER, PRIVATE)).affection == 50
    assert len(repo.rows("social_events")) == 1  # Preserve lawful raw history.


@pytest.mark.parametrize("fault", ["retracted", "provenance", "head", "scope"])
async def test_goal_all_consumers_use_original_version_and_restart(repo, fault):
    mid = await basis(repo)
    repo.source("plan")
    g = GoalService(repo.store)
    goal = await g.create(OWNER, PRIVATE, draft([mid]), "plan")
    assert await g.get(goal.id, OWNER, PRIVATE) == goal
    with repo.store._connect() as conn:
        if fault == "retracted":
            conn.execute("UPDATE memory_revisions SET status='retracted' WHERE memory_id=?", (mid,))
        elif fault == "provenance":
            conn.execute(
                "DELETE FROM memory_revision_provenance WHERE revision_id IN (SELECT id FROM memory_revisions WHERE memory_id=?)",
                (mid,),
            )
        elif fault == "head":
            conn.execute("UPDATE memories SET content='另一个当前事实' WHERE id=?", (mid,))
        else:
            conn.execute("UPDATE memories SET scope=? WHERE id=?", (GROUP, mid))
    before = repo.rows("goal_history")
    assert await g.get(goal.id, OWNER, PRIVATE) is None
    assert await g.list(OWNER, PRIVATE) == []
    assert not await g.revise(goal.id, OWNER, PRIVATE, "plan", {"priority": 90})
    assert not await g.transition(goal.id, OWNER, PRIVATE, "in_progress", "plan")
    assert await GoalService(Storage(repo.store.path)).get(goal.id, OWNER, PRIVATE) is None
    assert len(repo.rows("goals")) == 1 and repo.rows("goal_history") == before


async def test_new_goal_records_all_exact_versions_and_transactions_are_atomic(repo):
    mid = await basis(repo)
    repo.source("plan")
    g = GoalService(repo.store)
    goal = await g.create(OWNER, PRIVATE, draft([mid]), "plan")
    assert await g.transition(goal.id, OWNER, PRIVATE, "in_progress", "plan", progress=0.2)
    rows = [x for x in repo.rows("audit") if x["category"] == "goal_sources_v1"]
    assert len(rows) == 2
    for row in rows:
        proof = json.loads(row["outcome"])
        assert proof["inputs"][0]["revision_id"] == repo.revisions(mid)[0]["id"]
        assert proof["inputs"][0]["source_event"] == "source"
        assert "我喜欢" not in row["outcome"]
    assert len(repo.rows("goal_history")) == 2
    with repo.store._connect() as conn:
        conn.execute(
            "CREATE TRIGGER deny_goal_proof BEFORE INSERT ON audit WHEN NEW.category='goal_sources_v1' BEGIN SELECT RAISE(ABORT,'proof_failure'); END"
        )
    with pytest.raises(Exception, match="proof_failure"):
        await g.transition(goal.id, OWNER, PRIVATE, "completed", "plan", progress=1, verified=True)
    assert (await g.get(goal.id, OWNER, PRIVATE)).progress == 0.2
    assert len(repo.rows("goal_history")) == 2


async def test_legacy_goal_and_social_stay_unknown_not_backfilled(repo):
    mid = await basis(repo)
    repo.source("plan")
    g = GoalService(repo.store)
    goal = await g.create(OWNER, PRIVATE, draft([mid]), "plan")
    _, s, _ = await social(repo)
    with repo.store._connect() as conn:
        conn.execute("DELETE FROM audit WHERE category IN ('goal_sources_v1','social_sources_v1')")
    assert await g.get(goal.id, OWNER, PRIVATE) is None
    assert await s.history(OWNER, PRIVATE) == []
    assert len(repo.rows("goals")) == len(repo.rows("social_events")) == 1
    assert not any(x["category"].endswith("sources_v1") for x in repo.rows("audit"))
    from nianqing.config import Settings
    from nianqing.persona import PersonaService
    from tests.test_dialogue_auxiliary import snapshot

    await PersonaService(repo.store).ensure(Settings())
    manifest = snapshot(repo)
    assert manifest["goals"] == manifest["social"] == []
    assert await GoalService(repo.store).get(goal.id, OWNER, PRIVATE) is None


async def test_summary_exact_idempotence_and_delete_closure(repo):
    a = await basis(repo)
    b = await repo.put("second", "我喜欢蓝色", key="preference:颜色")
    results = await asyncio.gather(
        *(repo.memory.summarize(OWNER, PRIVATE, [a, b]) for _ in range(6))
    )
    assert len(set(results)) == 1
    sid = results[0]
    revisions = repo.revisions(sid)
    assert len(revisions) == 1 and revisions[0]["source_kind"] == "unconfirmed"
    assert len(repo.rows("memory_links")) == 2
    assert await repo.memory.delete(OWNER, PRIVATE, a)
    assert sid not in {r["id"] for r in repo.rows("memories")}
    assert all(r["memory_id"] != sid for r in repo.rows("memory_fts"))


async def test_social_proof_exact_and_duplicate_never_rebinds(repo):
    mid, s, appraisal = await social(repo)
    before = await s.relationship(OWNER, PRIVATE)
    with repo.store._connect() as conn:
        assert not s.apply(conn, "social", OWNER, PRIVATE, appraisal, mid)
    assert await s.relationship(OWNER, PRIVATE) == before
    proof = next(r for r in repo.rows("audit") if r["category"] == "social_sources_v1")
    assert json.loads(proof["outcome"])["inputs"][0]["revision_id"] == repo.revisions(mid)[0]["id"]
    assert len([r for r in repo.rows("audit") if r["category"] == "social_sources_v1"]) == 1
    assert await s.history(OWNER, GROUP) == []
    assert await s.history("qq:someone_else", PRIVATE) == []
    assert await repo.memory.delete(OWNER, PRIVATE, mid)
    assert not any(r["category"] == "social_sources_v1" for r in repo.rows("audit"))
    assert await s.history(OWNER, PRIVATE) == []


@pytest.mark.parametrize("fault", ["third_party", "ai_inference", "unknown", "scope", "retracted"])
async def test_summary_rejects_all_untrusted_sources_without_side_effects(repo, fault):
    a = await basis(repo)
    b = await repo.put("second", "我喜欢蓝色", key="preference:颜色")
    with repo.store._connect() as c:
        rid = repo.revisions(a)[0]["id"]
        if fault in {"third_party", "ai_inference"}:
            c.execute(
                "UPDATE memory_revision_provenance SET source_kind=? WHERE revision_id=?",
                (fault, rid),
            )
        elif fault == "unknown":
            c.execute(
                "UPDATE memory_revision_provenance SET source_kind='unconfirmed',writer='unknown_plugin' WHERE revision_id=?",
                (rid,),
            )
        elif fault == "scope":
            c.execute("UPDATE memories SET scope=? WHERE id=?", (GROUP, a))
        else:
            c.execute("UPDATE memory_revisions SET status='retracted' WHERE id=?", (rid,))
    tables = ["memories", "memory_links", "memory_revisions", "memory_fts", "audit"]
    before = {t: repo.rows(t) for t in tables}
    with pytest.raises(ValueError):
        await repo.memory.summarize(OWNER, PRIVATE, [a, b])
    assert {t: repo.rows(t) for t in tables} == before


async def test_summary_final_guard_and_capture_failure_roll_back(repo, monkeypatch):
    a = await basis(repo)
    b = await repo.put("second", "我喜欢蓝色", key="preference:颜色")
    count = 0

    def guard(conn):
        nonlocal count
        count += 1
        return count < 3

    tables = ["memories", "memory_links", "memory_revisions", "memory_fts", "audit"]
    before = {t: repo.rows(t) for t in tables}
    with pytest.raises(ValueError, match="withdrawn"):
        await repo.memory.summarize(OWNER, PRIVATE, [a, b], guard=guard)
    assert {t: repo.rows(t) for t in tables} == before
    import nianqing.memory as module

    original = module.capture

    def fail(conn, mid, **kwargs):
        if kwargs.get("writer") == "memory.summarize":
            raise RuntimeError("capture_failure")
        return original(conn, mid, **kwargs)

    monkeypatch.setattr(module, "capture", fail)
    with pytest.raises(RuntimeError, match="capture_failure"):
        await repo.memory.summarize(OWNER, PRIVATE, [a, b])
    assert {t: repo.rows(t) for t in tables} == before


async def test_social_receipt_failure_has_no_partial_row_even_if_caller_catches(repo):
    mid = await repo.put("social", "谢谢你一直认真听我说话", key="social:test")
    service = SocialService(repo.store)
    with repo.store._connect() as c:
        c.execute(
            "CREATE TRIGGER reject_social_receipt BEFORE INSERT ON audit WHEN NEW.category='social_sources_v1' BEGIN SELECT RAISE(ABORT,'receipt_failure'); END"
        )
        with pytest.raises(Exception, match="receipt_failure"):
            service.apply(
                c,
                "social",
                OWNER,
                PRIVATE,
                dict(
                    kind="friendly",
                    emotion="warmth",
                    intensity=0.4,
                    importance=0.3,
                    confidence=0.7,
                    evidence="谢谢你一直认真听我说话",
                ),
                mid,
            )
    assert repo.rows("social_events") == []
    assert len(repo.rows("memories")) == 1


async def test_goal_concurrent_mutations_are_idempotent_and_rollback_final_guard(repo):
    mid = await basis(repo)
    repo.source("plan")
    g = GoalService(repo.store)
    items = await asyncio.gather(
        *(g.create(OWNER, PRIVATE, draft([mid]), "plan") for _ in range(6))
    )
    assert len({x.id for x in items}) == 1
    gid = items[0].id
    changed = await asyncio.gather(
        *(g.transition(gid, OWNER, PRIVATE, "in_progress", "plan", progress=0.2) for _ in range(6))
    )
    assert sum(changed) == 1
    before = repo.rows("goals"), repo.rows("goal_history"), repo.rows("audit")
    count = 0

    def guard(conn):
        nonlocal count
        count += 1
        return count == 1

    assert not await g.revise(gid, OWNER, PRIVATE, "plan", {"priority": 80}, guard=guard)
    assert (repo.rows("goals"), repo.rows("goal_history"), repo.rows("audit")) == before


async def test_sharing_current_acl_changes_never_rebind_original_versions(repo):
    mid = await basis(repo)
    repo.source("plan")
    g = GoalService(repo.store)
    own = await g.create(OWNER, PRIVATE, draft([mid]), "plan")
    proof = next(x["outcome"] for x in repo.rows("audit") if x["category"] == "goal_sources_v1")
    assert await repo.memory.share(OWNER, PRIVATE, mid)
    assert await g.get(own.id, OWNER, PRIVATE) == own
    repo.source("group-plan", scope=GROUP)
    shared = await g.create(OWNER, GROUP, draft([mid]), "group-plan")
    assert shared.scope == GROUP
    assert await repo.memory.share(OWNER, PRIVATE, mid, revoke=True)
    assert await g.get(shared.id, OWNER, GROUP) is None
    assert await g.get(own.id, OWNER, PRIVATE) == own
    assert proof in [x["outcome"] for x in repo.rows("audit")]


async def test_new_later_evidence_cannot_resign_old_goal(repo):
    from tests.test_claim_evidence import candidate, confirm, finish, withdraw

    first = await candidate(repo)
    fact = (await confirm(repo, first, identifier="proof-a"))["memory_id"]
    finish(repo, "proof-a")
    repo.source("plan")
    g = GoalService(repo.store)
    old = await g.create(OWNER, PRIVATE, draft([fact]), "plan")
    second = await candidate(repo, "我可能住在上海", identifier="later")
    await confirm(repo, second, identifier="proof-b", statement="我目前住在上海")
    finish(repo, "proof-b")
    await withdraw(repo, first)
    finish(repo, "withdraw")
    assert await g.get(old.id, OWNER, PRIVATE) is None
    assert len(repo.rows("goals")) == 1


async def test_frozen_independent_evidence_preserves_goal_without_rewriting_receipt(repo):
    from tests.test_evidence_reassessment import evidence_pair, finish, withdraw

    first, _, fact = await evidence_pair(repo)
    repo.source("plan")
    g = GoalService(repo.store)
    goal = await g.create(OWNER, PRIVATE, draft([fact]), "plan")
    before = [x for x in repo.rows("audit") if x["category"] == "goal_sources_v1"]
    await withdraw(repo, first)
    finish(repo, "withdraw")
    assert await g.get(goal.id, OWNER, PRIVATE) == goal
    assert [x for x in repo.rows("audit") if x["category"] == "goal_sources_v1"] == before


async def test_restart_pause_has_new_policy_receipt_not_new_progress(repo):
    from datetime import UTC, datetime, timedelta

    from nianqing.timeline import Timeline

    mid = await basis(repo)
    repo.source("plan")
    g = GoalService(repo.store)
    goal = await g.create(
        OWNER,
        PRIVATE,
        draft([mid]).model_copy(update={"due_at": datetime.now(UTC) - timedelta(days=2)}),
        "plan",
    )
    repo.store._stop(repo.run)
    run = repo.store._initialize({})
    await Timeline(repo.store).recover(run)
    state = await g.get(goal.id, OWNER, PRIVATE)
    assert state.status == "paused" and state.progress == 0
    receipts = [x for x in repo.rows("audit") if x["category"] == "goal_sources_v1"]
    assert len(receipts) == 2 and json.loads(receipts[-1]["outcome"])["operation_event"] is None


async def test_invalid_goal_auxiliary_blocks_queued_snapshot(repo):
    from nianqing.config import Settings
    from nianqing.persona import PersonaService
    from tests.test_dialogue_auxiliary import snapshot
    from tests.test_m4b3_queued_context import bind, valid

    repo.memory.settings = Settings()
    await PersonaService(repo.store).ensure(Settings())
    mid = await basis(repo)
    repo.source("plan")
    await GoalService(repo.store).create(OWNER, PRIVATE, draft([mid]), "plan")
    context = await repo.memory.prepare(OWNER, PRIVATE, "星图", turns=0)
    context.activity_prompt = "真实目标"
    await repo.memory.bind_auxiliary(OWNER, PRIVATE, context, snapshot(repo))
    payload = bind(repo, context)
    assert valid(repo, payload)
    with repo.store._connect() as c:
        c.execute("UPDATE memory_revisions SET status='retracted' WHERE memory_id=?", (mid,))
    assert not valid(repo, payload)


async def test_summary_proof_budget_exhaustion_refuses_before_insert(repo, monkeypatch):
    import nianqing.dialogue_auxiliary as aux

    a = await basis(repo)
    b = await repo.put("second", "我喜欢蓝色", key="preference:颜色")
    before = repo.rows("memories"), repo.rows("memory_revisions")
    monkeypatch.setattr(aux, "MAX_SECONDS", 0)
    with pytest.raises(ValueError):
        await repo.memory.summarize(OWNER, PRIVATE, [a, b])
    assert (repo.rows("memories"), repo.rows("memory_revisions")) == before


async def test_summary_from_shared_inputs_in_another_scene_is_valid_before_commit(repo):
    a = await basis(repo)
    b = await repo.put("second", "我喜欢蓝色", key="preference:颜色")
    assert await repo.memory.share(OWNER, PRIVATE, a)
    assert await repo.memory.share(OWNER, PRIVATE, b)
    summary = await repo.memory.summarize(OWNER, GROUP, [a, b])
    row = next(r for r in repo.rows("memories") if r["id"] == summary)
    assert row["origin_scope"] == PRIVATE and row["scope"] == "@shared"
    with repo.store._connect() as conn:
        from nianqing.config import Settings
        from nianqing.memory_recall import RecallView

        assert RecallView(conn, OWNER, GROUP, Settings()).visible(summary)
    assert await repo.memory.share(OWNER, PRIVATE, a, revoke=True)
    assert summary not in {r["id"] for r in repo.rows("memories")}


async def test_real_pending_claim_cannot_support_summary_or_goal(repo):
    from tests.test_claim_evidence import candidate

    pending = await candidate(repo)
    a = await basis(repo)
    repo.source("plan")
    with pytest.raises(ValueError):
        await repo.memory.summarize(OWNER, PRIVATE, [a, pending])
    with pytest.raises(ValueError):
        await GoalService(repo.store).create(OWNER, PRIVATE, draft([pending]), "plan")
    assert repo.rows("goals") == []


@pytest.mark.parametrize("phase", ["before_commit", "after_commit"])
async def test_actual_process_exit_and_retry_keep_receipt_atomic(repo, phase):
    import subprocess
    import sys

    mid = await basis(repo)
    repo.source("plan")
    source = """
import asyncio,os,sys
from pathlib import Path
from nianqing.goals import GoalService,GoalDraft
from nianqing.storage import Storage
from nianqing import writer_sources
path,phase,owner,scope,encoded=sys.argv[1:]
original=writer_sources.record
def record(*args,**kwargs):
    original(*args,**kwargs)
    if phase=='before_commit': os._exit(71)
writer_sources.record=record
asyncio.run(GoalService(Storage(Path(path))).create(owner,scope,GoalDraft.model_validate_json(encoded),'plan'))
os._exit(72)
"""
    result = await asyncio.to_thread(
        subprocess.run,
        [
            sys.executable,
            "-c",
            source,
            str(repo.store.path),
            phase,
            OWNER,
            PRIVATE,
            draft([mid]).model_dump_json(),
        ],
        timeout=20,
        check=False,
        capture_output=True,
    )
    assert result.returncode == (71 if phase == "before_commit" else 72), result.stderr
    expected = 0 if phase == "before_commit" else 1
    assert len(repo.rows("goals")) == len(repo.rows("goal_history")) == expected
    assert len([r for r in repo.rows("audit") if r["category"] == "goal_sources_v1"]) == expected
    created = await GoalService(repo.store).create(OWNER, PRIVATE, draft([mid]), "plan")
    assert len(repo.rows("goals")) == len(repo.rows("goal_history")) == 1
    assert await GoalService(Storage(repo.store.path)).get(created.id, OWNER, PRIVATE) == created
    with repo.store._connect() as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
