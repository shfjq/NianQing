"""Metadata-only, per-turn failure observations; never an execution authority.

Stages describe trusted application boundaries, not proof that a remote service
received or charged for a request. Only an explicitly supplied request-attempt
counter can populate the request count. Missing/broken observations stay unknown.
"""

from asyncio import CancelledError
from collections.abc import Callable
from sqlite3 import DatabaseError, IntegrityError, OperationalError
from threading import RLock

from pydantic import ValidationError

STAGES = frozenset({"retrieval", "prompt", "dispatch", "provider", "commit"})
MAX_REQUEST_COUNT = 4096
_STAGE_REASONS = {stage: stage.upper() + "_FAILED" for stage in STAGES}
_EXPLICIT_REASONS = frozenset(
    {"CONTEXT_CHANGED", "CANCELLED", "VISUAL_UNAVAILABLE", "SPEECH_UNAVAILABLE"}
)
_REASONS = frozenset(_STAGE_REASONS.values()) | _EXPLICIT_REASONS
_FIELDS = frozenset(
    {
        "exception_type",
        "failure_stage",
        "primary_failure",
        "dispatch_started",
        "provider_request_count",
    }
)

# Names are literal labels associated with known type identities. Do not obtain
# arbitrary class/module names: those too can contain user or credential data.
_SAFE_TYPES = (
    (ValidationError, "ValidationError"),
    (CancelledError, "CancelledError"),
    (IntegrityError, "IntegrityError"),
    (OperationalError, "OperationalError"),
    (DatabaseError, "DatabaseError"),
    (AttributeError, "AttributeError"),
    (TypeError, "TypeError"),
    (KeyError, "KeyError"),
    (IndexError, "IndexError"),
    (NotImplementedError, "NotImplementedError"),
    (RuntimeError, "RuntimeError"),
    (PermissionError, "PermissionError"),
    (TimeoutError, "TimeoutError"),
    (FileNotFoundError, "FileNotFoundError"),
    (FileExistsError, "FileExistsError"),
    (ConnectionError, "ConnectionError"),
    (OSError, "OSError"),
    (AssertionError, "AssertionError"),
    (MemoryError, "MemoryError"),
    (ZeroDivisionError, "ZeroDivisionError"),
    (OverflowError, "OverflowError"),
    (ArithmeticError, "ArithmeticError"),
    (LookupError, "LookupError"),
    (EOFError, "EOFError"),
    (UnicodeError, "UnicodeError"),
    (ValueError, "ValueError"),
)
_TYPE_NAMES = frozenset(label for _, label in _SAFE_TYPES) | {"UnknownException"}


def _invalid():
    return ValueError("Invalid chat diagnostic metadata")


def safe_exception_type(exc: BaseException) -> str:
    """Classify by trusted class identity without messages or arbitrary names."""
    # The right-hand class identities have trusted metaclasses. Avoid looking
    # up any attributes on arbitrary exception classes, including __mro__:
    # custom metaclasses can attach a descriptor even to that attribute.
    actual = type(exc)
    if not issubclass(actual, BaseException):
        raise _invalid()
    for known, label in _SAFE_TYPES:
        if actual is known:
            return label
    for known, label in _SAFE_TYPES:
        if issubclass(actual, known):
            return label
    return "UnknownException"


def validate_snapshot(value: object) -> dict:
    """Validate exact primitive metadata and return a new, safe shallow copy."""
    if type(value) is not dict or len(value) != len(_FIELDS):
        raise _invalid()
    if any(type(key) is not str for key in value) or set(value) != _FIELDS:
        raise _invalid()
    kind, stage, reason = (
        value["exception_type"],
        value["failure_stage"],
        value["primary_failure"],
    )
    if kind is not None and (type(kind) is not str or kind not in _TYPE_NAMES):
        raise _invalid()
    if stage is not None and (type(stage) is not str or stage not in STAGES):
        raise _invalid()
    if reason is not None and (type(reason) is not str or reason not in _REASONS):
        raise _invalid()
    if (kind is None, stage is None, reason is None) not in {
        (True, True, True),
        (False, False, False),
    }:
        raise _invalid()
    started = value["dispatch_started"]
    count = value["provider_request_count"]
    if (
        type(started) is not bool
        or count is not None
        and (type(count) is not int or not 0 <= count <= MAX_REQUEST_COUNT)
    ):
        raise _invalid()
    if not started and (stage in {"dispatch", "provider"} or count not in (None, 0)):
        raise _invalid()
    if stage is not None and reason not in _EXPLICIT_REASONS and reason != _STAGE_REASONS[stage]:
        raise _invalid()
    return {key: value[key] for key in _FIELDS}


class TurnDiagnostics:
    """One reply's independent observations; no global or persistent state."""

    def __init__(self, request_counter: Callable[[], int] | None = None):
        self._lock = RLock()
        self._counter = request_counter
        self._reading_counter = False
        self._phase = "retrieval"
        self._dispatch_started = False
        self._failure = None
        self._baseline = None
        self._last_count = None
        self._counter_invalid = False
        self._baseline = self._read_counter()
        self._last_count = self._baseline

    def _read_counter(self):
        if self._counter is None or self._reading_counter:
            return None
        self._reading_counter = True
        try:
            try:
                value = self._counter()
            except BaseException:
                # A diagnostic callback must not replace an existing exception,
                # including when observing a cancellation already in progress.
                return None
            return value if type(value) is int and value >= 0 else None
        finally:
            self._reading_counter = False

    def stage(self, name: str) -> None:
        if type(name) is not str or name not in STAGES:
            raise _invalid()
        with self._lock:
            self._phase = name
            if name in {"dispatch", "provider"}:
                self._dispatch_started = True

    def mark_dispatch(self) -> None:
        self.stage("dispatch")

    def mark_provider(self) -> None:
        # Entering a Provider does not increment the request-attempt counter.
        self.stage("provider")

    def record_failure(self, exc: BaseException, reason: str | None = None) -> None:
        with self._lock:
            if self._failure is not None:
                return
            kind = safe_exception_type(exc)
            if reason is not None and (
                type(reason) is not str
                or reason not in _REASONS
                or reason not in _EXPLICIT_REASONS
                and reason != _STAGE_REASONS[self._phase]
            ):
                raise _invalid()
            self._failure = (kind, self._phase, reason or _STAGE_REASONS[self._phase])

    def snapshot(self) -> dict:
        with self._lock:
            count = None if self._counter_invalid else self._read_counter()
            if self._baseline is None or count is None:
                count = None
            elif (
                self._last_count is not None
                and count < self._last_count
                or count - self._baseline > MAX_REQUEST_COUNT
                or not self._dispatch_started
                and count != self._baseline
            ):
                # Once an observed rollback/overflow/unattributable increment
                # breaks this turn's counting evidence, do not later re-certify
                # it merely because another numerical value looks plausible.
                self._counter_invalid = True
                count = None
            else:
                self._last_count = count
                count -= self._baseline
            kind, stage, reason = self._failure or (None, None, None)
            return validate_snapshot(
                {
                    "exception_type": kind,
                    "failure_stage": stage,
                    "primary_failure": reason,
                    "dispatch_started": self._dispatch_started,
                    "provider_request_count": count,
                }
            )
