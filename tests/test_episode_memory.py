"""C3-B explicit continuous-event memory over isolated synthetic SQLite."""

import asyncio
from datetime import UTC, datetime

import pytest
from test_claim_evidence import GROUP, OWNER, PRIVATE, Repository, finish, request

from nianqing.config import Settings
from nianqing.goals import GoalDraft, GoalService
from nianqing.memory_v2 import integrity_check
from nianqing.persona import PersonaService
from nianqing.social import SocialService


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "episode-memory.sqlite3")


async def start(
    repository,
    identifier="begin",
    statement="我准备参加考试",
    *,
    topic="考试",
    owner=OWNER,
    scope=PRIVATE,
    when=None,
    complete=True,
):
    event = request(repository, identifier, owner=owner, scope=scope)
    result = await repository.memory.start_episode(
        owner,
        scope,
        topic,
        statement,
        request_event=event,
        run_id=repository.run,
        when=when,
    )
    if complete:
        finish(repository, event)
    return result


async def append(
    repository,
    episode,
    identifier="progress",
    statement="我正在复习数学",
    *,
    kind="progress",
    owner=OWNER,
    scope=PRIVATE,
    when=None,
    complete=True,
):
    event = request(repository, identifier, owner=owner, scope=scope)
    result = await repository.memory.append_episode(
        owner,
        scope,
        episode,
        statement,
        request_event=event,
        run_id=repository.run,
        kind=kind,
        when=when,
    )
    if complete:
        finish(repository, event)
    return result


async def query(repository, episode, identifier="inspect", *, owner=OWNER, scope=PRIVATE, **kwargs):
    event = request(repository, identifier, owner=owner, scope=scope)
    result = await repository.memory.episode(
        owner, scope, episode, request_event=event, run_id=repository.run, **kwargs
    )
    finish(repository, event)
    return result


def row(repository, identifier):
    return next(item for item in repository.rows("memories") if item["id"] == identifier)


def head(repository, identifier):
    return repository.revisions(identifier)[-1]["id"]


async def complete_exam(repository):
    initial = await start(repository, when="2026-11-01")
    ended = await append(
        repository,
        initial["episode_id"],
        "exam-ended",
        "我参加的考试已经结束了",
        when="2026-11-05",
    )
    result = await append(
        repository,
        initial["episode_id"],
        "exam-result",
        "我的考试成绩公布了，得了90分",
        kind="result",
        when="2026-11-10",
    )
    return initial, ended, result


async def test_same_explicit_event_id_links_start_end_and_result(repository):
    initial, ended, result = await complete_exam(repository)
    episode = initial["episode_id"]
    report = await query(repository, episode)
    assert report["status"] == "available"
    assert report["episode_id"] == episode and report["topic"] == "考试"
    assert report["participants"] == [OWNER]
    assert report["current_state"] == "result_reported"
    assert [s["sequence"] for s in report["confirmed"]] == [1, 2, 3]
    assert [s["step_id"] for s in report["confirmed"]] == [
        initial["step_id"],
        ended["step_id"],
        result["step_id"],
    ]
    assert [s["state"] for s in report["confirmed"]] == ["planned", "ended", "result_reported"]
    assert report["uncertain"] == []
    assert len(repository.revisions(episode)) == 1  # Identity does not overwrite history.
    assert "90分" not in row(repository, episode)["content"]
    with repository.store._connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
        integrity_check(conn)


async def test_same_topic_does_not_merge_different_events(repository):
    first = await start(repository, "exam-a")
    second = await start(repository, "exam-b")
    assert first["episode_id"] != second["episode_id"]
    progress = await append(repository, second["episode_id"], "second-progress")
    assert progress["episode_id"] == second["episode_id"]
    assert len((await query(repository, first["episode_id"], "first-view"))["confirmed"]) == 1
    assert len((await query(repository, second["episode_id"], "second-view"))["confirmed"]) == 2


