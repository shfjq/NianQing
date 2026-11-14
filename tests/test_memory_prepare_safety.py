"""M3-A2-A automatic recall safety over synthetic local SQLite only."""

import json
from unittest.mock import AsyncMock

import pytest
from test_memory_versions import GROUP, OWNER, PRIVATE, Repository

from nianqing.config import Settings
from nianqing.memory import tokenize
from nianqing.memory_versions import before_update, capture
from nianqing.service import ChatService
from nianqing.storage import Storage

OTHER = "qq:prepare-other"
SECRET = "紫晶山茶"


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "prepare-safety.sqlite3")


@pytest.fixture
async def chat(tmp_path):
    service = ChatService(Settings(autonomy_enabled=False), Storage(tmp_path / "chat.sqlite3"))
    await service.start()
    try:
        yield service
    finally:
        await service.close()


def rows(store, table):
    with store._connect() as conn:
        return [dict(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]


def invalidate_source(store, event_id, reason):
    """Simulate a source being rejected without using a privacy epoch update."""
    with store._connect() as conn:
        if reason == "actor":
            conn.execute("UPDATE events SET actor=? WHERE id=?", (OTHER, event_id))
        elif reason == "scope":
            conn.execute("UPDATE events SET scope='group:forged' WHERE id=?", (event_id,))
        elif reason == "old_processing":
            conn.execute(
                "INSERT OR IGNORE INTO runtime_state(id,run_id,last_seen_at) "
                "SELECT 1,id,started_at FROM runs ORDER BY started_at DESC LIMIT 1"
            )
            conn.execute(
                "INSERT INTO runs VALUES('old-prepare-run','2026-01-01T00:00:00+00:00',NULL)"
            )
            conn.execute(
                "UPDATE events SET status='processing',run_id='old-prepare-run' WHERE id=?",
                (event_id,),
            )
        else:
            conn.execute("UPDATE events SET status=? WHERE id=?", (reason, event_id))


def alter_head(repository, memory_id, field, value):
    with repository.store._connect() as conn:
        conn.execute(
            f"UPDATE memory_revisions SET {field}=? WHERE id="
            "(SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?)",
            (value, memory_id),
        )


def ids(context):
    return {row["id"] for row in context.memories}


async def dialogue(repository, identifier, prompt, response, *, owner=OWNER, scope=PRIVATE):
    repository.source(identifier, owner=owner, scope=scope)
    context = await repository.memory.prepare(owner, scope, prompt)
    assert await repository.memory.commit_turn(
        owner, scope, identifier, prompt, response, [], context.epoch
    )


async def say(chat, event_id, prompt, **kwargs):
    return await chat.respond(
        event_id=event_id,
        actor=OWNER,
        scope=PRIVATE,
        prompt=prompt,
        generate_contextual=kwargs.pop("generate_contextual", AsyncMock(return_value="收到。")),
        **kwargs,
    )


def derived_state(store):
    return {
        table: rows(store, table)
        for table in (
            "memories",
            "memory_revisions",
            "memory_revision_provenance",
            "memory_links",
            "memory_fts",
            "memory_turn_receipts",
            "memory_write_receipts",
            "dialogue",
            "social_events",
            "relationship_consents",
            "persona",
            "persona_history",
            "goals",
            "goal_history",
            "activities",
            "activity_decisions",
            "activity_triggers",
        )
    }


async def test_valid_current_fact_recalls_exact_stored_content(repository):
    memory_id = await repository.put("tea", "我喜欢喝" + SECRET, confidence=0.43)
    context = await repository.memory.prepare(OWNER, PRIVATE, SECRET)
    assert ids(context) == {memory_id}
    assert context.memories[0]["source_event"] == "tea"
    assert context.memories[0]["confidence"] == 0.43
    assert "我喜欢喝" + SECRET in context.memory_prompt
    assert await repository.memory.context_valid(OWNER, PRIVATE, context)


@pytest.mark.parametrize(
    "reason", ["failed", "model_failed", "interrupted", "old_processing", "actor", "scope"]
)
async def test_invalid_source_never_enters_automatic_recall(repository, reason):
    memory_id = await repository.put("tea", "我喜欢喝" + SECRET)
    before = await repository.memory.prepare(OWNER, PRIVATE, SECRET)
    assert memory_id in ids(before)
    invalidate_source(repository.store, "tea", reason)
    after = await repository.memory.prepare(OWNER, PRIVATE, SECRET)
    assert after.epoch == before.epoch
    assert after.memories == []
    assert SECRET not in after.memory_prompt
    assert not await repository.memory.context_valid(OWNER, PRIVATE, before)


@pytest.mark.parametrize("query", ["量子纠缠", "", "？"])
async def test_no_keyword_match_returns_empty_instead_of_recent_facts(repository, query):
    await repository.put("tea", "我喜欢喝" + SECRET)
    context = await repository.memory.prepare(OWNER, PRIVATE, query)
    assert context.memories == []
    assert SECRET not in context.memory_prompt


@pytest.mark.parametrize(
    ("text", "key", "query"),
    [("我喜欢靛蓝色", "preference:颜色", "颜色？"), ("我喜欢喝山茶", "preference:饮品", "饮品？")],
)
async def test_short_question_recalls_existing_slot_key(repository, text, key, query):
    memory_id = await repository.put("preference", text, key=key)
    assert ids(await repository.memory.prepare(OWNER, PRIVATE, query)) == {memory_id}


async def test_current_shared_fact_remains_legal_across_scopes_until_revoked(repository):
    memory_id = await repository.put("tea", "我喜欢喝" + SECRET)
    assert await repository.memory.share(OWNER, PRIVATE, memory_id) == memory_id
    context = await repository.memory.prepare(OWNER, GROUP, SECRET)
    assert ids(context) == {memory_id}
    assert await repository.memory.context_valid(OWNER, GROUP, context)
    assert (await repository.memory.prepare(OTHER, GROUP, SECRET)).memories == []
    assert await repository.memory.share(OWNER, GROUP, memory_id, revoke=True) == memory_id
    assert (await repository.memory.prepare(OWNER, GROUP, SECRET)).memories == []
    assert not await repository.memory.context_valid(OWNER, GROUP, context)
    assert ids(await repository.memory.prepare(OWNER, PRIVATE, SECRET)) == {memory_id}


async def test_private_groups_and_same_name_people_do_not_cross_recall_boundaries(repository):
    private = await repository.put("private", "我喜欢" + SECRET, key="private")
    group = await repository.put("group", "我喜欢" + SECRET, key="group", scope=GROUP)
    other_group = await repository.put(
        "other-group", "我喜欢" + SECRET, key="other", scope="group:elsewhere"
    )
    own_name = await repository.put("own-name", "我叫小林", key="name", kind="person")
    other_name = await repository.put(
        "other-name", "我叫小林", key="name", kind="person", owner=OTHER
    )
    assert ids(await repository.memory.prepare(OWNER, PRIVATE, SECRET)) == {private}
    assert ids(await repository.memory.prepare(OWNER, GROUP, SECRET)) == {group}
    assert ids(await repository.memory.prepare(OWNER, "group:elsewhere", SECRET)) == {other_group}
    assert ids(await repository.memory.prepare(OWNER, PRIVATE, "小林")) == {own_name}
    assert ids(await repository.memory.prepare(OTHER, PRIVATE, "小林")) == {other_name}


@pytest.mark.parametrize("reason", ["failed", "actor", "scope", "old_processing"])
async def test_invalid_hard_dependency_blocks_summary_even_when_its_own_source_is_valid(
    repository, reason
):
    first = await repository.put("first", "我喜欢山茶", key="tea")
    second = await repository.put("second", "我喜欢天文", key="astronomy")
    summary = await repository.memory.summarize(OWNER, PRIVATE, [first, second])
    assert summary in ids(await repository.memory.prepare(OWNER, PRIVATE, "山茶 天文"))
    invalidate_source(repository.store, "second", reason)
    context = await repository.memory.prepare(OWNER, PRIVATE, "山茶 天文")
    assert summary not in ids(context)
    assert second not in ids(context)
    assert first in ids(context)
    assert "天文" not in context.memory_prompt


@pytest.mark.parametrize("fault", ["missing", "extra"])
async def test_summary_requires_the_exact_complete_version_dependency_set(repository, fault):
    first = await repository.put("first", "我喜欢山茶", key="tea")
    second = await repository.put("second", "我喜欢天文", key="astronomy")
    extra = await repository.put("extra", "我喜欢数学", key="math")
    summary = await repository.memory.summarize(OWNER, PRIVATE, [first, second])
    assert summary in ids(await repository.memory.prepare(OWNER, PRIVATE, "山茶 天文"))
    with repository.store._connect() as conn:
        head = conn.execute(
            "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?", (summary,)
        ).fetchone()[0]
        if fault == "missing":
            conn.execute("DELETE FROM memory_associations WHERE source_revision=?", (head,))
        else:
            from nianqing.memory_evidence import _link

            target = conn.execute(
                "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?", (extra,)
            ).fetchone()[0]
            _link(conn, head, "derived_from", target, evidence=target)
    assert summary not in ids(await repository.memory.prepare(OWNER, PRIVATE, "山茶 天文"))


@pytest.mark.parametrize("change", ["revised", "removed"])
async def test_history_source_set_and_exact_heads_are_frozen_without_an_epoch_change(
    repository, change
):
    memory_id = await repository.put("tea", "我喜欢山茶", key="tea")
    # Repository.put intentionally prunes dialogue (turns=0); install a
    # retained synthetic turn without replaying its already committed event.
    with repository.store._connect() as conn:
        conn.execute(
            "INSERT INTO dialogue VALUES(?,?,?,?,?,?)",
            ("tea", OWNER, PRIVATE, "我喜欢山茶", "记住了山茶", "2026-11-14T00:00:00+00:00"),
        )
    context = await repository.memory.prepare(OWNER, PRIVATE, "量子纠缠")
    assert context.history and not context.memories
    if change == "revised":
        repository.source("revised-source")
    with repository.store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if change == "removed":
            conn.execute("DELETE FROM memories WHERE id=?", (memory_id,))
        else:
            before_update(conn, memory_id)
            conn.execute(
                "UPDATE memories SET content=?,evidence=?,tokens=?,source_event='revised-source' "
                "WHERE id=?",
                ("我喜欢数学", "我喜欢数学", tokenize("我喜欢数学"), memory_id),
            )
            capture(conn, memory_id, writer="memory.commit_turn", source_kind="user_direct")
    assert not await repository.memory.context_valid(OWNER, PRIVATE, context)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("status", "corrected"),
        ("status", "retracted"),
        ("content", "被篡改的旧内容"),
        ("evidence", "被篡改的证据"),
        ("owner_snapshot", OTHER),
        ("origin_scope_snapshot", GROUP),
        ("scope_at_capture", GROUP),
    ],
)
async def test_invalid_current_head_never_recalls_legacy_row(repository, field, value):
    memory_id = await repository.put("tea", "我喜欢喝" + SECRET)
    before = await repository.memory.prepare(OWNER, PRIVATE, SECRET)
    alter_head(repository, memory_id, field, value)
    context = await repository.memory.prepare(OWNER, PRIVATE, SECRET)
    assert context.epoch == before.epoch
    assert context.memories == []
    assert SECRET not in context.memory_prompt
    assert not await repository.memory.context_valid(OWNER, PRIVATE, before)


