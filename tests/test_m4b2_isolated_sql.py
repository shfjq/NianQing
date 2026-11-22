"""Experimental SQL equivalence only; production files/Schema9 never patched."""

import json

import pytest
from test_claim_evidence import GROUP, OWNER, PRIVATE, Repository, finish, request
from test_memory_candidates import about
from test_memory_context import prepare as compact_prepare

from experiments.memory_m4b2.sql_lab import Connection, indexes
from nianqing import queued_reads


@pytest.fixture
def repo(tmp_path):
    return Repository(tmp_path / "m4b2-synthetic.sqlite3")


async def compare(repo, query, *, scope=PRIVATE):
    original = repo.store._connect
    baseline = await repo.memory.prepare(OWNER, scope, query, turns=0, fuse=False)
    with original() as conn:
        indexes(conn)
    repo.store._connect = lambda: Connection(original(), "leaf_proof")
    try:
        candidate = await repo.memory.prepare(OWNER, scope, query, turns=0, fuse=False)
        assert baseline.memories == candidate.memories
        assert baseline.memory_prompt == candidate.memory_prompt
        assert baseline.recall_state == candidate.recall_state
        assert await repo.memory.context_valid(OWNER, scope, candidate)
        return candidate
    finally:
        repo.store._connect = original


@pytest.mark.parametrize(
    "fault",
    [
        "none",
        "source_failed",
        "event_actor",
        "event_scope",
        "missing_provenance",
        "missing_head",
        "head_retracted",
        "content_mismatch",
        "evidence_mismatch",
        "confidence_mismatch",
        "epistemic_mismatch",
        "capture_scope",
        "media",
        "shared",
    ],
)
async def test_leaf_proof_exact_contract_parity_for_valid_and_invalid_rows(repo, fault):
    mid = await repo.put("source", "我保存苍岚观测记录", key="observation")
    with repo.store._connect() as conn:
        rid = conn.execute(
            "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?", (mid,)
        ).fetchone()[0]
        if fault == "source_failed":
            conn.execute("UPDATE events SET status='model_failed' WHERE id='source'")
        elif fault == "event_actor":
            conn.execute("UPDATE events SET actor='other' WHERE id='source'")
        elif fault == "event_scope":
            conn.execute("UPDATE events SET scope='group:other' WHERE id='source'")
        elif fault == "missing_provenance":
            conn.execute("DELETE FROM memory_revision_provenance WHERE revision_id=?", (rid,))
        elif fault == "missing_head":
            conn.execute(
                "UPDATE memory_v2_meta SET current_revision_id=NULL,capture_state='untracked' WHERE memory_id=?",
                (mid,),
            )
        elif fault == "head_retracted":
            conn.execute("UPDATE memory_revisions SET status='retracted' WHERE id=?", (rid,))
        elif fault in {
            "content_mismatch",
            "evidence_mismatch",
            "confidence_mismatch",
            "epistemic_mismatch",
        }:
            column, value = {
                "content_mismatch": ("content", "different"),
                "evidence_mismatch": ("evidence", "different"),
                "confidence_mismatch": ("confidence", 0.1),
                "epistemic_mismatch": ("epistemic", "inferred"),
            }[fault]
            conn.execute(f"UPDATE memory_revisions SET {column}=? WHERE id=?", (value, rid))
        elif fault == "capture_scope":
            conn.execute(
                "UPDATE memory_revisions SET scope_at_capture='group:other' WHERE id=?", (rid,)
            )
        elif fault == "media":
            conn.execute(
                "UPDATE memories SET kind='context',key='vision:fixture' WHERE id=?", (mid,)
            )
    if fault == "shared":
        await repo.memory.share(OWNER, PRIVATE, mid)
    context = await compare(repo, "苍岚观测", scope=GROUP if fault == "shared" else PRIVATE)
    assert bool(context.memories) == (fault in {"none", "shared"})


async def test_summary_and_revoked_parent_still_use_full_original_validator(repo):
    a = await repo.put("a", "我保存苍岚观测记录", key="a")
    b = await repo.put("b", "我保存苍岚观测补充", key="b")
    await repo.memory.summarize(OWNER, PRIVATE, [a, b])
    await compare(repo, "苍岚观测")
    with repo.store._connect() as conn:
        conn.execute("UPDATE events SET status='model_failed' WHERE id='a'")
    context = await compare(repo, "苍岚观测")
    assert all(r["id"] not in {a} and r["kind"] != "summary" for r in context.memories)


