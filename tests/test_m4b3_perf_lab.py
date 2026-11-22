"""Temporary SQL fast-path parity, no production enablement or real data."""

import pytest
from test_claim_evidence import GROUP, OWNER, PRIVATE, Repository

from experiments.memory_m4b2.sql_lab import history_index, indexes
from experiments.memory_m4b3.raw_fts_lab import Connection as DirectConnection
from experiments.memory_m4b3.sql_lab import Connection


@pytest.fixture
def repo(tmp_path):
    return Repository(tmp_path / "sql-proof-only.sqlite3")


def connection(raw, mode):
    return DirectConnection(raw, "join") if mode == "raw_join" else Connection(raw, mode)


async def parity(repo, mode, query="苍岚观测", scope=PRIVATE):
    original = repo.store._connect
    before = await repo.memory.prepare(OWNER, scope, query, turns=0, fuse=False)
    with original() as c:
        indexes(c)
        history_index(c)
    repo.store._connect = lambda: connection(original(), mode)
    try:
        after = await repo.memory.prepare(OWNER, scope, query, turns=0, fuse=False)
        assert before.memories == after.memories
        assert before.recall_state == after.recall_state
        assert before.memory_prompt == after.memory_prompt
        assert await repo.memory.context_valid(OWNER, scope, after)
        return after
    finally:
        repo.store._connect = original


@pytest.mark.parametrize("mode", ["join", "bulk_callback", "raw_join"])
@pytest.mark.parametrize(
    "fault",
    [
        "none",
        "source_failed",
        "source_actor",
        "source_scope",
        "missing_meta",
        "missing_provenance",
        "bad_revision",
        "bad_content",
        "bad_evidence",
        "bad_confidence",
        "inferred",
        "capture_scope",
        "media",
        "C2_without_primary",
    ],
)
async def test_exact_leaf_contract_and_fallback_stay_equivalent(repo, mode, fault):
    mid = await repo.put("source", "我保存苍岚观测记录", key="observation")
    with repo.store._connect() as c:
        rid = c.execute(
            "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?", (mid,)
        ).fetchone()[0]
        if fault == "source_failed":
            c.execute("UPDATE events SET status='model_failed' WHERE id='source'")
        elif fault == "source_actor":
            c.execute("UPDATE events SET actor='different' WHERE id='source'")
        elif fault == "source_scope":
            c.execute("UPDATE events SET scope='group:different' WHERE id='source'")
        elif fault == "missing_meta":
            c.execute(
                "UPDATE memory_v2_meta SET current_revision_id=NULL,capture_state='untracked' WHERE memory_id=?",
                (mid,),
            )
        elif fault == "missing_provenance":
            c.execute("DELETE FROM memory_revision_provenance WHERE revision_id=?", (rid,))
        elif fault == "bad_revision":
            c.execute("UPDATE memory_revisions SET status='superseded' WHERE id=?", (rid,))
        elif fault == "bad_content":
            c.execute("UPDATE memory_revisions SET content='changed' WHERE id=?", (rid,))
        elif fault == "bad_evidence":
            c.execute("UPDATE memory_revisions SET evidence='changed' WHERE id=?", (rid,))
        elif fault == "bad_confidence":
            c.execute("UPDATE memory_revisions SET confidence=.1 WHERE id=?", (rid,))
        elif fault == "inferred":
            c.execute("UPDATE memories SET epistemic='inferred' WHERE id=?", (mid,))
            c.execute("UPDATE memory_revisions SET epistemic='inferred' WHERE id=?", (rid,))
        elif fault == "capture_scope":
            c.execute(
                "UPDATE memory_revisions SET scope_at_capture='group:different' WHERE id=?", (rid,)
            )
        elif fault == "media":
            c.execute(
                "UPDATE memories SET kind='context',key='vision:unverified' WHERE id=?", (mid,)
            )
        elif fault == "C2_without_primary":
            c.execute(
                "UPDATE memory_revision_provenance SET writer='memory.evidence_reassessment' WHERE revision_id=?",
                (rid,),
            )
    context = await parity(repo, mode)
    assert bool(context.memories) == (fault == "none")


