"""D2-B1: synthetic read-closure validation, with no external model or QQ IO."""

import json

import pytest
from test_claim_evidence import GROUP, OWNER, PRIVATE, Repository
from test_dialogue_reads import commit, prepare, rows

from nianqing.memory import MemoryContextChanged, MemoryStore, tokenize
from nianqing.memory_versions import before_update, capture

OTHER = "qq:history-validation-other"
SECRET = "琥珀薄荷茶"


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "history-validation.sqlite3")


async def reply(repository, identifier, query="", *, text=None, owner=OWNER, scope=PRIVATE):
    context = await prepare(repository, identifier, query, owner=owner, scope=scope)
    await repository.memory.capture_reads(owner, scope, context)
    assert await commit(
        repository,
        identifier,
        context,
        owner=owner,
        scope=scope,
        prompt=query or f"继续合成话题-{identifier}",
        reply=text or f"合成回答-{identifier}",
    )
    return context


async def quoted(repository):
    memory_id = await repository.put("fact-a", "我喜欢" + SECRET)
    await reply(repository, "reply-b", SECRET, text="你喜欢" + SECRET)
    assert not any(row["source_event"] == "reply-b" for row in repository.rows("memories"))
    return memory_id


def raw_fail(repository, event_id="fact-a"):
    # Deliberately bypass supported privacy invalidation, preserving epoch and
    # historical source rows to exercise the original stale-quote defect.
    with repository.store._connect() as conn:
        conn.execute("UPDATE events SET status='failed' WHERE id=?", (event_id,))


async def history(repository, *, owner=OWNER, scope=PRIVATE):
    return await repository.memory.prepare(owner, scope, "量子纠缠", turns=6)


def body(context):
    return "\n".join(turn["content"] for turn in context.history)


def validate(repository, identifier, *, owner=OWNER, scope=PRIVATE):
    from nianqing.history_validation import HistoryValidator
    from nianqing.memory_recall import RecallView

    with repository.store._connect() as conn:
        conn.execute("BEGIN")
        return HistoryValidator(
            RecallView(conn, owner, scope, repository.memory.settings)
        ).validate(identifier)


async def test_valid_recorded_history_with_exact_memory_dependency_remains_usable(repository):
    memory_id = await quoted(repository)
    context = await history(repository)
    assert context.memories == []
    assert SECRET in body(context)
    assert validate(repository, "reply-b") is not None
    (read,) = rows(repository, "dialogue_memory_reads", "reply-b")
    assert read["memory_id"] == memory_id
    assert read["revision_id"] == repository.revisions(memory_id)[0]["id"]
    assert await repository.memory.context_valid(OWNER, PRIVATE, context)


async def test_stale_quote_without_new_memory_is_filtered_without_deleting_original(repository):
    await quoted(repository)
    before = await history(repository)
    original = repository.rows("dialogue")
    assert SECRET in body(before)
    raw_fail(repository)

    after = await history(repository)

    assert after.epoch == before.epoch
    assert after.history == [] and SECRET not in after.memory_prompt
    assert repository.rows("dialogue") == original
    assert not await repository.memory.context_valid(OWNER, PRIVATE, before)
    assert validate(repository, "reply-b") is None


async def test_multiturn_upstream_dependency_is_rechecked_without_replaying_effects(repository):
    memory_id = await quoted(repository)
    await reply(repository, "reply-c", text="第三轮仍沿用这项偏好")
    await reply(repository, "reply-d", text="第四轮回顾同一次交流")
    assert "第四轮" in body(await history(repository))
    for identifier in ("reply-b", "reply-c", "reply-d"):
        assert validate(repository, identifier) is not None
    original = repository.rows("dialogue")
    raw_fail(repository)

    assert (await history(repository)).history == []
    assert repository.rows("dialogue") == original
    assert len(repository.revisions(memory_id)) == 1
    for identifier in ("reply-b", "reply-c", "reply-d"):
        assert validate(repository, identifier) is None


async def test_duplicate_upstream_paths_are_not_treated_as_independent_evidence(repository):
    memory_id = await quoted(repository)
    await reply(repository, "reply-c")
    await reply(repository, "reply-d")
    before = repository.revisions(memory_id)
    # D reads B and C; C already read B, so the closure is a DAG with repeats.
    assert {
        r["history_event_id"] for r in rows(repository, "dialogue_history_reads", "reply-d")
    } >= {
        "reply-b",
        "reply-c",
    }
    for _ in range(3):
        assert validate(repository, "reply-d") is not None
        assert "合成回答-reply-d" in body(await history(repository))
    assert repository.revisions(memory_id) == before


