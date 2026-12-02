"""Controlled daily historical/pending review over synthetic Schema 9 SQLite.

These assertions cover submitted evidence and durable read proofs, not real
model comprehension, naturalness or QQ delivery. Frozen golden data is unused.
"""

import asyncio
import json
import sqlite3
from datetime import UTC, datetime

import pytest
from test_claim_evidence import GROUP, OWNER, PRIVATE, Repository, candidate, request
from test_dialogue_reads import commit, rows
from test_history_validation import body, raw_fail, validate

from nianqing import queued_reads
from nianqing.config import Settings
from nianqing.memory import MemoryContextChanged

HISTORY_QUERY = "我以前喜欢喝什么饮品，现在的喜好有什么变化？"
CONFLICT_QUERY = "关于我住在北京还是上海，有哪些冲突和待核实的信息？"
OLD = "我喜欢喝桂花红茶"
CURRENT = "我现在喜欢喝茉莉绿茶"


@pytest.fixture
def repository(tmp_path):
    result = Repository(tmp_path / "daily-review.sqlite3")
    result.memory.settings = Settings()
    return result


async def changed(repository):
    identifier = await repository.put("old-drink", OLD)
    assert await repository.put("new-drink", CURRENT) == identifier
    return identifier, repository.revisions(identifier)


async def prepare(
    repository, event_id="review", query=HISTORY_QUERY, *, owner=OWNER, scope=PRIVATE
):
    request(repository, event_id, owner=owner, scope=scope)
    return await repository.memory.prepare(
        owner,
        scope,
        query,
        turns=0,
        request_event=event_id,
        run_id=repository.run,
    )


def reviewed(context):
    return (context.retrieval or {}).get("daily_review", {}).get("items", [])


def bind(repository, context):
    with repository.store._connect() as conn:
        conn.execute("BEGIN")
        return {
            queued_reads.KEY: queued_reads.bind(
                conn, OWNER, PRIVATE, contexts=[context], settings=repository.memory.settings
            )
        }


def queued_valid(repository, payload):
    with repository.store._connect() as conn:
        conn.execute("BEGIN")
        return queued_reads.validate(conn, OWNER, PRIVATE, payload, repository.memory.settings)


async def test_explicit_history_uses_exact_old_version_without_replacing_current(repository):
    identifier, (old, current) = await changed(repository)
    context = await prepare(repository)

    assert context.retrieval["status"] == "legacy"
    assert not context.recall_state.get("fusion")
    assert context.retrieval["daily_review"]["coverage"] == "bounded_same_scene"
    (historical,) = [r for r in reviewed(context) if r["status"] == "historical"]
    assert (historical["memory_id"], historical["revision_id"], historical["source_event"]) == (
        identifier,
        old["id"],
        "old-drink",
    )
    assert historical["text"] == OLD and historical["supports_current"] is False
    assert historical["revision_status"] == "superseded"
    assert historical["source_kind"] == "user_direct"
    assert historical["epistemic"] == "reported"
    assert all(r["content"] != OLD for r in context.memories)
    assert all(r.get("revision_id") != old["id"] for r in context.memories)
    assert current["status"] == "current" and context.recall_state.get("review")
    from nianqing.memory_review import HEADER

    assert HEADER in context.memory_prompt and OLD in context.memory_prompt


async def test_no_trusted_request_preserves_legacy_current_only_behavior(repository):
    await changed(repository)
    context = await repository.memory.prepare(OWNER, PRIVATE, HISTORY_QUERY, turns=0)
    assert reviewed(context) == [] and OLD not in context.memory_prompt
    assert CURRENT in context.memory_prompt
    assert not context.recall_state.get("review")


async def test_another_actors_request_cannot_authorize_review(repository):
    await changed(repository)
    request(repository, "wrong-request", owner="qq:other-reviewer")
    with pytest.raises(MemoryContextChanged):
        await repository.memory.prepare(
            OWNER, PRIVATE, HISTORY_QUERY, request_event="wrong-request", run_id=repository.run
        )


