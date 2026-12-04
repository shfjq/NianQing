"""M6.2 controller contracts; all parents here are explicit software doubles.

No test grants real requests, reads a host Provider configuration, or represents
fixture replies as the original DSH replies. Actual SDK tests run only behind
the diagnostic transport/socket barrier in child processes.
"""

import copy
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import test_m61_parent_snapshot as parent_fixtures

from experiments.memory_m6 import transport_diagnosis as cli

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "experiments/memory_m6"
SECRET = "M62_SYNTHETIC_SENSITIVE_DATA_DO_NOT_EXPORT"
SOURCES = {
    "legacy": ("legacy-source64.zip", "legacy-source-map.json", 124),
    "candidate": ("candidate-source2d.zip", "candidate-source-map.json", 99),
}
parent_template = parent_fixtures.parent_template


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def test_plan_never_reads_host_configuration_or_runtime_files(monkeypatch, capsys):
    def forbidden(*_args, **_kwargs):
        pytest.fail("A zero-request plan must not read configuration or runtime files")

    monkeypatch.setattr(Path, "read_text", forbidden)
    monkeypatch.setattr(Path, "read_bytes", forbidden)
    monkeypatch.setattr(Path, "open", forbidden)
    assert cli.main(["plan"]) == 0
    captured = capsys.readouterr()
    value = json.loads(captured.out)
    assert value == cli.contract()
    assert value["remaining_maximum_requests"] == 28
    assert value["remaining_reply_requests"] == 15
    assert value["remaining_extraction_requests"] == 13
    assert value["paid_calls_enabled"] is False
    assert value["automatic_retry"] is False
    assert value["first_five_replayed_to_model"] is False
    assert captured.err == ""


def test_real_run_is_refused_before_files_provider_or_sdk(monkeypatch, capsys):
    accesses = []

    def forbidden(*_args, **_kwargs):
        accesses.append(True)
        raise RuntimeError(SECRET)

    monkeypatch.setattr(Path, "read_text", forbidden)
    monkeypatch.setattr(Path, "read_bytes", forbidden)
    monkeypatch.setattr(Path, "open", forbidden)
    monkeypatch.setattr(cli, "diagnose", forbidden)
    monkeypatch.setitem(
        sys.modules,
        "experiments.daily_provider_eval.backend",
        SimpleNamespace(NativeBackend=forbidden),
    )
    assert cli.main(["run"]) == 2
    captured = capsys.readouterr()
    output = json.loads(captured.out)
    assert output["status"] == "REFUSED"
    assert output["reason"] == "M62_REAL_REQUESTS_NOT_AUTHORIZED"
    assert output["real_model_calls"] == 0
    assert output["paid_continuation_enabled"] is False
    assert accesses == [] and captured.err == ""
    assert SECRET not in captured.out


@pytest.mark.parametrize(
    "arguments",
    [
        [SECRET],
        ["run", "--force", SECRET],
        ["run", "--api-key=" + SECRET],
        ["plan", "--provider-config=" + SECRET],
        ["plan", "--model=" + SECRET],
        ["diagnose", "--output", "fresh", "--api-key=" + SECRET],
        ["diagnose", "--output", "fresh", "--network"],
        ["diagnose", "--output", "fresh", "--skip-guard"],
        ["diagnose", "--output", "fresh", "--legacy-source=" + SECRET],
    ],
)
def test_bad_arguments_never_echo_secret_or_open_a_bypass(arguments, capsys):
    assert cli.main(arguments) == 2
    captured = capsys.readouterr()
    result = json.loads(captured.out)
    assert result["status"] == "REFUSED"
    assert result["real_model_calls"] == 0
    assert result["paid_continuation_enabled"] is False
    assert captured.err == "" and SECRET not in captured.out


