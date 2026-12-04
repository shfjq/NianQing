"""Actual pinned host route over explicit test-double parents, not DSH results.

Every irreversible network barrier runs in a fresh process. Prior fixture replies
are generated only by the already published test fixture, never by the diagnostic
implementation or represented as real model responses.
"""

import hashlib
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
import test_m61_parent_snapshot as parent_fixtures

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "experiments/memory_m6"
SENSITIVE = "M62_SYNTHETIC_PRIVATE_EXCEPTION_MUST_NOT_BE_EXPORTED"
_SAFE_ENVIRONMENT_NAMES = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP")
parent_template = parent_fixtures.parent_template
parent_run = parent_fixtures.parent_run


def child_environment(environ):
    # Do not materialize or inspect ambient credentials before filtering.
    return {name: environ[name] for name in _SAFE_ENVIRONMENT_NAMES if name in environ}


def test_child_environment_does_not_enumerate_or_read_unapproved_values():
    class GuardedEnvironment(dict):
        def __init__(self):
            super().__init__(
                PATH="synthetic-bin", SYSTEMROOT="synthetic-root", PRIVATE_KEY=SENSITIVE
            )
            self.reads = []

        def __getitem__(self, name):
            assert name in _SAFE_ENVIRONMENT_NAMES
            self.reads.append(name)
            return super().__getitem__(name)

        def __iter__(self):
            raise AssertionError("Environment keys must not be enumerated")

        def items(self):
            raise AssertionError("Environment values must not be enumerated")

        def values(self):
            raise AssertionError("Environment values must not be enumerated")

    environ = GuardedEnvironment()
    result = child_environment(environ)
    assert result == {"PATH": "synthetic-bin", "SYSTEMROOT": "synthetic-root"}
    assert environ.reads == ["PATH", "SYSTEMROOT"]
    assert SENSITIVE not in json.dumps(result)


def frozen_source(tmp_path, source_kind):
    archive, index = {
        "legacy": ("legacy-source64.zip", "legacy-source-map.json"),
        "candidate": ("candidate-source2d.zip", "candidate-source-map.json"),
    }[source_kind]
    data = (TOOLS / archive).read_bytes()
    mapping = json.loads((TOOLS / index).read_text(encoding="utf-8"))
    assert hashlib.sha256(data).hexdigest() == mapping["archive_sha256"]
    selected = tmp_path / ("selected-" + source_kind)
    selected.mkdir()
    with zipfile.ZipFile(TOOLS / archive) as source:
        assert source.testzip() is None
        assert set(source.namelist()) == set(mapping["files"])
        for name, digest in mapping["files"].items():
            blob = source.read(name)
            assert hashlib.sha256(blob).hexdigest() == digest
            target = selected / name
            assert target.resolve().is_relative_to(selected.resolve())
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(blob)
    return selected


