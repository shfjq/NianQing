"""Read-only-parent replay with synthetic prior replies, never a real model."""

import asyncio
import hashlib
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from experiments.memory_m6 import offline_replay

ROOT = Path(__file__).resolve().parents[1]
LEGACY = ROOT / "experiments/memory_m6/legacy-source64.zip"
SOURCE_MAP = ROOT / "experiments/memory_m6/legacy-source-map.json"


def isolated(tmp_path, body, *, legacy=False):
    selected = ROOT
    if legacy:
        selected = tmp_path / "legacy"
        selected.mkdir()
        index = json.loads(SOURCE_MAP.read_text())
        assert hashlib.sha256(LEGACY.read_bytes()).hexdigest() == index["archive_sha256"]
        with zipfile.ZipFile(LEGACY) as archive:
            assert set(archive.namelist()) == set(index["files"])
            for name, digest in index["files"].items():
                data = archive.read(name)
                assert hashlib.sha256(data).hexdigest() == digest
                path = selected / name
                assert path.resolve().is_relative_to(selected.resolve())
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
    script = r"""
import asyncio, copy, contextlib, gc, hashlib, importlib.util, json, logging, os, shutil, sqlite3, sys, tempfile
from dataclasses import replace
from pathlib import Path
logging.disable(10000)
loop = asyncio.new_event_loop() if sys.platform == 'win32' else None
def run(coro):
    return asyncio.run(coro, loop_factory=lambda: loop) if loop is not None else asyncio.run(coro)
def deny(event, arguments):
    if event in {'socket.connect', 'socket.connect_ex', 'socket.getaddrinfo'}:
        raise AssertionError('Offline replay tests must not contact a network or model')
sys.addaudithook(deny)
with tempfile.TemporaryDirectory(prefix='m61-replay-host-') as host:
    os.environ['ASTRBOT_ROOT'] = host
    os.environ['ASTRBOT_DISABLE_METRICS'] = '1'
    from experiments.memory_m6 import harness
    from astrbot.core.provider.entities import LLMResponse
    tool = Path(sys.argv[2])
    spec = importlib.util.spec_from_file_location('_m61_replay_tool', tool)
    offline_replay = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = offline_replay
    spec.loader.exec_module(offline_replay)
    work = Path(sys.argv[1])
    work.mkdir()
    original_scenarios = harness.sequences
    sequence = original_scenarios('minimum')[0]
    def digests(directory):
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in directory.iterdir() if p.is_file()}
    async def seeded_clone():
        async def fake(arguments):
            return LLMResponse(role='assistant', completion_text=(
                '{"memories":[]}' if '[NIANQING_MEMORY_EXTRACTION]' in arguments['system_prompt']
                else '这是一条明确标为测试替身的合成回复，并非真实模型结果。'))
        harness.sequences = lambda _plan='minimum': (replace(sequence, turns=sequence.turns[:5], restart_before_turn=None),)
        try:
            result = await harness.evaluate(output_dir=work/'parent', complete=fake,
                execution_kind='test_double', persistence_profile='synthetic-windows-file-sync-v1')
        finally:
            harness.sequences = original_scenarios
        assert result['status'] == 'COMPLETED'
        gc.collect()
        parent = json.loads((work/'parent'/('sequence-'+sequence.identifier+'.json')).read_text())
        assert len(parent['turns']) == 5 and parent['provider_calls'] == 9
        source = work/'parent'/parent['dataset_path']
        sealing = sqlite3.connect(source)
        try:
            assert sealing.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0] == 0
        finally:
            sealing.close()
        gc.collect()
        data = work/'clone'
        data.mkdir()
        Store = sys.modules[harness._plugin_class().__module__].Storage
        clone = Store.for_synthetic_test(data/'nianqing.sqlite3')
        before = digests(source.parent)
        src = sqlite3.connect(source.as_uri()+'?mode=ro&immutable=1', uri=True)
        dest = sqlite3.connect(clone.path)
        try:
            src.backup(dest)
        finally:
            dest.close()
            src.close()
        shutil.copyfile(source.with_name(source.name+'.privacy.json'), clone.privacy_journal_path)
        assert digests(source.parent) == before
        return clone, copy.deepcopy(parent['turns']), source.parent, before
    async def exercise():
        store, prior, parent_path, parent_before = await seeded_clone()
        original_event = harness._event
        original_trace = sys.gettrace()
"""
    script += "\n".join("        " + line for line in body.splitlines())
    script += r"""
    with open(os.devnull, 'w', encoding='utf-8') as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
        evidence = run(exercise())
print(json.dumps(evidence, ensure_ascii=False))
"""
    env = os.environ.copy()
    env.update(
        PYTHONPATH=str(selected),
        PYTHONUTF8="1",
        PYTHONIOENCODING="utf-8",
        LD_LIBRARY_PATH=str(Path(sys.base_prefix) / "lib"),
    )
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            script,
            str(tmp_path / "work"),
            str(ROOT / "experiments/memory_m6/offline_replay.py"),
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize("legacy", [False, True])
def test_actual_clone_preserves_prior_five_and_prepares_six_without_model(tmp_path, legacy):
    result = isolated(
        tmp_path,
        r"""
result = await offline_replay.replay_clone(store=store, previous_turns=prior,
    output_dir=work/'replay', attempt_id='m61-unit-six')
record = json.loads((work/'replay'/'replay-turn.json').read_text())
probes = json.loads((work/'replay'/'history-format-probes.json').read_text())
assert record['turns'][:5] == prior
assert digests(parent_path) == parent_before
assert harness._event is original_event and sys.gettrace() is original_trace
assert record['provider_calls'] == record['real_model_calls'] == 0
with store._connect() as conn:
    assert conn.execute('PRAGMA user_version').fetchone()[0] == 9
    assert conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
return {'result':result, 'turn_status':record['turns'][5]['status'],
    'calls':record['turns'][5]['calls'], 'probes':probes,
    'messages':record['turns'][5]['input']['history_message_count']}
""",
        legacy=legacy,
    )
    assert result["result"] == {
        "status": "NO_REPRODUCTION",
        "exception_type": None,
        "failure_stage": None,
        "primary_failure": None,
        "dispatch_started": True,
        "provider_request_count": 0,
    }
    assert result["turn_status"] == "PREPARED_NOT_SUBMITTED"
    assert len(result["calls"]) == 1 and result["calls"][0]["submission_status"] == "NOT_SUBMITTED"
    assert result["messages"] == 6
    if legacy:
        assert result["probes"]["status"] == "UNAVAILABLE_IN_SELECTED_SOURCE"
    else:
        assert len(result["probes"]["windows"]) == 6
        assert all(not row["formal_history_admission"] for row in result["probes"]["windows"])