def test_untrusted_setup_exception_type_message_and_trace_stay_private(monkeypatch, capsys):
    dangerous = type(SECRET, (Exception,), {})

    def fail(*_args):
        raise dangerous(SECRET)

    monkeypatch.setattr(cli, "diagnose", fail)
    assert cli.main(["diagnose", "--parent-run", "parent", "--output", "fresh"]) == 2
    captured = capsys.readouterr()
    result = json.loads(captured.out)
    assert result["status"] == "REFUSED" and result["real_model_calls"] == 0
    assert result["paid_continuation_enabled"] is False
    assert SECRET not in captured.out + captured.err
    assert "Traceback" not in captured.err and captured.err == ""


@pytest.mark.parametrize("kind", ["legacy", "candidate"])
def test_business_archive_extracts_only_exact_frozen_bytes(tmp_path, kind):
    archive, map_name, count = SOURCES[kind]
    index = json.loads((TOOLS / map_name).read_text(encoding="utf-8"))
    assert sha((TOOLS / archive).read_bytes()) == index["archive_sha256"]
    target = tmp_path / kind
    cli._copy_business_source(kind, target)
    actual = {
        p.relative_to(target).as_posix(): p.read_bytes() for p in target.rglob("*") if p.is_file()
    }
    assert len(actual) == count
    assert {name: sha(blob) for name, blob in actual.items()} == index["files"]
    assert not any("__pycache__" in p or p.endswith(".pyc") for p in actual)
    assert not any(p.endswith((".sqlite3", ".privacy.json", ".db")) for p in actual)
    if kind == "candidate":
        assert "experiments/memory_m6/dsh_once.py" not in actual
        assert not any(p.startswith("experiments/memory_m6/handoff/") for p in actual)
        assert index["source_commit"] == "2d4bd579491f1cea2e05b1236fbc06c501d44d40"
        assert index["source_map_sha256"] == (
            "089bc8ef845728692574305d7f30174f222f31df1e79aafad2ab4ba5e0fa21b8"
        )


@pytest.mark.parametrize("kind", ["legacy", "candidate"])
def test_archive_extraction_preserves_existing_destination(tmp_path, kind):
    target = tmp_path / "existing"
    target.mkdir()
    keep = target / "keep.txt"
    keep.write_bytes(b"Existing failure records must be preserved")
    with pytest.raises((ValueError, FileExistsError)):
        cli._copy_business_source(kind, target)
    assert list(target.iterdir()) == [keep]
    assert keep.read_bytes() == b"Existing failure records must be preserved"


@pytest.mark.parametrize("kind", ["legacy", "candidate"])
@pytest.mark.parametrize("mutation", ["archive", "map"])
def test_changed_pinned_archive_or_map_is_refused_before_extraction(
    tmp_path, monkeypatch, kind, mutation
):
    tools = tmp_path / "tools"
    tools.mkdir()
    for archive, map_name, _ in SOURCES.values():
        for name in (archive, map_name):
            shutil.copyfile(TOOLS / name, tools / name)
    archive, map_name, _ = SOURCES[kind]
    changed = tools / (archive if mutation == "archive" else map_name)
    changed.write_bytes(changed.read_bytes() + b"\nSYNTHETIC_TAMPER")
    monkeypatch.setattr(cli, "TOOLS", tools)
    target = tmp_path / "refused"
    with pytest.raises(ValueError):
        cli._copy_business_source(kind, target)
    assert not target.exists() or not list(target.rglob("*"))


def test_no_arbitrary_business_source_kind_can_be_selected(tmp_path):
    with pytest.raises((ValueError, KeyError)):
        cli._copy_business_source("../../" + SECRET, tmp_path / "outside")
    assert not (tmp_path / "outside").exists()


def mock_child(monkeypatch, response):
    calls = []

    def run(*args, **kwargs):
        calls.append((args, kwargs))
        if isinstance(response, BaseException):
            raise response
        return response

    monkeypatch.setattr(cli.subprocess, "run", run)
    return calls


