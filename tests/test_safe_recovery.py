"""Managed backup preparation is quarantined and replays synthetic privacy records."""

import copy
import hashlib
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_memory_versions import GROUP, OWNER, PRIVATE, Repository

from nianqing.config import Settings
from nianqing.goals import GoalDraft, GoalService
from nianqing.memory import MemoryStore
from nianqing.persona import PersonaService
from nianqing.privacy_journal import JournalError
from nianqing.qq_ledger import QQLedger
from nianqing.recovery import RecoveryError, RecoveryManager
from nianqing.social import SocialService
from nianqing.storage import Storage

SECRET = "恢复前已撤销的琥珀私密资料7319"
TABLES = (
    "memories",
    "memory_revisions",
    "memory_v2_meta",
    "memory_revision_provenance",
    "memory_links",
    "memory_fts",
    "dialogue",
    "persona",
    "persona_history",
    "social_events",
    "goals",
    "goal_history",
    "activities",
    "qq_operations",
)


def rows(path, table):
    conn = sqlite3.connect(path)
    try:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]
    finally:
        conn.close()


def snapshot(path):
    return {table: rows(path, table) for table in TABLES}


def checkpoint(repository):
    # The fixture models an independently retained trusted checkpoint. In the
    # product, reading a possibly rolled-back same-SSD journal is not fresh proof.
    return copy.deepcopy(repository.store.privacy_journal.checkpoint())


def manifest_path(backup):
    return backup.with_name(backup.name + ".manifest.json")


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "live.sqlite3")


async def backup(repository, tmp_path, name="backup.sqlite3"):
    path = tmp_path / name
    manifest = await RecoveryManager(repository.store).backup(path)
    return path, manifest


async def prepare(repository, source, destination, trusted=None):
    if trusted is None:
        trusted = checkpoint(repository)
    return await RecoveryManager(repository.store).prepare_restore(
        source, destination, trusted_checkpoint=trusted
    )


async def test_normal_backup_restores_a_quarantined_copy_with_current_versions_and_acl(
    repository, tmp_path
):
    memory_id = await repository.put("initial", "我喜欢喝茶")
    await repository.put("updated-before-backup", "我喜欢" + SECRET)
    source, manifest = await backup(repository, tmp_path)
    assert manifest["schema"] == Storage.SCHEMA_VERSION
    assert (
        datetime.fromisoformat(manifest["created_at"]).utcoffset() == datetime.now(UTC).utcoffset()
    )
    before = snapshot(repository.store.path)
    destination = tmp_path / "isolated" / "restored.sqlite3"
    result = await prepare(repository, source, destination)
    assert result["quarantined"] is True and Path(result["database_path"]) == destination
    assert snapshot(repository.store.path) == before
    assert {r["id"] for r in rows(destination, "memories")} == {memory_id}
    assert len(rows(destination, "memory_revisions")) == 2
    isolated = MemoryStore(Storage(destination))
    assert SECRET in (await isolated.prepare(OWNER, PRIVATE, "喜好")).memory_prompt
    assert (await isolated.prepare(OWNER, GROUP, "喜好")).memories == []
    assert (await isolated.prepare("qq:other", PRIVATE, "喜好")).memories == []
    with pytest.raises(RuntimeError, match="quarantined"):
        await Storage(destination).initialize({})
    with sqlite3.connect(destination) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert (
            json.loads(conn.execute("SELECT value FROM settings WHERE id=1").fetchone()[0])[
                "enabled"
            ]
            is False
        )


async def test_corrupt_backup_is_rejected_without_changing_live_data(repository, tmp_path):
    await repository.put("private", "我喜欢" + SECRET)
    source, _ = await backup(repository, tmp_path)
    source.write_bytes(b"not a SQLite database")
    before = snapshot(repository.store.path)
    with pytest.raises(RecoveryError):
        await prepare(repository, source, tmp_path / "corrupt-result.sqlite3")
    assert snapshot(repository.store.path) == before


async def test_actual_future_schema_is_rejected_even_with_a_registered_file_digest(
    repository, tmp_path
):
    await repository.put("private", "我喜欢" + SECRET)
    source, manifest = await backup(repository, tmp_path)
    with sqlite3.connect(source) as conn:
        conn.execute("PRAGMA user_version=999")
    conn.close()
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    registered = repository.store.privacy_journal.backup(digest, schema=8)
    manifest.update(
        backup_id=registered["event_id"],
        created_at=registered["at"],
        sha256=digest,
        snapshot_checkpoint=registered["details"]["snapshot_checkpoint"],
    )
    manifest_path(source).write_text(json.dumps(manifest))
    before = snapshot(repository.store.path)
    with pytest.raises(RecoveryError):
        await prepare(repository, source, tmp_path / "future-result.sqlite3")
    assert snapshot(repository.store.path) == before


