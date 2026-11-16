"""Synthetic online closure/cleanup; no user database or external operations."""

import json

import pytest
from test_memory_versions import GROUP, OWNER, PRIVATE, Repository

from nianqing import dependency_impact as impact
from nianqing.memory_versions import capture
from nianqing.speech import SpeechService

OTHER = "qq:impact-other"


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "impact.sqlite3")


def turn(repository, conn, event_id, *, owner=OWNER, scope=PRIVATE, coverage=None):
    if not conn.execute("SELECT 1 FROM events WHERE id=?", (event_id,)).fetchone():
        # All fixture events are created before the caller's transaction.
        raise AssertionError("Missing synthetic event")
    conn.execute(
        "INSERT OR REPLACE INTO dialogue VALUES(?,?,?,?,?,?)",
        (
            event_id,
            owner,
            scope,
            "私人正文-" + event_id,
            "私人回答-" + event_id,
            "2026-01-01T00:00:00Z",
        ),
    )
    conn.execute(
        "INSERT INTO dialogue_read_receipts VALUES(?,?,?,'recorded',?,?) "
        "ON CONFLICT(event_id) DO UPDATE SET status='recorded',coverage=excluded.coverage",
        (event_id, owner, scope, "2026-01-01T00:00:00Z", json.dumps(coverage or [impact.COVERAGE])),
    )


def read(conn, event_id, mid):
    row = conn.execute(
        "SELECT id,source_event FROM memory_revisions WHERE memory_id=? AND status='current'",
        (mid,),
    ).fetchone()
    conn.execute(
        "INSERT INTO dialogue_memory_reads VALUES(?,?,?,?,'direct','')",
        (event_id, mid, row["id"], row["source_event"]),
    )


def history(conn, event_id, previous):
    conn.execute("INSERT INTO dialogue_history_reads VALUES(?,?,'recorded')", (event_id, previous))


def begin(repository):
    conn = repository.store._connect()
    conn.execute("BEGIN IMMEDIATE")
    return conn


async def chain(repository):
    root = await repository.put("source-a", "我喜欢琥珀薄荷茶", key="root")
    unrelated = await repository.put("source-other", "无关独立事实", key="other")
    for event_id in ("reply-b", "reply-c", "reply-d", "unrelated"):
        repository.source(event_id)
    with begin(repository) as conn:
        # This actual writer consumes the reply; the fixture intentionally has
        # no hard source edge so the exact reply-read route must carry it.
        SpeechService.persist_history(conn, OWNER, PRIVATE, "reply-b", [])
        derived = conn.execute("SELECT id FROM memories WHERE source_event='reply-b'").fetchone()[0]
        for eid in ("source-a", "reply-b", "reply-c", "reply-d", "unrelated"):
            turn(repository, conn, eid)
        read(conn, "reply-b", root)
        read(conn, "reply-c", derived)
        history(conn, "reply-d", "reply-c")
    return root, derived, unrelated


async def test_closure_follows_exact_reads_generated_memories_and_history(repository):
    root, derived, unrelated = await chain(repository)
    with begin(repository) as conn:
        before = conn.total_changes
        result = impact.plan(conn, OWNER, [root])
        assert conn.total_changes == before
        assert result.root_memory_ids == (root,)
        assert result.derived_memory_ids == (derived,)
        assert set(result.memory_ids) == {root, derived} and unrelated not in result.memory_ids
        assert set(result.event_ids) == {"source-a", "reply-b", "reply-c", "reply-d"}
        assert len(result.revision_ids) == 2