@pytest.mark.parametrize("failure", ["exit", "timeout"])
def test_child_failure_keeps_no_untrusted_stream_and_never_retries(
    tmp_path, monkeypatch, capsys, failure
):
    response = (
        subprocess.TimeoutExpired(SECRET, timeout=180, output=SECRET, stderr=SECRET)
        if failure == "timeout"
        else SimpleNamespace(returncode=2, stdout=SECRET, stderr=SECRET)
    )
    calls = mock_child(monkeypatch, response)
    output = tmp_path / "not-created"
    with pytest.raises(ValueError) as error:
        cli._run_child(tmp_path, tmp_path / "parent", output, "synthetic-attempt")
    assert SECRET not in str(error.value)
    assert len(calls) == 1 and not output.exists()
    captured = capsys.readouterr()
    assert captured.out == captured.err == ""


@pytest.mark.parametrize("stdout", [SECRET, "{" + SECRET, "x" * 200_000 + SECRET])
def test_unparseable_or_oversized_child_output_is_never_echoed_or_persisted(
    tmp_path, monkeypatch, capsys, stdout
):
    calls = mock_child(monkeypatch, SimpleNamespace(returncode=0, stdout=stdout, stderr=SECRET))
    output = tmp_path / "no-private-stream-file"
    with pytest.raises(ValueError) as error:
        cli._run_child(tmp_path, tmp_path / "parent", output, "synthetic-attempt")
    assert SECRET not in str(error.value)
    assert len(calls) == 1 and not output.exists()
    captured = capsys.readouterr()
    assert captured.out == captured.err == ""


def test_even_rejected_child_gets_only_the_clean_process_environment(tmp_path, monkeypatch, capsys):
    for name in ("DEEPSEEK_API_KEY", "OPENAI_API_KEY", "ASTRBOT_ROOT", "HTTPS_PROXY"):
        monkeypatch.setenv(name, SECRET)
    calls = mock_child(monkeypatch, SimpleNamespace(returncode=0, stdout=SECRET, stderr=SECRET))
    with pytest.raises(ValueError):
        cli._run_child(tmp_path, tmp_path / "parent", tmp_path / "output", "test-attempt")
    assert len(calls) == 1
    arguments, options = calls[0]
    assert arguments[0][0] == sys.executable and arguments[0][1] == "-I"
    assert options["check"] is False and options["timeout"] == 180
    assert options["capture_output"] is True
    assert options["env"]["PYTHONDONTWRITEBYTECODE"] == "1"
    assert not {"DEEPSEEK_API_KEY", "OPENAI_API_KEY", "ASTRBOT_ROOT", "HTTPS_PROXY"} & set(
        options["env"]
    )
    assert SECRET not in json.dumps(options["env"])
    captured = capsys.readouterr()
    assert captured.out == captured.err == ""


@pytest.mark.parametrize(
    "mutation",
    [
        lambda value: value.update(exception_message=SECRET),
        lambda value: value["diagnostics"].update(exception_type=SECRET),
        lambda value: value["diagnostics"].update(provider_request_count=True),
        lambda value: value["route"].update(exception_message=SECRET),
        lambda value: value["route"].update(headers={"authorization": SECRET}),
        lambda value: value["transport"].update(exception_message=SECRET),
        lambda value: value["transport"].update(headers={"authorization": SECRET}),
        lambda value: value["transport"].update(network_denial_events=[SECRET]),
        lambda value: value["component_entries"].update(exception_message=SECRET),
        lambda value: value.update(real_model_calls=False),
        lambda value: value.update(paid_continuation_enabled=True),
        lambda value: value.update(original_root_cause_confirmed=True),
    ],
)
def test_child_rejects_even_c_metadata_with_unknown_sensitive_nested_content(
    tmp_path, monkeypatch, capsys, mutation
):
    value = cli._empty_case()
    mutation(value)
    calls = mock_child(
        monkeypatch,
        SimpleNamespace(returncode=0, stdout=json.dumps(value), stderr=SECRET),
    )
    output = tmp_path / "no-untrusted-result-file"
    with pytest.raises(ValueError) as error:
        cli._run_child(tmp_path, tmp_path / "parent", output, "test-attempt")
    assert SECRET not in str(error.value)
    assert len(calls) == 1 and not output.exists()
    captured = capsys.readouterr()
    assert captured.out == captured.err == ""