@pytest.mark.parametrize(
    ("legacy", "expected_missing"), [(False, False), (True, False), (False, True)]
)
def test_exact_service_handler_observes_injected_prompt_error_without_body(
    tmp_path, legacy, expected_missing
):
    result = isolated(
        tmp_path,
        r"""
Base = harness._plugin_class()
class Faulted(Base):
    async def initialize(self):
        await super().initialize()
        def fail():
            raise TypeError('SYNTHETIC_PRIVATE_CANARY_NOT_A_REAL_ROOT_CAUSE')
        object.__setattr__(self.settings, 'system_prompt', fail)
harness._plugin_class = lambda: Faulted
try:
    result = await offline_replay.replay_clone(store=store, previous_turns=prior,
        output_dir=work/'replay', attempt_id='m61-injected-six', expected_input=EXPECTED_INPUT)
finally:
    harness._plugin_class = lambda: Base
record = json.loads((work/'replay'/'replay-turn.json').read_text())
assert record['turns'][:5] == prior
assert harness._event is original_event and sys.gettrace() is original_trace
assert digests(parent_path) == parent_before
return {'result':result, 'calls':len(record['turns'][5]['calls']),
    'event_status':record['turns'][5]['event_status']}
""".replace("EXPECTED_INPUT", "{}" if expected_missing else "None"),
        legacy=legacy,
    )
    assert result["result"]["status"] == ("UNKNOWN" if expected_missing else "REPRODUCED_EXCEPTION")
    assert result["result"]["exception_type"] == "TypeError"
    assert result["result"]["failure_stage"] == "prompt"
    assert result["result"]["dispatch_started"] is False
    assert result["result"]["provider_request_count"] == 0
    assert result["calls"] == 0 and result["event_status"] == "failed"


def test_cancellation_preserves_parent_and_restores_all_process_hooks(tmp_path):
    result = isolated(
        tmp_path,
        r"""
Base = harness._plugin_class()
entered = asyncio.Event()
class Paused(Base):
    async def initialize(self):
        await super().initialize()
        async def prepare(*args, **kwargs):
            entered.set()
            await asyncio.Event().wait()
        self.service.memory.prepare = prepare
harness._plugin_class = lambda: Paused
task = asyncio.create_task(offline_replay.replay_clone(store=store, previous_turns=prior,
    output_dir=work/'replay', attempt_id='m61-cancelled-six'))
await entered.wait()
task.cancel()
try:
    await task
except asyncio.CancelledError:
    pass
else:
    raise AssertionError('External cancellation must propagate')
finally:
    harness._plugin_class = lambda: Base
assert harness._event is original_event and sys.gettrace() is original_trace
assert digests(parent_path) == parent_before
return json.loads((work/'replay'/'offline-replay-metadata.json').read_text())
""",
    )
    assert result["status"] == "UNKNOWN"
    assert result["primary_failure"] == "CANCELLED"
    assert result["exception_type"] == "CancelledError"
    assert result["dispatch_started"] is False
    assert result["provider_request_count"] == 0


