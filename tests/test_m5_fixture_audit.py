"""Known test inputs are complete copies, not invented historical reports."""

import copy
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from scripts.audit_memory_test_fixtures import INVENTORY, ROOT, audit, load_inventory, main


@pytest.fixture
def copied_inputs(tmp_path):
    inventory = load_inventory(ROOT / INVENTORY)
    for row in inventory["files"]:
        target = tmp_path / row["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / row["path"], target)
    return tmp_path, inventory


def test_existing_inputs_match_the_old_sealed_snapshot_without_relabelling():
    inventory = load_inventory(ROOT / INVENTORY)
    expected = {row["path"]: row["sha256"] for row in inventory["files"]}
    sealed = json.loads(
        (ROOT / "experiments/memory_m4b4/quality/package/sealed/legacy_snapshot.json").read_text()
    )
    assert all(expected[name] == checksum for name, checksum in sealed["files"].items())
    assert len(expected) == 11
    result = audit(ROOT, inventory)
    assert result["status"] == "COMPLETE"
    assert result["repairs_performed"] == 0
    assert result["real_windows_verified"] is False
    assert result["production_qualification"] is False


def test_complete_offline_copy_needs_no_git_repository_and_is_read_only(copied_inputs):
    root, inventory = copied_inputs
    before = {row["path"]: (root / row["path"]).read_bytes() for row in inventory["files"]}
    assert not (root / ".git").exists()
    assert audit(root, inventory)["status"] == "COMPLETE"
    assert before == {name: (root / name).read_bytes() for name in before}


@pytest.mark.parametrize(
    "name",
    [
        "docs/memory-v2/baselines/M4-B2-quality.json",
        "docs/memory-v2/baselines/M4-B3-m3-quality.json",
    ],
)
def test_missing_historical_baseline_is_reported_not_synthesized(copied_inputs, name):
    root, inventory = copied_inputs
    path = root / name
    path.unlink()
    result = audit(root, inventory)
    assert result["status"] == "INCOMPLETE_OR_CHANGED"
    assert next(row for row in result["files"] if row["path"] == name)["status"] == "MISSING"
    assert result["repairs_performed"] == 0
    assert not path.exists()


@pytest.mark.parametrize(
    "name",
    [
        "tests/fixtures/memory_candidates_gold.json",
        "tests/fixtures/memory_ranking_gold.json",
        "tests/fixtures/memory_context_gold.json",
        "tests/fixtures/storage_schema6.py",
    ],
)
def test_changed_gold_or_migration_fixture_cannot_satisfy_inventory(copied_inputs, name):
    root, inventory = copied_inputs
    path = root / name
    original = path.read_bytes()
    # This disposable copy is never imported or used as a replacement answer.
    path.write_bytes(original + b"\n# changed synthetic copy only\n")
    result = audit(root, inventory)
    assert result["status"] == "INCOMPLETE_OR_CHANGED"
    assert next(row for row in result["files"] if row["path"] == name)["status"] == "CHANGED"
    assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == next(
        row["sha256"] for row in inventory["files"] if row["path"] == name
    )


def test_directory_in_place_of_file_is_not_accepted(copied_inputs):
    root, inventory = copied_inputs
    path = root / inventory["files"][0]["path"]
    path.unlink()
    path.mkdir()
    result = audit(root, inventory)
    assert result["status"] == "INCOMPLETE_OR_CHANGED"
    assert result["files"][0]["status"] == "NOT_A_BOUNDED_REGULAR_FILE"


def test_link_is_rejected_without_needing_windows_symlink_privileges(copied_inputs, monkeypatch):
    root, inventory = copied_inputs
    selected = root / inventory["files"][0]["path"]
    original = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda path: path == selected or original(path))
    result = audit(root, inventory)
    assert result["status"] == "INCOMPLETE_OR_CHANGED"
    assert result["files"][0]["status"] == "UNSAFE_LINK"


@pytest.mark.parametrize(
    "name", ["../secret", "/etc/passwd", "C:/secret", "tests\\secret", "x/../y"]
)
def test_inventory_never_selects_unrelated_files(tmp_path, name):
    inventory = copy.deepcopy(load_inventory(ROOT / INVENTORY))
    inventory["files"][0]["path"] = name
    path = tmp_path / "inventory.json"
    path.write_text(json.dumps(inventory))
    with pytest.raises(ValueError, match="fixture_inventory_invalid"):
        load_inventory(path)


def test_windows_case_collision_does_not_count_as_two_different_inputs(tmp_path):
    inventory = copy.deepcopy(load_inventory(ROOT / INVENTORY))
    row = copy.deepcopy(inventory["files"][0])
    row["path"] = row["path"].upper()
    inventory["files"].append(row)
    path = tmp_path / "inventory.json"
    path.write_text(json.dumps(inventory))
    with pytest.raises(ValueError, match="fixture_inventory_invalid"):
        load_inventory(path)


def test_cli_has_nonzero_exit_for_incomplete_copy_and_no_false_windows_claim(copied_inputs, capsys):
    root, inventory = copied_inputs
    assert main(["--repository", str(root)]) == 0
    good = json.loads(capsys.readouterr().out)
    assert good["production_qualification"] is False
    assert good["real_windows_verified"] is False
    (root / inventory["files"][0]["path"]).unlink()
    assert main(["--repository", str(root)]) == 2
    bad = json.loads(capsys.readouterr().out)
    assert bad["status"] == "INCOMPLETE_OR_CHANGED"
