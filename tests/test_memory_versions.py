"""M1-B1 automatic history against real SQLite; no model or QQ service is used."""

from datetime import UTC, datetime

import pytest

from nianqing.memory import MemoryDraft, MemoryStore, tokenize
from nianqing.social import SocialService
from nianqing.storage import Storage

OWNER, PRIVATE, GROUP = "qq:versions", "private:versions", "group:versions"


class Repository:
    def __init__(self, path):
        self.store = Storage(path)
        self.run = self.store._initialize({})
        self.memory = MemoryStore(self.store)

    def source(self, identifier, *, owner=OWNER, scope=PRIVATE):
        self.store._claim(identifier, scope, owner, self.run)
        self.store._finish(identifier, "generated", "synthetic_fixture")
        return identifier

    async def put(
        self,
        identifier,
        text,
        *,
        key="preference:饮品",
        owner=OWNER,
        scope=PRIVATE,
        confidence=0.7,
        kind="fact",
        on_commit=None,
    ):
        self.source(identifier, owner=owner, scope=scope)
        epoch = (await self.memory.prepare(owner, scope, text)).epoch
        result = await self.memory.commit_turn(
            owner,
            scope,
            identifier,
            text,
            "收到",
            [MemoryDraft(kind=kind, key=key, content=text, evidence=text, confidence=confidence)],
            epoch,
            turns=0,
            on_commit=on_commit,
        )
        assert result
        return next(row for row in await self.memory.list(owner, scope) if row["key"] == key)["id"]

    async def correct(self, identifier, memory_id, text):
        self.source(identifier)
        return await self.memory.correct(OWNER, PRIVATE, memory_id, text, identifier, text)

    def rows(self, name):
        with self.store._connect() as conn:
            return [dict(row) for row in conn.execute(f"SELECT * FROM {name}")]

    def revisions(self, memory_id):
        with self.store._connect() as conn:
            return [
                dict(row)
                for row in conn.execute(
                    "SELECT r.*,p.source_kind,p.write_kind,p.writer FROM memory_revisions r "
                    "JOIN memory_revision_provenance p ON p.revision_id=r.id "
                    "WHERE r.memory_id=? ORDER BY r.revision_no",
                    (memory_id,),
                )
            ]


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "versions.sqlite3")


async def test_new_memory_has_current_head_and_explicit_source(repository):
    memory_id = await repository.put("first", "我喜欢喝茶")
    (revision,) = repository.revisions(memory_id)
    assert revision["revision_no"] == 1 and revision["previous_revision_id"] is None
    assert revision["status"] == "current"
    assert revision["source_event"] == "first"
    assert revision["source_kind"] == "user_direct" and revision["write_kind"] == "initial"
    assert revision["epistemic"] == "reported" and revision["confidence"] == 0.7
    assert revision["owner_snapshot"] == OWNER
    assert revision["scope_at_capture"] == revision["origin_scope_snapshot"] == PRIVATE
    (meta,) = repository.rows("memory_v2_meta")
    assert meta["current_revision_id"] == revision["id"]
    assert meta["capture_state"] == "versioned"


async def test_real_content_update_preserves_id_and_old_version(repository):
    memory_id = await repository.put("before", "我喜欢喝茶")
    assert await repository.put("after", "我喜欢喝咖啡") == memory_id
    old, current = repository.revisions(memory_id)
    assert old["content"] == "我喜欢喝茶" and old["status"] == "superseded"
    assert current["content"] == "我喜欢喝咖啡" and current["status"] == "current"
    assert current["previous_revision_id"] == old["id"] and current["revision_no"] == 2
    assert current["write_kind"] == "update"
    assert len(repository.rows("memories")) == 1
    context = await repository.memory.prepare(OWNER, PRIVATE, "茶和咖啡")
    assert "我喜欢喝咖啡" in context.memory_prompt
    assert "我喜欢喝茶" not in context.memory_prompt
    assert all("喜欢 喝 茶" not in row["tokens"] for row in repository.rows("memory_fts"))