@pytest.mark.parametrize(
    "action", ["new_head", "corrected", "retracted", "missing_revision", "missing_memory"]
)
async def test_changed_exact_version_never_uses_a_newer_head_to_rescue_old_history(
    repository, action
):
    memory_id = await quoted(repository)
    before = await history(repository)
    original = repository.rows("dialogue")
    revision = repository.revisions(memory_id)[0]["id"]
    if action == "new_head":
        repository.source("new-fact-source")
    with repository.store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if action == "new_head":
            before_update(conn, memory_id)
            conn.execute(
                "UPDATE memories SET content=?,evidence=?,tokens=?,source_event='new-fact-source' WHERE id=?",
                ("我喜欢丁香咖啡", "我喜欢丁香咖啡", tokenize("我喜欢丁香咖啡"), memory_id),
            )
            capture(conn, memory_id, writer="memory.commit_turn", source_kind="user_direct")
        elif action in {"corrected", "retracted"}:
            conn.execute("UPDATE memory_revisions SET status=? WHERE id=?", (action, revision))
        elif action == "missing_memory":
            conn.execute("DELETE FROM memories WHERE id=?", (memory_id,))
        else:
            # Keep relational constraints intact while making the recorded ID
            # unknown, exactly as a missing historical dependency would appear.
            conn.execute(
                "UPDATE dialogue_memory_reads SET revision_id='missing-exact-version' WHERE event_id='reply-b'"
            )

    after = await history(repository)
    assert after.epoch == before.epoch
    assert after.history == []
    assert repository.rows("dialogue") == original
    assert not await repository.memory.context_valid(OWNER, PRIVATE, before)


@pytest.mark.parametrize("change", ["actor", "scope", "source_event"])
async def test_dependency_source_identity_is_bound_to_the_actual_recorded_version(
    repository, change
):
    await quoted(repository)
    original = repository.rows("dialogue")
    with repository.store._connect() as conn:
        if change == "actor":
            conn.execute("UPDATE events SET actor=? WHERE id='fact-a'", (OTHER,))
        elif change == "scope":
            conn.execute("UPDATE events SET scope=? WHERE id='fact-a'", (GROUP,))
        else:
            conn.execute(
                "UPDATE dialogue_memory_reads SET source_event='reply-b' WHERE event_id='reply-b'"
            )
    assert (await history(repository)).history == []
    assert repository.rows("dialogue") == original


@pytest.mark.parametrize("receipt_status", ["missing", "legacy_unknown"])
async def test_unknown_legacy_history_is_filtered_without_fabricating_or_deleting_records(
    repository, receipt_status
):
    repository.source("legacy-turn")
    with repository.store._connect() as conn:
        conn.execute(
            "INSERT INTO dialogue VALUES(?,?,?,?,?,?)",
            ("legacy-turn", OWNER, PRIVATE, "原始旧问题", "原始旧回答", "2026-11-01T00:00:00Z"),
        )
        if receipt_status == "legacy_unknown":
            conn.execute(
                "INSERT INTO dialogue_read_receipts VALUES(?,?,?,?,?,?)",
                (
                    "legacy-turn",
                    OWNER,
                    PRIVATE,
                    receipt_status,
                    "2026-11-01T00:00:00Z",
                    '["legacy_no_read_ledger"]',
                ),
            )
    original = {name: repository.rows(name) for name in ("dialogue", "dialogue_read_receipts")}
    assert (await history(repository)).history == []
    assert {name: repository.rows(name) for name in original} == original
    assert repository.rows("dialogue_memory_reads") == []


@pytest.mark.parametrize(
    "flag",
    [
        "auxiliary_inputs_untracked",
        "adapter_unobserved",
        "submission_unobserved",
        "unresolved_version",
        "future_unknown_gap",
    ],
)
async def test_partial_with_an_unverifiable_gap_is_not_silently_promoted(repository, flag):
    await quoted(repository)
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE dialogue_read_receipts SET status='partial',coverage=? WHERE event_id='reply-b'",
            (json.dumps(["long_term_and_history", flag]),),
        )
    original = repository.rows("dialogue")
    assert (await history(repository)).history == []
    assert repository.rows("dialogue") == original


