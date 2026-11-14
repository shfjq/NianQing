"""M1-B2-A trusted historical access and source withdrawal over real SQLite."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from test_memory_versions import GROUP, OWNER, PRIVATE, Repository

from nianqing.config import Settings
from nianqing.goals import GoalDraft, GoalService
from nianqing.persona import PersonaService
from nianqing.qq_ledger import QQLedger
from nianqing.social import SocialService

SECRET = "绛紫EMBER私密资料"


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "history-access.sqlite3")


def request(repository, identifier, *, owner=OWNER, scope=PRIVATE, run_id=None):
    run_id = repository.run if run_id is None else run_id
    assert repository.store._claim(identifier, scope, owner, run_id)
    return identifier


async def history(repository, memory_id, identifier, *, owner=OWNER, scope=PRIVATE):
    event = request(repository, identifier, owner=owner, scope=scope)
    return await repository.memory.history(
        owner, scope, memory_id, request_event=event, run_id=repository.run
    )


async def versions(repository, *, scope=PRIVATE):
    memory_id = await repository.put("first", "我喜欢" + SECRET, scope=scope)
    await repository.put("second", "我喜欢喝咖啡", scope=scope)
    return memory_id


async def test_history_is_explicit_and_returns_only_labeled_prior_versions(repository):
    memory_id = await versions(repository)
    assert await repository.correct("correction", memory_id, "我现在只喝白开水")
    result = await history(repository, memory_id, "history-owner")
    assert {row["status"] for row in result} == {"superseded", "corrected"}
    assert len(result) == 2
    assert {row["memory_id"] for row in result} == {memory_id}
    assert any(SECRET in row["content"] for row in result)
    assert not any("白开水" in row["content"] for row in result)
    assert all("evidence" not in row for row in result)
    assert all(row["epistemic"] == "reported" for row in result)
    assert all(row["source_kind"] == "user_direct" for row in result)


@pytest.mark.parametrize("scope", [GROUP, "group:unrelated"])
async def test_sharing_current_value_does_not_grant_private_history(repository, scope):
    memory_id = await versions(repository)
    assert await repository.memory.share(OWNER, PRIVATE, memory_id) == memory_id
    assert "咖啡" in (await repository.memory.prepare(OWNER, scope, "饮品")).memory_prompt
    assert await history(repository, memory_id, "history-group", scope=scope) == []
    assert SECRET in str(await history(repository, memory_id, "history-private"))


async def test_revoked_sharing_cannot_be_reopened_by_a_prior_shared_snapshot(repository):
    memory_id = await repository.put("first", "我喜欢" + SECRET)
    await repository.memory.share(OWNER, PRIVATE, memory_id)
    assert await repository.correct("shared-revision", memory_id, "我喜欢喝咖啡")
    assert any(row["scope_at_capture"] == "@shared" for row in repository.revisions(memory_id))
    await repository.memory.share(OWNER, PRIVATE, memory_id, revoke=True)
    before = repository.revisions(memory_id)
    assert await history(repository, memory_id, "revoked-group", scope=GROUP) == []
    assert (await repository.memory.prepare(OWNER, GROUP, "饮品")).memories == []
    # Repeated revocation has no new versions or permission escalation.
    await repository.memory.share(OWNER, PRIVATE, memory_id, revoke=True)
    assert repository.revisions(memory_id) == before
    assert await history(repository, memory_id, "still-revoked", scope=GROUP) == []


@pytest.mark.parametrize(
    "failure",
    [
        "missing_event",
        "wrong_actor",
        "wrong_scope",
        "wrong_run",
        "completed",
        "stopped",
        "other_owner",
    ],
)
async def test_untrusted_history_request_never_discloses_existence(repository, failure):
    memory_id = await versions(repository)
    owner, scope, run_id = OWNER, PRIVATE, repository.run
    event = "not-a-real-event"
    if failure == "wrong_actor":
        event = request(repository, "forged-actor", owner="qq:other")
    elif failure == "wrong_scope":
        event = request(repository, "forged-scope", scope=GROUP)
    elif failure == "other_owner":
        owner = "qq:other"
        event = request(repository, "other-owner", owner=owner)
    elif failure != "missing_event":
        event = request(repository, "history-request")
        if failure == "wrong_run":
            with repository.store._connect() as conn:
                conn.execute(
                    "INSERT INTO runs VALUES('unrelated-run',?,NULL)",
                    (datetime.now(UTC).isoformat(),),
                )
            run_id = "unrelated-run"
        elif failure == "completed":
            repository.store._finish(event, "generated", "synthetic_fixture")
        elif failure == "stopped":
            repository.store._stop(repository.run)
    assert (
        await repository.memory.history(owner, scope, memory_id, request_event=event, run_id=run_id)
        == []
    )


async def test_history_rejects_a_failed_source_even_with_a_valid_request(repository):
    memory_id = await versions(repository)
    with repository.store._connect() as conn:
        conn.execute("UPDATE events SET status='model_failed' WHERE id='first'")
    assert await history(repository, memory_id, "failed-source-query") == []


async def test_ordinary_prepare_never_recalls_authorized_historical_content(repository):
    memory_id = await versions(repository)
    assert SECRET in str(await history(repository, memory_id, "inspect-history"))
    context = await repository.memory.prepare(OWNER, PRIVATE, SECRET)
    assert SECRET not in context.memory_prompt
    assert SECRET not in str(context.history)
    assert context.memories == []  # No unrelated current fact replaces an old-secret match.
    current = await repository.memory.prepare(OWNER, PRIVATE, "咖啡")
    assert "咖啡" in current.memory_prompt and SECRET not in current.memory_prompt


async def test_history_permissions_and_versions_persist_across_restart(repository):
    memory_id = await versions(repository)
    before = await history(repository, memory_id, "before-restart")
    restarted = Repository(repository.store.path)
    assert await history(restarted, memory_id, "after-restart") == before
    assert await history(restarted, memory_id, "after-restart-group", scope=GROUP) == []


async def test_privacy_delete_removes_prior_versions_fts_and_redacts_audit(repository):
    memory_id = await versions(repository)
    revision_ids = {row["id"] for row in repository.revisions(memory_id)}
    assert await repository.memory.delete(OWNER, PRIVATE, memory_id)
    before = repository.rows("audit")
    assert not await repository.memory.delete(OWNER, PRIVATE, memory_id)
    assert repository.rows("audit") == before
    assert await history(repository, memory_id, "after-delete") == []
    assert repository.revisions(memory_id) == []
    assert not revision_ids & {
        row["revision_id"] for row in repository.rows("memory_revision_provenance")
    }
    assert memory_id not in {row["memory_id"] for row in repository.rows("memory_fts")}
    assert memory_id not in {row["memory_id"] for row in repository.rows("memory_write_receipts")}
    assert SECRET not in json.dumps(repository.rows("audit"), ensure_ascii=False)
    assert SECRET not in (await repository.memory.prepare(OWNER, PRIVATE, SECRET)).memory_prompt


async def test_explicit_source_revoke_removes_all_versions_and_summaries_idempotently(repository):
    memory_id = await versions(repository)
    person = await repository.put("person", "我叫小林", key="name", kind="person")
    summary = await repository.memory.summarize(OWNER, PRIVATE, [memory_id, person])
    assert await repository.memory.revoke_source(OWNER, PRIVATE, memory_id)
    before = {
        table: repository.rows(table) for table in ("audit", "memory_revisions", "social_events")
    }
    assert not await repository.memory.revoke_source(OWNER, PRIVATE, memory_id)
    assert {table: repository.rows(table) for table in before} == before
    assert await history(repository, memory_id, "revoked-source") == []
    assert repository.revisions(memory_id) == repository.revisions(summary) == []
    assert not {memory_id, summary} & {row["memory_id"] for row in repository.rows("memory_fts")}
    assert any(row["id"] == person for row in await repository.memory.list(OWNER, PRIVATE))


@pytest.mark.parametrize("operation", ["correct", "revoke_source"])
async def test_source_withdrawal_cleans_actual_state_dependencies_without_replaying_events(
    repository, operation
):
    social = SocialService(repository.store)
    text = "谢谢你认真听我说话，" + SECRET

    def apply_social(conn):
        memory_id = conn.execute(
            "SELECT id FROM memories WHERE source_event='friendly'"
        ).fetchone()[0]
        social.apply(
            conn,
            "friendly",
            OWNER,
            PRIVATE,
            {
                "kind": "friendly",
                "emotion": "warmth",
                "intensity": 0.6,
                "importance": 0.5,
                "confidence": 1.0,
                "evidence": text,
            },
            memory_id,
        )

    memory_id = await repository.put(
        "friendly", text, key="social:withdrawal", kind="recent_event", on_commit=apply_social
    )
    person = await repository.put("person", "我叫小林", key="name", kind="person")
    summary = await repository.memory.summarize(OWNER, PRIVATE, [memory_id, person])
    persona = PersonaService(repository.store)
    await persona.ensure(Settings())
    assert await persona.change(
        "short_term", "focus", [SECRET], [memory_id], owner=OWNER, scope=PRIVATE
    )
    goals = GoalService(repository.store)
    goal = await goals.create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="short_term",
            title="研究" + SECRET,
            reason="根据真实交流",
            criteria="完成资料回顾",
            evidence_ids=[summary],
        ),
        repository.source("goal-source"),
    )
    now = datetime.now(UTC)
    with repository.store._connect() as conn:
        conn.execute(
            """INSERT INTO activities
            (id,owner,scope,kind,goal_id,status,planned_at,due_at,expires_at,evidence,payload,result,decision,dedup_key)
            VALUES('dependent-activity',?,?, 'review',?,'pending',?,?,?,?,?,'{}',?,'source-withdrawal')""",
            (
                OWNER,
                PRIVATE,
                goal.id,
                now.isoformat(),
                now.isoformat(),
                (now + timedelta(hours=1)).isoformat(),
                json.dumps([summary]),
                json.dumps({"reason": SECRET}),
                SECRET,
            ),
        )
    ledger = QQLedger(repository.store)
    operation_id = await ledger.enqueue(
        {
            "platform_id": "test",
            "self_id": "10000",
            "user_id": "10001",
            "actor": OWNER,
            "scope": PRIVATE,
            "kind": "private_message",
            "payload": {"text": SECRET},
            "evidence": [summary],
            "event_id": "goal-source",
            "dedup_key": "withdrawal-message",
        }
    )
    assert len(await social.history(OWNER, PRIVATE)) == 1
    if operation == "correct":
        assert await repository.correct("correct-source", memory_id, "这条感谢是误发")
    else:
        assert await repository.memory.revoke_source(OWNER, PRIVATE, memory_id)
    assert repository.revisions(summary) == []
    assert (await persona.get()).short_term.focus == []
    assert await goals.get(goal.id, OWNER, PRIVATE) is None
    assert repository.rows("activities") == []
    receipt = await ledger.operation(operation_id)
    assert (
        receipt["status"] == "cancelled" and receipt["payload"] == {} and receipt["evidence"] == []
    )
    assert await social.history(OWNER, PRIVATE) == []
    assert (await social.emotion(owner=OWNER, scope=PRIVATE)).emotion == "calm"
    assert (await social.relationship(OWNER, PRIVATE)).trust == 50
    after = {
        table: repository.rows(table)
        for table in ("social_events", "persona", "goals", "qq_operations")
    }
    if operation == "correct":
        assert await repository.correct("correct-source", memory_id, "这条感谢是误发")
    else:
        assert not await repository.memory.revoke_source(OWNER, PRIVATE, memory_id)
    assert {table: repository.rows(table) for table in after} == after