async def test_unmanaged_raw_backup_has_no_accepted_creation_or_privacy_watermark(
    repository, tmp_path
):
    await repository.put("private", "我喜欢" + SECRET)
    source = tmp_path / "raw.sqlite3"
    await repository.store.backup(source)
    with pytest.raises(RecoveryError):
        await prepare(repository, source, tmp_path / "unmanaged-result.sqlite3")
    assert SECRET in (await repository.memory.prepare(OWNER, PRIVATE, "喜好")).memory_prompt


@pytest.mark.parametrize("proof", ["missing", "stale", "foreign"])
async def test_missing_stale_or_foreign_latest_checkpoint_cannot_authorize_restore(
    repository, tmp_path, proof
):
    memory_id = await repository.put("private", "我喜欢" + SECRET)
    source, _ = await backup(repository, tmp_path)
    stale = checkpoint(repository)
    assert await repository.memory.delete(OWNER, PRIVATE, memory_id)
    trusted = None
    if proof == "stale":
        trusted = stale
    elif proof == "foreign":
        other = Repository(tmp_path / "unrelated.sqlite3")
        trusted = checkpoint(other)
    before = snapshot(repository.store.path)
    with pytest.raises(RecoveryError):
        await RecoveryManager(repository.store).prepare_restore(
            source, tmp_path / "untrusted-result.sqlite3", trusted_checkpoint=trusted
        )
    assert snapshot(repository.store.path) == before


@pytest.mark.parametrize("failure", ["missing", "tampered"])
async def test_unavailable_or_invalid_deletion_registry_fails_closed(repository, tmp_path, failure):
    await repository.put("private", "我喜欢" + SECRET)
    source, _ = await backup(repository, tmp_path)
    trusted = checkpoint(repository)
    journal = repository.store.privacy_journal_path
    if failure == "missing":
        journal.unlink()
    else:
        journal.write_bytes(b"broken privacy registry")
    before = snapshot(repository.store.path)
    with pytest.raises(RecoveryError):
        await prepare(repository, source, tmp_path / "unverified.sqlite3", trusted)
    assert snapshot(repository.store.path) == before


@pytest.mark.parametrize("target", ["live", "existing"])
async def test_restore_never_overwrites_a_live_or_existing_destination(
    repository, tmp_path, target
):
    await repository.put("private", "我喜欢" + SECRET)
    source, _ = await backup(repository, tmp_path)
    destination = repository.store.path if target == "live" else tmp_path / "existing.sqlite3"
    if target == "existing":
        destination.write_bytes(b"preserve existing data")
    before = destination.read_bytes()
    with pytest.raises(RecoveryError):
        await prepare(repository, source, destination)
    assert destination.read_bytes() == before


async def test_old_backup_redeletes_all_versions_fts_and_dependent_summaries(repository, tmp_path):
    memory_id = await repository.put("old-private", "我喜欢旧版" + SECRET)
    await repository.put("current-private", "我喜欢新版" + SECRET)
    person = await repository.put("name", "我叫小林", key="name", kind="person")
    summary = await repository.memory.summarize(OWNER, PRIVATE, [memory_id, person])
    source, _ = await backup(repository, tmp_path)
    assert SECRET in str(rows(source, "memories"))
    assert await repository.memory.delete(OWNER, PRIVATE, memory_id)
    live = snapshot(repository.store.path)
    destination = tmp_path / "cleaned.sqlite3"
    result = await prepare(repository, source, destination)
    assert result["replayed_operations"] >= 1 and result["removed_memories"] >= 2
    assert snapshot(repository.store.path) == live
    assert {row["id"] for row in rows(destination, "memories")} == {person}
    assert not {memory_id, summary} & {
        row["memory_id"] for row in rows(destination, "memory_revisions")
    }
    assert SECRET not in str(rows(destination, "memories"))
    assert rows(destination, "dialogue") == []
    assert not {memory_id, summary} & {row["memory_id"] for row in rows(destination, "memory_fts")}
    with sqlite3.connect(destination) as conn:
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM memory_fts WHERE memory_fts MATCH '琥珀'"
            ).fetchone()[0]
            == 0
        )


@pytest.mark.parametrize("operation", ["correction", "source_revocation", "sharing_revocation"])
async def test_later_corrections_and_permission_withdrawals_cannot_reappear_from_backup(
    repository, tmp_path, operation
):
    memory_id = await repository.put("private", "我喜欢" + SECRET)
    if operation == "sharing_revocation":
        await repository.memory.share(OWNER, PRIVATE, memory_id)
    source, _ = await backup(repository, tmp_path)
    if operation == "correction":
        assert await repository.correct("correct-private", memory_id, "我现在只喜欢白开水")
    elif operation == "source_revocation":
        assert await repository.memory.revoke_source(OWNER, PRIVATE, memory_id)
    else:
        await repository.memory.share(OWNER, PRIVATE, memory_id, revoke=True)
    before = snapshot(repository.store.path)
    destination = tmp_path / "withdrawn.sqlite3"
    await prepare(repository, source, destination)
    assert snapshot(repository.store.path) == before
    assert rows(destination, "memories") == rows(destination, "memory_revisions") == []
    isolated = MemoryStore(Storage(destination))
    assert (await isolated.prepare(OWNER, GROUP, "秘密")).memories == []
    assert SECRET not in (await isolated.prepare(OWNER, PRIVATE, "秘密")).memory_prompt


