"""M4-B4 original-SQL synthetic mixed benchmark, isolated child timeouts.

Run through the frozen integration environment. Only newly created temporary
synthetic databases are accepted by the coordinator. A process deadline is an
observation censor, never a change to production budgets or the 750ms gate.
"""

from __future__ import annotations

# ruff: noqa: E402
import argparse
import asyncio
import hashlib
import json
import math
import os
import platform
import resource
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from collections import Counter
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from experiments.memory_lifecycle_m4b.storage_probe import measure
from experiments.memory_m4b4.performance.graph import expand
from experiments.memory_m4b4.performance.mixed import build, hydrate
from scripts.benchmark_memory_ranking_scale import application_digest


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".new")
    with temp.open("w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    temp.replace(path)


def manifest():
    paths = [
        *sorted((ROOT / "nianqing").glob("*.py")),
        *sorted(Path(__file__).parent.glob("*.py")),
        ROOT / "main.py",
        ROOT / "_conf_schema.json",
        ROOT / "pyproject.toml",
        ROOT / "uv.lock",
        ROOT / "scripts/benchmark_memory_candidates.py",
        ROOT / "scripts/benchmark_memory_ranking_scale.py",
        ROOT / "experiments/memory_lifecycle_m4b/storage_probe.py",
    ]
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def stats(rows, *, terminal_status="completed"):
    values = sorted(
        r["ms"] for r in rows if not r.get("right_censored") and r.get("ms") is not None
    )
    censored = sum(bool(r.get("right_censored")) for r in rows)
    # A failed/rejected completed response keeps its observed latency, with
    # availability separately reported. Censored samples never acquire a fake
    # duration or exact tail quantile.
    return {
        "samples": len(rows),
        "completed_samples": len(values),
        "right_censored": censored,
        "statuses": dict(Counter(r["status"] for r in rows)),
        "p50_ms": values[max(0, math.ceil(len(values) * 0.5) - 1)]
        if values and not censored and len(values) == len(rows)
        else None,
        "p95_ms": values[max(0, math.ceil(len(values) * 0.95) - 1)]
        if values and not censored and len(values) == len(rows)
        else None,
        "p99_ms": values[max(0, math.ceil(len(values) * 0.99) - 1)]
        if values and not censored and len(values) == len(rows)
        else None,
        "completed_max_ms": max(values) if values else None,
        "percentile_method": "nearest rank; exact quantiles withheld when any sample is right-censored",
        "observation_750ms": "NOT_MET_OR_UNAVAILABLE"
        if terminal_status != "completed"
        or not rows
        or censored
        or any(
            r["status"] != "available"
            or r.get("valid") is False
            or r.get("ownership_legal") is False
            or r.get("required_result_present") is False
            or r.get("ms", 1e9) > 750
            for r in rows
        )
        else "OBSERVED_WITHIN_750MS_NOT_PRODUCTION_QUALIFIED",
    }


def cases(meta):
    return [
        "m4b-wide",
        "m4b-slot",
        "m4b-sparse",
        "m4b-empty",
        "useful-sparse",
        "person",
        "history",
        "group-shared",
        "c3-progress",
        "typed-event",
        "typed-time",
    ]


def event(repo, owner=None, scope=None):
    identifier = "m4b4-observe-" + uuid4().hex
    assert repo.store._claim(
        identifier, scope or repo.ids["private"], owner or repo.ids["owner"], repo.run
    )
    return identifier


async def query(repo, meta, case, *, owner=None, scope=None):
    owner, scope = owner or repo.ids["owner"], scope or repo.ids["private"]
    if case in {"person", "c3-progress", "typed-event", "typed-time"}:
        ev = event(repo)
        options = {"request_event": ev, "run_id": repo.run}
        if case == "c3-progress":
            result = await repo.memory.episode(
                owner, scope, meta["structured"][0]["episode"], **options
            )
            returned = len(result.get("confirmed", []))
            needed = returned == 3 and result.get("current_state") == "result_reported"
        else:
            if case == "person":
                options["person_id"] = owner
            elif case == "typed-event":
                options["episode_ids"] = (meta["structured"][0]["episode"],)
            else:
                options.update(since="2026-11-01", until="2026-11-11")
            result = await repo.memory.candidates(owner, scope, "", **options)
            returned = len(result.get("items", []))
            needed = returned > 0
        repo.store._finish(ev, "generated", "synthetic_benchmark")
        return {
            "status": result["status"],
            "returned": returned,
            "required_result_present": needed,
            "metrics": result.get("metrics"),
            "entrypoint": "MemoryStore.episode"
            if case == "c3-progress"
            else "MemoryStore.candidates",
            "route": {
                "c3-progress": "explicit C3 progress",
                "person": "explicit person_id",
                "typed-event": "explicit episode_ids",
                "typed-time": "explicit since/until",
            }[case],
            "binding_hash": hashlib.sha256(
                json.dumps(result, sort_keys=True, default=str).encode()
            ).hexdigest(),
        }
    prompts = {
        "m4b-wide": "星港观测台",
        "m4b-slot": "咖啡",
        "m4b-sparse": "nqscale000100",
        "m4b-empty": "南极不存在的唱片",
        "useful-sparse": "nqscale000102",
        "person": "我叫什么名字",
        "history": "咖啡",
        "group-shared": "星港观测台",
    }
    if case == "group-shared":
        scope = repo.ids["group"]
    context = await repo.memory.prepare(
        owner, scope, prompts[case], turns=6 if case == "history" else 0, fuse=False
    )
    result = {
        "status": "available",
        "returned": len(context.memories),
        "history_messages": len(context.history),
        "binding_hash": hashlib.sha256(
            json.dumps(
                [context.memories, context.history, context.recall_state],
                sort_keys=True,
                default=str,
            ).encode()
        ).hexdigest(),
    }
    # prepare itself retains its original final context_valid. Extra recheck is
    # measured separately, outside the observed prepare latency.
    result["_context"] = context
    result["_scope"] = scope
    result["entrypoint"] = "MemoryStore.prepare"
    result["route"] = "legacy text / unchanged production SQL"
    if case == "useful-sparse":
        expected = meta["sparse_fixture"]
        matched = [
            m
            for m in context.memories
            if m["content"] == expected["content"]
            and (m["key"] == expected["key"] or m["key"].startswith(expected["key"] + ":fixture"))
            and context.recall_state["owner"] == owner
            and context.recall_state["scope"] == scope
            and any(
                binding[0] == m["id"] and binding[2] == scope
                for binding in context.recall_state["memories"].get(m["id"], [])
            )
        ]
        result["required_result_present"] = bool(matched)
        result["exact_sparse_matches"] = [m["id"] for m in matched]
        result["original_sparse_id_present"] = expected["id"] in result["exact_sparse_matches"]
    elif case == "m4b-empty":
        result["required_result_present"] = not context.memories
    elif case == "m4b-sparse":
        result["required_result_present"] = not context.memories
        result["negative_control"] = (
            "legacy token100 belongs to foreign actor in original corpus; expected empty"
        )
    elif case == "history":
        result["required_result_present"] = len(context.history) >= 8
    else:
        result["required_result_present"] = bool(context.memories)
    return result


async def timed(repo, meta, case, *, owner=None, scope=None):
    from nianqing.memory import MemoryContextChanged

    owner, scope = owner or repo.ids["owner"], scope or repo.ids["private"]
    cpu = resource.getrusage(resource.RUSAGE_SELF)
    started = time.perf_counter()
    try:
        row = await query(repo, meta, case, owner=owner, scope=scope)
    except MemoryContextChanged:
        row = {"status": "safe_rejected", "required_result_present": False}
    row["ms"] = (time.perf_counter() - started) * 1000
    now = resource.getrusage(resource.RUSAGE_SELF)
    row.update(
        cpu_user_ms=(now.ru_utime - cpu.ru_utime) * 1000,
        cpu_system_ms=(now.ru_stime - cpu.ru_stime) * 1000,
        peak_rss_kib=now.ru_maxrss,
        case=case,
        owner=owner,
        scope=scope,
    )
    context = row.pop("_context", None)
    scope = row.pop("_scope", None)
    if context is not None:
        started = time.perf_counter()
        row["valid"] = await repo.memory.context_valid(owner, scope, context)
        with repo.store._connect() as validation_conn:
            row["ownership_legal"] = all(
                validation_conn.execute(
                    "SELECT owner,scope FROM memories WHERE id=?", (item["id"],)
                ).fetchone()["owner"]
                == owner
                for item in context.memories
            )
        row["extra_final_check_ms"] = (time.perf_counter() - started) * 1000
    return row


async def validate_graphs(repo, meta):
    from nianqing.memory_recall import RecallView

    checks = []
    for graph in [meta["structured"][0], *meta.get("fixture_bulk", {}).get("sample_graphs", [])]:
        ev = event(repo)
        result = await repo.memory.episode(
            repo.ids["owner"],
            repo.ids["private"],
            graph["episode"],
            request_event=ev,
            run_id=repo.run,
        )
        repo.store._finish(ev, "generated", "synthetic_validation")
        link_event = event(repo)
        inspected_link = await repo.memory.episode_link(
            repo.ids["owner"],
            repo.ids["private"],
            graph["candidate"],
            request_event=link_event,
            run_id=repo.run,
        )
        repo.store._finish(link_event, "generated", "synthetic_validation")
        with repo.store._connect() as conn:
            view = RecallView(conn, repo.ids["owner"], repo.ids["private"], repo.memory.settings)
            summary_live = view.snapshot(graph["summary"]) is not None
            source_live = view.snapshot(graph["corrected"]) is not None
            deleted_absent = not conn.execute(
                "SELECT 1 FROM memories WHERE id=?", (graph["deleted"],)
            ).fetchone()
            other = RecallView(conn, repo.ids["other"], repo.ids["private"], repo.memory.settings)
            other_denied = other.snapshot(graph["summary"]) is None
            wrong_scope = RecallView(
                conn, repo.ids["owner"], "group:m4b4-unrelated", repo.memory.settings
            )
            wrong_scope_denied = wrong_scope.snapshot(graph["summary"]) is None
            history_admitted = view.dialogue(graph["dialogue_event"], False) is not None
            membership = inspected_link.get("item")
            typed_exact = bool(
                membership
                and membership["status"] == "confirmed"
                and membership["basis_valid"]
                and conn.execute(
                    "SELECT 1 FROM memory_associations WHERE source_revision=? AND target_revision=? AND relation_type='co_occurs' AND evidence_revision=? AND status='active'",
                    (
                        membership["episode_revision_id"],
                        membership["source_revision_id"],
                        membership["revision_id"],
                    ),
                ).fetchone()
            )
        check = {
            "block": graph.get("block", 0),
            "episode_status": result["status"],
            "stages": len(result.get("confirmed", [])),
            "state": result.get("current_state"),
            "summary_live": summary_live,
            "corrected_live": source_live,
            "deleted_absent": deleted_absent,
            "other_owner_denied": other_denied,
            "wrong_scope_denied": wrong_scope_denied,
            "cloned_D2_history_admitted": history_admitted,
            "cloned_D2_history_status": "available"
            if history_admitted
            else "safe_rejected_or_budget_exhausted_NOT_VERIFIED",
            "confirmed_membership_exact_active": typed_exact,
            "corrected_85_visible": any(
                "85分" in item.get("statement", "") for item in result.get("confirmed", [])
            ),
        }
        assert (
            check["episode_status"] == "available"
            and check["stages"] == 3
            and summary_live
            and source_live
            and deleted_absent
            and other_denied
            and wrong_scope_denied
            and typed_exact
            and check["corrected_85_visible"]
        ), check
        # Transaction rollback tampering disproves that a copied writer alone
        # grants admission. Original callback must reject lost provenance/source.
        with repo.store._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            head = conn.execute(
                "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?",
                (graph["summary"],),
            ).fetchone()[0]
            conn.execute("DELETE FROM memory_revision_provenance WHERE revision_id=?", (head,))
            view = RecallView(conn, repo.ids["owner"], repo.ids["private"], repo.memory.settings)
            check["missing_provenance_denied"] = view.snapshot(graph["summary"]) is None
            conn.rollback()
        assert check["missing_provenance_denied"]
        checks.append(check)
    return checks


async def worker(args):
    state = Path(args.state)
    path = Path(args.database)
    if args.worker == "build":
        started = time.perf_counter()
        repo, meta = await build(
            path, 1000, lambda value: save(state, {"status": "building", **value})
        )
        expand(repo, meta, args.size, lambda value: save(state, {"status": "building", **value}))
        with repo.store._connect() as sparse_conn:
            sparse = sparse_conn.execute(
                "SELECT id,key,content FROM memories WHERE key='noise:102' AND owner=? AND scope=?",
                (repo.ids["owner"], repo.ids["private"]),
            ).fetchone()
            assert sparse is not None
            meta["sparse_fixture"] = dict(sparse)
        meta["build_seconds"] = time.perf_counter() - started
        meta["graph_validation"] = await validate_graphs(repo, meta)
        meta["storage"] = measure(repo.store, integrity=True)
        meta["fingerprint_before_reads"] = application_digest(repo.store)
        # Refresh actual scaled distributions, not extrapolated template counts.
        with repo.store._connect() as conn:
            meta["distribution"] = {
                name: [list(r) for r in conn.execute(sql)]
                for name, sql in {
                    "owner_scope": "SELECT owner,scope,count(*) FROM memories GROUP BY owner,scope",
                    "primary_class": "SELECT primary_class,count(*) FROM memory_v2_meta GROUP BY primary_class",
                    "kind": "SELECT kind,count(*) FROM memories GROUP BY kind",
                    "writers": "SELECT writer,count(*) FROM memory_revision_provenance GROUP BY writer",
                    "source_kind": "SELECT source_kind,count(*) FROM memory_revision_provenance GROUP BY source_kind",
                    "relations": "SELECT relation_type,status,count(*) FROM memory_associations GROUP BY relation_type,status",
                    "revision_status": "SELECT status,count(*) FROM memory_revisions GROUP BY status",
                }.items()
            }
        usage = resource.getrusage(resource.RUSAGE_SELF)
        meta["build_process_cpu_user_seconds"] = usage.ru_utime
        meta["build_process_cpu_system_seconds"] = usage.ru_stime
        meta["peak_rss_kib"] = usage.ru_maxrss
        save(Path(args.metadata), meta)
        save(
            state,
            {
                "status": "completed",
                "build_seconds": meta["build_seconds"],
                "peak_rss_kib": meta["peak_rss_kib"],
            },
        )
        return
    meta = json.loads(Path(args.metadata).read_text())  # noqa: ASYNC240
    repo = hydrate(path, meta)
    from nianqing.memory import tokenize

    tokenize("预热分词")
    save(state, {"status": "started", "started_monotonic": time.monotonic()})
    if args.worker == "digest":
        save(state, {"status": "completed", "fingerprint": application_digest(repo.store)})
    elif args.worker == "query":
        if args.cold:
            fd = os.open(path, os.O_RDONLY)
            try:
                os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
            finally:
                os.close(fd)
        rows = []
        for n in range(args.repeats):
            save(
                state,
                {
                    "status": "started",
                    "phase": "request",
                    "started_monotonic": time.monotonic(),
                    "rows": rows,
                },
            )
            rows.append(
                {
                    "repeat": n,
                    "cache": "file_advisory_only"
                    if args.cold
                    else "process_first"
                    if n == 0
                    else "warm",
                    **await timed(repo, meta, args.case),
                }
            )
        save(state, {"status": "completed", "rows": rows})
    elif args.worker in {"concurrent", "concurrent-users"}:
        group_started = time.monotonic()
        rows = []
        save(
            state,
            {
                "status": "started",
                "phase": "concurrent_requests_started",
                "started_monotonic": group_started,
                "rows": rows,
            },
        )

        async def concurrent_one(index):
            owner = (
                repo.ids["owner"]
                if args.worker == "concurrent" or index == 0
                else f"qq:m4b4-actor-{index}"
            )
            row = await timed(repo, meta, "m4b-wide", owner=owner, scope=repo.ids["private"])
            row["concurrent_index"] = index
            rows.append(row)
            save(state, {"status": "started", "started_monotonic": group_started, "rows": rows})

        await asyncio.gather(*(concurrent_one(index) for index in range(4)))
        save(state, {"status": "completed", "rows": rows})
    elif args.worker == "lock":
        ready = threading.Event()

        def hold():
            with repo.store._connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                ready.set()
                time.sleep(0.05)
                conn.rollback()

        thread = threading.Thread(target=hold)
        thread.start()
        await asyncio.to_thread(ready.wait)
        row = await timed(repo, meta, "m4b-slot")
        await asyncio.to_thread(thread.join)
        save(state, {"status": "completed", "rows": [row], "held_write_transaction_ms": 50})
    elif args.worker == "writes":
        with repo.store._connect() as conn:
            target = conn.execute(
                "SELECT id FROM memories WHERE kind='knowledge' ORDER BY id LIMIT 1"
            ).fetchone()[0]
            rows = []
            for _n in range(args.repeats):
                conn.execute("SAVEPOINT trial")
                started = time.perf_counter()
                conn.execute("UPDATE memories SET tokens=tokens WHERE id=?", (target,))
                elapsed = (time.perf_counter() - started) * 1000
                conn.execute("ROLLBACK TO trial")
                conn.execute("RELEASE trial")
                rows.append({"status": "available", "ms": elapsed})
                save(
                    state,
                    {"status": "started", "started_monotonic": time.monotonic(), "rows": rows},
                )
        save(
            state,
            {
                "status": "completed",
                "rows": rows,
                "operation": "original FTS UPDATE trigger with SAVEPOINT rollback; not durable write throughput",
            },
        )

    elif args.worker == "business-write":
        from nianqing.memory import MemoryDraft

        copy_path = path.with_name("business-write-copy.sqlite3")
        started = time.perf_counter()
        with repo.store._connect() as source, sqlite3.connect(copy_path) as target:
            source.backup(target)
        copy_ms = (time.perf_counter() - started) * 1000
        write_repo = hydrate(copy_path, meta)
        rows = []
        for n in range(args.repeats):
            owner, scope = repo.ids["owner"], repo.ids["private"]
            context = await write_repo.memory.prepare(owner, scope, "", turns=0, fuse=False)
            capture_started = time.perf_counter()
            await write_repo.memory.capture_reads(owner, scope, context)
            capture_ms = (time.perf_counter() - capture_started) * 1000
            ev = event(write_repo)
            text = f"我记录一条明确独立的合成写入业务事件 {n}"
            started = time.perf_counter()
            success = await write_repo.memory.commit_turn(
                owner,
                scope,
                ev,
                text,
                "收到。",
                [
                    MemoryDraft(
                        kind="knowledge",
                        key=f"m4b4-business-write:{n}",
                        content=text,
                        evidence=text,
                    )
                ],
                context.epoch,
                turns=6,
                context=context,
            )
            elapsed = (time.perf_counter() - started) * 1000
            write_repo.store._finish(ev, "generated", "synthetic_business_write")
            rows.append(
                {
                    "status": "available" if success else "safe_rejected",
                    "ms": elapsed,
                    "capture_ms": capture_ms,
                    "required_result_present": success,
                }
            )
            save(state, {"status": "started", "started_monotonic": time.monotonic(), "rows": rows})
        save(
            state,
            {
                "status": "completed",
                "rows": rows,
                "consistent_database_copy_ms": copy_ms,
                "operation": "actual MemoryStore capture_reads/commit_turn on isolated SQLite backup; original measured database unchanged",
            },
        )


def accounting(result, mode, repeats):
    planned = (
        4
        if mode in {"concurrent", "concurrent-users"}
        else repeats
        if mode in {"query", "writes", "business-write"}
        else 1
    )
    rows = result.get("rows", [])
    completed = sum(row.get("ms") is not None and not row.get("right_censored") for row in rows)
    censored = sum(bool(row.get("right_censored")) for row in rows)
    failed = sum(row.get("ms") is None and not row.get("right_censored") for row in rows)
    started = min(planned, completed + censored + failed)
    if mode in {"build", "digest"}:
        started = 1
        completed = int(result["status"] == "completed")
        censored = int(result["status"] == "process_timeout")
        failed = started - completed - censored
    result["sampling"] = {
        "planned": planned,
        "started": started,
        "attempted": started,
        "completed": completed,
        "completed_reported": completed,
        "censored": censored,
        "failed": failed,
        "not_run": planned - started,
    }
    assert planned == completed + censored + failed + result["sampling"]["not_run"]
    return result


def child(args, mode, state, *, timeout, case=None, cold=False):
    repeats = 1 if cold else args.repeats
    cmd = [
        sys.executable,
        str(Path(__file__)),
        "--worker",
        mode,
        "--database",
        args.database,
        "--metadata",
        args.metadata,
        "--state",
        str(state),
        "--size",
        str(args.size),
        "--repeats",
        str(repeats),
    ]
    if case:
        cmd += ["--case", case]
    if cold:
        cmd += ["--cold"]
    log = state.with_suffix(".log")
    start = time.monotonic()
    with log.open("w") as output:
        process = subprocess.Popen(cmd, stdout=output, stderr=subprocess.STDOUT)
        latest = {}
        completed_checkpoint_seen = None
        while process.poll() is None:
            if state.exists():
                latest = json.loads(state.read_text())
            # Requests reset a deadline after each atomically saved completion.
            active = latest.get("started_monotonic", start)
            effective_timeout = timeout
            if latest.get("status") == "completed":
                if completed_checkpoint_seen is None:
                    completed_checkpoint_seen = time.monotonic()
                active = completed_checkpoint_seen
                effective_timeout = 10.0  # bounded interpreter shutdown, no new request
            if time.monotonic() - active > effective_timeout:
                observed = {}
                try:
                    fields = Path(f"/proc/{process.pid}/stat").read_text().split()
                    ticks = os.sysconf("SC_CLK_TCK")
                    observed["cpu_user_ms"] = int(fields[13]) / ticks * 1000
                    observed["cpu_system_ms"] = int(fields[14]) / ticks * 1000
                    status_lines = Path(f"/proc/{process.pid}/status").read_text().splitlines()
                    observed["peak_rss_kib"] = int(
                        next(line for line in status_lines if line.startswith("VmHWM:")).split()[1]
                    )
                except (OSError, ValueError, StopIteration):
                    pass
                process.kill()
                process.wait()
                row = {
                    "case": case or mode,
                    "status": "process_timeout",
                    "right_censored": True,
                    "operation_wall_lower_bound_ms": effective_timeout * 1000,
                    "ms": None,
                    "observed_process_resources_including_bootstrap": observed,
                }
                request_known_started = latest.get("phase") in {
                    "request",
                    "concurrent_requests_started",
                } or bool(latest.get("rows"))
                row["phase"] = (
                    "request_or_final_guard"
                    if request_known_started
                    else "bootstrap_or_outer_operation"
                )
                pending_rows = (
                    []
                    if mode in {"query", "concurrent", "concurrent-users"}
                    and not request_known_started
                    else [row]
                )
                planned_requests = (
                    4
                    if mode in {"concurrent", "concurrent-users"}
                    else repeats
                    if mode in {"query", "writes", "business-write"}
                    else 1
                )
                if (
                    len(latest.get("rows", [])) >= planned_requests
                    or latest.get("status") == "completed"
                ):
                    pending_rows = []
                    row["phase"] = "completed_checkpoint_shutdown"
                if mode in {"concurrent", "concurrent-users"} and request_known_started:
                    pending_rows = [
                        {
                            **row,
                            "concurrent_index": index,
                            "censoring_unit": "individual operation incomplete at group deadline",
                            "operation_wall_lower_bound_ms": None,
                        }
                        for index in range(4)
                        if index
                        not in {done["concurrent_index"] for done in latest.get("rows", [])}
                    ]
                return accounting(
                    {
                        "status": "process_timeout",
                        "rows": [*latest.get("rows", []), *pending_rows],
                        "last_checkpoint": latest,
                        "outer_timeout": row,
                        "request_started_known": request_known_started if mode == "query" else None,
                        "timeout_seconds": effective_timeout,
                        "wall_seconds": time.monotonic() - start,
                        "log": str(log),
                    },
                    mode,
                    repeats,
                )
            time.sleep(0.05)
    latest = json.loads(state.read_text()) if state.exists() else {}
    if process.returncode or latest.get("status") != "completed":
        planned = (
            4
            if mode in {"concurrent", "concurrent-users"}
            else repeats
            if mode in {"query", "writes", "business-write"}
            else 1
        )
        rows = latest.setdefault("rows", [])
        remaining = planned - len(rows)
        request_known_started = latest.get("phase") in {
            "request",
            "concurrent_requests_started",
        } or bool(rows)
        failure_count = (
            remaining
            if mode in {"concurrent", "concurrent-users"} and request_known_started
            else 0
            if mode in {"query", "concurrent", "concurrent-users"} and not request_known_started
            else min(1, remaining)
        )
        latest["failure_phase"] = (
            "request_or_final_guard" if request_known_started else "bootstrap_or_outer_operation"
        )
        for _index in range(failure_count):
            rows.append(
                {
                    "case": case or mode,
                    "status": "terminal_failure",
                    "ms": None,
                    "required_result_present": False,
                    "error_type": latest.get("error_type"),
                }
            )
        latest["terminal_failure"] = True
    return accounting(
        {
            **latest,
            "exit_code": process.returncode,
            "wall_seconds": time.monotonic() - start,
            "log": str(log),
            "status": latest.get("status", "failed")
            if process.returncode == 0
            else "worker_failed",
        },
        mode,
        repeats,
    )


def run(args):
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    if (output / "results.json").exists():
        raise ValueError(
            "Refusing to overwrite an existing raw result; choose a new output directory"
        )
    sources = manifest()
    report = {
        "status": "incomplete",
        "source_hashes": sources,
        "environment": {
            "python": sys.version,
            "sqlite": sqlite3.sqlite_version,
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            "cpu_max": Path("/sys/fs/cgroup/cpu.max").read_text().strip(),
            "memory_max": Path("/sys/fs/cgroup/memory.max").read_text().strip(),
        },
        "method": {
            "seed": 20261123,
            "observation_ms": 750,
            "query_timeout_seconds": args.query_timeout,
            "build_timeout_seconds": args.build_timeout,
            "production_sql": "unchanged original MemoryStore",
            "no_optimized_variants": True,
            "physical_cold_verified": False,
            "windows_verified": False,
            "ssd_verified": False,
            "repeats": args.repeats,
            "sampling": "fixed case order; process first and subsequent warm separately labelled; no latency trimming",
        },
        "scales": [],
    }
    save(output / "results.json", report)
    for size in args.sizes:
        with tempfile.TemporaryDirectory(prefix=f"m4b4-{size}-") as directory:
            args.database = str(Path(directory) / "synthetic.sqlite3")
            args.metadata = str(output / f"metadata-{size}.json")
            args.size = size
            scale = {"size": size, "status": "incomplete"}
            report["scales"].append(scale)
            scale["build"] = child(
                args, "build", output / f"build-{size}.json", timeout=args.build_timeout
            )
            save(output / "results.json", report)
            if scale["build"]["status"] != "completed":
                scale["status"] = "build_failed_or_censored"
                continue
            meta = json.loads(Path(args.metadata).read_text())
            scale["metadata_file"] = args.metadata
            scale["cases"] = {}
            for case in cases(meta):
                result = child(
                    args,
                    "query",
                    output / f"query-{size}-{case}.json",
                    timeout=args.query_timeout,
                    case=case,
                )
                scale["cases"][case] = {
                    **result,
                    "summary": stats(result.get("rows", []), terminal_status=result["status"]),
                }
                save(output / "results.json", report)
            all_rows = [row for result in scale["cases"].values() for row in result.get("rows", [])]
            all_terminal = (
                "completed"
                if all(result["status"] == "completed" for result in scale["cases"].values())
                else "incomplete"
            )
            scale["overall"] = stats(all_rows, terminal_status=all_terminal)
            scale["original_four"] = stats(
                [row for row in all_rows if row.get("case", "").startswith("m4b-")],
                terminal_status=all_terminal,
            )
            for mode, deadline in (
                ("concurrent", args.query_timeout * 4),
                ("concurrent-users", args.query_timeout * 4),
                ("lock", args.query_timeout),
                ("writes", args.query_timeout),
            ):
                scale[mode] = child(args, mode, output / f"{mode}-{size}.json", timeout=deadline)
                scale[mode]["summary"] = stats(
                    scale[mode].get("rows", []), terminal_status=scale[mode]["status"]
                )
                save(output / "results.json", report)
            scale["file_advisory_cold"] = child(
                args,
                "query",
                output / f"cold-{size}.json",
                timeout=args.query_timeout,
                case="m4b-wide",
                cold=True,
            )
            scale["file_advisory_cold"]["summary"] = stats(
                scale["file_advisory_cold"].get("rows", []),
                terminal_status=scale["file_advisory_cold"]["status"],
            )
            scale["digest_after"] = child(
                args, "digest", output / f"digest-{size}.json", timeout=args.build_timeout
            )
            scale["read_state_fingerprint_unchanged"] = (
                scale["digest_after"].get("fingerprint") == meta["fingerprint_before_reads"]
            )
            scale["business_write"] = child(
                args,
                "business-write",
                output / f"business-write-{size}.json",
                timeout=args.query_timeout,
            )
            scale["business_write"]["summary"] = stats(
                scale["business_write"].get("rows", []),
                terminal_status=scale["business_write"]["status"],
            )
            scale["status"] = "completed_with_explicit_failures"
            assert manifest() == sources, "Source changed during run"
            save(output / "results.json", report)
    report["status"] = "completed"
    report["source_hashes_unchanged"] = manifest() == sources
    save(output / "results.json", report)


def fail_checkpoint(path, exc):
    previous = json.loads(path.read_text()) if path.exists() else {}
    save(
        path,
        {
            **previous,
            "status": "failed",
            "error_type": type(exc).__name__,
            "error": str(exc),
            "traceback": traceback.format_exc(),
        },
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="experiments/memory_m4b4/performance/results/formal")
    parser.add_argument(
        "--sizes", nargs="+", type=int, default=[1000, 10000, 100000, 500000, 1000000]
    )
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--query-timeout", type=float, default=30)
    parser.add_argument("--build-timeout", type=float, default=1200)
    parser.add_argument(
        "--worker",
        choices=[
            "build",
            "query",
            "concurrent",
            "concurrent-users",
            "lock",
            "writes",
            "business-write",
            "digest",
        ],
    )
    parser.add_argument("--database")
    parser.add_argument("--metadata")
    parser.add_argument("--state")
    parser.add_argument("--size", type=int)
    parser.add_argument("--case")
    parser.add_argument("--cold", action="store_true")
    args = parser.parse_args()
    try:
        asyncio.run(worker(args)) if args.worker else run(args)
    except BaseException as exc:
        if args.worker and args.state:
            fail_checkpoint(Path(args.state), exc)
        raise


if __name__ == "__main__":
    main()