async def test_ordinary_current_question_does_not_automatically_disclose_history(repository):
    await changed(repository)
    context = await prepare(repository, query="我现在喜欢喝什么饮品？")
    assert reviewed(context) == [] and OLD not in context.memory_prompt
    assert CURRENT in context.memory_prompt


async def test_pending_plan_remains_nonfact_and_does_not_change_current_residence(repository):
    current = await repository.put("home", "我住在北京", key="residence")
    claim = await candidate(repository)
    context = await prepare(repository, query=CONFLICT_QUERY)
    (pending,) = [r for r in reviewed(context) if r["memory_id"] == claim]
    assert pending["status"] == "pending" and pending["supports_current"] is False
    assert pending["epistemic"] == "inferred"
    assert pending["source_kind"] in {"unconfirmed", "user_direct"}
    assert any(r["id"] == current and "北京" in r["content"] for r in context.memories)
    assert not any(r["id"] == claim for r in context.memories)
    assert "我可能准备搬到上海" in context.memory_prompt
    assert (
        next(r for r in repository.rows("memories") if r["id"] == current)["content"]
        == "我住在北京"
    )


async def test_corrected_old_record_is_identified_as_error_not_legal_past_fact(repository):
    identifier = await repository.put("wrong-drink", OLD)
    assert await repository.correct("correct-drink", identifier, "我从来不喝桂花红茶，只喝白开水")
    old, _current = repository.revisions(identifier)
    context = await prepare(repository, query="之前关于我的饮品有哪些记错并纠正的记录？")
    (corrected,) = [r for r in reviewed(context) if r["revision_id"] == old["id"]]
    assert corrected["status"] == corrected["revision_status"] == "corrected"
    assert corrected["supports_current"] is False
    assert not any(
        r["status"] == "historical" and r["revision_id"] == old["id"] for r in reviewed(context)
    )


async def test_shared_current_fact_does_not_share_private_historical_versions(repository):
    identifier, _versions = await changed(repository)
    assert await repository.memory.share(OWNER, PRIVATE, identifier) == identifier
    context = await prepare(repository, scope=GROUP)
    assert CURRENT in context.memory_prompt
    assert OLD not in context.memory_prompt and reviewed(context) == []


async def test_another_person_never_receives_original_persons_history(repository):
    await changed(repository)
    context = await prepare(repository, owner="qq:different-person")
    assert reviewed(context) == [] and OLD not in context.memory_prompt
    assert CURRENT not in context.memory_prompt


async def test_unknown_event_times_are_not_invented_from_recorded_time(repository):
    await changed(repository)
    context = await prepare(repository)
    historical = next(r for r in reviewed(context) if r["status"] == "historical")
    assert historical["event_time_start"] is None and historical["event_time_end"] is None
    assert historical["event_time_precision"] == "unknown"
    assert historical["source_event"] == "old-drink"


async def test_review_reads_persist_both_precise_old_and_current_guard_versions(repository):
    identifier, (old, current) = await changed(repository)
    context = await prepare(repository)
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    assert await commit(
        repository, "review", context, reply="以前你说喜欢桂花红茶，现在偏好茉莉绿茶。"
    )
    reads = rows(repository, "dialogue_memory_reads", "review")
    assert any(
        (r["memory_id"], r["revision_id"], r["source_event"], r["role"])
        == (identifier, old["id"], "old-drink", "event_evidence")
        for r in reads
    )
    assert any(r["revision_id"] == current["id"] for r in reads)
    (receipt,) = rows(repository, "dialogue_read_receipts", "review")
    manifest = next(
        v["context_v1"]
        for v in json.loads(receipt["coverage"])
        if isinstance(v, dict) and "context_v1" in v
    )
    assert [identifier, old["id"], "old-drink", "superseded"] in manifest["historical"]
    assert validate(repository, "review") is not None


