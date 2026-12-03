"""M5 budget and CLI gates; no model credentials, sockets or real requests."""

import copy
import json
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from experiments.daily_provider_eval.backend import NativeBackend
from experiments.daily_provider_eval.cases import corpus_sha256 as previous_corpus
from experiments.daily_provider_eval.config import Profile
from experiments.memory_m5.__main__ import offline_style_comparison, plan
from experiments.memory_m5.config import M5Profile, campaign_sha256, load_profile

ROOT = Path(__file__).resolve().parents[1]


def child(tmp_path, *args):
    guard = """
import sys
def deny(event,args):
    if event in ('socket.connect','socket.connect_ex','socket.getaddrinfo'):
        raise AssertionError('No network allowed in M5 entry tests')
sys.addaudithook(deny)
from experiments.memory_m5.__main__ import main
raise SystemExit(main(sys.argv[1:]))
"""
    return subprocess.run(
        [sys.executable, "-c", guard, *map(str, args)],
        cwd=tmp_path,
        env={
            "LD_LIBRARY_PATH": str(Path(sys.base_prefix) / "lib"),
            "PYTHONPATH": str(ROOT),
            "PYTHONIOENCODING": "utf-8",
        },
        capture_output=True,
        text=True,
        timeout=60,
    )


def grant(variant="baseline", **changes):
    return M5Profile(
        allow_calls=True,
        allow_cloud=True,
        approval_reference="synthetic-only-no-paid-call",
        corpus_sha256=campaign_sha256(variant),
        prompt_variant=variant,
        **changes,
    )


def test_m5_plan_is_not_an_authorization_or_provider_result():
    p = plan()
    assert p["max_real_requests"] == 8
    assert p["context_turns"] == 6
    assert p["max_output_tokens_per_request"] == 400
    assert p["max_output_tokens_total"] == 3200
    assert p["connectivity_probe_requests"] == 0
    assert p["full_paired_ab_requests"] == 16
    assert p["full_paired_ab_authorized"] is False
    assert p["actual_cost"] is p["input_tokens"] is None
    assert p["real_model_calls"] == 0
    profile = M5Profile()
    assert not profile.allow_calls and not profile.allow_cloud
    with pytest.raises(PermissionError):
        profile.require_authorized(campaign_sha256())


@pytest.mark.parametrize(
    "change",
    [
        {"model": "deepseek-v4-pro"},
        {"provider_id": "another-provider"},
        {"context_turns": 0},
        {"max_calls": 9},
        {"max_output_tokens": 401},
        {"deployment": "local"},
        {"purpose": "connectivity"},
        {"api_base": "https://unapproved.invalid"},
        {"api_key": "synthetic-secret-must-not-be-exported"},
    ],
)
def test_m5_cannot_silently_change_scope_or_raise_budget(change):
    with pytest.raises(ValidationError):
        M5Profile(**change)


def test_m5_grants_bind_variant_and_corpus_not_old_m4_or_probe():
    assert campaign_sha256() != campaign_sha256("candidate")
    assert campaign_sha256() != previous_corpus()
    p = grant()
    p.require_authorized(campaign_sha256(), cases=8)
    for wrong in (campaign_sha256("candidate"), previous_corpus(), "a" * 64):
        with pytest.raises(PermissionError):
            p.require_authorized(wrong, cases=8)
    for cases in (0, 9, True):
        with pytest.raises(PermissionError):
            p.require_authorized(campaign_sha256(), cases=cases)
    with pytest.raises(PermissionError):
        p.require_authorized(campaign_sha256(), cases=1, purpose="connectivity")
    candidate = grant("candidate")
    candidate.require_authorized(campaign_sha256("candidate"))


def test_shared_native_backend_defaults_keep_m4_contract_and_accept_explicit_m5_binding():
    old = NativeBackend(
        Profile(
            provider_id="test", model="test", api_base="http://127.0.0.1/v1", deployment="local"
        ),
        {"key": []},
    )
    assert old._fingerprint("evaluation") == previous_corpus()
    m5 = NativeBackend(grant(), {"key": []}, evaluation_fingerprint=campaign_sha256())
    assert m5._fingerprint("evaluation") == campaign_sha256()
    with pytest.raises(ValueError):
        NativeBackend(grant(), {"key": []}, evaluation_fingerprint="not-a-fingerprint")


async def test_native_m5_request_gate_enforces_400_no_retry_no_tools():
    backend = NativeBackend(grant(), {"key": []}, evaluation_fingerprint=campaign_sha256())
    backend._busy, backend._output_limit, backend._call_limit = True, 400, 8
    body = {"model": "deepseek-flash", "max_tokens": 400, "stream": False, "messages": []}

    def request(data):
        return httpx.Request("POST", "https://api.deepseek.com/chat/completions", json=data)

    for invalid in (
        {**body, "max_tokens": 401},
        {**body, "model": "deepseek-v4-pro"},
        {**body, "tools": [{"name": "not-authorized"}]},
    ):
        with pytest.raises(PermissionError):
            await backend.before_request(request(invalid))
    assert backend.wire_requests == []
    await backend.before_request(request(body))
    with pytest.raises(PermissionError):
        await backend.before_request(request(body))
    assert len(backend.wire_requests) == 1


