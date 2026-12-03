"""Safe per-turn observations: no network, models, private records or replay."""

import asyncio
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import BaseModel, ValidationError

from nianqing.chat_diagnostics import (
    MAX_REQUEST_COUNT,
    STAGES,
    TurnDiagnostics,
    safe_exception_type,
    validate_snapshot,
)

FIELDS = {
    "exception_type",
    "failure_stage",
    "primary_failure",
    "dispatch_started",
    "provider_request_count",
}
SECRET = "SYNTHETIC_PRIVATE_CANARY_NOT_A_CREDENTIAL"


def failure_snapshot():
    trace = TurnDiagnostics()
    trace.stage("prompt")
    trace.record_failure(TypeError(SECRET))
    return trace.snapshot()


def test_empty_snapshot_is_exactly_five_unknown_failure_fields_without_fake_count():
    result = TurnDiagnostics().snapshot()
    assert result == {
        "exception_type": None,
        "failure_stage": None,
        "primary_failure": None,
        "dispatch_started": False,
        "provider_request_count": None,
    }
    assert set(result) == FIELDS


@pytest.mark.parametrize("stage", sorted(STAGES))
def test_phase_and_default_primary_failure_are_fixed(stage):
    trace = TurnDiagnostics(lambda: 9)
    trace.stage(stage)
    trace.record_failure(TypeError(SECRET))
    result = trace.snapshot()
    assert result["failure_stage"] == stage
    assert result["primary_failure"] == stage.upper() + "_FAILED"
    assert result["dispatch_started"] is (stage in {"dispatch", "provider"})
    assert result["exception_type"] == "TypeError"
    assert result["provider_request_count"] == 0
    assert SECRET not in json.dumps(result)


@pytest.mark.parametrize(
    "reason", ["CONTEXT_CHANGED", "CANCELLED", "VISUAL_UNAVAILABLE", "SPEECH_UNAVAILABLE"]
)
def test_explicit_failure_reason_is_controlled_without_exception_body(reason):
    trace = TurnDiagnostics()
    trace.stage("commit")
    trace.record_failure(RuntimeError(SECRET), reason)
    result = trace.snapshot()
    assert result["primary_failure"] == reason and result["failure_stage"] == "commit"


def test_matching_stage_reason_can_be_explicit_without_accepting_another_phase():
    trace = TurnDiagnostics()
    trace.stage("prompt")
    with pytest.raises(ValueError, match="^Invalid chat diagnostic metadata$"):
        trace.record_failure(TypeError(SECRET), "COMMIT_FAILED")
    assert trace.snapshot()["primary_failure"] is None
    trace.record_failure(TypeError(SECRET), "PROMPT_FAILED")
    assert trace.snapshot()["primary_failure"] == "PROMPT_FAILED"


def test_first_error_survives_later_phase_and_exception_without_being_read_back():
    class Poison(Exception):
        def __str__(self):
            raise AssertionError("Do not stringify exceptions")

        def __repr__(self):
            raise AssertionError("Do not represent exceptions")

    trace = TurnDiagnostics()
    trace.stage("prompt")
    trace.record_failure(Poison(SECRET))
    initial = trace.snapshot()
    trace.stage("commit")
    trace.record_failure(ValueError(SECRET), {"must": "not be inspected after first error"})
    assert trace.snapshot() == initial
    assert initial["exception_type"] == "UnknownException"


def test_custom_exception_names_modules_and_attributes_cannot_be_recorded():
    evil_type = type(SECRET, (Exception,), {"__module__": SECRET})
    exc = evil_type(SECRET)
    exc.body = {"private": SECRET}
    exc.headers = {"Authorization": SECRET}
    exc.response = {"raw": SECRET}
    trace = TurnDiagnostics()
    trace.record_failure(exc)
    result = trace.snapshot()
    assert result["exception_type"] == "UnknownException"
    assert set(result) == FIELDS and SECRET not in json.dumps(result)


def test_custom_builtin_subclass_uses_known_base_name_not_private_class_name():
    private_type = type(SECRET, (TypeError,), {"__module__": SECRET})
    assert safe_exception_type(private_type(SECRET)) == "TypeError"


def test_custom_metaclass_name_lookup_is_never_called():
    class Meta(type):
        def __getattribute__(cls, name):
            if name in {"__name__", "__qualname__", "__module__", "__mro__"}:
                raise AssertionError("Do not ask arbitrary classes for labels")
            return super().__getattribute__(name)

    class Custom(Exception, metaclass=Meta):
        pass

    assert safe_exception_type(Custom(SECRET)) == "UnknownException"


def test_custom_metaclass_mro_descriptor_is_never_called():
    class Meta(type):
        @property
        def __mro__(cls):
            raise AssertionError("Do not execute custom metaclass descriptors")

    class Custom(TypeError, metaclass=Meta):
        pass

    assert safe_exception_type(Custom(SECRET)) == "TypeError"