SCRIPT = r"""
import asyncio, contextlib, copy, gc, hashlib, importlib, json, logging, os, sqlite3, sys, types
from pathlib import Path
parent = Path(sys.argv[1]); work = Path(sys.argv[2]); work.mkdir()
host = work/'host'; host.mkdir()
os.environ['ASTRBOT_ROOT'] = str(host)
os.environ['ASTRBOT_DISABLE_METRICS'] = '1'
logging.disable(10000)
loop = asyncio.new_event_loop()
asyncio.set_event_loop(loop)
package = types.ModuleType('_nianqing_m62_tools')
package.__path__ = [sys.argv[3]]
sys.modules[package.__name__] = package
guard_module = importlib.import_module(package.__name__ + '.network_barrier')
barrier = guard_module.NetworkBarrier(synthetic_only=True).install()

def files(path):
    return {p.relative_to(path).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(path.rglob('*')) if p.is_file()}

def state(store):
    excluded = {'settings','runs','events','audit','runtime_state','recoveries','sqlite_sequence'}
    result = {}
    with store._connect() as conn:
        tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        assert {'memories','memory_revisions','dialogue','dialogue_read_receipts',
                'social_events','persona','persona_history','goals','goal_history'} <= set(tables)
        for name in sorted(set(tables) - excluded):
            rows = conn.execute('SELECT * FROM "' + name.replace('"','""') + '"').fetchall()
            encoded = []
            for row in rows:
                values = [{'blob': value.hex()} if type(value) is bytes else value for value in row]
                encoded.append(json.dumps(values, sort_keys=True, ensure_ascii=False, allow_nan=False))
            result[name] = {'count':len(encoded), 'sha256':hashlib.sha256(
                json.dumps(sorted(encoded), ensure_ascii=False).encode()).hexdigest()}
    return result

def events(store):
    with store._connect() as conn:
        return {row['id']: dict(row) for row in conn.execute('SELECT * FROM events')}

async def execute():
    with barrier.client_construction():
        snapshot = importlib.import_module(package.__name__ + '.parent_snapshot')
        engine = importlib.import_module(package.__name__ + '.real_chain')
        native = importlib.import_module(package.__name__ + '.native_route')
        from experiments.memory_m6 import harness
        from astrbot.core.star.context import Context
        klass = harness._plugin_class()
        Store = sys.modules[klass.__module__].Storage
        before = files(parent.parent.parent)
        evidence = snapshot.inspect_parent(parent)
        assert evidence.verified is False
        assert 'parent_not_real_provider' in evidence.gaps
        data = work/'state'; data.mkdir()
        clone = snapshot.clone_parent(evidence, data/'nianqing.sqlite3',
                                      storage_factory=Store.for_synthetic_test)
        store = clone.store
        state_before = state(store)
        event_before = events(store)
        previous = copy.deepcopy(list(evidence.completed_turns))
        expected = copy.deepcopy(evidence.failed_turn['input'])
        identity = copy.deepcopy(evidence.failed_turn['identity'])
        route = await native.create_route(host, barrier)
        assert type(route.context) is Context
        mutation_info = {}
MUTATE
        try:
            result = await engine.diagnose_clone(
                store=store, previous_turns=previous, expected_input=expected,
                expected_identity=identity, output_dir=work/'replay',
                attempt_id='m62-explicit-synthetic-attempt', route=route, barrier=barrier)
        finally:
            await route.close()
        gc.collect()
        state_after = state(store)
        event_after = events(store)
        original_events_unchanged = all(event_after.get(k) == v for k,v in event_before.items())
        new_events = [v for k,v in event_after.items() if k not in event_before]
        source_unchanged = files(parent.parent.parent) == before
        journal_unchanged = Path(store.privacy_journal_path).read_bytes() == evidence.journal_path.read_bytes()
        preserving_records = []
        sensitive_metadata_seen = False
        for artifact in sorted((work/'replay').rglob('*.json')):
            raw = artifact.read_text(encoding='utf-8')
            sensitive_metadata_seen |= 'M62_SYNTHETIC_PRIVATE_EXCEPTION_MUST_NOT_BE_EXPORTED' in raw
            value = json.loads(raw)
            if type(value) is dict and type(value.get('turns')) is list and len(value['turns']) == 6:
                preserving_records.append(value['turns'][:5] == previous)
        with store._connect() as conn:
            sensitive_metadata_seen |= any('M62_SYNTHETIC_PRIVATE_EXCEPTION_MUST_NOT_BE_EXPORTED' in row[0]
                for row in conn.execute('SELECT outcome FROM audit'))
        output = {
            'result':result,
            'barrier':barrier.snapshot(),
            'route':route.receipt(),
            'test_double_parent':True,
            'parent_verified':evidence.verified,
            'source_unchanged':source_unchanged,
            'journal_unchanged':journal_unchanged,
            'cognitive_state_unchanged':state_before == state_after,
            'original_events_unchanged':original_events_unchanged,
            'new_event_statuses':[r['status'] for r in new_events],
            'prior_record_preservation':preserving_records,
            'actual_context_type':type(route.context) is Context,
            'sensitive_metadata_seen':sensitive_metadata_seen,
            'mutation_info':mutation_info,
        }
        assert previous == list(evidence.completed_turns)
        return output

with open(os.devnull, 'w', encoding='utf-8') as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
    observed = asyncio.run(execute(), loop_factory=lambda:loop)
print(json.dumps(observed, sort_keys=True, ensure_ascii=False))
"""