async def test_repeated_restore_preparation_has_no_new_social_or_activity_effects(
    repository, tmp_path
):
    await repository.put("retained", "我喜欢喝茶")
    source, _ = await backup(repository, tmp_path)
    trusted = checkpoint(repository)
    before = snapshot(repository.store.path)
    first, second = tmp_path / "first.sqlite3", tmp_path / "second.sqlite3"
    await prepare(repository, source, first, trusted)
    await prepare(repository, source, second, trusted)
    assert snapshot(repository.store.path) == before
    for table in TABLES:
        assert rows(first, table) == rows(second, table)
    assert rows(first, "social_events") == rows(first, "activities") == []


async def test_interrupted_replay_does_not_damage_live_database(repository, tmp_path, monkeypatch):
    memory_id = await repository.put("private", "我喜欢" + SECRET)
    source, _ = await backup(repository, tmp_path)
    assert await repository.memory.delete(OWNER, PRIVATE, memory_id)
    before = snapshot(repository.store.path)

    def interrupted(*args, **kwargs):
        raise RuntimeError("synthetic restore interruption")

    monkeypatch.setattr(MemoryStore, "_purge", interrupted)
    destination = tmp_path / "interrupted.sqlite3"
    with pytest.raises((RecoveryError, RuntimeError)):
        await prepare(repository, source, destination)
    assert snapshot(repository.store.path) == before
    if destination.exists():
        assert destination.with_name(destination.name + ".restore-quarantine").exists()
        with pytest.raises(RuntimeError):
            await Storage(destination).initialize({})


async def test_raw_copy_cannot_start_without_its_independent_privacy_registry(repository, tmp_path):
    await repository.put("private", "我喜欢" + SECRET)
    source = tmp_path / "raw-copy.sqlite3"
    await repository.store.backup(source)
    before = snapshot(source)
    with pytest.raises((JournalError, RuntimeError)):
        await Storage(source).initialize({})
    assert snapshot(source) == before


async def test_uncompleted_durable_intent_is_conservatively_replayed(repository, tmp_path):
    memory_id = await repository.put("private", "我喜欢" + SECRET)
    source, _ = await backup(repository, tmp_path)
    repository.store.privacy_journal.intent(
        OWNER, [{"memory_id": memory_id, "owner": OWNER}], "privacy_deleted"
    )
    before = snapshot(repository.store.path)
    destination = tmp_path / "pending-cleaned.sqlite3"
    result = await prepare(repository, source, destination)
    assert result["replayed_operations"] == 1
    assert rows(destination, "memories") == rows(destination, "memory_revisions") == []
    assert snapshot(repository.store.path) == before
    # Without the applied marker the current file is uncertain, not silently
    # declared reconciled by seeing an intent in the independent registry.
    with pytest.raises(JournalError, match="reconciliation"):
        await Storage(repository.store.path).initialize({})
    assert snapshot(repository.store.path) == before


async def test_restore_replays_the_real_persona_social_goal_activity_and_qq_cleanup(
    repository, tmp_path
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
        "friendly", text, key="social:restore", kind="recent_event", on_commit=apply_social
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
            reason="真实交流",
            criteria="完成回顾",
            evidence_ids=[summary],
        ),
        repository.source("goal-source"),
    )
    now = datetime.now(UTC)
    with repository.store._connect() as conn:
        conn.execute(
            """INSERT INTO activities
            (id,owner,scope,kind,goal_id,status,planned_at,due_at,expires_at,evidence,payload,result,decision,dedup_key)
            VALUES('restore-activity',?,?,'review',?,'pending',?,?,?,?,?,'{}',?,'restore-dependent')""",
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
    conn.close()
    ledger = QQLedger(repository.store)
    operation = await ledger.enqueue(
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
            "dedup_key": "restore-pending-message",
        }
    )
    assert len(await social.history(OWNER, PRIVATE)) == 1
    source, _ = await backup(repository, tmp_path)
    assert await repository.memory.revoke_source(OWNER, PRIVATE, memory_id)
    before = snapshot(repository.store.path)
    destination = tmp_path / "state-cleaned.sqlite3"
    await prepare(repository, source, destination)
    assert snapshot(repository.store.path) == before
    assert rows(destination, "social_events") == []
    assert rows(destination, "goals") == rows(destination, "activities") == []
    assert SECRET not in str(rows(destination, "persona"))
    histories = rows(destination, "persona_history")
    assert all(
        not {memory_id, summary}.intersection(json.loads(row["evidence"])) for row in histories
    )
    assert any(row["layer"] == "core" and row["field"] == "configuration" for row in histories)
    (receipt,) = [r for r in rows(destination, "qq_operations") if r["id"] == operation]
    assert receipt["status"] == "cancelled"
    assert json.loads(receipt["payload"]) == {} and json.loads(receipt["evidence"]) == []
    assert {row["id"] for row in rows(destination, "memories")} == {person}
