"""M1-A compatibility using an actual frozen schema-6 Storage implementation.

All databases are synthetic and temporary. No user database or external service
is used. Schema fixtures are not produced by lowering a newer user_version.
"""

import importlib.util
import json
import shutil
import sqlite3
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from nianqing import memory_v2
from nianqing.config import Settings
from nianqing.goals import GoalDraft
from nianqing.memory import MemoryDraft, MemoryStore, rule_extract, tokenize
from nianqing.service import ChatService
from nianqing.storage import Storage

_fixture_path = Path(__file__).parent / "fixtures" / "storage_schema6.py"
_spec = importlib.util.spec_from_file_location("nianqing_test_schema6", _fixture_path)
_legacy_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_legacy_module)
LegacyStorage = _legacy_module.Storage
OWNER, PRIVATE, GROUP = "qq:legacy-person", "private:legacy", "group:A"
CORE_TABLES = (
    "memories",
    "persons",
    "memory_links",
    "persona",
    "persona_history",
    "social_events",
    "relationship_consents",
    "goals",
    "goal_history",
    "qq_contacts",
    "qq_operations",
    "qq_inbound",
    "qq_requests",
    "memory_epochs",
)


def rows(path, table):
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]


def db_version(path):
    with sqlite3.connect(path) as conn:
        return conn.execute("PRAGMA user_version").fetchone()[0]


def schema_names(path):
    with sqlite3.connect(path) as conn:
        return {row[0] for row in conn.execute("SELECT name FROM sqlite_master")}


def snapshot(path):
    return {name: rows(path, name) for name in CORE_TABLES}


@pytest.fixture
async def old_database(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    old = LegacyStorage(path)
    from tests.fixtures.writers_before_m4b5 import (
        LegacyGoalService,
        LegacyMemoryStore,
        LegacySocialService,
    )

    chat = ChatService(Settings(), old)
    chat.memory = LegacyMemoryStore(old, chat.settings)
    chat.goals = LegacyGoalService(old)
    chat.social = LegacySocialService(old)
    await chat.start()

    async def turn(identifier, text, scope=PRIVATE):
        from nianqing.appraisal import rule_appraise

        # Build genuine unversioned legacy writes, not new source certificates
        # on a schema that cannot represent them. Chat input safety is tested
        # separately against the current schema/runtime.
        await old.claim(identifier, scope, OWNER, chat.run_id)
        await old.finish(identifier, "generated", "synthetic_fixture")
        appraisal = rule_appraise(text)
        drafts = rule_extract(text)
        if appraisal.kind != "neutral":
            drafts.append(
                MemoryDraft(
                    kind="recent_event",
                    key="social:" + identifier,
                    content=appraisal.evidence,
                    evidence=appraisal.evidence,
                )
            )
        with old._connect() as conn:
            epoch = chat.memory._epoch(conn, OWNER)

        def social(conn):
            source = conn.execute(
                "SELECT id FROM memories WHERE key=?", ("social:" + identifier,)
            ).fetchone()
            chat.social.apply(
                conn, identifier, OWNER, scope, appraisal, source[0] if source else None
            )

        assert await chat.memory.commit_turn(
            OWNER, scope, identifier, text, "收到", drafts, epoch, on_commit=social
        )

    await turn("old-fact", "我喜欢喝茶")
    await turn("old-name", "我叫小林")
    await turn("old-friendly", "谢谢你")
    await turn("old-group", "我喜欢蓝色", GROUP)
    available = await chat.memory.list(OWNER, PRIVATE)
    fact = next(row for row in available if row["key"] == "preference:饮品")
    person = next(row for row in available if row["kind"] == "person")
    assert await chat.memory.share(OWNER, PRIVATE, person["id"])
    summary = await chat.memory.summarize(OWNER, PRIVATE, [fact["id"], person["id"]])
    # Freeze an actual legacy ID-only write, not today's versioned writer on a
    # pre-version database. Do not fabricate exact evidence for this old row.
    with old._connect() as conn:
        value = json.loads(conn.execute("SELECT value FROM persona WHERE id=1").fetchone()[0])
        value["short_term"]["focus"] = ["读书"]
        conn.execute("UPDATE persona SET value=? WHERE id=1", (json.dumps(value),))
        conn.execute(
            "INSERT INTO persona_history VALUES(?,?,?,?,?)",
            (
                "legacy-persona-change",
                "short_term",
                "focus",
                datetime.now(UTC).isoformat(),
                json.dumps([fact["id"]]),
            ),
        )
    goal = await chat.goals.create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="long_term",
            title="读一本书",
            reason="真实交流后的计划",
            criteria="完成阅读",
            evidence_ids=[fact["id"]],
        ),
        "old-fact",
    )
    await old.claim("old-media", PRIVATE, OWNER, chat.run_id)
    await old.finish("old-media", "generated", "synthetic_fixture")
    with old._connect() as conn:
        at = conn.execute("SELECT created_at FROM events WHERE id='old-media'").fetchone()[0]
        for identifier, kind, key, text, epistemic in (
            ("inferred-old", "context", "vision:old", "模型可能猜测的内容", "inferred"),
            ("secret-old", "knowledge", "secret:old", "私聊独有MAGENTA机密", "reported"),
        ):
            conn.execute(
                "INSERT INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    identifier,
                    OWNER,
                    PRIVATE,
                    PRIVATE,
                    kind,
                    key,
                    text,
                    "old-media",
                    "old-media",
                    0.6,
                    epistemic,
                    at,
                    at,
                    tokenize(text),
                ),
            )
    await chat.close()
    assert db_version(path) == 6
    assert "memory_revisions" not in schema_names(path)
    return {
        "path": path,
        "old": old,
        "fact": fact["id"],
        "person": person["id"],
        "summary": summary,
        "goal": goal.id,
    }