def test_replay_refuses_existing_output_and_restores_process_hooks(tmp_path):
    result = isolated(
        tmp_path,
        r"""
output = work/'existing'
output.mkdir()
(output/'keep.txt').write_text('synthetic preserved evidence')
try:
    await offline_replay.replay_clone(store=store, previous_turns=prior,
        output_dir=output, attempt_id='m61-existing-six')
except FileExistsError:
    pass
else:
    raise AssertionError('Existing output must not be overwritten')
assert (output/'keep.txt').read_text() == 'synthetic preserved evidence'
assert harness._event is original_event and sys.gettrace() is original_trace
assert digests(parent_path) == parent_before
return {'preserved':True}
""",
    )
    assert result == {"preserved": True}


def test_missing_history_helper_does_not_reconstruct_legacy_source_formula():
    result = offline_replay._format_probes(
        object(), SimpleNamespace(history=[]), "synthetic", object(), lambda _: "TypeError"
    )
    assert result == {
        "status": "UNAVAILABLE_IN_SELECTED_SOURCE",
        "formal_history_admission": False,
        "source_formula_not_copied": True,
    }


def comparison_input():
    return {
        "history": [{"role": "user", "content": "SYNTHETIC_PRIVATE_INPUT"}],
        "retained_history_rows": [
            {
                "row": {
                    "id": 8,
                    "event_id": "synthetic-prior-event",
                    "prompt": "SYNTHETIC_PRIVATE_INPUT",
                    "response": "SYNTHETIC_PRIVATE_REPLY",
                }
            }
        ],
        "read_receipt": {
            "memories": [
                ["synthetic-memory", "synthetic-version", "synthetic-source", "direct", ""]
            ]
        },
        "memory_prompt": "SYNTHETIC_PRIVATE_MEMORY",
        "auxiliary_prompts": {
            "persona_prompt": "SYNTHETIC_PRIVATE_PERSONA",
            "social_prompt": "SYNTHETIC_PRIVATE_RELATION",
            "activity_prompt": "SYNTHETIC_PRIVATE_ACTIVITY",
        },
    }


def test_stable_input_match_does_not_invent_original_dispatch_arguments():
    expected, actual = comparison_input(), comparison_input()
    expected["request_event"] = "old-attempt"
    actual["request_event"] = "new-attempt"
    actual["run_id"] = "new-run"
    result = offline_replay._input_comparison(expected, actual)
    assert result["stable_inputs_match"] is True
    assert result["original_dispatch_arguments"] == "UNKNOWN_NOT_RECORDED"
    assert result["gaps"] == [] and "SYNTHETIC_PRIVATE" not in json.dumps(result)


@pytest.mark.parametrize(
    "dimension",
    ["history", "retained_history_rows", "read_receipt", "memory_prompt", "auxiliary_prompts"],
)
def test_stable_input_missing_dimension_is_not_called_an_exact_replay(dimension):
    expected, actual = comparison_input(), comparison_input()
    del expected[dimension]
    result = offline_replay._input_comparison(expected, actual)
    assert result["stable_inputs_match"] is False and result["gaps"]
    assert "SYNTHETIC_PRIVATE" not in json.dumps(result)


@pytest.mark.parametrize(
    "dimension", ["history", "row_id", "revision", "memory_prompt", "social_prompt"]
)
def test_stable_input_changes_are_reported_without_disclosing_values(dimension):
    expected, actual = comparison_input(), comparison_input()
    if dimension == "history":
        actual["history"][0]["content"] = "SYNTHETIC_DIFFERENT_PRIVATE_CONTENT"
    elif dimension == "row_id":
        actual["retained_history_rows"][0]["row"]["id"] = 9
    elif dimension == "revision":
        actual["read_receipt"]["memories"][0][1] = "synthetic-new-version"
    elif dimension == "memory_prompt":
        actual["memory_prompt"] = "SYNTHETIC_DIFFERENT_PRIVATE_MEMORY"
    else:
        actual["auxiliary_prompts"]["social_prompt"] = "SYNTHETIC_DIFFERENT_PRIVATE_RELATION"
    result = offline_replay._input_comparison(expected, actual)
    assert result["stable_inputs_match"] is False and result["gaps"]
    assert "SYNTHETIC_PRIVATE" not in json.dumps(result)
    assert "SYNTHETIC_DIFFERENT" not in json.dumps(result)


