"""M3-C source-bound synthetic contexts. No real Provider, QQ or user data."""

import asyncio
import hashlib
import json
import sqlite3

import pytest
from test_claim_evidence import GROUP, OWNER, PRIVATE, Repository, finish, request
from test_dialogue_reads import commit, rows
from test_episode_links import decide, setup_link
from test_episode_memory import append, head, start

from nianqing.config import Settings
from nianqing.context_codec import decode, dumps, encode
from nianqing.memory import MemoryContextChanged, MemoryStore
from nianqing.memory_context import HEADER, needs_for


def document(context):
    assert context.retrieval.get("assembly") == "m3c_v1", context.retrieval
    return decode(json.loads(context.memory_prompt[len(HEADER) :]))


async def prepare(repo, text="山茶", *, event="query", owner=OWNER, scope=PRIVATE, **kwargs):
    request(repo, event, owner=owner, scope=scope)
    return await repo.memory.prepare(
        owner,
        scope,
        text,
        request_event=event,
        run_id=repo.run,
        fuse=True,
        compact=True,
        **kwargs,
    )


@pytest.fixture
def repo(tmp_path):
    result = Repository(tmp_path / "context.sqlite3")
    result.memory.settings = Settings()
    return result


@pytest.mark.parametrize(
    "value",
    [
        None,
        [],
        {},
        [0, 1, 2],
        {"否定": "没有答应", "时间": None},
        [
            {"text": "相同正文与准确版本身份不能因重复引用而提升可信度。", "pending": True}
            for _ in range(30)
        ],
    ],
)
def test_codec_round_trip_preserves_arbitrary_json(value):
    packed = encode(value)
    assert decode(packed) == value
    assert len(dumps(packed)) <= len(dumps({"codec": "nq-context/raw1", "data": value}))


@pytest.mark.parametrize(
    "bad",
    [
        {"codec": "future", "data": []},
        {"codec": "nq-context/1", "schemas": [], "strings": [], "data": [2, -1]},
        {"codec": "nq-context/1", "schemas": [["x", "x"]], "strings": [], "data": [0, 0, 1, 2]},
        {"codec": "nq-context/1", "schemas": [["x"]], "strings": [], "data": [0, True, 1]},
    ],
)
def test_codec_rejects_ambiguous_or_unknown_format(bad):
    with pytest.raises(ValueError):
        decode(bad)


@pytest.mark.parametrize(
    "query,need",
    [
        ("现在住哪里", "current"),
        ("个人资料", "person"),
        ("朋友的帮助", "relationship"),
        ("考试的进展", "event"),
        ("以前的变化", "history"),
        ("喜欢什么饮品", "preference"),
        ("我们的约定", "promise"),
        ("未解决问题", "unresolved"),
        ("观点改变", "opinion"),
        ("两个结果到底是否冲突", "uncertainty"),
    ],
)
def test_demand_identification_is_rules_not_fact_inference(query, need):
    assert need in needs_for(query)


@pytest.mark.parametrize("rank", [False, True])
async def test_exact_fact_and_receipt_survive_compression(repo, rank):
    mid = await repo.put("tea", "我喜欢紫晶山茶", key="tea")
    context = await prepare(repo, "紫晶山茶", rank=rank)
    doc = document(context)
    assert any(p["content"].get("text") == "我喜欢紫晶山茶" for p in doc["parts"])
    assert {s["memory_id"] for s in doc["sources"]} == {mid}
    assert doc["sources"][0]["revision_id"] == head(repo, mid)
    assert doc["sources"][0]["source_event"] == "tea"
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    assert await commit(repo, "query", context)
    assert {r["memory_id"] for r in rows(repo, "dialogue_memory_reads", "query")} == {mid}
    receipt = rows(repo, "dialogue_read_receipts", "query")[0]
    assert receipt["status"] == "recorded"
    assert any("context_v1" in x for x in json.loads(receipt["coverage"]) if isinstance(x, dict))


async def test_no_match_no_filler_and_defaults_remain_off(repo):
    await repo.put("irrelevant", "我记录星空的观测安排", key="astronomy")
    context = await prepare(repo, "紫晶山茶")
    assert document(context)["parts"] == []
    assert context.history == []
    default = await repo.memory.prepare(OWNER, PRIVATE, "星空", compact=True)
    assert default.retrieval["status"] == "legacy"
    assert repo.memory.settings.memory_fusion_enabled is False