@pytest.fixture(scope="module")
def native_campaign(tmp_path_factory, parent_template):
    """A software-only parent, with actual Context/Provider routes hard stopped."""
    work = tmp_path_factory.mktemp("m62-controller-native")
    parent_bundle = work / "original-parent"
    shutil.copytree(parent_template, parent_bundle)
    parent = parent_bundle / "results" / parent_fixtures.PARENT_NAME
    before = parent_fixtures.tree_hashes(parent_bundle)
    output = work / "diagnosis"
    result = cli.diagnose(parent, output)
    summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    assert parent_fixtures.tree_hashes(parent_bundle) == before
    assert result["real_model_calls"] == 0
    assert summary["parent_verified"] is False
    assert summary["acceptance_scope"] == "SOFTWARE_TEST_ONLY"
    assert "parent_not_real_provider" in summary["parent_gaps"]
    assert summary["original_root_cause_confirmed"] is False
    assert summary["source_fix_qualified"] is False
    assert summary["paid_continuation_enabled"] is False
    assert summary["real_model_calls"] == 0
    assert summary["remaining_authorized_requests"] == 28
    return parent, output, summary


def test_actual_controller_runs_both_frozen_sources_without_any_model_response(native_campaign):
    parent, output, summary = native_campaign
    assert summary["pair"]["classification"] == cli.B
    assert summary["pair"]["same_pinned_sdk_sources"] is True
    assert summary["parent_unchanged"] is True
    for kind, count in (("legacy", 124), ("candidate", 99)):
        result = summary["results"][kind]
        assert result["classification"] == cli.B
        assert result["expected_interception"] is True
        assert result["diagnostics"]["exception_type"] is None
        assert result["diagnostics"]["primary_failure"] is None
        assert result["diagnostics"]["dispatch_started"] is True
        assert result["diagnostics"]["provider_request_count"] == 0
        assert result["component_entries"] == {"context": True, "provider": True}
        assert result["transport"]["http_transport_interceptions"] == 1
        assert result["transport"]["network_denial_count"] == 0
        assert result["route"]["native_context_calls"] == 1
        assert result["route"]["real_model_requests"] == 0
        assert result["route"]["real_model_responses"] == 0
        actual = json.loads(
            (output / kind / "diagnostic" / "attempt.private.json").read_text(encoding="utf-8")
        )
        evidence = cli._load_tool("parent_snapshot").inspect_parent(parent)
        assert actual["turns"][:5] == list(evidence.completed_turns)
        receipt = json.loads((output / "source-verification.json").read_text(encoding="utf-8"))
        assert receipt[kind]["file_count"] == count
        assert receipt[kind]["compiled_cache_copied"] is False
        assert receipt[kind]["tool_files_inserted_into_business_source"] is False
    started = list((output / "control").glob("*.started.json"))
    finished = list((output / "control").glob("*.finished.json"))
    assert len(started) == len(finished) == 1
    assert json.loads(started[0].read_text())["maximum_real_requests"] == 0
    assert json.loads(finished[0].read_text())["real_model_calls"] == 0


def a_projection(source):
    """Build a unit-only A projection; this is not a second runtime observation."""
    result = copy.deepcopy(source)
    result.update(
        classification=cli.A,
        diagnostic_code="M62_PLUGIN_FAILURE_OBSERVED_BEFORE_HTTP",
        expected_interception=False,
        last_observed_stage="prompt",
        observed_failure_origin="CHAT_SERVICE_OUTER_HANDLER",
        component_entries={"context": False, "provider": False},
        diagnostics={
            "exception_type": "RuntimeError",
            "failure_stage": "prompt",
            "primary_failure": "PROMPT_FAILED",
            "dispatch_started": False,
            "provider_request_count": 0,
        },
    )
    result["transport"].update(
        http_transport_interceptions=0,
        expected_http_stops=0,
        http_envelope=None,
    )
    result["route"].update(native_context_calls=0)
    return result


