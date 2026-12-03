"""Cooperative M6 one-shot guard tests: fake dispatch only, no SDK or network."""

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from experiments.memory_m6 import dsh_once as once
from experiments.memory_m6.config import M6Profile, campaign_sha256, load_profile

ROOT = Path(__file__).resolve().parents[1]
SENTINEL = "fixture-secret-never-echo-this"


@pytest.fixture(autouse=True)
def no_network_or_original_dispatch(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("SDK dispatch and network are forbidden in launcher tests")

    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(once, "_dispatch", forbidden)


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    monkeypatch.setattr(once, "_guard_runtime", lambda: None)
    workspace = tmp_path / "bundle"
    workspace.mkdir()
    profile = M6Profile(
        allow_calls=True,
        allow_cloud=True,
        approval_reference=once.APPROVAL_REFERENCE,
        corpus_sha256=once.CAMPAIGN_SHA256,
        max_calls=37,
    ).model_dump()
    (workspace / once.PROFILE_NAME).write_text(json.dumps(profile), encoding="utf-8")
    config = tmp_path / "secure-existing-astrbot.json"
    config.write_text(json.dumps({"fixture": SENTINEL}), encoding="utf-8")
    config.chmod(0o400)
    return workspace, config


def arguments(bundle):
    workspace, config = bundle
    return [
        "--workspace",
        str(workspace),
        "--astrbot-config",
        str(config),
        "--confirm-isolated-windows",
    ]


def markers(bundle):
    control = bundle[0] / "control"
    return (
        control / f"{once.RUN_NAME}.started.json",
        control / f"{once.RUN_NAME}.finished.json",
    )


def update_profile(bundle, **changes):
    path = bundle[0] / once.PROFILE_NAME
    document = json.loads(path.read_text(encoding="utf-8"))
    document.update(changes)
    path.write_text(json.dumps(document), encoding="utf-8")


def assert_refused(bundle, capsys, reason=None, argv=None):
    assert once.main(arguments(bundle) if argv is None else argv) == 2
    captured = capsys.readouterr()
    assert captured.err == ""
    result = json.loads(captured.out)
    assert result["status"] == "REFUSED"
    if reason:
        assert result["reason"] == reason
    assert SENTINEL not in captured.out
    assert not markers(bundle)[0].exists()


def test_real_grant_matches_fixed_minimum_and_examples_remain_denied():
    grant = load_profile(ROOT / "experiments/memory_m6/handoff" / once.PROFILE_NAME)
    assert grant.campaign == "M6"
    assert grant.plan_name == "minimum"
    assert grant.provider_id == "nianqing-deepseek-flash"
    assert grant.model == "deepseek-flash"
    assert grant.max_calls == 37
    assert grant.max_output_tokens == 400
    assert grant.allow_calls is grant.allow_cloud is True
    assert grant.approval_reference == "USER-M6-MINIMUM-DSH-20261203"
    assert grant.corpus_sha256 == once.CAMPAIGN_SHA256 == campaign_sha256("minimum")
    grant.require_authorized(once.CAMPAIGN_SHA256, cases=37)
    for name in ("minimum", "recommended"):
        example = load_profile(ROOT / f"experiments/memory_m6/profile.{name}.example.json")
        assert example.allow_calls is example.allow_cloud is False
        assert example.approval_reference == example.corpus_sha256 == ""


@pytest.mark.parametrize(
    "removed", [None, "--workspace", "--astrbot-config", "--confirm-isolated-windows"]
)
def test_default_or_missing_required_argument_refuses_without_claim(bundle, capsys, removed):
    argv = arguments(bundle) if removed else []
    if removed:
        index = argv.index(removed)
        del argv[index : index + (1 if removed == "--confirm-isolated-windows" else 2)]
    assert_refused(bundle, capsys, "INVALID_ARGUMENTS", argv=argv)


def test_invalid_arguments_do_not_echo_supplied_values(bundle, capsys):
    assert_refused(bundle, capsys, "INVALID_ARGUMENTS", argv=[SENTINEL])


def test_confirmation_flag_must_be_explicit(bundle, capsys):
    argv = arguments(bundle)
    argv[-1] = "--confirm-isolated"
    assert_refused(bundle, capsys, "INVALID_ARGUMENTS", argv=argv)


@pytest.mark.parametrize(
    ("platform", "python", "astrbot", "reason"),
    [
        ("posix", (3, 12), "4.29.4", "ISOLATED_WINDOWS_PYTHON312_REQUIRED"),
        ("nt", (3, 13), "4.29.4", "ISOLATED_WINDOWS_PYTHON312_REQUIRED"),
        ("nt", (3, 12), "4.29.3", "PINNED_ASTRBOT_REQUIRED"),
    ],
)
def test_runtime_guard_rejects_unqualified_host(monkeypatch, platform, python, astrbot, reason):
    monkeypatch.setattr(once, "os", SimpleNamespace(name=platform))
    monkeypatch.setattr(once, "sys", SimpleNamespace(version_info=python))
    monkeypatch.setattr(once.importlib.metadata, "version", lambda name: astrbot)
    with pytest.raises(once._Refused, match=f"^{reason}$"):
        once._guard_runtime()


def test_runtime_guard_accepts_only_pinned_windows_metadata(monkeypatch):
    monkeypatch.setattr(once, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(once, "sys", SimpleNamespace(version_info=(3, 12)))
    monkeypatch.setattr(once.importlib.metadata, "version", lambda name: "4.29.4")
    once._guard_runtime()


@pytest.mark.parametrize(
    "changes",
    [
        {"plan_name": "recommended"},
        {"plan_name": "recommended", "max_calls": 37, "max_output_tokens": 401},
        {"campaign": "M5"},
        {"provider_id": "other-provider"},
        {"model": "other-model"},
        {"max_calls": 36},
        {"max_calls": 38},
        {"max_output_tokens": 399},
        {"max_output_tokens": 401},
        {"allow_calls": False},
        {"allow_cloud": False},
        {"approval_reference": "another-approval"},
        {"corpus_sha256": "0" * 64},
        {"schema": "unsupported"},
    ],
)
def test_wrong_grant_never_claims_or_dispatches(bundle, capsys, changes):
    update_profile(bundle, **changes)
    assert_refused(bundle, capsys, "EXACT_MINIMUM_GRANT_REQUIRED")


@pytest.mark.parametrize("content", [None, "{}", "not JSON", SENTINEL])
def test_missing_or_unreadable_fixed_profile_refuses(bundle, capsys, content):
    path = bundle[0] / once.PROFILE_NAME
    if content is None:
        path.unlink()
    else:
        path.write_text(content, encoding="utf-8")
    assert_refused(bundle, capsys, "EXACT_MINIMUM_GRANT_REQUIRED")


def test_source_workspace_refuses(bundle, capsys):
    assert_refused(
        bundle, capsys, "WORKSPACE_OUTSIDE_SOURCE_REQUIRED", argv=arguments((ROOT, bundle[1]))
    )


@pytest.mark.parametrize("location", ["workspace", "source", "missing"])
def test_config_must_be_an_existing_external_file(bundle, capsys, location):
    config = {
        "workspace": bundle[0] / once.PROFILE_NAME,
        "source": ROOT / "experiments/memory_m6/profile.minimum.example.json",
        "missing": bundle[1].parent / "missing.json",
    }[location]
    assert_refused(
        bundle, capsys, "EXTERNAL_CONFIGURATION_REQUIRED", argv=arguments((bundle[0], config))
    )


def test_existing_fixed_output_refuses(bundle, capsys):
    output = bundle[0] / "results" / once.RUN_NAME
    output.mkdir(parents=True)
    assert_refused(bundle, capsys, "FRESH_FIXED_OUTPUT_REQUIRED")


@pytest.mark.parametrize(
    "location", ["workspace", "profile", "control", "results", "config_parent"]
)
def test_symlinks_and_ancestors_are_rejected(bundle, capsys, tmp_path, location):
    workspace, config = bundle
    if location == "workspace":
        link = tmp_path / "linked-parent"
        link.symlink_to(workspace.parent, target_is_directory=True)
        bundle = link / workspace.name, config
    elif location == "profile":
        profile = workspace / once.PROFILE_NAME
        target = tmp_path / "profile.json"
        profile.rename(target)
        profile.symlink_to(target)
    elif location in {"control", "results"}:
        target = tmp_path / "other-directory"
        target.mkdir()
        (workspace / location).symlink_to(target, target_is_directory=True)
    else:
        link = tmp_path / "linked-config-parent"
        link.symlink_to(config.parent, target_is_directory=True)
        bundle = workspace, link / config.name
    assert_refused(bundle, capsys, "LINKED_PATH_REFUSED")


def test_claim_is_flushed_fsynced_before_dispatch_and_keeps_config_read_only(
    bundle, monkeypatch, capsys
):
    started, finished = markers(bundle)
    config_before = bundle[1].read_bytes(), bundle[1].stat().st_mtime_ns, bundle[1].stat().st_mode
    synced, dispatches = [], []
    original_fsync = once.os.fsync

    def fsync(descriptor):
        assert os.fstat(descriptor).st_size > 0
        synced.append(descriptor)
        original_fsync(descriptor)

    def dispatch(argv):
        assert len(synced) == 1
        assert not finished.exists()
        assert json.loads(started.read_text(encoding="utf-8"))["max_calls"] == 37
        dispatches.append(argv)
        return 0

    monkeypatch.setattr(once.os, "fsync", fsync)
    monkeypatch.setattr(once, "_dispatch", dispatch)
    assert once.main(arguments(bundle)) == 0
    assert len(synced) == 2
    assert dispatches == [
        [
            "run",
            "--profile",
            str(bundle[0] / once.PROFILE_NAME),
            "--astrbot-config",
            str(bundle[1]),
            "--output",
            str(bundle[0] / "results" / once.RUN_NAME),
        ]
    ]
    started_record = json.loads(started.read_text(encoding="utf-8"))
    assert started_record["corpus_sha256"] == once.CAMPAIGN_SHA256
    assert started_record["approval_reference"] == once.APPROVAL_REFERENCE
    assert started_record["max_output_tokens_per_request"] == 400
    assert started_record["maximum_output_tokens"] == 14800
    assert started_record["automatic_retry"] is False
    assert str(bundle[1]) not in started.read_text(encoding="utf-8")
    assert SENTINEL not in started.read_text(encoding="utf-8") + finished.read_text(
        encoding="utf-8"
    )
    assert config_before == (
        bundle[1].read_bytes(),
        bundle[1].stat().st_mtime_ns,
        bundle[1].stat().st_mode,
    )
    assert not list(bundle[0].rglob("secure-existing-astrbot.json"))
    assert json.loads(finished.read_text(encoding="utf-8")) == {
        "format": "nianqing-m6-dsh-once-finished/1",
        "status": "EXITED_UNREVIEWED",
        "exit_code": 0,
        "dispatch_exit_code": 0,
        "automatic_retry": False,
        "model_quality": "NOT_REVIEWED",
    }
    assert json.loads(capsys.readouterr().out)["status"] == "EXITED_UNREVIEWED"
    assert once.main(arguments(bundle)) == 2
    assert len(dispatches) == 1
    assert json.loads(capsys.readouterr().out)["reason"] == "ALREADY_STARTED_NO_RETRY"


@pytest.mark.parametrize("failure", ["return", "exception", "keyboard", "cancelled", "system_exit"])
def test_dispatch_failure_is_sanitized_and_never_retried(bundle, monkeypatch, capsys, failure):
    dispatches = []

    def dispatch(argv):
        dispatches.append(argv)
        print(SENTINEL)
        print(SENTINEL, file=sys.stderr)
        if failure == "return":
            return 2
        error = {
            "exception": RuntimeError(SENTINEL),
            "keyboard": KeyboardInterrupt(SENTINEL),
            "cancelled": asyncio.CancelledError(SENTINEL),
            "system_exit": SystemExit(SENTINEL),
        }[failure]
        raise error

    monkeypatch.setattr(once, "_dispatch", dispatch)
    assert once.main(arguments(bundle)) == 2
    output = capsys.readouterr()
    assert SENTINEL not in output.out + output.err
    assert output.err == ""
    started, finished = markers(bundle)
    before = started.read_bytes()
    record = json.loads(finished.read_text(encoding="utf-8"))
    assert record["exit_code"] == 2
    assert record["status"] in {"FAILED_NO_RETRY", "INTERRUPTED_NO_RETRY"}
    assert once.main(arguments(bundle)) == 2
    assert len(dispatches) == 1
    assert started.read_bytes() == before


@pytest.mark.parametrize("kind", ["empty", "malformed", "unsupported"])
def test_preexisting_marker_is_permanent_without_parsing(bundle, capsys, kind):
    started, _ = markers(bundle)
    started.parent.mkdir()
    content = {"empty": "", "malformed": SENTINEL, "unsupported": '{"format":"future/999"}'}[kind]
    started.write_text(content, encoding="utf-8")
    assert once.main(arguments(bundle)) == 2
    assert json.loads(capsys.readouterr().out)["reason"] == "ALREADY_STARTED_NO_RETRY"
    assert started.read_text(encoding="utf-8") == content


def test_finished_record_alone_also_prevents_another_dispatch(bundle, capsys):
    started, finished = markers(bundle)
    finished.parent.mkdir()
    finished.write_text('{"format":"future/999"}', encoding="utf-8")
    assert_refused(bundle, capsys, "ALREADY_STARTED_NO_RETRY")
    assert not started.exists()
    assert finished.read_text(encoding="utf-8") == '{"format":"future/999"}'


def test_started_fsync_failure_retains_claim_and_never_dispatches(bundle, monkeypatch, capsys):
    def broken_fsync(descriptor):
        raise OSError(SENTINEL)

    monkeypatch.setattr(once.os, "fsync", broken_fsync)
    assert once.main(arguments(bundle)) == 2
    started, finished = markers(bundle)
    assert started.exists()
    assert not finished.exists()
    assert json.loads(capsys.readouterr().out)["reason"] == "CLAIM_NOT_DURABLE_NO_RETRY"
    assert once.main(arguments(bundle)) == 2
    assert json.loads(capsys.readouterr().out)["reason"] == "ALREADY_STARTED_NO_RETRY"


def test_claim_creation_failure_never_dispatches(bundle, monkeypatch, capsys):
    original_open = Path.open

    def failing_open(path, mode="r", *args, **kwargs):
        if mode == "x":
            raise PermissionError(SENTINEL)
        return original_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", failing_open)
    assert_refused(bundle, capsys, "CLAIM_NOT_DURABLE_NO_RETRY")


def test_finished_fsync_failure_keeps_claim_and_prevents_rerun(bundle, monkeypatch, capsys):
    original_fsync, synced, dispatches = once.os.fsync, [], []

    def fsync(descriptor):
        synced.append(descriptor)
        if len(synced) == 2:
            raise OSError(SENTINEL)
        original_fsync(descriptor)

    monkeypatch.setattr(once.os, "fsync", fsync)
    monkeypatch.setattr(once, "_dispatch", lambda argv: dispatches.append(argv) or 0)
    assert once.main(arguments(bundle)) == 2
    assert json.loads(capsys.readouterr().out)["reason"] == "FINISH_RECORD_FAILED_NO_RETRY"
    assert all(path.exists() for path in markers(bundle))
    assert once.main(arguments(bundle)) == 2
    assert len(dispatches) == 1


CHILD = r"""
import os
import socket
import sys
import time
from pathlib import Path
from experiments.memory_m6 import dsh_once as once

def forbidden(*args, **kwargs):
    raise AssertionError("No network allowed")

socket.socket = socket.create_connection = forbidden
once._guard_runtime = lambda: None
workspace, config, mode = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]

def dispatch(argv):
    with (workspace / "fake-dispatch-attempts").open("a", encoding="utf-8") as stream:
        stream.write("fake-only\n")
    if mode == "crash":
        os._exit(17)
    if mode == "hold":
        deadline = time.monotonic() + 15
        while not (workspace / "release-fake-dispatch").exists():
            if time.monotonic() >= deadline:
                raise RuntimeError("Test barrier timed out")
            time.sleep(0.02)
    return 0

once._dispatch = dispatch
raise SystemExit(once.main([
    "--workspace", str(workspace), "--astrbot-config", str(config),
    "--confirm-isolated-windows",
]))
"""


def child_args(bundle, mode):
    return [sys.executable, "-c", CHILD, str(bundle[0]), str(bundle[1]), mode]


def child_environment():
    return {
        **os.environ,
        "PYTHONPATH": str(ROOT),
        "PYTHONIOENCODING": "utf-8",
    }


def test_abrupt_process_crash_keeps_marker_and_second_process_refuses(bundle):
    first = subprocess.run(
        child_args(bundle, "crash"),
        env=child_environment(),
        cwd=bundle[0],
        text=True,
        capture_output=True,
        check=False,
        timeout=20,
    )
    assert first.returncode == 17
    started, finished = markers(bundle)
    before = started.read_bytes()
    assert not finished.exists()
    second = subprocess.run(
        child_args(bundle, "normal"),
        env=child_environment(),
        cwd=bundle[0],
        text=True,
        capture_output=True,
        check=False,
        timeout=20,
    )
    assert second.returncode == 2
    assert json.loads(second.stdout)["reason"] == "ALREADY_STARTED_NO_RETRY"
    assert second.stderr == ""
    assert started.read_bytes() == before
    assert (bundle[0] / "fake-dispatch-attempts").read_text(encoding="utf-8") == "fake-only\n"


def test_concurrent_second_process_is_denied_while_first_dispatch_is_active(bundle):
    first = subprocess.Popen(
        child_args(bundle, "hold"),
        env=child_environment(),
        cwd=bundle[0],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        deadline = time.monotonic() + 10
        while not (bundle[0] / "fake-dispatch-attempts").exists():
            assert first.poll() is None
            assert time.monotonic() < deadline
            time.sleep(0.02)
        second = subprocess.run(
            child_args(bundle, "normal"),
            env=child_environment(),
            cwd=bundle[0],
            text=True,
            capture_output=True,
            check=False,
            timeout=20,
        )
        assert second.returncode == 2
        assert json.loads(second.stdout)["reason"] == "ALREADY_STARTED_NO_RETRY"
        assert second.stderr == ""
        (bundle[0] / "release-fake-dispatch").touch()
        stdout, stderr = first.communicate(timeout=20)
        assert first.returncode == 0
        assert json.loads(stdout)["status"] == "EXITED_UNREVIEWED"
        assert stderr == ""
        assert (bundle[0] / "fake-dispatch-attempts").read_text(encoding="utf-8") == "fake-only\n"
    finally:
        if first.poll() is None:
            first.kill()
            first.communicate(timeout=5)
