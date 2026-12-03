"""Read-only M6 parent snapshots over explicit synthetic test-double evidence.

These local rows and wire-shaped objects never claim that a real Provider was
called. They exercise the same persisted plugin records, without paying for or
replaying any of the original M6 requests.
"""

import hashlib
import importlib
import json
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
PARENT_NAME = "m6-minimum-20261203"
SEQUENCE = "preference-correction-recall"
SECRET = "synthetic-private-error-that-must-not-be-recorded"

FIXTURE_SCRIPT = r"""
import asyncio,contextlib,hashlib,json,logging,os,sys
from pathlib import Path
root=Path(sys.argv[1]); root.mkdir(exist_ok=False)
host=root/'host'; host.mkdir(); os.environ['ASTRBOT_ROOT']=str(host);os.environ['ASTRBOT_DISABLE_METRICS']='1';logging.disable(10000)
loop=asyncio.new_event_loop()
def deny(event,args):
 if event in {'socket.connect','socket.connect_ex','socket.getaddrinfo'}:raise AssertionError('synthetic-parent-fixture-network-denied')
sys.addaudithook(deny)
with open(os.devnull,'w') as sink,contextlib.redirect_stdout(sink),contextlib.redirect_stderr(sink):
 from experiments.memory_m6 import harness
 from experiments.memory_m6.__main__ import plan,_seal_databases,_artifact_hashes
 from astrbot.core.provider.entities import LLMResponse
 klass=harness._plugin_class(); hostmodule=sys.modules[klass.__module__]
 original=hostmodule.ChatService.respond
 async def respond(self,**kwargs):
  if 'm6-preference-correction-recall-6' in kwargs.get('event_id',''):
   async def forced(_ctx):raise RuntimeError('TEST_DOUBLE_PARENT_FORCED_FAILURE_NOT_A_REAL_FAILURE')
   kwargs['generate_contextual']=forced
  return await original(self,**kwargs)
 hostmodule.ChatService.respond=respond
 wire=[];replies=0
 async def complete(arguments):
  global replies
  arguments=harness._json_value(arguments)
  wire.append({'logical_call':len(wire)+1,'payload':{'model':'deepseek-flash','max_tokens':400,'stream':False,'messages':[{'role':'system','content':arguments.get('system_prompt','')},*arguments.get('contexts',[]),{'role':'user','content':arguments.get('prompt','')} ]}})
  if '[NIANQING_MEMORY_EXTRACTION]' in arguments.get('system_prompt',''):
   return LLMResponse(role='assistant',completion_text='{"memories":[]}')
  replies+=1;return LLMResponse(role='assistant',completion_text=f'测试替身第{replies}轮回复。')
 parent=root/'bundle'/'results'/'m6-minimum-20261203';parent.mkdir(parents=True)
 result=loop.run_until_complete(harness.evaluate(output_dir=parent/'evaluation',complete=complete,execution_kind='test_double',persistence_profile='synthetic-windows-file-sync-v1'))
 loop.close()
 def save(p,data):p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
 save(parent/'summary.json',{**{k:v for k,v in result.items() if k!='records'}, 'wire_request_attempts':9, 'responses_received':9, 'test_double_parent':True,'synthetic_test_parent':True})
 save(parent/'native-wire-requests.json',wire)
 manifest={**plan('minimum'),'status':'INCOMPLETE_WITH_FAILURE','execution_kind':'test_double_parent','test_double_parent':True,'synthetic_test_parent':True,'business_version':'v0.6.0a41','schema':9,'synthetic_only':True,'real_model_status':'NOT_RUN','wire_request_attempts':9,'responses_received':9,'persistence_profile':'synthetic-windows-file-sync-v1','artifact_hashing':{'status':'COMPLETED','complete':True}}
 manifest['database_sealing']=_seal_databases(parent,initialization_complete=True)
 manifest['files']=_artifact_hashes(parent,excluded=manifest['database_sealing']['transient_exclusions'])
 save(parent/'manifest.json',manifest)
 control=parent.parent.parent/'control';control.mkdir()
 save(control/'m6-minimum-20261203.started.json',{'format':'nianqing-m6-dsh-once-started/1','campaign':'M6','plan_name':'minimum','provider_id':'nianqing-deepseek-flash','model':'deepseek-flash','approval_reference':'USER-M6-MINIMUM-DSH-20261203','corpus_sha256':manifest['corpus_sha256'],'max_calls':37,'max_output_tokens_per_request':400,'automatic_retry':False,'test_double_parent':True,'synthetic_test_parent':True})
 save(control/'m6-minimum-20261203.finished.json',{'format':'nianqing-m6-dsh-once-finished/1','status':'FAILED_NO_RETRY','exit_code':2,'dispatch_exit_code':2,'automatic_retry':False,'model_quality':'NOT_REVIEWED','test_double_parent':True,'synthetic_test_parent':True})
 save(parent.parent.parent/'package-manifest.json',{'source_commit':'64e8cf41a62b9e7d15931202a3f9f8830fe9365d','corpus_sha256':manifest['corpus_sha256'],'schema':9,'maximum_api_requests':37,'test_double_parent':True,'synthetic_test_parent':True})
print(json.dumps({'parent':str(parent),'turn_statuses':[t['status'] for t in result['records'][0]['turns']],'calls':len(wire),'real_model_calls':0},ensure_ascii=False))

"""