async def test_privacy_erases_exact_bodies_child_edges_and_capsule_hashes(repository):
    root, _, _ = await chain(repository)
    with begin(repository) as conn:
        result = impact.plan(conn, OWNER, [root])
        impact.apply(conn, result, private=True, reason="private text must not be persisted")
        assert {r[0] for r in conn.execute("SELECT event_id FROM dialogue")} == {"unrelated"}
        for eid in result.event_ids:
            header = conn.execute(
                "SELECT * FROM dialogue_read_receipts WHERE event_id=?", (eid,)
            ).fetchone()
            assert header["status"] == "partial"
            assert json.loads(header["coverage"]) == [impact.COVERAGE, impact.ERASED]
            assert not conn.execute(
                "SELECT 1 FROM dialogue_memory_reads WHERE event_id=?", (eid,)
            ).fetchone()
            assert not conn.execute(
                "SELECT 1 FROM dialogue_history_reads WHERE event_id=?", (eid,)
            ).fetchone()
        assert (
            conn.execute("SELECT status FROM events WHERE id='reply-b'").fetchone()[0]
            == "generated"
        )
        # Replay remains harmless, including the still present dedup event.
        before = list(conn.execute("SELECT * FROM dialogue_read_receipts ORDER BY event_id"))
        impact.apply(conn, result, private=True, reason="privacy")
        assert (
            list(conn.execute("SELECT * FROM dialogue_read_receipts ORDER BY event_id")) == before
        )


async def test_ordinary_invalidation_retains_legal_history_and_provenance(repository):
    root, _, _ = await chain(repository)
    with begin(repository) as conn:
        bodies = list(conn.execute("SELECT * FROM dialogue ORDER BY event_id"))
        refs = list(conn.execute("SELECT * FROM dialogue_memory_reads ORDER BY event_id"))
        result = impact.plan(conn, OWNER, [root])
        impact.apply(conn, result, private=False, reason="correction")
        assert list(conn.execute("SELECT * FROM dialogue ORDER BY event_id")) == bodies
        assert list(conn.execute("SELECT * FROM dialogue_memory_reads ORDER BY event_id")) == refs
        for eid in result.event_ids:
            row = conn.execute(
                "SELECT status,coverage FROM dialogue_read_receipts WHERE event_id=?", (eid,)
            ).fetchone()
            assert row["status"] == "partial" and impact.INVALIDATED in json.loads(row["coverage"])
        assert (
            conn.execute(
                "SELECT status FROM dialogue_read_receipts WHERE event_id='unrelated'"
            ).fetchone()[0]
            == "recorded"
        )


async def test_closure_uses_receipts_when_intermediate_body_was_pruned(repository):
    root, _, _ = await chain(repository)
    with begin(repository) as conn:
        conn.execute("DELETE FROM dialogue WHERE event_id IN ('reply-b','reply-c')")
        result = impact.plan(conn, OWNER, [root])
        assert "reply-d" in result.event_ids
        impact.apply(conn, result, private=True, reason="privacy")
        assert not conn.execute("SELECT 1 FROM dialogue WHERE event_id='reply-d'").fetchone()


async def test_source_turn_does_not_make_independent_same_turn_fact_a_derivative(repository):
    root = await repository.put("same-turn", "私人事实甲", key="root")
    independent = await repository.put("other-source", "独立事实乙", key="independent")
    repository.source("reads-only-independent")
    with begin(repository) as conn:
        conn.execute("UPDATE memories SET source_event='same-turn' WHERE id=?", (independent,))
        capture(conn, independent, writer="memory.commit_turn", source_kind="user_direct")
        turn(repository, conn, "reads-only-independent")
        read(conn, "reads-only-independent", independent)
        result = impact.plan(conn, OWNER, [root])
        assert result.derived_memory_ids == ()
        assert "reads-only-independent" not in result.event_ids


async def test_contaminated_reply_preserves_same_turn_direct_user_fact(repository):
    root = await repository.put("source", "我喜欢茶", key="root")
    independent = await repository.put("reply", "我喜欢画画", key="drawing")
    repository.source("independent-reader")
    with begin(repository) as conn:
        turn(repository, conn, "reply")
        read(conn, "reply", root)
        turn(repository, conn, "independent-reader")
        read(conn, "independent-reader", independent)
        result = impact.plan(conn, OWNER, [root])
        assert result.memory_ids == (root,)
        assert "reply" in result.event_ids
        assert "independent-reader" not in result.event_ids


