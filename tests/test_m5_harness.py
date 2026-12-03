"""M5 preparation uses actual framework inputs; fixture replies are never scores."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from experiments.memory_m5.scenarios import corpus_sha256, scenarios

ROOT = Path(__file__).resolve().parents[1]


def _isolated(tmp_path, body):
    script = """
import asyncio, contextlib, json, logging, os, sys, tempfile
from pathlib import Path
logging.disable(10000)
def guard(event, arguments):
    if event in {'socket.connect', 'socket.connect_ex', 'socket.getaddrinfo'}:
        raise AssertionError('Network requests are forbidden in M5 fixtures')
sys.addaudithook(guard)
with tempfile.TemporaryDirectory(prefix='m5-test-host-') as host:
    os.environ['ASTRBOT_ROOT'] = host
    os.environ['ASTRBOT_DISABLE_METRICS'] = '1'
    from experiments.memory_m5 import harness
    from astrbot.core.provider.entities import LLMResponse
    output = Path(sys.argv[1])
    with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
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


def test_eight_scenarios_have_independent_purposes_and_explicit_review_limits():
    cases = scenarios()
    assert (
        len(cases)
        == len({case.identifier for case in cases})
        == len({case.category for case in cases})
        == 8
    )
    assert len(corpus_sha256()) == 64 and corpus_sha256() == corpus_sha256()
    for case in cases:
        assert len([turn for turn in case.turns if turn.operation == "chat"]) >= 6
        assert case.question and case.expected_behavior and case.failure_criteria
        assert case.required_input_fragments
    assert "不等于" in "".join(cases[2].known_input_limits)
    assert "因果" in "".join(cases[5].failure_criteria)
    assert "猜" not in cases[7].expected_behavior[0] or "不能" in cases[7].expected_behavior[0]


def test_question_and_candidate_suffix_cannot_masquerade_as_historical_evidence():
    from experiments.memory_m5.harness import _input_gate

    case = scenarios()[4]  # Question already names both examination locations.
    fragments = "；".join(case.required_input_fragments)
    original = {
        "prompt": fragments,
        "system_prompt": "保持自然表达。",
        "contexts": [{"role": "user", "content": "你好。"}],
    }
    terminal = {
        "input": {
            "main_llm_kwargs": original,
            "actual_llm_kwargs": {**original, "system_prompt": fragments},
            "history": original["contexts"],
            "versions": [],
        }
    }
    gate = _input_gate(case, terminal)
    assert gate["status"] == "BLOCKED_INPUT_GAP"
    assert gate["missing"] == list(case.required_input_fragments)