@pytest.mark.parametrize("reason", ["actor", "failed", "head"])
async def test_invalid_top_ranked_rows_are_filtered_before_limit(repository, reason):
    blocked = []
    for index in range(9):
        blocked.append(
            await repository.put(
                f"blocked-{index}", "我喜欢" + "山茶 " * 20 + str(index), key=f"blocked:{index}"
            )
        )
    allowed = await repository.put("allowed", "我喜欢山茶和散步", key="allowed", confidence=0.31)
    for index, memory_id in enumerate(blocked):
        if reason == "head":
            alter_head(repository, memory_id, "status", "retracted")
        else:
            invalidate_source(repository.store, f"blocked-{index}", reason)
    context = await repository.memory.prepare(OWNER, PRIVATE, "山茶", limit=1)
    assert ids(context) == {allowed}
    assert context.memories[0]["confidence"] == 0.31


async def test_deleted_memory_and_its_summaries_never_resurrect_after_restart(repository):
    memory_id = await repository.put("tea", "我喜欢喝" + SECRET)
    person = await repository.put("name", "我叫小林", key="name", kind="person")
    summary = await repository.memory.summarize(OWNER, PRIVATE, [memory_id, person])
    assert await repository.memory.delete(OWNER, PRIVATE, memory_id)
    for current in (repository, Repository(repository.store.path)):
        context = await current.memory.prepare(OWNER, PRIVATE, SECRET)
        assert context.memories == []
        assert SECRET not in context.memory_prompt + str(context.history)
        assert not {memory_id, summary} & {row["id"] for row in current.rows("memories")}