async def test_historical_reply_survives_restart_but_source_failure_blocks_reread(repository):
    await changed(repository)
    context = await prepare(repository)
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    reply = "你以前说喜欢桂花红茶，后来改为茉莉绿茶。"
    assert await commit(repository, "review", context, reply=reply)
    reopened = Repository(repository.store.path)
    reopened.memory.settings = Settings()
    assert validate(reopened, "review") is not None
    history = await reopened.memory.prepare(OWNER, PRIVATE, "继续聊聊", turns=6)
    assert reply in body(history)
    raw_fail(reopened, "old-drink")
    assert validate(reopened, "review") is None
    assert reply not in body(await reopened.memory.prepare(OWNER, PRIVATE, "继续聊聊", turns=6))
    assert any(r["event_id"] == "review" for r in reopened.rows("dialogue"))


async def test_duplicate_commit_never_duplicates_historical_reads(repository):
    await changed(repository)
    context = await prepare(repository)
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    assert await commit(repository, "review", context)
    original = rows(repository, "dialogue_memory_reads", "review")
    await commit(repository, "review", context, reply="不允许重写已完成回复")
    assert rows(repository, "dialogue_memory_reads", "review") == original


async def test_queue_freezes_history_manifest_and_validates_without_reconstructing_it(repository):
    identifier, (old, _current) = await changed(repository)
    context = await prepare(repository)
    payload = bind(repository, context)
    payload = json.loads(json.dumps(payload))
    assert queued_valid(repository, payload)
    capsule = payload[queued_reads.KEY]
    assert any(r[0] == identifier and r[1] == old["id"] for r in capsule["memories"])
    assert capsule["contexts"][0]["context_v1"]["historical"]
    assert OLD not in json.dumps(capsule, ensure_ascii=False)
    broken = json.loads(json.dumps(payload))
    broken[queued_reads.KEY]["contexts"][0]["context_v1"] = None
    assert not queued_valid(repository, broken)


async def test_queue_after_connection_restart_still_rejects_old_source_revocation(repository):
    await changed(repository)
    context = await prepare(repository)
    payload = json.loads(json.dumps(bind(repository, context)))
    repository.store._finish("review", "generated", "synthetic_fixture")
    reopened = Repository(repository.store.path)
    reopened.memory.settings = Settings()
    assert queued_valid(reopened, payload)
    raw_fail(reopened, "old-drink")
    assert not queued_valid(reopened, payload)


async def test_queue_does_not_resign_old_manifest_after_head_changes(repository):
    await changed(repository)
    context = await prepare(repository)
    payload = bind(repository, context)
    assert queued_valid(repository, payload)
    identifier = next(r["id"] for r in repository.rows("memories") if r["key"] == "preference:饮品")
    assert await repository.put("later-drink", "我现在喜欢喝白开水") == identifier
    assert len(repository.revisions(identifier)) == 3
    assert not queued_valid(repository, payload)
    assert not await repository.memory.context_valid(OWNER, PRIVATE, context)


async def test_source_mutation_without_epoch_invalidates_context_and_cannot_bind_queue(repository):
    await changed(repository)
    context = await prepare(repository)
    original_epoch = context.epoch
    raw_fail(repository, "old-drink")
    assert (
        await repository.memory.prepare(OWNER, PRIVATE, "当前饮品", turns=0)
    ).epoch == original_epoch
    assert not await repository.memory.context_valid(OWNER, PRIVATE, context)
    with pytest.raises((ValueError, MemoryContextChanged)):
        bind(repository, context)
    with pytest.raises(MemoryContextChanged):
        await repository.memory.capture_reads(OWNER, PRIVATE, context)


async def test_privacy_delete_removes_historical_disclosure_and_derived_reply(repository):
    identifier, (old, _current) = await changed(repository)
    context = await prepare(repository)
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    reply = "你以前喜欢桂花红茶，现在改喝茉莉绿茶。"
    assert await commit(repository, "review", context, reply=reply)
    assert await repository.memory.delete(OWNER, PRIVATE, identifier)
    assert repository.revisions(identifier) == []
    (erased,) = rows(repository, "dialogue_read_receipts", "review")
    assert erased["status"] == "partial"
    assert json.loads(erased["coverage"]) == ["long_term_and_history", "privacy_erased"]
    assert identifier not in erased["coverage"] and OLD not in erased["coverage"]
    assert rows(repository, "dialogue_memory_reads", "review") == []
    assert not any(r["event_id"] == "review" for r in repository.rows("dialogue"))
    assert not any(r["memory_id"] == identifier for r in repository.rows("memory_fts"))
    assert not any(r["id"] == old["id"] for r in repository.rows("memory_revisions"))
    after = await prepare(repository, event_id="after-delete")
    assert OLD not in after.memory_prompt and CURRENT not in after.memory_prompt


