"""M4-B3 queue closure against real synthetic Schema9 and existing task ledger."""

import asyncio
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from test_activity import OWNER as ACTOR
from test_activity import PRIVATE as SCENE
from test_activity import runtime as runtime
from test_claim_evidence import GROUP, OWNER, PRIVATE, Repository, finish
from test_dialogue_reads import commit
from test_episode_links import decide, setup_link
from test_memory_candidates import about
from test_memory_context import prepare as compact_prepare

from nianqing import queued_reads
from nianqing.activity import ActivityProposal
from nianqing.config import Settings


@pytest.fixture
async def repo(tmp_path):
    r = Repository(tmp_path / "m4b3-queued.sqlite3")
    r.memory.settings = Settings()
    return r


def bind(repo, context=None, *, owner=OWNER, scope=PRIVATE, contexts=None, evidence=()):
    with repo.store._connect() as c:
        c.execute("BEGIN IMMEDIATE")
        cap = queued_reads.bind(
            c,
            owner,
            scope,
            contexts=contexts if contexts is not None else [context],
            evidence=evidence,
            settings=repo.memory.settings,
        )
        c.rollback()
    # The durable envelope survives ordinary JSON serialization, not object identity.
    return json.loads(json.dumps({queued_reads.KEY: cap}))


def valid(repo, payload, *, owner=OWNER, scope=PRIVATE):
    with repo.store._connect() as c:
        c.execute("BEGIN")
        return queued_reads.validate(c, owner, scope, payload, repo.memory.settings)


async def person_context(repo):
    mid = await repo.put("person", "我和小林一起研究山茶", key="friend", kind="relationship")
    about(repo, mid, person="qq:synthetic-person")
    return mid, await compact_prepare(repo, "山茶", turns=0)


async def test_compact_queue_keeps_exact_source_versions_and_body_free_manifest(repo):
    mid, context = await person_context(repo)
    payload = bind(repo, context)
    cap = payload[queued_reads.KEY]
    assert cap["format"] == 2 and cap["contexts"][0]["kind"] == "compact"
    assert cap["contexts"][0]["context_v1"] == context.retrieval["context_manifest"]
    assert cap["contexts"][0]["association_guards"]
    refs = queued_reads.refs(payload)
    assert refs["known"] and mid in refs["memory_ids"] and refs["association_ids"]
    assert refs["revision_ids"] == {r[1] for r in cap["memories"]}
    encoded = json.dumps(cap, ensure_ascii=False)
    assert "我和小林一起研究山茶" not in encoded
    assert "memory_prompt" not in encoded and "projection" not in encoded
    assert valid(repo, payload)


@pytest.mark.parametrize("change", ["withdraw", "remove", "new_person"])
async def test_about_person_change_blocks_queued_execution(repo, change):
    mid, context = await person_context(repo)
    payload = bind(repo, context)
    if change == "new_person":
        about(repo, mid, person="qq:new-trusted-person")
    else:
        with repo.store._connect() as c:
            if change == "withdraw":
                c.execute(
                    "UPDATE memory_associations SET status='withdrawn' WHERE relation_type='about_person'"
                )
            else:
                c.execute("DELETE FROM memory_associations WHERE relation_type='about_person'")
    assert not await repo.memory.context_valid(OWNER, PRIVATE, context)
    assert not valid(repo, payload)


@pytest.mark.parametrize("change", ["source_failed", "superseded", "delete", "unshare"])
async def test_queue_rechecks_source_revision_and_permission(repo, change):
    mid, context = await person_context(repo)
    payload = bind(repo, context)
    if change == "delete":
        assert await repo.memory.delete(OWNER, PRIVATE, mid)
    elif change == "unshare":
        # Changing the actual scope invalidates frozen exact source ACLs, not just IDs.
        with repo.store._connect() as c:
            c.execute("UPDATE memories SET scope=? WHERE id=?", (GROUP, mid))
    else:
        with repo.store._connect() as c:
            if change == "source_failed":
                c.execute("UPDATE events SET status='model_failed' WHERE id='person'")
            else:
                c.execute(
                    "UPDATE memory_revisions SET status='superseded' WHERE id=(SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?)",
                    (mid,),
                )
    assert not valid(repo, payload)
    assert not valid(repo, payload, owner="qq:unrelated")
    assert not valid(repo, payload, scope=GROUP)


