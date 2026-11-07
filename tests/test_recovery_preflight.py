"""A preflight is a fresh, non-activating check, never a durable switch permit."""

import asyncio
import copy
import hashlib
import json
from pathlib import Path

import pytest
from test_memory_versions import GROUP, OWNER, PRIVATE, Repository
from test_safe_recovery import checkpoint, rows, snapshot

from nianqing.memory import MemoryStore
from nianqing.recovery import RecoveryError, RecoveryManager
from nianqing.storage import Storage

SECRET = "已撤销的旧紫晶隐私6182"


@pytest.fixture
async def prepared_case(tmp_path):
    repository = Repository(tmp_path / "live.sqlite3")
    memory_id = await repository.put("private-before", "我喜欢" + SECRET)
    await repository.put("private-current", "我喜欢喝茶")
    manager = RecoveryManager(repository.store)
    source = tmp_path / "backup.sqlite3"
    manifest = await manager.backup(source)
    trusted = checkpoint(repository)
    prepared = await manager.prepare_restore(
        source, tmp_path / "isolated.sqlite3", trusted_checkpoint=trusted
    )
    return {
        "repository": repository,
        "manager": manager,
        "source": source,
        "manifest": manifest,
        "trusted": trusted,
        "prepared": prepared,
        "memory_id": memory_id,
    }


def marker_path(case):
    candidate = Path(case["prepared"]["database_path"])
    return candidate.with_name(candidate.name + ".restore-quarantine")


def file_bytes(path):
    return path.read_bytes()


def append_bytes(path, suffix):
    with path.open("ab") as stream:
        stream.write(suffix)


def passes(case):
    return [
        row
        for row in rows(case["repository"].store.path, "audit")
        if row["category"] == "recovery_preflight"
    ]


async def check(case, report=None, trusted=None):
    return await case["manager"].preflight_restore(
        case["prepared"] if report is None else report,
        trusted_checkpoint=case["trusted"] if trusted is None else trusted,
    )


async def test_fresh_preflight_preserves_private_history_and_cannot_activate(prepared_case):
    case = prepared_case
    before = snapshot(case["repository"].store.path)
    result = await check(case)
    assert result["activation_enabled"] is False and result["quarantined"] is True
    assert result["checkpoint"] == case["trusted"]
    assert result["preparation_id"] == case["prepared"]["preparation_id"]
    assert result["candidate_sha256"] == case["prepared"]["candidate_sha256"]
    assert snapshot(case["repository"].store.path) == before
    candidate = Path(result["database_path"])
    assert len(rows(candidate, "memory_revisions")) == 2
    assert {row["id"] for row in rows(candidate, "memories")} == {case["memory_id"]}
    assert (await MemoryStore(Storage(candidate)).prepare(OWNER, GROUP, "秘密")).memories == []
    with pytest.raises(RuntimeError, match="quarantined"):
        await Storage(candidate).initialize({})
    assert SECRET not in json.dumps(passes(case), ensure_ascii=False)


@pytest.mark.parametrize("failure", ["missing", "damaged"])
async def test_unavailable_latest_journal_refuses_without_changing_live_data(
    prepared_case, failure
):
    case = prepared_case
    before = snapshot(case["repository"].store.path)
    journal = case["repository"].store.privacy_journal_path
    if failure == "missing":
        journal.unlink()
    else:
        journal.write_bytes(b"incomplete journal")
    with pytest.raises(RecoveryError):
        await check(case)
    assert snapshot(case["repository"].store.path) == before
    assert passes(case) == []


@pytest.mark.parametrize("proof", ["missing", "stale"])
async def test_missing_or_older_external_checkpoint_never_authorizes_preflight(
    prepared_case, proof
):
    case = prepared_case
    trusted = None if proof == "missing" else case["manifest"]["snapshot_checkpoint"]
    with pytest.raises(RecoveryError):
        await case["manager"].preflight_restore(case["prepared"], trusted_checkpoint=trusted)
    assert passes(case) == []


async def test_a_later_delete_invalidates_the_pass_and_updating_its_checkpoint_cannot_bypass_it(
    prepared_case,
):
    case = prepared_case
    report = await check(case)
    repository = case["repository"]
    assert await repository.memory.delete(OWNER, PRIVATE, case["memory_id"])
    with pytest.raises(RecoveryError):
        await check(case, report)
    forged = copy.deepcopy(report)
    forged["checkpoint"] = checkpoint(repository)
    with pytest.raises(RecoveryError):
        await check(case, forged, forged["checkpoint"])
    assert rows(repository.store.path, "memories") == []
    # The old candidate still holds its private history and must stay quarantined.
    assert SECRET in str(rows(Path(report["database_path"]), "memory_revisions"))
    assert marker_path(case).exists()


