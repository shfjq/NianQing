"""C1 cognition over real SQLite and chat services, with no external Provider."""

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from test_memory_versions import GROUP, OWNER, PRIVATE, Repository

from nianqing.config import Settings
from nianqing.goals import GoalDraft, GoalService
from nianqing.memory import MemoryDraft, tokenize
from nianqing.memory_versions import capture
from nianqing.persona import PersonaService
from nianqing.service import ChatService
from nianqing.social import SocialService
from nianqing.storage import Storage


@pytest.fixture
async def chat(tmp_path):
    service = ChatService(Settings(), Storage(tmp_path / "cognition.sqlite3"))
    await service.start()
    yield service
    await service.close()


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "cognition-repository.sqlite3")


async def send(chat, identifier, statement, *, actor=OWNER, scope=PRIVATE):
    return await chat.respond(
        event_id=identifier,
        actor=actor,
        scope=scope,
        prompt=statement,
        generate=AsyncMock(return_value="收到这次交流。"),
    )


def rows(store, table):
    with store._connect() as conn:
        return [dict(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]


def revisions(store, memory_id):
    with store._connect() as conn:
        return [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM memory_revisions WHERE memory_id=? ORDER BY revision_no",
                (memory_id,),
            )
        ]


async def current(chat, key="residence", scope=PRIVATE):
    return next(row for row in await chat.memory.list(OWNER, scope) if row["key"] == key)


def claims(store):
    return [
        json.loads(row["content"])
        for row in rows(store, "memories")
        if row["key"].startswith("claim:")
    ]


def changes(store):
    return [
        json.loads(row["outcome"])
        for row in rows(store, "audit")
        if row["category"] == "memory_change"
    ]


async def test_new_residence_uses_real_statement_source_and_initial_version(chat):
    await send(chat, "new-home", "我住在北京。")
    memory = await current(chat)
    assert "北京" in memory["content"] and memory["source_event"] == "new-home"
    assert memory["epistemic"] == "reported"
    (revision,) = revisions(chat.store, memory["id"])
    assert revision["status"] == "current" and revision["revision_no"] == 1
    assert any(row["classification"] == "new_fact" for row in changes(chat.store))


async def test_explicit_move_preserves_legal_past_and_stable_root(chat):
    await send(chat, "beijing", "我住在北京。")
    original = await current(chat)
    await send(chat, "shanghai", "我搬到上海了。")
    now = await current(chat)
    old, latest = revisions(chat.store, original["id"])
    assert now["id"] == original["id"] and "上海" in now["content"]
    assert old["status"] == "superseded" and "北京" in old["content"]
    assert latest["status"] == "current" and latest["change_kind"] == "temporal_update"
    assert latest["previous_revision_id"] == old["id"]
    assert (
        "北京" not in (await chat.memory.prepare(OWNER, PRIVATE, "居住地", turns=0)).memory_prompt
    )


async def test_explicit_error_correction_retracts_old_belief_without_inventing_address(chat):
    await send(chat, "wrong", "我住在北京。")
    original = await current(chat)
    await send(chat, "correct", "你记错了，我从来没有住过北京。")
    old, latest = revisions(chat.store, original["id"])
    assert old["status"] == "corrected"
    assert latest["change_kind"] == "fact_correction"
    assert "从来没有住过北京" in latest["content"]
    assert "上海" not in latest["content"]
    assert len(await chat.memory.list(OWNER, PRIVATE)) == 1


@pytest.mark.parametrize("statement", ["我可能准备搬到上海。", "我打算搬到上海。"])
async def test_uncertain_intention_never_replaces_current_residence(chat, statement):
    await send(chat, "old", "我住在北京。")
    original = await current(chat)
    await send(chat, "plan", statement)
    now = await current(chat)
    assert now["id"] == original["id"] and now["content"] == original["content"]
    assert len(revisions(chat.store, original["id"])) == 1
    pending = claims(chat.store)
    assert len(pending) == 1 and pending[0]["classification"] == "uncertain"
    assert "上海" in pending[0]["claim"]
    assert "上海" not in (await chat.memory.prepare(OWNER, PRIVATE, "上海", turns=0)).memory_prompt


