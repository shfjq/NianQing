"""M6 grants and request accounting; sockets and real model calls are forbidden."""

import hashlib
import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from experiments.daily_provider_eval.backend import NativeBackend
from experiments.daily_provider_eval.cases import corpus_sha256 as m4_corpus
from experiments.daily_provider_eval.config import ConfigurationError
from experiments.memory_m5.config import campaign_sha256 as m5_campaign
from experiments.memory_m6.__main__ import _artifact_hashes, _seal_databases, plan
from experiments.memory_m6.config import M6Profile, campaign_sha256, load_profile, request_plan
from experiments.memory_m6.scenarios import REVIEW_DIMENSIONS, corpus_sha256, sequences
from nianqing.memory import ambiguous_statement

ROOT = Path(__file__).resolve().parents[1]


def child(tmp_path, *args):
    script = """
import sys
def deny(event,args):
    if event in ('socket.connect','socket.connect_ex','socket.getaddrinfo'):
        raise AssertionError('M6 entry tests cannot use a network')
sys.addaudithook(deny)
from experiments.memory_m6.__main__ import main
result=main(sys.argv[1:])
assert 'astrbot.core' not in sys.modules, 'Planning/check must not start the native host'
raise SystemExit(result)
"""
    return subprocess.run(
        [sys.executable, "-c", script, *map(str, args)],
        cwd=tmp_path,
        env={
            "PYTHONPATH": str(ROOT),
            "PYTHONIOENCODING": "utf-8",
            "LD_LIBRARY_PATH": str(Path(sys.base_prefix) / "lib"),
        },
        text=True,
        capture_output=True,
        timeout=60,
        check=False,
    )


def grant(plan_name="minimum", **changes):
    return M6Profile(
        plan_name=plan_name,
        allow_calls=True,
        allow_cloud=True,
        approval_reference="synthetic-unit-grant-no-paid-request",
        corpus_sha256=campaign_sha256(plan_name),
        **changes,
    )


@pytest.mark.parametrize(
    ("name", "turns", "ceiling"), [("minimum", 20, 40), ("recommended", 48, 96)]
)
def test_request_budget_counts_every_native_extraction_without_fixture_substitution(
    name, turns, ceiling
):
    budget = request_plan(name)
    corpus = sequences(name)
    eligible = sum(not ambiguous_statement(turn.statement) for seq in corpus for turn in seq.turns)
    assert budget["reply_requests"] == budget["conversation_turns"] == turns
    assert budget["sequence_count"] == len(corpus)
    assert budget["eligible_extraction_requests"] == eligible > 0
    assert budget["maximum_requests"] == turns + eligible
    assert budget["maximum_requests"] <= budget["protocol_hard_ceiling_requests"] == ceiling
    assert budget["maximum_output_tokens"] == (turns + eligible) * 400
    assert budget["max_output_tokens_per_request"] == 400
    assert budget["connectivity_probe_requests"] == budget["social_analysis_requests"] == 0
    assert budget["automatic_retry"] is False
    for seq, row in zip(corpus, budget["sequence_request_schedule"], strict=True):
        assert row["sequence_id"] == seq.identifier
        for turn, item in zip(seq.turns, row["turns"], strict=True):
            assert item["reply_requests"] == 1
            assert item["eligible_extraction_requests"] == int(
                not ambiguous_statement(turn.statement)
            )


@pytest.mark.parametrize("name", ["minimum", "recommended"])
def test_plan_preserves_four_unreviewed_dimensions_and_has_no_model_results(name):
    result = plan(name)
    assert result["status"] == "PLANNED_NOT_AUTHORIZED"
    assert result["campaign"] == "M6" and result["context_turns"] == 6
    assert result["automatic_extraction"] is True
    assert result["fixture_model_replies"] is False
    assert result["future_contexts"] == "NOT_EXECUTED_AWAITING_PRIOR_REAL_REPLY"
    assert result["real_model_calls"] == 0
    assert result["actual_cost"] is result["input_tokens"] is None
    assert result["corpus_sha256"] == campaign_sha256(name)
    assert result["scenario_sha256"] == corpus_sha256(name)
    assert set(result["review_dimensions"]) == set(REVIEW_DIMENSIONS)
    assert set(result["review_dimensions"].values()) == {"NOT_REVIEWED"}
    profile = M6Profile(plan_name=name)
    assert not profile.allow_calls and not profile.allow_cloud
    with pytest.raises(PermissionError):
        profile.require_authorized(campaign_sha256(name))


@pytest.mark.parametrize(
    "change",
    [
        {"campaign": "M5"},
        {"provider_id": "session-default"},
        {"model": "deepseek-v4-pro"},
        {"context_turns": 0},
        {"plan_name": "holdout"},
        {"max_calls": 97},
        {"max_output_tokens": 401},
        {"deployment": "local"},
        {"purpose": "connectivity"},
        {"api_base": "https://unapproved.invalid"},
        {"api_base": "https://api.deepseek.com/v1"},
        {"api_key": "synthetic-secret-must-not-be-exported"},
    ],
)
def test_m6_profile_cannot_change_approved_model_destination_or_protocol(change):
    with pytest.raises(ValidationError):
        M6Profile(**change)


