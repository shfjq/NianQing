"""Query meaning and independently sourced salience; no weight/score snapshots."""

import pytest
from test_claim_evidence import OWNER, PRIVATE, Repository, finish, request
from test_episode_links import decide, discover
from test_episode_memory import append, start

from nianqing.config import Settings
from nianqing.social import SocialService


async def recall(repo, text, event):
    request(repo, event)
    result = await repo.memory.ranked_candidates(
        OWNER, PRIVATE, text, request_event=event, run_id=repo.run
    )
    finish(repo, event)
    return result


async def test_independent_query_topics_do_not_require_a_fabricated_joint_fact(tmp_path):
    repo = Repository(tmp_path / "topics.sqlite3")
    tea = await repo.put("tea", "我喜欢山茶", key="tea")
    stars = await repo.put("stars", "我喜欢天文", key="stars")
    for number, text in enumerate(("山茶 天文", "山茶或者天文", "山茶和天文")):
        result = await recall(repo, text, f"request-{number}")
        assert {i["memory_id"] for i in result["items"]} == {tea, stars}


async def test_coordinator_character_inside_a_name_is_not_an_identity_split(tmp_path):
    repo = Repository(tmp_path / "name.sqlite3")
    book = await repo.put("book", "我收藏《共和国历史》", key="book")
    await repo.put("noise", "我收藏其他国家历史", key="other")
    result = await recall(repo, "《共和国历史》", "request")
    assert [i["memory_id"] for i in result["items"]] == [book]


async def test_topic_negation_is_relevance_context_not_a_fact_revocation(tmp_path):
    repo = Repository(tmp_path / "negation.sqlite3")
    negative = await repo.put("negative", "我没有海岛旅行安排", key="negative")
    positive = await repo.put("positive", "我参加海岛旅行", key="positive")
    confidence = {r["id"]: r["confidence"] for r in repo.rows("memories")}
    result = await recall(repo, "海岛旅行的经历", "request")
    assert result["items"][0]["memory_id"] == positive
    assert negative in {i["memory_id"] for i in result["items"]}
    assert all(i["revision_status"] == "current" for i in result["items"])
    assert all(i["confidence"] == confidence[i["memory_id"]] for i in result["items"])


@pytest.mark.parametrize("invalidate", [False, True])
async def test_verified_social_salience_is_read_only_and_revocable(tmp_path, invalidate):
    repo = Repository(tmp_path / "salience.sqlite3")
    repo.memory.settings = Settings()
    content = "我和你一起完成天文观测"
    mid = await repo.put("salient", content, key="salient", kind="relationship")
    with repo.store._connect() as conn:
        assert SocialService(repo.store).apply(
            conn,
            "salient",
            OWNER,
            PRIVATE,
            {
                "kind": "help",
                "emotion": "warmth",
                "intensity": 0.8,
                "importance": 0.99,
                "confidence": 0.8,
                "evidence": content,
            },
            mid,
        )
    if invalidate:
        with repo.store._connect() as conn:
            conn.execute("UPDATE social_events SET active=0 WHERE event_id='salient'")
    before = repo.rows("social_events")
    result = await recall(repo, "天文观测", "request")
    assert result["items"] and repo.rows("social_events") == before
    explanation = next(e for e in result["ranking"] if e["memory_id"] == mid)
    assert explanation["importance_basis"] == (
        "kind_prior" if invalidate else "verified_social_event"
    )
    assert explanation["truth_probability"] is None
    assert explanation["features"]["confidence"] == next(
        r["confidence"] for r in repo.rows("memories") if r["id"] == mid
    )


