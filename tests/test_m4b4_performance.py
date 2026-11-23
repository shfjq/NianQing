"""Meaningful safety checks for synthetic complete-graph scaling and censoring."""

import pytest

from experiments.memory_m4b4.performance.benchmark import stats, validate_graphs
from experiments.memory_m4b4.performance.graph import expand
from experiments.memory_m4b4.performance.mixed import build
from nianqing.memory_v2 import integrity_check


def test_censored_requests_never_get_exact_tail_quantiles_or_a_pass():
    result = stats(
        [
            {"status": "available", "ms": 10, "required_result_present": True},
            {
                "status": "process_timeout",
                "ms": None,
                "right_censored": True,
                "operation_wall_lower_bound_ms": 30000,
            },
        ]
    )
    assert result["p50_ms"] is None
    assert result["p95_ms"] is None
    assert result["p99_ms"] is None
    assert result["right_censored"] == 1
    assert result["observation_750ms"] == "NOT_MET_OR_UNAVAILABLE"


def test_budget_rejection_and_missing_necessary_results_are_not_fast_successes():
    for row in (
        {"status": "budget_exhausted", "ms": 1},
        {"status": "available", "ms": 1, "required_result_present": False},
    ):
        assert stats([row])["observation_750ms"] == "NOT_MET_OR_UNAVAILABLE"
    assert stats([])["observation_750ms"] == "NOT_MET_OR_UNAVAILABLE"


async def test_service_template_graph_keeps_c3_acl_history_and_provenance(tmp_path):
    repo, metadata = await build(tmp_path / "synthetic.sqlite3", 1000)
    with repo.store._connect() as conn:
        before = {
            r[0]: r[1]
            for r in conn.execute(
                "SELECT primary_class,count(*) FROM memory_v2_meta GROUP BY primary_class"
            )
        }
        owners = dict(conn.execute("SELECT owner,count(*) FROM memories GROUP BY owner"))
        writers = dict(
            conn.execute("SELECT writer,count(*) FROM memory_revision_provenance GROUP BY writer")
        )
    expand(repo, metadata, 2000)
    checks = await validate_graphs(repo, metadata)
    assert {check["block"] for check in checks} == {0, 1}
    assert all(check["missing_provenance_denied"] for check in checks)
    assert all(check["cloned_D2_history_admitted"] for check in checks)
    assert all(
        check["wrong_scope_denied"] and check["confirmed_membership_exact_active"]
        for check in checks
    )
    with repo.store._connect() as conn:
        integrity_check(conn)
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        assert conn.execute("SELECT count(*) FROM memories").fetchone()[0] == 2000
        assert conn.execute("SELECT count(*) FROM memory_fts").fetchone()[0] == 2000
        assert dict(conn.execute("SELECT owner,count(*) FROM memories GROUP BY owner")) == {
            key: count * 2 for key, count in owners.items()
        }
        assert dict(
            conn.execute("SELECT writer,count(*) FROM memory_revision_provenance GROUP BY writer")
        ) == {key: count * 2 for key, count in writers.items()}
        assert {
            r[0]: r[1]
            for r in conn.execute(
                "SELECT primary_class,count(*) FROM memory_v2_meta GROUP BY primary_class"
            )
        } == {key: count * 2 for key, count in before.items()}
        assert (
            conn.execute(
                "SELECT count(*) FROM memory_revisions WHERE status='corrected'"
            ).fetchone()[0]
            > 0
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM memory_associations WHERE relation_type='co_occurs' AND status='active'"
            ).fetchone()[0]
            > 0
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM memory_revision_provenance WHERE writer='memory.episode_step'"
            ).fetchone()[0]
            > 0
        )
    with pytest.raises(ValueError, match="fresh synthetic"):
        await build(tmp_path / "synthetic.sqlite3", 1000)