@pytest.mark.parametrize(
    "writer", ["unregistered.plugin", "memory.commit_turn.plugin", "legacy_live_snapshot"]
)
async def test_unknown_same_turn_writer_refuses_before_any_write(repository, writer):
    root = await repository.put("source", "我喜欢茶", key="root")
    candidate = await repository.put("reply", "我喜欢画画", key="unknown")
    with begin(repository) as conn:
        conn.execute(
            "UPDATE memory_revision_provenance SET writer=? WHERE revision_id="
            "(SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?)",
            (writer, candidate),
        )
        turn(repository, conn, "reply")
        read(conn, "reply", root)
        before = conn.total_changes
        with pytest.raises(impact.ImpactUnavailable, match="Unverified writer"):
            impact.plan(conn, OWNER, [root])
        assert conn.total_changes == before
        assert conn.execute("SELECT id FROM memories WHERE id=?", (candidate,)).fetchone()


async def test_untracked_same_turn_write_cannot_claim_independent_provenance(repository):
    root = await repository.put("source", "我喜欢茶", key="root")
    candidate = await repository.put("reply", "我喜欢画画", key="drawing")
    with begin(repository) as conn:
        # The raw update invalidates the old trusted head through its existing
        # trigger, so its former writer cannot certify the new current fact.
        conn.execute("UPDATE memories SET content='未经捕获的新正文' WHERE id=?", (candidate,))
        turn(repository, conn, "reply")
        read(conn, "reply", root)
        before = conn.total_changes
        with pytest.raises(impact.ImpactUnavailable, match="Unverified writer"):
            impact.plan(conn, OWNER, [root])
        assert conn.total_changes == before


async def test_all_historical_sources_and_hard_links_are_covered(repository):
    root = await repository.put("old-source", "我喜欢茶", key="preference")
    assert await repository.put("new-source", "我喜欢咖啡", key="preference") == root
    child = await repository.put("summary-source", "派生摘要", key="summary")
    with begin(repository) as conn:
        conn.execute("INSERT INTO memory_links VALUES(?,?)", (root, child))
        result = impact.plan(conn, OWNER, [root])
        assert child in result.derived_memory_ids
        assert {"old-source", "new-source", "summary-source"} <= set(result.event_ids)
        assert len(result.revision_ids) == 3


async def test_auxiliary_manifest_precise_refs_are_propagated_and_redacted(repository):
    root = await repository.put("source-a", "私有依据", key="root")
    repository.source("auxiliary-turn")
    revision = repository.revisions(root)[0]
    capsule = {
        "format": 1,
        "mode": "normal",
        "owner": OWNER,
        "scope": PRIVATE,
        "settings_hash": "must-be-erased",
        "persona": {"changes": []},
        "social": [],
        "goals": [],
        "consent": None,
        "memories": [
            {
                "memory_id": root,
                "revision_id": revision["id"],
                "source_event": "source-a",
                "snapshot": [[root, revision["id"], PRIVATE]],
            }
        ],
    }
    with begin(repository) as conn:
        turn(
            repository,
            conn,
            "auxiliary-turn",
            coverage=[impact.COVERAGE, {"auxiliary_v1": capsule}],
        )
        result = impact.plan(conn, OWNER, [root])
        assert "auxiliary-turn" in result.event_ids
        impact.apply(conn, result, private=True, reason="privacy")
        raw = conn.execute(
            "SELECT coverage FROM dialogue_read_receipts WHERE event_id='auxiliary-turn'"
        ).fetchone()[0]
        assert "must-be-erased" not in raw and root not in raw


async def test_scope_and_owner_are_not_crossed(repository):
    root = await repository.put("source-a", "共享依据", key="root")
    for eid, scope in (("private-reply", PRIVATE), ("group-reply", GROUP)):
        repository.source(eid, scope=scope)
    repository.source("other-owner", owner=OTHER)
    with begin(repository) as conn:
        for eid, scope in (("private-reply", PRIVATE), ("group-reply", GROUP)):
            turn(repository, conn, eid, scope=scope)
            read(conn, eid, root)
        turn(repository, conn, "other-owner", owner=OTHER)
        read(conn, "other-owner", root)  # Corrupt cross-owner edge cannot expand deletion.
        result = impact.plan(conn, OWNER, [root], allowed_scope=PRIVATE)
        assert result.event_ids == ("group-reply",)
        impact.apply(conn, result, private=True, reason="sharing")
        assert {r[0] for r in conn.execute("SELECT event_id FROM dialogue")} == {
            "private-reply",
            "other-owner",
        }


