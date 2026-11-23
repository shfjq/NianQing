"""Portable probes use real Schema9 APIs in disposable synthetic directories only."""

import pytest

from experiments.memory_m4b4.portable import probe


@pytest.mark.parametrize("case", probe.CASES)
def test_portable_synthetic_case(case, tmp_path):
    result = probe.run_case(case, tmp_path)
    assert result["status"] == "PASS", result


def test_unknown_physical_platform_and_device_evidence_is_never_success():
    scope = probe.evidence_scope()
    for key in (
        "physical_windows_10",
        "physical_windows_11",
        "physical_portable_ssd",
        "physical_power_loss",
        "cross_device_freshness",
    ):
        assert scope[key] == "NOT_VERIFIED"
    assert scope["production_ready"] is False


def test_probe_failure_is_recorded_without_exception_payload_or_path(tmp_path, monkeypatch):
    def denied(_root):
        raise PermissionError("private-payload /private/sensitive-path")

    monkeypatch.setitem(probe.CASES, "injected-denial", denied)
    result = probe.run_case("injected-denial", tmp_path)
    assert result["status"] == "FAIL" and result["error_type"] == "PermissionError"
    assert "private" not in str(result) and "sensitive" not in str(result)
