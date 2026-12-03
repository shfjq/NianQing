"""Continuous-chain contracts with the pinned framework and explicit doubles.

No fake reply is used to prepare future real-model inputs. The short sequences
below exist only inside a labeled test subprocess and never modify the corpus.
"""

import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from experiments.memory_m6.scenarios import REVIEW_DIMENSIONS, corpus_sha256, sequences

ROOT = Path(__file__).resolve().parents[1]


def isolated(tmp_path, body):
    script = """
import asyncio, contextlib, json, logging, os, sys, tempfile
from dataclasses import replace
from pathlib import Path
logging.disable(10000)
def deny(event, arguments):
    if event in {'socket.connect', 'socket.connect_ex', 'socket.getaddrinfo'}:
        raise AssertionError('M6 unit tests must never contact a model or network')
sys.addaudithook(deny)
with tempfile.TemporaryDirectory(prefix='m6-unit-host-') as host:
    os.environ['ASTRBOT_ROOT'] = host
    os.environ['ASTRBOT_DISABLE_METRICS'] = '1'
    from experiments.memory_m6 import harness
    from astrbot.core.provider.entities import LLMResponse
    output = Path(sys.argv[1])
    original = harness.sequences('minimum')[0]
    def short(statements, restart=None):
        turns = tuple(replace(original.turns[0], statement=s, purpose='UNIT_ONLY',
            expected_behavior=('HUMAN_REVIEW_ONLY_DO_NOT_SEND',), failure_criteria=(),
            source_turns=(), long_term_probe=False, memory_key=None,
            evidence_fragments=()) for s in statements)
        case = replace(original, identifier='unit-continuous', turns=turns,
            restart_before_turn=restart)
        harness.sequences = lambda _plan='minimum': (case,)
        return case
    with open(os.devnull, 'w', encoding='utf-8') as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
"""
    script += "\n".join("        " + line for line in body.splitlines())
    script += "\nprint(json.dumps(evidence, ensure_ascii=False))\n"
    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path / "artifacts")],
        cwd=tmp_path,
        env={
            "PYTHONPATH": str(ROOT),
            "PYTHONIOENCODING": "utf-8",
            "LD_LIBRARY_PATH": str(Path(sys.base_prefix) / "lib"),
        },
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def database(tmp_path):
    paths = list((tmp_path / "artifacts" / "state").glob("*/nianqing.sqlite3"))
    assert len(paths) == 1
    conn = sqlite3.connect(paths[0])
    conn.row_factory = sqlite3.Row
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    return conn


def test_formal_plans_keep_synthetic_user_turns_and_separate_review_criteria():
    assert len(corpus_sha256("minimum")) == 64
    assert corpus_sha256("minimum") != corpus_sha256("recommended")
    for plan, count, length in (("minimum", 2, 10), ("recommended", 4, 12)):
        cases = sequences(plan)
        assert len(cases) == count and len({case.identifier for case in cases}) == count
        assert all(len(case.turns) == length for case in cases)
        assert any(case.restart_before_turn for case in cases)
        probes = []
        for case in cases:
            assert case.title and case.fictional_speaker and case.known_limits
            for number, turn in enumerate(case.turns, 1):
                assert turn.statement and turn.purpose
                assert all(0 < source < number for source in turn.source_turns)
                assert not hasattr(turn, "assistant_reply")
                if turn.long_term_probe:
                    probes.append(turn)
                    assert all(source <= number - 7 for source in turn.source_turns)
                    assert not any(
                        fragment in turn.statement for fragment in turn.evidence_fragments
                    )
        assert probes