@pytest.mark.parametrize("statement", ["我猜小李现在住在上海。", "他说小李现在住在上海。"])
async def test_third_party_claim_keeps_sender_attribution_and_stays_unconfirmed(chat, statement):
    await send(chat, "self", "我住在北京。")
    await send(chat, "third", statement)
    assert "北京" in (await current(chat))["content"]
    pending = [row for row in rows(chat.store, "memories") if row["key"].startswith("claim:")]
    assert len(pending) == 1 and pending[0]["epistemic"] == "inferred"
    assert pending[0]["owner"] == OWNER and pending[0]["origin_scope"] == PRIVATE
    payload = json.loads(pending[0]["content"])
    assert payload["source_kind"] == "third_party" and statement.strip() in payload["claim"]
    assert {row["id"] for row in rows(chat.store, "persons")} == {OWNER}
    assert "小李" not in (await chat.memory.prepare(OWNER, PRIVATE, "小李", turns=0)).memory_prompt


async def test_same_slot_without_transition_evidence_stays_pending(chat):
    await send(chat, "first", "我住在北京。")
    memory = await current(chat)
    await send(chat, "other", "我住在上海。")
    assert "北京" in (await current(chat))["content"]
    assert len(revisions(chat.store, memory["id"])) == 1
    assert claims(chat.store)[0]["classification"] == "source_conflict"
    pending_ids = {
        row["id"] for row in rows(chat.store, "memories") if row["key"].startswith("claim:")
    }
    pending_versions = [
        row for row in rows(chat.store, "memory_revisions") if row["memory_id"] in pending_ids
    ]
    provenance = {row["revision_id"]: row for row in rows(chat.store, "memory_revision_provenance")}
    assert all(provenance[row["id"]]["source_kind"] == "user_direct" for row in pending_versions)


async def test_explicit_compatible_supplement_is_not_fact_error(chat):
    await send(chat, "home", "我住在北京。")
    memory = await current(chat)
    await send(chat, "detail", "补充一下：我住在北京朝阳区。")
    assert (await current(chat))["id"] == memory["id"]
    assert "朝阳区" in (await current(chat))["content"]
    assert revisions(chat.store, memory["id"])[0]["status"] == "superseded"
    assert any(row["classification"] == "supplement" for row in changes(chat.store))


async def test_personal_preference_is_change_not_error(chat):
    await send(chat, "tea", "我喜欢喝茶。")
    memory = await current(chat, "preference:饮品")
    await send(chat, "coffee", "我现在喜欢喝咖啡。")
    old, latest = revisions(chat.store, memory["id"])
    assert old["status"] == "superseded" and latest["change_kind"] == "preference_change"
    assert "咖啡" in (await current(chat, "preference:饮品"))["content"]


async def test_explicit_view_change_uses_opinion_category(chat):
    await send(chat, "view-a", "我认为读书比实践更重要。")
    memory = await current(chat, "opinion")
    await send(chat, "view-b", "我改变了观点，我认为实践比读书更重要。")
    old, latest = revisions(chat.store, memory["id"])
    assert old["status"] == "superseded" and latest["change_kind"] == "opinion_change"


async def test_replayed_message_does_not_repeat_versions_or_social_events(chat):
    await send(chat, "home", "我住在北京。")
    await send(chat, "move", "我搬到上海了。")
    memory = await current(chat)
    before = {table: rows(chat.store, table) for table in ("memory_revisions", "social_events")}
    assert await send(chat, "move", "我搬到上海了。") is None
    assert {table: rows(chat.store, table) for table in before} == before
    assert (await current(chat))["id"] == memory["id"]


async def test_repeated_statement_has_no_extra_version_or_confidence_gain(chat):
    await send(chat, "home-a", "我住在北京。")
    memory = await current(chat)
    for identifier in ("home-b", "home-c"):
        await send(chat, identifier, "我住在北京。")
    assert len(revisions(chat.store, memory["id"])) == 1
    assert (await current(chat))["confidence"] == memory["confidence"]


