"""D2-A read receipts over synthetic SQLite; no QQ or external provider calls."""

import json
import sqlite3
from datetime import datetime

import pytest
from test_claim_evidence import (
    GROUP,
    OWNER,
    PRIVATE,
    Repository,
    candidate,
    confirm,
    finish,
    request,
)
from test_episode_links import decide, setup_link
from test_episode_memory import append, head, start
from test_memory_fusion import prepare as fused_prepare

from nianqing.memory import MemoryContextChanged, MemoryDraft, MemoryStore

OTHER = "qq:read-receipts-other"
TABLES = ("dialogue_read_receipts", "dialogue_memory_reads", "dialogue_history_reads")


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "dialogue-reads.sqlite3")


def rows(repository, table, event_id):
    return [row for row in repository.rows(table) if row["event_id"] == event_id]


def receipt(repository, event_id):
    (result,) = rows(repository, "dialogue_read_receipts", event_id)
    return result


async def prepare(repository, event_id, query="", *, owner=OWNER, scope=PRIVATE, turns=6):
    request(repository, event_id, owner=owner, scope=scope)
    return await repository.memory.prepare(owner, scope, query, turns=turns, fuse=False)


async def commit(
    repository,
    event_id,
    context,
    *,
    owner=OWNER,
    scope=PRIVATE,
    prompt="收到资料后继续交流",
    reply="这是根据授权上下文生成的合成回复。",
    drafts=(),
    turns=6,
    on_commit=None,
):
    result = await repository.memory.commit_turn(
        owner,
        scope,
        event_id,
        prompt,
        reply,
        list(drafts),
        context.epoch,
        turns=turns,
        context=context,
        on_commit=on_commit,
    )
    if result:
        finish(repository, event_id)
    return result


async def test_selected_current_memory_records_precise_revision_and_source(repository):
    memory_id = await repository.put("tea", "我喜欢紫晶山茶")
    context = await prepare(repository, "reply", "紫晶山茶", turns=0)
    (revision,) = repository.revisions(memory_id)
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    assert rows(repository, "dialogue_read_receipts", "reply") == []

    assert await commit(repository, "reply", context)

    assert receipt(repository, "reply")["status"] == "recorded"
    (read,) = rows(repository, "dialogue_memory_reads", "reply")
    assert (read["memory_id"], read["revision_id"], read["source_event"]) == (
        memory_id,
        revision["id"],
        "tea",
    )
    assert read["role"] == "direct"
    assert receipt(repository, "reply")["owner"] == OWNER
    assert receipt(repository, "reply")["scope"] == PRIVATE
    assert (
        datetime.fromisoformat(receipt(repository, "reply")["at"]).utcoffset().total_seconds() == 0
    )


async def test_fused_candidates_excluded_by_output_limit_are_not_reads(repository):
    first = await repository.put("first", "我喜欢茉莉花茶", key="first")
    second = await repository.put("second", "我喜欢桂花茶", key="second")
    context = await fused_prepare(repository, "茉莉花茶 桂花茶", identifier="reply", limit=1)
    selected = {item["memory_id"] for item in context.retrieval["items"]}
    assert len(selected) == 1 and selected <= {first, second}
    await repository.memory.capture_reads(OWNER, PRIVATE, context)

    assert await commit(repository, "reply", context)

    assert {r["memory_id"] for r in rows(repository, "dialogue_memory_reads", "reply")} == selected


async def test_event_projection_records_exact_root_and_progress_versions(repository):
    episode = await start(repository, topic="英语考试", when="2026-11-01")
    ended = await append(
        repository,
        episode["episode_id"],
        "ended",
        "我参加的英语考试已经结束了",
        when="2026-11-05",
    )
    context = await fused_prepare(repository, f"事件 {episode['episode_id']}", identifier="reply")
    assert {item["episode_id"] for item in context.retrieval["events"]} == {episode["episode_id"]}
    await repository.memory.capture_reads(OWNER, PRIVATE, context)

    assert await commit(repository, "reply", context)

    evidence = {
        (row["memory_id"], row["revision_id"])
        for row in rows(repository, "dialogue_memory_reads", "reply")
        if row["role"] == "event_evidence"
    }
    for identifier in (episode["episode_id"], episode["step_id"], ended["step_id"]):
        assert (identifier, head(repository, identifier)) in evidence