@pytest.mark.parametrize("existing_gap", [False, True])
async def test_unselected_result_revocation_invalidates_full_event_view(
    tmp_path, monkeypatch, existing_gap
):
    repo = Repository(tmp_path / "event-recheck.sqlite3")
    root = await start(repo, "begin", topic="英语考试", when="2026-11-01")
    await append(
        repo, root["episode_id"], "score", "我的考试成绩是90分", kind="result", when="2026-11-05"
    )
    await append(
        repo, root["episode_id"], "gone", "我参加的考试已经结束了", kind="end", when="2026-11-06"
    )
    if existing_gap:
        with repo.store._connect() as conn:
            conn.execute("UPDATE events SET status='model_failed' WHERE id='gone'")
    request(repo, "preview")
    preview = await repo.memory.ranked_candidates(
        OWNER,
        PRIVATE,
        "英语考试",
        episode_ids=[root["episode_id"]],
        intent="event",
        limit=1,
        request_event="preview",
        run_id=repo.run,
    )
    finish(repo, "preview")
    assert preview["items"][0]["memory_id"] == root["episode_id"]
    assert "90" in str(preview["events"])
    request(repo, "changing")
    original, connections = repo.store._connect, 0

    def connect():
        nonlocal connections
        connections += 1
        if connections == 2:
            with original() as conn:
                conn.execute("UPDATE events SET status='model_failed' WHERE id='score'")
        return original()

    monkeypatch.setattr(repo.store, "_connect", connect)
    result = await repo.memory.ranked_candidates(
        OWNER,
        PRIVATE,
        "英语考试",
        episode_ids=[root["episode_id"]],
        intent="event",
        limit=1,
        request_event="changing",
        run_id=repo.run,
    )
    assert result["status"] == "stale"
    assert result["items"] == result["events"] == []


@pytest.mark.parametrize("which", [0, 1])
async def test_explicit_event_domain_is_identical_in_query_fresh_and_fusion(tmp_path, which):
    repo = Repository(tmp_path / "event-domain.sqlite3")
    repo.memory.settings = Settings()
    roots = [
        await start(repo, f"root-{i}", topic="英语考试", when=f"2026-11-0{i + 1}") for i in range(2)
    ]
    linked = await repo.put("score", "我的英语考试成绩是90分", key="score", kind="recent_event")
    candidates = await discover(repo, linked)
    link = next(i for i in candidates["items"] if i["episode_id"] == roots[0]["episode_id"])
    assert (await decide(repo, link))["status"] == "confirmed"
    target, other = roots[which]["episode_id"], roots[1 - which]["episode_id"]
    request(repo, "query")
    result = await repo.memory.ranked_candidates(
        OWNER, PRIVATE, "", episode_ids=[target], request_event="query", run_id=repo.run
    )
    assert result["status"] == "available" and result["items"]
    assert other not in str(result)
    assert (linked in str(result)) is (which == 0)
    context = await repo.memory.prepare(
        OWNER,
        PRIVATE,
        f"回顾事件 {target}",
        fuse=True,
        rank=True,
        request_event="query",
        run_id=repo.run,
    )
    assert context.retrieval["status"] == "fused"
    assert other not in context.memory_prompt
    assert (linked in context.memory_prompt) is (which == 0)
    assert await repo.memory.context_valid(OWNER, PRIVATE, context)
    context.input_prompt = f"回顾事件 {target}"
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    dependencies = {r[0] for r in context.read_receipt.memories}
    assert other not in dependencies
    assert (linked in dependencies) is (which == 0)


async def test_untracked_writer_invalidating_head_returns_stale(tmp_path, monkeypatch):
    repo = Repository(tmp_path / "head-recheck.sqlite3")
    mid = await repo.put("tea", "我喜欢紫晶山茶", key="tea")
    request(repo, "changing")
    original, connections = repo.store._connect, 0

    def connect():
        nonlocal connections
        connections += 1
        if connections == 2:
            with original() as conn:
                conn.execute("UPDATE memories SET content='unsupported writer' WHERE id=?", (mid,))
        return original()

    monkeypatch.setattr(repo.store, "_connect", connect)
    result = await repo.memory.ranked_candidates(
        OWNER, PRIVATE, "紫晶山茶", request_event="changing", run_id=repo.run
    )
    assert result["status"] == "stale"
    assert result["items"] == result["events"] == []