async def upgraded(old_database):
    store = Storage(old_database["path"])
    await store.initialize(Settings().model_dump())
    return store


async def test_schema6_upgrade_keeps_ids_dependencies_fts_and_core_state(old_database):
    before = snapshot(old_database["path"])
    fts = rows(old_database["path"], "memory_fts")
    store = await upgraded(old_database)
    assert db_version(store.path) == Storage.SCHEMA_VERSION
    assert snapshot(store.path) == before
    assert rows(store.path, "memory_fts") == fts
    assert len(rows(store.path, "memories")[0]) == 14
    assert len(rows(store.path, "persons")[0]) == 2
    memory = MemoryStore(store)
    private = await memory.prepare(OWNER, PRIVATE, "喝茶")
    assert any(row["id"] == old_database["fact"] for row in private.memories)
    group = await memory.prepare(OWNER, GROUP, "MAGENTA")
    assert "MAGENTA" not in group.memory_prompt
    assert "模型可能" not in group.memory_prompt
    assert await memory.share(OWNER, PRIVATE, old_database["person"], revoke=True)
    assert all(
        row["id"] != old_database["person"]
        for row in (await memory.prepare(OWNER, GROUP, "小林")).memories
    )
    with store._connect() as conn:
        memory_v2.integrity_check(conn)


async def test_legacy_snapshot_preserves_unknown_time_scope_and_inference(old_database):
    original = {row["id"]: row for row in rows(old_database["path"], "memories")}
    store = await upgraded(old_database)
    revisions = rows(store.path, "memory_revisions")
    assert len(revisions) == len(original)
    for revision in revisions:
        old = original[revision["memory_id"]]
        assert revision["revision_no"] == 1 and revision["previous_revision_id"] is None
        assert revision["change_kind"] == "legacy_current_snapshot"
        assert revision["status"] == "current"
        assert revision["owner_snapshot"] == old["owner"]
        assert revision["origin_scope_snapshot"] == old["origin_scope"]
        assert revision["scope_at_capture"] == old["scope"]
        assert revision["content"] == old["content"] and revision["epistemic"] == old["epistemic"]
        assert revision["confidence"] == old["confidence"]
        assert revision["legacy_occurred_at"] == old["occurred_at"]
        assert revision["legacy_updated_at"] == old["updated_at"]
        assert all(
            revision[name] is None
            for name in (
                "event_time_start",
                "event_time_end",
                "asserted_at",
                "received_at",
                "recorded_at",
                "valid_from",
                "valid_to",
                "revised_at",
            )
        )
        assert revision["event_time_basis"] == revision["event_time_precision"] == "unknown"
        assert revision["privacy_caps"] == "legacy_unknown_restrictive"
        assert datetime.fromisoformat(revision["captured_at"]).utcoffset() == timedelta(0)
    assert all(row["primary_class"] is None for row in rows(store.path, "memory_v2_meta"))


