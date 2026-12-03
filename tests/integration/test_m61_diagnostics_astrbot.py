"""M6.1 boundaries with pinned AstrBot, synthetic SQLite and explicit doubles.

Faults below are deliberately injected. They demonstrate observability and
non-unique symptoms; none is represented as the cause of the old DSH failure.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]
FIELDS = {
    "exception_type",
    "failure_stage",
    "primary_failure",
    "dispatch_started",
    "provider_request_count",
}

SCRIPT = r"""
import asyncio, contextlib, copy, importlib, json, logging, os, sqlite3, sys
from dataclasses import replace
from pathlib import Path
root = Path(sys.argv[1])
mode = sys.argv[2]
root.mkdir()
os.environ['ASTRBOT_ROOT'] = str(root / 'host')
os.environ['ASTRBOT_DISABLE_METRICS'] = '1'
logging.disable(10000)
# A native Windows Proactor creates its local self-pipe before the plugin's
# zero-network guard is installed. The guard remains active for all SDK work.
loop = asyncio.new_event_loop() if os.name == 'nt' else None
def deny(event, arguments):
    if event in {'socket.connect', 'socket.connect_ex', 'socket.getaddrinfo'}:
        raise AssertionError('M6.1 offline framework tests must never use the network')
sys.addaudithook(deny)
from astrbot import __version__ as astrbot_version
from astrbot.core.provider.entities import LLMResponse
from experiments.memory_m6 import harness
original = harness.sequences('minimum')[0]
case = replace(original, turns=original.turns[:6], restart_before_turn=None)
harness.sequences = lambda _plan: (case,)
plugin_class = harness._plugin_class()
SECRET = 'SYNTHETIC_PRIVATE_SENTINEL_M61_DO_NOT_PERSIST'
state = {'reply_count': 0, 'injected': False, 'windows': [], 'provider_kwargs': []}
plugins = []
replies = (
    '知道啦，林栀。你喜欢红茶。',
    '好，按现在喜欢的乌龙茶来。',
    '嗯，没把握的时候坦白说不知道。',
    '可以先把散着的纸张收在一起。',
    '看着清爽多了，剩下的也不用着急。',
    '留一本正在看的书就好，其他明天再整理。',
)

def make_plugin(context, settings):
    plugin = plugin_class(context, settings)
    plugins.append(plugin)
    native_initialize = plugin.initialize
    async def initialize():
        await native_initialize()
        if mode == 'retrieval':
            async def prepare(*args, **kwargs):
                state['injected'] = True
                raise KeyError(SECRET)
            plugin.service.memory.prepare = prepare
        native_arguments = plugin._chat_arguments
        def arguments(dialogue, question, provider_id):
            if len(dialogue.history) == 6:
                state['six_history'] = copy.deepcopy(dialogue.history)
                state['six_receipt'] = {
                    'retained': copy.deepcopy(dialogue.recall_state['history']),
                    'history': [list(row) for row in dialogue.read_receipt.history],
                }
                if mode == 'arguments':
                    # Exercise the actual native component constructor inside
                    # the shared production helper; restore it even on failure.
                    module = sys.modules[type(plugin).__module__]
                    native_user = module.UserMessageSegment
                    def bad_segment(**kwargs):
                        state['injected'] = True
                        raise TypeError(SECRET)
                    module.UserMessageSegment = bad_segment
                    try:
                        return native_arguments(dialogue, question, provider_id)
                    finally:
                        module.UserMessageSegment = native_user
                if mode == 'normal':
                    for count in range(1, 7):
                        probe = copy.copy(dialogue)
                        probe.history = dialogue.history[-count:]
                        value = harness._json_value(native_arguments(probe, question, provider_id))
                        assert value['contexts'] == probe.history
                        json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')
                        state['windows'].append(count)
            return native_arguments(dialogue, question, provider_id)
        plugin._chat_arguments = arguments
        if mode == 'commit':
            native_apply = plugin.service.social.apply
            def apply(conn, *args, **kwargs):
                if state['reply_count'] == 6:
                    state['injected'] = True
                    conn.execute(
                        "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
                        ('2000-01-01T00:00:00+00:00', 'm61_rollback_sentinel', args[0], 'not_committed'),
                    )
                    raise sqlite3.OperationalError(SECRET)
                return native_apply(conn, *args, **kwargs)
            plugin.service.social.apply = apply
    plugin.initialize = initialize
    return plugin
harness._plugin_class = lambda: make_plugin
native_save = harness._CaseFile.save
native_json = harness._json_value

def save(self, value):
    result = native_save(self, value)
    turns = value.get('turns', [])
    turn = turns[5] if len(turns) > 5 else {}
    if (mode == 'capture' and not state['injected']
            and turn.get('input') is not None and turn.get('calls') == []):
        state['injected'] = True
        raise RuntimeError(SECRET)
    return result

def serialize(value):
    if (mode == 'dispatch_serialization' and not state['injected']
            and isinstance(value, dict) and 'chat_provider_id' in value
            and len(value.get('contexts', [])) == 6):
        state['injected'] = True
        raise TypeError(SECRET)
    return native_json(value)
