"""Time-budget edges with controlled clock ticks, using synthetic receipts."""

from types import SimpleNamespace

import pytest
from test_history_validation import body, history, quoted, validate
from test_memory_versions import Repository

from nianqing import history_validation


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "same-tick-history.sqlite3")


async def test_same_tick_zero_time_budget_rejects_a_real_recorded_dependency(
    repository, monkeypatch
):
    await quoted(repository)
    before = repository.rows("dialogue"), repository.rows("dialogue_read_receipts")
    monkeypatch.setattr(history_validation, "monotonic", lambda: 100.0)
    monkeypatch.setattr(history_validation, "MAX_SECONDS", 0)

    assert validate(repository, "reply-b") is None
    context = await history(repository)
    assert context.history == [] and body(context) == ""
    assert (repository.rows("dialogue"), repository.rows("dialogue_read_receipts")) == before


@pytest.mark.parametrize(
    ("elapsed", "rejected"),
    [(0.0, False), (0.249, False), (0.25, True), (0.251, True)],
)
def test_deadline_boundary_is_closed_without_increasing_the_time_limit(
    monkeypatch, elapsed, rejected
):
    clock = [100.0]
    monkeypatch.setattr(history_validation, "monotonic", lambda: clock[0])
    reader = history_validation.HistoryValidator(
        SimpleNamespace(conn=None, owner="synthetic", scope="synthetic")
    )
    clock[0] += elapsed
    if rejected:
        with pytest.raises(history_validation.RejectedHistory):
            reader.budget()
    else:
        assert reader.budget() is None
    assert history_validation.MAX_SECONDS == 0.25
    assert (reader.nodes, reader.reads) == (0, 0)
    assert reader.started == 100.0


async def test_valid_history_inside_positive_budget_remains_usable(repository, monkeypatch):
    await quoted(repository)
    original = repository.rows("dialogue")
    monkeypatch.setattr(history_validation, "monotonic", lambda: 100.0)
    assert history_validation.MAX_SECONDS == 0.25
    assert validate(repository, "reply-b") is not None
    assert (await history(repository)).history
    assert repository.rows("dialogue") == original