async def test_raw_event_membership_edge_withdrawal_does_not_hide_in_link_memory(repo):
    episode, mid, item = await setup_link(repo)
    assert (await decide(repo, item))["status"] == "confirmed"
    context = await compact_prepare(repo, "事件 " + episode["episode_id"], turns=0, chars=12000)
    payload = bind(repo, context)
    cap = payload[queued_reads.KEY]
    assert any(g[2] == "co_occurs" for g in cap["contexts"][0]["association_guards"])
    assert valid(repo, payload)
    with repo.store._connect() as c:
        c.execute(
            "UPDATE memory_associations SET status='withdrawn' WHERE relation_type='co_occurs'"
        )
    assert not valid(repo, payload)


async def test_formal_event_link_withdrawal_invalidates_queue(repo):
    episode, _, item = await setup_link(repo)
    assert (await decide(repo, item))["status"] == "confirmed"
    context = await compact_prepare(repo, "事件 " + episode["episode_id"], turns=0, chars=12000)
    payload = bind(repo, context)
    assert valid(repo, payload)
    assert (await decide(repo, item, "withdraw", identifier="withdraw-link"))[
        "status"
    ] == "withdrawn"
    assert not valid(repo, payload)


async def test_binding_refuses_stale_projection_instead_of_resigning_associations(repo):
    _, context = await person_context(repo)
    with repo.store._connect() as c:
        c.execute(
            "UPDATE memory_associations SET status='withdrawn' WHERE relation_type='about_person'"
        )
    with pytest.raises(ValueError, match="evidence changed"):
        bind(repo, context)


async def test_multiple_contexts_and_explicit_evidence_keep_individual_manifests(repo):
    a = await repo.put("tea", "我喜欢紫晶山茶", key="tea")
    b = await repo.put("stone", "我收藏蓝色石头", key="stone")
    first = await compact_prepare(repo, "山茶", event="first", turns=0)
    second = await compact_prepare(repo, "石头", event="second", turns=0)
    payload = bind(repo, contexts=[first, second], evidence=[a, b])
    assert len(payload[queued_reads.KEY]["contexts"]) == 2
    assert valid(repo, payload)


@pytest.mark.parametrize(
    "mutation", ["drop_contexts", "drop_manifest", "drop_read", "wrong_actor", "wrong_scope"]
)
async def test_missing_or_inconsistent_v2_metadata_is_rejected(repo, mutation):
    _, context = await person_context(repo)
    payload = bind(repo, context)
    cap = payload[queued_reads.KEY]
    if mutation == "drop_contexts":
        cap.pop("contexts")
    elif mutation == "drop_manifest":
        cap["contexts"][0].pop("context_v1")
    elif mutation == "drop_read":
        cap["contexts"][0]["memories"] = []
    elif mutation == "wrong_actor":
        cap["owner"] = "qq:someone-else"
    else:
        cap["scope"] = GROUP
    assert not valid(repo, payload)
    if mutation in {"drop_contexts", "drop_manifest", "drop_read"}:
        assert not queued_reads.refs(payload)["known"]


async def test_v1_contextual_is_unknown_but_old_literal_keeps_original_checks(repo):
    mid, context = await person_context(repo)
    old = bind(repo, context)
    old[queued_reads.KEY]["format"] = 1
    old[queued_reads.KEY].pop("contexts")
    assert not valid(repo, old)
    assert not queued_reads.refs(old)["known"]
    # Do not destroy known metadata: it still participates in precise private cleanup.
    assert mid in queued_reads.refs(old)["memory_ids"]
    literal = bind(repo, contexts=[], evidence=[mid])
    literal[queued_reads.KEY]["format"] = 1
    literal[queued_reads.KEY].pop("contexts")
    assert valid(repo, literal)
    with repo.store._connect() as c:
        c.execute("UPDATE events SET status='failed' WHERE id='person'")
    assert not valid(repo, literal)


async def test_history_without_new_memory_keeps_its_upstream_queue_dependencies(repo):
    tea = await repo.put("tea", "我喜欢紫晶山茶", key="tea")
    context = await compact_prepare(repo, "山茶", event="quoted", turns=2)
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    assert await commit(repo, "quoted", context, reply="你喜欢紫晶山茶。")
    finish(repo, "quoted")
    later = await compact_prepare(repo, "事件 历史 山茶", event="later", turns=6)
    payload = bind(repo, later)
    assert any(r[0] == "quoted" for r in payload[queued_reads.KEY]["history"])
    assert valid(repo, payload)
    with repo.store._connect() as c:
        c.execute("UPDATE events SET status='failed' WHERE id='tea'")
    assert not valid(repo, payload)
    assert tea in queued_reads.refs(payload)["memory_ids"]