async def test_review_transaction_failure_leaves_no_reply_or_partial_read_ledger(repository):
    await changed(repository)
    context = await prepare(repository)
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    with repository.store._connect() as conn:
        conn.execute(
            "CREATE TRIGGER deny_daily_review BEFORE INSERT ON dialogue_memory_reads "
            "BEGIN SELECT RAISE(ABORT,'daily review receipt failure'); END"
        )
    with pytest.raises(sqlite3.IntegrityError, match="daily review receipt failure"):
        await commit(repository, "review", context)
    for table in (
        "dialogue",
        "dialogue_read_receipts",
        "dialogue_memory_reads",
        "dialogue_history_reads",
        "memory_turn_receipts",
    ):
        assert not any(r["event_id"] == "review" for r in repository.rows(table))
    assert len(repository.revisions(next(r["id"] for r in repository.rows("memories")))) == 2


async def test_repeated_review_is_read_only_and_keeps_all_feature_flags_off(repository):
    await changed(repository)
    request(repository, "review")
    tables = (
        "memories",
        "memory_revisions",
        "memory_associations",
        "memory_links",
        "social_events",
        "goals",
        "dialogue",
        "dialogue_read_receipts",
    )
    original = {name: repository.rows(name) for name in tables}
    contexts = [
        await repository.memory.prepare(
            OWNER, PRIVATE, HISTORY_QUERY, turns=0, request_event="review", run_id=repository.run
        )
        for _ in range(2)
    ]
    assert reviewed(contexts[0]) == reviewed(contexts[1])
    assert reviewed(contexts[0])
    assert {name: repository.rows(name) for name in tables} == original
    assert not repository.memory.settings.memory_fusion_enabled
    assert all(not c.recall_state.get("fusion") for c in contexts)
    with repository.store._connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9


async def test_similar_question_about_two_slots_does_not_guess_which_history_to_select(repository):
    await changed(repository)
    await repository.put("old-color", "我喜欢蓝色", key="preference:颜色")
    await repository.put("new-color", "我现在喜欢绿色", key="preference:颜色")
    context = await prepare(repository, query="我以前喜欢什么饮品和颜色，现在有哪些变化？")
    assert reviewed(context) == []
    assert OLD not in context.memory_prompt and "我喜欢蓝色" not in context.memory_prompt


async def test_third_party_guess_about_another_person_is_not_selected_as_self_history(repository):
    await repository.put("home", "我住在北京", key="residence")
    claim = await candidate(repository, "我猜小李现在住在上海")
    context = await prepare(repository, query=CONFLICT_QUERY)
    assert all(r["memory_id"] != claim for r in reviewed(context))
    assert "小李" not in context.memory_prompt
    assert {r["id"] for r in repository.rows("persons")} == {OWNER}


async def test_failed_supplement_keeps_safe_current_fact_without_partial_history(
    repository, monkeypatch
):
    from nianqing import memory_review

    await changed(repository)

    def unavailable(*_args, **_kwargs):
        raise sqlite3.OperationalError("synthetic unavailable historical supplement")

    monkeypatch.setattr(memory_review, "assemble", unavailable)
    context = await prepare(repository)
    assert reviewed(context) == [] and OLD not in context.memory_prompt
    assert CURRENT in context.memory_prompt
    assert await repository.memory.context_valid(OWNER, PRIVATE, context)


async def test_actual_dependency_budget_exhaustion_returns_safe_legacy_without_partial_notes(
    repository, monkeypatch
):
    from nianqing import memory_candidates

    await changed(repository)
    monkeypatch.setattr(memory_candidates, "MAX_AUTH", 0)
    context = await prepare(repository)
    assert reviewed(context) == [] and OLD not in context.memory_prompt
    assert CURRENT in context.memory_prompt
    assert not context.recall_state.get("review")
    assert await repository.memory.context_valid(OWNER, PRIVATE, context)