def assert_no_qualification(value):
    assert value["original_root_cause_confirmed"] is False
    assert value["source_fix_qualified"] is False
    assert value["paid_continuation_enabled"] is False
    assert value["real_model_calls"] == 0


@pytest.mark.parametrize(
    "legacy_kind,candidate_kind", [("B", "B"), ("B", "A"), ("A", "A"), ("A", "B")]
)
def test_pair_observations_never_qualify_original_root_or_paid_execution(
    native_campaign, legacy_kind, candidate_kind
):
    _, _, summary = native_campaign
    legacy = copy.deepcopy(summary["results"]["legacy"])
    candidate = copy.deepcopy(summary["results"]["candidate"])
    if legacy_kind == "A":
        legacy = a_projection(legacy)
    if candidate_kind == "A":
        candidate = a_projection(candidate)
    result = cli.classify_pair(legacy, candidate)
    expected = {
        ("B", "B"): cli.B,
        ("B", "A"): cli.D,
        ("A", "A"): cli.A,
        ("A", "B"): "SOURCE_DIFFERENCE_REQUIRES_CAUSAL_REVIEW",
    }[(legacy_kind, candidate_kind)]
    assert result["classification"] == expected
    assert result["compatibility_difference_observed"] is (expected == cli.D)
    assert_no_qualification(result)


@pytest.mark.parametrize("changed", ["version", "source_hash"])
def test_sdk_version_or_exact_code_difference_prevents_d_compatibility_claim(
    native_campaign, changed
):
    _, _, summary = native_campaign
    legacy = copy.deepcopy(summary["results"]["legacy"])
    candidate = a_projection(summary["results"]["candidate"])
    if changed == "version":
        candidate["route"]["openai_version"] = "999.0.0"
    else:
        key = next(iter(candidate["route"]["source_sha256"]))
        candidate["route"]["source_sha256"][key] = "0" * 64
    result = cli.classify_pair(legacy, candidate)
    assert result["classification"] == cli.C
    assert result["same_pinned_sdk_sources"] is False
    assert result["compatibility_difference_observed"] is False
    assert_no_qualification(result)


@pytest.mark.parametrize("side", ["legacy", "candidate"])
def test_missing_case_keeps_pair_c_instead_of_mistaking_it_for_a_fix(native_campaign, side):
    _, _, summary = native_campaign
    values = copy.deepcopy(summary["results"])
    values[side] = cli._empty_case()
    result = cli.classify_pair(values["legacy"], values["candidate"])
    assert result["classification"] == cli.C
    assert result["compatibility_difference_observed"] is False
    assert_no_qualification(result)


@pytest.mark.parametrize(
    "contradiction",
    ["missing_envelope", "dispatch_not_started", "wrong_stage", "overflow", "not_closed"],
)
def test_contradictory_b_receipt_cannot_claim_normal_http_arrival(
    native_campaign, contradiction, tmp_path, monkeypatch, capsys
):
    _, _, summary = native_campaign
    value = copy.deepcopy(summary["results"]["candidate"])
    if contradiction == "missing_envelope":
        value["transport"]["http_envelope"] = None
    elif contradiction == "dispatch_not_started":
        value["diagnostics"]["dispatch_started"] = False
    elif contradiction == "wrong_stage":
        value["last_observed_stage"] = "retrieval"
    elif contradiction == "overflow":
        value["transport"]["counter_overflow"] = True
    else:
        value["route"]["closed"] = False
    calls = mock_child(
        monkeypatch,
        SimpleNamespace(returncode=0, stdout=json.dumps(value), stderr=SECRET),
    )
    output = tmp_path / "no-inconsistent-child-record"
    with pytest.raises(ValueError) as error:
        cli._run_child(tmp_path, tmp_path / "parent", output, "test-attempt")
    assert SECRET not in str(error.value)
    assert len(calls) == 1 and not output.exists()
    captured = capsys.readouterr()
    assert captured.out == captured.err == ""