@pytest.mark.parametrize("mode", ["join", "bulk_callback", "raw_join"])
async def test_shared_fact_not_hidden_by_inferred_local_leaf(repo, mode):
    shared = await repo.put("shared", "我保存苍岚观测记录", key="observation")
    assert await repo.memory.share(OWNER, PRIVATE, shared)
    local = await repo.put("local", "我也保存苍岚观测记录", key="observation", scope=GROUP)
    with repo.store._connect() as c:
        c.execute("UPDATE memories SET epistemic='inferred' WHERE id=?", (local,))
        c.execute(
            "UPDATE memory_revisions SET epistemic='inferred' WHERE id=(SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?)",
            (local,),
        )
    context = await parity(repo, mode, scope=GROUP)
    assert [m["id"] for m in context.memories] == [shared]
    assert await repo.memory.share(OWNER, PRIVATE, shared, revoke=True)
    assert not (await parity(repo, mode, scope=GROUP)).memories


@pytest.mark.parametrize("mode", ["join", "bulk_callback", "raw_join"])
async def test_summary_parent_revocation_and_final_snapshot_still_apply(repo, mode):
    a = await repo.put("a", "我保存苍岚观测记录", key="a")
    b = await repo.put("b", "我保存苍岚观测补充", key="b")
    assert await repo.memory.summarize(OWNER, PRIVATE, [a, b])
    before = await parity(repo, mode)
    assert any(m["kind"] == "summary" for m in before.memories)
    with repo.store._connect() as c:
        c.execute("UPDATE events SET status='model_failed' WHERE id='a'")
    after = await parity(repo, mode)
    assert all(m["id"] != a and m["kind"] != "summary" for m in after.memories)
    assert not await repo.memory.context_valid(OWNER, PRIVATE, before)


@pytest.mark.parametrize("mode", ["join", "bulk_callback", "raw_join"])
async def test_keyword_fallback_and_empty_queries_keep_core_behavior(repo, mode):
    await repo.put("drink", "我喜欢喝乌龙茶", key="preference:饮品")
    assert (await parity(repo, mode, query="饮品")).memories
    assert not (await parity(repo, mode, query="无关的量子记录")).memories


@pytest.mark.parametrize("mode", ["join", "bulk_callback", "raw_join"])
async def test_proof_does_not_live_across_requests_or_authorization_revocation(repo, mode):
    mid = await repo.put("source", "我保存苍岚观测记录", key="observation")
    original = repo.store._connect
    with original() as c:
        indexes(c)
        history_index(c)
    repo.store._connect = lambda: connection(original(), mode)
    try:
        before = await repo.memory.prepare(OWNER, PRIVATE, "苍岚观测", turns=0, fuse=False)
        assert before.memories
        with original() as c:
            c.execute("UPDATE events SET status='model_failed' WHERE id='source'")
        after = await repo.memory.prepare(OWNER, PRIVATE, "苍岚观测", turns=0, fuse=False)
        assert not after.memories
        assert not await repo.memory.context_valid(OWNER, PRIVATE, before)
        assert repo.rows("memories")[0]["id"] == mid
    finally:
        repo.store._connect = original


