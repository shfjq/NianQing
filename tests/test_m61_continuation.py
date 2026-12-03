"""M6.1 CLI/source-copy contracts with synthetic files and mocked children.

These tests never execute an SDK child or claim the old DSH failure was fixed.
The pinned legacy map's canonical digest was checked against the original 227cb9
public package. CI need not have that old commit in its shallow checkout.
"""

import hashlib
import json
import subprocess
import sys
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

import pytest

from experiments.memory_m6 import continuation as cli

SECRET = "SYNTHETIC_PRIVATE_M61_SHOULD_NEVER_APPEAR"
MAP_SHA256 = "854577c404cfda62651dc4094e9184519fd8ce76feaf8cf5d192d18804975b45"


def sha(value):
    return hashlib.sha256(value).hexdigest()


def successful_probe():
    return {
        "status": "NO_REPRODUCTION",
        "exception_type": None,
        "failure_stage": None,
        "primary_failure": None,
        "dispatch_started": False,
        "provider_request_count": 0,
    }


def test_plan_preserves_exact_remaining_authority_without_enabling_calls(monkeypatch, capsys):
    def no_files(*args, **kwargs):
        pytest.fail("Planning must not read a Provider configuration or runtime files")

    monkeypatch.setattr(Path, "read_text", no_files)
    assert cli.main(["plan"]) == 0
    value = json.loads(capsys.readouterr().out)
    assert value == cli.contract()
    assert value["original_maximum_requests"] == 37
    assert value["reported_parent_requests"] == 9
    assert value["reported_parent_reply_requests"] == 5
    assert value["reported_parent_extraction_requests"] == 4
    assert value["remaining_maximum_requests"] == 37 - 9 == 28
    assert value["remaining_reply_requests"] == 15
    assert value["remaining_extraction_requests"] == 13
    assert value["max_output_tokens_per_request"] == 400
    assert value["maximum_remaining_output_tokens"] == 28 * 400 == 11200
    assert value["provider_id"] == "nianqing-deepseek-flash"
    assert value["model"] == "deepseek-flash"
    assert value["automatic_retry"] is False
    assert value["connectivity_probe_requests"] == 0
    assert value["first_five_replayed_to_model"] is False
    assert value["paid_calls_enabled"] is False
    assert value["production_changes"] is False
    assert value["qualification"] == "ORIGINAL_EXCEPTION_AND_FIX_NOT_YET_VERIFIED"
    assert capsys.readouterr().err == ""


def test_run_is_refused_before_any_provider_config_or_backend_access(monkeypatch, capsys):
    attempts = []

    def forbidden(*args, **kwargs):
        attempts.append(True)
        raise AssertionError(SECRET)

    monkeypatch.setattr(Path, "read_text", forbidden)
    monkeypatch.setattr(Path, "open", forbidden)
    monkeypatch.setattr(cli, "diagnose", forbidden)
    monkeypatch.setattr(cli, "_load_tool", forbidden)
    monkeypatch.setitem(
        sys.modules,
        "experiments.daily_provider_eval.backend",
        SimpleNamespace(NativeBackend=forbidden),
    )
    assert cli.main(["run"]) == 2
    output = capsys.readouterr()
    assert json.loads(output.out) == {
        "status": "REFUSED",
        "reason": "M61_ORIGINAL_EXCEPTION_AND_FIX_NOT_QUALIFIED",
        "real_model_calls": 0,
        "paid_continuation_enabled": False,
    }
    assert output.err == "" and SECRET not in output.out
    assert attempts == []


@pytest.mark.parametrize(
    "arguments",
    [
        [SECRET],
        ["run", "--api-key", SECRET],
        ["run", "--force=" + SECRET],
        ["diagnose", "--legacy-source", SECRET],
        ["diagnose", "--legacy-source", SECRET, "--output", SECRET, "--token=" + SECRET],
        ["plan", "--model=" + SECRET],
    ],
)
def test_parser_does_not_echo_sensitive_bad_arguments(arguments, capsys):
    assert cli.main(arguments) == 2
    output = capsys.readouterr()
    assert json.loads(output.out) == {
        "status": "REFUSED",
        "reason": "M61_INVALID_ARGUMENTS",
        "real_model_calls": 0,
        "paid_continuation_enabled": False,
    }
    assert output.err == "" and SECRET not in output.out


