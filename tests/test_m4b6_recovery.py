"""New proof cleanup in quarantined synthetic backups, never formal restore."""

import json

import pytest
from test_activity import runtime as runtime

from nianqing.recovery import RecoveryManager
from nianqing.social import SocialService
from tests.test_m4b6_consents import handshake
from tests.test_memory_versions import OWNER, PRIVATE, Repository
from tests.test_safe_recovery import backup, checkpoint, rows


@pytest.fixture
def repo(tmp_path):
    return Repository(tmp_path / "live.sqlite3")


async def test_private_replay_cleans_consent_and_origins_in_old_isolated_backup(repo, tmp_path):
    arguments, source_id = await handshake(repo, remember=True)
    assert await SocialService(repo.store).consent(**arguments)
    source, _manifest = await backup(repo, tmp_path)
    original_source = rows(source, "audit")
    assert any(r["category"] == "consent_sources_v1" for r in original_source)
    assert await repo.memory.delete(OWNER, PRIVATE, source_id)
    trusted = checkpoint(repo)
    before = repo.rows("memories"), repo.rows("relationship_consents")
    target = tmp_path / "quarantine.sqlite3"
    manager = RecoveryManager(repo.store)
    prepared = await manager.prepare_restore(source, target, trusted_checkpoint=trusted)
    checked = await manager.preflight_restore(prepared, trusted_checkpoint=trusted)
    assert checked["quarantined"] is True and checked["activation_enabled"] is False
    assert checked["privacy_audit"]["all_writers_verified"] is False
    assert not any(r["id"] == source_id for r in rows(target, "memories"))
    proofs = rows(target, "audit")
    assert not [r for r in proofs if r["category"] == "consent_sources_v1"]
    assert not [
        r
        for r in proofs
        if r["category"] == "dialogue_origin_v1" and r["event_id"] == arguments["user_event"]
    ]
    assert all(not r["active"] for r in rows(target, "relationship_consents"))
    assert (repo.rows("memories"), repo.rows("relationship_consents")) == before
    assert rows(source, "audit") == original_source


async def test_normal_backup_preserves_proofs_but_never_grants_restore_activation(repo, tmp_path):
    arguments, _mid = await handshake(repo)
    assert await SocialService(repo.store).consent(**arguments)
    source, _manifest = await backup(repo, tmp_path)
    trusted = checkpoint(repo)
    manager = RecoveryManager(repo.store)
    target = tmp_path / "normal-quarantine.sqlite3"
    prepared = await manager.prepare_restore(source, target, trusted_checkpoint=trusted)
    checked = await manager.preflight_restore(prepared, trusted_checkpoint=trusted)
    assert checked["quarantined"] and checked["activation_enabled"] is False
    certificates = [r for r in rows(target, "audit") if r["category"] == "consent_sources_v1"]
    assert len(certificates) == 1
    assert json.loads(certificates[0]["outcome"])["actor"] == OWNER
    assert rows(target, "relationship_consents")[0]["active"] == 1
    assert rows(source, "relationship_consents")[0]["active"] == 1


async def test_failed_accepted_effect_is_erased_from_old_quarantined_backup(
    runtime, tmp_path, monkeypatch
):
    from test_activity import OWNER as ACTOR
    from test_activity import PRIVATE as SCENE

    from tests.test_m4b6_planning import failed_activity_with_extra_goal_basis

    a, _task, effect, independent = await failed_activity_with_extra_goal_basis(
        runtime, monkeypatch
    )
    source, _manifest = await backup(runtime.chat, tmp_path)
    assert await runtime.chat.memory.delete(ACTOR, SCENE, a)
    trusted = checkpoint(runtime.chat)
    target = tmp_path / "accepted-effect-quarantine.sqlite3"
    manager = RecoveryManager(runtime.chat.store)
    prepared = await manager.prepare_restore(source, target, trusted_checkpoint=trusted)
    checked = await manager.preflight_restore(prepared, trusted_checkpoint=trusted)
    assert checked["quarantined"] and not checked["activation_enabled"]
    assert not [g for g in rows(target, "goals") if g["id"] == effect["id"]]
    assert not [g for g in rows(target, "goal_history") if g["goal_id"] == effect["id"]]
    assert [g for g in rows(target, "goals") if g["id"] == independent.id]
    assert not [
        r
        for r in rows(target, "audit")
        if r["category"] == "activity_execution_v1" and r["event_id"] == effect["source_event"]
    ]
    assert [g for g in rows(source, "goals") if g["id"] == effect["id"]]