@pytest.mark.parametrize("fail_at", ["map", "triggers"])
async def test_stable_docid_rebuild_failure_rolls_back_all_temp_objects(repo, fail_at):
    from experiments.memory_m4b3.stable_fts import install

    await repo.put("source", "我保存苍岚观测记录", key="observation")
    with repo.store._connect() as c:
        original = [tuple(r) for r in c.execute("SELECT rowid,* FROM memory_fts")]
        triggers = [
            tuple(r)
            for r in c.execute(
                "SELECT name,sql FROM sqlite_master WHERE type='trigger' AND name LIKE 'memory_%' ORDER BY name"
            )
        ]
        c.execute("BEGIN IMMEDIATE")
        with pytest.raises(RuntimeError):
            install(c, fail_at=fail_at)
        c.rollback()
        assert (
            c.execute("SELECT 1 FROM sqlite_master WHERE name='lab_fts_docids'").fetchone() is None
        )
        assert [tuple(r) for r in c.execute("SELECT rowid,* FROM memory_fts")] == original
        assert [
            tuple(r)
            for r in c.execute(
                "SELECT name,sql FROM sqlite_master WHERE type='trigger' AND name LIKE 'memory_%' ORDER BY name"
            )
        ] == triggers


async def test_stable_docids_survive_vacuum_and_changed_source_rowid(repo, tmp_path):
    from experiments.memory_m4b3.stable_fts import install, mapping

    a = await repo.put("a", "我保存苍岚观测记录", key="a")
    b = await repo.put("b", "我保存苍岚观测补充", key="b")
    with repo.store._connect() as c:
        c.execute("BEGIN IMMEDIATE")
        install(c)
        c.commit()
        before = mapping(c)
        fts_before = [tuple(r) for r in c.execute("SELECT rowid,* FROM memory_fts ORDER BY rowid")]
        c.execute("UPDATE memories SET rowid=rowid+10000")
        c.commit()
        c.execute("VACUUM")
        assert mapping(c) == before
        assert [
            tuple(r) for r in c.execute("SELECT rowid,* FROM memory_fts ORDER BY rowid")
        ] == fts_before
        assert not c.execute("PRAGMA foreign_key_check").fetchall()
        c.execute("UPDATE memories SET tokens=? WHERE id=?", ("新星", a))
        c.commit()
        assert (
            c.execute("SELECT memory_id FROM memory_fts WHERE memory_fts MATCH '新星'").fetchone()[
                0
            ]
            == a
        )
        assert (
            c.execute(
                "SELECT memory_id FROM memory_fts WHERE memory_fts MATCH '苍岚' AND memory_id=?",
                (a,),
            ).fetchone()
            is None
        )
        c.execute("BEGIN IMMEDIATE")
        c.execute("DELETE FROM memories WHERE id=?", (b,))
        assert c.execute("SELECT 1 FROM memory_fts WHERE memory_id=?", (b,)).fetchone() is None
        assert b not in mapping(c)
        c.rollback()  # No authority deletion API is being certified by this index test.
        assert b in mapping(c)
        import sqlite3

        copy = sqlite3.connect(tmp_path / "synthetic-index-copy.sqlite3")
        try:
            c.backup(copy)
            assert dict(copy.execute("SELECT memory_id,doc_id FROM lab_fts_docids")) == before
        finally:
            copy.close()


async def test_stable_docids_do_not_reuse_deleted_identity_on_new_insert(repo):
    from experiments.memory_m4b3.stable_fts import install, mapping

    a = await repo.put("a", "我保存苍岚观测记录", key="a")
    b = await repo.put("b", "我保存苍岚观测补充", key="b")
    with repo.store._connect() as c:
        c.execute("BEGIN IMMEDIATE")
        install(c)
        c.commit()
        old = mapping(c)
        c.execute("DELETE FROM memories WHERE id=?", (b,))
        c.commit()
        assert b not in mapping(c)
        assert c.execute("SELECT 1 FROM memory_fts WHERE memory_id=?", (b,)).fetchone() is None
        assert not c.execute("PRAGMA foreign_key_check").fetchall()
        # Pure index identity test, not a provenance/cognition writer contract.
        c.execute(
            "INSERT INTO memories SELECT 'new-synthetic',owner,scope,origin_scope,kind,'new-key',content,evidence,source_event,confidence,epistemic,occurred_at,updated_at,tokens FROM memories WHERE id=?",
            (a,),
        )
        c.commit()
        assert mapping(c)["new-synthetic"] > max(old.values())
        assert (
            c.execute("SELECT rowid FROM memory_fts WHERE memory_id='new-synthetic'").fetchone()[0]
            == mapping(c)["new-synthetic"]
        )