async def test_confirmed_link_projection_records_membership_evidence_version(repository):
    episode, memory_id, link = await setup_link(repository)
    assert (await decide(repository, link))["status"] == "confirmed"
    confirmation_revision = head(repository, link["candidate_id"])
    context = await fused_prepare(repository, f"事件 {episode['episode_id']}", identifier="reply")
    assert context.retrieval["events"]
    await repository.memory.capture_reads(OWNER, PRIVATE, context)

    assert await commit(repository, "reply", context)

    evidence = {
        (row["memory_id"], row["revision_id"])
        for row in rows(repository, "dialogue_memory_reads", "reply")
        if row["role"] == "event_evidence"
    }
    assert (memory_id, head(repository, memory_id)) in evidence
    assert (link["candidate_id"], confirmation_revision) in evidence
    assert (episode["episode_id"], head(repository, episode["episode_id"])) in evidence


async def test_unselected_same_topic_event_does_not_enter_projection_reads(repository):
    selected = await start(repository, "exam-a", topic="英语考试", when="2026-11-01")
    other = await start(repository, "exam-b", topic="英语考试", when="2026-11-02")
    other_result = await append(
        repository,
        other["episode_id"],
        "exam-b-score",
        "我的考试成绩是88分",
        kind="result",
    )
    context = await fused_prepare(repository, f"事件 {selected['episode_id']}", identifier="reply")
    await repository.memory.capture_reads(OWNER, PRIVATE, context)

    assert await commit(repository, "reply", context)

    read_ids = {row["memory_id"] for row in rows(repository, "dialogue_memory_reads", "reply")}
    assert selected["episode_id"] in read_ids
    assert not {other["episode_id"], other["step_id"], other_result["step_id"]} & read_ids


async def test_unverified_support_edge_is_not_registered_as_used_hard_evidence(repository):
    target = await repository.put("target", "我喜欢紫晶山茶", key="drink")
    unrelated = await repository.put("unrelated", "我喜欢青铜香炉", key="decoy")
    with repository.store._connect() as conn:
        # A raw association is not an authenticated confirmation proof.
        conn.execute(
            "INSERT INTO memory_associations"
            "(id,source_revision,relation_type,target_revision,evidence_revision,status) "
            "VALUES('synthetic-false-support',?,'supports',?,?,'active')",
            (head(repository, unrelated), head(repository, target), head(repository, unrelated)),
        )
    context = await prepare(repository, "reply", "紫晶山茶", turns=0)
    assert {item["id"] for item in context.memories} == {target}
    await repository.memory.capture_reads(OWNER, PRIVATE, context)

    assert await commit(repository, "reply", context)

    assert unrelated not in {
        row["memory_id"] for row in rows(repository, "dialogue_memory_reads", "reply")
    }


async def test_authentic_confirmation_records_exact_support_revision(repository):
    claim = await candidate(repository)
    result = await confirm(repository, claim, identifier="confirmed", statement="我现在住在上海")
    finish(repository, "confirmed")
    target = result["memory_id"]
    support_revision = head(repository, claim)
    context = await prepare(repository, "reply", "居住地", turns=0)
    assert {item["id"] for item in context.memories} == {target}
    await repository.memory.capture_reads(OWNER, PRIVATE, context)

    assert await commit(repository, "reply", context)

    assert any(
        row["memory_id"] == claim
        and row["revision_id"] == support_revision
        and row["source_event"] == "confirmed"
        and row["role"] == "hard_dependency"
        for row in rows(repository, "dialogue_memory_reads", "reply")
    )


async def test_empty_retrieval_does_not_record_unrelated_database_memories(repository):
    await repository.put("unrelated", "我保管白鹭项目记录", key="research")
    context = await prepare(repository, "reply", "珊瑚薄荷茶", turns=0)
    assert not context.memories
    await repository.memory.capture_reads(OWNER, PRIVATE, context)

    assert await commit(repository, "reply", context)

    assert rows(repository, "dialogue_memory_reads", "reply") == []
    assert rows(repository, "dialogue_history_reads", "reply") == []
    assert receipt(repository, "reply")["status"] == "recorded"