async def test_model_paraphrase_cannot_strip_uncertainty_to_overwrite_fact(repository):
    memory_id = await repository.put("home", "我住在北京", key="residence")
    statement = "我可能准备搬到上海"
    repository.source("proposal")
    epoch = (await repository.memory.prepare(OWNER, PRIVATE, statement)).epoch
    assert await repository.memory.commit_turn(
        OWNER,
        PRIVATE,
        "proposal",
        statement,
        "收到",
        [MemoryDraft(key="residence", content="我住在上海", evidence=statement, confidence=1.0)],
        epoch,
        turns=0,
    )
    current_row = next(
        row for row in await repository.memory.list(OWNER, PRIVATE) if row["id"] == memory_id
    )
    assert "北京" in current_row["content"]
    assert "可能" in claims(repository.store)[0]["claim"]
    assert len(repository.revisions(memory_id)) == 1


async def test_unproven_non_residence_slot_disagreement_keeps_old_fact(repository):
    memory_id = await repository.put("job-a", "我是一名教师", key="profession")
    await repository.put("job-b", "我是一名医生", key="profession")
    assert len(repository.revisions(memory_id)) == 1
    assert (
        "教师"
        in next(
            row for row in await repository.memory.list(OWNER, PRIVATE) if row["id"] == memory_id
        )["content"]
    )
    assert claims(repository.store)[0]["classification"] == "source_conflict"


async def test_current_sharing_never_shares_private_old_versions_and_revoke_works(chat):
    await send(chat, "home", "我住在北京。")
    memory = await current(chat)
    await send(chat, "move", "我搬到上海了。")
    assert await chat.memory.share(OWNER, PRIVATE, memory["id"]) == memory["id"]
    assert "上海" in (await chat.memory.prepare(OWNER, GROUP, "居住地", turns=0)).memory_prompt
    assert await chat.store.claim("history-group", GROUP, OWNER, chat.run_id)
    assert (
        await chat.memory.history(
            OWNER, GROUP, memory["id"], request_event="history-group", run_id=chat.run_id
        )
        == []
    )
    await chat.memory.share(OWNER, PRIVATE, memory["id"], revoke=True)
    assert (await chat.memory.prepare(OWNER, GROUP, "居住地", turns=0)).memories == []


async def test_privacy_delete_cleans_current_history_and_fts_after_natural_change(chat):
    await send(chat, "home", "我住在北京。")
    memory = await current(chat)
    await send(chat, "move", "我搬到上海了。")
    assert await chat.memory.delete(OWNER, PRIVATE, memory["id"])
    assert revisions(chat.store, memory["id"]) == []
    assert not any(row["memory_id"] == memory["id"] for row in rows(chat.store, "memory_fts"))
    recalled = await chat.memory.prepare(OWNER, PRIVATE, "北京 上海", turns=0)
    assert recalled.memories == []


async def test_restart_keeps_current_state_history_and_pending_uncertainty(chat):
    await send(chat, "home", "我住在北京。")
    await send(chat, "move", "我搬到上海了。")
    await send(chat, "plan", "我可能准备搬到广州。")
    memory = await current(chat)
    before = revisions(chat.store, memory["id"])
    pending = claims(chat.store)
    await chat.close()
    restarted = ChatService(Settings(), Storage(chat.store.path))
    await restarted.start()
    try:
        assert revisions(restarted.store, memory["id"]) == before
        assert claims(restarted.store) == pending
        assert "上海" in (await current(restarted))["content"]
        assert (
            "广州"
            not in (await restarted.memory.prepare(OWNER, PRIVATE, "居住地", turns=0)).memory_prompt
        )
    finally:
        await restarted.close()


