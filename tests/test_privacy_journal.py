"""ID-only journal integrity, fail-closed checkpoints and durable publication."""

import json
import shutil
import stat
from concurrent.futures import ThreadPoolExecutor

import pytest

from nianqing.privacy_journal import JournalError, PrivacyJournal

OWNER = '["aiocqhttp","12345","67890"]'
TARGETS = [{"memory_id": "memory-stable-id", "owner": OWNER}]


@pytest.fixture
def journal(tmp_path):
    result = PrivacyJournal(tmp_path / "privacy" / "revocations.json")
    result.create()
    return result


def test_create_is_exclusive_and_checkpoint_verifies_an_empty_ledger(journal):
    checkpoint = journal.checkpoint()
    assert checkpoint["sequence"] == 0
    assert len(checkpoint["ledger_id"]) == 32 and len(checkpoint["head"]) == 64
    assert journal.verify(checkpoint) == []
    before = journal.path.read_bytes()
    with pytest.raises(JournalError, match="already exists"):
        journal.create()
    assert journal.path.read_bytes() == before
    assert stat.S_IMODE(journal.path.stat().st_mode) == 0o600


def test_revocation_intent_and_completion_are_auditable_and_idempotent(journal):
    event_id = journal.intent(OWNER, TARGETS, "privacy_delete")
    intent_checkpoint = journal.checkpoint()
    (intent,) = journal.load()
    assert intent["kind"] == "intent" and intent["event_id"] == event_id
    assert intent["targets"] == TARGETS and intent["owner"] == OWNER
    assert intent["schema"] == 8 and intent["at"].endswith("+00:00")
    journal.complete(event_id)
    checkpoint = journal.checkpoint()
    journal.complete(event_id)
    assert journal.checkpoint() == checkpoint
    assert [record["kind"] for record in journal.verify(checkpoint)] == ["intent", "completed"]
    with pytest.raises(JournalError, match="latest"):
        journal.verify(intent_checkpoint)


def test_backup_binds_its_digest_to_the_preappend_snapshot_checkpoint(journal):
    prior = journal.checkpoint()
    backup = journal.backup("a" * 64)
    assert backup["kind"] == "backup"
    assert backup["details"] == {"sha256": "a" * 64, "snapshot_checkpoint": prior}
    journal.revoke_backup(backup["event_id"])
    checkpoint = journal.checkpoint()
    journal.revoke_backup(backup["event_id"])
    assert journal.checkpoint() == checkpoint
    assert journal.load()[-1]["kind"] == "backup_revoked"


def test_journal_metadata_moves_across_paths_without_rebinding_to_a_machine(journal, tmp_path):
    journal.intent(OWNER, TARGETS, "source_revoke")
    checkpoint = journal.checkpoint()
    moved = tmp_path / "another-device" / "ledger.json"
    moved.parent.mkdir()
    shutil.copy2(journal.path, moved)
    copy = PrivacyJournal(moved)
    assert copy.checkpoint() == checkpoint
    assert copy.verify(checkpoint) == journal.load()
    assert str(journal.path) not in moved.read_text()


def test_rollback_can_be_self_consistent_but_never_matches_external_latest_checkpoint(journal):
    old_bytes = journal.path.read_bytes()
    old_checkpoint = journal.checkpoint()
    journal.intent(OWNER, TARGETS, "privacy_delete")
    external_latest = journal.checkpoint()
    journal.path.write_bytes(old_bytes)
    assert journal.load() == []  # A chain alone cannot establish freshness.
    assert journal.checkpoint() == old_checkpoint
    with pytest.raises(JournalError, match="latest"):
        journal.verify(external_latest)


@pytest.mark.parametrize("mode", ["truncate", "edit", "extra_field", "duplicate_key"])
def test_corrupt_or_ambiguous_documents_are_rejected(journal, mode):
    journal.intent(OWNER, TARGETS, "privacy_delete")
    if mode == "truncate":
        journal.path.write_bytes(journal.path.read_bytes()[:-6])
    elif mode == "duplicate_key":
        journal.path.write_text(
            journal.path.read_text().replace('"format":1', '"format":1,"format":1')
        )
    else:
        document = json.loads(journal.path.read_text())
        if mode == "edit":
            document["records"][0]["targets"][0]["memory_id"] = "another-id"
        else:
            document["records"][0]["private_body"] = "must never be accepted"
        journal.path.write_text(json.dumps(document))
    with pytest.raises(JournalError):
        journal.load()