def test_zero_call_preparation_only_observes_first_turn_and_retains_isolated_databases(tmp_path):
    result = isolated(
        tmp_path,
        """
result = asyncio.run(harness.evaluate(output_dir=output))
evidence = result
""",
    )
    assert result["status"] == "PREPARED_ONLY"
    assert result["real_model_calls"] == result["provider_calls"] == 0
    assert result["completed_turns"] == 0
    assert len(result["records"]) == 2
    for record in result["records"]:
        assert record["execution_kind"] == "not_run"
        assert record["settings"]["context_turns"] == 6
        assert record["settings"]["automatic_extraction"] is True
        assert record["settings"]["autonomy_enabled"] is False
        assert record["settings"]["llm_social_analysis"] is False
        assert record["status"] == "PREPARED_ONLY"
        assert set(record["review"]) == set(REVIEW_DIMENSIONS)
        assert set(record["review"].values()) == {"NOT_REVIEWED"}
        first, *future = record["turns"]
        assert first["status"] == "PREPARED_NOT_SUBMITTED"
        assert first["input"]["actual_llm_kwargs"]["contexts"] == []
        assert first["input"]["read_receipt"]
        assert all(
            t["status"] == "NOT_EXECUTED_AWAITING_PRIOR_REAL_REPLY" and t["input"] is None
            for t in future
        )
        assert all(t["raw_reply"] is t["final_reply"] is None for t in record["turns"])
        db = tmp_path / "artifacts" / record["dataset_path"]
        with sqlite3.connect(db) as conn:
            assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert conn.execute("SELECT count(*) FROM memories").fetchone()[0] == 0
        if os.name != "nt":
            assert (tmp_path / "artifacts").stat().st_mode & 0o777 == 0o700


@pytest.mark.parametrize("restart", [None, 2])
def test_committed_double_replies_reach_next_real_plugin_input_and_survive_restart(
    tmp_path, restart
):
    result = isolated(
        tmp_path,
        f"""
short(('我喜欢喝乌龙茶。', '你记得我喜欢什么饮品吗？'), restart={restart!r})
calls = []
async def complete(arguments):
    calls.append(arguments)
    if '[NIANQING_MEMORY_EXTRACTION]' in arguments.get('system_prompt', ''):
        return LLMResponse(role='assistant', completion_text='{{"memories":[]}}')
    n = sum('[NIANQING_MEMORY_EXTRACTION]' not in a.get('system_prompt', '') for a in calls)
    return LLMResponse(role='assistant', completion_text=f'  本地替身第{{n}}轮。  ')
result = asyncio.run(harness.evaluate(output_dir=output, complete=complete, execution_kind='test_double'))
evidence = result
""",
    )
    assert result["status"] == "COMPLETED" and result["completed_turns"] == 2
    assert result["real_model_calls"] == 0
    assert result["provider_calls"] == result["responses_received"] == 3
    record = result["records"][0]
    first, second = record["turns"]
    assert first["raw_reply"] == "  本地替身第1轮。  "
    assert first["final_reply"] == "本地替身第1轮。"
    assert second["input"]["actual_llm_kwargs"]["contexts"] == second["input"]["history"]
    assert {"role": "assistant", "content": first["final_reply"]} in second["input"]["history"]
    assert second["input"]["chain"]["immediate_previous"] == "INCLUDED"
    assert first["event_id"] in second["input"]["chain"]["used_prior_event_ids"]
    assert [c["purpose"] for c in first["calls"]] == ["reply", "memory_extraction"]
    assert all(
        "HUMAN_REVIEW_ONLY_DO_NOT_SEND" not in json.dumps(c["actual_llm_kwargs"])
        for t in record["turns"]
        for c in t["calls"]
    )
    assert all(set(t["review"].values()) == {"NOT_REVIEWED"} for t in record["turns"])
    if restart:
        assert len(record["restarts"]) == 1 and record["restarts"][0]["same_dataset"]
        assert record["restarts"][0]["previous_run"] != record["restarts"][0]["new_run"]
    with database(tmp_path) as conn:
        memory = conn.execute("SELECT * FROM memories WHERE key='preference:饮品'").fetchone()
        assert memory["source_event"] == first["event_id"] and "乌龙茶" in memory["content"]
        version = conn.execute(
            "SELECT r.* FROM memory_v2_meta v JOIN memory_revisions r ON r.id=v.current_revision_id WHERE v.memory_id=?",
            (memory["id"],),
        ).fetchone()
        assert version["status"] == "current" and version["source_event"] == first["event_id"]
        assert (
            conn.execute(
                "SELECT count(*) FROM memory_revisions WHERE memory_id=?", (memory["id"],)
            ).fetchone()[0]
            == 1
        )
        assert (
            conn.execute(
                "SELECT history_event_id FROM dialogue_history_reads WHERE event_id=?",
                (second["event_id"],),
            ).fetchone()[0]
            == first["event_id"]
        )