async def test_explicit_correction_marks_old_revision_corrected(repository):
    memory_id = await repository.put("before", "我喜欢喝茶")
    assert await repository.correct("correction", memory_id, "我只喜欢白开水")
    old, current = repository.revisions(memory_id)
    assert old["status"] == "corrected"
    assert current["change_kind"] == "fact_correction"
    assert current["write_kind"] == "correction" and current["source_event"] == "correction"
    assert (await repository.memory.list(OWNER, PRIVATE))[0]["id"] == memory_id


async def test_same_statement_never_adds_versions_or_raises_confidence(repository):
    memory_id = await repository.put("first", "我喜欢喝茶", confidence=0.4)
    for identifier in ("repeat-a", "repeat-b"):
        assert await repository.put(identifier, "我喜欢喝茶", confidence=1.0) == memory_id
    (revision,) = repository.revisions(memory_id)
    assert revision["confidence"] == 0.4 and revision["source_event"] == "first"
    assert (await repository.memory.list(OWNER, PRIVATE))[0]["confidence"] == 0.4


async def test_older_event_replay_never_rolls_current_value_back(repository):
    memory_id = await repository.put("first", "我喜欢喝茶")
    await repository.put("later", "我喜欢喝咖啡")
    assert await repository.put("first", "我喜欢喝茶") == memory_id
    old, current = repository.revisions(memory_id)
    assert old["source_event"] == "first" and current["source_event"] == "later"
    assert (await repository.memory.list(OWNER, PRIVATE))[0]["content"] == "我喜欢喝咖啡"


async def test_replayed_correction_is_idempotent_even_after_later_update(repository):
    memory_id = await repository.put("first", "我喜欢喝茶")
    assert await repository.correct("correction", memory_id, "我只喜欢白开水")
    await repository.put("later", "我喜欢喝咖啡")
    before = repository.revisions(memory_id)
    assert await repository.correct("correction", memory_id, "我只喜欢白开水")
    assert repository.revisions(memory_id) == before
    assert (await repository.memory.list(OWNER, PRIVATE))[0]["content"] == "我喜欢喝咖啡"


async def test_repeated_equal_correction_does_not_create_history(repository):
    memory_id = await repository.put("first", "我喜欢喝茶")
    before = repository.revisions(memory_id)
    assert await repository.correct("equal", memory_id, "我喜欢喝茶")
    assert repository.revisions(memory_id) == before


@pytest.mark.parametrize(
    ("statement", "source_kind"),
    [
        ("我喜欢喝茶", "user_direct"),
        ("他说小林喜欢喝茶", "third_party"),
        ("也许小林喜欢喝茶", "unconfirmed"),
    ],
)
async def test_source_type_keeps_report_and_uncertainty_distinct(
    repository, statement, source_kind
):
    repository.source("source")
    epoch = (await repository.memory.prepare(OWNER, PRIVATE, statement)).epoch
    assert await repository.memory.commit_turn(
        OWNER,
        PRIVATE,
        "source",
        statement,
        "收到",
        [MemoryDraft(key="preference:饮品", content=statement, evidence=statement, confidence=0.7)],
        epoch,
        turns=0,
    )
    (stored,) = await repository.memory.list(OWNER, PRIVATE)
    (revision,) = repository.revisions(stored["id"])
    assert revision["source_kind"] == source_kind
    if source_kind == "user_direct":
        assert revision["confidence"] == 0.7 and revision["epistemic"] == "reported"
    else:
        assert stored["key"].startswith("claim:")
        assert revision["confidence"] <= 0.6 and revision["epistemic"] == "inferred"
        assert (await repository.memory.prepare(OWNER, PRIVATE, "饮品")).memories == []