harness._CaseFile.save = save
harness._json_value = serialize

async def complete(arguments):
    state['provider_kwargs'].append(harness._json_value(arguments))
    if '[NIANQING_MEMORY_EXTRACTION]' in arguments.get('system_prompt', ''):
        return LLMResponse(role='assistant', completion_text='{"memories":[]}')
    state['reply_count'] += 1
    if state['reply_count'] == 6 and mode in {'provider', 'cancel'}:
        state['injected'] = True
        if mode == 'cancel':
            raise asyncio.CancelledError(SECRET)
        raise RuntimeError(SECRET)
    return LLMResponse(role='assistant', completion_text=replies[state['reply_count'] - 1])

output = root / 'evaluation'
async def run():
    return await harness.evaluate(
        output_dir=output, complete=complete, execution_kind='test_double',
        persistence_profile='synthetic-windows-file-sync-v1',
    )
summary = None
cancelled = False
with open(os.devnull, 'w', encoding='utf-8') as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
    try:
        if loop is None:
            summary = asyncio.run(run())
        else:
            summary = asyncio.run(run(), loop_factory=lambda: loop)
    except asyncio.CancelledError:
        cancelled = True
record = json.loads((output / ('sequence-' + case.identifier + '.json')).read_text(encoding='utf-8'))
database = output / record['dataset_path']
with sqlite3.connect(database) as conn:
    conn.row_factory = sqlite3.Row
    audits = [
        {'event_id': row['event_id'], 'metadata': json.loads(row['outcome'])['chat_failure_diagnostics_v1']}
        for row in conn.execute("SELECT event_id,outcome FROM audit WHERE category='model'")
        if row['outcome'].startswith('{"chat_failure_diagnostics_v1":')
    ]
    rows = {table: [dict(row) for row in conn.execute('SELECT * FROM ' + table)]
            for table in ('dialogue', 'dialogue_read_receipts', 'social_events', 'goal_history', 'persona_history')}
    sentinel_count = conn.execute("SELECT count(*) FROM audit WHERE category='m61_rollback_sentinel'").fetchone()[0]
    checks = {'schema': conn.execute('PRAGMA user_version').fetchone()[0],
              'integrity': conn.execute('PRAGMA integrity_check').fetchone()[0]}
    audit_text = '\n'.join(row[0] for row in conn.execute('SELECT outcome FROM audit'))
raw = (output / ('sequence-' + case.identifier + '.json')).read_text(encoding='utf-8')
assert SECRET not in raw + audit_text
result = {'kind': 'OFFLINE_SYNTHETIC_FRAMEWORK_TEST_DOUBLE_NOT_REAL_M6',
          'astrbot_version': astrbot_version, 'summary': summary, 'record': record,
          'audits': audits, 'rows': rows, 'sentinel_count': sentinel_count,
          'checks': checks, 'injected': state['injected'], 'windows': state['windows'],
          'provider_callback_count': len(state['provider_kwargs']), 'cancelled': cancelled,
          'real_model_calls': 0, 'qq_operations': 0}