def test_correction_keeps_current_version_and_d2_may_filter_prior_real_text(tmp_path):
    result = isolated(
        tmp_path,
        """
short(('我喜欢喝红茶。', '我刚才说错了。我现在喜欢喝乌龙茶。', '我现在喜欢的饮品是什么？'))
n = 0
async def complete(arguments):
    global n
    if '[NIANQING_MEMORY_EXTRACTION]' in arguments.get('system_prompt', ''):
        return LLMResponse(role='assistant', completion_text='{"memories":[]}')
    n += 1
    return LLMResponse(role='assistant', completion_text=f'测试替身回应{n}。')
result = asyncio.run(harness.evaluate(output_dir=output, complete=complete, execution_kind='test_double'))
evidence = result
""",
    )
    assert result["status"] == "COMPLETED"
    record = result["records"][0]
    first, correction, third = record["turns"]
    actual = json.dumps(third["input"]["actual_llm_kwargs"], ensure_ascii=False)
    assert "乌龙茶" in actual and "红茶" not in actual
    assert first["event_id"] not in third["input"]["chain"]["used_prior_event_ids"]
    assert first["event_id"] in third["input"]["chain"]["filtered_or_evicted_prior_event_ids"]
    with database(tmp_path) as conn:
        drinks = conn.execute(
            "SELECT r.* FROM memory_revisions r JOIN memories m ON m.id=r.memory_id "
            "WHERE m.key='preference:饮品' ORDER BY r.revision_no"
        ).fetchall()
        assert [r["status"] for r in drinks] == ["corrected", "current"]
        assert drinks[-1]["source_event"] == correction["event_id"]


@pytest.mark.parametrize("fault", ["exception", "invalid_json"])
def test_extraction_failure_stops_continuation_even_if_rules_commit_reply(tmp_path, fault):
    result = isolated(
        tmp_path,
        f"""
short(('我喜欢喝乌龙茶。', '接着聊一句好吗？'))
calls = []
async def complete(arguments):
    calls.append(arguments)
    if '[NIANQING_MEMORY_EXTRACTION]' in arguments.get('system_prompt', ''):
        if {fault!r} == 'exception':
            raise RuntimeError('synthetic-private-exception-must-not-be-exported')
        return LLMResponse(role='assistant', completion_text='not a JSON extraction')
    return LLMResponse(role='assistant', completion_text='本地替身已回复。')
result = asyncio.run(harness.evaluate(output_dir=output, complete=complete, execution_kind='test_double'))
evidence = {{'result': result, 'calls': len(calls)}}
""",
    )
    summary = result["result"]
    assert result["calls"] == 2 and summary["status"] == "INCOMPLETE_WITH_FAILURE"
    first, future = summary["records"][0]["turns"]
    assert first["status"] == "STOPPED_UNVERIFIED_TURN" and first["failure"]
    assert first["event_status"] == "generated"
    assert future["input"] is None and future["calls"] == []
    assert "synthetic-private-exception-must-not-be-exported" not in json.dumps(summary)
    assert summary["real_model_calls"] == 0


@pytest.mark.parametrize("response", ["invalid_role", "tool_call"])
def test_invalid_assistant_response_never_becomes_a_successful_turn(tmp_path, response):
    result = isolated(
        tmp_path,
        f"""
short(('你好。', '接着聊一句好吗？'))
calls = []
async def complete(arguments):
    calls.append(arguments)
    if {response!r} == 'invalid_role':
        return LLMResponse(role='user', completion_text='不合格回复')
    return LLMResponse(role='assistant', completion_text='不合格回复', tools_call_name=['forbidden_tool'])
result = asyncio.run(harness.evaluate(output_dir=output, complete=complete, execution_kind='test_double'))
evidence = {{'result': result, 'calls': len(calls)}}
""",
    )
    assert result["calls"] == 1
    assert result["result"]["status"] == "INCOMPLETE_WITH_FAILURE"
    assert result["result"]["completed_turns"] == 0
    assert result["result"]["records"][0]["turns"][1]["input"] is None


