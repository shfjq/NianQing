"""Fixed-seed Schema9 synthetic workload. No existing/user database is accepted.

Ordinary rows reuse the earlier corpus/capture technique. All structured C3,
summary, link decisions and privacy transitions invoke original MemoryStore APIs.
No class, provenance writer, or production SQL is rewritten.
"""

from __future__ import annotations

# ruff: noqa: E402
import random
import sys
import time
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from scripts.benchmark_memory_ranking_scale import corpus

SEED = 20261123


async def bundle(repo, number):
    owner, private = repo.ids["owner"], repo.ids["private"]
    prefix = f"mixed-{number}"
    a = await repo.put(
        {
            "alias": prefix + "-a",
            "kind": "knowledge",
            "key": prefix + "-a",
            "content": f"我记录星港观测台合成星图 {number}",
        }
    )
    b = await repo.put(
        {
            "alias": prefix + "-b",
            "kind": "knowledge",
            "key": prefix + "-b",
            "content": f"我记录星港观测台合成望远镜 {number}",
        }
    )
    assert await repo.memory.share(owner, private, a)
    summary = await repo.memory.summarize(owner, private, [a, b])
    assert summary
    shared = a
    # Real history and descendant invalidation; preserve a second live summary.
    c = await repo.put(
        {
            "alias": prefix + "-c",
            "kind": "knowledge",
            "key": prefix + "-c",
            "content": f"我保存星港观测台待纠正记录 {number}",
        }
    )
    d = await repo.put(
        {
            "alias": prefix + "-d",
            "kind": "knowledge",
            "key": prefix + "-d",
            "content": f"我保存星港观测台待撤销记录 {number}",
        }
    )
    doomed_summary = await repo.memory.summarize(owner, private, [c, d])
    event = repo.request()
    repo.finish(event)
    assert await repo.memory.correct(
        owner,
        private,
        c,
        f"我保存星港观测台已经纠正的记录 {number}",
        event,
        f"我保存星港观测台已经纠正的记录 {number}",
    )
    assert await repo.memory.revoke_source(owner, private, d)
    deleted = await repo.put(
        {
            "alias": prefix + "-delete",
            "key": prefix + "-delete",
            "content": f"我保存星港观测台待删除记录 {number}",
        }
    )
    assert await repo.memory.delete(owner, private, deleted)
    # Start, end, result, and an exact-step correction remain true C3 entries.
    event = repo.request()
    initial = await repo.memory.start_episode(
        owner,
        private,
        f"英语考试 {number}",
        "我准备参加英语考试",
        request_event=event,
        run_id=repo.run,
        when="2026-11-01",
    )
    repo.finish(event)
    episode = initial["episode_id"]
    for kind, statement, when in (
        ("end", "我的英语考试已经结束了", "2026-11-05"),
        ("result", "我的英语考试成绩公布了，得了90分", "2026-11-10"),
    ):
        event = repo.request()
        result = await repo.memory.append_episode(
            owner,
            private,
            episode,
            statement,
            request_event=event,
            run_id=repo.run,
            kind=kind,
            when=when,
        )
        repo.finish(event)
        assert result["status"] == "recorded", result
    event = repo.request()
    correction = await repo.memory.correct_episode_step(
        owner,
        private,
        episode,
        result["step_id"],
        "我之前记错了，我的考试成绩是85分",
        request_event=event,
        run_id=repo.run,
        kind="result",
        when="2026-11-10",
    )
    repo.finish(event)
    assert correction["status"] == "corrected", correction
    source = await repo.put(
        {
            "alias": prefix + "-link",
            "kind": "recent_event",
            "key": prefix + "-link",
            "content": f"我之前跟你说的那场英语考试已经结束了，合成批次{number}",
        }
    )
    event = repo.request()
    found = await repo.memory.episode_candidates(
        owner, private, source, request_event=event, run_id=repo.run, limit=5
    )
    repo.finish(event)
    # Many identical topics can legitimately exhaust candidate admission. Do not
    # forge links when that happens; record actual admission failure explicitly.
    candidate = next((item for item in found["items"] if item["episode_id"] == episode), None)
    link_status = found["status"]
    if candidate:
        event = repo.request()
        linked = await repo.memory.decide_episode_link(
            owner,
            private,
            candidate["candidate_id"],
            "confirm",
            f"我确认记忆 {source} 属于事件 {episode}",
            request_event=event,
            run_id=repo.run,
        )
        repo.finish(event)
        link_status = linked["status"]
    if number % 4 == 3:
        assert await repo.memory.share(owner, private, shared, revoke=True)
    with repo.store._connect() as conn:
        assert not conn.execute(
            "SELECT 1 FROM memories WHERE id IN (?,?)", (deleted, doomed_summary)
        ).fetchone()
    return {
        "episode": episode,
        "source": source,
        "shared": shared,
        "summary": summary,
        "corrected": c,
        "link_status": link_status,
        "candidate": candidate["candidate_id"] if candidate else None,
        "deleted": deleted,
        "revoked": d,
    }