async def test_reprepare_after_delete_passes_without_resurrecting_history_or_fts(
    prepared_case, tmp_path
):
    case = prepared_case
    repository = case["repository"]
    assert await repository.memory.revoke_source(OWNER, PRIVATE, case["memory_id"])
    latest = checkpoint(repository)
    fresh = await case["manager"].prepare_restore(
        case["source"], tmp_path / "reconciled.sqlite3", trusted_checkpoint=latest
    )
    result = await check(case, fresh, latest)
    candidate = Path(result["database_path"])
    assert result["activation_enabled"] is False
    for table in ("memories", "memory_revisions", "memory_fts", "dialogue"):
        assert rows(candidate, table) == []
    isolated = MemoryStore(Storage(candidate))
    assert SECRET not in (await isolated.prepare(OWNER, PRIVATE, "紫晶")).memory_prompt


@pytest.mark.parametrize("target", ["candidate", "marker", "missing_marker"])
async def test_changed_or_missing_preparation_material_cannot_pass(prepared_case, target):
    case = prepared_case
    before = snapshot(case["repository"].store.path)
    if target == "candidate":
        append_bytes(Path(case["prepared"]["database_path"]), b"changed after preparation")
    elif target == "marker":
        data = json.loads(marker_path(case).read_text())
        data["prepared"] = False
        marker_path(case).write_text(json.dumps(data))
    else:
        marker_path(case).unlink()
    with pytest.raises(RecoveryError):
        await check(case)
    assert snapshot(case["repository"].store.path) == before
    assert passes(case) == []


async def test_resealing_changed_candidate_in_caller_report_and_marker_cannot_replace_original_seal(
    prepared_case,
):
    case = prepared_case
    candidate = Path(case["prepared"]["database_path"])
    append_bytes(candidate, b"changed but still a readable SQLite file")
    digest = hashlib.sha256(file_bytes(candidate)).hexdigest()
    report = copy.deepcopy(case["prepared"])
    report["candidate_sha256"] = digest
    metadata = json.loads(marker_path(case).read_text())
    for key in ("candidate_sha256", "sha256"):
        if key in metadata:
            metadata[key] = digest
    marker_path(case).write_text(json.dumps(metadata))
    with pytest.raises(RecoveryError):
        await check(case, report)
    assert passes(case) == []


async def test_repeated_preflights_are_idempotent_and_only_write_one_redacted_pass(prepared_case):
    case = prepared_case
    first = await check(case)
    second = await check(case, first)
    assert first["preflight_id"] == second["preflight_id"]
    assert first["checkpoint"] == second["checkpoint"]
    assert len(passes(case)) == 1
    outcome = json.dumps(passes(case), ensure_ascii=False)
    assert SECRET not in outcome and "我喜欢" not in outcome


async def test_live_write_transaction_refuses_preflight_without_waiting_or_modifying_candidate(
    prepared_case,
):
    case = prepared_case
    connection = case["repository"].store._connect()
    connection.execute("BEGIN IMMEDIATE")
    candidate = Path(case["prepared"]["database_path"])
    before = file_bytes(candidate)
    try:
        with pytest.raises(RecoveryError):
            await asyncio.wait_for(check(case), timeout=2)
    finally:
        connection.rollback()
        connection.close()
    assert file_bytes(candidate) == before
    assert (await check(case))["activation_enabled"] is False


async def test_simultaneous_managers_cannot_switch_or_duplicate_pass_effects(prepared_case):
    case = prepared_case
    other = RecoveryManager(case["repository"].store)
    before = snapshot(case["repository"].store.path)
    results = await asyncio.gather(
        check(case),
        other.preflight_restore(case["prepared"], trusted_checkpoint=case["trusted"]),
        return_exceptions=True,
    )
    successful = [result for result in results if isinstance(result, dict)]
    assert successful and all(result["activation_enabled"] is False for result in successful)
    assert all(isinstance(result, (dict, RecoveryError)) for result in results)
    assert len(passes(case)) == 1
    assert snapshot(case["repository"].store.path) == before
    assert marker_path(case).exists()


async def test_interrupted_preflight_releases_locks_and_preserves_live_data(
    prepared_case, monkeypatch
):
    from nianqing import recovery_preflight

    case = prepared_case
    before = snapshot(case["repository"].store.path)
    original = recovery_preflight._verify_database

    def interrupted(*args, **kwargs):
        raise RuntimeError("synthetic preflight interruption")

    monkeypatch.setattr(recovery_preflight, "_verify_database", interrupted)
    with pytest.raises(RecoveryError):
        await check(case)
    assert snapshot(case["repository"].store.path) == before
    assert passes(case) == []
    monkeypatch.setattr(recovery_preflight, "_verify_database", original)
    assert (await check(case))["activation_enabled"] is False


async def test_journal_change_during_check_is_detected_before_pass_commits(
    prepared_case, monkeypatch
):
    from nianqing import recovery_preflight

    case = prepared_case
    original = recovery_preflight._verify_database
    changed = False

    def revoke_during_check(*args, **kwargs):
        nonlocal changed
        result = original(*args, **kwargs)
        if not changed:
            changed = True
            case["repository"].store.privacy_journal.revoke_backup(case["manifest"]["backup_id"])
        return result

    monkeypatch.setattr(recovery_preflight, "_verify_database", revoke_during_check)
    before = snapshot(case["repository"].store.path)
    with pytest.raises(RecoveryError):
        await check(case)
    assert snapshot(case["repository"].store.path) == before
    assert passes(case) == []
    assert marker_path(case).exists()