async def test_full_negative_clause_is_never_clipped_into_a_promise(repo):
    text = "我收藏紫晶山茶资料，" + "这里写着完整观察，" * 30 + "但我没有承诺购买，也没有答应付款。"
    await repo.put("long", text, key="promise")
    context = await prepare(repo, "紫晶山茶的承诺", limit=10)
    parts = document(context)["parts"]
    if parts:
        assert any(p["content"].get("text") == text for p in parts)
    assert all(
        p["content"].get("text") is None or p["content"]["text"].endswith("没有答应付款。")
        for p in parts
    )


@pytest.mark.parametrize("maximum", [256, 512, 1200, 4000])
async def test_hard_character_limits_and_explicit_omission(repo, maximum):
    repo.memory.settings = Settings(memory_fusion_max_chars=maximum)
    for n in range(8):
        await repo.put(
            f"source-{n}",
            f"我记录紫晶山茶的第{n}个不同安排，" + "需要完整保留，" * 20,
            key=f"note-{n}",
        )
    context = await prepare(repo, "紫晶山茶", limit=20)
    assert len(context.memory_prompt) <= maximum
    if context.retrieval.get("assembly"):
        metrics = context.retrieval["metrics"]
        assert metrics["round_trip_equal"]
        assert sum(metrics["section_allocations"].values()) <= maximum
        assert document(context)["truncated"]
        await repo.memory.capture_reads(OWNER, PRIVATE, context)
        disclosed = {s["memory_id"] for s in document(context)["sources"]}
        assert {r[0] for r in context.read_receipt.memories} == disclosed


@pytest.mark.parametrize("rank", [False, True])
async def test_event_progress_conflict_and_unknown_time_remain_atomic(repo, rank):
    repo.memory.settings = Settings(memory_fusion_max_chars=12000)
    event = await start(repo, topic="英语考试", when="2026-11-01")
    end = await append(repo, event["episode_id"], "end", "我参加的考试已经结束了", kind="end")
    score = await append(
        repo, event["episode_id"], "score", "我的考试成绩是90分", kind="result", when="2026-11-05"
    )
    alternative = await append(
        repo,
        event["episode_id"],
        "alternative",
        "我的考试成绩是70分",
        kind="result",
        when="2026-11-05",
    )
    context = await prepare(repo, f"事件 {event['episode_id']}", rank=rank)
    doc = document(context)
    assert doc["parts"], context.retrieval
    part = next(p["content"] for p in doc["parts"] if p["section"] == "events")
    assert part["progress"]["result_status"] == "conflict"
    assert part["progress"]["conflicts"][0]["values"] == ["70", "90"]
    assert part["causes"] == part["consequences"] == "unknown"
    unknown = next(e for e in part["progress"]["entries"] if e["id"] == end["step_id"])
    assert unknown["event_time"]["value"] is None
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    seen = {r[0] for r in context.read_receipt.memories}
    assert {event["episode_id"], event["step_id"], score["step_id"], alternative["step_id"]} <= seen


async def test_exact_membership_revision_is_a_disclosed_dependency(repo):
    repo.memory.settings = Settings(memory_fusion_max_chars=12000)
    episode, source, link = await setup_link(repo)
    assert (await decide(repo, link))["status"] == "confirmed"
    context = await prepare(repo, f"事件 {episode['episode_id']}")
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    assert link["candidate_id"] in {r[0] for r in context.read_receipt.memories}
    assert source in {r[0] for r in context.read_receipt.memories}


@pytest.mark.parametrize("change", ["source", "version", "permission", "tamper"])
async def test_context_changes_abort_instead_of_submitting_old_compression(repo, change):
    mid = await repo.put("tea", "我喜欢紫晶山茶", key="tea")
    context = await prepare(repo, "紫晶山茶")
    if change == "source":
        with repo.store._connect() as conn:
            conn.execute("UPDATE events SET status='model_failed' WHERE id='tea'")
    elif change == "version":
        await repo.put("changed", "我喜欢山茶，但现在不喜欢紫晶山茶", key="tea")
    elif change == "permission":
        with repo.store._connect() as conn:
            conn.execute("UPDATE memories SET scope=? WHERE id=?", (GROUP, mid))
    else:
        context.memory_prompt += "伪造的压缩片段"
    assert not await repo.memory.context_valid(OWNER, PRIVATE, context)
    with pytest.raises(MemoryContextChanged):
        await repo.memory.capture_reads(OWNER, PRIVATE, context)