def test_format_windows_do_not_claim_odd_history_is_admitted_by_d2():
    original = [
        {"role": "user" if index % 2 == 0 else "assistant", "content": f"synthetic-{index}"}
        for index in range(6)
    ]
    captured = SimpleNamespace(history=original)
    calls = []

    def helper(context, question, provider):
        calls.append(len(context.history))
        return {"contexts": context.history, "prompt": question, "provider": provider}

    result = offline_replay._format_probes(
        SimpleNamespace(_chat_arguments=helper),
        captured,
        "synthetic question",
        SimpleNamespace(PROVIDER="synthetic", _json_value=lambda value: value),
        lambda _: "TypeError",
    )
    assert calls == list(range(1, 7))
    assert captured.history is original and len(original) == 6
    assert all(not row["formal_history_admission"] for row in result["windows"])
    for index, row in enumerate(result["windows"], 1):
        assert row["status"] == "FORMAT_VALID_NOT_SUBMITTED"
        assert row["actual_llm_kwargs"]["contexts"] == original[-index:]


def test_proxy_observes_late_callback_replacement_and_restores_native_method():
    diagnostics = offline_replay._diagnostics_module().TurnDiagnostics(lambda: 0)

    async def original(**_kwargs):
        raise AssertionError("Native dispatch must never be called offline")

    inner = SimpleNamespace(llm_generate=original)
    proxy = offline_replay._DispatchContext(inner, diagnostics)

    async def fake(**kwargs):
        return kwargs["value"]

    proxy.llm_generate = fake
    assert asyncio.run(proxy.llm_generate(value="synthetic")) == "synthetic"
    assert diagnostics.snapshot()["dispatch_started"] is True
    assert diagnostics.snapshot()["provider_request_count"] == 0
    proxy.restore()
    assert inner.llm_generate is original


def test_simultaneous_replay_refuses_instead_of_racing_global_hooks(tmp_path):
    assert offline_replay._REPLAY_LOCK.acquire(blocking=False)
    try:
        with pytest.raises(PermissionError, match="^M61_REPLAY_ALREADY_ACTIVE$"):
            asyncio.run(
                offline_replay.replay_clone(
                    store=None, previous_turns=[], output_dir=tmp_path / "unused", attempt_id="unit"
                )
            )
    finally:
        offline_replay._REPLAY_LOCK.release()
    assert not (tmp_path / "unused").exists()


def test_strict_storage_is_rejected_before_files_or_plugin_initialization(tmp_path):
    from nianqing.storage import Storage

    store = Storage(tmp_path / "strict.sqlite3")
    with pytest.raises(PermissionError, match="^M61_REPLAY_SCOPE_NOT_ISOLATED$"):
        asyncio.run(
            offline_replay.replay_clone(
                store=store,
                previous_turns=[{} for _ in range(5)],
                output_dir=tmp_path / "unused",
                attempt_id="unit-strict",
            )
        )
    assert not store.path.exists()
    assert not store.privacy_journal_path.exists()
    assert not (tmp_path / "unused").exists()
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("report", [{}, {"synthetic_only": True}, None])
def test_missing_scope_declaration_is_rejected_without_side_effects(tmp_path, report):
    store = SimpleNamespace(persistence_report=lambda: report)
    with pytest.raises(PermissionError, match="^M61_REPLAY_SCOPE_NOT_ISOLATED$"):
        asyncio.run(
            offline_replay.replay_clone(
                store=store,
                previous_turns=[{} for _ in range(5)],
                output_dir=tmp_path / "unused",
                attempt_id="unit-missing",
            )
        )
    assert list(tmp_path.iterdir()) == []


def test_scope_inspection_error_is_sanitized_before_any_side_effect(tmp_path):
    def failed_report():
        raise RuntimeError("SYNTHETIC_PRIVATE_SCOPE_ERROR")

    with pytest.raises(PermissionError, match="^M61_REPLAY_SCOPE_NOT_ISOLATED$"):
        asyncio.run(
            offline_replay.replay_clone(
                store=SimpleNamespace(persistence_report=failed_report),
                previous_turns=[{} for _ in range(5)],
                output_dir=tmp_path / "unused",
                attempt_id="unit-unavailable",
            )
        )
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("attempt", ["", "../escape", "contains space", 3, None])
def test_bad_attempt_does_not_open_application_or_create_output(tmp_path, attempt):
    with pytest.raises(ValueError, match="^M61_REPLAY_INPUT_INVALID$"):
        asyncio.run(
            offline_replay.replay_clone(
                store=None, previous_turns=[], output_dir=tmp_path / "unused", attempt_id=attempt
            )
        )
    assert not (tmp_path / "unused").exists()