async def test_different_people_get_independent_identity_and_cannot_append(repository):
    first = await start(repository)
    another = await start(repository, "another-start", owner="qq:another")
    assert first["episode_id"] != another["episode_id"]
    denied = await append(repository, first["episode_id"], "wrong-person", owner="qq:another")
    assert denied["status"] == "denied"
    report = await query(repository, another["episode_id"], "another-view", owner="qq:another")
    assert report["participants"] == ["qq:another"]
    assert "qq:another" not in (await query(repository, first["episode_id"]))["participants"]


async def test_recorded_order_is_distinct_from_known_dates_and_unknown_time(repository):
    initial = await start(repository, when="2026-11-05")
    earlier = await append(
        repository, initial["episode_id"], "late-report", "我复习了数学", when="2026-11-01"
    )
    unknown = await append(repository, initial["episode_id"], "unknown-time", "我正在复习英语")
    report = await query(repository, initial["episode_id"])
    assert report["reported_order"] == [initial["step_id"], earlier["step_id"], unknown["step_id"]]
    assert [group["date"] for group in report["date_order"]] == ["2026-11-01", "2026-11-05"]
    assert report["unknown_time"] == [unknown["step_id"]]
    item = next(s for s in report["confirmed"] if s["step_id"] == unknown["step_id"])
    assert item["when"] is None and item["precision"] == "unknown"
    assert repository.revisions(unknown["step_id"])[-1]["event_time_start"] is None
    assert "causal" not in report and "caused_by" not in str(report)


async def test_explicit_instant_converts_to_utc_without_guessing_unknown_dates(repository):
    initial = await start(repository, when="2026-11-01T10:00:00+08:00")
    report = await query(repository, initial["episode_id"])
    step = report["confirmed"][0]
    actual = datetime.fromisoformat(step["when"])
    assert actual == datetime(2026, 11, 1, 2, tzinfo=UTC)
    assert step["precision"] == "instant"
    assert report["instant_order"] == [initial["step_id"]]


@pytest.mark.parametrize("when", ["11月1日", "2026-11-01T10:00:00"])
async def test_incomplete_or_naive_time_is_not_silently_guessed(repository, when):
    before = repository.rows("memories")
    try:
        result = await start(repository, when=when)
    except (ValueError, TypeError):
        result = {"status": "denied"}
    assert result["status"] == "denied"
    assert repository.rows("memories") == before


async def test_same_known_day_does_not_invent_order_inside_the_day(repository):
    initial = await start(repository, when="2026-11-01")
    second = await append(repository, initial["episode_id"], when="2026-11-01")
    report = await query(repository, initial["episode_id"])
    assert len(report["date_order"]) == 1
    assert set(report["date_order"][0]["step_ids"]) == {initial["step_id"], second["step_id"]}
    assert all(s["precision"] == "day" for s in report["confirmed"])


@pytest.mark.parametrize(
    ("statement", "kind"),
    [
        ("我可能已经结束考试", "result"),
        ("听说小李的考试成绩公布了", "result"),
        ("我希望我的考试成绩公布了", "result"),
        ("我如果通过考试就去旅行", "result"),
        ("我听到小李准备参加考试", "progress"),
        ("我的考试成绩公布前要复习", "result"),
    ],
)
async def test_uncertain_or_third_party_progress_never_overrides_reported_state(
    repository, statement, kind
):
    initial = await start(repository)
    pending = await append(repository, initial["episode_id"], statement=statement, kind=kind)
    assert pending["status"] == "pending"
    report = await query(repository, initial["episode_id"])
    assert report["current_state"] == "planned"
    assert [s["step_id"] for s in report["uncertain"]] == [pending["step_id"]]
    assert row(repository, pending["step_id"])["epistemic"] == "inferred"
    assert report["participants"] == [OWNER]  # Never derive an account from 小李.


async def test_plan_reports_intention_without_asserting_event_has_happened(repository):
    initial = await start(repository)
    report = await query(repository, initial["episode_id"])
    assert report["current_state"] == "planned"
    assert report["confirmed"][0]["state"] == "planned"
    assert report["confirmed"][0]["when"] is None
    assert repository.revisions(initial["step_id"])[-1]["epistemic"] == "reported"