@pytest.mark.parametrize(
    "coverage",
    [
        "{}",
        "null",
        "[]",
        '["auxiliary_inputs_untracked"]',
        '["long_term_and_history", {"auxiliary_v1": null}]',
    ],
)
async def test_recorded_label_without_a_valid_coverage_contract_is_rejected(repository, coverage):
    await quoted(repository)
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE dialogue_read_receipts SET coverage=? WHERE event_id='reply-b'", (coverage,)
        )
    assert validate(repository, "reply-b") is None
    assert (await history(repository)).history == []


async def test_partial_without_an_explanation_is_not_a_complete_receipt(repository):
    await quoted(repository)
    with repository.store._connect() as conn:
        conn.execute("UPDATE dialogue_read_receipts SET status='partial' WHERE event_id='reply-b'")
    assert (await history(repository)).history == []
    assert repository.rows("dialogue")


async def test_budget_expiring_during_final_projection_cannot_return_success(
    repository, monkeypatch
):
    from nianqing import history_validation

    await quoted(repository)
    clock = [0.0]
    original = history_validation.digest

    def slow_final_projection(value):
        result = original(value)
        clock[0] += history_validation.MAX_SECONDS + 1
        return result

    monkeypatch.setattr(history_validation, "monotonic", lambda: clock[0])
    monkeypatch.setattr(history_validation, "digest", slow_final_projection)
    before = repository.rows("dialogue")
    assert validate(repository, "reply-b") is None
    assert repository.rows("dialogue") == before


@pytest.mark.parametrize("cycle", ["self", "two_turns"])
async def test_cycle_in_synthetic_dependency_graph_fails_closed(repository, cycle):
    await quoted(repository)
    await reply(repository, "reply-c")
    target = "reply-b" if cycle == "self" else "reply-c"
    with repository.store._connect() as conn:
        # This intentionally corrupts only synthetic metadata, never creates a
        # purported trusted proof. C already depends on B in the two-turn case.
        conn.execute(
            "INSERT INTO dialogue_history_reads VALUES(?,?,?)", ("reply-b", target, "recorded")
        )
    original = repository.rows("dialogue")
    assert validate(repository, "reply-b") is None
    assert validate(repository, "reply-c") is None
    assert (await history(repository)).history == []
    assert repository.rows("dialogue") == original


async def test_missing_upstream_receipt_invalidates_all_dependent_turns(repository):
    await quoted(repository)
    await reply(repository, "reply-c")
    with repository.store._connect() as conn:
        conn.execute("DELETE FROM dialogue_read_receipts WHERE event_id='reply-b'")
    original = repository.rows("dialogue")
    assert validate(repository, "reply-c") is None
    assert (await history(repository)).history == []
    assert repository.rows("dialogue") == original


@pytest.mark.parametrize("budget,value", [("MAX_NODES", 0), ("MAX_READS", 0), ("MAX_SECONDS", 0)])
async def test_dependency_validation_budget_exhaustion_does_not_deliver_partial_history(
    repository, monkeypatch, budget, value
):
    from nianqing import history_validation

    await quoted(repository)
    original = repository.rows("dialogue")
    monkeypatch.setattr(history_validation, budget, value)
    assert validate(repository, "reply-b") is None
    assert (await history(repository)).history == []
    assert repository.rows("dialogue") == original


async def test_upstream_depth_limit_rejects_long_chain_without_recursion_or_side_effects(
    repository, monkeypatch
):
    from nianqing import history_validation

    await quoted(repository)
    await reply(repository, "reply-c")
    await reply(repository, "reply-d")
    original = repository.rows("dialogue")
    monkeypatch.setattr(history_validation, "MAX_DEPTH", 1)
    assert validate(repository, "reply-d") is None
    assert repository.rows("dialogue") == original


async def test_actor_and_private_group_histories_are_independent(repository):
    await reply(repository, "private", text="本人的私聊回复")
    await reply(repository, "group", text="本人的群聊回复", scope=GROUP)
    await reply(repository, "other", text="其他人的私聊回复", owner=OTHER)
    assert body(await history(repository)) == "继续合成话题-private\n本人的私聊回复"
    assert "群聊回复" in body(await history(repository, scope=GROUP))
    assert "其他人的私聊回复" in body(await history(repository, owner=OTHER))
    assert validate(repository, "private", owner=OTHER) is None
    assert validate(repository, "private", scope=GROUP) is None