async def test_unknown_real_event_and_assertion_times_are_not_fabricated(repository):
    memory_id = await repository.put("reported-now", "我以前喜欢喝茶")
    await repository.put("changed-now", "我现在喜欢喝咖啡")
    events = {row["id"]: row for row in repository.rows("events")}
    for revision in repository.revisions(memory_id):
        for field in (
            "event_time_start",
            "event_time_end",
            "asserted_at",
            "valid_from",
            "valid_to",
        ):
            assert revision[field] is None
        assert revision["event_time_precision"] == revision["event_time_basis"] == "unknown"
        assert datetime.fromisoformat(revision["received_at"]) == datetime.fromisoformat(
            events[revision["source_event"]]["created_at"]
        )
        recorded = datetime.fromisoformat(revision["recorded_at"])
        assert recorded.utcoffset() == datetime.now(UTC).utcoffset()
    assert repository.revisions(memory_id)[1]["revised_at"] is not None


async def test_summary_versions_keep_all_dependencies_and_no_invented_fact_time(repository):
    first = await repository.put("first", "我喜欢喝茶")
    second = await repository.put("second", "我叫小林", key="name", kind="person")
    summary = await repository.memory.summarize(OWNER, PRIVATE, [first, second])
    (revision,) = repository.revisions(summary)
    assert revision["source_kind"] == "unconfirmed"
    assert revision["asserted_at"] is None and revision["event_time_start"] is None
    assert revision["confidence"] == 0.7
    assert {
        row["source_id"] for row in repository.rows("memory_links") if row["derived_id"] == summary
    } == {first, second}
    assert await repository.memory.summarize(OWNER, PRIVATE, [second, first]) == summary
    assert len(repository.revisions(summary)) == 1


async def test_privacy_deletion_removes_every_revision_and_derived_history(repository):
    first = await repository.put("first", "我喜欢秘密紫色饮料")
    await repository.put("updated", "我喜欢秘密粉色饮料")
    second = await repository.put("person", "我叫小林", key="name", kind="person")
    summary = await repository.memory.summarize(OWNER, PRIVATE, [first, second])
    assert len(repository.revisions(first)) == 2 and repository.revisions(summary)
    removed_revision_ids = {
        row["id"] for row in repository.revisions(first) + repository.revisions(summary)
    }
    assert await repository.memory.delete(OWNER, PRIVATE, first)
    assert repository.revisions(first) == repository.revisions(summary) == []
    assert not removed_revision_ids & {
        row["revision_id"] for row in repository.rows("memory_revision_provenance")
    }
    assert not {first, summary} & {row["memory_id"] for row in repository.rows("memory_fts")}
    context = await repository.memory.prepare(OWNER, PRIVATE, "秘密饮料")
    assert "秘密" not in context.memory_prompt
    assert repository.rows("dialogue") == []


async def test_share_does_not_add_fact_version_or_regrant_old_history(repository):
    memory_id = await repository.put("secret", "我喜欢秘密紫色饮料")
    await repository.put("current", "我喜欢喝茶")
    before = repository.revisions(memory_id)
    assert await repository.memory.share(OWNER, PRIVATE, memory_id) == memory_id
    shared = await repository.memory.prepare(OWNER, GROUP, "喜好")
    assert "我喜欢喝茶" in shared.memory_prompt and "秘密" not in shared.memory_prompt
    assert len(repository.revisions(memory_id)) == len(before)
    assert all(row["scope_at_capture"] == PRIVATE for row in repository.revisions(memory_id))
    assert await repository.memory.share(OWNER, GROUP, memory_id, revoke=True) == memory_id
    assert repository.revisions(memory_id) == before
    context = await repository.memory.prepare(OWNER, GROUP, "秘密 茶")
    assert context.memories == [] and context.history == []
    # A normal restart must accept the frozen capture ACL after share/revocation.
    repository.store._initialize({})