async def test_ordinary_progress_keeps_earlier_versions_legitimate(repository):
    initial = await start(repository)
    original = repository.revisions(initial["step_id"])
    progress = await append(repository, initial["episode_id"])
    assert progress["step_id"] != initial["step_id"]
    assert repository.revisions(initial["step_id"]) == original
    assert original[-1]["status"] == "current"
    assert repository.revisions(progress["step_id"])[-1]["change_kind"] != "fact_correction"


async def test_explicit_correction_keeps_step_id_and_records_corrected_history(repository):
    initial, _, result = await complete_exam(repository)
    event = request(repository, "correct-score")
    changed = await repository.memory.correct_episode_step(
        OWNER,
        PRIVATE,
        initial["episode_id"],
        result["step_id"],
        "我之前记错了，我的考试成绩是85分",
        request_event=event,
        run_id=repository.run,
        kind="result",
        when="2026-11-10",
    )
    finish(repository, event)
    assert changed["status"] == "corrected" and changed["step_id"] == result["step_id"]
    old, current = repository.revisions(result["step_id"])
    assert old["status"] == "corrected" and current["status"] == "current"
    assert current["previous_revision_id"] == old["id"]
    report = await query(repository, initial["episode_id"])
    assert len(report["confirmed"]) == 3 and report["current_state"] == "result_reported"
    assert "85分" in report["confirmed"][-1]["statement"]
    assert "90分" not in str(report)


async def test_same_request_cannot_create_duplicate_identity_or_progress(repository):
    event = request(repository, "same-start")
    one = await repository.memory.start_episode(
        OWNER, PRIVATE, "考试", "我准备参加考试", request_event=event, run_id=repository.run
    )
    before = repository.rows("memories")
    two = await repository.memory.start_episode(
        OWNER, PRIVATE, "考试", "我准备参加考试", request_event=event, run_id=repository.run
    )
    assert two["status"] == "already_recorded"
    assert two["episode_id"] == one["episode_id"]
    assert repository.rows("memories") == before
    finish(repository, event)
    event = request(repository, "same-progress")
    calls = await asyncio.gather(
        *(
            repository.memory.append_episode(
                OWNER,
                PRIVATE,
                one["episode_id"],
                "我正在复习数学",
                request_event=event,
                run_id=repository.run,
            )
            for _ in range(3)
        )
    )
    assert sum(item["status"] == "recorded" for item in calls) == 1
    assert len({item["step_id"] for item in calls}) == 1
    finish(repository, event)
    assert len((await query(repository, one["episode_id"]))["confirmed"]) == 2


@pytest.mark.parametrize("owner,scope", [(OWNER, GROUP), ("qq:another", PRIVATE)])
async def test_episode_query_and_progress_cannot_cross_person_or_private_scene(
    repository, owner, scope
):
    initial = await start(repository, statement="我准备参加私密EMBER考试")
    report = await query(repository, initial["episode_id"], owner=owner, scope=scope)
    assert report["status"] == "unavailable" and "EMBER" not in str(report)
    result = await append(repository, initial["episode_id"], owner=owner, scope=scope)
    assert result["status"] == "denied"


async def test_sharing_identity_does_not_grant_private_stage_history(repository):
    initial = await start(repository, statement="我准备参加私密EMBER考试")
    await repository.memory.share(OWNER, PRIVATE, initial["episode_id"])
    report = await query(repository, initial["episode_id"], scope=GROUP)
    assert report["status"] == "unavailable" and "EMBER" not in str(report)
    await repository.memory.share(OWNER, PRIVATE, initial["episode_id"], revoke=True)
    assert (await query(repository, initial["episode_id"], "revoked-group", scope=GROUP))[
        "status"
    ] == "unavailable"


async def test_deleting_identity_removes_all_stages_versions_and_index_content(repository):
    initial, _, _ = await complete_exam(repository)
    assert await repository.memory.delete(OWNER, PRIVATE, initial["episode_id"])
    assert (await query(repository, initial["episode_id"]))["status"] == "unavailable"
    assert repository.rows("memories") == repository.rows("memory_revisions") == []
    assert repository.rows("memory_associations") == repository.rows("memory_fts") == []
    assert "90分" not in str(repository.rows("audit"))