async def test_same_turn_fact_change_keeps_generation_time_version_in_receipt(repository):
    memory_id = await repository.put("tea", "我喜欢紫晶山茶")
    old_revision = repository.revisions(memory_id)[0]["id"]
    context = await prepare(repository, "reply", "我的饮品喜好", turns=0)
    assert memory_id in {m["id"] for m in context.memories}
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    statement = "我现在喜欢喝咖啡"

    assert await commit(
        repository,
        "reply",
        context,
        prompt=statement,
        drafts=[MemoryDraft(key="preference:饮品", content=statement, evidence=statement)],
    )

    assert repository.revisions(memory_id)[-1]["id"] != old_revision
    (read,) = rows(repository, "dialogue_memory_reads", "reply")
    assert read["revision_id"] == old_revision and read["source_event"] == "tea"


async def test_summary_records_actual_hard_dependency_versions(repository):
    first = await repository.put("first", "我喜欢紫晶山茶", key="drink")
    second = await repository.put("second", "我叫林澈", key="name", kind="person")
    summary = await repository.memory.summarize(OWNER, PRIVATE, [first, second])
    context = await repository.memory.prepare(OWNER, PRIVATE, "紫晶山茶", limit=20, turns=0)
    assert summary in {m["id"] for m in context.memories}
    request(repository, "reply")
    await repository.memory.capture_reads(OWNER, PRIVATE, context)

    assert await commit(repository, "reply", context)

    reads = rows(repository, "dialogue_memory_reads", "reply")
    for identifier in (first, second, summary):
        assert any(
            row["memory_id"] == identifier
            and row["revision_id"] == repository.revisions(identifier)[-1]["id"]
            for row in reads
        )
    assert any(row["role"] == "hard_dependency" and row["memory_id"] == second for row in reads)


async def test_history_records_known_upstream_reads_without_inventing_new_sources(repository):
    memory_id = await repository.put("tea", "我喜欢紫晶山茶")
    first = await prepare(repository, "reply-a", "紫晶山茶", turns=0)
    await repository.memory.capture_reads(OWNER, PRIVATE, first)
    assert await commit(repository, "reply-a", first, prompt="饮品问题", reply="你喜欢紫晶山茶。")
    second = await prepare(repository, "reply-b", "继续聊聊", turns=6)
    assert second.history and not second.memories
    await repository.memory.capture_reads(OWNER, PRIVATE, second)

    assert await commit(repository, "reply-b", second)

    (history,) = rows(repository, "dialogue_history_reads", "reply-b")
    assert history["history_event_id"] == "reply-a" and history["status"] == "recorded"
    inherited = rows(repository, "dialogue_memory_reads", "reply-b")
    assert any(
        r["memory_id"] == memory_id
        and r["revision_id"] == repository.revisions(memory_id)[0]["id"]
        and r["source_event"] == "tea"
        and r["role"] == "inherited"
        and r["via_event"] == "reply-a"
        for r in inherited
    )


async def test_untracked_old_dialogue_is_never_claimed_to_have_complete_reads(repository):
    repository.source("legacy")
    with repository.store._connect() as conn:
        conn.execute(
            "INSERT INTO dialogue VALUES(?,?,?,?,?,?)",
            ("legacy", OWNER, PRIVATE, "未知来源的问题", "未知来源的回答", "2026-11-01T00:00:00Z"),
        )
    original = repository.rows("dialogue")
    context = await prepare(repository, "reply", "继续", turns=6)
    assert context.history
    await repository.memory.capture_reads(OWNER, PRIVATE, context)

    assert await commit(repository, "reply", context)

    assert receipt(repository, "reply")["status"] == "partial"
    (history,) = rows(repository, "dialogue_history_reads", "reply")
    assert history["history_event_id"] == "legacy"
    assert history["status"] in {"legacy_unknown", "missing"}
    assert rows(repository, "dialogue_memory_reads", "reply") == []
    assert original[0] in repository.rows("dialogue")
    assert not rows(repository, "dialogue_read_receipts", "legacy")