async def test_final_capture_and_revalidation_are_not_removed_by_optimization(repo):
    mid = await repo.put("a", "我保存苍岚观测记录", key="a")
    request(repo, "reply")
    context = await compare(repo, "苍岚观测")
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    assert context.read_receipt
    assert await repo.memory.revoke_source(OWNER, PRIVATE, mid)
    assert not await repo.memory.context_valid(OWNER, PRIVATE, context)


async def test_compact_queue_manifest_gap_is_explicit_unfixed_limitation(repo):
    """LIMITATION DEMO, not security success or a production fix."""
    from nianqing.config import Settings

    repo.memory.settings = Settings()
    mid = await repo.put("person", "我和小林一起研究山茶", key="friend", kind="relationship")
    about(repo, mid, person="qq:synthetic-about-person")
    context = await compact_prepare(repo, "山茶", turns=0)
    with repo.store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        cap = queued_reads.bind(
            conn, OWNER, PRIVATE, contexts=[context], settings=repo.memory.settings
        )
        payload = {queued_reads.KEY: cap}
        assert queued_reads.validate(conn, OWNER, PRIVATE, payload, repo.memory.settings)
        conn.rollback()
    with repo.store._connect() as conn:
        conn.execute(
            "UPDATE memory_associations SET status='withdrawn' WHERE target_person='qq:synthetic-about-person'"
        )
    assert not await repo.memory.context_valid(OWNER, PRIVATE, context)
    with repo.store._connect() as conn:
        assert queued_reads.validate(conn, OWNER, PRIVATE, payload, repo.memory.settings)
    assert "context_v1" not in json.dumps(cap)
    finish(repo, "query")


@pytest.mark.parametrize(
    "state", ["processing", "stopped", "superseded", "missing_run", "cross_actor"]
)
async def test_leaf_processing_event_runtime_ownership_parity(repo, state):
    mid = await repo.put("runtime-source", "我保存苍岚观测记录", key="runtime")
    with repo.store._connect() as conn:
        if state == "missing_run":
            conn.execute("PRAGMA foreign_keys=OFF")  # Explicit synthetic corrupt-FK fixture.
        conn.execute("UPDATE events SET status='processing' WHERE id='runtime-source'")
        if state == "stopped":
            conn.execute(
                "UPDATE runs SET stopped_at='2026-11-23T00:00:00+00:00' WHERE id=?", (repo.run,)
            )
        elif state == "superseded":
            conn.execute(
                "INSERT INTO runs(id,started_at) VALUES('different-synthetic-runtime','2026-11-23T00:00:00+00:00')"
            )
            conn.execute(
                "INSERT OR REPLACE INTO runtime_state(id,run_id,last_seen_at) VALUES(1,'different-synthetic-runtime','2026-11-23T00:00:00+00:00')"
            )
        elif state == "missing_run":
            conn.execute(
                "UPDATE events SET run_id='missing-synthetic-runtime' WHERE id='runtime-source'"
            )
        elif state == "cross_actor":
            conn.execute("INSERT INTO persons VALUES('other','2026-11-23T00:00:00+00:00')")
            conn.execute("UPDATE memories SET owner='other' WHERE id=?", (mid,))
    result = await compare(repo, "苍岚观测")
    assert bool(result.memories) == (state == "processing")


async def test_shared_revocation_and_other_person_are_not_bypassed(repo):
    mid = await repo.put("private-source", "我保存苍岚观测记录", key="private")
    await repo.memory.share(OWNER, PRIVATE, mid)
    assert (await compare(repo, "苍岚观测", scope=GROUP)).memories
    assert await repo.memory.share(OWNER, PRIVATE, mid, revoke=True)
    assert not (await compare(repo, "苍岚观测", scope=GROUP)).memories


async def test_inferred_local_leaf_does_not_hide_confirmed_shared_fact(repo):
    shared = await repo.put("shared-s", "我保存苍岚观测记录", key="observation")
    await repo.memory.share(OWNER, PRIVATE, shared)
    local = await repo.put("local-s", "我也保存苍岚观测记录", key="observation", scope=GROUP)
    with repo.store._connect() as c:
        c.execute("UPDATE memories SET epistemic='inferred' WHERE id=?", (local,))
        c.execute(
            "UPDATE memory_revisions SET epistemic='inferred' WHERE id=(SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?)",
            (local,),
        )
        c.execute(
            "UPDATE memory_revision_provenance SET source_kind='unconfirmed' WHERE revision_id=(SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?)",
            (local,),
        )
    result = await compare(repo, "苍岚观测", scope=GROUP)
    assert [r["id"] for r in result.memories] == [shared]