async def test_unknown_history_is_counted_not_guessed_or_batch_deleted(repository):
    root = await repository.put("source-a", "私有事实", key="root")
    for eid in ("old-unknown", "partial-untracked", "missing"):
        repository.source(eid)
    with begin(repository) as conn:
        for eid in ("old-unknown", "partial-untracked", "missing"):
            turn(repository, conn, eid)
        conn.execute(
            "UPDATE dialogue_read_receipts SET status='legacy_unknown',coverage='[\"legacy_no_read_ledger\"]' WHERE event_id='old-unknown'"
        )
        conn.execute(
            "UPDATE dialogue_read_receipts SET status='partial',coverage='[\"auxiliary_inputs_untracked\"]' WHERE event_id='partial-untracked'"
        )
        conn.execute("DELETE FROM dialogue_read_receipts WHERE event_id='missing'")
        result = impact.plan(conn, OWNER, [root])
        assert result.unknown_receipts >= 2
        assert not {"old-unknown", "partial-untracked", "missing"} & set(result.event_ids)
        impact.apply(conn, result, private=True, reason="privacy")
        assert len(conn.execute("SELECT * FROM dialogue").fetchall()) == 3


async def test_plan_budget_failure_is_read_only_and_cleanup_rolls_back(repository, monkeypatch):
    root, _, _ = await chain(repository)
    with begin(repository) as conn:
        baseline = list(conn.execute("SELECT * FROM dialogue ORDER BY event_id"))
        monkeypatch.setattr(impact, "MAX_RECEIPTS", 1)
        with pytest.raises(impact.ImpactUnavailable):
            impact.plan(conn, OWNER, [root])
        assert list(conn.execute("SELECT * FROM dialogue ORDER BY event_id")) == baseline
    monkeypatch.setattr(impact, "MAX_RECEIPTS", 4096)
    conn = begin(repository)
    result = impact.plan(conn, OWNER, [root])
    impact.apply(conn, result, private=True, reason="privacy")
    conn.rollback()
    assert list(conn.execute("SELECT * FROM dialogue ORDER BY event_id")) == baseline
    conn.close()


async def test_cycle_is_bounded_and_converges_without_duplicate_rows(repository):
    root, _, _ = await chain(repository)
    with begin(repository) as conn:
        history(conn, "reply-b", "reply-d")
        result = impact.plan(conn, OWNER, [root])
        assert len(result.event_ids) == 4
        impact.apply(conn, result, private=False, reason="revocation")
        assert conn.execute("SELECT count(*) FROM dialogue_read_receipts").fetchone()[0] == 6


async def test_foreign_root_and_missing_transaction_are_refused(repository):
    root = await repository.put("source-a", "依据", key="root")
    with repository.store._connect() as conn:
        with pytest.raises(impact.ImpactUnavailable):
            impact.plan(conn, OWNER, [root])
    with begin(repository) as conn:
        with pytest.raises(impact.ImpactUnavailable):
            impact.plan(conn, OTHER, [root])


async def test_cross_owner_hard_edge_is_rejected_before_any_write(repository):
    root = await repository.put("source-a", "自己的依据", key="root")
    foreign = await repository.put("foreign-source", "其他人的事实", key="foreign", owner=OTHER)
    with begin(repository) as conn:
        conn.execute("INSERT INTO memory_links VALUES(?,?)", (root, foreign))
        before = conn.total_changes
        with pytest.raises(impact.ImpactUnavailable, match="Cross-owner"):
            impact.plan(conn, OWNER, [root])
        assert conn.total_changes == before