print(json.dumps(result, ensure_ascii=False))
"""


def observe(tmp_path, mode):
    environment = {
        key: value
        for key, value in os.environ.items()
        if key in {"PATH", "SystemRoot", "SYSTEMROOT", "SystemDrive", "TEMP", "TMP", "HOME"}
    }
    environment.update(
        {
            "PYTHONPATH": str(ROOT),
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUTF8": "1",
            "LD_LIBRARY_PATH": str(Path(sys.base_prefix) / "lib"),
        }
    )
    completed = subprocess.run(
        [sys.executable, "-c", SCRIPT, str(tmp_path / "isolated-m61"), mode],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        check=False,
        timeout=180,
    )
    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    assert result["astrbot_version"] == "4.29.4"
    assert result["real_model_calls"] == result["qq_operations"] == 0
    assert result["checks"] == {"schema": 9, "integrity": "ok"}
    return result


def assert_failure(result, stage, kind, started, *, turn=6):
    record = result["record"]
    row = record["turns"][turn - 1]
    metadata = row["diagnostics"]
    assert set(metadata) == FIELDS
    assert metadata == {
        "exception_type": kind,
        "failure_stage": stage,
        "primary_failure": stage.upper() + "_FAILED",
        "dispatch_started": started,
        "provider_request_count": 0,
    }
    matching = [entry for entry in result["audits"] if entry["event_id"] == row["event_id"]]
    assert matching == [{"event_id": row["event_id"], "metadata": metadata}]
    assert result["summary"]["primary_failure"] == {
        "sequence_id": record["id"],
        "turn": turn,
        "stage": stage,
        "reason": stage.upper() + "_FAILED",
        "exception_type": kind,
    }
    assert result["injected"]
    assert row["event_status"] == "failed"
    assert not any(entry["event_id"] == row["event_id"] for entry in result["rows"]["dialogue"])
    assert not any(
        entry["event_id"] == row["event_id"] for entry in result["rows"]["dialogue_read_receipts"]
    )
    assert result["record"]["real_model_calls"] == 0
    return row


def test_m61_valid_six_messages_three_pairs_and_receipts_keep_native_arguments(tmp_path):
    result = observe(tmp_path, "normal")
    summary, record = result["summary"], result["record"]
    assert summary["status"] == "COMPLETED" and summary["primary_failure"] is None
    assert summary["completed_turns"] == 6
    assert result["windows"] == list(range(1, 7))
    sixth = record["turns"][5]
    observed = sixth["input"]
    assert len(observed["history"]) == 6
    assert len(observed["retained_history_rows"]) == 3
    assert len(observed["read_receipt"]["history"]) == 3
    assert observed["actual_llm_kwargs"]["contexts"] == observed["history"]
    prior = {row["event_id"]: row for row in record["turns"][:5]}
    used = {row[0] for row in observed["read_receipt"]["history"]}
    assert used == {row["row"]["event_id"] for row in observed["retained_history_rows"]}
    assert used == set(observed["chain"]["used_prior_event_ids"])
    for retained in observed["retained_history_rows"]:
        original = prior[retained["row"]["event_id"]]
        assert retained["row"]["prompt"] == original["question"]
        assert retained["row"]["response"] == original["final_reply"]
    assert all(set(row["diagnostics"]) == FIELDS for row in record["turns"])
    assert all(row["diagnostics"]["exception_type"] is None for row in record["turns"])
    assert [len(row["calls"]) for row in record["turns"]] == [2, 2, 2, 1, 2, 2]
    assert result["audits"] == []


@pytest.mark.parametrize(
    ("mode", "stage", "kind", "started"),
    [
        ("capture", "prompt", "RuntimeError", False),
        ("dispatch_serialization", "dispatch", "TypeError", True),
    ],
)
def test_m61_same_zero_request_symptoms_preserve_distinct_first_failure(
    tmp_path, mode, stage, kind, started
):
    result = observe(tmp_path, mode)
    row = assert_failure(result, stage, kind, started)
    assert row["failure"] == "PLUGIN_DID_NOT_COMMIT_EXPECTED_TURN"
    assert row["calls"] == []
    assert "actual_llm_kwargs" not in row["input"] and "chain" not in row["input"]
    assert len(row["input"]["history"]) == 6
    assert len(row["input"]["retained_history_rows"]) == 3
    assert result["provider_callback_count"] == 9


def test_m61_retrieval_failure_has_no_fabricated_model_input(tmp_path):
    result = observe(tmp_path, "retrieval")
    row = assert_failure(result, "retrieval", "KeyError", False, turn=1)
    assert row["input"] is None and row["calls"] == []
    assert result["provider_callback_count"] == 0


def test_m61_native_argument_component_failure_remains_prompt_stage(tmp_path):
    result = observe(tmp_path, "arguments")
    row = assert_failure(result, "prompt", "TypeError", False)
    assert row["calls"] == []
    assert result["provider_callback_count"] == 9


def test_m61_observed_provider_failure_is_distinct_from_dispatch_and_wire_proof(tmp_path):
    result = observe(tmp_path, "provider")
    row = assert_failure(result, "provider", "RuntimeError", True)
    assert row["failure"] == "PROVIDER_FAILED_OR_OUTCOME_UNKNOWN"
    assert len(row["calls"]) == 1
    assert result["provider_callback_count"] == 10
    assert row["provider_request_count"] == 0  # Explicit offline double; not a real wire count.


def test_m61_commit_exception_rolls_back_reply_receipt_and_sentinel(tmp_path):
    result = observe(tmp_path, "commit")
    row = assert_failure(result, "commit", "OperationalError", True)
    assert row["raw_reply"] and len(row["calls"]) == 2
    assert result["sentinel_count"] == 0
    assert len(result["rows"]["dialogue_read_receipts"]) == 5
    first_five = {entry["event_id"] for entry in result["record"]["turns"][:5]}
    assert {entry["event_id"] for entry in result["rows"]["dialogue_read_receipts"]} == first_five
    assert not any(
        entry["event_id"] == row["event_id"] for entry in result["rows"]["social_events"]
    )


def test_m61_cancelled_provider_preserves_first_diagnostic_without_commit(tmp_path):
    result = observe(tmp_path, "cancel")
    row = result["record"]["turns"][5]
    assert result["cancelled"] and result["summary"] is None
    assert row["event_status"] == "interrupted"
    assert row["diagnostics"] == {
        "exception_type": "CancelledError",
        "failure_stage": "provider",
        "primary_failure": "CANCELLED",
        "dispatch_started": True,
        "provider_request_count": 0,
    }
    assert result["audits"] == [{"event_id": row["event_id"], "metadata": row["diagnostics"]}]
    assert not any(entry["event_id"] == row["event_id"] for entry in result["rows"]["dialogue"])
    assert len(result["rows"]["dialogue_read_receipts"]) == 5