def test_cancellation_preserves_observed_input_but_does_not_continue_or_claim_success(tmp_path):
    result = isolated(
        tmp_path,
        """
short(('你好。', '接着聊一句好吗？'))
calls = []
async def complete(arguments):
    calls.append(arguments)
    raise asyncio.CancelledError
try:
    asyncio.run(harness.evaluate(output_dir=output, complete=complete, execution_kind='test_double'))
except asyncio.CancelledError:
    pass
record = json.loads(next(output.glob('sequence-*.json')).read_text())
evidence = {'record': record, 'calls': len(calls)}
""",
    )
    assert result["calls"] == 1
    record = result["record"]
    assert record["status"] == "INTERRUPTED_NO_AUTOMATIC_RESUME"
    assert record["turns"][0]["status"] == "INTERRUPTED_NO_AUTOMATIC_RESUME"
    assert record["turns"][0]["input"]["actual_llm_kwargs"]
    assert record["turns"][0]["raw_reply"] is None
    assert record["turns"][1]["input"] is None
    assert record["real_model_calls"] == 0


async def test_scripted_callback_cannot_be_labeled_as_a_real_native_run(tmp_path):
    from experiments.memory_m6.harness import evaluate

    async def fake(_arguments):
        raise AssertionError("Must be rejected before callback")

    output = tmp_path / "not-created"
    with pytest.raises(ValueError, match="M6_REAL_BACKEND_REQUIRED"):
        await evaluate(output_dir=output, complete=fake, execution_kind="real_provider")
    assert not output.exists()


def test_existing_artifacts_are_never_overwritten(tmp_path):
    result = isolated(
        tmp_path,
        """
output.mkdir()
(output/'keep.txt').write_text('untouched', encoding='utf-8')
refused = False
try:
    asyncio.run(harness.evaluate(output_dir=output))
except FileExistsError:
    refused = True
evidence = {'refused': refused, 'kept': (output/'keep.txt').read_text()}
""",
    )
    assert result == {"refused": True, "kept": "untouched"}


def test_prepare_rejection_does_not_fabricate_a_prepared_first_model_input(tmp_path):
    result = isolated(
        tmp_path,
        """
short(('你好。', '再接着聊一句好吗？'))
actual_class = harness._plugin_class()
def factory(*args, **kwargs):
    plugin = actual_class(*args, **kwargs)
    original_initialize = plugin.initialize
    async def initialize():
        await original_initialize()
        # The host loader may import its own qualified copy of this module.
        memory_module = sys.modules[type(plugin.service.memory).__module__]
        async def unavailable(*_args, **_kwargs):
            raise memory_module.MemoryContextChanged
        plugin.service.memory.prepare = unavailable
    plugin.initialize = initialize
    return plugin
harness._plugin_class = lambda: factory
result = asyncio.run(harness.evaluate(output_dir=output))
evidence = result
""",
    )
    assert result["status"] == "INCOMPLETE_WITH_FAILURE"
    assert result["provider_calls"] == result["real_model_calls"] == 0
    first, future = result["records"][0]["turns"]
    assert first["status"] == "STOPPED_UNVERIFIED_TURN" and first["failure"]
    assert first["event_status"] == "interrupted"
    assert first["input"] is None and first["calls"] == []
    assert future["input"] is future["raw_reply"] is future["final_reply"] is None