async def test_corrupt_stable_mapping_refuses_update_and_delete_without_partial_changes(repo):
    import sqlite3

    from experiments.memory_m4b3.stable_fts import install

    a = await repo.put("a", "我保存苍岚观测记录", key="a")
    with repo.store._connect() as c:
        c.execute("BEGIN IMMEDIATE")
        install(c)
        c.commit()
        c.execute("DELETE FROM lab_fts_docids WHERE memory_id=?", (a,))
        c.commit()
        old = c.execute("SELECT tokens FROM memories WHERE id=?", (a,)).fetchone()[0]
        for sql, params in [
            ("UPDATE memories SET tokens=? WHERE id=?", ("changed", a)),
            ("DELETE FROM memories WHERE id=?", (a,)),
        ]:
            with pytest.raises(sqlite3.IntegrityError, match="unverified_fts_identity"):
                c.execute(sql, params)
            c.rollback()
            assert c.execute("SELECT tokens FROM memories WHERE id=?", (a,)).fetchone()[0] == old
        assert c.execute("SELECT 1 FROM memory_fts WHERE memory_id=?", (a,)).fetchone()


@pytest.mark.parametrize("end", ["commit", "rollback"])
async def test_reused_negative_cache_connection_cannot_lend_old_transaction_proof(repo, end):
    from experiments.memory_m4b2.sql_lab import FTS_PREFIX, ORDER
    from nianqing.memory_recall import RecallView

    mid = await repo.put("source", "我保存苍岚观测记录", key="observation")
    c = Connection(repo.store._connect(), "bulk_callback")
    sql = (
        FTS_PREFIX
        + "m.owner=? AND m.scope IN (?,?) AND m.epistemic IN ('reported','observed') AND recall_visible(m.id)"
        + ORDER
    )
    args = ("苍岚", OWNER, PRIVATE, "@shared", 6)
    try:
        c.execute("BEGIN")
        view = RecallView(c, OWNER, PRIVATE, None)
        c.create_function("recall_visible", 1, view.visible)
        assert [r["id"] for r in c.execute(sql, args)] == [mid]
        assert not c.proven
        getattr(c, end)()
        with repo.store._connect() as other:
            other.execute("UPDATE events SET status='model_failed' WHERE id='source'")
        c.execute("BEGIN")
        with pytest.raises(ValueError, match="bound RecallView"):
            c.execute(sql, args)
        fresh = RecallView(c, OWNER, PRIVATE, None)
        c.create_function("recall_visible", 1, fresh.visible)
        assert list(c.execute(sql, args)) == []
        assert not c.proven
    finally:
        c.close()


@pytest.mark.parametrize(
    "change", ["history_reduced", "history_state_changed", "missing_reference"]
)
def test_performance_qualification_rejects_history_or_evidence_loss(change):
    from experiments.memory_m4b3.benchmark import verified_rows

    ref = {
        "memories": [{"id": "m"}],
        "history": [{"role": "assistant", "content": "old"}],
        "state": {"memories": {"m": ("r",)}, "history": [{"event": "turn", "version": "v1"}]},
    }
    import copy

    b = copy.deepcopy(ref)
    if change == "history_reduced":
        b["history"] = []
    elif change == "history_state_changed":
        b["state"]["history"][0]["version"] = "v2"
    row = {
        "status": "available",
        "memory_binding_equal": True,
        "same_input_binding_equal": None if change == "missing_reference" else b == ref,
        "final_valid": True,
        "ms": 1,
    }
    assert not verified_rows([row], 1)
    row["same_input_binding_equal"] = True
    assert verified_rows([row], 1)