def test_prepare_all_eight_observes_real_context_six_and_exact_versions(tmp_path):
    result = _isolated(
        tmp_path,
        """
result = asyncio.run(harness.evaluate(output, 'nianqing-deepseek-flash'))
evidence = {key: value for key, value in result.items() if key != 'records'}
""",
    )
    assert result["readiness"] == {"status": "READY", "gaps": []}
    assert result["real_model_calls"] == result["provider_calls"] == 0
    assert result["fully_real_multiturn"] == "NOT_TESTED_REQUIRES_DIFFERENT_BUDGET"
    assert result["facts"] == result["naturalness"] == "NOT_REVIEWED"
    records = [json.loads(p.read_text()) for p in (tmp_path / "artifacts").glob("case-*.json")]
    assert len(records) == 8
    assert len({r["identity"]["actor"] for r in records}) == 8
    assert len({r["identity"]["scope"] for r in records}) == 8
    for record in records:
        assert record["status"] == "PREPARED_NOT_SUBMITTED"
        assert record["failure"] is None
        assert record["context_turns"] == record["settings"]["context_turns"] == 6
        assert record["settings"]["memory_fusion_enabled"] is False
        assert record["settings"]["llm_social_analysis"] is False
        assert record["raw_reply"] is record["final_reply"] is None
        supplied = record["input"]
        assert 1 <= supplied["history_turn_count"] <= 6
        assert supplied["history_message_count"] == supplied["history_turn_count"] * 2
        assert supplied["actual_llm_kwargs"] == supplied["main_llm_kwargs"]
        assert len(supplied["actual_llm_kwargs"]["contexts"]) == len(supplied["history"])
        assert supplied["read_receipt"]["history"]
        assert supplied["upstream_read_receipts"]
        assert {row[1] for row in supplied["read_receipt"]["memories"]} == {
            row["id"] for row in supplied["versions"]
        }
        assert (
            record["social_after_fixtures"]["relationship"]
            == record["social_after_terminal"]["relationship"]
        )
        assert (
            record["social_after_fixtures"]["emotion"]["event_ids"]
            == record["social_after_terminal"]["emotion"]["event_ids"]
        )
        assert record["fixture_callback_count"] > 0
        for turn in record["turns"][:-1]:
            assert turn["kind"] in {"synthetic_fixture", "trusted_management_fixture"}
            assert turn["status"] == "FIXTURE_COMMITTED"
            if turn["input"] is not None:
                assert all(c["submission_status"] == "FIXTURE_ONLY" for c in turn["calls"])
        if os.name != "nt":
            assert (
                (tmp_path / "artifacts") / f"case-{record['id']}.json"
            ).stat().st_mode & 0o777 == 0o600
    preference = next(r for r in records if r["id"] == "preference-both-versions")
    versions = preference["input"]["versions"]
    assert any(v["status"] == "superseded" and "红茶" in v["content"] for v in versions)
    assert any(v["status"] == "current" and "乌龙茶" in v["content"] for v in versions)
    correction = next(r for r in records if r["id"] == "explicit-preference-correction")
    assert any(
        v["status"] == "current" and "咖啡" in v["content"] for v in correction["input"]["versions"]
    )
    assert "乌龙茶" not in json.dumps(correction["input"]["actual_llm_kwargs"], ensure_ascii=False)
    exams = next(r for r in records if r["id"] == "two-similar-exams")
    assert exams["episode_aliases"]["south"] != exams["episode_aliases"]["north"]
    episode_writes = [
        t["episode_write_receipt"] for t in exams["turns"] if "episode_write_receipt" in t
    ]
    assert episode_writes and all(w["revision_id"] and w["episode_id"] for w in episode_writes)
    repair = next(r for r in records if r["id"] == "repair-without-full-trust")
    assert repair["social_after_fixtures"]["relationship"]["trust"] < 50
    assert repair["social_after_fixtures"]["relationship"]["trend"] == "repairing"


def test_explicit_test_double_records_visible_reply_but_no_real_model_success(tmp_path):
    result = _isolated(
        tmp_path,
        """
async def complete(arguments):
    assert arguments['chat_provider_id'] == 'nianqing-deepseek-flash'
    assert arguments['contexts']
    return LLMResponse(role='assistant', completion_text='  这是本地测试替身的文本。  ')
result = asyncio.run(harness.evaluate(output, 'nianqing-deepseek-flash', complete=complete, execution_kind='test_double', max_cases=1))
evidence = result
""",
    )
    record = result["records"][0]
    assert record["status"] == "COMPLETED" and record["failure"] is None
    assert record["raw_reply"] == "  这是本地测试替身的文本。  "
    assert record["final_reply"] == "这是本地测试替身的文本。"
    assert record["provider_calls"] == result["provider_calls"] == 1
    assert record["real_model_calls"] == result["real_model_calls"] == 0
    assert record["review"]["facts"] == record["review"]["naturalness"] == "NOT_REVIEWED"
    assert record["turns"][-1]["persisted_reads"]["dialogue_read_receipts"]


def test_missing_essential_input_blocks_callback_before_any_request(tmp_path):
    result = _isolated(
        tmp_path,
        """
from dataclasses import replace
case = harness.scenarios()[0]
harness.scenarios = lambda: (replace(case, required_input_fragments=('不存在且未披露的唯一证据片段',)),)
calls = []
async def complete(arguments):
    calls.append(arguments)
    raise AssertionError('Missing input must not reach the provider')
result = asyncio.run(harness.evaluate(output, 'nianqing-deepseek-flash', complete=complete, execution_kind='test_double', max_cases=1))
evidence = {'result': result, 'calls': len(calls)}
""",
    )
    assert result["calls"] == 0
    case = result["result"]["records"][0]
    assert case["status"] == "BLOCKED_INPUT_GAP"
    assert case["provider_calls"] == 0
    assert case["readiness"]["status"] == "BLOCKED_INPUT_GAP"
    assert case["raw_reply"] is case["final_reply"] is None