async def queued_activity(runtime, *, future=False):
    event, memories = await runtime.seed()
    repo = SimpleNamespace(
        store=runtime.chat.store, memory=runtime.chat.memory, run=runtime.chat.run_id
    )
    mid = memories[0]["id"]
    revision = runtime.rows(
        "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?", (mid,)
    )[0]["current_revision_id"]
    about(repo, mid, person="qq:queue-contact", revision=revision)
    context = await compact_prepare(
        repo, "天文学", event="compact-source", owner=ACTOR, scope=SCENE, turns=0
    )
    proposal = ActivityProposal(
        kind="review",
        reason="只回顾授权的合成输入。",
        evidence_ids=[mid],
    )
    identifier = await runtime.chat.activity.enqueue(
        ACTOR,
        SCENE,
        proposal,
        source_event=event,
        read_context=context,
        due_at=runtime.now + timedelta(minutes=10) if future else None,
    )
    runtime.chat.store._finish("compact-source", "generated", "synthetic_task_bound")
    return identifier, mid


async def test_real_queue_restart_preserves_metadata_and_valid_task(runtime):
    task, _ = await queued_activity(runtime, future=True)
    original = runtime.rows("SELECT payload FROM activities WHERE id=?", (task,))[0]["payload"]
    await runtime.chat.close()
    await runtime.start()
    assert (
        runtime.rows("SELECT payload FROM activities WHERE id=?", (task,))[0]["payload"] == original
    )
    with runtime.chat.store._connect() as c:
        c.execute("BEGIN")
        assert queued_reads.validate(c, ACTOR, SCENE, original, runtime.chat.settings)
    runtime.advance(minutes=10)
    assert (await runtime.chat.activity._execute(task))["status"] == "completed"


async def test_real_queue_cancel_never_runs_compact_context(runtime):
    task, _ = await queued_activity(runtime)
    before = runtime.rows("SELECT * FROM social_events"), runtime.rows("SELECT * FROM persona")
    assert await runtime.chat.activity.cancel(task, ACTOR, SCENE)
    assert (await runtime.chat.activity._execute(task))["status"] == "deferred"
    assert (
        runtime.rows("SELECT * FROM social_events"),
        runtime.rows("SELECT * FROM persona"),
    ) == before
    assert not runtime.rows("SELECT * FROM memories WHERE key=?", ("activity:" + task,))


async def test_concurrent_execution_of_same_valid_context_uses_existing_task_claim(runtime):
    task, _ = await queued_activity(runtime)
    results = await asyncio.gather(*(runtime.chat.activity._execute(task) for _ in range(4)))
    assert sum(r["status"] == "completed" for r in results) == 1
    assert len(runtime.rows("SELECT * FROM memories WHERE key=?", ("activity:" + task,))) == 1


async def test_queue_privacy_cleanup_reaches_context_guard_and_original_inputs(runtime):
    task, mid = await queued_activity(runtime)
    assert await runtime.chat.memory.delete(ACTOR, SCENE, mid)
    row = runtime.rows("SELECT status,payload,result FROM activities WHERE id=?", (task,))[0]
    assert row["status"] == "cancelled" and row["payload"] == "{}"
    assert json.loads(row["result"])["status"] == "redacted"
    assert (await runtime.chat.activity._execute(task))["status"] == "deferred"


async def test_association_revoked_after_claim_prevents_internal_effect(runtime, monkeypatch):
    task, mid = await queued_activity(runtime)
    original = runtime.chat.activity._perform

    async def withdraw_then_perform(*args):
        with runtime.chat.store._connect() as c:
            c.execute(
                "UPDATE memory_associations SET status='withdrawn' WHERE relation_type='about_person' AND source_revision=(SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?)",
                (mid,),
            )
        return await original(*args)

    monkeypatch.setattr(runtime.chat.activity, "_perform", withdraw_then_perform)
    before = runtime.rows("SELECT * FROM social_events"), runtime.rows("SELECT * FROM persona")
    result = await runtime.chat.activity._execute(task)
    assert result["status"] == "failed"
    assert not runtime.rows("SELECT * FROM memories WHERE key=?", ("activity:" + task,))
    assert (
        runtime.rows("SELECT * FROM social_events"),
        runtime.rows("SELECT * FROM persona"),
    ) == before