def test_worker_terminal_failure_keeps_fast_sample_and_never_passes(tmp_path, monkeypatch):
    from argparse import Namespace

    from experiments.memory_m4b4.performance import benchmark

    state = tmp_path / "state.json"
    first = {"case": "m4b-wide", "status": "available", "ms": 1, "required_result_present": True}
    benchmark.save(state, {"status": "started", "rows": [first]})
    benchmark.fail_checkpoint(state, RuntimeError("injected after first sample"))
    assert __import__("json").loads(state.read_text())["rows"] == [first]

    class FailedProcess:
        returncode = 1

        def poll(self):
            return 1

    monkeypatch.setattr(benchmark.subprocess, "Popen", lambda *args, **kwargs: FailedProcess())
    args = Namespace(database="unused", metadata="unused", size=1000, repeats=3)
    result = benchmark.child(args, "query", state, timeout=30, case="m4b-wide")
    assert result["status"] == "worker_failed"
    assert result["rows"][0] == first
    assert result["rows"][1]["status"] == "terminal_failure"
    assert result["sampling"] == {
        "planned": 3,
        "started": 2,
        "attempted": 2,
        "completed": 1,
        "completed_reported": 1,
        "censored": 0,
        "failed": 1,
        "not_run": 1,
    }
    assert (
        benchmark.stats(result["rows"], terminal_status=result["status"])["observation_750ms"]
        == "NOT_MET_OR_UNAVAILABLE"
    )


def test_timeout_accounting_does_not_invent_unrun_samples():
    from experiments.memory_m4b4.performance.benchmark import accounting

    result = accounting(
        {
            "status": "process_timeout",
            "rows": [{"status": "process_timeout", "ms": None, "right_censored": True}],
        },
        "query",
        3,
    )
    assert result["sampling"]["planned"] == 3
    assert result["sampling"]["started"] == 1
    assert result["sampling"]["censored"] == 1
    assert result["sampling"]["not_run"] == 2
    group = accounting(
        {
            "status": "process_timeout",
            "rows": [
                {"status": "process_timeout", "ms": None, "right_censored": True} for _ in range(4)
            ],
        },
        "concurrent",
        3,
    )
    assert group["sampling"]["started"] == group["sampling"]["censored"] == 4
    assert group["sampling"]["not_run"] == 0


def process_fixture(tmp_path, monkeypatch, body):
    from argparse import Namespace

    from experiments.memory_m4b4.performance import benchmark

    script = tmp_path / "worker.py"
    script.write_text(
        """import json,os,sys,time
from pathlib import Path
state=Path(sys.argv[sys.argv.index('--state')+1])
def save(value):
 temp=state.with_suffix('.new')
 temp.write_text(json.dumps(value))
 os.replace(temp,state)
"""
        + body
    )
    monkeypatch.setattr(benchmark, "__file__", str(script))
    args = Namespace(database="unused", metadata="unused", size=1000, repeats=3)
    return benchmark.child(args, "query", tmp_path / "state.json", timeout=0.3, case="m4b-wide")


def test_actual_process_timeout_retains_one_censored_and_two_unrun(tmp_path, monkeypatch):
    result = process_fixture(
        tmp_path,
        monkeypatch,
        """
save({'status':'started','phase':'request','started_monotonic':time.monotonic(),'rows':[]})
time.sleep(2)
""",
    )
    assert result["status"] == "process_timeout"
    assert result["sampling"]["completed"] == 0
    assert result["sampling"]["censored"] == 1
    assert result["sampling"]["not_run"] == 2
    assert result["request_started_known"]


def test_completed_checkpoint_does_not_reuse_whole_case_start_deadline(tmp_path, monkeypatch):
    result = process_fixture(
        tmp_path,
        monkeypatch,
        """
rows=[]
for repeat in range(3):
 save({'status':'started','phase':'request','started_monotonic':time.monotonic(),'rows':rows})
 time.sleep(.15)
 rows.append({'status':'available','ms':150,'repeat':repeat,'required_result_present':True})
save({'status':'completed','rows':rows})
time.sleep(.15)
""",
    )
    assert result["status"] == "completed"
    assert len(result["rows"]) == 3
    assert result["sampling"]["completed"] == 3
    assert result["sampling"]["censored"] == result["sampling"]["not_run"] == 0