def test_top_level_unknown_failure_hides_type_message_and_trace(monkeypatch, capsys):
    dangerous = type(SECRET, (Exception,), {})

    def fail(*args):
        raise dangerous(SECRET)

    monkeypatch.setattr(cli, "diagnose", fail)
    assert cli.main(["diagnose", "--legacy-source", "source", "--output", "new"]) == 2
    output = capsys.readouterr()
    assert json.loads(output.out)["reason"] == "M61_DIAGNOSTIC_EVIDENCE_UNAVAILABLE"
    assert SECRET not in output.out + output.err and "Traceback" not in output.err


def test_child_entry_does_not_disclose_untrusted_setup_error(monkeypatch, capsys):
    dangerous = type(SECRET, (Exception,), {})

    def fail(*args):
        raise dangerous(SECRET)

    monkeypatch.setattr(cli, "_child", fail)
    with pytest.raises(SystemExit) as error:
        cli._child_entry(["parent", "output", "synthetic-attempt"])
    assert error.value.code == 2
    output = capsys.readouterr()
    assert json.loads(output.out) == {"status": "CHILD_REFUSED"}
    assert SECRET not in output.out + output.err
    assert output.err == ""


@pytest.fixture
def filesystem(tmp_path, monkeypatch):
    repository = tmp_path / "repository"
    repository.mkdir()
    parent_bundle = tmp_path / "parent-bundle"
    parent = parent_bundle / "results" / "original-campaign"
    parent.mkdir(parents=True)
    monkeypatch.setattr(cli, "REPOSITORY", repository)
    return SimpleNamespace(
        root=tmp_path, repository=repository, bundle=parent_bundle, parent=parent
    )


@pytest.mark.parametrize(
    "location", ["parent", "parent-bundle", "repository", "ancestor", "existing"]
)
def test_output_refuses_existing_or_parent_repository_paths_without_changes(filesystem, location):
    fs = filesystem
    existing = fs.root / "existing"
    existing.mkdir()
    marker = existing / "do-not-overwrite.txt"
    marker.write_bytes(b"original")
    target = {
        "parent": fs.parent / "new",
        "parent-bundle": fs.bundle / "new",
        "repository": fs.repository / "new",
        "ancestor": fs.root,
        "existing": existing,
    }[location]
    with pytest.raises(cli.Refused, match="^M61_FRESH_EXTERNAL_OUTPUT_REQUIRED$"):
        cli._fresh_output(target, fs.parent)
    assert marker.read_bytes() == b"original"
    if location not in {"ancestor", "existing"}:
        assert not target.exists()


def test_fresh_output_obeys_link_guard_refusal_without_creating(filesystem, monkeypatch):
    fs = filesystem
    target = fs.root / "blocked-link-route"

    def blocked(path):
        assert path == target
        raise cli.Refused("SYNTHETIC_LINK_GUARD_REFUSAL")

    # Unit boundary test. Native symlink/junction handling is covered separately;
    # this does not claim Windows symlink creation privileges are available.
    monkeypatch.setattr(cli, "_unlinked", blocked)
    with pytest.raises(cli.Refused, match="^SYNTHETIC_LINK_GUARD_REFUSAL$"):
        cli._fresh_output(target, fs.parent)
    assert not target.exists()


def test_valid_fresh_output_stays_external_and_never_overwrites(filesystem):
    fs = filesystem
    target = fs.root / "new-diagnostic-only"
    assert cli._fresh_output(target, fs.parent) == target.resolve()
    marker = target / "preserve.json"
    marker.write_bytes(b"private synthetic diagnostic")
    with pytest.raises(cli.Refused):
        cli._fresh_output(target, fs.parent)
    assert marker.read_bytes() == b"private synthetic diagnostic"


def test_pinned_legacy_map_matches_immutable_original_package_identity():
    document = json.loads((cli.TOOLS / "legacy-source-map.json").read_text(encoding="utf-8"))
    files = cli._legacy_map()
    assert document["format"] == "nianqing-m61-legacy-source-map/1"
    assert document["source_commit"] == "64e8cf41a62b9e7d15931202a3f9f8830fe9365d"
    assert document["delivery_commit"] == "227cb949574ab5aa7a3f93f4b5d6ef96b0a05cdc"
    assert document["package_sha256"] == (
        "4f968378f678792959125042ed55074a84f6f72ff6e38f8d0d23f723715fa424"
    )
    assert len(files) == 124
    assert sha(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()) == MAP_SHA256
    assert {
        "main.py",
        "nianqing/service.py",
        "nianqing/memory.py",
        "experiments/memory_m6/harness.py",
        "experiments/memory_m6/handoff/authorization.json",
    } <= files.keys()
    for name, digest in files.items():
        path = PurePosixPath(name)
        assert not path.is_absolute() and ".." not in path.parts and "\\" not in name
        assert len(digest) == 64 and set(digest) <= set("0123456789abcdef")
        assert "__pycache__" not in path.parts
        assert not name.endswith((".pyc", ".db", ".sqlite3", ".privacy.json"))