async def test_queued_review_cannot_resign_old_context_after_retrieval_policy_change(repository):
    await changed(repository)
    context = await prepare(repository)
    payload = bind(repository, context)
    original = json.dumps(payload, sort_keys=True)
    assert queued_valid(repository, payload)
    repository.memory.settings.memory_fusion_max_chars += 1
    # Retrieval-size policy is not a new execution permission. The durable
    # queue keeps its original exact evidence; stale RAM must not issue a new
    # receipt or silently update the already frozen envelope.
    with pytest.raises(ValueError, match="epoch or policy"):
        bind(repository, context)
    assert not await repository.memory.context_valid(OWNER, PRIVATE, context)
    assert json.dumps(payload, sort_keys=True) == original


async def test_revocation_after_supplement_assembly_is_not_swallowed_as_fallback(
    repository, monkeypatch
):
    from nianqing import memory_review

    await changed(repository)
    original = memory_review.assemble

    def revoke(*args, **kwargs):
        result = original(*args, **kwargs)
        raw_fail(repository, "old-drink")
        return result

    monkeypatch.setattr(memory_review, "assemble", revoke)
    with pytest.raises(MemoryContextChanged):
        await prepare(repository)
    assert rows(repository, "dialogue_read_receipts", "review") == []


async def test_supplement_cancellation_never_creates_a_reply_or_a_read_receipt(
    repository, monkeypatch
):
    from nianqing import memory_review

    await changed(repository)
    original_to_thread = asyncio.to_thread
    entered = asyncio.Event()

    async def wait_for_supplement(function, *args, **kwargs):
        if function is memory_review.assemble:
            entered.set()
            await asyncio.Event().wait()
        return await original_to_thread(function, *args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", wait_for_supplement)
    task = asyncio.create_task(prepare(repository))
    await asyncio.wait_for(entered.wait(), timeout=5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert rows(repository, "dialogue_read_receipts", "review") == []
    assert not any(r["event_id"] == "review" for r in repository.rows("dialogue"))


async def test_historical_output_is_bounded_and_truncation_does_not_cut_quotes(
    repository, monkeypatch
):
    from nianqing import memory_review

    identifier, _versions = await changed(repository)
    assert await repository.put("newest-drink", "我现在喜欢喝白开水") == identifier
    versions = repository.revisions(identifier)
    assert len(versions) == 3
    monkeypatch.setattr(memory_review, "MAX_NOTES", 1)
    context = await prepare(repository)
    items = reviewed(context)
    assert len(items) == 1 and context.retrieval["daily_review"]["truncated"] is True
    assert items[0]["text"] in {r["content"] for r in versions}
    assert len(context.memory_prompt) <= 4000
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    actual_old = {r[1] for r in context.read_receipt.memories if r[3] == "event_evidence"}
    assert actual_old == {items[0]["revision_id"]}


async def test_queue_literal_scope_mismatch_cannot_reuse_private_review(repository):
    await changed(repository)
    context = await prepare(repository)
    with repository.store._connect() as conn:
        conn.execute("BEGIN")
        with pytest.raises(ValueError):
            queued_reads.bind(
                conn, OWNER, GROUP, contexts=[context], settings=repository.memory.settings
            )


async def test_old_history_source_failure_does_not_erase_unrelated_persons_data(repository):
    await changed(repository)
    other = "qq:unrelated-reviewer"
    unrelated = await repository.put(
        "other-drink", "我喜欢喝百香果茶", owner=other, scope="private:other-reviewer"
    )
    context = await prepare(repository)
    payload = bind(repository, context)
    raw_fail(repository, "old-drink")
    assert not queued_valid(repository, payload)
    assert any(r["id"] == unrelated for r in repository.rows("memories"))
    other_context = await repository.memory.prepare(
        other, "private:other-reviewer", "百香果茶", turns=0
    )
    assert "我喜欢喝百香果茶" in other_context.memory_prompt


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (None, None, "active"),
        (None, "2026-01-01T00:00:00+00:00", "expired"),
        ("2027-01-01T00:00:00+00:00", None, "not_yet_valid"),
        ("2026-01-01", None, "invalid"),
        (None, "broken-date", "invalid"),
        ("2025-01-01T00:00:00+00:00", "2026-12-02T00:00:00+00:00", "expired"),
    ],
)
def test_temporal_state_respects_known_half_open_validity_not_processing_time(start, end, expected):
    from nianqing.memory_recall import temporal_state

    revision = {
        "valid_from": start,
        "valid_to": end,
        "event_time_start": None,
        "event_time_end": None,
        "recorded_at": "1990-01-01T00:00:00+00:00",
    }
    assert temporal_state(revision, now=datetime(2026, 12, 2, tzinfo=UTC)) == expected