@pytest.mark.parametrize("operation", ["delete", "revoke_source"])
async def test_removed_latest_stage_cannot_supply_state_or_reappear_from_history(
    repository, operation
):
    initial, _, result = await complete_exam(repository)
    assert await getattr(repository.memory, operation)(OWNER, PRIVATE, result["step_id"])
    report = await query(repository, initial["episode_id"])
    assert report["status"] == "available" and report["current_state"] == "unknown"
    assert "90分" not in str(report)
    assert any(item["step_id"] == result["step_id"] for item in report["invalidated"])
    assert repository.revisions(result["step_id"]) == []
    assert not any("90分" in item["tokens"] for item in repository.rows("memory_fts"))


async def test_invalidated_exact_stage_revision_is_not_used_for_current_state(repository):
    initial = await start(repository)
    end = await append(repository, initial["episode_id"], statement="我的考试已经结束")
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE memory_associations SET status='withdrawn' WHERE evidence_revision=?",
            (head(repository, end["step_id"]),),
        )
    report = await query(repository, initial["episode_id"])
    assert report["current_state"] == "unknown"
    assert end["step_id"] not in {item["step_id"] for item in report["confirmed"]}


async def test_untrusted_or_completed_request_cannot_query_or_write_episode(repository):
    initial = await start(repository)
    result = await repository.memory.episode(
        OWNER, PRIVATE, initial["episode_id"], request_event="not-real", run_id=repository.run
    )
    assert result["status"] == "unavailable"
    event = request(repository, "completed")
    finish(repository, event)
    result = await repository.memory.append_episode(
        OWNER,
        PRIVATE,
        initial["episode_id"],
        "我已经结束考试",
        request_event=event,
        run_id=repository.run,
    )
    assert result["status"] == "denied"