@pytest.fixture
def synthetic_legacy_subset(tmp_path, monkeypatch):
    """A tiny mocked source map, not qualification of the actual 124-file tree."""
    source = tmp_path / "synthetic-legacy-source"
    source.mkdir()
    blobs = {
        "main.py": b"# synthetic main only\n",
        "nianqing/safe.py": b"# synthetic safe module\n",
    }
    for name, blob in blobs.items():
        path = source / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(blob)
    expected = {name: sha(blob) for name, blob in blobs.items()}
    monkeypatch.setattr(cli, "_legacy_map", lambda: expected)
    return source, blobs


def test_legacy_copy_preserves_verified_bytes_and_omits_unlisted_files(
    tmp_path, synthetic_legacy_subset
):
    source, blobs = synthetic_legacy_subset
    for name in ("private.json", "state.sqlite3", "__pycache__/evil.pyc", "unlisted.py"):
        path = source / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"not part of the synthetic trusted subset")
    destination = tmp_path / "copied-legacy"
    report = cli._copy_source(source, destination, legacy=True)
    assert report["legacy"] is True and report["files"] == len(blobs)
    assert report["compiled_cache_copied"] is False
    assert report["copied_only_verified_files"] is True
    assert {
        p.relative_to(destination).as_posix() for p in destination.rglob("*") if p.is_file()
    } == set(blobs)
    for name, blob in blobs.items():
        assert (source / name).read_bytes() == (destination / name).read_bytes() == blob


@pytest.mark.parametrize("changed", ["main.py", "nianqing/safe.py"])
def test_changed_legacy_byte_is_refused_and_existing_destination_is_preserved(
    tmp_path, synthetic_legacy_subset, changed
):
    source, blobs = synthetic_legacy_subset
    (source / changed).write_bytes(blobs[changed] + b"# altered\n")
    destination = tmp_path / "diagnostic-evidence"
    with pytest.raises(cli.Refused, match="^M61_LEGACY_SOURCE_CHANGED$"):
        cli._copy_source(source, destination, legacy=True)
    # Partial fresh diagnostic directories are retained; they are not qualified
    # and are never deleted/overwritten to erase the failed check.
    before = {
        p.relative_to(destination): p.read_bytes() for p in destination.rglob("*") if p.is_file()
    }
    with pytest.raises(FileExistsError):
        cli._copy_source(source, destination, legacy=True)
    assert before == {
        p.relative_to(destination): p.read_bytes() for p in destination.rglob("*") if p.is_file()
    }
    assert (source / changed).read_bytes() == blobs[changed] + b"# altered\n"


@pytest.mark.parametrize("name", ["../outside.py", "/absolute.py", "unsafe\\module.py"])
def test_legacy_map_path_escape_is_refused_without_outside_write(tmp_path, monkeypatch, name):
    source = tmp_path / "source"
    source.mkdir()
    monkeypatch.setattr(cli, "_legacy_map", lambda: {name: sha(b"synthetic")})
    with pytest.raises(cli.Refused, match="^M61_SOURCE_MAP_INVALID$"):
        cli._copy_source(source, tmp_path / "destination", legacy=True)
    assert not (tmp_path / "outside.py").exists()


def test_candidate_copy_has_exact_allowlist_without_cache_database_or_unlisted_json(tmp_path):
    source = tmp_path / "candidate"
    source.mkdir()
    included = {
        "main.py": b"# synthetic main\n",
        "_conf_schema.json": b"{}\n",
        "metadata.yaml": b"version: synthetic\n",
        "nianqing/safe.py": b"# synthetic module\n",
        "experiments/memory_m6/continuation.py": b"# synthetic tool\n",
        "experiments/memory_m6/legacy-source-map.json": b'{"synthetic":true}\n',
    }
    excluded = {
        "nianqing/__pycache__/wrong.py": b"# never execute cache tree\n",
        "nianqing/__pycache__/safe.pyc": b"compiled",
        "nianqing/state.sqlite3": b"database",
        "nianqing/private.json": b'{"private":true}',
        "experiments/memory_m6/unlisted.json": b"{}",
        "other/evil.py": b"# not a selected source root\n",
    }
    for name, blob in (included | excluded).items():
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)
    destination = tmp_path / "copied-candidate"
    result = cli._copy_source(source, destination, legacy=False)
    actual = {
        p.relative_to(destination).as_posix(): p.read_bytes()
        for p in destination.rglob("*")
        if p.is_file()
    }
    assert actual == included
    assert result["legacy"] is False and result["files"] == len(included)
    assert result["compiled_cache_copied"] is False
    assert result["copied_only_verified_files"] is True
    assert all((source / name).read_bytes() == blob for name, blob in (included | excluded).items())


