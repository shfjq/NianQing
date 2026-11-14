"""C3-D read-only progress from accessible synthetic event evidence only."""

from datetime import UTC, datetime

import pytest
from test_claim_evidence import GROUP, OWNER, PRIVATE, Repository, finish, request, row
from test_episode_links import decide, discover
from test_episode_memory import append, head, query, start

from nianqing.memory import MemoryDraft, tokenize
from nianqing.memory_v2 import integrity_check
from nianqing.memory_versions import before_update, capture
from nianqing.social import SocialService


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "event-progress.sqlite3")


async def independent(
    repository,
    episode,
    statement,
    identifier="independent",
    *,
    when=None,
    confirm=True,
):
    """Write one ordinary source, then use the existing C3-C membership API."""
    repository.source(identifier)
    epoch = (await repository.memory.prepare(OWNER, PRIVATE, statement)).epoch
    assert await repository.memory.commit_turn(
        OWNER,
        PRIVATE,
        identifier,
        statement,
        "收到",
        [
            MemoryDraft(
                kind="recent_event",
                key="event-report:" + identifier,
                content=statement,
                evidence=statement,
            )
        ],
        epoch,
        turns=0,
    )
    memory_id = next(
        item["id"] for item in repository.rows("memories") if item["source_event"] == identifier
    )
    if when is not None:
        precision = "day" if len(when) == 10 else "instant"
        value = when + "T00:00:00+00:00" if precision == "day" else when
        with repository.store._connect() as conn:
            conn.execute(
                "UPDATE memory_revisions SET event_time_start=?,event_time_precision=?,"
                "event_time_basis='reported' WHERE id=?",
                (value, precision, head(repository, memory_id)),
            )
    found = await discover(repository, memory_id, "discover-" + identifier)
    candidate = next(item for item in found["items"] if item["episode_id"] == episode)
    if confirm:
        assert (await decide(repository, candidate, identifier="confirm-" + identifier))[
            "status"
        ] == "confirmed"
    return memory_id, candidate


def entry(progress, memory_id, revision_id=None):
    return next(
        item
        for item in progress["entries"]
        if item["id"] == memory_id and (revision_id is None or item["revision_id"] == revision_id)
    )


def metadata_only(progress):
    forbidden = {"content", "evidence", "statement", "tokens", "images", "payload", "summary"}

    def check(value):
        if isinstance(value, dict):
            assert not forbidden.intersection(value)
            for nested in value.values():
                check(nested)
        elif isinstance(value, list):
            for nested in value:
                check(nested)

    check(progress)


