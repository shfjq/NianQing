"""M6 native CLI and isolated policy diagnostics; no model requests or OS reboots.

The Windows matrix executes the native cases on Windows. Explicit platform
helper simulations below only test policy decisions and error preservation.
"""

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from experiments.daily_provider_eval.config import ConfigurationError
from experiments.memory_m6.__main__ import _seal_databases
from experiments.memory_m6.config import M6Profile, campaign_sha256, persistence_contract
from nianqing.config import Settings
from nianqing.privacy_journal import PrivacyJournal
from nianqing.storage import Storage

ROOT = Path(__file__).resolve().parents[1]
STRICT = "production-strict-v1"
SYNTHETIC = "synthetic-windows-file-sync-v1"


def environment():
    allowed = {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "TMPDIR"}
    result = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    result.update(PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    if os.name != "nt":
        result["LD_LIBRARY_PATH"] = str(Path(sys.base_prefix) / "lib")
    return result


def execute_child(tmp_path, mode):
    output = tmp_path / "isolated-output"
    code = r"""
import asyncio, contextlib, importlib, io, json, socket, sys
from pathlib import Path
from types import SimpleNamespace
# Windows Proactor creates a stdlib-only localhost socketpair. Bootstrap that
# OS resource before importing any plugin, then deny every connection/DNS call.
native_loop = asyncio.new_event_loop() if sys.platform == 'win32' else None
original_run = asyncio.run
if native_loop is not None:
    def run_with_native_loop(coroutine, **kwargs):
        assert 'loop_factory' not in kwargs
        return original_run(coroutine, loop_factory=lambda: native_loop, **kwargs)
    asyncio.run = run_with_native_loop
network_denials = 0
def deny(event, args):
    global network_denials
    if event in {'socket.connect', 'socket.connect_ex', 'socket.getaddrinfo'}:
        network_denials += 1
        raise AssertionError('Persistence preparation must not use a network')
sys.addaudithook(deny)
probe = socket.socket()
try:
    try:
        probe.connect(('127.0.0.1', 9))
    except AssertionError:
        pass
    else:
        raise AssertionError('The installed guard allowed a connection')
    try:
        socket.getaddrinfo('m6-unit.invalid', 443)
    except AssertionError:
        pass
    else:
        raise AssertionError('The installed guard allowed DNS')
finally:
    probe.close()
assert network_denials == 2
from experiments.memory_m6 import __main__ as entry
mode, output = sys.argv[1], Path(sys.argv[2])
capture = io.StringIO()
if mode in {'native-default', 'native-synthetic'}:
    args = ['prepare', '--plan', 'minimum', '--output', str(output)]
    if mode == 'native-synthetic':
        args += ['--persistence-profile', 'synthetic-windows-file-sync-v1']
    with contextlib.redirect_stdout(capture):
        exit_code = entry.main(args)
    result = json.loads(capture.getvalue())
else:
    from experiments.daily_provider_eval.__main__ import fresh_output
    from experiments.memory_m5.__main__ import private_host
    from experiments.memory_m6 import harness
    with contextlib.redirect_stdout(capture), private_host():
        plugin = harness._plugin_class()
        prefix = plugin.__module__.rsplit('.', 1)[0] + '.nianqing'
        native_persistence = importlib.import_module(prefix + '.persistence')
        profile = 'production-strict-v1'
        if mode.startswith('simulated-windows'):
            native_persistence._is_windows = lambda: True
            if mode.endswith('synthetic'):
                profile = 'synthetic-windows-file-sync-v1'
        elif mode == 'publication-then-failure':
            profile = 'synthetic-windows-file-sync-v1'
            native_journal = importlib.import_module(prefix + '.privacy_journal')
            original = native_journal.PrivacyJournal._write
            def publish_then_fail(self, document, *, exclusive=False):
                original(self, document, exclusive=exclusive)
                raise native_journal.JournalError('Privacy journal write failed')
            native_journal.PrivacyJournal._write = publish_then_fail
        else:
            raise AssertionError('Unknown synthetic test mode')
        result = asyncio.run(entry.execute(SimpleNamespace(command='prepare',
            plan='minimum', persistence_profile=profile), fresh_output(output)))
    exit_code = 0 if result['status'] == 'PREPARED_ONLY' else 2
assert network_denials == 2, 'Plugin attempted an unexpected network operation'
print(json.dumps({'exit_code': exit_code, 'result': result,
                  'fixture_network_denials': network_denials}, ensure_ascii=False))
"""
    process = subprocess.run(
        [sys.executable, "-c", code, mode, str(output)],
        cwd=tmp_path,
        env=environment(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=90,
        check=False,
    )
    assert process.returncode == 0, process.stderr
    result = json.loads(process.stdout)
    assert result["fixture_network_denials"] == 2
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    return output, result, manifest


def test_production_default_and_original_example_switches_remain_strict(tmp_path):
    assert M6Profile().persistence_profile == STRICT
    assert "persistence_profile" not in Settings.model_fields
    store = Storage(tmp_path / "not-created.sqlite3")
    assert store.persistence.profile == STRICT
    assert not store.path.exists()
    for name in ("minimum", "recommended"):
        data = json.loads(
            (ROOT / f"experiments/memory_m6/profile.{name}.example.json").read_text(
                encoding="utf-8"
            )
        )
        profile = M6Profile.model_validate(data)
        assert profile.persistence_profile == STRICT
        assert not profile.allow_calls and not profile.allow_cloud


def test_environment_contract_is_separate_from_unchanged_conversation_budget():
    assert campaign_sha256() == "2c337ffa829594798b54d2c7b7fd9f8b65e2f48ac79531b9e3bf08a8b1cb1b8a"
    assert persistence_contract(STRICT)["sha256"] != persistence_contract(SYNTHETIC)["sha256"]
    for name in (STRICT, SYNTHETIC):
        record = persistence_contract(name)
        assert record["requested_profile"] == name and record["synthetic_only"]
        assert record["campaign_fingerprint_includes_persistence"] is False
    with pytest.raises(ValidationError):
        M6Profile(persistence_profile="ignore_all_io_errors")
    with pytest.raises(ConfigurationError):
        persistence_contract("production_allow_missing_directory")


@pytest.mark.parametrize("mode", ["native-default", "native-synthetic"])
def test_native_m6_cli_checks_schema_wal_journal_and_explicit_policy(tmp_path, mode):
    output, process, record = execute_child(tmp_path, mode)
    expected = STRICT if mode == "native-default" else SYNTHETIC
    assert record["persistence_profile"] == expected
    assert record["real_model_calls"] == 0 and record["responses_received"] == 0
    if os.name == "nt" and mode == "native-default":
        assert process["exit_code"] == 2
        assert record["reason"] == "directory_durability_unavailable"
        assert record["primary_failure"]["reason"] == record["reason"]
        assert not list(output.rglob("*.sqlite3"))
        assert not list(output.rglob("*.privacy.json"))
        return
    assert process["exit_code"] == 0 and record["status"] == "PREPARED_ONLY"
    assert record.get("primary_failure") is None
    assert len(record["initialization"]) == len(record["persistence_reports"]) == 2
    for initialization in record["initialization"]:
        assert initialization["status"] == "INITIALIZED"
        checks = initialization["checks"]
        assert set(checks) == {
            "sqlite_schema",
            "sqlite_wal",
            "privacy_journal",
            "persistence_policy",
        }
        assert all(value["status"] == "PASSED" for value in checks.values())
        assert checks["sqlite_schema"]["observed"] == 9
        assert checks["sqlite_wal"]["observed"] == "wal"
        assert (
            checks["privacy_journal"]["initialized"]
            and checks["privacy_journal"]["binding_verified"]
        )
    for row in record["persistence_reports"]:
        report = row["report"]
        assert report["profile"] == expected
        assert report["capabilities"]["directory_sync"] is (os.name != "nt")
        operations = report["observed_operations"]
        assert operations["file_fsync"]["succeeded"] >= 1
        assert operations["no_replace_publish"]["succeeded"] == 1
        assert operations["directory_sync"]["attempted"] == (0 if os.name == "nt" else 1)
        assert not report["hardware_power_loss_verified"]
        assert not report["windows_acl_verified"]
    for path, expected_hash in record["files"].items():
        assert hashlib.sha256((output / path).read_bytes()).hexdigest() == expected_hash
    for path in output.rglob("*.sqlite3"):
        with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as connection:
            assert connection.execute("PRAGMA user_version").fetchone()[0] == 9
            assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
            assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            settings = json.loads(connection.execute("SELECT value FROM settings").fetchone()[0])
            assert "persistence_profile" not in settings
            assert not connection.execute("SELECT 1 FROM dialogue").fetchall()


@pytest.mark.parametrize("suffix", ["strict", "synthetic"])
def test_simulated_windows_capability_is_never_confused_with_schema(tmp_path, suffix):
    output, process, record = execute_child(tmp_path, "simulated-windows-" + suffix)
    assert record["real_model_calls"] == record["wire_request_attempts"] == 0
    if suffix == "strict":
        assert process["exit_code"] == 2
        assert record["primary_failure"]["reason"] == "directory_durability_unavailable"
        assert record["reason"] != "M6_SCHEMA_UNSUPPORTED"
        assert not list(output.rglob("*.sqlite3"))
    else:
        assert process["exit_code"] == 0 and record["status"] == "PREPARED_ONLY"
        for row in record["persistence_reports"]:
            report = row["report"]
            assert report["platform"] == "windows" and report["synthetic_only"]
            assert report["directory_durability"] == "unavailable"
            assert report["capabilities"]["directory_sync"] is False
            assert report["observed_operations"]["directory_sync"] == {
                "attempted": 0,
                "succeeded": 0,
            }


def test_journal_publication_failure_retains_primary_reason_and_rolled_back_database(tmp_path):
    output, process, record = execute_child(tmp_path, "publication-then-failure")
    assert process["exit_code"] == 2
    assert record["real_model_calls"] == record["wire_request_attempts"] == 0
    assert record["primary_failure"]["reason"] == record["reason"] == "M6_JOURNAL_UNAVAILABLE"
    assert record["database_sealing"]["status"] == "REFUSED_INITIALIZATION_INCOMPLETE"
    assert record["database_sealing"]["failure"] == "M6_INITIALIZATION_INCOMPLETE"
    assert record["database_sealing"]["databases"] == []
    assert record["artifact_hashing"]["complete"] is False and record["files"] == {}
    assert record["database_sealing"]["diagnostics"][0]["schema"] == 0
    assert len(list(output.rglob("*.privacy.json"))) == 1  # No silent cleanup or rebinding.
    assert "M6_STATE_DATABASE_NOT_COMPATIBLE" not in json.dumps(record)


@pytest.mark.parametrize(
    ("schema", "wal", "reason"),
    [(8, True, "M6_SCHEMA_UNSUPPORTED"), (9, False, "M6_WAL_INCOMPATIBLE")],
)
def test_schema_and_wal_failures_have_independent_codes(tmp_path, schema, wal, reason):
    database = tmp_path / "state" / "case" / "data.sqlite3"
    database.parent.mkdir(parents=True)
    with sqlite3.connect(database) as connection:
        connection.execute(f"PRAGMA user_version={schema}")
        if wal:
            connection.execute("PRAGMA journal_mode=WAL")
    with pytest.raises(ConfigurationError, match=reason):
        _seal_databases(tmp_path, expected_count=1)


def test_partial_initialization_inspection_does_not_relabel_or_mutate_schema_zero(tmp_path):
    database = tmp_path / "state" / "partial" / "data.sqlite3"
    database.parent.mkdir(parents=True)
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE synthetic(value TEXT)")
    before = database.read_bytes()
    result = _seal_databases(tmp_path, initialization_complete=False)
    assert result["status"] == "REFUSED_INITIALIZATION_INCOMPLETE"
    assert result["diagnostics"][0]["schema"] == 0
    assert result["transient_exclusions"] == result["databases"] == []
    assert database.read_bytes() == before


@pytest.mark.parametrize("after_publish", [False, True])
def test_native_process_exit_leaves_whole_old_or_new_journal_not_a_partial_document(
    tmp_path, after_publish
):
    """Real process exit tests visibility, never physical power-loss durability."""
    script = r"""
import json, os, sys
from pathlib import Path
from nianqing.storage import Storage
def deny(event, args):
    if event in {'socket.connect', 'socket.connect_ex', 'socket.getaddrinfo'}:
        raise AssertionError('Crash tests cannot use a network')
sys.addaudithook(deny)
root, after = Path(sys.argv[1]), sys.argv[2] == 'true'
root.mkdir()
store = Storage.for_synthetic_test(root/'state.sqlite3')
journal = store.privacy_journal
journal.create()
(root.parent/'before.json').write_text(json.dumps(journal.checkpoint()), encoding='utf-8')
original = os.replace
def crash(source, destination):
    if after:
        original(source, destination)
    os._exit(38 if after else 37)
os.replace = crash
journal.backup('b' * 64, schema=9)
raise AssertionError('The injected process exit did not happen')
"""
    directory = tmp_path / "synthetic-crash"
    process = subprocess.run(
        [sys.executable, "-c", script, str(directory), str(after_publish).lower()],
        cwd=tmp_path,
        env=environment(),
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert process.returncode == (38 if after_publish else 37), process.stderr
    journal = PrivacyJournal(directory / "state.sqlite3.privacy.json")
    before = json.loads((tmp_path / "before.json").read_text(encoding="utf-8"))
    records = journal.load()  # Read-only diagnostics work without a weaker writer token.
    if after_publish:
        assert len(records) == 1 and records[0]["kind"] == "backup"
        assert journal.checkpoint()["sequence"] == 1
        assert not list(directory.glob("*.tmp"))
    else:
        assert records == [] and journal.checkpoint() == before
        assert len(list(directory.glob("*.tmp"))) == 1  # No destructor fabricated cleanup.
    assert not (directory / "state.sqlite3").exists()