async def test_only_actual_units_enter_reads_and_no_state_replay(repo):
    a = await repo.put("a", "我喜欢紫晶山茶", key="a")
    b = await repo.put("b", "我喜欢月白山茶", key="b")
    request(repo, "read-only")
    tables = ("memories", "memory_revisions", "social_events", "persona_history", "goals")
    before = {name: repo.rows(name) for name in tables}
    context = await repo.memory.prepare(
        OWNER,
        PRIVATE,
        "山茶",
        limit=1,
        fuse=True,
        compact=True,
        request_event="read-only",
        run_id=repo.run,
    )
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    actual = {s["memory_id"] for s in document(context)["sources"]}
    assert len(actual) == 1 and actual <= {a, b}
    assert {r[0] for r in context.read_receipt.memories} == actual
    assert {name: repo.rows(name) for name in tables} == before


@pytest.mark.parametrize("scope,owner", [(GROUP, OWNER), (PRIVATE, "qq:other")])
async def test_private_data_cannot_cross_scope_or_actor(repo, scope, owner):
    mid = await repo.put("secret", "我收藏私人山茶密码册", key="secret")
    context = await prepare(repo, "山茶密码册", scope=scope, owner=owner)
    assert mid not in context.memory_prompt and "私人山茶密码册" not in context.memory_prompt
    assert document(context)["parts"] == []


async def test_revoke_or_delete_cannot_reenter_via_compressed_reply(repo):
    mid = await repo.put("secret", "我喜欢私人山茶密码册", key="secret")
    context = await prepare(repo, "山茶密码册")
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    assert await commit(repo, "query", context, reply="私人山茶密码册来自受信资料")
    assert "私人山茶密码册" in str((await prepare(repo, "山茶", event="before")).history)
    finish(repo, "before")
    with repo.store._connect() as conn:
        conn.execute("UPDATE events SET status='model_failed' WHERE id='secret'")
    after = await prepare(repo, "山茶", event="after")
    assert "私人山茶密码册" not in str(after.history)
    assert mid not in after.memory_prompt


async def test_privacy_delete_removes_compressed_reply_manifest_and_indexes(repo):
    mid = await repo.put("secret", "我喜欢私人山茶密码册", key="secret")
    context = await prepare(repo, "山茶密码册")
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    assert await commit(repo, "query", context, reply="私人山茶密码册的合成回复")
    assert await repo.memory.delete(OWNER, PRIVATE, mid)
    assert not await repo.memory.delete(OWNER, PRIVATE, mid)
    assert not rows(repo, "dialogue", "query")
    receipt = rows(repo, "dialogue_read_receipts", "query")
    assert not receipt or "context_v1" not in receipt[0]["coverage"]
    assert not rows(repo, "dialogue_memory_reads", "query")
    assert not any(r["memory_id"] == mid for r in repo.rows("memory_fts"))
    assert not any(r["memory_id"] == mid for r in repo.rows("memory_revisions"))
    after = await prepare(repo, "山茶", event="after-delete")
    assert "私人山茶密码册" not in after.memory_prompt + str(after.history)


async def test_person_association_revocation_invalidates_context_and_retained_reply(repo):
    from test_memory_candidates import about

    mid = await repo.put("person", "我和小林一起研究山茶", key="friend", kind="relationship")
    about(repo, mid, person="qq:context-person")
    context = await prepare(repo, "山茶")
    doc = document(context)
    assert any("qq:context-person" in p["content"]["people"] for p in doc["parts"])
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    assert await commit(repo, "query", context, reply="研究山茶的同伴")
    with repo.store._connect() as conn:
        conn.execute(
            "UPDATE memory_associations SET status='withdrawn' WHERE target_person='qq:context-person'"
        )
    after = await prepare(repo, "山茶", event="after-association")
    assert "研究山茶的同伴" not in str(after.history)


async def test_dependency_budget_failure_is_not_silently_partial(repo, monkeypatch):
    import nianqing.memory_context as compiler

    await repo.put("tea", "我喜欢紫晶山茶", key="tea")
    monkeypatch.setattr(compiler, "MAX_SOURCES", 0)
    context = await prepare(repo, "紫晶山茶")
    assert context.retrieval["status"] == "fallback_empty"
    assert "我喜欢紫晶山茶" not in context.memory_prompt


