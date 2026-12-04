"""Immutable-source/public-payload tests, never actual DSH data or a model run."""

import ast
import hashlib
import json
import subprocess
import zipfile
from pathlib import Path

import pytest

from scripts import build_m62_handoff as builder

ROOT = Path(__file__).resolve().parents[1]


def git(repo, *arguments):
    return subprocess.check_output(["git", *arguments], cwd=repo)


def commit(repo):
    git(repo, "add", ".")
    git(
        repo,
        "-c",
        "user.name=Synthetic Builder Test",
        "-c",
        "user.email=synthetic@example.invalid",
        "commit",
        "-qm",
        "Synthetic package fixture only",
    )
    return git(repo, "rev-parse", "HEAD").decode().strip()


@pytest.fixture(scope="module")
def source_template(tmp_path_factory):
    repo = tmp_path_factory.mktemp("m62-builder-source")
    git(repo, "init", "-q")
    # Copy only code and immutable synthetic/source assets; no actual DSH parent.
    for name in builder.REQUIRED_SOURCE:
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / name).read_bytes())
    for name in (
        "experiments/memory_m6/dsh_once.py",
        "experiments/memory_m6/handoff/authorization.json",
        "docs/memory-v2/baselines/not-for-the-package.txt",
        "experiments/memory_m4b4/holdout/answer.json",
    ):
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("synthetic excluded fixture", encoding="utf-8")
    return repo, commit(repo)


@pytest.fixture
def source_repo(tmp_path, source_template):
    original, source = source_template
    target = tmp_path / "repo"
    subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(original), str(target)], check=True)
    return target, source


def stage_at(path, source):
    path.mkdir()
    for name in builder.DOCS:
        (path / name).write_text("明确合成构建夹具；源码 " + source + "\n", encoding="utf-8")
    (path / "Get-M6.ps1").write_text(
        "# Synthetic static downloader fixture, never executed\n$sourceCommit = '" + source + "'\n",
        encoding="utf-8",
    )
    return path


@pytest.mark.parametrize(
    "source", ["main", "HEAD", "a" * 39, "A" * 40, "0" * 40, "a" * 40 + ":path"]
)
def test_only_full_nonzero_lowercase_commit_ids_are_accepted(source, capsys):
    assert not builder.valid_source(source)
    assert builder.main(["--source", source]) == 2
    captured = capsys.readouterr()
    assert json.loads(captured.out)["reason"] == "M62_PACKAGE_FIXED_COMMIT_REQUIRED"
    assert captured.err == ""


def test_source_selection_includes_runtime_and_helpers_but_not_grants_or_oracles():
    for name in (
        "main.py",
        "nianqing/memory.py",
        "nianqing/vendor/COMPANION_LICENSE.txt",
        "experiments/memory_m6/transport_diagnosis.py",
        "experiments/memory_m6/native_route.py",
        "experiments/memory_m6/real_chain.py",
        "experiments/memory_m6/network_barrier.py",
        "tests/test_m62_real_chain.py",
        "tests/test_m61_parent_snapshot.py",
    ):
        assert builder.included(name)
    for name in (
        "experiments/memory_m6/dsh_once.py",
        "experiments/memory_m6/handoff/authorization.json",
        "experiments/memory_m4b4/holdout/answer.json",
        "docs/memory-v2/baselines/private.json",
        "tests/integration/test_m61_diagnostics_astrbot.py",
        "tests/test_m62_package_builder.py",
    ):
        assert not builder.included(name)