async def test_restart_keeps_valid_recall_without_reviving_failed_sources(repository):
    valid = await repository.put("valid", "我喜欢山茶", key="valid")
    await repository.put("invalid", "我喜欢山茶和" + SECRET, key="invalid")
    invalidate_source(repository.store, "invalid", "failed")
    restarted = Repository(repository.store.path)
    assert ids(await restarted.memory.prepare(OWNER, PRIVATE, "山茶")) == {valid}


@pytest.mark.parametrize("reason", ["failed", "interrupted", "actor", "scope", "old_processing"])
async def test_history_requires_a_usable_matching_source_event(repository, reason):
    await dialogue(repository, "dialogue", "谈谈" + SECRET, "记住了" + SECRET)
    before = await repository.memory.prepare(OWNER, PRIVATE, "量子纠缠")
    assert SECRET in str(before.history)
    invalidate_source(repository.store, "dialogue", reason)
    after = await repository.memory.prepare(OWNER, PRIVATE, "量子纠缠")
    assert after.epoch == before.epoch
    assert after.history == []
    assert not await repository.memory.context_valid(OWNER, PRIVATE, before)


async def test_invalid_recent_history_does_not_hide_valid_history_before_turn_limit(repository):
    await dialogue(repository, "valid-dialogue", "有效的旧问题", "有效的旧回答")
    await dialogue(repository, "invalid-dialogue", SECRET, SECRET)
    invalidate_source(repository.store, "invalid-dialogue", "failed")
    context = await repository.memory.prepare(OWNER, PRIVATE, "量子纠缠", turns=1)
    assert context.history == [
        {"role": "user", "content": "有效的旧问题"},
        {"role": "assistant", "content": "有效的旧回答"},
    ]