async def test_known_preference_history_is_distinct_from_current_and_remains_readable(repo):
    repo.memory.settings = Settings(memory_fusion_max_chars=12000)
    mid = await repo.put("past", "我喜欢红茶", key="preference:饮品")
    assert await repo.put("present", "我现在喜欢绿茶", key="preference:饮品") == mid
    context = await prepare(repo, "以前喜欢红茶的历史")
    doc = document(context)
    past = [p["content"] for p in doc["parts"] if p["content"].get("text") == "我喜欢红茶"]
    assert past and past[0]["status"] == "historical"
    assert past[0]["supports_current"] is False
    assert past[0]["event_time"]["value"] is None
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    assert await commit(repo, "query", context, reply="过去的偏好是红茶，不能冒充当前偏好")
    reloaded = await prepare(repo, "继续", event="reloaded")
    assert "过去的偏好是红茶" in str(reloaded.history)
    assert await repo.memory.delete(OWNER, PRIVATE, mid)
    deleted = await prepare(repo, "红茶历史", event="deleted")
    assert "过去的偏好是红茶" not in str(deleted.history)
    assert "我喜欢红茶" not in deleted.memory_prompt


async def test_rank_history_miss_is_not_hidden_by_compression(repo, monkeypatch):
    repo.memory.settings = Settings(memory_fusion_max_chars=12000)
    mid = await repo.put("past", "我喜欢红茶", key="preference:饮品")
    await repo.put("present", "我现在喜欢绿茶", key="preference:饮品")
    old = repo.revisions(mid)[0]["id"]
    original, reports = repo.memory.ranked_candidates, []

    async def observe(*args, **kwargs):
        report = await original(*args, **kwargs)
        reports.append(report)
        return report

    monkeypatch.setattr(repo.memory, "ranked_candidates", observe)
    context = await prepare(repo, "以前喜欢红茶的历史", rank=True)
    supplied = old in {i["revision_id"] for i in reports[0]["items"]}
    disclosed = any(p["content"].get("text") == "我喜欢红茶" for p in document(context)["parts"])
    assert disclosed == supplied  # Never manufacture a missing upstream result.


async def test_explicit_correction_does_not_disclose_wrong_old_fact(repo):
    repo.memory.settings = Settings(memory_fusion_max_chars=12000)
    mid = await repo.put("wrong", "我喜欢紫晶山茶", key="preference:饮品")
    assert await repo.correct("correct", mid, "我喜欢绿茶")
    context = await prepare(repo, "以前紫晶山茶的历史")
    assert "我喜欢紫晶山茶" not in context.memory_prompt
    assert all(p["content"].get("text") != "我喜欢紫晶山茶" for p in document(context)["parts"])


async def test_rank_failure_preserves_proven_history_with_empty_memory(repo, monkeypatch):
    context = await prepare(repo, "你好", event="first")
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    assert await commit(repo, "first", context, reply="这是安全的上一轮")

    async def fail(*args, **kwargs):
        raise RuntimeError("synthetic rank failure")

    monkeypatch.setattr(repo.memory, "ranked_candidates", fail)
    failed = await prepare(repo, "继续", event="failed", rank=True)
    assert failed.retrieval["status"] == "fallback_empty"
    assert "安全的上一轮" in str(failed.history)


async def test_cancellation_does_not_write_or_fall_back_to_another_route(repo, monkeypatch):
    async def cancel(*args, **kwargs):
        raise asyncio.CancelledError

    monkeypatch.setattr(repo.memory, "candidates", cancel)
    with pytest.raises(asyncio.CancelledError):
        await prepare(repo)
    assert repo.rows("dialogue_read_receipts") == []


def test_frozen_synthetic_spec_is_not_an_answer_generated_from_results():
    from pathlib import Path

    p = Path(__file__).parent / "fixtures/memory_context_spec.json"
    assert (
        hashlib.sha256(p.read_bytes()).hexdigest()
        == "d3efc4575cbf03ca76ecb2ef942ce861f55b95f9093af20bf7593938267fe891"
    )