@pytest.mark.parametrize(
    "mutation",
    [
        lambda v: v["transport"].update(network_denial_count=False),
        lambda v: v["transport"].update(http_transport_interceptions=True),
        lambda v: v["transport"].update(expected_http_stops=True),
        lambda v: v["transport"].update(provider_request_count=False),
        lambda v: v["route"].update(native_context_calls=True),
        lambda v: v["route"].update(sdk_max_retries=False),
        lambda v: v["route"].update(real_model_requests=False),
        lambda v: v["route"].update(headers={"authorization": SECRET}),
        lambda v: v["transport"]["http_envelope"].update(headers={"authorization": SECRET}),
        lambda v: v["transport"]["http_envelope"].update(message_roles=[SECRET]),
        lambda v: v["transport"]["http_envelope"].update(origin="https://" + SECRET),
        lambda v: v["route"]["source_sha256"].update({"HTTPX.AsyncClient.send": 0}),
        lambda v: v["route"].update(source_sha256={f"unknown-{i}": "0" * 64 for i in range(7)}),
        lambda v: v["route"]["controlled_differences_from_original_m6"].append(SECRET),
        lambda v: v["route"]["inactive_subsystems"].append(SECRET),
    ],
)
def test_actual_b_projection_rejects_bool_counts_forged_components_and_sensitive_extras(
    native_campaign, tmp_path, monkeypatch, capsys, mutation
):
    _, _, summary = native_campaign
    value = copy.deepcopy(summary["results"]["candidate"])
    mutation(value)
    calls = mock_child(
        monkeypatch,
        SimpleNamespace(returncode=0, stdout=json.dumps(value), stderr=SECRET),
    )
    with pytest.raises(ValueError) as error:
        cli._run_child(tmp_path, tmp_path / "parent", tmp_path / "unwritten", "test-attempt")
    assert SECRET not in str(error.value)
    assert len(calls) == 1 and not (tmp_path / "unwritten").exists()
    captured = capsys.readouterr()
    assert captured.out == captured.err == ""


def test_unqualified_runtime_refuses_before_parent_or_provider_access(tmp_path, monkeypatch):
    called = []

    def forbidden(*_args):
        called.append(True)
        raise RuntimeError(SECRET)

    monkeypatch.setattr(cli, "_runtime", lambda: {"qualified_software_runtime": False})
    monkeypatch.setattr(cli, "_load_tool", forbidden)
    output = tmp_path / "unwritten"
    with pytest.raises(ValueError) as error:
        cli.diagnose(tmp_path / "not-read", output)
    assert SECRET not in str(error.value)
    assert not called and not output.exists()


@pytest.mark.parametrize("problem", ["wrong_sdk", "missing_sdk", "wrong_os"])
def test_runtime_qualification_is_explicit_and_does_not_guess(problem, monkeypatch):
    if problem == "wrong_sdk":
        monkeypatch.setattr(cli.importlib.metadata, "version", lambda _name: "4.29.5")
    elif problem == "missing_sdk":

        def missing(_name):
            raise cli.importlib.metadata.PackageNotFoundError("astrbot")

        monkeypatch.setattr(cli.importlib.metadata, "version", missing)
    else:
        monkeypatch.setattr(cli.platform, "system", lambda: "UnqualifiedSyntheticOS")
    result = cli._runtime()
    assert result["qualified_software_runtime"] is False
    assert result["physical_ssd_verified"] is False
    assert result["hardware_power_loss_verified"] is False