@pytest.mark.parametrize(
    ("factory", "label"),
    [
        (AttributeError, "AttributeError"),
        (KeyError, "KeyError"),
        (ValueError, "ValueError"),
        (UnicodeError, "UnicodeError"),
        (PermissionError, "PermissionError"),
        (TimeoutError, "TimeoutError"),
        (RuntimeError, "RuntimeError"),
        (OSError, "OSError"),
        (asyncio.CancelledError, "CancelledError"),
        (sqlite3.IntegrityError, "IntegrityError"),
        (sqlite3.OperationalError, "OperationalError"),
        (sqlite3.DatabaseError, "DatabaseError"),
    ],
)
def test_known_type_identity_has_safe_fixed_label(factory, label):
    assert safe_exception_type(factory(SECRET)) == label


def test_pydantic_validation_error_is_classified_without_serializing_input():
    class Model(BaseModel):
        value: int

    with pytest.raises(ValidationError) as captured:
        Model(value=SECRET)
    trace = TurnDiagnostics()
    trace.record_failure(captured.value)
    assert trace.snapshot()["exception_type"] == "ValidationError"
    assert SECRET not in json.dumps(trace.snapshot())


def test_dispatch_and_provider_boundaries_are_not_request_count_proofs():
    attempts = [9]
    trace = TurnDiagnostics(lambda: attempts[0])
    trace.mark_dispatch()
    result = trace.snapshot()
    assert result["dispatch_started"] is True and result["provider_request_count"] == 0
    trace.mark_provider()
    assert trace.snapshot()["provider_request_count"] == 0
    attempts[0] += 1
    assert trace.snapshot()["provider_request_count"] == 1
    trace.record_failure(TimeoutError(SECRET))
    assert trace.snapshot()["failure_stage"] == "provider"


def test_counter_uses_baseline_not_total_requests_or_absolute_4096_limit():
    attempts = [100_000]
    trace = TurnDiagnostics(lambda: attempts[0])
    trace.mark_dispatch()
    attempts[0] += 28
    assert trace.snapshot()["provider_request_count"] == 28
    attempts[0] += MAX_REQUEST_COUNT - 28
    assert trace.snapshot()["provider_request_count"] == MAX_REQUEST_COUNT
    attempts[0] += 1
    assert trace.snapshot()["provider_request_count"] is None


def test_counter_drift_without_trusted_dispatch_is_unknown():
    attempts = [0]
    trace = TurnDiagnostics(lambda: attempts[0])
    attempts[0] = 1
    assert trace.snapshot()["provider_request_count"] is None
    assert trace.snapshot()["dispatch_started"] is False
    trace.mark_dispatch()
    attempts[0] = 2
    assert trace.snapshot()["provider_request_count"] is None


def test_counter_rollback_cannot_be_recertified_by_a_later_larger_number():
    attempts = [3]
    trace = TurnDiagnostics(lambda: attempts[0])
    trace.mark_dispatch()
    attempts[0] = 6
    assert trace.snapshot()["provider_request_count"] == 3
    attempts[0] = 5
    assert trace.snapshot()["provider_request_count"] is None
    attempts[0] = 2
    assert trace.snapshot()["provider_request_count"] is None
    attempts[0] = 7
    assert trace.snapshot()["provider_request_count"] is None


@pytest.mark.parametrize("bad", [True, False, -1, 1.0, "0", None, [], {}, object()])
def test_invalid_baseline_never_becomes_a_fabricated_counter(bad):
    attempts = [bad]
    trace = TurnDiagnostics(lambda: attempts[0])
    trace.mark_dispatch()
    attempts[0] = 1
    assert trace.snapshot()["provider_request_count"] is None


@pytest.mark.parametrize("bad", [True, False, -1, 1.0, "0", None, [], {}, object()])
def test_invalid_current_counter_is_unknown_and_does_not_touch_failure(bad):
    attempts = [0]
    trace = TurnDiagnostics(lambda: attempts[0])
    trace.mark_dispatch()
    trace.record_failure(TypeError(SECRET))
    attempts[0] = bad
    result = trace.snapshot()
    assert result["provider_request_count"] is None and result["exception_type"] == "TypeError"


@pytest.mark.parametrize("error", [RuntimeError, asyncio.CancelledError, KeyboardInterrupt])
def test_counter_exceptions_cannot_replace_business_failure(error):
    attempts = [0]

    def counter():
        if attempts[0]:
            raise error(SECRET)
        return 0

    trace = TurnDiagnostics(counter)
    trace.record_failure(TypeError(SECRET))
    attempts[0] = 1
    result = trace.snapshot()
    assert result["provider_request_count"] is None and result["exception_type"] == "TypeError"
    assert SECRET not in json.dumps(result)