@pytest.mark.parametrize(
    ("field", "value"),
    [("valid_to", "2000-01-01T00:00:00+00:00"), ("valid_from", "2100-01-01T00:00:00+00:00")],
)
async def test_current_row_outside_known_validity_is_not_injected_as_current_fact(
    repository, field, value
):
    identifier = await repository.put("validity", "我喜欢喝乌龙茶")
    with repository.store._connect() as conn:
        conn.execute(
            f"UPDATE memory_revisions SET {field}=? WHERE memory_id=?", (value, identifier)
        )
    context = await repository.memory.prepare(OWNER, PRIVATE, "乌龙茶 饮品", turns=0)
    assert "我喜欢喝乌龙茶" not in context.memory_prompt
    assert all(r["id"] != identifier for r in context.memories)


@pytest.mark.parametrize(
    "query",
    [
        "帮我看看，她问：“我以前喜欢喝什么，前后有什么变化？”",
        "我想知道小明问“我以前的饮品有什么变化”时该怎么回答？",
        "不要查我的历史。我以前的饮品偏好发生了什么变化只是一个例子。",
        "我想举例说明我的饮品偏好以前是怎样的？",
        "她问我以前喜欢喝什么饮品，现在的喜好有什么变化？",
    ],
)
async def test_quoted_example_or_declined_history_is_not_a_self_review_request(repository, query):
    from nianqing.memory_review import route

    await changed(repository)
    assert route(query) is None
    context = await prepare(repository, query=query)
    assert not context.recall_state.get("review")
    assert OLD not in context.memory_prompt


@pytest.mark.parametrize("kind", ["current_fact", "pending"])
async def test_known_validity_expiry_after_commit_blocks_delivery_history_and_queue(
    repository, monkeypatch, kind
):
    from datetime import timedelta

    from nianqing import memory_recall

    clock = [datetime(2030, 1, 1, tzinfo=UTC)]
    cutoff = clock[0] + timedelta(seconds=1)

    class SyntheticTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock[0] if tz is not None else clock[0].replace(tzinfo=None)

    if kind == "current_fact":
        identifier = await repository.put("timed-fact", CURRENT)
        query = HISTORY_QUERY
    else:
        identifier = await candidate(repository, identifier="timed-claim")
        query = CONFLICT_QUERY
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE memory_revisions SET valid_to=? WHERE memory_id=?",
            (cutoff.isoformat(), identifier),
        )
    monkeypatch.setattr(memory_recall, "datetime", SyntheticTime)
    context = await prepare(repository, query=query)
    assert identifier in context.memory_prompt
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    payload = bind(repository, context)
    prompt, reply_text = "合成有效期检查", "这里只描述已授权的记录，不确认推测。"
    assert await commit(repository, "review", context, prompt=prompt, reply=reply_text)
    assert await repository.memory.delivery_valid(
        OWNER, PRIVATE, "review", prompt, reply_text, context.delivery_receipt
    )
    assert queued_valid(repository, payload)
    clock[0] = cutoff
    assert not await repository.memory.delivery_valid(
        OWNER, PRIVATE, "review", prompt, reply_text, context.delivery_receipt
    )
    assert not queued_valid(repository, payload)
    assert validate(repository, "review") is None
    assert rows(repository, "dialogue", "review")  # Filtering does not delete legal history.