@pytest.mark.parametrize(
    "name,blob",
    [
        ("../escaped.py", b"synthetic"),
        ("/absolute.py", b"synthetic"),
        ("nianqing\\wrong.py", b"synthetic"),
        ("nianqing/./wrong.py", b"synthetic"),
        ("nianqing/C:stream.py", b"synthetic"),
        ("nianqing/invalid?.py", b"synthetic"),
        ("nianqing/<invalid>.py", b"synthetic"),
        ("nianqing/CON.py", b"synthetic"),
        ("nianqing/COM1.py", b"synthetic"),
        ("nianqing/trailing. /x.py", b"synthetic"),
        ("nianqing/__pycache__/x.py", b"synthetic"),
        ("nianqing/.env", b"synthetic"),
        ("nianqing/state.sqlite3", b"synthetic"),
        ("nianqing/renamed.py", b"SQLite format 3\x00synthetic"),
        ("nianqing/not-a-key.py", b"-----BEGIN PRIVATE KEY-----\nsynthetic"),
        ("source/holdout/answer.py", b"synthetic"),
        ("source/fixture_oracle.py", b"synthetic"),
        ("source/unknown.zip", b"synthetic"),
    ],
)
def test_payload_rejects_private_runtime_and_unsafe_platform_paths(name, blob):
    with pytest.raises(builder.BuildRefused):
        builder.audit_blob(name, blob)


@pytest.mark.parametrize("name", list(builder.ARCHIVES))
def test_exact_archives_verify_every_leaf_without_expanding_runtime_or_grants(name):
    specification = builder.ARCHIVES[name]
    result = builder.inspect_archive(
        name, (ROOT / name).read_bytes(), (ROOT / specification["map"]).read_bytes()
    )
    assert result["source_commit"] == specification["source"]
    assert result["file_count"] == specification["count"]
    assert result["every_file_hash_verified"] is True
    assert result["runtime_database_or_model_results_included"] is False


@pytest.mark.parametrize("kind", ["archive", "map"])
def test_source_archive_or_map_mutation_is_rejected_before_use(kind):
    name = "experiments/memory_m6/candidate-source2d.zip"
    record = builder.ARCHIVES[name]
    archive, index = (ROOT / name).read_bytes(), (ROOT / record["map"]).read_bytes()
    if kind == "archive":
        archive += b"synthetic unexpected appended bytes"
    else:
        index += b"\n"
    with pytest.raises(builder.BuildRefused, match="^M62_PACKAGE_ARCHIVE_BYTES_CHANGED$"):
        builder.inspect_archive(name, archive, index)


def test_plan_is_parsed_without_importing_or_executing_source(tmp_path):
    source = (ROOT / "experiments/memory_m6/transport_diagnosis.py").read_bytes()
    marker = tmp_path / "must-not-exist"
    source += (
        "\n__import__('pathlib').Path(" + repr(str(marker)) + ").write_text('should never run')\n"
    ).encode()
    plan = builder.contract_from_source(source)
    assert plan["maximum_real_requests"] == 0 and plan["paid_calls_enabled"] is False
    assert plan["remaining_maximum_requests"] == 28 and not marker.exists()


def test_executable_plan_expression_is_rejected_without_execution(tmp_path):
    source = (ROOT / "experiments/memory_m6/transport_diagnosis.py").read_text()
    source = source.replace(
        '"maximum_real_requests": 0', '"maximum_real_requests": __import__("sys").exit(99)'
    )
    with pytest.raises(builder.BuildRefused, match="^M62_PACKAGE_PLAN_NOT_LITERAL$"):
        builder.contract_from_source(source.encode())


def test_changed_budget_or_boolean_counter_cannot_create_a_paid_package():
    source = (ROOT / "experiments/memory_m6/transport_diagnosis.py").read_text()
    for replacement in ("37", "False"):
        changed = source.replace(
            '"maximum_real_requests": 0', '"maximum_real_requests": ' + replacement
        )
        with pytest.raises(builder.BuildRefused, match="^M62_PACKAGE_PLAN_BUDGET_REFUSED$"):
            builder.contract_from_source(changed.encode())


def changed_contract_field(name, replacement, *, remove=False):
    tree = ast.parse((ROOT / "experiments/memory_m6/transport_diagnosis.py").read_text())
    function = next(
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "contract"
    )
    values = function.body[0].value
    index = next(i for i, key in enumerate(values.keys) if key.value == name)
    if remove:
        del values.keys[index]
        del values.values[index]
    else:
        values.values[index] = ast.parse(repr(replacement), mode="eval").body
    return ast.unparse(tree).encode()


