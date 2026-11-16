"""Online deletion bounds over isolated SQLite; no real data or external calls."""

import json

import pytest
from test_activity import OWNER as ACTIVITY_OWNER
from test_activity import PRIVATE as ACTIVITY_PRIVATE
from test_activity import runtime as runtime
from test_claim_evidence import candidate, confirm, withdraw
from test_dependency_impact import history, read, turn
from test_evidence_reassessment import evidence_pair
from test_memory_cognition import _state_dependencies
from test_memory_versions import OWNER, PRIVATE, Repository
from test_qq_social import Runtime as QQRuntime

from nianqing import dependency_impact, memory_evidence, memory_invalidation, queued_reads
from nianqing.activity import ActivityProposal
from nianqing.memory import MemoryDraft
from nianqing.memory_evidence import WRITER, privacy_closure
from nianqing.memory_invalidation import retire_current
from nianqing.speech import SpeechService
from nianqing.vision import VisionService, VisualGuess


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "closure-boundaries.sqlite3")


@pytest.fixture
async def activity_runtime(runtime):
    return runtime


@pytest.fixture
async def qq_runtime(tmp_path):
    rig = QQRuntime(tmp_path / "closure-qq.sqlite3")
    await rig.start()
    yield rig
    for chat in reversed(rig.services):
        if chat.run_id is not None:
            await chat.close()


def link_copy(conn, left, right, *, status="active", relation="supports"):
    left_revision = conn.execute(
        "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?", (left,)
    ).fetchone()[0]
    right_revision = conn.execute(
        "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?", (right,)
    ).fetchone()[0]
    conn.execute(
        "UPDATE memory_revision_provenance SET writer=? WHERE revision_id=?",
        (WRITER, left_revision),
    )
    conn.execute(
        """INSERT INTO memory_associations(id,source_revision,relation_type,
        target_revision,evidence_revision,status) VALUES(lower(hex(randomblob(16))),?,?,?,?,?)""",
        (left_revision, relation, right_revision, left_revision, status),
    )


async def test_privacy_closure_follows_withdrawn_copies_and_hard_descendants(repository):
    first = await repository.put("a", "我叫甲", key="name", kind="person")
    second = await repository.put("b", "我喜欢茶", key="preference:茶")
    third = await repository.put("c", "我喜欢画画", key="preference:画画")
    with repository.store._connect() as conn:
        link_copy(conn, first, second, status="withdrawn")
        conn.execute("INSERT INTO memory_links VALUES(?,?)", (second, third))
        assert set(privacy_closure(repository.memory, conn, [first])) == {first, second, third}
        assert set(privacy_closure(repository.memory, conn, [second])) == {first, second, third}


async def test_semantic_association_is_not_a_privacy_dependency(repository):
    first = await repository.put("a", "我叫甲", key="name", kind="person")
    second = await repository.put("b", "我喜欢茶", key="preference:茶")
    with repository.store._connect() as conn:
        link_copy(conn, first, second, relation="co_occurs")
        assert privacy_closure(repository.memory, conn, [first]) == [first]


@pytest.mark.parametrize("edge", ["hard", "copy"])
async def test_cross_person_closure_rejected_without_deleting_either_person(repository, edge):
    first = await repository.put("a", "我叫甲", key="name", kind="person")
    other = await repository.put(
        "b", "我叫乙", key="name", kind="person", owner="qq:other", scope="private:other"
    )
    with repository.store._connect() as conn:
        if edge == "copy":
            link_copy(conn, first, other)
        else:
            conn.execute("INSERT INTO memory_links VALUES(?,?)", (first, other))
        with pytest.raises(RuntimeError):
            privacy_closure(repository.memory, conn, [first])
        assert conn.execute("SELECT count(*) FROM memories").fetchone()[0] == 2


