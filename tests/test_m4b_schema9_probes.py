"""M4-B isolated synthetic probes of existing Schema9, not production M4."""

import asyncio
import json
import subprocess
import sys

import pytest
from test_claim_evidence import GROUP, OWNER, PRIVATE, Repository, finish, request
from test_dialogue_reads import commit

from nianqing.memory_v2 import integrity_check


@pytest.fixture
def repo(tmp_path):
    return Repository(tmp_path / "m4b-synthetic-only.sqlite3")


async def inputs(repo):
    left = await repo.put("input-left", "我保存霁蓝档案中的私人观测。", key="left")
    right = await repo.put("input-right", "我保存霁蓝档案中的独立补充。", key="right")
    return left, right


async def test_m4b_committed_summary_survives_process_ack_loss_without_duplicate(repo):
    ids = await inputs(repo)
    # No initialize/recover: the child opens only this pytest-created fixture.
    code = """
import os,sys
from pathlib import Path
from nianqing.storage import Storage
from nianqing.memory import MemoryStore
MemoryStore(Storage(Path(sys.argv[1])))._summarize(sys.argv[2],sys.argv[3],sys.argv[4:])
os._exit(83)  # committed SQL, deliberately no returned application receipt
"""
    result = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "-c", code, str(repo.store.path), OWNER, PRIVATE, *ids],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 83, result.stderr
    before = [r for r in repo.rows("memories") if r["kind"] == "summary"]
    assert len(before) == 1
    mid = await repo.memory.summarize(OWNER, PRIVATE, list(ids))
    assert mid == before[0]["id"]
    assert len([r for r in repo.rows("memories") if r["kind"] == "summary"]) == 1


async def test_m4b_uncommitted_process_death_does_not_change_fact_version_or_fts(repo):
    mid, _ = await inputs(repo)
    original = repo.revisions(mid)
    code = """
import os,sqlite3,sys
c=sqlite3.connect(sys.argv[1]);c.execute('BEGIN IMMEDIATE')
c.execute("UPDATE memories SET content='uncommitted fault' WHERE id=?",(sys.argv[2],))
os._exit(84)
"""
    result = await asyncio.to_thread(
        subprocess.run, [sys.executable, "-c", code, str(repo.store.path), mid], timeout=30
    )
    assert result.returncode == 84
    assert repo.revisions(mid) == original
    assert "私人观测" in next(r for r in repo.rows("memories") if r["id"] == mid)["content"]
    with repo.store._connect() as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
        integrity_check(conn)


async def test_m4b_injected_sql_failure_rolls_back_summary_and_all_edges(repo):
    ids = await inputs(repo)
    before = {
        t: repo.rows(t) for t in ("memories", "memory_revisions", "memory_links", "memory_fts")
    }
    with repo.store._connect() as conn:
        conn.execute(
            "CREATE TRIGGER synthetic_summary_fault BEFORE INSERT ON memory_links "
            "BEGIN SELECT RAISE(ABORT,'synthetic fault'); END"
        )
    try:
        with pytest.raises(Exception, match="synthetic fault"):
            await repo.memory.summarize(OWNER, PRIVATE, list(ids))
    finally:
        with repo.store._connect() as conn:
            conn.execute("DROP TRIGGER synthetic_summary_fault")
    assert {t: repo.rows(t) for t in before} == before


async def test_m4b_concurrent_summary_requests_have_one_exact_source_set(repo):
    ids = await inputs(repo)
    results = await asyncio.gather(
        *(repo.memory.summarize(OWNER, PRIVATE, list(ids)) for _ in range(8))
    )
    assert len(set(results)) == 1
    with repo.store._connect() as conn:
        count = conn.execute("SELECT count(*) FROM memories WHERE kind='summary'").fetchone()[0]
        assert count == 1
        head = conn.execute(
            "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?", (results[0],)
        ).fetchone()[0]
        refs = conn.execute(
            "SELECT target_revision,evidence_revision FROM memory_associations "
            "WHERE source_revision=? AND relation_type='derived_from'",
            (head,),
        ).fetchall()
        assert len(refs) == 2 and all(r[0] == r[1] for r in refs)


async def test_m4b_archive_oracle_cannot_make_private_summary_visible_to_group(repo):
    ids = await inputs(repo)
    summary = await repo.memory.summarize(OWNER, PRIVATE, list(ids))
    archived_ids = {summary}  # Test-only attention label, no Schema9 mutation.
    assert summary in archived_ids
    private = await repo.memory.prepare(OWNER, PRIVATE, "霁蓝档案", turns=0)
    group = await repo.memory.prepare(OWNER, GROUP, "霁蓝档案", turns=0)
    assert "霁蓝" in private.memory_prompt
    assert "霁蓝" not in group.memory_prompt


async def test_m4b_multilevel_summary_delete_removes_index_versions_and_reference_reply(repo):
    left, right = await inputs(repo)
    unrelated = await repo.put("unrelated", "我喜欢雪松茶。", key="unrelated")
    middle = await repo.memory.summarize(OWNER, PRIVATE, [left, right])
    final = await repo.memory.summarize(OWNER, PRIVATE, [middle, right])
    request(repo, "read-derived")
    context = await repo.memory.prepare(OWNER, PRIVATE, "霁蓝档案", turns=0)
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    assert await commit(repo, "read-derived", context, reply="霁蓝档案中的派生回顾。")
    assert await repo.memory.delete(OWNER, PRIVATE, left)
    for table, field in (
        ("memories", "id"),
        ("memory_revisions", "memory_id"),
        ("memory_fts", "memory_id"),
    ):
        assert not any(r[field] in {left, middle, final} for r in repo.rows(table))
    assert unrelated in {r["id"] for r in repo.rows("memories")}
    assert not await repo.memory.context_valid(OWNER, PRIVATE, context)
    fresh = await repo.memory.prepare(OWNER, PRIVATE, "霁蓝档案", turns=6)
    assert "派生回顾" not in json.dumps(fresh.history, ensure_ascii=False)
    assert not any(r["event_id"] == "read-derived" for r in repo.rows("dialogue"))


async def test_m4b_guard_rejection_preserves_all_source_records(repo):
    ids = await inputs(repo)
    before = repo.rows("memories")
    with pytest.raises(ValueError, match="permission"):
        await repo.memory.summarize(OWNER, PRIVATE, list(ids), guard=lambda conn: False)
    assert before == repo.rows("memories")


async def test_m4b_withdraw_after_context_capture_prevents_submission(repo):
    left, right = await inputs(repo)
    await repo.memory.summarize(OWNER, PRIVATE, [left, right])
    request(repo, "late-reply")
    context = await repo.memory.prepare(OWNER, PRIVATE, "霁蓝档案", turns=0)
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    assert await repo.memory.revoke_source(OWNER, PRIVATE, left)
    assert not await repo.memory.context_valid(OWNER, PRIVATE, context)
    assert not await commit(repo, "late-reply", context)
    assert not any(r["event_id"] == "late-reply" for r in repo.rows("dialogue"))
    finish(repo, "late-reply")