@pytest.mark.parametrize("mutation", ["failed_source", "receipt_gap", "new_valid_edge"])
async def test_prepared_history_is_rechecked_after_model_wait_and_before_commit(
    repository, mutation
):
    memory_id = await quoted(repository)
    extra = await repository.put("extra", "我喜欢夜间观星", key="interest")
    # Repository.put(turns=0) prunes dialogue, so generate the tracked turn now.
    await reply(repository, "reply-b2", SECRET, text="你喜欢" + SECRET)
    context = await prepare(repository, "model-wait", "量子纠缠")
    assert SECRET in body(context)
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    if mutation == "failed_source":
        raw_fail(repository)
    elif mutation == "receipt_gap":
        with repository.store._connect() as conn:
            conn.execute(
                "UPDATE dialogue_read_receipts SET status='partial',coverage=? WHERE event_id='reply-b2'",
                ('["long_term_and_history","adapter_unobserved"]',),
            )
    else:
        revision = repository.revisions(extra)[0]
        with repository.store._connect() as conn:
            conn.execute(
                "INSERT INTO dialogue_memory_reads VALUES(?,?,?,?,?,?)",
                (
                    "reply-b2",
                    extra,
                    revision["id"],
                    revision["source_event"],
                    "hard_dependency",
                    "",
                ),
            )
    assert not await repository.memory.context_valid(OWNER, PRIVATE, context)
    assert not await commit(repository, "model-wait", context)
    assert rows(repository, "dialogue_read_receipts", "model-wait") == []
    assert not any(row["event_id"] == "model-wait" for row in repository.rows("dialogue"))
    assert len(repository.revisions(memory_id)) == 1


async def test_capture_aborts_when_history_dependency_is_revoked_after_prepare(repository):
    await quoted(repository)
    context = await prepare(repository, "capture-after-change", "量子纠缠")
    assert SECRET in body(context)
    raw_fail(repository)
    with pytest.raises(MemoryContextChanged):
        await repository.memory.capture_reads(OWNER, PRIVATE, context)
    assert rows(repository, "dialogue_read_receipts", "capture-after-change") == []


async def test_history_reply_and_ledger_still_rollback_together_and_duplicates_are_idempotent(
    repository,
):
    await quoted(repository)
    context = await prepare(repository, "new-reply", "量子纠缠")
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    original = repository.rows("dialogue")

    def fail(_conn):
        raise RuntimeError("synthetic-transaction-failure")

    with pytest.raises(RuntimeError, match="synthetic-transaction-failure"):
        await commit(repository, "new-reply", context, on_commit=fail)
    assert repository.rows("dialogue") == original
    assert rows(repository, "dialogue_read_receipts", "new-reply") == []
    assert await commit(repository, "new-reply", context)
    stored = {
        name: repository.rows(name)
        for name in (
            "dialogue",
            "dialogue_read_receipts",
            "dialogue_memory_reads",
            "dialogue_history_reads",
        )
    }
    assert await commit(repository, "new-reply", context)
    assert {name: repository.rows(name) for name in stored} == stored


async def test_valid_history_survives_restart_and_reading_does_not_change_core_state(repository):
    await quoted(repository)
    protected = (
        "memories",
        "memory_revisions",
        "persona",
        "persona_history",
        "social_events",
        "relationship_consents",
        "goals",
        "goal_history",
        "activities",
        "activity_decisions",
    )
    before = {name: repository.rows(name) for name in protected}
    repository.run = repository.store._initialize({})
    repository.memory = MemoryStore(repository.store)
    for _ in range(3):
        context = await history(repository)
        assert SECRET in body(context)
        assert await repository.memory.context_valid(OWNER, PRIVATE, context)
    assert {name: repository.rows(name) for name in protected} == before


async def test_failed_source_cannot_reenter_through_summary_or_plain_recall(repository):
    memory_id = await repository.put("fact-a", "我喜欢" + SECRET)
    second = await repository.put("second", "我叫河明", key="name", kind="person")
    summary = await repository.memory.summarize(OWNER, PRIVATE, [memory_id, second])
    await reply(repository, "summary-reply", SECRET, text="回顾这项饮品偏好")
    raw_fail(repository)
    original = repository.rows("dialogue")

    context = await repository.memory.prepare(OWNER, PRIVATE, SECRET)

    assert SECRET not in context.memory_prompt and context.history == []
    assert summary not in {m["id"] for m in context.memories}
    assert repository.rows("dialogue") == original