@pytest.mark.parametrize("budget", ["MAX_PRIVACY_CLOSURE_NODES", "MAX_PRIVACY_COPY_EDGES"])
async def test_privacy_budget_failure_precedes_destructive_sql(repository, monkeypatch, budget):
    first = await repository.put("a", "我叫甲", key="name", kind="person")
    second = await repository.put("b", "我喜欢茶", key="preference:茶")
    with repository.store._connect() as conn:
        link_copy(conn, first, second)
        before = list(conn.execute("SELECT * FROM memories"))
        monkeypatch.setattr(memory_evidence, budget, 1 if budget.endswith("NODES") else 0)
        statements = []
        conn.set_trace_callback(statements.append)
        with pytest.raises(RuntimeError, match="budget_exceeded"):
            privacy_closure(repository.memory, conn, [first])
        conn.set_trace_callback(None)
        assert list(conn.execute("SELECT * FROM memories")) == before
        assert not any(
            sql.lstrip().upper().startswith(("DELETE", "UPDATE", "INSERT")) for sql in statements
        )


@pytest.mark.parametrize("budget", ["MAX_RETIRE_SCAN_ROWS", "MAX_RETIRE_EVIDENCE_CHARS"])
async def test_retirement_budget_rejects_before_cancellation(repository, monkeypatch, budget):
    memory_id, _, _, _, _, goal_ids = await _state_dependencies(repository)
    monkeypatch.setattr(memory_invalidation, budget, 1)
    with repository.store._connect() as conn:
        statements = []
        conn.set_trace_callback(statements.append)
        with pytest.raises(RuntimeError, match="budget_exceeded"):
            retire_current(conn, memory_id, "living")
        conn.set_trace_callback(None)
        assert (
            conn.execute("SELECT status FROM goals WHERE id=?", (goal_ids[1],)).fetchone()[0]
            == "pending"
        )
        assert not any(
            sql.lstrip().upper().startswith(("DELETE", "UPDATE", "INSERT")) for sql in statements
        )


async def test_unverifiable_retirement_evidence_rejects_before_any_write(repository):
    memory_id, _, _, _, _, goal_ids = await _state_dependencies(repository)
    with repository.store._connect() as conn:
        conn.execute("UPDATE activities SET evidence='not-json' WHERE id='activity-pending'")
        statements = []
        conn.set_trace_callback(statements.append)
        with pytest.raises(RuntimeError, match="evidence_unverifiable"):
            retire_current(conn, memory_id, "living")
        conn.set_trace_callback(None)
        assert (
            conn.execute("SELECT status FROM goals WHERE id=?", (goal_ids[1],)).fetchone()[0]
            == "pending"
        )
        assert not any(
            sql.lstrip().upper().startswith(("DELETE", "UPDATE", "INSERT")) for sql in statements
        )


async def test_cross_person_goal_edge_rejects_before_cancellation(repository):
    memory_id, _, _, _, _, goal_ids = await _state_dependencies(repository)
    with repository.store._connect() as conn:
        conn.execute("UPDATE goals SET owner='qq:other' WHERE id=?", (goal_ids[1],))
        statements = []
        conn.set_trace_callback(statements.append)
        with pytest.raises(RuntimeError, match="owner_mismatch"):
            retire_current(conn, memory_id, "living")
        conn.set_trace_callback(None)
        assert (
            conn.execute("SELECT status FROM goals WHERE id=?", (goal_ids[1],)).fetchone()[0]
            == "pending"
        )
        assert not any(
            sql.lstrip().upper().startswith(("DELETE", "UPDATE", "INSERT")) for sql in statements
        )


async def test_retirement_scrubs_unexecuted_decision_preserves_real_experience(repository):
    memory_id, summary, experience, _, _, goal_ids = await _state_dependencies(
        repository, via_summary=True
    )
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE activities SET decision='私人地点推导的待执行理由' WHERE id='activity-pending'"
        )
        before = dict(
            conn.execute("SELECT * FROM activities WHERE id='activity-completed'").fetchone()
        )
        retire_current(conn, memory_id, "living")
        pending = conn.execute("SELECT * FROM activities WHERE id='activity-pending'").fetchone()
        completed = conn.execute(
            "SELECT * FROM activities WHERE id='activity-completed'"
        ).fetchone()
        assert pending["payload"] == "{}" and pending["decision"] == "current_evidence_changed"
        assert (
            completed["decision"] == before["decision"] and completed["result"] == before["result"]
        )
        assert conn.execute("SELECT id FROM memories WHERE id=?", (experience,)).fetchone()
        assert not conn.execute("SELECT id FROM memories WHERE id=?", (summary,)).fetchone()
        assert memory_id in json.loads(completed["evidence"])
        assert (
            conn.execute("SELECT status FROM goals WHERE id=?", (goal_ids[0],)).fetchone()[0]
            == "completed"
        )
        retained = dict(completed)
        retire_current(conn, memory_id, "living")
        assert (
            dict(conn.execute("SELECT * FROM activities WHERE id='activity-completed'").fetchone())
            == retained
        )