@pytest.mark.parametrize("name", ["minimum", "recommended"])
def test_authorization_is_for_the_exact_m6_plan_and_includes_extraction(name):
    budget = request_plan(name)["maximum_requests"]
    profile = grant(name, max_calls=budget)
    profile.require_authorized(campaign_sha256(name), cases=budget)
    assert campaign_sha256(name) == campaign_sha256(name)
    assert campaign_sha256(name) != corpus_sha256(name)
    assert campaign_sha256(name) != m5_campaign()
    for wrong in (
        m4_corpus(),
        m5_campaign(),
        campaign_sha256("recommended" if name == "minimum" else "minimum"),
    ):
        with pytest.raises(PermissionError):
            profile.require_authorized(wrong, cases=budget)
    for partial in (0, True, 1, budget - 1, budget + 1):
        with pytest.raises(PermissionError):
            profile.require_authorized(campaign_sha256(name), cases=partial)
    with pytest.raises(PermissionError):
        profile.require_authorized(campaign_sha256(name), cases=budget, purpose="connectivity")
    too_small = grant(name, max_calls=budget - 1)
    with pytest.raises(PermissionError):
        too_small.require_authorized(campaign_sha256(name), cases=budget)


async def test_native_wire_budget_reserves_unknown_attempts_and_forbids_extra_requests():
    profile = grant()
    budget = request_plan(profile.plan_name)["maximum_requests"]
    backend = NativeBackend(profile, {"key": []}, evaluation_fingerprint=campaign_sha256())
    backend._busy, backend._output_limit, backend._call_limit = True, 400, budget
    payload = {"model": "deepseek-flash", "max_tokens": 400, "stream": False, "messages": []}

    def request(value):
        return httpx.Request("POST", "https://api.deepseek.com/chat/completions", json=value)

    for invalid in (
        {**payload, "max_tokens": 401},
        {**payload, "model": "deepseek-v4-pro"},
        {**payload, "tools": [{"name": "forbidden"}]},
        {**payload, "functions": [{"name": "forbidden"}]},
    ):
        with pytest.raises(PermissionError):
            await backend.before_request(request(invalid))
    assert backend.wire_requests == []
    for _ in range(budget):
        backend._case_sent = False
        await backend.before_request(request(payload))
        with pytest.raises(PermissionError):
            await backend.before_request(request(payload))
    assert len(backend.wire_requests) == budget and backend.responses == 0
    backend._case_sent = False
    with pytest.raises(PermissionError):
        await backend.before_request(request(payload))
    assert len(backend.wire_requests) == budget


def test_default_cli_and_plan_do_not_initialize_sdk_create_state_or_use_network(tmp_path):
    for args, status in (((), "NOT_RUN_NO_AUTHORIZATION"), (("plan",), "PLANNED_NOT_AUTHORIZED")):
        result = child(tmp_path, *args)
        assert result.returncode == 0, result.stderr
        value = json.loads(result.stdout)
        assert value["status"] == status and value["real_model_calls"] == 0
        assert value["provider_id"] == "nianqing-deepseek-flash"
        assert value["model"] == "deepseek-flash"
    assert list(tmp_path.iterdir()) == []


def test_unauthorized_run_refuses_before_credentials_sdk_or_output(tmp_path):
    profile = tmp_path / "m6.json"
    profile.write_text(json.dumps(M6Profile().model_dump()), encoding="utf-8")
    output = tmp_path / "never-created"
    result = child(
        tmp_path,
        "run",
        "--profile",
        profile,
        "--astrbot-config",
        tmp_path / "missing-private-configuration.json",
        "--output",
        output,
    )
    assert result.returncode == 2, result.stderr
    assert json.loads(result.stdout)["reason"] == "MODEL_CALLS_NOT_AUTHORIZED"
    assert not output.exists()