def test_offline_ab_keeps_same_exact_evidence_not_second_model_call():
    original = {
        "chat_provider_id": "nianqing-deepseek-flash",
        "prompt": "这是当前问题",
        "system_prompt": "旧偏好仅限过去；当前事实有准确版本。",
        "contexts": [{"role": "user", "content": "以前的经历"}],
    }
    rows = [{"id": "synthetic", "input": {"main_llm_kwargs": original}}]
    before = copy.deepcopy(rows)
    comparison = offline_style_comparison(rows)
    case = comparison["records"][0]
    assert case["baseline"] == original
    assert case["candidate"]["contexts"] == original["contexts"]
    assert case["candidate"]["system_prompt"].startswith(original["system_prompt"])
    assert case["raw_reply"] is case["final_reply"] is None
    assert comparison["real_model_calls"] == 0 and rows == before


def test_invalid_m5_profile_never_echoes_secret(tmp_path):
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps({"api_key": "synthetic-private-value"}))
    with pytest.raises(ValueError) as exc:
        load_profile(path)
    assert "synthetic-private-value" not in str(exc.value)


def test_failed_preparation_is_not_fabricated_as_an_offline_ab_input():
    result = offline_style_comparison([{"id": "failed", "input": None}])
    assert result["records"] == [{"id": "failed", "status": "NO_PREPARED_INPUT"}]
    assert result["real_model_calls"] == 0


def test_m5_run_defaults_refuse_before_reading_credentials_or_creating_output(tmp_path):
    p = tmp_path / "profile.json"
    p.write_text(json.dumps(M5Profile().model_dump()))
    output = tmp_path / "never-created"
    r = child(
        tmp_path,
        "run",
        "--profile",
        p,
        "--astrbot-config",
        tmp_path / "nonexistent.json",
        "--output",
        output,
    )
    assert r.returncode == 2
    assert json.loads(r.stdout)["reason"] == "MODEL_CALLS_NOT_AUTHORIZED"
    assert not output.exists()


def test_m5_no_args_and_plan_do_not_start_sdk_or_network(tmp_path):
    for args, status in (((), "NOT_RUN_NO_AUTHORIZATION"), (("plan",), "PLANNED_NOT_AUTHORIZED")):
        r = child(tmp_path, *args)
        assert r.returncode == 0, r.stderr
        result = json.loads(r.stdout)
        assert result["status"] == status and result["real_model_calls"] == 0
        assert result["model"] == "deepseek-flash"
        assert not (tmp_path / "data").exists()


def test_cli_compare_preserves_read_evidence_and_exports_only_prepared_inputs(tmp_path):
    output = tmp_path / "prepared-comparison"
    r = child(tmp_path, "compare", "--output", output, "--max-cases", "1")
    assert r.returncode == 0, r.stdout + r.stderr
    manifest = json.loads((output / "manifest.json").read_text())
    assert manifest["status"] == "PREPARED_ONLY" and manifest["real_model_calls"] == 0
    assert manifest["context_turns"] == 6
    comparison = json.loads((output / "offline-style-comparison.json").read_text())
    assert comparison["real_model_calls"] == 0
    assert comparison["records"][0]["same_evidence_and_history"] is True
    assert comparison["records"][0]["raw_reply"] is None
    plan = json.loads((output / "planning-analysis.json").read_text())
    assert plan["actual_cost"] is None
    assert not (output / "native-wire-requests.json").exists()


def test_optional_refusal_observer_keeps_limits_and_restores_originals():
    from types import SimpleNamespace

    from nianqing import history_validation as history
    from nianqing import memory
    from tests.m5_runtime_diagnostics import observe

    original_error, original_reject = history.RejectedHistory, memory._context_rejected
    limits = (history.MAX_SECONDS, history.MAX_NODES, history.MAX_READS, history.MAX_DEPTH)
    with observe() as report:
        reader = history.HistoryValidator(
            SimpleNamespace(conn=None, owner="synthetic", scope="synthetic")
        )
        reader.nodes = history.MAX_NODES + 1
        with pytest.raises(original_error):
            reader.budget()
        assert memory._context_rejected("history_dependency") is False
        assert report["rejections"][0]["reason"] == "node_budget"
        assert report["context_rejections"] == ["history_dependency"]
    assert (history.MAX_SECONDS, history.MAX_NODES, history.MAX_READS, history.MAX_DEPTH) == limits
    assert history.RejectedHistory is original_error and memory._context_rejected is original_reject


def test_optional_refusal_observer_never_exports_unknown_reason_or_input_text():
    from nianqing import memory
    from tests.m5_runtime_diagnostics import observe

    with observe() as report:
        assert memory._context_rejected("synthetic-private-text-not-a-code") is False
    assert report["context_rejections"] == ["other"]
    assert "synthetic-private-text-not-a-code" not in json.dumps(report)


@pytest.mark.parametrize("observer", ["m5", "existing"])
def test_observer_classifies_reaching_exact_deadline_as_time_budget(monkeypatch, observer):
    from types import SimpleNamespace

    from nianqing import history_validation as history
    from tests.integration.history_diagnostics import HistoryDiagnostics
    from tests.m5_runtime_diagnostics import observe

    original_error = history.RejectedHistory
    monkeypatch.setattr(history, "monotonic", lambda: 0.0)
    context = observe() if observer == "m5" else HistoryDiagnostics("nianqing.memory")
    with context as value:
        reader = history.HistoryValidator(
            SimpleNamespace(conn=None, owner="synthetic", scope="synthetic")
        )
        monkeypatch.setattr(history, "monotonic", lambda: history.MAX_SECONDS)
        with pytest.raises(original_error):
            reader.budget()
        if observer == "m5":
            assert value["rejections"][0]["reason"] == "time_budget"
        else:
            assert value.report()["records"][0]["reason"] == "time_budget"