async def test_backup_is_real_pre_upgrade_schema_and_old_program_can_restore_it(
    old_database, tmp_path
):
    before = snapshot(old_database["path"])
    store = await upgraded(old_database)
    backup = store.last_migration_backup
    assert backup is not None and backup.exists() and backup != store.path
    assert db_version(backup) == 6
    assert snapshot(backup) == before
    assert "memory_revisions" not in schema_names(backup)
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    restore = tmp_path / "restored-schema6.sqlite3"
    shutil.copy2(backup, restore)
    old_program = LegacyStorage(restore)
    await old_program.initialize(Settings().model_dump())
    assert db_version(restore) == 6
    assert snapshot(restore) == before
    with pytest.raises(RuntimeError, match="newer"):
        await LegacyStorage(store.path).initialize(Settings().model_dump())
    assert db_version(store.path) == Storage.SCHEMA_VERSION


async def test_upgrade_is_idempotent_and_does_not_seed_fake_old_versions(old_database):
    store = await upgraded(old_database)
    revision_rows = rows(store.path, "memory_revisions")
    before = snapshot(store.path)
    second = Storage(store.path)
    await second.initialize(Settings().model_dump())
    assert second.last_migration_backup is None
    assert rows(store.path, "memory_revisions") == revision_rows
    assert snapshot(store.path) == before


async def test_backup_failure_aborts_before_any_upgrade(old_database, monkeypatch):
    before = snapshot(old_database["path"])
    store = Storage(old_database["path"])

    def fail_backup(*args):
        raise OSError("synthetic-backup-failure")

    monkeypatch.setattr(store, "_backup", fail_backup)
    with pytest.raises(OSError, match="synthetic-backup-failure"):
        await store.initialize(Settings().model_dump())
    assert db_version(store.path) == 6
    assert snapshot(store.path) == before
    assert "memory_revisions" not in schema_names(store.path)


@pytest.mark.parametrize("failure_point", ["install", "postcheck"])
async def test_migration_failure_rolls_back_and_keeps_valid_old_backup(
    old_database, monkeypatch, failure_point
):
    before = snapshot(old_database["path"])
    store = Storage(old_database["path"])
    if failure_point == "install":
        original = memory_v2.install

        def fail(conn):
            original(conn)
            raise RuntimeError("synthetic-migration-failure")

        monkeypatch.setattr(memory_v2, "install", fail)
    else:
        original = memory_v2.integrity_check

        def fail(conn, *, require_v2=True):
            original(conn, require_v2=require_v2)
            if require_v2:
                raise RuntimeError("synthetic-migration-failure")

        monkeypatch.setattr(memory_v2, "integrity_check", fail)
    with pytest.raises(RuntimeError, match="synthetic-migration-failure"):
        await store.initialize(Settings().model_dump())
    assert db_version(store.path) == 6 and snapshot(store.path) == before
    assert "memory_revisions" not in schema_names(store.path)
    assert store.last_migration_backup is not None
    assert db_version(store.last_migration_backup) == 6
    assert snapshot(store.last_migration_backup) == before