@pytest.mark.parametrize("scope", [GROUP, "group:other"])
async def test_history_never_bypasses_current_scope_or_owner(repository, scope):
    memory_id = await repository.put("secret", "我喜欢私聊秘密紫色饮料")
    await repository.put("updated", "我喜欢私聊秘密粉色饮料")
    assert len(repository.revisions(memory_id)) == 2
    assert await repository.memory.list(OWNER, scope) == []
    assert (await repository.memory.prepare(OWNER, scope, "秘密饮料")).memories == []
    assert (await repository.memory.prepare("qq:other", PRIVATE, "秘密饮料")).memories == []
    assert not await repository.memory.delete(OWNER, scope, memory_id)
    assert not await repository.memory.correct(OWNER, scope, memory_id, "越权", "missing", "越权")


async def test_distinct_groups_share_identity_but_not_history(repository):
    private = await repository.put("private", "我喜欢喝茶")
    group = await repository.put("group", "我喜欢喝咖啡", scope=GROUP)
    await repository.put("group-update", "我喜欢喝牛奶", scope=GROUP)
    assert private != group and len(repository.rows("persons")) == 1
    assert {row["owner_snapshot"] for row in repository.rows("memory_revisions")} == {OWNER}
    private_context = await repository.memory.prepare(OWNER, PRIVATE, "喜好")
    group_context = await repository.memory.prepare(OWNER, GROUP, "喜好")
    assert (
        "咖啡" not in private_context.memory_prompt and "牛奶" not in private_context.memory_prompt
    )
    assert "喝茶" not in group_context.memory_prompt and "咖啡" not in group_context.memory_prompt


async def test_restart_keeps_all_versions_without_replaying_social_events(repository):
    memory_id = await repository.put("first", "我喜欢喝茶")
    await repository.put("second", "我喜欢喝咖啡")
    before = repository.revisions(memory_id)
    restarted = Repository(repository.store.path)
    assert restarted.revisions(memory_id) == before
    assert "咖啡" in (await restarted.memory.prepare(OWNER, PRIVATE, "饮品")).memory_prompt
    assert restarted.rows("social_events") == []


async def test_correction_withdraws_social_evidence_once_without_reapplying_it(repository):
    text = "谢谢你一直认真听我说话"
    social = SocialService(repository.store)

    def apply(conn):
        source = conn.execute("SELECT id FROM memories WHERE source_event='social'").fetchone()[0]
        social.apply(
            conn,
            "social",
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
            source,
        )

    memory_id = await repository.put(
        "social", text, key="social:test", kind="recent_event", on_commit=apply
    )
    assert len(repository.rows("social_events")) == 1
    assert await repository.correct("correction", memory_id, "这条感谢消息属于误发")
    before = repository.rows("social_events")
    assert len(before) == 1 and before[0]["active"] == 0
    assert await repository.correct("correction", memory_id, "这条感谢消息属于误发")
    assert repository.rows("social_events") == before
    assert len(repository.revisions(memory_id)) == 2


async def test_capture_failure_rolls_back_current_value_and_derived_deletion(
    repository, monkeypatch
):
    from nianqing import memory as memory_module

    first = await repository.put("first", "我喜欢喝茶")
    second = await repository.put("second", "我叫小林", key="name", kind="person")
    summary = await repository.memory.summarize(OWNER, PRIVATE, [first, second])
    before = {
        name: repository.rows(name)
        for name in (
            "memories",
            "memory_revisions",
            "memory_revision_provenance",
            "memory_links",
            "memory_v2_meta",
        )
    }

    def fail(*args, **kwargs):
        raise RuntimeError("synthetic-capture-failure")

    monkeypatch.setattr(memory_module, "capture", fail)
    with pytest.raises(RuntimeError, match="synthetic-capture-failure"):
        await repository.put("failed-update", "我喜欢喝咖啡")
    for name, expected in before.items():
        assert repository.rows(name) == expected
    assert summary in {row["id"] for row in repository.rows("memories")}