@pytest.mark.parametrize("change", ["source", "permission"])
async def test_mid_compilation_revocation_is_caught_before_return(repo, monkeypatch, change):
    import nianqing.memory_context as compiler

    mid = await repo.put("tea", "我喜欢紫晶山茶", key="tea")
    original, changed = compiler.encode, False

    def encode_with_change(value):
        nonlocal changed
        if not changed:
            changed = True
            with repo.store._connect() as conn:
                if change == "source":
                    conn.execute("UPDATE events SET status='model_failed' WHERE id='tea'")
                else:
                    conn.execute("UPDATE memories SET scope=? WHERE id=?", (GROUP, mid))
        return original(value)

    monkeypatch.setattr(compiler, "encode", encode_with_change)
    with pytest.raises(MemoryContextChanged):
        await prepare(repo, "紫晶山茶")
    assert rows(repo, "dialogue_read_receipts", "query") == []


async def test_multiple_trusted_participant_ids_are_not_nickname_guesses(repo):
    from test_memory_candidates import about

    repo.memory.settings = Settings(memory_fusion_max_chars=12000)
    episode = await start(repo, topic="山茶展会")
    for person in ("qq:context-a", "qq:context-b"):
        about(repo, episode["step_id"], person=person)
    context = await prepare(repo, f"事件 {episode['episode_id']}")
    parts = document(context)["parts"]
    assert {"qq:context-a", "qq:context-b"} <= set(parts[0]["content"]["participants"])
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    manifest = json.loads(context.read_receipt.context_manifest)
    assert len(manifest["associations"]) == 2


async def test_repeated_submission_does_not_duplicate_manifest_or_state(repo):
    await repo.put("tea", "我喜欢紫晶山茶")
    context = await prepare(repo, "紫晶山茶")
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    assert await commit(repo, "query", context)
    before = {
        t: repo.rows(t)
        for t in (
            "dialogue_read_receipts",
            "dialogue_memory_reads",
            "social_events",
            "persona_history",
            "goals",
        )
    }
    await commit(repo, "query", context)
    assert {t: repo.rows(t) for t in before} == before


@pytest.mark.parametrize("corruption", ["format", "reads", "segments"])
async def test_untrusted_manifest_cannot_upgrade_history_coverage(repo, corruption):
    context = await prepare(repo, "你好", event="first")
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    assert await commit(repo, "first", context, reply="这条回复不应被伪造账本放行")
    coverage = json.loads(rows(repo, "dialogue_read_receipts", "first")[0]["coverage"])
    metadata = next(x["context_v1"] for x in coverage if isinstance(x, dict) and "context_v1" in x)
    if corruption == "format":
        metadata["format"] = True
    elif corruption == "segments":
        metadata["segments"] = [[0, [["forged", "forged", "forged", "direct", ""]]]]
    else:
        metadata["extra"] = "unknown"
    with repo.store._connect() as conn:
        conn.execute(
            "UPDATE dialogue_read_receipts SET coverage=? WHERE event_id='first'",
            (json.dumps(coverage),),
        )
    context = await prepare(repo, "继续", event="after")
    assert "不应被伪造账本放行" not in str(context.history)
    assert rows(repo, "dialogue", "first")


def test_repeated_sentences_are_factored_without_changing_their_order():
    common = "这条记录仍然保留全部未知条件，不能自动当成确定事实。"
    values = [{"text": f"第{n}条观察。" + common * 8 + "我没有确认结果。"} for n in range(20)]
    encoded = encode(values)
    assert decode(encoded) == values
    assert encoded["codec"] == "nq-context/1"
    assert len(dumps(encoded)) < len(dumps({"codec": "nq-context/raw1", "data": values})) * 0.6


def test_codec_rejects_small_input_with_unbounded_expanded_text():
    packed = {
        "codec": "nq-context/1",
        "schemas": [],
        "strings": ["字" * 5000],
        "data": [1, *[[2, 0] for _ in range(1000)]],
    }
    with pytest.raises(ValueError, match="Expanded"):
        decode(packed)


def test_codec_rejects_excessively_deep_input_without_recursing_forever():
    value = []
    for _ in range(100):
        value = [value]
    with pytest.raises(ValueError):
        encode(value)