@pytest.mark.parametrize("remove", [False, True])
def test_original_runtime_cannot_be_replaced_by_current_environment_or_omitted(remove):
    different = {"system": "Linux", "python": "3.12.16", "astrbot": "4.29.4", "sqlite": "3.49.1"}
    source = changed_contract_field("original_runtime", different, remove=remove)
    with pytest.raises(builder.BuildRefused, match="^M62_PACKAGE_PLAN_BUDGET_REFUSED$"):
        builder.contract_from_source(source)


@pytest.mark.parametrize("remove", [False, True])
def test_historical_sdk_identity_cannot_be_backfilled_or_omitted(remove):
    source = changed_contract_field(
        "historical_openai_httpx_identity", "VERIFIED_FROM_TODAYS_INSTALLED_SDK", remove=remove
    )
    with pytest.raises(builder.BuildRefused, match="^M62_PACKAGE_PLAN_BUDGET_REFUSED$"):
        builder.contract_from_source(source)


def test_full_build_is_deterministic_exact_git_bytes_and_all_checksums(source_repo, tmp_path):
    repo, source = source_repo
    stage = stage_at(tmp_path / "stage", source)
    first = builder.build(source, stage, outer=True, repo=repo)
    packet = (stage / "package.zip").read_bytes()
    manifest = json.loads((stage / "manifest.json").read_text())
    assert len(manifest) == 18 and len(manifest["diagnostic"]) == 10
    assert manifest["sourceCommit"] == source and manifest["requestLimit"] == 0
    assert (
        manifest["budget"]["remaining"] == 28 and manifest["continuation"]["paidEnabled"] is False
    )
    with zipfile.ZipFile(stage / "package.zip") as archive:
        assert archive.testzip() is None
        root = builder.PACKAGE_ROOT + "/"
        index = json.loads(archive.read(root + "package-manifest.json"))
        assert index["dsh_results"] == "PENDING_M62_DSH_REAL_PARENT_DIAGNOSIS"
        assert index["original_exception_root_cause"] == "UNKNOWN"
        assert set(archive.namelist()) == {root + name for name in index["files"]} | {
            root + "package-manifest.json"
        }
        for name, digest in index["source_file_sha256"].items():
            data = archive.read(root + "source/" + name)
            assert data == git(repo, "show", source + ":" + name)
            assert hashlib.sha256(data).hexdigest() == digest
        assert not any("dsh_once.py" in name for name in index["files"])
        assert not any("/handoff/" in name or "/holdout/" in name for name in index["files"])
        assert len(index["source_archives"]) == 2
        for name in builder.DOCS:
            assert archive.read(root + name) == (stage / name).read_bytes()
    sums = (stage / "SHA256SUMS").read_text().splitlines()
    assert len(sums) == 9
    assert {row.split("  ", 1)[1] for row in sums} == set(builder.FILES) - {"SHA256SUMS"}
    for row in sums:
        digest, name = row.split("  ", 1)
        assert hashlib.sha256((stage / name).read_bytes()).hexdigest() == digest
    again = builder.build(source, stage, outer=True, repo=repo)
    assert (stage / "package.zip").read_bytes() == packet
    assert again == first


def test_later_worktree_changes_do_not_override_immutable_source(source_repo, tmp_path):
    repo, source = source_repo
    expected = git(repo, "show", source + ":main.py")
    (repo / "main.py").write_text("synthetic uncommitted replacement, never included")
    selected = builder.read_source(repo, source)
    assert selected["main.py"] == expected
    assert (repo / "main.py").read_text().startswith("synthetic uncommitted")


