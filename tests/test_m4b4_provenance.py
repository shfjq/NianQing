"""M4-B4 audit checks: actual synthetic Schema9 state, no external services.

Known unsafe limitations live in experiments/memory_m4b4/provenance/limitations.py;
they are deliberately excluded from these safety assertions.
"""

import json
import sqlite3

import pytest
from test_memory_versions import GROUP, OWNER, PRIVATE, Repository

from nianqing.config import Settings
from nianqing.goals import GoalDraft, GoalService
from nianqing.memory import MemoryDraft
from nianqing.persona import PersonaService
from nianqing.persona_sources import CATEGORY
from nianqing.social import SocialService


@pytest.fixture
async def repo(tmp_path):
    result = Repository(tmp_path / "m4b4-provenance-synthetic.sqlite3")
    result.memory.settings = Settings()
    await PersonaService(result.store).ensure(Settings())
    return result


def draft(mid):
    return GoalDraft(
        level="long_term",
        title="研究合成观测",
        reason="合成明确计划",
        criteria="完成一次有依据的研究",
        evidence_ids=[mid],
    )


def receipts(repo):
    return [r for r in repo.rows("audit") if r["category"] == CATEGORY]


@pytest.mark.parametrize("boundary", ["owner", "scope"])
async def test_goal_authorization_rejection_leaves_no_persistent_effect(repo, boundary):
    mid = await repo.put("basis", "我喜欢研究合成星图", key="interest:synthetic")
    owner, scope = ("qq:other-synthetic", PRIVATE) if boundary == "owner" else (OWNER, GROUP)
    repo.source("plan", owner=owner, scope=scope)
    before = repo.rows("goals"), repo.rows("goal_history"), repo.revisions(mid)
    with pytest.raises(ValueError, match="evidence"):
        await GoalService(repo.store).create(owner, scope, draft(mid), "plan")
    assert (repo.rows("goals"), repo.rows("goal_history"), repo.revisions(mid)) == before


async def test_goal_guard_failure_rolls_back_its_own_transaction_writes(repo):
    mid = await repo.put("basis", "我喜欢研究合成星图", key="interest:synthetic")
    repo.source("plan")

    def denied(conn):
        assert conn.in_transaction
        conn.execute(
            "INSERT INTO audit(at,category,outcome) VALUES('synthetic','m4b4_guard','probe')"
        )
        return False

    with pytest.raises(ValueError, match="permission"):
        await GoalService(repo.store).create(OWNER, PRIVATE, draft(mid), "plan", guard=denied)
    assert repo.rows("goals") == repo.rows("goal_history") == []
    assert not any(r["category"] == "m4b4_guard" for r in repo.rows("audit"))


async def test_persona_receipt_failure_rolls_back_state_and_history(repo):
    mid = await repo.put("basis", "我喜欢研究合成星图", key="interest:synthetic")
    before = repo.rows("persona"), repo.rows("persona_history"), receipts(repo)
    with repo.store._connect() as conn:
        conn.execute(
            "CREATE TRIGGER m4b4_receipt_failure BEFORE INSERT ON audit "
            "WHEN NEW.category='persona_sources_v1' "
            "BEGIN SELECT RAISE(ABORT,'m4b4_synthetic_receipt_failure'); END"
        )
    with pytest.raises(sqlite3.IntegrityError, match="m4b4_synthetic"):
        await PersonaService(repo.store).change(
            "short_term", "focus", ["合成观测"], [mid], owner=OWNER, scope=PRIVATE
        )
    assert (repo.rows("persona"), repo.rows("persona_history"), receipts(repo)) == before
    assert repo.revisions(mid)[-1]["status"] == "current"


async def test_privacy_delete_cleans_known_derivatives_and_old_event_cannot_resurrect(repo):
    text = "我喜欢研究合成星图"
    root = await repo.put("basis", text, key="interest:synthetic")
    other = await repo.put("independent", "我喜欢研究合成潮汐", key="interest:tides")
    summary = await repo.memory.summarize(OWNER, PRIVATE, [root, other])
    repo.source("plan")
    goal = await GoalService(repo.store).create(OWNER, PRIVATE, draft(root), "plan")
    assert await PersonaService(repo.store).change(
        "short_term", "focus", ["合成观测"], [root], owner=OWNER, scope=PRIVATE
    )
    assert receipts(repo)
    revision_ids = {r["id"] for mid in (root, summary) for r in repo.revisions(mid)}
    assert await repo.memory.delete(OWNER, PRIVATE, root)
    with repo.store._connect() as conn:
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert conn.execute("SELECT id FROM memories ORDER BY id").fetchall()[0][0] == other
        assert conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM memory_links").fetchone()[0] == 0
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM memory_fts WHERE memory_id IN (?,?)", (root, summary)
            ).fetchone()[0]
            == 0
        )
        assert not conn.execute("SELECT 1 FROM goals WHERE id=?", (goal.id,)).fetchone()
        assert not conn.execute("SELECT 1 FROM goal_history WHERE goal_id=?", (goal.id,)).fetchone()
        for rid in revision_ids:
            assert not conn.execute("SELECT 1 FROM memory_revisions WHERE id=?", (rid,)).fetchone()
            assert not conn.execute(
                "SELECT 1 FROM memory_revision_provenance WHERE revision_id=?", (rid,)
            ).fetchone()
    assert receipts(repo) == []
    assert (await PersonaService(repo.store).get()).short_term.focus == []
    records = repo.store.privacy_journal.load()
    assert [r["kind"] for r in records] == ["intent", "completed"]
    assert {t["memory_id"] for t in records[0]["targets"]} == {root, summary}
    assert {t["owner"] for t in records[0]["targets"]} == {OWNER}
    assert "合成星图" not in json.dumps(records, ensure_ascii=False)
    context = await repo.memory.prepare(OWNER, PRIVATE, text, turns=0)
    assert await repo.memory.commit_turn(
        OWNER,
        PRIVATE,
        "basis",
        text,
        "收到",
        [MemoryDraft(key="interest:synthetic", content=text, evidence=text)],
        context.epoch,
        turns=0,
    )
    assert {r["id"] for r in repo.rows("memories")} == {other}
    assert {r["memory_id"] for r in repo.rows("memory_revisions")} == {other}


async def test_social_duplicate_is_once_and_private_projection_stays_in_scope(repo):
    text = "谢谢你一直认真听我说话"
    mid = await repo.put("interaction", text, key="interaction:synthetic")
    social = SocialService(repo.store)
    appraisal = dict(
        kind="friendly",
        emotion="warmth",
        intensity=0.4,
        importance=0.3,
        confidence=0.7,
        evidence=text,
    )
    with repo.store._connect() as conn:
        assert social.apply(conn, "interaction", OWNER, PRIVATE, appraisal, mid)
    before = repo.rows("social_events")
    initial = await social.relationship(OWNER, PRIVATE)
    with repo.store._connect() as conn:
        assert not social.apply(conn, "interaction", OWNER, PRIVATE, appraisal, mid)
    assert repo.rows("social_events") == before
    assert await social.relationship(OWNER, PRIVATE) == initial
    assert (await social.relationship(OWNER, GROUP)).history == []
    assert (await social.relationship("qq:other-synthetic", PRIVATE)).history == []
    assert await repo.memory.delete(OWNER, PRIVATE, mid)
    assert (await social.relationship(OWNER, PRIVATE)).history == []
    assert all(r["active"] == 0 for r in repo.rows("social_events"))