async def test_closed_copy_cycle_terminates_without_creating_evidence(repository):
    first = await repository.put("a", "我叫甲", key="name", kind="person")
    second = await repository.put("b", "我喜欢茶", key="preference:茶")
    with repository.store._connect() as conn:
        link_copy(conn, first, second)
        link_copy(conn, second, first)
        before = conn.execute("SELECT count(*) FROM memory_revisions").fetchone()[0]
        assert set(privacy_closure(repository.memory, conn, [first])) == {first, second}
        assert conn.execute("SELECT count(*) FROM memory_revisions").fetchone()[0] == before


async def test_empty_privacy_closure_idempotent(repository):
    with repository.store._connect() as conn:
        assert privacy_closure(repository.memory, conn, []) == []
        assert privacy_closure(repository.memory, conn, ["already-erased"]) == []


async def test_supplementary_confirmation_preserves_independent_fact_and_reader(repository):
    fact = await repository.put("independent-source", "我住在上海", key="residence")
    descendant = await repository.put("independent-reader", "我叫小林", key="name", kind="person")
    with repository.store._connect() as conn:
        turn(repository, conn, "independent-source")
        turn(repository, conn, "independent-reader")
        read(conn, "independent-reader", fact)
    claim = await candidate(repository, "我可能住在上海")
    before = {r["event_id"]: r for r in repository.rows("dialogue_read_receipts")}
    original = repository.revisions(fact)

    result = await confirm(repository, claim, statement="我目前住在上海")

    assert result["status"] == "confirmed" and result["memory_id"] == fact
    after = {r["event_id"]: r for r in repository.rows("dialogue_read_receipts")}
    assert after["independent-source"] == before["independent-source"]
    assert after["independent-reader"] == before["independent-reader"]
    assert repository.revisions(fact) == original
    assert descendant in {r["id"] for r in repository.rows("memories")}


async def test_primary_withdrawal_preserves_independent_proof_turn_and_its_derived_memory(
    repository,
):
    first, second, fact = await evidence_pair(repository)
    descendant = await repository.put("proof-b-reader", "我叫小林", key="name", kind="person")
    with repository.store._connect() as conn:
        turn(repository, conn, "proof-b")
        turn(repository, conn, "proof-b-reader")
        history(conn, "proof-b-reader", "proof-b")
    before = {r["event_id"]: r for r in repository.rows("dialogue_read_receipts")}
    original = repository.revisions(second)

    assert (await withdraw(repository, first))["status"] == "withdrawn"

    after = {r["event_id"]: r for r in repository.rows("dialogue_read_receipts")}
    assert after["proof-b"] == before["proof-b"]
    assert after["proof-b-reader"] == before["proof-b-reader"]
    assert repository.revisions(second) == original
    assert descendant in {r["id"] for r in repository.rows("memories")}
    assert (
        next(r for r in repository.rows("memories") if r["id"] == fact)["epistemic"] == "reported"
    )