def test_permission_revocation_after_callback_prevents_stale_final_output(tmp_path):
    result = _isolated(
        tmp_path,
        """
actual_class = harness._plugin_class()
active = {}
def factory(*args, **kwargs):
    active['plugin'] = actual_class(*args, **kwargs)
    return active['plugin']
harness._plugin_class = lambda: factory
async def complete(arguments):
    plugin = active['plugin']
    scenario = harness.scenarios()[0]
    identity = plugin._ingress.reply_context(harness._event(scenario, scenario.question, 'terminal'))
    memories = await plugin.service.memory.list(identity.actor, identity.scope)
    target = next(m for m in memories if m['key'] == 'preference:饮品')
    assert await plugin.service.memory.revoke_source(identity.actor, identity.scope, target['id'])
    return LLMResponse(role='assistant', completion_text='这条文本不应作为已验收回答输出。')
result = asyncio.run(harness.evaluate(output, 'nianqing-deepseek-flash', complete=complete, execution_kind='test_double', max_cases=1))
evidence = result
""",
    )
    record = result["records"][0]
    assert record["status"] == "FAILED"
    assert record["failure"] == "CONTEXT_OR_COMMIT_REJECTED"
    assert record["raw_reply"] == "这条文本不应作为已验收回答输出。"
    assert record["final_reply"] != record["raw_reply"]
    assert record["readiness"]["status"] == "BLOCKED_INPUT_GAP"
    assert record["turns"][-1]["event_status"] == "interrupted"


def test_candidate_is_explicit_suffix_and_never_rewrites_main_arguments(tmp_path):
    result = _isolated(
        tmp_path,
        """
from experiments.memory_m5.prompts import variants_manifest
manifest = variants_manifest()
candidate = next(name for name in manifest['variants'] if name != 'baseline')
result = asyncio.run(harness.evaluate(output, 'nianqing-deepseek-flash', max_cases=1, prompt_variant=candidate))
evidence = result['records'][0]
""",
    )
    before, after = result["input"]["main_llm_kwargs"], result["input"]["actual_llm_kwargs"]
    assert after["system_prompt"].startswith(before["system_prompt"])
    assert result["input"]["prompt_suffix"]
    assert all(before[key] == after[key] for key in before if key != "system_prompt")
    assert result["real_model_calls"] == 0
    assert result["review"]["naturalness"] == "NOT_REVIEWED"


def test_provider_error_stops_remaining_scenarios_without_retry(tmp_path):
    result = _isolated(
        tmp_path,
        """
calls = []
async def complete(arguments):
    calls.append(arguments)
    raise RuntimeError('Synthetic unknown outcome; never log this body')
result = asyncio.run(harness.evaluate(output, 'nianqing-deepseek-flash', complete=complete, execution_kind='test_double', max_cases=2))
evidence = {'result': result, 'calls': len(calls)}
""",
    )
    assert result["calls"] == 1
    first, second = result["result"]["records"]
    assert first["status"] == "FAILED" and first["failure"] == "PROVIDER_FAILED_OR_OUTCOME_UNKNOWN"
    assert first["raw_reply"] is None
    assert second["status"] == "NOT_RUN_AFTER_FAILURE" and second["provider_calls"] == 0


def test_cancellation_preserves_observed_input_and_stops_without_real_reply(tmp_path):
    result = _isolated(
        tmp_path,
        """
async def complete(arguments):
    raise asyncio.CancelledError()
try:
    asyncio.run(harness.evaluate(output, 'nianqing-deepseek-flash', complete=complete, execution_kind='test_double', max_cases=1))
except asyncio.CancelledError:
    pass
record = json.loads(next(output.glob('case-*.json')).read_text())
evidence = record
""",
    )
    assert result["status"] == "INTERRUPTED"
    assert result["failure"] == "RUN_INTERRUPTED"
    assert result["turns"][-1]["input"]["actual_llm_kwargs"]
    assert result["turns"][-1]["failure"] == "PROVIDER_INTERRUPTED"
    assert result["raw_reply"] is result["final_reply"] is None


@pytest.mark.parametrize("value", [0, 9, True, "8"])
async def test_invalid_case_budget_refuses_before_sdk_or_output(tmp_path, value):
    from experiments.memory_m5.harness import evaluate

    with pytest.raises(ValueError):
        await evaluate(tmp_path / "not-created", "explicit", max_cases=value)
    assert not (tmp_path / "not-created").exists()