async def test_bind_failure_rolls_back_actual_enqueue_transaction(runtime, monkeypatch):
    await runtime.seed()
    original = queued_reads.bind

    def fail_after_freeze(*args, **kwargs):
        original(*args, **kwargs)
        raise ValueError("synthetic receipt persistence failure")

    before = runtime.rows("SELECT * FROM activities")
    monkeypatch.setattr(queued_reads, "bind", fail_after_freeze)
    with pytest.raises(ValueError, match="synthetic receipt persistence failure"):
        await runtime.chat.activity.enqueue(
            ACTOR, SCENE, ActivityProposal(kind="review", reason="合成事务故障。")
        )
    assert runtime.rows("SELECT * FROM activities") == before


async def test_new_unused_summary_does_not_invalidate_its_inputs_queued_task(repo):
    first = await repo.put("a", "我保存山茶观察记录", key="a")
    second = await repo.put("b", "我保存山茶补充记录", key="b")
    context = await compact_prepare(repo, "山茶", turns=0)
    payload = bind(repo, context)
    assert valid(repo, payload)
    summary = await repo.memory.summarize(OWNER, PRIVATE, [first, second])
    assert summary
    assert valid(repo, payload)
    assert summary not in queued_reads.refs(payload)["memory_ids"]


async def test_association_guard_budget_exhaustion_refuses_new_binding_without_truncation(repo):
    mid = await repo.put("leaf", "我保存山茶观察记录", key="leaf")
    revision = repo.revisions(mid)[-1]["id"]
    with repo.store._connect() as c:
        c.execute(
            "INSERT INTO persons VALUES(?,?)", ("qq:large-domain", "2026-11-23T00:00:00+00:00")
        )
        c.executemany(
            "INSERT INTO memory_associations(id,source_revision,relation_type,target_person,evidence_revision,status) VALUES(?,?,'about_person',?,?,'active')",
            [
                (f"guard-{n:04}", revision, "qq:large-domain", revision)
                for n in range(queued_reads.MAX_CONTEXT_ASSOCIATIONS + 1)
            ],
        )
    context = await repo.memory.prepare(OWNER, PRIVATE, "山茶", turns=0, fuse=False)
    assert context.memories
    with pytest.raises(ValueError, match="guard budget exceeded"):
        bind(repo, context)
    assert len(repo.rows("memory_associations")) == queued_reads.MAX_CONTEXT_ASSOCIATIONS + 1


@pytest.mark.parametrize(
    "fault", ["not_list", "missing_field", "unknown_status", "foreign_revision", "duplicate"]
)
async def test_malformed_association_guards_are_unknown_and_never_execute(repo, fault):
    _, context = await person_context(repo)
    payload = bind(repo, context)
    decl = payload[queued_reads.KEY]["contexts"][0]
    if fault == "not_list":
        decl["association_guards"] = "unknown"
    elif fault == "missing_field":
        decl["association_guards"][0].pop()
    elif fault == "unknown_status":
        decl["association_guards"][0][-1] = "guessed"
    elif fault == "foreign_revision":
        decl["association_guards"][0][1] = "unknown-version"
    else:
        decl["association_guards"].append(list(decl["association_guards"][0]))
    assert not valid(repo, payload)
    assert not queued_reads.refs(payload)["known"]


async def test_legacy_context_cannot_borrow_another_contexts_historical_permission(repo):
    repo.memory.settings = Settings(memory_fusion_max_chars=12000)
    mid = await repo.put("past", "我喜欢红茶", key="preference:饮品")
    assert await repo.put("present", "我现在喜欢绿茶", key="preference:饮品") == mid
    context = await compact_prepare(repo, "以前喜欢红茶的历史", turns=0)
    payload = bind(repo, context)
    assert payload[queued_reads.KEY]["contexts"][0]["context_v1"]["historical"]
    assert valid(repo, payload)
    # Adversarial metadata: one legacy declaration cannot use another compact
    # declaration as permission to reinterpret its own stale current inputs.
    copied = json.loads(json.dumps(payload[queued_reads.KEY]["contexts"][0]))
    copied["kind"] = "legacy"
    copied["context_v1"] = None
    payload[queued_reads.KEY]["contexts"].append(copied)
    assert not valid(repo, payload)