def isolated(parent, tmp_path, *, source_kind="candidate", mutation="pass", expected_denials=0):
    selected = frozen_source(tmp_path, source_kind)
    script = SCRIPT.replace(
        "MUTATE", "\n".join("        " + line for line in mutation.splitlines())
    )
    environment = child_environment(os.environ)
    environment.update(
        PYTHONPATH=str(selected),
        PYTHONUTF8="1",
        PYTHONIOENCODING="utf-8",
        PYTHONDONTWRITEBYTECODE="1",
        LD_LIBRARY_PATH=str(Path(sys.base_prefix) / "lib"),
    )
    response = subprocess.run(
        [sys.executable, "-c", script, str(parent), str(tmp_path / "child"), str(TOOLS)],
        cwd=selected,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert SENSITIVE not in response.stdout + response.stderr
    assert response.returncode == 0, (response.returncode, response.stdout, response.stderr)
    result = json.loads(response.stdout)
    assert result["test_double_parent"] is True and result["parent_verified"] is False
    assert result["source_unchanged"] is True
    assert result["cognitive_state_unchanged"] is True
    assert result["original_events_unchanged"] is True
    assert result["journal_unchanged"] is True
    assert result["sensitive_metadata_seen"] is False
    assert result["barrier"]["provider_request_count"] == 0
    assert result["barrier"]["network_denial_count"] == expected_denials
    assert result["result"]["real_model_calls"] == 0
    assert result["result"]["original_root_cause_confirmed"] is False
    assert result["result"]["paid_continuation_enabled"] is False
    return result


@pytest.mark.parametrize("source_kind", ["legacy", "candidate"])
def test_real_host_route_stops_only_at_http_and_preserves_exact_parent(
    parent_run, tmp_path, source_kind
):
    result = isolated(parent_run, tmp_path, source_kind=source_kind)
    assert result["actual_context_type"] is True
    assert result["result"]["classification"] == "B_EXPECTED_HTTP_INTERCEPT_NO_REPRODUCTION"
    assert result["result"]["diagnostics"] == {
        "exception_type": None,
        "failure_stage": None,
        "primary_failure": None,
        "dispatch_started": True,
        "provider_request_count": 0,
    }
    assert result["result"]["expected_interception"] is True
    assert result["result"]["input_evidence_match"] is True
    assert result["barrier"]["http_transport_interceptions"] == 1
    assert result["barrier"]["expected_http_stops"] == 1
    assert result["route"]["native_context_calls"] == 1
    assert result["route"]["native_outer_error_handler_calls"] == 0
    assert result["route"]["real_model_responses"] == 0
    assert result["new_event_statuses"] == ["cancelled"]
    assert result["prior_record_preservation"] and all(result["prior_record_preservation"])


@pytest.mark.parametrize("source_kind", ["legacy", "candidate"])
@pytest.mark.parametrize(
    ("fault", "kind", "stage"),
    [("after_capture", "RuntimeError", "prompt"), ("kwargs", "TypeError", "dispatch")],
)
def test_distinct_pre_http_faults_are_safe_a_evidence_not_expected_stops(
    parent_run, tmp_path, source_kind, fault, kind, stage
):
    if fault == "after_capture":
        mutation = r"""
original_save = harness._CaseFile.save
raised = [False]
def fail_after_snapshot(self, value):
    original_save(self, value)
    turns = value.get('turns') if type(value) is dict else None
    if (not raised[0] and type(turns) is list and turns and
        turns[-1].get('ordinal') == 6 and turns[-1].get('input') is not None and
        turns[-1].get('calls') == []):
        raised[0] = True
        raise RuntimeError('M62_SYNTHETIC_PRIVATE_EXCEPTION_MUST_NOT_BE_EXPORTED')
harness._CaseFile.save = fail_after_snapshot
"""
    else:
        mutation = r"""
original_json = harness._json_value
def fail_kwargs(value):
    if type(value) is dict and 'chat_provider_id' in value:
        raise TypeError('M62_SYNTHETIC_PRIVATE_EXCEPTION_MUST_NOT_BE_EXPORTED')
    return original_json(value)
harness._json_value = fail_kwargs
"""
    result = isolated(parent_run, tmp_path, source_kind=source_kind, mutation=mutation)
    assert result["result"]["classification"] == "A_PRE_HTTP_PLUGIN_EXCEPTION"
    assert result["result"]["expected_interception"] is False
    assert result["result"]["input_evidence_match"] is True
    observed = result["result"]["diagnostics"]
    assert observed["exception_type"] == kind
    assert observed["failure_stage"] == stage
    assert observed["primary_failure"] == stage.upper() + "_FAILED"
    assert observed["dispatch_started"] is (stage == "dispatch")
    assert observed["provider_request_count"] == 0
    assert result["barrier"]["http_transport_interceptions"] == 0
    assert result["route"]["native_context_calls"] == 0
    assert result["new_event_statuses"] == ["failed"]


@pytest.mark.parametrize(
    "mutation",
    [
        "identity['actor'] = 'different-synthetic-person'",
        "identity['scope'] = 'different-synthetic-room'",
        "expected['memory_prompt'] += '\\nAn explicitly mismatched synthetic input'",
        "expected['history'][0]['content'] += 'explicitly different synthetic history'",
        "expected['read_receipt']['memories'].append(['synthetic-missing-memory', 'synthetic-missing-revision', 'synthetic-missing-source', 0, 0])",
    ],
)
def test_unmatched_input_or_identity_cannot_reach_native_dispatch(parent_run, tmp_path, mutation):
    result = isolated(parent_run, tmp_path, mutation=mutation)
    assert result["result"]["classification"] == "C_EXACT_RECONSTRUCTION_UNVERIFIED"
    assert result["result"]["expected_interception"] is False
    assert result["barrier"]["http_transport_interceptions"] == 0
    assert result["route"]["native_context_calls"] == 0
    assert result["route"]["real_model_requests"] == 0
    assert result["route"]["real_model_responses"] == 0


def test_source_selected_parent_is_never_upgraded_to_real_acceptance(parent_run, tmp_path):
    result = isolated(parent_run, tmp_path)
    assert result["parent_verified"] is False
    assert result["test_double_parent"] is True
    assert result["result"]["original_root_cause_confirmed"] is False
    assert result["result"]["paid_continuation_enabled"] is False
    assert result["route"]["fake_credentials_only"] is True
    assert result["route"]["production_configuration_read"] is False


@pytest.mark.parametrize("source_kind", ["legacy", "candidate"])
def test_cancelled_attempt_remains_unverified_and_does_not_replay_history(
    parent_run, tmp_path, source_kind
):
    result = isolated(
        parent_run,
        tmp_path,
        source_kind=source_kind,
        mutation=r"""
async def cancelled(_arguments):
    raise asyncio.CancelledError('M62_SYNTHETIC_PRIVATE_EXCEPTION_MUST_NOT_BE_EXPORTED')
route.complete = cancelled
""",
    )
    assert result["result"]["classification"] == "C_EXACT_RECONSTRUCTION_UNVERIFIED"
    assert result["result"]["expected_interception"] is False
    assert result["result"]["diagnostics"]["exception_type"] == "CancelledError"
    assert result["barrier"]["http_transport_interceptions"] == 0
    assert result["route"]["native_context_calls"] == 0
    assert result["new_event_statuses"] == ["interrupted"]


def test_same_signal_class_with_different_identity_cannot_fake_expected_stop(parent_run, tmp_path):
    result = isolated(
        parent_run,
        tmp_path,
        mutation=r"""
async def forged_stop(_arguments):
    raise guard_module.ExpectedHTTPStop()
route.complete = forged_stop
""",
    )
    assert result["result"]["classification"] == "C_EXACT_RECONSTRUCTION_UNVERIFIED"
    assert result["result"]["expected_interception"] is False
    assert result["barrier"]["http_transport_interceptions"] == 0
    assert result["barrier"]["expected_http_stops"] == 0
    assert result["route"]["native_context_calls"] == 0
    assert result["new_event_statuses"] == ["cancelled"]


def test_client_transport_replacement_is_c_and_never_calls_another_channel(parent_run, tmp_path):
    result = isolated(
        parent_run,
        tmp_path,
        mutation=r"""
class NotATransport:
    async def aclose(self):
        pass
route.provider.client._client._transport = NotATransport()
""",
    )
    assert result["result"]["classification"] == "C_EXACT_RECONSTRUCTION_UNVERIFIED"
    assert result["result"]["expected_interception"] is False
    assert result["barrier"]["http_transport_interceptions"] == 0
    assert "M62_CLIENT_NOT_GUARDED" in result["barrier"]["violation_codes"]
    assert result["route"]["native_context_calls"] == 0
    assert result["new_event_statuses"] == ["cancelled"]


def test_transport_stop_plus_failed_cleanup_is_not_b_or_success(parent_run, tmp_path):
    result = isolated(
        parent_run,
        tmp_path,
        mutation=r"""
async def cannot_finish(*_arguments, **_options):
    raise sqlite3.OperationalError('M62_SYNTHETIC_PRIVATE_EXCEPTION_MUST_NOT_BE_EXPORTED')
store.finish = cannot_finish
""",
    )
    assert result["result"]["classification"] == "C_EXACT_RECONSTRUCTION_UNVERIFIED"
    assert result["result"]["expected_interception"] is True
    assert result["result"]["cleanup_verified"] is False
    assert result["barrier"]["http_transport_interceptions"] == 1
    assert result["route"]["native_context_calls"] == 1
    assert result["new_event_statuses"] == ["processing"]


def test_unexpected_socket_creation_is_c_before_os_and_never_model_success(parent_run, tmp_path):
    result = isolated(
        parent_run,
        tmp_path,
        expected_denials=1,
        mutation=r"""
async def network_attempt(_arguments):
    import socket
    socket.socket()
route.complete = network_attempt
""",
    )
    assert result["result"]["classification"] == "C_EXACT_RECONSTRUCTION_UNVERIFIED"
    assert result["result"]["expected_interception"] is False
    assert result["barrier"]["http_transport_interceptions"] == 0
    assert result["barrier"]["network_denial_events"] == ["socket.__new__"]
    assert "M62_NETWORK_ATTEMPT_BLOCKED" in result["barrier"]["violation_codes"]
    assert result["route"]["native_context_calls"] == 0
    assert result["new_event_statuses"] == ["cancelled"]
