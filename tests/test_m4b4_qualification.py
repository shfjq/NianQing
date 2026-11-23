"""Assessment integrity is not an authority to enable production capabilities."""

import copy
import hashlib

import pytest

from experiments.memory_m4b4.qualification import (
    DOMAINS,
    EXTERNAL_SCOPES,
    artifact,
    evaluate,
    frozen_baseline,
    protected,
)


@pytest.fixture
def package(tmp_path):
    plan = tmp_path / "plan.md"
    plan.write_text("Synthetic plan; no human, model, Windows or device execution.")
    reference = {"path": plan.name, "sha256": hashlib.sha256(plan.read_bytes()).hexdigest()}
    report = {
        "format": 1,
        "stage": "M4-B4",
        "schema": 9,
        "production_changes": False,
        "production_flags": {
            "fusion": False,
            "rank": False,
            "compact": False,
            "formal_restore": False,
        },
        "domains": [
            {
                "domain": domain,
                "status": "NOT_RUN",
                "criteria": ["Independent evidence is still required."],
                "evidence": [copy.deepcopy(reference)],
                "observed_scopes": ["synthetic"],
            }
            for domain in DOMAINS
        ],
    }
    return tmp_path, report


def test_m4b4_unrun_does_not_acquire_production_permission(package):
    root, report = package
    result = evaluate(root, report)
    assert result["assessment"] == "NOT_QUALIFIED"
    assert result["production_enable_authorized"] is False
    assert result["automatic_migration_authorized"] is False
    assert result["real_world_claims_independently_authenticated_by_this_tool"] is False


def test_m4b4_changed_plan_invalidates_the_evidence_reference(package):
    root, report = package
    (root / "plan.md").write_text("Changed after the review.")
    with pytest.raises(ValueError, match="changed"):
        evaluate(root, report)


@pytest.mark.parametrize("path", ["../outside.md", "/tmp/outside.md"])
def test_m4b4_references_cannot_read_outside_the_report(package, path):
    root, _ = package
    with pytest.raises(ValueError, match="path"):
        artifact(root, path, "0" * 64)


@pytest.mark.parametrize("domain", list(EXTERNAL_SCOPES))
def test_m4b4_synthetic_pass_cannot_replace_external_acceptance(package, domain):
    root, report = package
    row = next(r for r in report["domains"] if r["domain"] == domain)
    row["status"] = "QUALIFIED"
    with pytest.raises(ValueError, match="external gates"):
        evaluate(root, report)


def test_m4b4_even_attested_manifests_require_separate_review(package):
    root, report = package
    # These are test declarations, never real independent attestations.
    for row in report["domains"]:
        row["status"] = "QUALIFIED"
        row["observed_scopes"] = [EXTERNAL_SCOPES.get(row["domain"], "synthetic")]
    result = evaluate(root, report)
    assert result["assessment"] == "REVIEW_REQUIRED"
    assert result["production_enable_authorized"] is False


@pytest.mark.parametrize("missing", [True, False])
def test_m4b4_missing_or_duplicate_domains_are_rejected(package, missing):
    root, report = package
    if missing:
        report["domains"].pop()
    else:
        report["domains"][-1] = copy.deepcopy(report["domains"][0])
    with pytest.raises(ValueError):
        evaluate(root, report)


@pytest.mark.parametrize("field,value", [("censored_samples", 1), ("unresolved", ["unknown"])])
def test_m4b4_censored_or_unresolved_performance_cannot_qualify(package, field, value):
    root, report = package
    report["domains"][0].update(status="QUALIFIED", **{field: value})
    with pytest.raises(ValueError, match="Unresolved or censored"):
        evaluate(root, report)


def test_m4b4_flags_are_strict_booleans(package):
    root, report = package
    report["production_flags"]["rank"] = 0
    with pytest.raises(ValueError, match="policy"):
        evaluate(root, report)


def test_m4b4_production_freeze_detects_changes_and_new_sources(tmp_path, monkeypatch):
    paths = {"main.py": b"entry", "nianqing/storage.py": b"schema9"}
    for name, data in paths.items():
        target = tmp_path / name
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(data)

    def git(command, *, cwd, text=False):
        assert cwd == tmp_path and command[0] == "git"
        if command[1] == "ls-tree":
            return "\n".join(paths)
        return paths[command[-1].split(":", 1)[1]]

    monkeypatch.setattr("subprocess.check_output", git)
    assert frozen_baseline(tmp_path, "a" * 40)["unchanged"]
    (tmp_path / "main.py").write_bytes(b"unapproved production change")
    (tmp_path / "nianqing" / "new_engine.py").write_bytes(b"new engine")
    result = frozen_baseline(tmp_path, "a" * 40)
    assert result["changed"] == ["main.py"]
    assert result["new_production_files"] == ["nianqing/new_engine.py"]
    assert not result["unchanged"]


def test_m4b4_invalid_git_revision_never_reaches_a_shell(tmp_path):
    with pytest.raises(ValueError, match="complete baseline"):
        frozen_baseline(tmp_path, "main; echo unsafe")
    assert protected("nianqing/storage.py")
    assert protected("tests/fixtures/memory_ranking_gold.json")
    assert protected("docs/memory-v2/trusted-checkpoint-phase1-protocol.md")