async def test_inferred_capture_remains_inferred_and_is_not_current_fact_recall(repository):
    from nianqing.memory_versions import capture

    event_id = repository.source("synthetic-vision")
    with repository.store._connect() as conn:
        conn.execute("INSERT INTO persons VALUES(?,?)", (OWNER, datetime.now(UTC).isoformat()))
        at = conn.execute("SELECT created_at FROM events WHERE id=?", (event_id,)).fetchone()[0]
        conn.execute(
            "INSERT INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "inferred",
                OWNER,
                PRIVATE,
                PRIVATE,
                "context",
                "vision:test",
                "可能是小林的猫",
                "视觉模型候选",
                event_id,
                0.4,
                "inferred",
                at,
                at,
                tokenize("可能是小林的猫"),
            ),
        )
        capture(conn, "inferred", writer="test_vision", source_kind="ai_inference")
    (revision,) = repository.revisions("inferred")
    assert revision["epistemic"] == "inferred" and revision["source_kind"] == "ai_inference"
    assert revision["confidence"] == 0.4
    assert (await repository.memory.prepare(OWNER, PRIVATE, "猫")).memories == []
    assert not {row["source_kind"] for row in repository.revisions("inferred")} & {
        "user_direct",
        "system_observation",
    }


async def test_replaying_previously_repeated_statement_does_not_revert_later_value(repository):
    memory_id = await repository.put("first", "我喜欢喝茶")
    assert await repository.put("no-version-repeat", "我喜欢喝茶") == memory_id
    assert len(repository.revisions(memory_id)) == 1
    await repository.put("later", "我喜欢喝咖啡")
    before = repository.revisions(memory_id)
    assert await repository.put("no-version-repeat", "我喜欢喝茶") == memory_id
    assert repository.revisions(memory_id) == before
    assert (await repository.memory.list(OWNER, PRIVATE))[0]["content"] == "我喜欢喝咖啡"


async def test_replayed_equal_correction_does_not_revert_later_value(repository):
    memory_id = await repository.put("first", "我喜欢喝茶")
    assert await repository.correct("equal-no-version", memory_id, "我喜欢喝茶")
    assert len(repository.revisions(memory_id)) == 1
    await repository.put("later", "我喜欢喝咖啡")
    before = repository.revisions(memory_id)
    assert await repository.correct("equal-no-version", memory_id, "我喜欢喝茶")
    assert repository.revisions(memory_id) == before
    assert (await repository.memory.list(OWNER, PRIVATE))[0]["content"] == "我喜欢喝咖啡"


async def test_replayed_turn_cannot_restore_cleared_dialogue_or_repeat_callback(repository):
    first_text = "我喜欢喝茶"
    repository.source("first-with-dialogue")
    epoch = (await repository.memory.prepare(OWNER, PRIVATE, first_text)).epoch
    assert await repository.memory.commit_turn(
        OWNER,
        PRIVATE,
        "first-with-dialogue",
        first_text,
        "关于茶的旧回复",
        [MemoryDraft(key="preference:饮品", content=first_text, evidence=first_text)],
        epoch,
        turns=6,
    )
    assert repository.rows("dialogue")
    memory_id = await repository.put("later", "我喜欢喝咖啡")
    assert repository.rows("dialogue") == []
    before = repository.revisions(memory_id)

    def must_not_run(conn):
        pytest.fail("An already committed turn must not replay its callback")

    new_epoch = (await repository.memory.prepare(OWNER, PRIVATE, first_text)).epoch
    assert await repository.memory.commit_turn(
        OWNER,
        PRIVATE,
        "first-with-dialogue",
        first_text,
        "MAGENTA已清理旧回复不可重新进入上下文",
        [MemoryDraft(key="preference:饮品", content=first_text, evidence=first_text)],
        new_epoch,
        turns=6,
        on_commit=must_not_run,
    )
    assert repository.revisions(memory_id) == before
    assert repository.rows("dialogue") == []
    assert "MAGENTA" not in str((await repository.memory.prepare(OWNER, PRIVATE, "饮品")).history)