def test_repeat_diagnosis_does_not_overwrite_completed_or_failed_control(native_campaign):
    parent, output, _ = native_campaign
    before = parent_fixtures.tree_hashes(output)
    parent_before = parent_fixtures.tree_hashes(parent.parent.parent)
    with pytest.raises(ValueError):
        cli.diagnose(parent, output)
    assert parent_fixtures.tree_hashes(output) == before
    assert parent_fixtures.tree_hashes(parent.parent.parent) == parent_before


@pytest.mark.parametrize("where", ["parent", "parent_bundle", "tool_repository"])
def test_fresh_output_cannot_be_created_inside_the_parent_or_source_tree(native_campaign, where):
    parent, _, _ = native_campaign
    target = {
        "parent": parent / "new-m62-output",
        "parent_bundle": parent.parent.parent / "new-m62-output",
        "tool_repository": ROOT / "new-m62-output-refused",
    }[where]
    assert not target.exists()
    before = parent_fixtures.tree_hashes(parent.parent.parent)
    with pytest.raises(ValueError):
        cli.diagnose(parent, target)
    assert not target.exists()
    assert parent_fixtures.tree_hashes(parent.parent.parent) == before


@pytest.mark.parametrize("stage", ["BOOTSTRAP", "NATIVE_SDK_ROUTE", "PLUGIN_CHAIN"])
def test_setup_failure_has_separate_safe_metadata_and_is_not_an_original_plugin_failure(
    tmp_path, monkeypatch, capsys, stage
):
    dangerous = type(SECRET, (Exception,), {})
    output = tmp_path / "private-setup-output"
    output.mkdir()

    def fail(*_args, observation):
        observation["stage"] = stage
        raise dangerous(SECRET)

    monkeypatch.setattr(cli, "_child", fail)
    cli._child_entry(["parent", str(output), "synthetic-attempt"])
    captured = capsys.readouterr()
    result = json.loads(captured.out)
    assert result == cli._empty_case()
    diagnostic = json.loads((output / "setup-safe-diagnostic.json").read_text(encoding="utf-8"))
    assert diagnostic == {
        "format": "nianqing-m62-setup-observation/1",
        "exception_type": "UnknownException",
        "setup_stage": stage,
        "is_original_plugin_failure": False,
    }
    assert json.loads((output / "setup-unverified.json").read_text()) == result
    contents = "\n".join(p.read_text(encoding="utf-8") for p in output.iterdir())
    assert SECRET not in contents + captured.out + captured.err
    assert "Traceback" not in contents + captured.err
    assert captured.err == ""


def test_formal_finished_marker_is_c_when_only_software_parent_evidence_exists(native_campaign):
    _, output, summary = native_campaign
    finished = json.loads(
        (output / "control" / "diagnostic.finished.json").read_text(encoding="utf-8")
    )
    assert finished["classification"] == cli.C
    assert summary["classification"] == cli.C
    assert "PARENT_NOT_VERIFIED" in summary["reconstruction_gaps"]
    assert "PARENT_EVIDENCE_GAPS" in summary["reconstruction_gaps"]
    if summary["runtime"]["system"] != "Windows":
        assert "RUNTIME_NOT_ORIGINAL_WINDOWS" in summary["reconstruction_gaps"]
    assert summary["pair"]["classification"] == cli.B
    assert all(result["classification"] == cli.B for result in summary["results"].values())


