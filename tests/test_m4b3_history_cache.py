"""Failed branches do not poison safe roots or refund bounded validation work."""

import json

import pytest

from nianqing import history_validation
from nianqing.config import Settings
from nianqing.dialogue_reads import COVERAGE
from nianqing.history_validation import HistoryValidator
from nianqing.memory_recall import RecallView
from nianqing.storage import Storage, utc_now

OWNER, SCOPE = "qq:m4b3-cache", "private:m4b3-cache"


@pytest.fixture
def graph(tmp_path):
    store = Storage(tmp_path / "synthetic-cache.sqlite3")
    run = store._initialize({})

    def seed(edges, *, invalid=()):
        names = set(edges) | {name for parents in edges.values() for name in parents}
        for name in sorted(names):
            assert store._claim(name, SCOPE, OWNER, run)
            store._finish(name, "failed" if name in invalid else "generated", "synthetic_fixture")
        with store._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            at = utc_now()
            for name in sorted(names):
                conn.execute(
                    "INSERT INTO dialogue VALUES(?,?,?,?,?,?)",
                    (name, OWNER, SCOPE, "合成输入", "合成回复", at),
                )
                conn.execute(
                    "INSERT INTO dialogue_read_receipts VALUES(?,?,?,?,?,?)",
                    (name, OWNER, SCOPE, "recorded", at, json.dumps([COVERAGE])),
                )
                for parent in edges.get(name, []):
                    conn.execute(
                        "INSERT INTO dialogue_history_reads VALUES(?,?,?)",
                        (name, parent, "recorded"),
                    )
        return store

    return seed


def gate(conn, *, owner=OWNER, scope=SCOPE):
    return HistoryValidator(RecallView(conn, owner, scope, Settings()))


def chain():
    return {f"node-{i:02}": [f"node-{i - 1:02}"] if i else [] for i in range(18)}


def test_depth_rejected_branch_does_not_poison_later_shallower_root(graph):
    store = graph(chain())
    with store._connect() as conn:
        conn.execute("BEGIN")
        validator = gate(conn)
        assert validator.validate("node-17") is None
        assert validator.nodes == 17 and validator.reads == 17
        assert not validator.active and not validator.cache
        started = validator.started
        assert validator.validate("node-16") is not None
        assert validator.nodes == 34 and validator.reads == 33
        assert validator.heights["node-16"] == 16
        assert validator.started == started
        completed, heights = dict(validator.cache), dict(validator.heights)
        assert validator.validate("node-17") is None
        assert validator.cache == completed and validator.heights == heights
        assert not validator.active
        assert validator.validate("node-16") == completed["node-16"]


def test_failed_branch_preserves_previously_completed_leaf_proof(graph):
    store = graph(chain())
    with store._connect() as conn:
        conn.execute("BEGIN")
        validator = gate(conn)
        leaf = validator.validate("node-00")
        assert leaf is not None
        assert validator.validate("node-17") is None
        assert validator.cache == {"node-00": leaf}
        assert validator.heights == {"node-00": 0}
        assert validator.validate("node-16") is not None
        assert validator.nodes > 17  # The failed attempt was not refunded.


@pytest.mark.parametrize("fault", ["cycle", "failed_source", "legacy_unknown"])
def test_repeated_invalid_branches_still_reject_and_unrelated_root_is_usable(graph, fault):
    edges = {"safe": [], "bad": []}
    if fault == "cycle":
        edges.update({"bad": ["cycle"], "cycle": ["bad"]})
    store = graph(edges, invalid=("bad",) if fault == "failed_source" else ())
    with store._connect() as conn:
        if fault == "legacy_unknown":
            conn.execute(
                "UPDATE dialogue_read_receipts SET status='legacy_unknown',coverage='[\"legacy_no_read_ledger\"]' WHERE event_id='bad'"
            )
            conn.commit()
        conn.execute("BEGIN")
        validator = gate(conn)
        for _ in range(3):
            consumed = validator.nodes
            assert validator.validate("bad") is None
            assert validator.nodes > consumed
            assert not validator.active and "bad" not in validator.cache
        assert validator.validate("safe") is not None
        assert conn.execute("SELECT count(*) FROM dialogue").fetchone()[0] == len(edges)


@pytest.mark.parametrize("other", [{"owner": "qq:other"}, {"scope": "group:other"}])
def test_cleared_failed_cache_does_not_grant_cross_actor_or_scope_access(graph, other):
    store = graph({"private": []})
    with store._connect() as conn:
        conn.execute("BEGIN")
        validator = gate(conn, **other)
        for _ in range(2):
            assert validator.validate("private") is None
            assert not validator.active and not validator.cache
        assert gate(conn).validate("private") is not None


def test_failed_attempts_cannot_refund_the_actual_64_node_budget(graph):
    store = graph({f"safe-{index}": [] for index in range(64)} | {"bad": []})
    with store._connect() as conn:
        conn.execute(
            "UPDATE dialogue_read_receipts SET status='legacy_unknown' WHERE event_id='bad'"
        )
        conn.commit()
        conn.execute("BEGIN")
        validator = gate(conn)
        assert validator.validate("bad") is None
        for index in range(63):
            assert validator.validate(f"safe-{index}") is not None
        completed, heights = dict(validator.cache), dict(validator.heights)
        assert validator.nodes == 64
        assert validator.validate("safe-63") is None
        assert validator.nodes == 65
        assert validator.cache == completed and validator.heights == heights
        assert validator.validate("safe-0") is None  # Even a cache hit cannot bypass exhaustion.
        assert validator.nodes == 65


def test_read_exhaustion_is_retained_after_failure_cleanup(graph):
    store = graph({"child": ["parent"], "parent": []})
    with store._connect() as conn:
        conn.execute("BEGIN")
        validator = gate(conn)
        # Model a meter which has already consumed the allowed reads; keep the
        # real threshold unchanged. The next actual history edge exceeds it.
        validator.reads = 1024
        assert validator.validate("child") is None
        assert validator.reads == 1025
        assert not validator.active and not validator.cache
        assert validator.validate("parent") is None
        assert validator.reads == 1025


def test_time_exhaustion_keeps_original_start_and_completed_cache(graph, monkeypatch):
    store = graph({"safe": []})
    clock = [100.0]
    monkeypatch.setattr(history_validation, "monotonic", lambda: clock[0])
    with store._connect() as conn:
        conn.execute("BEGIN")
        validator = gate(conn)
        assert validator.validate("safe") is not None
        completed, heights = dict(validator.cache), dict(validator.heights)
        clock[0] = 100.251
        assert validator.validate("safe") is None
        assert validator.started == 100.0
        assert validator.cache == completed and validator.heights == heights
        assert (validator.nodes, validator.reads) == (1, 0)
        clock[0] = 100.252
        assert validator.validate("safe") is None
        assert validator.started == 100.0
    assert (
        history_validation.MAX_DEPTH,
        history_validation.MAX_NODES,
        history_validation.MAX_READS,
        history_validation.MAX_SECONDS,
    ) == (16, 64, 1024, 0.25)