async def test_old_claim_withdrawal_protects_newer_independent_version_and_readers(repository):
    first, _, fact = await evidence_pair(repository)
    repository.source("old-version-reader")
    with repository.store._connect() as conn:
        turn(repository, conn, "old-version-reader")
        read(conn, "old-version-reader", fact)
    assert await repository.put("independent-move", "我搬到广州了", key="residence") == fact
    descendant = await repository.put("new-version-reader", "我叫小林", key="name", kind="person")
    with repository.store._connect() as conn:
        turn(repository, conn, "independent-move")
        turn(repository, conn, "new-version-reader")
        read(conn, "new-version-reader", fact)
        # Keep the known obsolete exact-version read; do not silently rebind it
        # to the newer independent version just because the memory ID survived.
        turn(repository, conn, "old-version-reader")
    before = {r["event_id"]: r for r in repository.rows("dialogue_read_receipts")}
    original = repository.revisions(fact)[-1]

    assert (await withdraw(repository, first))["status"] == "withdrawn"

    after = {r["event_id"]: r for r in repository.rows("dialogue_read_receipts")}
    assert after["independent-move"] == before["independent-move"]
    assert after["new-version-reader"] == before["new-version-reader"]
    assert after["old-version-reader"]["status"] == "partial"
    assert repository.revisions(fact)[-1] == original
    assert descendant in {r["id"] for r in repository.rows("memories")}


async def test_privacy_erasure_ignores_ordinary_independent_cognition_protection(repository):
    first, second, fact = await evidence_pair(repository)
    with repository.store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        # Trusted privacy deletion must never be weakened by the ordinary
        # correction-only protection argument, even if a caller supplies it.
        intent = repository.memory._privacy_intent(
            conn, [first], OWNER, "privacy_deleted", protected_memory_ids=[fact]
        )
        assert not conn.execute("SELECT id FROM memories WHERE id=?", (fact,)).fetchone()
        assert not conn.execute("SELECT id FROM memories WHERE id=?", (second,)).fetchone()
        conn.rollback()
    # The external intent persists on rollback; this fixture does not reopen
    # the live store or falsely claim the mutation was completed.
    assert intent is not None


async def test_independent_protection_cannot_exempt_a_proven_contaminated_write(repository):
    root = await repository.put("source", "我喜欢茶", key="preference:茶")
    repository.source("protected-source")
    with repository.store._connect() as conn:
        SpeechService.persist_history(conn, OWNER, PRIVATE, "protected-source", [])
        protected = conn.execute(
            "SELECT id FROM memories WHERE source_event='protected-source'"
        ).fetchone()[0]
        turn(repository, conn, "protected-source")
        read(conn, "protected-source", root)
        conn.commit()
        conn.execute("BEGIN IMMEDIATE")
        statements = []
        conn.set_trace_callback(statements.append)
        with pytest.raises(
            dependency_impact.ImpactUnavailable, match="invalidated read provenance"
        ):
            dependency_impact.plan(conn, OWNER, [root], protected_memory_ids=[protected])
        conn.set_trace_callback(None)
        assert not any(
            sql.lstrip().upper().startswith(("DELETE", "UPDATE", "INSERT")) for sql in statements
        )
        assert conn.execute("SELECT count(*) FROM memories").fetchone()[0] == 2


async def test_protection_keeps_direct_user_statement_in_a_contaminated_reply_turn(repository):
    root = await repository.put("source", "我喜欢茶", key="preference:茶")
    protected = await repository.put("protected-source", "我喜欢画画", key="preference:画画")
    with repository.store._connect() as conn:
        turn(repository, conn, "protected-source")
        read(conn, "protected-source", root)
        conn.commit()
        conn.execute("BEGIN IMMEDIATE")
        result = dependency_impact.plan(conn, OWNER, [root], protected_memory_ids=[protected])
        assert result.memory_ids == (root,)
        assert "protected-source" in result.event_ids
        assert repository.revisions(protected)[0]["source_kind"] == "user_direct"


async def test_confirmation_self_report_is_not_derived_from_same_turn_reply_inputs(repository):
    root = await repository.put("source", "我喜欢茶", key="preference:茶")
    claim = await candidate(repository)
    confirmed = await confirm(repository, claim)
    fact = confirmed["memory_id"]
    with repository.store._connect() as conn:
        turn(repository, conn, "confirm")
        read(conn, "confirm", root)
        conn.commit()
        conn.execute("BEGIN IMMEDIATE")
        result = dependency_impact.plan(conn, OWNER, [root])
        assert "confirm" in result.event_ids
        assert not {claim, fact} & set(result.memory_ids)