async def test_repeated_commit_keeps_original_receipt_and_dependencies(repository):
    await repository.put("tea", "我喜欢紫晶山茶")
    context = await prepare(repository, "reply", "紫晶山茶", turns=0)
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    assert await commit(repository, "reply", context)
    original = {name: repository.rows(name) for name in TABLES}

    assert await commit(repository, "reply", context, reply="不能替换成重放结果")

    assert {name: repository.rows(name) for name in TABLES} == original
    assert (
        next(r for r in repository.rows("dialogue") if r["event_id"] == "reply")["response"]
        != "不能替换成重放结果"
    )


async def test_commit_callback_failure_rolls_back_reply_reads_and_turn_receipt(repository):
    await repository.put("tea", "我喜欢紫晶山茶")
    context = await prepare(repository, "reply", "紫晶山茶", turns=0)
    await repository.memory.capture_reads(OWNER, PRIVATE, context)

    def fail(conn):
        raise RuntimeError("synthetic transaction interruption")

    with pytest.raises(RuntimeError, match="synthetic transaction"):
        await commit(repository, "reply", context, on_commit=fail)

    assert not any(r["event_id"] == "reply" for r in repository.rows("dialogue"))
    assert not any(r["event_id"] == "reply" for r in repository.rows("memory_turn_receipts"))
    for name in TABLES:
        assert rows(repository, name, "reply") == []


async def test_ledger_insert_failure_rolls_back_same_transaction(repository):
    await repository.put("tea", "我喜欢紫晶山茶")
    context = await prepare(repository, "reply", "紫晶山茶", turns=0)
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    with repository.store._connect() as conn:
        conn.execute(
            "CREATE TRIGGER deny_synthetic_reads BEFORE INSERT ON dialogue_memory_reads "
            "BEGIN SELECT RAISE(ABORT,'synthetic receipt fault'); END"
        )

    with pytest.raises(sqlite3.IntegrityError, match="synthetic receipt fault"):
        await commit(repository, "reply", context)

    assert not any(r["event_id"] == "reply" for r in repository.rows("dialogue"))
    assert not any(r["event_id"] == "reply" for r in repository.rows("memory_turn_receipts"))
    for name in TABLES:
        assert rows(repository, name, "reply") == []
    with repository.store._connect() as conn:
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize("retained_turns", [0, 6])
async def test_successful_reply_has_receipt_even_when_dialogue_is_not_retained(
    repository, retained_turns
):
    context = await prepare(repository, "reply", "你好", turns=0)
    await repository.memory.capture_reads(OWNER, PRIVATE, context)

    assert await commit(repository, "reply", context, turns=retained_turns)

    assert receipt(repository, "reply")["status"] == "recorded"
    assert bool(repository.rows("dialogue")) is bool(retained_turns)


async def test_contextless_adapter_does_not_claim_prepared_memories_were_used(repository):
    await repository.put("tea", "我喜欢紫晶山茶")
    context = await prepare(repository, "reply", "紫晶山茶", turns=0)
    assert context.memories
    await repository.memory.capture_reads(OWNER, PRIVATE, context, contextual=False)

    assert await commit(repository, "reply", context)

    assert receipt(repository, "reply")["status"] == "partial"
    assert rows(repository, "dialogue_memory_reads", "reply") == []
    assert rows(repository, "dialogue_history_reads", "reply") == []


async def test_uncaptured_context_is_not_falsely_marked_complete(repository):
    await repository.put("tea", "我喜欢紫晶山茶")
    context = await prepare(repository, "reply", "紫晶山茶", turns=0)

    assert await commit(repository, "reply", context)

    assert receipt(repository, "reply")["status"] == "partial"
    assert rows(repository, "dialogue_memory_reads", "reply") == []


@pytest.mark.parametrize(
    "field",
    ["persona_prompt", "social_prompt", "activity_prompt", "visual_prompt", "speech_prompt"],
)
async def test_untracked_auxiliary_inputs_make_coverage_explicitly_partial(repository, field):
    context = await prepare(repository, "reply", "你好", turns=0)
    setattr(context, field, "合成的辅助输入，不伪造来源版本。")
    await repository.memory.capture_reads(OWNER, PRIVATE, context)

    assert await commit(repository, "reply", context)

    header = receipt(repository, "reply")
    assert header["status"] == "partial"
    assert json.loads(header["coverage"])
    assert "合成的辅助输入" not in header["coverage"]