def test_committed_source_symlink_is_refused(source_repo):
    repo, _source = source_repo
    # Exercise the Git mode on Windows without requesting symlink privileges.
    response = subprocess.run(
        ["git", "hash-object", "-w", "--stdin"],
        cwd=repo,
        input=b"storage.py",
        capture_output=True,
        check=True,
    )
    object_id = response.stdout.decode().strip()
    git(repo, "update-index", "--add", "--cacheinfo", "120000," + object_id + ",nianqing/link.py")
    git(
        repo,
        "-c",
        "user.name=Synthetic Builder Test",
        "-c",
        "user.email=synthetic@example.invalid",
        "commit",
        "-qm",
        "Synthetic indexed symlink mode",
    )
    source = git(repo, "rev-parse", "HEAD").decode().strip()
    with pytest.raises(builder.BuildRefused, match="^M62_PACKAGE_SOURCE_MODE_REFUSED$"):
        builder.read_source(repo, source)


def test_runtime_database_header_cannot_hide_inside_selected_source(source_repo):
    repo, _source = source_repo
    (repo / "nianqing/disguised.py").write_bytes(b"SQLite format 3\x00this is only synthetic")
    source = commit(repo)
    with pytest.raises(builder.BuildRefused, match="^M62_PACKAGE_DATABASE_REFUSED$"):
        builder.read_source(repo, source)


def test_wrong_downloader_pin_refuses_before_overwriting_previous_stage_packet(
    source_repo, tmp_path
):
    repo, source = source_repo
    stage = stage_at(tmp_path / "stage", "0" * 40)
    (stage / "package.zip").write_bytes(b"preserved old synthetic packet")
    with pytest.raises(builder.BuildRefused, match="^M62_PACKAGE_DOWNLOADER_PIN_REFUSED$"):
        builder.build(source, stage, outer=True, repo=repo)
    assert (stage / "package.zip").read_bytes() == b"preserved old synthetic packet"
    assert not (stage / "manifest.json").exists()


def test_missing_commit_document_and_non_build_stage_are_conservatively_refused(
    source_repo, tmp_path
):
    repo, source = source_repo
    stage = stage_at(tmp_path / "stage", source)
    (stage / "README.md").write_text("TBD_FINAL_SOURCE_COMMIT")
    with pytest.raises(builder.BuildRefused, match="^M62_PACKAGE_DOCUMENT_COMMIT_PENDING$"):
        builder.build(source, stage, outer=True, repo=repo)
    assert not (stage / "package.zip").exists()
    (stage / "actual-user-state.sqlite3").write_bytes(
        b"synthetic refused file, not an actual database"
    )
    with pytest.raises(builder.BuildRefused, match="^M62_PACKAGE_STAGE_CONTENTS_REFUSED$"):
        builder.build(source, stage, repo=repo)


def test_repository_checkout_is_not_a_permitted_build_destination(source_repo):
    repo, source = source_repo
    stage = stage_at(repo / "stage", source)
    with pytest.raises(builder.BuildRefused, match="^M62_PACKAGE_STAGE_REFUSED$"):
        builder.build(source, stage, repo=repo)


def test_replacement_refs_cannot_substitute_a_pinned_commit(source_repo):
    repo, original = source_repo
    expected = git(repo, "show", original + ":main.py")
    replacement_text = b"# A synthetic replacement ref, never the pinned source\n"
    (repo / "main.py").write_bytes(replacement_text)
    replacement = commit(repo)
    git(repo, "replace", original, replacement)
    assert git(repo, "show", original + ":main.py") == replacement_text
    assert builder.read_source(repo, original)["main.py"] == expected