def mock_child(monkeypatch, response):
    calls = []

    def run(*args, **kwargs):
        calls.append((args, kwargs))
        if isinstance(response, BaseException):
            raise response
        return response

    monkeypatch.setattr(cli.subprocess, "run", run)
    return calls


def test_child_metadata_is_validated_without_credentials_or_raw_streams(tmp_path, monkeypatch):
    value = successful_probe()
    calls = mock_child(
        monkeypatch, SimpleNamespace(returncode=0, stdout=json.dumps(value), stderr=SECRET)
    )
    monkeypatch.setenv("DEEPSEEK_API_KEY", SECRET)
    monkeypatch.setenv("ASTRBOT_ROOT", SECRET)
    monkeypatch.setenv("HTTPS_PROXY", SECRET)
    output = tmp_path / "never-created-by-mocked-child"
    assert cli._run_child(tmp_path, tmp_path / "parent", output, "synthetic-attempt") == value
    assert len(calls) == 1 and not output.exists()
    arguments, options = calls[0]
    assert arguments[0][0] == sys.executable and arguments[0][1] == "-I"
    assert options["capture_output"] is True and options["check"] is False
    assert options["timeout"] == 180
    environment = options["env"]
    assert environment["PYTHONDONTWRITEBYTECODE"] == "1"
    assert not {"DEEPSEEK_API_KEY", "ASTRBOT_ROOT", "HTTPS_PROXY"} & environment.keys()
    assert SECRET not in json.dumps(environment)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda v: [v],
        lambda v: "Exception: " + SECRET,
        lambda v: {**v, "status": SECRET},
        lambda v: {**v, "exception_message": SECRET},
        lambda v: {**v, "exception_type": SECRET},
        lambda v: {**v, "failure_stage": SECRET},
        lambda v: {**v, "primary_failure": SECRET},
        lambda v: {**v, "provider_request_count": True},
        lambda v: {**v, "provider_request_count": -1},
        lambda v: {**v, "dispatch_started": 0},
    ],
)
def test_child_rejects_noncontract_metadata_without_echo_or_raw_files(
    tmp_path, monkeypatch, capsys, mutate
):
    payload = mutate(successful_probe())
    calls = mock_child(
        monkeypatch, SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr=SECRET)
    )
    output = tmp_path / "not-written"
    with pytest.raises(cli.Refused, match="^M61_OFFLINE_CHILD_INVALID_RESULT$") as error:
        cli._run_child(tmp_path, tmp_path / "parent", output, "synthetic-attempt")
    assert SECRET not in str(error.value)
    assert not output.exists() and len(calls) == 1
    streams = capsys.readouterr()
    assert streams.out == streams.err == ""


@pytest.mark.parametrize("stdout", [SECRET, "{" + SECRET, "x" * 16385 + SECRET])
def test_non_json_or_oversized_child_output_is_not_persisted(tmp_path, monkeypatch, capsys, stdout):
    mock_child(monkeypatch, SimpleNamespace(returncode=0, stdout=stdout, stderr=SECRET))
    with pytest.raises(cli.Refused, match="^M61_OFFLINE_CHILD_INVALID_RESULT$"):
        cli._run_child(tmp_path, tmp_path / "parent", tmp_path / "output", "synthetic-attempt")
    assert not (tmp_path / "output").exists()
    streams = capsys.readouterr()
    assert streams.out == streams.err == ""


@pytest.mark.parametrize("failure", ["exit", "timeout"])
def test_child_failure_or_timeout_has_fixed_error_and_no_retry(
    tmp_path, monkeypatch, capsys, failure
):
    response = (
        subprocess.TimeoutExpired(SECRET, timeout=180, output=SECRET, stderr=SECRET)
        if failure == "timeout"
        else SimpleNamespace(returncode=2, stdout=SECRET, stderr=SECRET)
    )
    calls = mock_child(monkeypatch, response)
    expected = "M61_OFFLINE_CHILD_TIMEOUT" if failure == "timeout" else "M61_OFFLINE_CHILD_FAILED"
    with pytest.raises(cli.Refused, match="^" + expected + "$") as error:
        cli._run_child(tmp_path, tmp_path / "parent", tmp_path / "output", "synthetic-attempt")
    assert len(calls) == 1 and SECRET not in str(error.value)
    assert not (tmp_path / "output").exists()
    streams = capsys.readouterr()
    assert streams.out == streams.err == ""