def test_nonsecret_check_uses_explicit_provider_without_initializing_native_client(tmp_path):
    secret = "synthetic-credential-not-for-real-provider"
    profile = tmp_path / "m6.json"
    profile.write_text(json.dumps(M6Profile().model_dump()), encoding="utf-8")
    configuration = tmp_path / "host.json"
    configuration.write_text(
        json.dumps(
            {
                "provider": [
                    {
                        "id": "nianqing-deepseek-flash",
                        "enable": True,
                        "type": "openai_chat_completion",
                        "model": "deepseek-flash",
                        "api_base": "https://api.deepseek.com",
                        "key": [secret],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    result = child(tmp_path, "check", "--profile", profile, "--astrbot-config", configuration)
    assert result.returncode == 0, result.stderr
    assert secret not in result.stdout + result.stderr
    value = json.loads(result.stdout)
    assert value["status"] == "CONFIGURATION_CHECKED_NOT_TESTED"
    assert value["real_model_calls"] == 0
    assert value["provider_id"] == "nianqing-deepseek-flash"


def test_malformed_profile_error_never_echoes_supplied_secret(tmp_path):
    path = tmp_path / "invalid.json"
    secret = "synthetic-unrecognized-secret-field"
    path.write_text(json.dumps({"api_key": secret}), encoding="utf-8")
    with pytest.raises(ValueError) as failure:
        load_profile(path)
    assert secret not in str(failure.value)


@pytest.mark.parametrize("name", ["minimum", "recommended"])
def test_prepared_database_and_all_sealed_files_survive_the_cli_process_exit(tmp_path, name):
    """The native host is allowed here; actual network connections are not."""
    script = """
import sys
def deny(event,args):
    if event in ('socket.connect','socket.connect_ex','socket.getaddrinfo'):
        raise AssertionError('No network in M6 preparation')
sys.addaudithook(deny)
from experiments.memory_m6.__main__ import main
raise SystemExit(main(sys.argv[1:]))
"""
    output = tmp_path / "new-preparation"
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            script,
            "prepare",
            "--plan",
            name,
            "--output",
            str(output),
        ],
        cwd=tmp_path,
        env={
            "PYTHONPATH": str(ROOT),
            "PYTHONIOENCODING": "utf-8",
            "LD_LIBRARY_PATH": str(Path(sys.base_prefix) / "lib"),
        },
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    manifest = json.loads((output / "manifest.json").read_text())
    assert manifest["status"] == "PREPARED_ONLY" and manifest["real_model_calls"] == 0
    sealing = manifest["database_sealing"]
    assert sealing["status"] == "CHECKPOINTED_AND_VERIFIED"
    assert len(sealing["databases"]) == request_plan(name)["sequence_count"]
    expected_transients = {
        row["path"] + suffix for row in sealing["databases"] for suffix in ("-wal", "-shm")
    }
    assert set(sealing["transient_exclusions"]) == expected_transients
    assert not expected_transients.intersection(manifest["files"])
    for row in sealing["databases"]:
        assert row["schema"] == 9 and row["integrity_check"] == "ok"
        assert row["checkpoint"] == {"busy": 0, "log_frames": 0, "checkpointed_frames": 0}
        path = output / row["path"]
        assert row["path"] in manifest["files"]
        assert row["path"] + ".privacy.json" in manifest["files"]
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
            assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert conn.execute("SELECT count(*) FROM dialogue").fetchone()[0] == 0
    # This runs after the child and its last SQLite handle have terminated,
    # and after reopening every main DB read-only. No main DB is excluded.
    for name, expected in manifest["files"].items():
        path = output / name
        assert path.is_file(), name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, name


def _synthetic_wal_database(tmp_path):
    root = tmp_path / "new-artifact"
    path = root / "prepared" / "state" / "synthetic-sequence" / "nianqing.sqlite3"
    path.parent.mkdir(parents=True)
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA user_version=9")
    connection.execute("CREATE TABLE example(value INTEGER)")
    connection.execute("INSERT INTO example VALUES(1)")
    connection.commit()
    return root, path, connection


def test_only_verified_database_sidecars_are_excluded_from_artifact_hashes(tmp_path):
    root, database, connection = _synthetic_wal_database(tmp_path)
    unrelated = root / "unrelated-material-wal"
    unrelated.write_bytes(b"must remain part of the sealed materials")
    try:
        report = _seal_databases(root, expected_count=1)
        files = _artifact_hashes(root, excluded=report["transient_exclusions"])
        assert unrelated.relative_to(root).as_posix() in files
        key = database.relative_to(root).as_posix()
        assert key in files and key + "-wal" not in files and key + "-shm" not in files
    finally:
        connection.close()
    assert hashlib.sha256(database.read_bytes()).hexdigest() == files[key]


def test_busy_database_refuses_sealing_without_losing_original_data(tmp_path):
    root, database, connection = _synthetic_wal_database(tmp_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("INSERT INTO example VALUES(2)")
        with pytest.raises(ConfigurationError):
            _seal_databases(root, expected_count=1)
        connection.rollback()
    finally:
        connection.close()
    with closing(sqlite3.connect(database)) as checked:
        assert checked.execute("SELECT value FROM example").fetchall() == [(1,)]
        assert checked.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


@pytest.mark.parametrize("linked_parent", [False, True])
def test_database_and_artifact_sealing_refuse_links_before_reading_targets(
    tmp_path, monkeypatch, linked_parent
):
    root = tmp_path / "new-artifact"
    path = root / "prepared" / "state" / "synthetic-sequence" / "nianqing.sqlite3"
    target_directory = tmp_path / "unrelated-private-directory"
    target_directory.mkdir()
    target = target_directory / "nianqing.sqlite3"
    target.write_bytes(b"not a database and not an experiment input")
    if linked_parent:
        path.parent.parent.mkdir(parents=True)
        path.parent.symlink_to(target_directory, target_is_directory=True)
    else:
        path.parent.mkdir(parents=True)
        path.symlink_to(target)

    def forbidden_connection(*args, **kwargs):
        raise AssertionError("The linked target must not be opened")

    monkeypatch.setattr(sqlite3, "connect", forbidden_connection)
    with pytest.raises(ConfigurationError):
        _seal_databases(root, expected_count=1)
    with pytest.raises(ConfigurationError):
        _artifact_hashes(root)
    assert target.read_bytes() == b"not a database and not an experiment input"