@pytest.mark.parametrize("medium", ["speech", "vision"])
async def test_same_turn_real_media_observation_is_not_a_reply_derivative(repository, medium):
    root = await repository.put("source", "我喜欢茶", key="preference:茶")
    repository.source("media-turn")
    with repository.store._connect() as conn:
        common = {
            "event_id": "media-turn",
            "actor": OWNER,
            "scope": PRIVATE,
            "provider_id": "local-test",
            "local": True,
        }
        if medium == "speech":
            SpeechService.persist(
                conn,
                {
                    **common,
                    "text": "本轮收到的独立音频",
                    "confidence": 0.6,
                    "sha256": "a" * 64,
                    "source": "qq-audio:sha256:" + "a" * 64,
                },
            )
        else:
            VisionService.persist(
                conn,
                {
                    **common,
                    "guess": VisualGuess(summary="本轮收到的独立图片"),
                    "images": [{"sha256": "a" * 64, "source": "qq-image:sha256:" + "a" * 64}],
                },
            )
        observed = conn.execute(
            "SELECT id FROM memories WHERE source_event='media-turn'"
        ).fetchone()[0]
        turn(repository, conn, "media-turn")
        read(conn, "media-turn", root)
        conn.commit()
        conn.execute("BEGIN IMMEDIATE")
        result = dependency_impact.plan(conn, OWNER, [root])
        assert "media-turn" in result.event_ids
        assert observed not in result.memory_ids


@pytest.mark.parametrize("kind", ["review", "develop_interest"])
async def test_completed_activity_auxiliary_only_source_reaches_outputs_and_readers(
    activity_runtime, kind
):
    runtime = activity_runtime
    chat = runtime.chat
    if kind == "develop_interest":
        await runtime.seed()
    event, statement = "auxiliary-only-source", "我喜欢碧玉松针茶"
    assert chat.store._claim(event, ACTIVITY_PRIVATE, ACTIVITY_OWNER, chat.run_id)
    chat.store._finish(event, "generated", "synthetic_fixture")
    context = await chat.memory.prepare(ACTIVITY_OWNER, ACTIVITY_PRIVATE, statement, turns=0)
    assert await chat.memory.commit_turn(
        ACTIVITY_OWNER,
        ACTIVITY_PRIVATE,
        event,
        statement,
        "合成确认",
        [MemoryDraft(key="auxiliary-source", content=statement, evidence=statement)],
        context.epoch,
        turns=0,
    )
    (source,) = runtime.rows("SELECT id FROM memories WHERE key='auxiliary-source'")
    root = source["id"]
    assert await chat.persona.change(
        "short_term",
        "focus",
        ["仅用于合成内部活动的关注"],
        [root],
        owner=ACTIVITY_OWNER,
        scope=ACTIVITY_PRIVATE,
    )
    snapshot = await chat.activity.context(ACTIVITY_OWNER, ACTIVITY_PRIVATE)
    assert root not in {m["id"] for m in snapshot["memories"]}
    identifier = await chat.activity.enqueue(
        ACTIVITY_OWNER,
        ACTIVITY_PRIVATE,
        ActivityProposal(kind=kind, reason="只用已授权来源进行内部活动。", topic="天文学"),
    )
    assert (await chat.activity._execute(identifier))["status"] == "completed"
    (activity,) = runtime.rows("SELECT * FROM activities WHERE id=?", (identifier,))
    capsule = json.loads(activity["payload"])[queued_reads.KEY]
    assert root not in json.loads(activity["evidence"])
    assert root not in {entry[0] for entry in capsule["memories"]}
    assert root in queued_reads.refs(activity["payload"])["memory_ids"]
    (output,) = runtime.rows("SELECT id FROM memories WHERE key=?", ("activity:" + identifier,))
    assert not runtime.rows(
        "SELECT * FROM memory_links WHERE source_id=? AND derived_id=?", (root, output["id"])
    )
    reader = "activity-output-reader"
    assert chat.store._claim(reader, ACTIVITY_PRIVATE, ACTIVITY_OWNER, chat.run_id)
    chat.store._finish(reader, "generated", "synthetic_fixture")
    with chat.store._connect() as conn:
        turn(None, conn, reader, owner=ACTIVITY_OWNER, scope=ACTIVITY_PRIVATE)
        read(conn, reader, output["id"])
        conn.commit()
        conn.execute("BEGIN IMMEDIATE")
        plan = dependency_impact.plan(conn, ACTIVITY_OWNER, [root])
        assert plan.derived_activity_events == (activity["source_event"],)
        assert output["id"] in plan.derived_memory_ids
        assert reader in plan.event_ids
    assert await chat.memory.delete(ACTIVITY_OWNER, ACTIVITY_PRIVATE, root)
    assert not runtime.rows("SELECT * FROM memories WHERE id=?", (output["id"],))
    assert not runtime.rows("SELECT * FROM memory_revisions WHERE memory_id=?", (output["id"],))
    assert not runtime.rows("SELECT * FROM dialogue WHERE event_id=?", (reader,))
    assert not runtime.rows("SELECT * FROM goals WHERE source_event=?", (activity["source_event"],))
    (retained,) = runtime.rows("SELECT * FROM activities WHERE id=?", (identifier,))
    assert retained["status"] == "completed" and retained["payload"] == "{}"