@pytest.mark.parametrize("action", ["delete", "source_failed", "change"])
async def test_source_or_permission_changes_after_capture_abort_commit(repository, action):
    memory_id = await repository.put("tea", "我喜欢紫晶山茶")
    context = await prepare(repository, "reply", "紫晶山茶", turns=0)
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    if action == "delete":
        assert await repository.memory.delete(OWNER, PRIVATE, memory_id)
    elif action == "source_failed":
        # Normal _finish only completes processing requests; this is the same
        # synthetic raw invalidation boundary used by the preserved D2 probe.
        with repository.store._connect() as conn:
            conn.execute("UPDATE events SET status='failed' WHERE id='tea'")
    else:
        await repository.put("changed", "我现在喜欢喝咖啡")

    assert not await commit(repository, "reply", context)

    for name in TABLES:
        assert rows(repository, name, "reply") == []
    assert not any(r["event_id"] == "reply" for r in repository.rows("dialogue"))


async def test_actor_and_scene_isolation_applies_to_receipt_memory_reads(repository):
    await repository.put("secret", "我喜欢秘密紫晶山茶")
    await repository.put("other", "我喜欢秘密蓝莓茶", owner=OTHER, scope=PRIVATE)
    context = await prepare(repository, "group-reply", "喜好", scope=GROUP, turns=0)
    assert not context.memories
    await repository.memory.capture_reads(OWNER, GROUP, context)

    assert await commit(repository, "group-reply", context, scope=GROUP)

    assert rows(repository, "dialogue_memory_reads", "group-reply") == []
    header = receipt(repository, "group-reply")
    assert (header["owner"], header["scope"]) == (OWNER, GROUP)
    with pytest.raises(MemoryContextChanged):
        await repository.memory.capture_reads(OTHER, GROUP, context)


async def test_receipt_metadata_does_not_copy_private_prompt_response_or_paths(repository):
    secret = "我保管不能复制的紫晶山茶私人资料"
    await repository.put("secret", secret, key="private-material")
    context = await prepare(repository, "reply", "紫晶山茶", turns=0)
    await repository.memory.capture_reads(OWNER, PRIVATE, context)

    assert await commit(
        repository,
        "reply",
        context,
        prompt="私密问题 /private/audio.wav",
        reply="私密回复 api_key=synthetic-secret",
    )

    data = json.dumps(
        {table: rows(repository, table, "reply") for table in TABLES}, ensure_ascii=False
    )
    for private in (secret, "私密问题", "私密回复", "/private/audio.wav", "synthetic-secret"):
        assert private not in data


async def test_read_capture_and_commit_do_not_replay_social_persona_or_goal_state(repository):
    await repository.put("tea", "我喜欢紫晶山茶")
    protected = (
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
    context = await prepare(repository, "reply", "紫晶山茶", turns=0)
    await repository.memory.capture_reads(OWNER, PRIVATE, context)

    assert await commit(repository, "reply", context)

    assert {name: repository.rows(name) for name in protected} == before


async def test_receipts_and_known_history_dependencies_survive_restart(repository):
    memory_id = await repository.put("tea", "我喜欢紫晶山茶")
    context = await prepare(repository, "reply-a", "紫晶山茶", turns=0)
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    assert await commit(repository, "reply-a", context)
    before = {name: repository.rows(name) for name in TABLES}

    repository.run = repository.store._initialize({})
    repository.memory = MemoryStore(repository.store)
    context = await prepare(repository, "reply-b", "继续", turns=6)
    assert context.history
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    assert await commit(repository, "reply-b", context)

    for name, entries in before.items():
        assert all(entry in repository.rows(name) for entry in entries)
    assert any(
        r["memory_id"] == memory_id and r["role"] == "inherited"
        for r in rows(repository, "dialogue_memory_reads", "reply-b")
    )