def module():
    return importlib.import_module("experiments.memory_m6.parent_snapshot")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_hashes(path):
    return {
        item.relative_to(path).as_posix(): sha(item)
        for item in sorted(path.rglob("*"))
        if item.is_file()
    }


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def refresh_manifest(parent):
    manifest = read(parent / "manifest.json")
    for name in manifest["files"]:
        manifest["files"][name] = sha(parent / name)
    write(parent / "manifest.json", manifest)


def sequence_path(parent):
    return parent / "evaluation" / f"sequence-{SEQUENCE}.json"


def database_path(parent):
    return parent / "evaluation" / "state" / SEQUENCE / "nianqing.sqlite3"


@pytest.fixture(scope="module")
def parent_template(tmp_path_factory):
    work = tmp_path_factory.mktemp("m61-parent-template") / "fixture"
    environment = {
        key: value
        for key, value in os.environ.items()
        if key in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP"}
    }
    environment.update(
        PYTHONPATH=str(ROOT),
        PYTHONUTF8="1",
        PYTHONIOENCODING="utf-8",
        LD_LIBRARY_PATH=str(Path(sys.base_prefix) / "lib"),
    )
    result = subprocess.run(
        [sys.executable, "-c", FIXTURE_SCRIPT, str(work)],
        cwd=work.parent,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=90,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    record = json.loads(result.stdout)
    assert record["real_model_calls"] == 0 and record["calls"] == 9
    assert record["turn_statuses"][:5] == ["COMPLETED"] * 5
    assert record["turn_statuses"][5] == "STOPPED_UNVERIFIED_TURN"
    return work / "bundle"


@pytest.fixture
def parent_run(tmp_path, parent_template):
    bundle = tmp_path / "parent-bundle"
    shutil.copytree(parent_template, bundle)
    return bundle / "results" / PARENT_NAME


def test_explicit_double_parent_is_diagnostic_not_paid_authority(parent_run):
    before = tree_hashes(parent_run.parent.parent)
    evidence = module().inspect_parent(parent_run)
    assert evidence.parent_run == parent_run.resolve()
    assert evidence.manifest_sha256 == sha(parent_run / "manifest.json")
    assert len(evidence.completed_turns) == 5
    assert evidence.failed_turn["ordinal"] == 6
    assert evidence.failed_turn["calls"] == []
    assert not evidence.verified
    assert "parent_not_real_provider" in evidence.gaps
    assert not evidence.verification["verified"]
    assert tree_hashes(parent_run.parent.parent) == before


def test_backup_keeps_real_schema_ids_receipts_and_journal_bytes(parent_run, tmp_path):
    snapshot = module()
    evidence = snapshot.inspect_parent(parent_run)
    original = tree_hashes(parent_run.parent.parent)
    target = tmp_path / "new-snapshot" / "nianqing.sqlite3"
    target.parent.mkdir()
    cloned = snapshot.clone_parent(evidence, target)
    assert cloned.evidence is evidence
    assert cloned.store.path == target
    assert cloned.store.persistence.profile == "synthetic-windows-file-sync-v1"
    assert cloned.report["eligible_for_paid_continuation"] is False
    assert tree_hashes(parent_run.parent.parent) == original
    assert target.with_name(target.name + ".privacy.json").read_bytes() == (
        database_path(parent_run).with_name("nianqing.sqlite3.privacy.json").read_bytes()
    )
    source = sqlite3.connect(database_path(parent_run).as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        with closing(sqlite3.connect(target)) as destination:
            assert destination.execute("PRAGMA user_version").fetchone()[0] == 9
            assert destination.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            for query in (
                "SELECT id,scope,actor,status FROM events ORDER BY id",
                "SELECT id,memory_id,revision_no,status,source_event FROM memory_revisions ORDER BY id",
                "SELECT * FROM dialogue_read_receipts ORDER BY event_id",
                "SELECT * FROM dialogue_memory_reads ORDER BY event_id,memory_id,revision_id,role,via_event",
                "SELECT * FROM dialogue_history_reads ORDER BY event_id,history_event_id",
                "SELECT * FROM dialogue ORDER BY event_id",
            ):
                assert destination.execute(query).fetchall() == source.execute(query).fetchall()
    finally:
        source.close()


@pytest.mark.parametrize("what", ["manifest", "sequence", "wire", "database", "journal"])
def test_corrupted_frozen_parent_is_rejected_without_repairs(parent_run, what):
    targets = {
        "manifest": parent_run / "manifest.json",
        "sequence": sequence_path(parent_run),
        "wire": parent_run / "native-wire-requests.json",
        "database": database_path(parent_run),
        "journal": database_path(parent_run).with_name("nianqing.sqlite3.privacy.json"),
    }
    path = targets[what]
    path.write_bytes(path.read_bytes() + b"\nchanged-after-sealing")
    before = tree_hashes(parent_run.parent.parent)
    with pytest.raises(module().ParentSnapshotError):
        module().inspect_parent(parent_run)
    assert tree_hashes(parent_run.parent.parent) == before


@pytest.mark.parametrize(
    "what", ["unknown_sixth_call", "duplicate_wire", "different_model", "missing_receipt"]
)
def test_unknown_request_or_unproven_read_is_not_reconstructed(parent_run, what):
    if what == "unknown_sixth_call":
        path = sequence_path(parent_run)
        data = read(path)
        data["turns"][5]["calls"] = [
            {"purpose": "reply", "submission_status": "HANDED_TO_PROVIDER"}
        ]
        write(path, data)
    elif what in {"duplicate_wire", "different_model"}:
        path = parent_run / "native-wire-requests.json"
        data = read(path)
        if what == "duplicate_wire":
            data[1]["logical_call"] = data[0]["logical_call"]
        else:
            data[0]["payload"]["model"] = "deepseek-v4-pro"
        write(path, data)
    else:
        with sqlite3.connect(database_path(parent_run)) as connection:
            connection.execute(
                "DELETE FROM dialogue_read_receipts WHERE event_id=(SELECT event_id FROM dialogue_read_receipts LIMIT 1)"
            )
        connection.close()
    refresh_manifest(parent_run)
    before = tree_hashes(parent_run.parent.parent)
    with pytest.raises(module().ParentSnapshotError):
        module().inspect_parent(parent_run)
    assert tree_hashes(parent_run.parent.parent) == before


def test_nonempty_wal_is_rejected_instead_of_ignored_by_immutable_reader(parent_run):
    database = database_path(parent_run)
    connection = sqlite3.connect(database)
    try:
        assert connection.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        connection.execute("CREATE TABLE m61_pending_wal(value TEXT)")
        connection.execute("INSERT INTO m61_pending_wal VALUES('must-not-be-ignored')")
        connection.commit()
        assert database.with_name(database.name + "-wal").stat().st_size > 0
        before = tree_hashes(parent_run.parent.parent)
        with pytest.raises(module().ParentSnapshotError) as rejected:
            module().inspect_parent(parent_run)
        assert rejected.value.code == "M61_PARENT_WAL_NOT_SEALED"
        assert tree_hashes(parent_run.parent.parent) == before
    finally:
        connection.close()


def test_schema_change_is_not_silently_migrated(parent_run):
    with sqlite3.connect(database_path(parent_run)) as connection:
        connection.execute("PRAGMA user_version=10")
    connection.close()
    refresh_manifest(parent_run)
    before = tree_hashes(parent_run.parent.parent)
    with pytest.raises(module().ParentSnapshotError) as rejected:
        module().inspect_parent(parent_run)
    assert rejected.value.code == "M61_PARENT_SCHEMA_UNSUPPORTED"
    assert tree_hashes(parent_run.parent.parent) == before


def test_completed_journal_without_matching_database_applied_marker_is_rejected(parent_run):
    connection = sqlite3.connect(database_path(parent_run))
    try:
        with connection:
            removed = connection.execute(
                "DELETE FROM audit WHERE category='privacy_applied'"
            ).rowcount
        assert removed > 0
    finally:
        connection.close()
    refresh_manifest(parent_run)
    before = tree_hashes(parent_run.parent.parent)
    with pytest.raises(module().ParentSnapshotError) as rejected:
        module().inspect_parent(parent_run)
    assert rejected.value.code == "M61_PARENT_JOURNAL_INVALID"
    assert tree_hashes(parent_run.parent.parent) == before


def test_parent_link_is_rejected_before_snapshot(parent_run, monkeypatch):
    original = Path.lstat

    def linked(path, *args, **kwargs):
        if path == parent_run:
            return SimpleNamespace(st_mode=stat.S_IFLNK, st_file_attributes=0)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "lstat", linked)
    with pytest.raises(module().ParentSnapshotError):
        module().inspect_parent(parent_run)


@pytest.mark.parametrize(
    "obstruction", ["existing_database", "unrelated_file", "missing_directory"]
)
def test_target_scope_must_be_fresh_and_never_cleaned_to_force_reuse(
    parent_run, tmp_path, obstruction
):
    evidence = module().inspect_parent(parent_run)
    target = tmp_path / "target" / "nianqing.sqlite3"
    if obstruction != "missing_directory":
        target.parent.mkdir()
        (target if obstruction == "existing_database" else target.parent / "other.txt").write_text(
            "retain-me"
        )
    before = tree_hashes(tmp_path)
    with pytest.raises(module().ParentSnapshotError) as rejected:
        module().clone_parent(evidence, target)
    assert rejected.value.code == "M61_TARGET_NOT_FRESH"
    assert tree_hashes(tmp_path) == before


def test_changed_parent_after_inspection_is_refused(parent_run, tmp_path):
    evidence = module().inspect_parent(parent_run)
    path = parent_run / "native-wire-requests.json"
    path.write_bytes(path.read_bytes() + b"\n")
    target = tmp_path / "target" / "nianqing.sqlite3"
    target.parent.mkdir()
    with pytest.raises(module().ParentSnapshotError) as rejected:
        module().clone_parent(evidence, target)
    assert rejected.value.code == "M61_PARENT_CHANGED"
    assert not target.exists()


def test_clone_failure_preserves_source_and_sanitizes_error(parent_run, tmp_path):
    evidence = module().inspect_parent(parent_run)
    before = tree_hashes(parent_run.parent.parent)
    target = tmp_path / "target" / "nianqing.sqlite3"
    target.parent.mkdir()

    def failed_factory(_path):
        raise OSError(SECRET)

    with pytest.raises(module().ParentSnapshotError) as rejected:
        module().clone_parent(evidence, target, storage_factory=failed_factory)
    assert SECRET not in str(rejected.value)
    assert tree_hashes(parent_run.parent.parent) == before


def test_clone_cannot_ignore_source_changed_during_its_work(parent_run, tmp_path):
    from nianqing.storage import Storage

    evidence = module().inspect_parent(parent_run)
    target = tmp_path / "target" / "nianqing.sqlite3"
    target.parent.mkdir()

    def raced_factory(path):
        store = Storage.for_synthetic_test(path)
        parent = parent_run / "native-wire-requests.json"
        parent.write_bytes(parent.read_bytes() + b"\n")
        return store

    with pytest.raises(module().ParentSnapshotError) as rejected:
        module().clone_parent(evidence, target, storage_factory=raced_factory)
    assert rejected.value.code == "M61_PARENT_CHANGED"


def test_partial_clone_cannot_be_used_as_a_new_fresh_target(parent_run, tmp_path):
    snapshot = module()
    evidence = snapshot.inspect_parent(parent_run)
    target = tmp_path / "target" / "nianqing.sqlite3"
    target.parent.mkdir()
    first = snapshot.clone_parent(evidence, target)
    saved = tree_hashes(target.parent)
    with pytest.raises(snapshot.ParentSnapshotError) as rejected:
        snapshot.clone_parent(evidence, target)
    assert rejected.value.code == "M61_TARGET_NOT_FRESH"
    assert tree_hashes(target.parent) == saved
    assert first.report["eligible_for_paid_continuation"] is False


@pytest.mark.parametrize("what", ["journal_binding", "revision_source", "unsealed_manifest"])
def test_inconsistent_database_provenance_is_refused_even_with_matching_hashes(parent_run, what):
    if what == "unsealed_manifest":
        manifest = read(parent_run / "manifest.json")
        manifest["artifact_hashing"]["complete"] = False
        write(parent_run / "manifest.json", manifest)
    else:
        connection = sqlite3.connect(database_path(parent_run))
        try:
            with connection:
                if what == "journal_binding":
                    connection.execute(
                        "UPDATE audit SET outcome=? WHERE category='privacy_registry'",
                        (json.dumps({"ledger_id": "f" * 32, "format": 1}),),
                    )
                else:
                    connection.execute(
                        "DELETE FROM memory_revision_provenance WHERE revision_id=(SELECT id FROM memory_revisions LIMIT 1)"
                    )
        finally:
            connection.close()
        refresh_manifest(parent_run)
    before = tree_hashes(parent_run.parent.parent)
    with pytest.raises(module().ParentSnapshotError):
        module().inspect_parent(parent_run)
    assert tree_hashes(parent_run.parent.parent) == before


def test_pending_privacy_intent_is_not_replayed_or_marked_complete(parent_run):
    from nianqing.privacy_journal import _checkpoint, _digest

    journal = database_path(parent_run).with_name("nianqing.sqlite3.privacy.json")
    document = read(journal)
    previous = _checkpoint(document)
    connection = sqlite3.connect(database_path(parent_run))
    try:
        memory_id, owner = connection.execute("SELECT id,owner FROM memories LIMIT 1").fetchone()
    finally:
        connection.close()
    pending = {
        "sequence": previous["sequence"] + 1,
        "previous_hash": previous["head"],
        "event_id": "f" * 32,
        "kind": "intent",
        "at": "2026-12-03T00:00:00+00:00",
        "schema": 9,
        "owner": owner,
        "targets": [{"memory_id": memory_id, "owner": owner}],
        "action": "privacy_deleted",
        "details": {},
    }
    pending["hash"] = _digest(pending)
    document["records"].append(pending)
    write(journal, document)
    refresh_manifest(parent_run)
    before = tree_hashes(parent_run.parent.parent)
    with pytest.raises(module().ParentSnapshotError) as rejected:
        module().inspect_parent(parent_run)
    assert rejected.value.code == "M61_PARENT_PENDING_PRIVACY_INTENT"
    assert tree_hashes(parent_run.parent.parent) == before
    assert read(journal)["records"][-1]["kind"] == "intent"


def test_evidence_accessors_do_not_mutate_frozen_private_payload(parent_run):
    evidence = module().inspect_parent(parent_run)
    question = evidence.failed_turn["question"]
    answer = evidence.completed_turns[0]["final_reply"]
    evidence.failed_turn["question"] = "changed caller copy"
    evidence.completed_turns[0]["final_reply"] = "changed caller copy"
    evidence.verification["eligible_for_paid_continuation"] = True
    assert evidence.failed_turn["question"] == question
    assert evidence.completed_turns[0]["final_reply"] == answer
    assert evidence.verification["eligible_for_paid_continuation"] is False
    assert question not in repr(evidence)
    assert answer not in repr(evidence)


def test_malformed_metadata_never_echoes_private_text(parent_run):
    path = parent_run / "manifest.json"
    path.write_text(SECRET, encoding="utf-8")
    with pytest.raises(module().ParentSnapshotError) as rejected:
        module().inspect_parent(parent_run)
    assert SECRET not in str(rejected.value)
    assert SECRET not in repr(rejected.value)


def test_failed_file_flush_leaves_quarantined_new_files_without_touching_parent(
    parent_run, tmp_path, monkeypatch
):
    snapshot = module()
    evidence = snapshot.inspect_parent(parent_run)
    before = tree_hashes(parent_run.parent.parent)
    target = tmp_path / "target" / "nianqing.sqlite3"
    target.parent.mkdir()

    def refused_flush(_descriptor):
        raise OSError(SECRET)

    with monkeypatch.context() as patched:
        patched.setattr(snapshot.os, "fsync", refused_flush)
        with pytest.raises(snapshot.ParentSnapshotError) as rejected:
            snapshot.clone_parent(evidence, target)
    assert SECRET not in str(rejected.value)
    assert target.exists()
    partial = tree_hashes(target.parent)
    assert tree_hashes(parent_run.parent.parent) == before
    with pytest.raises(snapshot.ParentSnapshotError) as reused:
        snapshot.clone_parent(evidence, target)
    assert reused.value.code == "M61_TARGET_NOT_FRESH"
    assert tree_hashes(target.parent) == partial


def test_concurrent_snapshots_never_overwrite_one_anothers_target(parent_run, tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    snapshot = module()
    evidence = snapshot.inspect_parent(parent_run)
    before = tree_hashes(parent_run.parent.parent)
    target = tmp_path / "target" / "nianqing.sqlite3"
    target.parent.mkdir()

    def attempt():
        try:
            return snapshot.clone_parent(evidence, target)
        except snapshot.ParentSnapshotError as error:
            return error

    with ThreadPoolExecutor(max_workers=2) as workers:
        outcomes = list(workers.map(lambda _index: attempt(), range(2)))
    accepted = [value for value in outcomes if not isinstance(value, Exception)]
    rejected = [value for value in outcomes if isinstance(value, snapshot.ParentSnapshotError)]
    assert len(accepted) == len(rejected) == 1
    assert accepted[0].report["eligible_for_paid_continuation"] is False
    assert rejected[0].code in {"M61_TARGET_NOT_FRESH", "M61_CLONE_FAILED"}
    with closing(sqlite3.connect(target)) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert (
            connection.execute("SELECT count(*) FROM events WHERE status='generated'").fetchone()[0]
            == 5
        )
    assert tree_hashes(parent_run.parent.parent) == before


@pytest.mark.parametrize("field", ["owner", "scope"])
def test_same_dialogue_body_cannot_hide_wrong_person_or_scene(parent_run, field):
    row = read(sequence_path(parent_run))["turns"][4]
    connection = sqlite3.connect(database_path(parent_run))
    try:
        with connection:
            connection.execute(
                f"UPDATE dialogue SET {field}=? WHERE event_id=?",
                ("synthetic-different-identity-or-scene", row["event_id"]),
            )
    finally:
        connection.close()
    refresh_manifest(parent_run)
    before = tree_hashes(parent_run.parent.parent)
    with pytest.raises(module().ParentSnapshotError):
        module().inspect_parent(parent_run)
    assert tree_hashes(parent_run.parent.parent) == before


@pytest.mark.parametrize(
    "unsafe_name", ["../outside.txt", "/outside.txt", "C:/outside.txt", "dir\\outside.txt"]
)
def test_manifest_cannot_redirect_parent_reads_outside_the_frozen_run(parent_run, unsafe_name):
    manifest = read(parent_run / "manifest.json")
    manifest["files"][unsafe_name] = "a" * 64
    write(parent_run / "manifest.json", manifest)
    before = tree_hashes(parent_run.parent.parent)
    with pytest.raises(module().ParentSnapshotError):
        module().inspect_parent(parent_run)
    assert tree_hashes(parent_run.parent.parent) == before


def test_restored_quarantine_cannot_be_laundered_by_diagnostic_copy(parent_run):
    database = database_path(parent_run)
    marker = database.with_name(database.name + ".restore-quarantine")
    marker.write_text("synthetic-restored-data-not-activated", encoding="utf-8")
    before = tree_hashes(parent_run.parent.parent)
    with pytest.raises(module().ParentSnapshotError):
        module().inspect_parent(parent_run)
    assert tree_hashes(parent_run.parent.parent) == before
    assert marker.exists()


def test_new_quarantine_after_inspection_blocks_clone_and_preserves_flag(parent_run, tmp_path):
    snapshot = module()
    evidence = snapshot.inspect_parent(parent_run)
    source = database_path(parent_run)
    marker = source.with_name(source.name + ".restore-quarantine")
    marker.write_text("synthetic-restore-not-activated", encoding="utf-8")
    target = tmp_path / "new-target" / "nianqing.sqlite3"
    target.parent.mkdir()
    before = tree_hashes(parent_run.parent.parent)
    with pytest.raises(snapshot.ParentSnapshotError) as rejected:
        snapshot.clone_parent(evidence, target)
    assert rejected.value.code == "M61_PARENT_CHANGED"
    assert not target.exists()
    assert tree_hashes(parent_run.parent.parent) == before
    assert marker.exists()


def test_complete_offline_cli_uses_both_frozen_sources_without_parent_writes(parent_run, tmp_path):
    """Actual CLI/child boundary; the parent is explicitly a test-double run."""
    before = tree_hashes(parent_run.parent.parent)
    output = tmp_path / "external-offline-diagnosis"
    environment = {
        key: value
        for key, value in os.environ.items()
        if key in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP"}
    }
    environment.update(
        PYTHONPATH=str(ROOT),
        PYTHONUTF8="1",
        PYTHONIOENCODING="utf-8",
        LD_LIBRARY_PATH=str(Path(sys.base_prefix) / "lib"),
    )
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "experiments.memory_m6.continuation",
            "diagnose",
            "--parent-run",
            str(parent_run),
            "--output",
            str(output),
        ],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=150,
        check=False,
    )
    assert result.returncode == 0, result.stdout
    metadata = json.loads(result.stdout)
    assert metadata["status"] == "OFFLINE_RECORDED_NOT_QUALIFIED"
    assert metadata["real_model_calls"] == 0 and metadata["parent_unchanged"] is True
    assert metadata["paid_continuation_enabled"] is False
    assert set(metadata["results"]) == {"legacy", "candidate"}
    for kind in ("legacy", "candidate"):
        assert metadata["results"][kind]["status"] == "NO_REPRODUCTION"
        assert metadata["results"][kind]["provider_request_count"] == 0
        comparison = read(output / kind / "replay/input-evidence-comparison.json")
        assert comparison["stable_inputs_match"] is True
        assert read(output / kind / "snapshot-verification.json")["journal_bytes_preserved"]
    assert (output / "control/diagnostic.started.json").is_file()
    assert (output / "control/diagnostic.finished.json").is_file()
    assert tree_hashes(parent_run.parent.parent) == before
    assert not (output / "native-wire-requests.json").exists()