def bulk(repo, count, *, offset=0, historical=False):
    """Earlier corpus's ordinary Schema9 insertion, expanded across actors/scopes.

    Historical changes use before_update/capture exactly as M4-B enrichment did;
    no metadata class/time or provenance is relabelled. This bulk portion is a
    synthetic generator, not a claim that the full user writer was exercised.
    """
    from nianqing.memory import tokenize
    from nianqing.memory_versions import before_update, capture

    rng = random.Random(SEED + 100000 + offset)
    at = "2026-10-01T00:00:00+00:00"
    with repo.store._connect() as conn:
        for actor in range(4):
            conn.execute(
                "INSERT OR IGNORE INTO persons VALUES(?,?)", (f"qq:m4b4-actor-{actor}", at)
            )
        for n in range(offset, offset + count):
            identifier = UUID(int=rng.getrandbits(128), version=4).hex
            actor = n % 4
            owner = repo.ids["owner"] if actor == 0 else f"qq:m4b4-actor-{actor}"
            scope = repo.ids["private"] if n % 5 < 3 else f"group:m4b4-room-{n % 3}"
            content = f"我记录星港观测台天文观测编号 nqmixed{n:07d} {rng.getrandbits(48):012x}"
            event = f"m4b4-source-{n:07d}"
            conn.execute(
                "INSERT INTO events VALUES(?,?,?,?,?,?,?)",
                (event, scope, owner, "generated", at, at, repo.run),
            )
            conn.execute(
                "INSERT INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    identifier,
                    owner,
                    scope,
                    scope,
                    "knowledge",
                    f"m4b4-noise:{n}",
                    content,
                    content,
                    event,
                    0.8,
                    "reported",
                    at,
                    at,
                    tokenize(content),
                ),
            )
            capture(conn, identifier, writer="memory.commit_turn", source_kind="user_direct")
            if historical:
                new_event = event + "-update"
                changed = content + "；这是一条明确合成状态变化。"
                conn.execute(
                    "INSERT INTO events VALUES(?,?,?,?,?,?,?)",
                    (new_event, scope, owner, "generated", at, at, repo.run),
                )
                before_update(conn, identifier)
                conn.execute(
                    "UPDATE memories SET content=?,evidence=?,source_event=?,tokens=? WHERE id=?",
                    (changed, changed, new_event, tokenize(changed), identifier),
                )
                capture(
                    conn,
                    identifier,
                    writer="memory.commit_turn",
                    source_kind="user_direct",
                    write_kind="update",
                    change_kind="temporal_update",
                )


async def build(path, size, progress=None):
    if path.exists():
        raise ValueError("Only a fresh synthetic path is accepted")
    started = time.perf_counter()
    # Reuse exact older source/failed-source/C3/person/preference fixture.
    repo = await corpus(path, min(size, 256), SEED)
    bundles = min(32, max(2, size // 64))
    structured = []
    for n in range(bundles):
        structured.append(await bundle(repo, n))
        if progress:
            progress({"phase": "structured", "bundles_completed": n + 1})
    # Real multi-actor/group statements and dialogues, outside timed reads.
    for n in range(3):
        await repo.put(
            {
                "alias": f"group-{n}",
                "scope": "group" if n == 0 else "other_group",
                "key": f"group-note:{n}",
                "content": f"我记录星港观测台群聊分组 {n}",
            }
        )
    for n in range(4):
        event = repo.request()
        context = await repo.memory.prepare(
            repo.ids["owner"], repo.ids["private"], "咖啡", turns=2, fuse=False
        )
        await repo.memory.capture_reads(repo.ids["owner"], repo.ids["private"], context)
        assert await repo.memory.commit_turn(
            repo.ids["owner"],
            repo.ids["private"],
            event,
            f"合成近况{n}",
            "收到。",
            [],
            context.epoch,
            turns=6,
            context=context,
        )
        repo.finish(event)
    with repo.store._connect() as conn:
        current = conn.execute("SELECT count(*) FROM memories").fetchone()[0]
    histories = min(size // 100, max(0, size - current))
    bulk(repo, histories, historical=True)
    if progress:
        progress({"phase": "historical", "historical_ordinary_rows": histories})
    remaining = max(0, size - current - histories)
    for offset in range(0, remaining, 10000):
        bulk(repo, min(10000, remaining - offset), offset=histories + offset)
        if progress:
            progress(
                {
                    "phase": "ordinary",
                    "ordinary_rows_completed": histories + min(remaining, offset + 10000),
                }
            )
    with repo.store._connect() as conn:
        assert conn.execute("SELECT count(*) FROM memories").fetchone()[0] == size
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        counts = {
            name: conn.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
            for name in (
                "memories",
                "memory_revisions",
                "memory_associations",
                "memory_links",
                "memory_fts",
            )
        }
        grouped = {
            name: [list(r) for r in conn.execute(sql)]
            for name, sql in {
                "owner_scope": "SELECT owner,scope,count(*) FROM memories GROUP BY owner,scope",
                "primary_class": "SELECT primary_class,count(*) FROM memory_v2_meta GROUP BY primary_class",
                "kind": "SELECT kind,count(*) FROM memories GROUP BY kind",
                "writers": "SELECT writer,count(*) FROM memory_revision_provenance GROUP BY writer",
                "relations": "SELECT relation_type,status,count(*) FROM memory_associations GROUP BY relation_type,status",
                "revision_status": "SELECT status,count(*) FROM memory_revisions GROUP BY status",
            }.items()
        }
    return repo, {
        "size": size,
        "seed": SEED,
        "run": repo.run,
        "ids": repo.ids,
        "aliases": repo.aliases,
        "structured": structured,
        "bundle_count": bundles,
        "ordinary_historical_rows": histories,
        "counts": counts,
        "distribution": grouped,
        "build_seconds": time.perf_counter() - started,
    }


def hydrate(path, metadata):
    from nianqing.memory import MemoryStore
    from nianqing.storage import Storage
    from scripts.benchmark_memory_candidates import Repository

    repo = Repository.__new__(Repository)
    repo.store = Storage(path)
    repo.memory = MemoryStore(repo.store)
    repo.run, repo.ids, repo.aliases = metadata["run"], metadata["ids"], metadata["aliases"]
    repo.probe = None
    return repo