async def test_correction_versions_migrated_head_without_recalling_old_value(
    old_database,
):
    store = await upgraded(old_database)
    await store.claim(
        "correction", PRIVATE, OWNER, (await store.initialize(Settings().model_dump()))
    )
    await store.finish("correction", "generated", "synthetic_fixture")
    memory = MemoryStore(store)
    assert await memory.correct(
        OWNER, PRIVATE, old_database["fact"], "我只喜欢白开水", "correction", "我只喜欢白开水"
    )
    result = await memory.prepare(OWNER, PRIVATE, "茶")
    assert all("我喜欢喝茶" not in row["content"] for row in result.memories)
    meta = next(
        row
        for row in rows(store.path, "memory_v2_meta")
        if row["memory_id"] == old_database["fact"]
    )
    assert meta["current_revision_id"] is not None and meta["capture_state"] == "versioned"
    revisions = [
        row
        for row in rows(store.path, "memory_revisions")
        if row["memory_id"] == old_database["fact"]
    ]
    assert [row["status"] for row in revisions] == ["corrected", "current"]
    assert revisions[1]["id"] == meta["current_revision_id"]
    assert revisions[1]["content"] == "我只喜欢白开水"
    with store._connect() as conn:
        memory_v2.integrity_check(conn)


async def test_privacy_delete_removes_all_snapshot_versions_and_typed_edges(old_database):
    store = await upgraded(old_database)
    with store._connect() as conn:
        source = conn.execute(
            "SELECT id FROM memory_revisions WHERE memory_id=?", (old_database["fact"],)
        ).fetchone()[0]
        target = conn.execute(
            "SELECT id FROM memory_revisions WHERE memory_id='secret-old'"
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO memory_associations(id,source_revision,relation_type,target_revision) VALUES('edge',?,'supports',?)",
            (source, target),
        )
    assert await MemoryStore(store).delete(OWNER, PRIVATE, old_database["fact"])
    assert all(
        row["memory_id"] != old_database["fact"] for row in rows(store.path, "memory_revisions")
    )
    assert all(
        row["memory_id"] != old_database["summary"] for row in rows(store.path, "memory_revisions")
    )
    assert rows(store.path, "memory_associations") == []
    with store._connect() as conn:
        memory_v2.integrity_check(conn)


async def test_chat_writes_are_versioned_after_compatible_migration(
    old_database,
):
    store = await upgraded(old_database)
    chat = ChatService(Settings(), store)
    await chat.start()
    try:
        await chat.respond(
            event_id="new-untracked",
            actor=OWNER,
            scope=PRIVATE,
            prompt="我喜欢紫色",
            generate=AsyncMock(return_value="收到"),
        )
        new = next(
            row
            for row in await chat.memory.list(OWNER, PRIVATE)
            if row["source_event"] == "new-untracked"
        )
        metadata = next(
            row for row in rows(store.path, "memory_v2_meta") if row["memory_id"] == new["id"]
        )
        assert metadata["capture_state"] == "versioned"
        revisions = [
            row for row in rows(store.path, "memory_revisions") if row["memory_id"] == new["id"]
        ]
        assert len(revisions) == 1 and revisions[0]["id"] == metadata["current_revision_id"]
    finally:
        await chat.close()


def insert_revision(conn, revision):
    values = revision.model_dump(mode="json")
    fields = ",".join(values)
    placeholders = ",".join("?" for _ in values)
    conn.execute(
        f"INSERT INTO memory_revisions({fields}) VALUES({placeholders})", tuple(values.values())
    )