async def test_known_old_time_is_preserved_and_unknown_move_time_not_invented(chat):
    await send(chat, "home", "我住在北京。")
    memory = await current(chat)
    stamp = "2020-02-03T00:00:00+00:00"
    with chat.store._connect() as conn:
        conn.execute(
            """UPDATE memory_revisions SET event_time_start=?,event_time_end=?,event_time_basis='reported',
               event_time_precision='day',valid_from=? WHERE memory_id=?""",
            (stamp, stamp, stamp, memory["id"]),
        )
    await send(chat, "move", "我搬到上海了。")
    old, latest = revisions(chat.store, memory["id"])
    assert old["event_time_start"] == old["valid_from"] == stamp
    assert latest["event_time_start"] is None and latest["valid_from"] is None
    assert latest["event_time_end"] is None and latest["asserted_at"] is None


async def test_model_failure_leaves_cognition_database_unchanged(chat):
    await send(chat, "home", "我住在北京。")
    memory = await current(chat)
    before = revisions(chat.store, memory["id"])
    await chat.respond(
        event_id="failed",
        actor=OWNER,
        scope=PRIVATE,
        prompt="我搬到上海了。",
        generate=AsyncMock(side_effect=RuntimeError("synthetic provider failure")),
    )
    assert revisions(chat.store, memory["id"]) == before
    assert "北京" in (await current(chat))["content"]


async def _state_dependencies(repository, *, via_summary=False):
    old_text = "我住在北京，谢谢你认真听我说话"
    social = SocialService(repository.store)

    def apply(conn):
        identifier = conn.execute("SELECT id FROM memories WHERE source_event='living'").fetchone()[
            0
        ]
        social.apply(
            conn,
            "living",
            OWNER,
            PRIVATE,
            {
                "kind": "friendly",
                "emotion": "warmth",
                "intensity": 0.5,
                "importance": 0.5,
                "confidence": 1.0,
                "evidence": old_text,
            },
            identifier,
        )

    memory_id = await repository.put("living", old_text, key="residence", on_commit=apply)
    other = await repository.put("person", "我叫小林", kind="person", key="name")
    summary = await repository.memory.summarize(OWNER, PRIVATE, [memory_id, other])
    persona = PersonaService(repository.store)
    await persona.ensure(Settings())
    assert await persona.change(
        "short_term", "focus", ["北京话题"], [memory_id], owner=OWNER, scope=PRIVATE
    )
    goals = GoalService(repository.store)
    goal_ids = []
    evidence_id = summary if via_summary else memory_id
    for name in ("completed", "pending"):
        goal = await goals.create(
            OWNER,
            PRIVATE,
            GoalDraft(
                level="short_term",
                title=name + "旧地点资料",
                reason="真实来源",
                criteria="核对资料",
                evidence_ids=[evidence_id],
            ),
            repository.source("goal-" + name),
        )
        goal_ids.append(goal.id)
    now = datetime.now(UTC)
    experience_id = uuid4().hex
    source = repository.source("completed-experience")
    with repository.store._connect() as conn:
        conn.execute("UPDATE goals SET status='completed',progress=1 WHERE id=?", (goal_ids[0],))
        for status, goal_id in zip(("completed", "pending"), goal_ids, strict=True):
            conn.execute(
                """INSERT INTO activities(id,owner,scope,kind,goal_id,status,planned_at,due_at,expires_at,evidence,payload,result,decision,dedup_key)
                VALUES(?,?,?,'review',?,?,?,?,?,?,?,?,'trusted synthetic activity',?)""",
                (
                    "activity-" + status,
                    OWNER,
                    PRIVATE,
                    goal_id,
                    status,
                    now.isoformat(),
                    now.isoformat(),
                    (now + timedelta(hours=1)).isoformat(),
                    json.dumps([evidence_id]),
                    json.dumps({"old_place": "北京"}),
                    json.dumps({"summary": "实际完成资料回顾"}) if status == "completed" else "{}",
                    "activity-" + status,
                ),
            )
        content = "实际完成了一次北京资料回顾"
        conn.execute(
            "INSERT INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                experience_id,
                OWNER,
                PRIVATE,
                PRIVATE,
                "self_experience",
                "activity:completed",
                content,
                content,
                source,
                1.0,
                "observed",
                now.isoformat(),
                now.isoformat(),
                tokenize(content),
            ),
        )
        conn.execute("INSERT INTO memory_links VALUES(?,?)", (memory_id, experience_id))
        capture(
            conn, experience_id, writer="test.actual_experience", source_kind="system_observation"
        )
    return memory_id, summary, experience_id, persona, social, goal_ids