def test_counter_reentry_is_bounded_and_nested_snapshot_is_unknown():
    holder, inner, calls = {}, [], []

    def counter():
        calls.append(True)
        if holder:
            inner.append(holder["trace"].snapshot())
        return 0

    trace = holder["trace"] = TurnDiagnostics(counter)
    result = trace.snapshot()
    assert len(calls) == 2 and len(inner) == 1
    assert inner[0]["provider_request_count"] is None
    assert result["provider_request_count"] == 0


def test_snapshots_are_independent_primitive_copies():
    trace = TurnDiagnostics(lambda: 0)
    trace.record_failure(TypeError(SECRET))
    before = trace.snapshot()
    before["exception_type"] = SECRET
    assert trace.snapshot()["exception_type"] == "TypeError"
    candidate = trace.snapshot()
    copied = validate_snapshot(candidate)
    assert copied == candidate and copied is not candidate


def test_concurrent_turns_do_not_share_stage_counter_or_first_failure():
    def run(index):
        count = [100 * index]
        trace = TurnDiagnostics(lambda: count[0])
        phase = "provider" if index % 2 else "commit"
        trace.mark_dispatch()
        trace.stage(phase)
        count[0] += index
        trace.record_failure(ValueError(SECRET))
        return trace.snapshot()

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(run, range(12)))
    for index, result in enumerate(results):
        assert result["provider_request_count"] == index
        assert result["failure_stage"] == ("provider" if index % 2 else "commit")


@pytest.mark.parametrize("bad", [SECRET, "", "Provider", None, [], {}, True])
def test_invalid_phase_is_fixed_error_without_interpolating_input(bad):
    trace = TurnDiagnostics()
    with pytest.raises(ValueError) as captured:
        trace.stage(bad)
    assert str(captured.value) == "Invalid chat diagnostic metadata"
    assert trace.snapshot()["failure_stage"] is None


@pytest.mark.parametrize("bad", [SECRET, "", [], {}, True, 1])
def test_invalid_reason_does_not_latch_a_bogus_primary_failure(bad):
    trace = TurnDiagnostics()
    with pytest.raises(ValueError) as captured:
        trace.record_failure(RuntimeError(SECRET), bad)
    assert str(captured.value) == "Invalid chat diagnostic metadata"
    assert trace.snapshot()["primary_failure"] is None


@pytest.mark.parametrize("bad", [SECRET, None, [], {}, 1])
def test_non_exception_input_is_rejected_without_stringification(bad):
    with pytest.raises(ValueError) as captured:
        safe_exception_type(bad)
    assert str(captured.value) == "Invalid chat diagnostic metadata"


@pytest.mark.parametrize(
    "change",
    [
        {"extra": SECRET},
        {"exception_type": SECRET},
        {"exception_type": [SECRET]},
        {"exception_type": {"secret": SECRET}},
        {"failure_stage": SECRET},
        {"failure_stage": None},
        {"primary_failure": SECRET},
        {"primary_failure": None},
        {"primary_failure": "COMMIT_FAILED"},
        {"dispatch_started": 0},
        {"dispatch_started": "true"},
        {"provider_request_count": True},
        {"provider_request_count": -1},
        {"provider_request_count": 1},
        {"provider_request_count": MAX_REQUEST_COUNT + 1},
        {"provider_request_count": [SECRET]},
    ],
)
def test_snapshot_validator_rejects_untrusted_values_and_inconsistent_claims(change):
    value = failure_snapshot() | change
    with pytest.raises(ValueError) as captured:
        validate_snapshot(value)
    assert str(captured.value) == "Invalid chat diagnostic metadata"


def test_snapshot_validator_rejects_missing_keys_wrong_containers_and_unstarted_provider():
    original = failure_snapshot()
    for key in FIELDS:
        missing = {k: v for k, v in original.items() if k != key}
        with pytest.raises(ValueError, match="^Invalid chat diagnostic metadata$"):
            validate_snapshot(missing)
    for invalid in (None, [], SECRET, (original,), object()):
        with pytest.raises(ValueError, match="^Invalid chat diagnostic metadata$"):
            validate_snapshot(invalid)
    with pytest.raises(ValueError, match="^Invalid chat diagnostic metadata$"):
        validate_snapshot(
            original | {"failure_stage": "provider", "primary_failure": "PROVIDER_FAILED"}
        )


def test_snapshot_validator_never_invokes_nested_representation_or_container_overrides():
    class Poison:
        def __repr__(self):
            raise AssertionError("Do not format nested values")

        def __str__(self):
            raise AssertionError("Do not format nested values")

    class PoisonDict(dict):
        def __iter__(self):
            raise AssertionError("Do not iterate arbitrary mappings")

    class PoisonStr(str):
        def __hash__(self):
            raise AssertionError("Do not hash arbitrary labels")

    for invalid in (
        failure_snapshot() | {"exception_type": Poison()},
        failure_snapshot() | {"primary_failure": PoisonStr(SECRET)},
        PoisonDict(failure_snapshot()),
    ):
        with pytest.raises(ValueError, match="^Invalid chat diagnostic metadata$"):
            validate_snapshot(invalid)