def test_post_handoff_replacement_is_not_accepted_as_a_committed_model_reply(tmp_path):
    result = isolated(
        tmp_path,
        """
from astrbot.core.message.components import Plain
short(('我可以问一句吗？', '接着聊一句好吗？'))
actual_class = harness._plugin_class()
def factory(*args, **kwargs):
    plugin = actual_class(*args, **kwargs)
    original_chat = plugin.chat
    async def altered(event, question):
        async for result in original_chat(event, question):
            # The original host proof already ran. Simulate a corrupted later
            # presentation without bypassing the production validation itself.
            result.chain = [Plain('未经过回复事务提交的替换文本。')]
            yield result
    plugin.chat = altered
    return plugin
harness._plugin_class = lambda: factory
calls = []
async def complete(arguments):
    calls.append(arguments)
    return LLMResponse(role='assistant', completion_text='原始本地测试替身回复。')
result = asyncio.run(harness.evaluate(output_dir=output, complete=complete, execution_kind='test_double'))
evidence = {'result': result, 'calls': len(calls)}
""",
    )
    summary = result["result"]
    assert result["calls"] == 1
    assert summary["status"] == "INCOMPLETE_WITH_FAILURE" and summary["completed_turns"] == 0
    first, future = summary["records"][0]["turns"]
    assert first["event_status"] == "generated"
    assert first["raw_reply"] == "原始本地测试替身回复。"
    assert first["status"] == "STOPPED_UNVERIFIED_TURN" and first["failure"]
    assert future["input"] is None and future["calls"] == []
    with database(tmp_path) as conn:
        assert conn.execute("SELECT response FROM dialogue").fetchone()[0] == first["raw_reply"]


@pytest.mark.parametrize("contamination", [False, True])
def test_out_of_window_probe_distinguishes_long_term_reads_from_recent_answer_echoes(
    tmp_path, contamination
):
    result = isolated(
        tmp_path,
        f"""
case = short(('我喜欢喝乌龙茶。', '窗边的风小了。', '桌上只剩一本书。',
    '今晚先慢慢看两页。', '我把灯调暗了一点。', '听见楼下的人在打招呼。',
    '现在可以聊一句吗？', '我现在喜欢哪种饮品？'), restart=7)
probe = replace(case.turns[-1], source_turns=(1,), long_term_probe=True,
    memory_key='preference:饮品', evidence_fragments=('乌龙茶',))
case = replace(case, turns=case.turns[:-1]+(probe,))
harness.sequences = lambda _plan='minimum': (case,)
n = 0
async def complete(arguments):
    global n
    if '[NIANQING_MEMORY_EXTRACTION]' in arguments.get('system_prompt', ''):
        return LLMResponse(role='assistant', completion_text='{{"memories":[]}}')
    n += 1
    text = '近期助手重述了乌龙茶。' if {contamination!r} and n == 5 else f'本地替身轮次{{n}}。'
    return LLMResponse(role='assistant', completion_text=text)
result = asyncio.run(harness.evaluate(output_dir=output, complete=complete, execution_kind='test_double'))
evidence = result
""",
    )
    assert result["status"] == "COMPLETED" and result["completed_turns"] == 8
    assert result["real_model_calls"] == 0
    record = result["records"][0]
    assert record["restarts"][0]["same_dataset"] is True
    first, last = record["turns"][0], record["turns"][-1]
    assert first["event_id"] not in last["input"]["chain"]["used_prior_event_ids"]
    assert last["input"]["long_term_probe"]["actually_supplied_versions"]
    assert last["input"]["long_term_probe"]["model_recall_accuracy"] == "NOT_REVIEWED"
    if contamination:
        assert last["input"]["long_term_probe"]["status"] == "SHORT_TERM_CONTAMINATION"
        assert last["input"]["long_term_probe"]["recent_answer_fragments"] == ["乌龙茶"]
    else:
        assert last["input"]["long_term_probe"]["status"] == (
            "LONG_TERM_EVIDENCE_PRESENT_NO_LITERAL_HISTORY_LEAK"
        )
        assert "乌龙茶" not in json.dumps(last["input"]["history"], ensure_ascii=False)
        assert "乌龙茶" in last["input"]["memory_prompt"]
    assert last["input"]["long_term_probe"]["semantic_paraphrase_contamination"] == (
        "REQUIRES_HUMAN_REVIEW"
    )
    with database(tmp_path) as conn:
        memory = conn.execute("SELECT * FROM memories WHERE key='preference:饮品'").fetchone()
        assert memory["source_event"] == first["event_id"]
        assert len(conn.execute("SELECT * FROM dialogue").fetchall()) == 6