async def test_real_change_preserves_legal_social_persona_and_completed_experiences(repository):
    memory_id, summary, experience, persona, social, goal_ids = await _state_dependencies(
        repository
    )
    relation_before = await social.relationship(OWNER, PRIVATE)
    await repository.put("move", "我搬到上海了", key="residence")
    assert repository.revisions(summary) == []
    assert (
        repository.revisions(experience)
        and repository.revisions(experience)[0]["epistemic"] == "observed"
    )
    assert (await persona.get()).short_term.focus == ["北京话题"]
    assert (await social.relationship(OWNER, PRIVATE)).model_dump() == relation_before.model_dump()
    goals = {row["id"]: row for row in repository.rows("goals")}
    assert goals[goal_ids[0]]["status"] == "completed" and goals[goal_ids[0]]["progress"] == 1
    assert goals[goal_ids[1]]["status"] in {"cancelled", "paused"}
    activities = {row["id"]: row for row in repository.rows("activities")}
    assert activities["activity-completed"]["status"] == "completed"
    assert activities["activity-pending"]["status"] == "cancelled"
    before = {table: repository.rows(table) for table in ("social_events", "goals", "activities")}
    await repository.put("move", "我搬到上海了", key="residence")
    assert {table: repository.rows(table) for table in before} == before
    assert repository.revisions(memory_id)[0]["status"] == "superseded"


async def test_explicit_correction_cleans_erroneous_social_persona_and_goal_evidence(repository):
    memory_id, summary, experience, persona, social, goal_ids = await _state_dependencies(
        repository
    )
    await repository.put("correct", "你记错了，我从来没有住过北京", key="residence")
    assert repository.revisions(memory_id)[0]["status"] == "corrected"
    assert repository.revisions(summary) == repository.revisions(experience) == []
    assert (await persona.get()).short_term.focus == []
    assert await social.history(OWNER, PRIVATE) == []
    assert not {row["id"] for row in repository.rows("goals")}.intersection(goal_ids)


async def test_change_audit_contains_classification_and_identifiers_not_private_claim(chat):
    await send(chat, "home", "我住在北京。")
    await send(chat, "move", "我搬到上海了。")
    audit = changes(chat.store)
    assert audit and any(row["classification"] == "state_change" for row in audit)
    for row in audit:
        assert {"classification", "memory_id", "revision_id", "reason"} <= set(row)
        assert "北京" not in json.dumps(row, ensure_ascii=False)
        assert "上海" not in json.dumps(row, ensure_ascii=False)


async def test_natural_change_retains_deletion_closure_for_completed_summary_dependencies(
    repository,
):
    memory_id, summary, experience, persona, _, goal_ids = await _state_dependencies(
        repository, via_summary=True
    )
    assert await persona.change(
        "short_term", "focus", ["北京话题"], [summary], owner=OWNER, scope=PRIVATE
    )
    await repository.put("move", "我搬到上海了", key="residence")
    assert repository.revisions(summary) == []
    assert (await persona.get()).short_term.focus == ["北京话题"]
    assert (await persona.project(OWNER, PRIVATE))["short_term"]["focus"] == ["北京话题"]
    completed = next(row for row in repository.rows("goals") if row["id"] == goal_ids[0])
    assert completed["status"] == "completed" and completed["progress"] == 1
    assert summary not in json.loads(completed["evidence"])
    assert memory_id in json.loads(completed["evidence"])
    activity = next(
        row for row in repository.rows("activities") if row["id"] == "activity-completed"
    )
    assert summary not in json.loads(activity["evidence"])
    assert await repository.memory.delete(OWNER, PRIVATE, memory_id)
    assert repository.revisions(memory_id) == repository.revisions(experience) == []
    assert repository.rows("goals") == [] and repository.rows("activities") == []
    assert (await persona.get()).short_term.focus == []