@pytest.mark.parametrize("rank", [False, True])
async def test_two_similar_events_keep_explicit_domain_in_payload_and_reads(repo, rank):
    from test_episode_links import discover

    repo.memory.settings = Settings(memory_fusion_max_chars=12000)
    a = await start(repo, "a", topic="英语考试")
    b = await start(repo, "b", topic="英语考试")
    source = await repo.put(
        "source", "我参加的英语考试已经结束了", key="ended", kind="recent_event"
    )
    links = await discover(repo, source)
    chosen = next(i for i in links["items"] if i["episode_id"] == a["episode_id"])
    assert (await decide(repo, chosen))["status"] == "confirmed"
    context = await prepare(repo, f"事件 {b['episode_id']}", rank=rank)
    assert a["episode_id"] not in context.memory_prompt
    assert source not in context.memory_prompt
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    assert source not in {r[0] for r in context.read_receipt.memories}
    assert a["episode_id"] not in {r[0] for r in context.read_receipt.memories}


async def test_summary_sources_remain_in_actual_dependencies_and_delete_closure(repo):
    a = await repo.put("tea", "我喜欢紫晶山茶", key="tea")
    b = await repo.put("stars", "我喜欢观星", key="stars")
    summary = await repo.memory.summarize(OWNER, PRIVATE, [a, b])
    context = await prepare(repo, "紫晶山茶", limit=20)
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    ids = {r[0] for r in context.read_receipt.memories}
    assert summary in ids and {a, b} <= ids
    assert await commit(repo, "query", context, reply="这里使用了紫晶山茶的摘要")
    assert await repo.memory.delete(OWNER, PRIVATE, a)
    assert summary not in {r["id"] for r in repo.rows("memories")}
    assert not rows(repo, "dialogue", "query")


async def test_high_priority_atom_can_borrow_before_trivia_fills_quota(repo):
    repo.memory.settings = Settings(memory_fusion_max_chars=2000)
    high = await repo.put(
        "important",
        "我和你一起整理山茶资料。" + "这是我们实际合作的完整记录。" * 10,
        key="important",
        kind="relationship",
    )
    for n in range(4):
        await repo.put(f"trivia-{n}", f"我记录山茶第{n}条琐事", key=f"trivia-{n}", kind="knowledge")
    context = await prepare(repo, "山茶", limit=20, compress=False)
    assert high in {s["memory_id"] for s in document(context)["sources"]}
    assert document(context)["parts"][0]["section"] == "people"


async def test_compiler_cancellation_keeps_database_read_only(repo, monkeypatch):
    import threading

    import nianqing.memory_context as compiler

    await repo.put("tea", "我喜欢紫晶山茶")
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()
    original = compiler.encode

    def block(value):
        entered.set()
        if not release.wait(5):
            raise ValueError("synthetic cancellation timeout")
        result = original(value)
        finished.set()
        return result

    monkeypatch.setattr(compiler, "encode", block)
    task = asyncio.create_task(prepare(repo, "紫晶山茶"))
    try:
        assert await asyncio.to_thread(entered.wait, 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    finally:
        release.set()
    assert await asyncio.to_thread(finished.wait, 5)
    assert rows(repo, "dialogue_read_receipts", "query") == []
    assert rows(repo, "dialogue_memory_reads", "query") == []


async def test_failed_reply_transaction_rolls_back_manifest_and_reads(repo):
    await repo.put("tea", "我喜欢紫晶山茶")
    context = await prepare(repo, "紫晶山茶")
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    with repo.store._connect() as conn:
        conn.execute(
            "CREATE TRIGGER fail_context BEFORE INSERT ON dialogue BEGIN SELECT RAISE(ABORT,'synthetic'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        await commit(repo, "query", context)
    assert rows(repo, "dialogue_read_receipts", "query") == []
    assert rows(repo, "dialogue_memory_reads", "query") == []


async def test_restart_and_unknown_legacy_history_remain_safe(repo):
    context = await prepare(repo, "你好", event="first")
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    assert await commit(repo, "first", context, reply="新账本允许的历史")
    repo.memory = MemoryStore(repo.store, Settings())
    reloaded = await prepare(repo, "继续", event="reloaded")
    assert "新账本允许的历史" in str(reloaded.history)
    finish(repo, "reloaded")
    with repo.store._connect() as conn:
        conn.execute(
            "UPDATE dialogue_read_receipts SET status='legacy_unknown',coverage='[\"legacy_no_read_ledger\"]' WHERE event_id='first'"
        )
        conn.execute("DELETE FROM dialogue_memory_reads WHERE event_id='first'")
    old = await prepare(repo, "继续", event="legacy")
    assert "新账本允许的历史" not in str(old.history)