@pytest.mark.parametrize(
    "verified,gaps,system,python_version,sqlite_version,required_gap",
    [
        (False, (), "Windows", "3.12.10", "3.49.1", "PARENT_NOT_VERIFIED"),
        (
            True,
            ("SYNTHETIC_METADATA_GAP",),
            "Windows",
            "3.12.10",
            "3.49.1",
            "PARENT_EVIDENCE_GAPS",
        ),
        (True, (), "Linux", "3.12.10", "3.49.1", "RUNTIME_NOT_ORIGINAL_WINDOWS"),
        (True, (), "Windows", "3.12.16", "3.49.1", "PYTHON_RUNTIME_DIFFERENT_FROM_PARENT"),
        (True, (), "Windows", "3.12.10", "3.50.0", "SQLITE_RUNTIME_DIFFERENT_FROM_PARENT"),
        (True, (), "Windows", "3.12.10", "3.49.1", None),
    ],
)
def test_formal_outcome_checks_each_parent_and_original_runtime_condition(
    native_campaign,
    tmp_path,
    monkeypatch,
    verified,
    gaps,
    system,
    python_version,
    sqlite_version,
    required_gap,
):
    """Control-field projections are unit data, never verified real parents."""
    parent, _, existing = native_campaign
    snapshot = cli._load_tool("parent_snapshot")
    original = snapshot.inspect_parent(parent)
    projected = SimpleNamespace(
        campaign_id=original.campaign_id,
        anchor_sha256=original.anchor_sha256,
        verified=verified,
        gaps=gaps,
        verification={
            "kind": "UNIT_CONTROL_FIELDS_ONLY_NOT_DSH_PARENT_VERIFICATION",
            "verified": verified,
            "gaps": list(gaps),
        },
    )
    load = cli._load_tool

    def tool(name):
        if name == "parent_snapshot":
            return SimpleNamespace(inspect_parent=lambda _path: projected)
        return load(name)

    runtime = copy.deepcopy(existing["runtime"])
    runtime.update(
        system=system,
        python=python_version,
        sqlite=sqlite_version,
        qualified_software_runtime=True,
    )
    monkeypatch.setattr(cli, "_runtime", lambda: runtime)
    monkeypatch.setattr(cli, "_load_tool", tool)
    monkeypatch.setattr(
        cli,
        "_run_child",
        lambda source, *_args: copy.deepcopy(existing["results"][source.name]),
    )
    output = tmp_path / "unit-control-projection"
    result = cli.diagnose(parent, output)
    summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    expected = cli.B if required_gap is None else cli.C
    assert result["classification"] == expected
    assert summary["classification"] == expected
    if required_gap is None:
        assert summary["reconstruction_gaps"] == []
        assert summary["acceptance_scope"] == "DSH_SYNTHETIC_REAL_PARENT_DIAGNOSTIC"
    else:
        assert required_gap in summary["reconstruction_gaps"]
        assert summary["acceptance_scope"] == "SOFTWARE_TEST_ONLY"
    assert summary["pair"]["classification"] == cli.B
    assert_no_qualification(summary)


def test_child_environment_mapping_never_enumerates_or_reads_other_credential_values(
    tmp_path, monkeypatch
):
    """items()/values() would read secrets even when their output is discarded."""
    value = cli._empty_case()
    cli._validate_case(value)  # Preload safe labels before replacing process env.
    allowed = {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LD_LIBRARY_PATH"}
    import os

    known = {name: os.environ[name] for name in allowed if name in os.environ}

    class EnvironmentTrap(dict):
        def items(self):
            raise AssertionError("Environment items would read " + SECRET)

        def values(self):
            raise AssertionError("Environment values would read " + SECRET)

        def __getitem__(self, name):
            if name not in allowed:
                raise AssertionError("Unselected credential access " + SECRET)
            return super().__getitem__(name)

        def get(self, name, default=None):
            if name not in allowed:
                raise AssertionError("Unselected credential access " + SECRET)
            return super().get(name, default)

    trap = EnvironmentTrap(known)
    dict.__setitem__(trap, "DEEPSEEK_API_KEY", SECRET)
    calls = mock_child(
        monkeypatch,
        SimpleNamespace(returncode=0, stdout=json.dumps(value), stderr=""),
    )
    with monkeypatch.context() as env_patch:
        env_patch.setattr(cli.os, "environ", trap)
        result = cli._run_child(tmp_path, tmp_path / "parent", tmp_path / "output", "test-attempt")
    assert result == value
    assert len(calls) == 1
    environment = calls[0][1]["env"]
    assert "DEEPSEEK_API_KEY" not in environment and SECRET not in json.dumps(environment)