async def test_completed_qq_capsule_only_source_reaches_receipt_output(qq_runtime):
    runtime = qq_runtime
    chat = runtime.chat
    route, evidence = await runtime.seed()
    owner, scope = route["actor"], route["scope"]
    event, statement = "qq-capsule-only-source", "我喜欢碧玉松针茶"
    assert chat.store._claim(event, scope, owner, chat.run_id)
    chat.store._finish(event, "generated", "synthetic_fixture")
    context = await chat.memory.prepare(owner, scope, statement, turns=0)
    assert await chat.memory.commit_turn(
        owner,
        scope,
        event,
        statement,
        "合成确认",
        [MemoryDraft(key="qq-extra-input", content=statement, evidence=statement)],
        context.epoch,
        turns=0,
    )
    with chat.store._connect() as conn:
        root = conn.execute("SELECT id FROM memories WHERE key='qq-extra-input'").fetchone()[0]
    planner_reads = await chat.memory.prepare(owner, scope, "碧玉松针茶", turns=0)
    assert root in {memory["id"] for memory in planner_reads.memories}
    identifier = await chat.qq.enqueue(
        route,
        "private_message",
        payload={"text": "合成上下文草稿"},
        evidence=evidence,
        read_context=planner_reads,
        dedup_key="capsule-only-receipt",
    )
    assert (await chat.qq.execute(identifier))["status"] == "sent"
    operation = await chat.qq.ledger.operation(identifier)
    assert root not in operation["evidence"]
    assert root in queued_reads.refs(operation["payload"])["memory_ids"]
    receipt_event = "qq-operation:" + identifier
    with chat.store._connect() as conn:
        output = conn.execute(
            "SELECT id FROM memories WHERE source_event=?", (receipt_event,)
        ).fetchone()[0]
        assert not conn.execute(
            "SELECT 1 FROM memory_links WHERE source_id=? AND derived_id=?", (root, output)
        ).fetchone()
        conn.execute("BEGIN IMMEDIATE")
        plan = dependency_impact.plan(conn, owner, [root])
        assert output in plan.derived_memory_ids
        assert receipt_event in plan.event_ids and not plan.derived_activity_events
    assert await chat.memory.delete(owner, scope, root)
    with chat.store._connect() as conn:
        assert not conn.execute("SELECT id FROM memories WHERE id=?", (output,)).fetchone()
        assert not conn.execute(
            "SELECT id FROM memory_revisions WHERE memory_id=?", (output,)
        ).fetchone()
    retained = await chat.qq.ledger.operation(identifier)
    assert retained["status"] == "sent" and retained["payload"] == {}
    assert len(runtime.adapter.calls) == 1