async def test_natural_change_keeps_legal_consent_when_stale_summary_uses_same_event(repository):
    other_id = uuid4().hex
    source = "consent-and-living"
    text = "我住在北京，我叫小林"

    def second_fact(conn):
        stamp = conn.execute("SELECT created_at FROM events WHERE id=?", (source,)).fetchone()[0]
        conn.execute(
            "INSERT INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                other_id,
                OWNER,
                PRIVATE,
                PRIVATE,
                "person",
                "name",
                "我叫小林",
                "我叫小林",
                source,
                0.8,
                "reported",
                stamp,
                stamp,
                tokenize("我叫小林"),
            ),
        )
        capture(conn, other_id, writer="test.same_event_person", source_kind="user_direct")

    memory_id = await repository.put(source, text, key="residence", on_commit=second_fact)
    summary = await repository.memory.summarize(OWNER, PRIVATE, [memory_id, other_id])
    assert (
        next(row for row in repository.rows("memories") if row["id"] == summary)["source_event"]
        == source
    )
    character_event = repository.source("character-consent")
    with repository.store._connect() as conn:
        conn.execute(
            "INSERT INTO relationship_consents(actor,scope,user_event,character_event,exclusive,active) VALUES(?,?,?,?,0,1)",
            (OWNER, PRIVATE, source, character_event),
        )
    await repository.put("move", "我搬到上海了", key="residence")
    assert repository.revisions(summary) == []
    (consent,) = repository.rows("relationship_consents")
    assert consent["active"] == 1 and consent["user_event"] == source
    assert repository.revisions(memory_id)[0]["status"] == "superseded"


async def test_privacy_delete_revokes_consent_from_any_prior_revision_source(repository):
    memory_id = await repository.put("original-living", "我住在北京", key="residence")
    character_event = repository.source("old-character-consent")
    with repository.store._connect() as conn:
        conn.execute(
            "INSERT INTO relationship_consents(actor,scope,user_event,character_event,exclusive,active) VALUES(?,?,?,?,0,1)",
            (OWNER, PRIVATE, "original-living", character_event),
        )
    for event_id, statement in (("moved-once", "我搬到上海了"), ("moved-again", "我搬到广州了")):
        assert await repository.put(event_id, statement, key="residence") == memory_id
        assert repository.rows("relationship_consents")[0]["active"] == 1
    assert len(repository.revisions(memory_id)) == 3
    assert (
        next(row for row in repository.rows("memories") if row["id"] == memory_id)["source_event"]
        == "moved-again"
    )
    assert await repository.memory.delete(OWNER, PRIVATE, memory_id)
    assert repository.revisions(memory_id) == []
    assert repository.rows("relationship_consents")[0]["active"] == 0
    before = repository.rows("relationship_consents")
    assert not await repository.memory.delete(OWNER, PRIVATE, memory_id)
    assert repository.rows("relationship_consents") == before


async def test_explicit_correction_command_cannot_turn_a_plan_into_a_current_fact(repository):
    memory_id = await repository.put("known-home", "我住在北京", key="residence")
    repository.source("uncertain-correction")
    assert not await repository.memory.correct(
        OWNER,
        PRIVATE,
        memory_id,
        "我可能准备搬到上海",
        "uncertain-correction",
        "我可能准备搬到上海",
    )
    original = next(
        row for row in await repository.memory.list(OWNER, PRIVATE) if row["id"] == memory_id
    )
    assert "北京" in original["content"] and len(repository.revisions(memory_id)) == 1
    assert claims(repository.store)[0]["classification"] == "uncertain"
    assert (
        "上海"
        not in (await repository.memory.prepare(OWNER, PRIVATE, "上海", turns=0)).memory_prompt
    )