@pytest.mark.parametrize("old_status", ["superseded", "corrected", "retracted"])
async def test_structure_can_represent_prior_revision_and_same_id_current_version(
    old_database, old_status
):
    store = await upgraded(old_database)
    run = await store.initialize(Settings().model_dump())
    await store.claim("new-version-source", PRIVATE, OWNER, run)
    await store.finish("new-version-source", "generated", "synthetic_fixture")
    original = next(
        row
        for row in rows(store.path, "memory_revisions")
        if row["memory_id"] == old_database["fact"]
    )
    prior = memory_v2.MemoryRevision.model_validate_json(json.dumps(original))
    now = datetime.now(UTC)
    next_revision = memory_v2.MemoryRevision.model_validate(
        {
            **prior.model_dump(),
            "id": "revision-two",
            "revision_no": 2,
            "previous_revision_id": prior.id,
            "change_kind": "fact_correction",
            "source_event": "new-version-source",
            "content": "现在喜欢白开水",
            "evidence": "现在喜欢白开水",
            "recorded_at": now,
            "revised_at": now,
            "valid_from": now,
            "valid_to": now + timedelta(days=1),
        }
    )
    # Controlled storage-contract exercise only; M1-A does not expose a new writer
    # or switch the application to historical reads.
    with store._connect() as conn:
        conn.execute(
            "UPDATE memories SET content=?,evidence=?,source_event=? WHERE id=?",
            (
                next_revision.content,
                next_revision.evidence,
                next_revision.source_event,
                prior.memory_id,
            ),
        )
        conn.execute("UPDATE memory_revisions SET status=? WHERE id=?", (old_status, prior.id))
        insert_revision(conn, next_revision)
        conn.execute(
            "UPDATE memory_v2_meta SET capture_state='versioned',current_revision_id=? WHERE memory_id=?",
            (next_revision.id, prior.memory_id),
        )
        conn.execute(
            "INSERT INTO memory_associations(id,source_revision,relation_type,target_revision) VALUES('revision-link',?,'revises',?)",
            (next_revision.id, prior.id),
        )
        memory_v2.integrity_check(conn)
    records = [
        row for row in rows(store.path, "memory_revisions") if row["memory_id"] == prior.memory_id
    ]
    assert [r["status"] for r in records] == [old_status, "current"]
    assert len({row["memory_id"] for row in records}) == 1
    assert await MemoryStore(store).delete(OWNER, PRIVATE, prior.memory_id)
    assert not any(
        row["memory_id"] == prior.memory_id for row in rows(store.path, "memory_revisions")
    )
    assert rows(store.path, "memory_associations") == []


async def test_head_cannot_reference_another_memory_revision(old_database):
    store = await upgraded(old_database)
    revisions = rows(store.path, "memory_revisions")
    a, b = revisions[:2]
    with pytest.raises(sqlite3.IntegrityError):
        with store._connect() as conn:
            conn.execute(
                "UPDATE memory_v2_meta SET current_revision_id=? WHERE memory_id=?",
                (a["id"], b["memory_id"]),
            )
    with store._connect() as conn:
        memory_v2.integrity_check(conn)


@pytest.mark.parametrize(
    "field,value",
    [
        ("captured_at", datetime(2026, 11, 6)),
        ("confidence", float("nan")),
        ("confidence", "0.8"),
        ("status", "fictional"),
        ("event_time_start", datetime(2026, 11, 6, tzinfo=UTC)),
    ],
)
def test_revision_contract_rejects_untrusted_or_unexplained_fields(field, value):
    values = {
        "id": "r",
        "memory_id": "m",
        "revision_no": 1,
        "source_event": "event",
        "owner_snapshot": OWNER,
        "origin_scope_snapshot": PRIVATE,
        "scope_at_capture": PRIVATE,
        "content": "事实",
        "evidence": "来源",
        "epistemic": "reported",
        "confidence": 0.8,
        "captured_at": datetime(2026, 11, 6, tzinfo=UTC),
    }
    values[field] = value
    with pytest.raises(ValidationError):
        memory_v2.MemoryRevision.model_validate(values)


@pytest.mark.parametrize(
    "logical_class",
    ["working", "episodic", "semantic", "relational", "self_persona", "procedural", "core_event"],
)
def test_seven_classes_are_metadata_not_separate_databases(logical_class):
    model = memory_v2.MemoryMetadata(memory_id="m", primary_class=logical_class)
    assert model.primary_class == logical_class and model.current_revision_id is None
    with pytest.raises(ValidationError):
        memory_v2.MemoryMetadata(
            memory_id="m", primary_class=logical_class, capture_state="versioned"
        )


@pytest.mark.parametrize(
    "values",
    [
        {"relation_type": "causes", "target_event": "event"},
        {"relation_type": "before"},
        {"relation_type": "supports", "target_person": "p", "target_event": "event"},
        {"relation_type": "about_person", "target_event": "event"},
    ],
)
def test_typed_links_reject_causality_guess_or_ambiguous_endpoint(values):
    with pytest.raises(ValidationError):
        memory_v2.MemoryAssociation(id="edge", source_revision="r", **values)