async def test_confirmed_source_adds_progress_without_overwriting_legacy_episode(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    memory_id, _ = await independent(
        repository,
        episode["episode_id"],
        "我参加的英语考试已经结束了",
        when="2026-11-05",
    )
    before = repository.revisions(memory_id), repository.revisions(episode["episode_id"])
    report = await query(repository, episode["episode_id"])
    progress = report["progress"]
    assert report["current_state"] == "planned"
    assert progress["current_state"] == "ended"
    assert progress["stage_state"] == report["current_state"] == "planned"
    assert progress["result_status"] == "pending"
    assert progress["coverage"] == "current_accessible_evidence_only"
    assert progress["read_only"] is True
    assert progress["conflicts"] == []
    assert (repository.revisions(memory_id), repository.revisions(episode["episode_id"])) == before
    metadata_only(progress)


async def test_eligible_entry_binds_original_source_instead_of_membership_confirmation(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    memory_id, candidate = await independent(
        repository,
        episode["episode_id"],
        "我参加的英语考试已经结束了",
        when="2026-11-05",
    )
    progress = (await query(repository, episode["episode_id"]))["progress"]
    item = entry(progress, memory_id)
    assert item["revision_id"] == candidate["source_revision_id"] == head(repository, memory_id)
    assert item["source_event"] == "independent"
    assert item["source_kind"] == "user_direct"
    assert item["role"] == "progress" and item["evidence_status"] == "reported"
    assert item["eligible"] is True and item["state"] == "ended"
    assert item["event_time"] == {
        "value": "2026-11-05",
        "precision": "day",
        "basis": "reported",
    }
    assert item["asserted_at"] is None
    for field in ("received_at", "recorded_at"):
        assert datetime.fromisoformat(item[field]) == datetime.fromisoformat(
            repository.revisions(memory_id)[-1][field]
        )
    assert item["corrects_revision_id"] is None and item["duplicate_of"] is None
    assert "claim_role" in item


async def test_possible_membership_cannot_supply_stage_or_result(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    memory_id, _ = await independent(
        repository,
        episode["episode_id"],
        "我参加的英语考试已经结束了",
        when="2026-11-05",
        confirm=False,
    )
    progress = (await query(repository, episode["episode_id"]))["progress"]
    assert progress["current_state"] == "planned"
    item = entry(progress, memory_id)
    assert item["eligible"] is False and item["evidence_status"] == "pending"


async def test_confirmed_background_membership_does_not_assert_progress(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    memory_id, _ = await independent(repository, episode["episode_id"], "我喜欢英语")
    progress = (await query(repository, episode["episode_id"]))["progress"]
    item = entry(progress, memory_id)
    assert item["role"] == "background" and item["eligible"] is False
    assert item["outcome"] is None
    assert progress["current_state"] == "planned" and progress["conflicts"] == []
    assert row(repository, memory_id)["epistemic"] == "reported"


@pytest.mark.parametrize("statement", ["我可能已经考完英语考试", "听说小李的英语考试已经结束了"])
async def test_uncertain_and_third_party_sources_remain_pending(repository, statement):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    memory_id, candidate = await independent(
        repository, episode["episode_id"], statement, confirm=False
    )
    assert (await decide(repository, candidate, identifier="try-confirm"))[
        "status"
    ] == "insufficient"
    progress = (await query(repository, episode["episode_id"]))["progress"]
    item = entry(progress, memory_id)
    assert item["eligible"] is False and item["evidence_status"] == "pending"
    assert item["outcome"] is None
    assert progress["current_state"] == "planned"
    metadata_only(progress)


async def test_ai_source_cannot_acquire_truth_from_event_membership(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    memory_id, _ = await independent(
        repository,
        episode["episode_id"],
        "我参加的英语考试已经结束了",
        confirm=False,
    )
    repository.source("ai-revision")
    with repository.store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        before_update(conn, memory_id)
        conn.execute(
            "UPDATE memories SET epistemic='inferred',source_event='ai-revision' WHERE id=?",
            (memory_id,),
        )
        capture(
            conn,
            memory_id,
            writer="test.ai_progress",
            source_kind="ai_inference",
            write_kind="update",
        )
    candidate = (await discover(repository, memory_id, "discover-ai"))["items"][0]
    assert (await decide(repository, candidate, identifier="confirm-ai"))[
        "status"
    ] == "insufficient"
    progress = (await query(repository, episode["episode_id"]))["progress"]
    assert not any(item["eligible"] for item in progress["entries"] if item["id"] == memory_id)
    assert progress["current_state"] == "planned"


async def test_original_evidence_is_classified_instead_of_more_assertive_memory_content(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    memory_id = await repository.put("background", "我喜欢英语", key="english-interest")
    repository.source("content-projection")
    with repository.store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        before_update(conn, memory_id)
        text = "我参加的英语考试已经结束了"
        conn.execute(
            "UPDATE memories SET content=?,tokens=?,source_event='content-projection' WHERE id=?",
            (text, tokenize(text), memory_id),
        )
        capture(
            conn,
            memory_id,
            writer="test.content_projection",
            source_kind="user_direct",
            write_kind="update",
        )
    candidate = (await discover(repository, memory_id))["items"][0]
    assert (await decide(repository, candidate))["status"] == "confirmed"
    progress = (await query(repository, episode["episode_id"]))["progress"]
    assert entry(progress, memory_id)["eligible"] is False
    assert progress["current_state"] == "planned"


async def test_unknown_mixed_stage_reports_do_not_use_received_order(repository):
    episode = await start(repository, topic="英语考试")
    memory_id, _ = await independent(
        repository, episode["episode_id"], "我参加的英语考试已经结束了"
    )
    report = await query(repository, episode["episode_id"])
    progress = report["progress"]
    assert report["current_state"] == "planned"
    assert progress["current_state"] == "unknown"
    assert progress["state_basis"] == "unordered_reports"
    assert {episode["step_id"], memory_id}.issubset(set(progress["timeline"]["unknown_time"]))
    assert entry(progress, memory_id)["late"] is None


async def test_actual_days_order_late_older_progress_behind_result(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    result, _ = await independent(
        repository,
        episode["episode_id"],
        "我的考试成绩公布了，得了90分",
        "result",
        when="2026-11-10",
    )
    older, _ = await independent(
        repository,
        episode["episode_id"],
        "我正在复习英语考试",
        "late-older",
        when="2026-11-03",
    )
    progress = (await query(repository, episode["episode_id"]))["progress"]
    assert progress["current_state"] == "result_reported"
    assert progress["state_basis"] == "reported_time"
    assert entry(progress, older)["late"] is True
    assert entry(progress, result)["event_time"]["value"] == "2026-11-10"
    assert [group["date"] for group in progress["timeline"]["date_order"]] == [
        "2026-11-01",
        "2026-11-03",
        "2026-11-10",
    ]
    assert progress["timeline"]["received_order"].index(result) < progress["timeline"][
        "received_order"
    ].index(older)
    assert older in progress["timeline"]["late_records"]


async def test_actual_instants_normalize_offsets_and_order_by_time(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01T08:00:00+08:00")
    latest, _ = await independent(
        repository,
        episode["episode_id"],
        "我参加的英语考试已经结束了",
        "ended",
        when="2026-11-01T12:00:00+08:00",
    )
    older, _ = await independent(
        repository,
        episode["episode_id"],
        "我正在复习英语考试",
        "earlier",
        when="2026-11-01T01:00:00+00:00",
    )
    progress = (await query(repository, episode["episode_id"]))["progress"]
    assert progress["current_state"] == "ended"
    assert progress["timeline"]["instant_order"] == [episode["step_id"], older, latest]
    actual = datetime.fromisoformat(entry(progress, latest)["event_time"]["value"])
    assert actual == datetime(2026, 11, 1, 4, tzinfo=UTC)
    assert actual.utcoffset().total_seconds() == 0
    assert entry(progress, older)["late"] is True


async def test_same_day_distinct_stages_are_temporally_ambiguous_without_truth_conflict(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    await independent(
        repository,
        episode["episode_id"],
        "我参加的英语考试已经结束了",
        when="2026-11-01",
    )
    progress = (await query(repository, episode["episode_id"]))["progress"]
    assert progress["current_state"] == "unknown"
    assert progress["state_basis"] == "temporal_ambiguity"
    assert progress["conflicts"] == []


async def test_day_and_instant_precision_do_not_invent_a_total_stage_order(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    await independent(
        repository,
        episode["episode_id"],
        "我参加的英语考试已经结束了",
        when="2026-11-02T04:00:00+00:00",
    )
    progress = (await query(repository, episode["episode_id"]))["progress"]
    assert progress["current_state"] == "unknown"
    assert progress["state_basis"] == "unordered_reports"
    assert progress["conflicts"] == []


async def test_assertion_confirmation_recording_and_legacy_times_are_not_actual_event_time(
    repository,
):
    episode = await start(repository, topic="英语考试")
    memory_id, _ = await independent(
        repository, episode["episode_id"], "我参加的英语考试已经结束了"
    )
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE memory_revisions SET asserted_at=?,recorded_at=?,legacy_occurred_at=? WHERE id=?",
            (
                "2026-11-05T00:00:00+00:00",
                "2026-11-06T00:00:00+00:00",
                "2026-11-07T00:00:00+00:00",
                head(repository, memory_id),
            ),
        )
    progress = (await query(repository, episode["episode_id"]))["progress"]
    item = entry(progress, memory_id)
    assert item["event_time"] == {"value": None, "precision": "unknown", "basis": "unknown"}
    assert item["late"] is None
    assert progress["current_state"] == "unknown"
    assert memory_id in progress["timeline"]["unknown_time"]


async def test_lateness_uses_source_received_time_instead_of_confirmation_order(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    older, older_link = await independent(
        repository,
        episode["episode_id"],
        "我正在复习英语考试",
        "older",
        when="2026-11-03",
        confirm=False,
    )
    latest, latest_link = await independent(
        repository,
        episode["episode_id"],
        "我参加的英语考试已经结束了",
        "latest",
        when="2026-11-05",
        confirm=False,
    )
    with repository.store._connect() as conn:
        for memory_id, received in (
            (episode["step_id"], "2026-11-01T00:00:00+00:00"),
            (older, "2026-11-03T00:00:00+00:00"),
            (latest, "2026-11-05T00:00:00+00:00"),
        ):
            conn.execute(
                "UPDATE memory_revisions SET received_at=? WHERE id=?",
                (received, head(repository, memory_id)),
            )
    await decide(repository, latest_link, identifier="confirm-latest-first")
    await decide(repository, older_link, identifier="confirm-older-last")
    progress = (await query(repository, episode["episode_id"]))["progress"]
    assert progress["current_state"] == "ended"
    assert entry(progress, older)["late"] is False
    assert progress["timeline"]["received_order"] == [episode["step_id"], older, latest]


@pytest.mark.parametrize(
    "first,second,slot,values",
    [
        ("我的考试成绩是90分", "我的考试成绩是85分", "score", {"90", "85"}),
        ("我通过考试", "我没通过考试", "assessment_outcome", {"passed", "failed"}),
    ],
)
async def test_incompatible_atomic_outcomes_conflict_without_a_recency_winner(
    repository, first, second, slot, values
):
    episode = await start(repository, topic="考试", when="2026-11-01")
    one, _ = await independent(
        repository, episode["episode_id"], first, "outcome-one", when="2026-11-05"
    )
    two, _ = await independent(
        repository, episode["episode_id"], second, "outcome-two", when="2026-11-06"
    )
    progress = (await query(repository, episode["episode_id"]))["progress"]
    (conflict,) = progress["conflicts"]
    assert conflict["slot"] == slot and set(conflict["values"]) == values
    assert set(conflict["revision_ids"]) == {head(repository, one), head(repository, two)}
    assert progress["current_state"] == "unknown"
    assert progress["state_basis"] == "result_conflict"
    assert progress["result_status"] == "conflict"
    assert {
        entry(progress, one)["outcome"]["value"],
        entry(progress, two)["outcome"]["value"],
    } == values


@pytest.mark.parametrize(
    "first,second,values,conflicting",
    [
        (
            "我的语文成绩公布了，得了90分",
            "我的数学成绩公布了，得了85分",
            (None, None),
            False,
        ),
        (
            "我的语文和数学成绩公布了，得了90分",
            "我的数学成绩公布了，得了85分",
            (None, None),
            False,
        ),
        ("我的考试成绩是90.0000分", "我的考试成绩是90分", ("90", "90"), False),
        (
            "我的考试成绩是90.0001分",
            "我的考试成绩是90.0002分",
            ("90.0001", "90.0002"),
            True,
        ),
        ("我的考试成绩是90.00001分", "我的考试成绩是90分", (None, "90"), False),
        ("我的考试成绩是90.00000分", "我的考试成绩是90分", (None, "90"), False),
    ],
)
async def test_score_slot_and_decimal_precision_keep_only_narrow_atomic_values(
    repository, first, second, values, conflicting
):
    episode = await start(repository, topic="考试成绩", when="2026-11-01")
    records = []
    for index, statement in enumerate((first, second)):
        memory_id, _ = await independent(
            repository,
            episode["episode_id"],
            statement,
            f"decimal-score-{index}",
            when="2026-11-05",
        )
        records.append(memory_id)
    progress = (await query(repository, episode["episode_id"]))["progress"]
    for memory_id, value in zip(records, values, strict=True):
        item = entry(progress, memory_id)
        if value is None:
            assert item["outcome"] is None and item["eligible"] is False
            assert item["evidence_status"] == "pending"
        else:
            assert item["outcome"] == {"slot": "score", "value": value}
            assert item["eligible"] is True
    if conflicting:
        (conflict,) = progress["conflicts"]
        assert conflict["slot"] == "score" and set(conflict["values"]) == set(values)
        assert set(conflict["revision_ids"]) == {head(repository, item) for item in records}
        assert progress["result_status"] == "conflict"
    else:
        assert progress["conflicts"] == []
        assert progress["result_status"] == ("reported" if any(values) else "pending")


async def test_unbound_correction_does_not_withdraw_another_memory_score(repository):
    episode = await start(repository, topic="考试", when="2026-11-01")
    original, _ = await independent(
        repository,
        episode["episode_id"],
        "我的考试成绩是90分",
        "original",
        when="2026-11-05",
    )
    correction, _ = await independent(
        repository,
        episode["episode_id"],
        "我之前说错了，我的考试成绩是85分",
        "unbound-correction",
        when="2026-11-05",
    )
    progress = (await query(repository, episode["episode_id"]))["progress"]
    item = entry(progress, correction)
    assert item["role"] == "correction" and item["evidence_status"] == "pending"
    assert item["eligible"] is False and item["corrects_revision_id"] is None
    assert entry(progress, original)["eligible"] is True
    assert progress["conflicts"] == []
    assert progress["current_state"] == "result_reported"
    assert repository.revisions(original)[-1]["status"] == "current"


async def test_explicit_c3b_correction_replaces_only_its_exact_previous_revision(repository):
    episode = await start(repository, when="2026-11-01")
    result = await append(
        repository,
        episode["episode_id"],
        "score",
        "我的考试成绩是90分",
        kind="result",
        when="2026-11-05",
    )
    old_revision = result["revision_id"]
    event = request(repository, "correct-score")
    corrected = await repository.memory.correct_episode_step(
        OWNER,
        PRIVATE,
        episode["episode_id"],
        result["step_id"],
        "我之前说错了，我的考试成绩是85分",
        request_event=event,
        run_id=repository.run,
        kind="result",
        when="2026-11-05",
    )
    finish(repository, event)
    assert corrected["status"] == "corrected"
    progress = (await query(repository, episode["episode_id"]))["progress"]
    current = entry(progress, result["step_id"], corrected["revision_id"])
    assert current["corrects_revision_id"] == old_revision
    assert current["eligible"] is True
    assert current["outcome"] == {"slot": "score", "value": "85"}
    assert all(
        not item["eligible"] for item in progress["entries"] if item["revision_id"] == old_revision
    )
    assert progress["conflicts"] == [] and progress["current_state"] == "result_reported"
    assert progress["result_status"] == "reported"
    metadata_only(progress)


async def test_corrected_ordinary_memory_requires_new_membership_and_exact_revision_target(
    repository,
):
    episode = await start(repository, topic="考试", when="2026-11-01")
    memory_id, old_candidate = await independent(
        repository,
        episode["episode_id"],
        "我的考试成绩是90分",
        "original-score",
        when="2026-11-05",
    )
    old_revision = head(repository, memory_id)
    assert await repository.correct(
        "score-correction", memory_id, "我之前说错了，我的考试成绩是85分"
    )
    current_revision = head(repository, memory_id)
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE memory_revisions SET event_time_start=?,event_time_precision='day',"
            "event_time_basis='reported' WHERE id=?",
            ("2026-11-05T00:00:00+00:00", current_revision),
        )
    stale = (await query(repository, episode["episode_id"], "before-reconfirmation"))["progress"]
    assert not any(item["eligible"] for item in stale["entries"] if item["id"] == memory_id)
    candidate = (await discover(repository, memory_id, "discover-corrected"))["items"][0]
    assert candidate["candidate_id"] != old_candidate["candidate_id"]
    assert (await decide(repository, candidate, identifier="confirm-corrected"))[
        "status"
    ] == "confirmed"
    progress = (await query(repository, episode["episode_id"], "corrected-view"))["progress"]
    corrected = entry(progress, memory_id, current_revision)
    assert corrected["corrects_revision_id"] == old_revision
    assert corrected["role"] == "correction" and corrected["eligible"] is True
    assert corrected["outcome"] == {"slot": "score", "value": "85"}
    assert progress["conflicts"] == [] and progress["result_status"] == "reported"
    assert not any(
        item["eligible"] and item["revision_id"] == old_revision for item in progress["entries"]
    )


async def test_new_source_head_cannot_borrow_old_confirmed_membership(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    memory_id, candidate = await independent(
        repository,
        episode["episode_id"],
        "我参加的英语考试已经结束了",
        when="2026-11-05",
    )
    repository.source("changed-head")
    with repository.store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        before_update(conn, memory_id)
        text = "我正在复习英语考试"
        conn.execute(
            "UPDATE memories SET content=?,evidence=?,tokens=?,source_event='changed-head' WHERE id=?",
            (text, text, tokenize(text), memory_id),
        )
        capture(
            conn,
            memory_id,
            writer="test.current_source_head",
            source_kind="user_direct",
            write_kind="update",
        )
    progress = (await query(repository, episode["episode_id"]))["progress"]
    assert head(repository, memory_id) != candidate["source_revision_id"]
    assert not any(item["eligible"] for item in progress["entries"] if item["id"] == memory_id)
    assert progress["current_state"] == "unknown"
    assert progress["state_basis"] == "evidence_gap"
    assert not any(
        item["revision_id"] == head(repository, memory_id) and item["eligible"]
        for item in progress["entries"]
    )


async def test_withdrawn_membership_excludes_source_without_rewriting_it(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    memory_id, candidate = await independent(
        repository,
        episode["episode_id"],
        "我参加的英语考试已经结束了",
        when="2026-11-05",
    )
    original = repository.revisions(memory_id)
    assert (await decide(repository, candidate, "withdraw", "withdraw-membership"))[
        "status"
    ] == "withdrawn"
    progress = (await query(repository, episode["episode_id"]))["progress"]
    assert entry(progress, memory_id)["eligible"] is False
    assert entry(progress, memory_id)["evidence_status"] == "withdrawn"
    assert progress["current_state"] == "unknown"
    assert progress["state_basis"] == "evidence_gap"
    assert repository.revisions(memory_id) == original


@pytest.mark.parametrize("operation", ["delete", "revoke_source"])
async def test_removed_source_is_not_rebuilt_from_candidate_or_revision_history(
    repository, operation
):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    memory_id, candidate = await independent(
        repository,
        episode["episode_id"],
        "我的考试成绩公布了，得了90分",
        when="2026-11-05",
    )
    assert await getattr(repository.memory, operation)(OWNER, PRIVATE, memory_id)
    progress = (await query(repository, episode["episode_id"]))["progress"]
    assert not any(
        item["id"] in {memory_id, candidate["candidate_id"]} for item in progress["entries"]
    )
    assert progress["current_state"] == "planned" and progress["conflicts"] == []
    assert repository.revisions(memory_id) == repository.revisions(candidate["candidate_id"]) == []
    assert not any(item["outcome"] for item in progress["entries"])


async def test_deleted_membership_is_not_rediscovered_or_recreated_by_query(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    memory_id, candidate = await independent(
        repository,
        episode["episode_id"],
        "我参加的英语考试已经结束了",
        when="2026-11-05",
    )
    assert await repository.memory.delete(OWNER, PRIVATE, candidate["candidate_id"])
    before = repository.rows("memories"), repository.rows("memory_associations")
    progress = (await query(repository, episode["episode_id"]))["progress"]
    assert not any(item["id"] == memory_id for item in progress["entries"])
    assert progress["current_state"] == "planned"
    assert (repository.rows("memories"), repository.rows("memory_associations")) == before


async def test_deleted_latest_c3b_result_fence_survives_pending_or_background_sources(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    result = await append(
        repository,
        episode["episode_id"],
        "result",
        "我的考试成绩是90分",
        kind="result",
        when="2026-11-05",
    )
    assert await repository.memory.delete(OWNER, PRIVATE, result["step_id"])
    await independent(repository, episode["episode_id"], "我喜欢英语", "background")
    await independent(
        repository,
        episode["episode_id"],
        "我可能已经考完英语考试",
        "pending",
        confirm=False,
    )
    report = await query(repository, episode["episode_id"])
    assert report["current_state"] == report["progress"]["current_state"] == "unknown"
    removed = entry(report["progress"], result["step_id"])
    assert removed["evidence_status"] == "invalidated"
    assert removed["revision_id"] is None and removed["eligible"] is False
    assert removed["supports_current"] is False
    assert removed["event_time"]["value"] is None
    assert not any(item["outcome"] for item in report["progress"]["entries"])
    metadata_only(report["progress"])


async def test_same_source_event_possible_duplicate_does_not_create_independent_support(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    statement = "我参加的英语考试已经结束了"
    event = repository.source("two-records-one-event")
    epoch = (await repository.memory.prepare(OWNER, PRIVATE, statement)).epoch
    assert await repository.memory.commit_turn(
        OWNER,
        PRIVATE,
        event,
        statement,
        "收到",
        [
            MemoryDraft(
                kind="recent_event",
                key=f"social:duplicate:{i}",
                content=statement,
                evidence=statement,
            )
            for i in range(2)
        ],
        epoch,
        turns=0,
    )
    records = [item for item in repository.rows("memories") if item["source_event"] == event]
    assert len(records) == 2
    candidates = []
    for index, record in enumerate(records):
        candidates.append(
            (await discover(repository, record["id"], f"discover-{index}"))["items"][0]
        )
    assert (await decide(repository, candidates[0], identifier="confirm-first"))[
        "status"
    ] == "confirmed"
    assert (await decide(repository, candidates[1], identifier="confirm-second"))[
        "status"
    ] == "insufficient"
    progress = (await query(repository, episode["episode_id"]))["progress"]
    related = [item for item in progress["entries"] if item["id"] in {r["id"] for r in records}]
    assert sum(item["eligible"] for item in related) == 1
    pending = entry(progress, records[1]["id"])
    assert pending["role"] == "membership" and pending["evidence_status"] == "pending"
    assert pending["eligible"] is False
    assert progress["source_event_count"] == 2  # Start report plus one independent source event.
    assert progress["conflicts"] == []


@pytest.mark.parametrize("owner,scope", [(OWNER, GROUP), ("qq:other", PRIVATE)])
async def test_shared_identity_and_source_do_not_expose_private_progress(repository, owner, scope):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    memory_id, _ = await independent(
        repository,
        episode["episode_id"],
        "我的考试成绩公布了，得了90分",
        when="2026-11-05",
    )
    await repository.memory.share(OWNER, PRIVATE, episode["episode_id"])
    await repository.memory.share(OWNER, PRIVATE, memory_id)
    report = await query(repository, episode["episode_id"], owner=owner, scope=scope)
    assert report == {"status": "unavailable"}


async def test_untrusted_or_completed_query_never_returns_progress(repository):
    episode = await start(repository)
    for identifier in ("missing", "finished"):
        if identifier == "finished":
            finish(repository, request(repository, identifier))
        report = await repository.memory.episode(
            OWNER,
            PRIVATE,
            episode["episode_id"],
            request_event=identifier,
            run_id=repository.run,
        )
        assert report == {"status": "unavailable"}


async def test_restart_preserves_progress_without_schema_migration(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    await independent(
        repository,
        episode["episode_id"],
        "我参加的英语考试已经结束了",
        when="2026-11-05",
    )
    before = (await query(repository, episode["episode_id"], "before-restart"))["progress"]
    reopened = Repository(repository.store.path)
    after = (await query(reopened, episode["episode_id"], "after-restart"))["progress"]
    assert after == before
    with reopened.store._connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 8
        integrity_check(conn)


async def test_progress_queries_do_not_replay_social_growth_or_write_memory(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    memory_id, _ = await independent(
        repository,
        episode["episode_id"],
        "我参加的英语考试已经结束了",
        when="2026-11-05",
    )
    with repository.store._connect() as conn:
        SocialService(repository.store).apply(
            conn,
            "independent",
            OWNER,
            PRIVATE,
            {
                "kind": "friendly",
                "emotion": "warmth",
                "intensity": 0.4,
                "importance": 0.4,
                "confidence": 1.0,
                "evidence": row(repository, memory_id)["evidence"],
            },
            memory_id,
        )
    tables = (
        "memories",
        "memory_revisions",
        "memory_associations",
        "memory_links",
        "persona",
        "persona_history",
        "social_events",
        "goals",
        "goal_history",
        "activities",
        "activity_decisions",
        "qq_operations",
    )
    before = {name: repository.rows(name) for name in tables}
    first = (await query(repository, episode["episode_id"], "read-one"))["progress"]
    second = (await query(repository, episode["episode_id"], "read-two"))["progress"]
    assert first == second and first["read_only"] is True
    assert {name: repository.rows(name) for name in tables} == before


async def test_progress_entries_are_bounded_and_mark_incomplete_coverage(repository):
    episode = await start(repository, when="2026-11-01")
    for index in range(22):
        await append(
            repository,
            episode["episode_id"],
            f"progress-{index}",
            f"我正在复习英语第{index + 1}章",
            when="2026-11-02",
        )
    progress = (await query(repository, episode["episode_id"], limit=5))["progress"]
    assert len(progress["entries"]) <= 5 and progress["truncated"] is True
    assert len(progress["conflicts"]) <= 8
    assert progress["coverage"] == "current_accessible_evidence_only"
    assert progress["read_only"] is True
    assert progress["current_state"] == "in_progress"
    metadata_only(progress)