async def test_episode_query_and_progress_do_not_replay_persona_social_or_goals(repository):
    initial = await start(repository)
    persona = PersonaService(repository.store)
    await persona.ensure(Settings())
    assert await persona.change(
        "short_term", "focus", ["考试资料"], [initial["step_id"]], owner=OWNER, scope=PRIVATE
    )
    goals = GoalService(repository.store)
    await goals.create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="short_term",
            title="学习",
            reason="本人计划",
            criteria="复习完成",
            evidence_ids=[initial["step_id"]],
        ),
        repository.source("goal"),
    )
    with repository.store._connect() as conn:
        SocialService(repository.store).apply(
            conn,
            "begin",
            OWNER,
            PRIVATE,
            {
                "kind": "friendly",
                "emotion": "warmth",
                "intensity": 0.3,
                "importance": 0.3,
                "confidence": 1.0,
                "evidence": "我准备参加考试",
            },
            initial["step_id"],
        )
    tables = (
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
    await append(repository, initial["episode_id"])
    await query(repository, initial["episode_id"], "inspect-a")
    await query(repository, initial["episode_id"], "inspect-b")
    assert {name: repository.rows(name) for name in tables} == before


async def test_restart_keeps_event_identity_progress_and_uncertainty(repository):
    initial = await start(repository)
    await append(repository, initial["episode_id"], "uncertain", "我可能已经考完了")
    before = await query(repository, initial["episode_id"], "before-restart")
    restarted = Repository(repository.store.path)
    after = await query(restarted, initial["episode_id"], "after-restart")
    assert after == before


async def test_stage_evidence_query_still_uses_c3a_exact_current_version(repository):
    initial = await start(repository)
    event = request(repository, "evidence")
    report = await repository.memory.evidence(
        OWNER, PRIVATE, initial["step_id"], request_event=event, run_id=repository.run
    )
    assert report["status"] == "available"
    assert report["current_revision_id"] == initial["revision_id"]
    assert any(
        item["revision_id"] == initial["revision_id"] and item["supports_current"]
        for item in report["sources"]
    )
    assert "我准备" not in str(report)


async def test_limited_query_marks_truncation_without_claiming_complete_history(repository):
    initial, _, _ = await complete_exam(repository)
    report = await query(repository, initial["episode_id"], limit=1)
    assert report["truncated"] is True
    assert len(report["confirmed"]) <= 1
    assert report["current_state"] == "result_reported"


@pytest.mark.parametrize(
    "statement,kind", [("我的考试成绩还没公布", "result"), ("我不准备参加考试", "progress")]
)
async def test_negated_result_or_intention_is_not_promoted_to_reported_progress(
    repository, statement, kind
):
    initial = await start(repository)
    result = await append(repository, initial["episode_id"], statement=statement, kind=kind)
    assert result["status"] == "pending"
    assert row(repository, result["step_id"])["epistemic"] == "inferred"
    report = await query(repository, initial["episode_id"])
    assert report["current_state"] == "planned"
    assert result["step_id"] not in {step["step_id"] for step in report["confirmed"]}
    assert [step["step_id"] for step in report["uncertain"]] == [result["step_id"]]


async def test_pending_report_cannot_clear_deleted_latest_result_fence(repository):
    initial, _, result = await complete_exam(repository)
    assert await repository.memory.delete(OWNER, PRIVATE, result["step_id"])
    pending = await append(
        repository,
        initial["episode_id"],
        "after-deletion-pending",
        "我可能已经取得成绩",
        kind="result",
    )
    assert pending["status"] == "pending"
    report = await query(repository, initial["episode_id"])
    assert report["current_state"] == "unknown"
    assert any(step["step_id"] == result["step_id"] for step in report["invalidated"])
    assert [step["step_id"] for step in report["uncertain"]] == [pending["step_id"]]
    assert "90分" not in str(report)


async def test_late_report_about_an_older_known_date_does_not_replace_latest_known_result(
    repository,
):
    initial, _, result = await complete_exam(repository)
    earlier = await append(
        repository,
        initial["episode_id"],
        "older-progress-arrives-late",
        "我正在复习数学",
        when="2026-11-03",
    )
    report = await query(repository, initial["episode_id"])
    assert report["reported_order"][-1] == earlier["step_id"]
    assert report["date_order"][-1] == {"date": "2026-11-10", "step_ids": [result["step_id"]]}
    assert report["current_state"] == "result_reported"
    assert report["state_basis"] == "reported_time"


async def test_unknown_time_explicit_reentry_can_change_state_after_a_known_result(repository):
    initial, _, _ = await complete_exam(repository)
    resumed = await append(repository, initial["episode_id"], "explicit-reentry", "我重新参加考试")
    assert resumed["status"] == "recorded"
    report = await query(repository, initial["episode_id"])
    assert report["current_state"] == "in_progress"
    assert report["state_basis"] == "latest_self_report"
    assert report["unknown_time"] == [resumed["step_id"]]


async def test_correction_withdraws_only_existing_social_contribution_without_replaying_it(
    repository,
):
    initial, _, result = await complete_exam(repository)
    with repository.store._connect() as conn:
        SocialService(repository.store).apply(
            conn,
            "exam-result",
            OWNER,
            PRIVATE,
            {
                "kind": "friendly",
                "emotion": "warmth",
                "intensity": 0.4,
                "importance": 0.4,
                "confidence": 1.0,
                "evidence": "我的考试成绩公布了，得了90分",
            },
            result["step_id"],
        )
    assert len(repository.rows("social_events")) == 1
    assert repository.rows("social_events")[0]["active"] == 1
    statement = "我之前记错了，我的考试成绩是85分"
    event = request(repository, "correct-social-evidence")
    changed = await repository.memory.correct_episode_step(
        OWNER,
        PRIVATE,
        initial["episode_id"],
        result["step_id"],
        statement,
        request_event=event,
        run_id=repository.run,
        kind="result",
        when="2026-11-10",
    )
    finish(repository, event)
    assert changed["status"] == "corrected"
    after = repository.rows("social_events")
    assert len(after) == 1 and after[0]["active"] == 0
    versions = repository.revisions(result["step_id"])
    event = request(repository, "repeat-same-correction")
    repeated = await repository.memory.correct_episode_step(
        OWNER,
        PRIVATE,
        initial["episode_id"],
        result["step_id"],
        statement,
        request_event=event,
        run_id=repository.run,
        kind="result",
        when="2026-11-10",
    )
    finish(repository, event)
    assert repeated["status"] == "already_recorded"
    await query(repository, initial["episode_id"])
    assert repository.rows("social_events") == after
    assert repository.revisions(result["step_id"]) == versions