async def test_history_is_scoped_and_failed_history_stays_hidden_after_restart(repository):
    await dialogue(repository, "private-dialogue", SECRET, SECRET)
    await dialogue(repository, "group-dialogue", "群中问题", "群中回答", scope=GROUP)
    await dialogue(repository, "other-dialogue", "另一人的问题", "另一人的回答", owner=OTHER)
    assert SECRET not in str((await repository.memory.prepare(OWNER, GROUP, "量子纠缠")).history)
    assert SECRET not in str((await repository.memory.prepare(OTHER, PRIVATE, "量子纠缠")).history)
    invalidate_source(repository.store, "private-dialogue", "failed")
    restarted = Repository(repository.store.path)
    assert (await restarted.memory.prepare(OWNER, PRIVATE, "量子纠缠")).history == []


async def test_context_validation_binds_history_content_and_authenticated_scene(repository):
    await dialogue(repository, "dialogue", "原始问题", "原始回答")
    context = await repository.memory.prepare(OWNER, PRIVATE, "量子纠缠")
    assert await repository.memory.context_valid(OWNER, PRIVATE, context)
    assert not await repository.memory.context_valid(OTHER, PRIVATE, context)
    assert not await repository.memory.context_valid(OWNER, GROUP, context)
    with repository.store._connect() as conn:
        conn.execute("UPDATE dialogue SET response='被修改的回答' WHERE event_id='dialogue'")
    assert not await repository.memory.context_valid(OWNER, PRIVATE, context)


async def test_context_validation_detects_settings_changes(chat):
    await say(chat, "seed", "我喜欢喝" + SECRET)
    context = await chat.memory.prepare(OWNER, PRIVATE, SECRET)
    assert await chat.memory.context_valid(OWNER, PRIVATE, context)
    chat.settings.automatic_extraction = False
    assert not await chat.memory.context_valid(OWNER, PRIVATE, context)


@pytest.mark.parametrize("hook", ["social", "visual"])
async def test_source_status_race_before_model_blocks_generation_and_all_derived_writes(
    chat, monkeypatch, hook
):
    await say(chat, "seed", "我喜欢喝" + SECRET)
    initial_epoch = (await chat.memory.prepare(OWNER, PRIVATE, SECRET)).epoch
    before = derived_state(chat.store)
    generate, extract = (
        AsyncMock(return_value="你的饮品是" + SECRET),
        AsyncMock(return_value='{"memories": []}'),
    )

    async def invalidate(*args):
        invalidate_source(chat.store, "seed", "failed")
        return "" if hook == "social" else None

    kwargs = {}
    if hook == "social":
        monkeypatch.setattr(chat.social, "preview", invalidate)
    else:
        kwargs["inspect_visual"] = invalidate
    result = await say(
        chat,
        "race",
        "谢谢你，请回忆我的饮品",
        generate_contextual=generate,
        extract=extract,
        **kwargs,
    )
    assert SECRET not in result
    generate.assert_not_awaited()
    extract.assert_not_awaited()
    assert (await chat.memory.prepare(OWNER, PRIVATE, SECRET)).epoch == initial_epoch
    assert derived_state(chat.store) == before
    assert (
        next(row for row in rows(chat.store, "events") if row["id"] == "race")["status"]
        != "generated"
    )


async def test_source_status_race_during_model_withholds_reply_and_skips_extractor_and_commit(chat):
    await say(chat, "seed", "我喜欢喝" + SECRET)
    initial_epoch = (await chat.memory.prepare(OWNER, PRIVATE, SECRET)).epoch
    before = derived_state(chat.store)
    extract = AsyncMock(return_value=json.dumps({"memories": []}))

    async def generate(context):
        assert SECRET in context.memory_prompt
        invalidate_source(chat.store, "seed", "interrupted")
        return "你喜欢喝" + SECRET

    result = await say(
        chat, "race", "谢谢你，请回忆我的饮品", generate_contextual=generate, extract=extract
    )
    assert SECRET not in result
    extract.assert_not_awaited()
    assert (await chat.memory.prepare(OWNER, PRIVATE, SECRET)).epoch == initial_epoch
    assert derived_state(chat.store) == before
    assert (
        next(row for row in rows(chat.store, "events") if row["id"] == "race")["status"]
        != "generated"
    )