def test_missing_or_symlinked_ledger_is_never_treated_as_an_empty_one(journal, tmp_path):
    missing = PrivacyJournal(tmp_path / "missing.json")
    for operation in (
        missing.load,
        missing.checkpoint,
        lambda: missing.verify(journal.checkpoint()),
    ):
        with pytest.raises(JournalError):
            operation()
    alias = tmp_path / "alias.json"
    alias.symlink_to(journal.path)
    with pytest.raises(JournalError, match="links"):
        PrivacyJournal(alias).load()
    parent_alias = tmp_path / "alias-directory"
    parent_alias.symlink_to(journal.path.parent, target_is_directory=True)
    with pytest.raises(JournalError, match="links"):
        PrivacyJournal(parent_alias / journal.path.name).load()


@pytest.mark.parametrize(
    "checkpoint",
    [None, {}, {"ledger_id": "invalid", "sequence": 0, "head": "a" * 64}],
)
def test_missing_or_malformed_trusted_checkpoint_is_rejected(journal, checkpoint):
    with pytest.raises(JournalError):
        journal.verify(checkpoint)


def test_intent_only_state_is_retained_instead_of_silently_skipped(journal):
    event_id = journal.intent(OWNER, TARGETS, "source_revoke")
    checkpoint = journal.checkpoint()
    assert [r["event_id"] for r in journal.verify(checkpoint) if r["kind"] == "intent"] == [
        event_id
    ]
    restarted = PrivacyJournal(journal.path)
    assert restarted.verify(checkpoint) == journal.load()


@pytest.mark.parametrize(
    "operation",
    [
        lambda j: j.intent(OWNER, [], "privacy_delete"),
        lambda j: j.intent(OWNER, TARGETS, "contains private words"),
        lambda j: j.intent(OWNER, TARGETS + TARGETS, "privacy_delete"),
        lambda j: j.intent(OWNER, TARGETS, "privacy_delete", schema=999),
        lambda j: j.backup("not-a-file-digest"),
        lambda j: j.complete("missing-event"),
        lambda j: j.revoke_backup("missing-event"),
    ],
)
def test_invalid_operations_do_not_modify_the_valid_ledger(journal, operation):
    before = journal.path.read_bytes()
    with pytest.raises(JournalError):
        operation(journal)
    assert journal.path.read_bytes() == before
    assert journal.load() == []


def test_write_failure_before_atomic_replace_keeps_the_previous_complete_file(journal, monkeypatch):
    import nianqing.privacy_journal as module

    journal.intent(OWNER, TARGETS, "privacy_delete")
    before, checkpoint = journal.path.read_bytes(), journal.checkpoint()

    def fail_replace(*args):
        raise OSError("synthetic interruption")

    monkeypatch.setattr(module.os, "replace", fail_replace)
    with pytest.raises(JournalError, match="write failed"):
        journal.backup("b" * 64)
    assert journal.path.read_bytes() == before
    assert journal.verify(checkpoint)
    assert not list(journal.path.parent.glob("*.tmp"))


def test_write_failure_before_file_fsync_keeps_previous_file(journal, monkeypatch):
    import nianqing.privacy_journal as module

    before, checkpoint = journal.path.read_bytes(), journal.checkpoint()

    def fail_fsync(*args):
        raise OSError("synthetic interruption")

    monkeypatch.setattr(module.os, "fsync", fail_fsync)
    with pytest.raises(JournalError, match="write failed"):
        journal.backup("b" * 64)
    assert journal.path.read_bytes() == before
    assert journal.verify(checkpoint) == []


def test_same_process_threads_share_a_lock_for_one_journal_path(journal):
    def record(index):
        independent_handle = PrivacyJournal(journal.path)
        return independent_handle.intent(
            OWNER, [{"memory_id": f"memory-{index}", "owner": OWNER}], "privacy_delete"
        )

    with ThreadPoolExecutor(max_workers=4) as executor:
        events = list(executor.map(record, range(12)))
    assert len(set(events)) == 12
    records = journal.verify(journal.checkpoint())
    assert len(records) == 12
    assert [r["sequence"] for r in records] == list(range(1, 13))


def test_nonregular_files_are_rejected_without_waiting_for_a_writer(tmp_path):
    import os

    with pytest.raises(JournalError):
        PrivacyJournal(tmp_path).load()
    if hasattr(os, "mkfifo"):
        pipe = tmp_path / "not-a-journal"
        os.mkfifo(pipe)
        with pytest.raises(JournalError):
            PrivacyJournal(pipe).load()