def test_git_reader_disables_lazy_network_and_credential_environment(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setenv("DEEPSEEK_API_KEY", "SYNTHETIC_PRIVATE_DO_NOT_PASS")
    monkeypatch.setenv("GIT_SSH_COMMAND", "SYNTHETIC_PRIVATE_DO_NOT_PASS")

    def capture(arguments, **options):
        calls.append((arguments, options))
        return b"synthetic object bytes"

    monkeypatch.setattr(builder.subprocess, "check_output", capture)
    assert builder._git(tmp_path, "cat-file", "-t", "a" * 40) == b"synthetic object bytes"
    arguments, options = calls[0]
    assert arguments[:2] == ["git", "--no-replace-objects"]
    env = options["env"]
    assert env["GIT_NO_LAZY_FETCH"] == "1" and env["GIT_ALLOW_PROTOCOL"] == ""
    assert env["GIT_TERMINAL_PROMPT"] == "0"
    assert "DEEPSEEK_API_KEY" not in env and "GIT_SSH_COMMAND" not in env
    assert "SYNTHETIC_PRIVATE_DO_NOT_PASS" not in json.dumps(env)


def test_git_reader_never_reads_or_enumerates_unselected_environment_values(monkeypatch, tmp_path):
    accessed = []

    class ValueReadGuard(dict):
        def __getitem__(self, name):
            accessed.append(name)
            if name == "DEEPSEEK_API_KEY":
                raise AssertionError("An unselected credential value must never be read")
            return super().__getitem__(name)

        def __iter__(self):
            raise AssertionError("Whole environment iteration is forbidden")

        def items(self):
            raise AssertionError("Whole environment items would read unselected values")

        def values(self):
            raise AssertionError("Whole environment values would read unselected values")

    environment = ValueReadGuard(PATH="synthetic-path", DEEPSEEK_API_KEY=object())
    calls = []

    def capture(arguments, **options):
        calls.append((arguments, options))
        return b"synthetic local object"

    monkeypatch.setattr(builder.os, "environ", environment)
    monkeypatch.setattr(builder.subprocess, "check_output", capture)
    assert builder._git(tmp_path, "cat-file", "-t", "a" * 40) == b"synthetic local object"
    assert accessed == ["PATH"]
    assert calls[0][1]["env"]["PATH"] == "synthetic-path"
    assert "DEEPSEEK_API_KEY" not in calls[0][1]["env"]


def test_incomplete_build_file_is_preserved_and_stage_is_not_silently_reset(source_repo, tmp_path):
    repo, source = source_repo
    stage = stage_at(tmp_path / "stage", source)
    residue = stage / "package.zip.tmp"
    residue.write_bytes(b"synthetic interrupted build bytes, keep them")
    with pytest.raises(builder.BuildRefused, match="^M62_PACKAGE_STAGE_CONTENTS_REFUSED$"):
        builder.build(source, stage, repo=repo)
    assert residue.read_bytes() == b"synthetic interrupted build bytes, keep them"
    assert not (stage / "package.zip").exists()


def test_known_powershell_review_scratch_is_ignored_not_published(source_repo, tmp_path):
    repo, source = source_repo
    stage = stage_at(tmp_path / "stage", source)
    (stage / "driver-preview.ps1").write_text("# synthetic review tooling, never a delivered file")
    builder.build(source, stage, repo=repo)
    with zipfile.ZipFile(stage / "package.zip") as archive:
        assert not any("driver-preview.ps1" in n for n in archive.namelist())


def test_argparse_and_ast_errors_do_not_echo_private_text(monkeypatch, capsys):
    private = "SYNTHETIC_PRIVATE_M62_BUILDER_ERROR"
    assert builder.main(["--api-key", private]) == 2
    captured = capsys.readouterr()
    assert captured.err == "" and private not in captured.out
    assert json.loads(captured.out)["reason"] == "M62_PACKAGE_INVALID_ARGUMENTS"

    def fail(*_args, **_kwargs):
        raise SyntaxError(private, ("synthetic-private-path", 1, 1, private))

    monkeypatch.setattr(builder, "build", fail)
    assert builder.main(["--source", "a" * 40]) == 2
    captured = capsys.readouterr()
    assert captured.err == "" and private not in captured.out
    assert json.loads(captured.out)["reason"] == "M62_PACKAGE_BUILD_UNVERIFIED"
