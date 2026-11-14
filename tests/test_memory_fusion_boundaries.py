"""M3-A2-B regression boundaries over isolated synthetic SQLite only."""

import copy

import pytest
from test_claim_evidence import GROUP, OWNER, PRIVATE, Repository, candidate, finish, request
from test_episode_memory import append, start
from test_event_progress import independent
from test_memory_candidates import about, when
from test_memory_fusion import event, fact_ids, prepare, retrieved_ids, selected

from nianqing.config import Settings
from nianqing.vision import VisionService, VisualGuess

ANCHOR = "nqboundaryanchor"


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "memory-fusion-boundaries.sqlite3")


def assert_empty(context):
    assert context.retrieval["status"] == "fallback_empty"
    assert context.memories == []
    assert context.retrieval["items"] == context.retrieval["events"] == []
    assert len(context.memory_prompt) <= 4000


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("我的考试成绩是90分", "fact"),
        ("我认识阿岚", "relationship"),
    ],
)
async def test_sharing_a_current_report_never_promotes_background_to_a_fact(repository, text, kind):
    identifier = await repository.put("shared-report", text, key="shared-report", kind=kind)
    original = await prepare(repository, text, identifier="original-scene")
    assert selected(original, identifier)["status"] == "background_event"
    assert await repository.memory.share(OWNER, PRIVATE, identifier)
    shared = await prepare(repository, text, identifier="shared-scene", scope=GROUP)
    item = selected(shared, identifier)
    assert item["status"] == "background_event"
    assert item["fact_eligible"] is False and item["supports_current"] is False
    assert item["coverage"] == "shared_current_only" and item["episode_ids"] == []
    assert identifier not in fact_ids(shared)


async def test_sharing_never_promotes_a_legacy_ai_provenance_to_confirmed_fact(repository):
    identifier = await repository.put("legacy-uncertain", "我喜欢紫晶山茶", key="legacy-uncertain")
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE memory_revision_provenance SET source_kind='ai_inference' "
            "WHERE revision_id=(SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?)",
            (identifier,),
        )
    assert await repository.memory.share(OWNER, PRIVATE, identifier)
    shared = await prepare(repository, "紫晶山茶", identifier="pending-shared", scope=GROUP)
    item = selected(shared, identifier)
    assert item["status"] == "pending" and item["pending"] is True
    assert item["fact_eligible"] is False and item["snippet"] is None
    assert identifier not in fact_ids(shared) and "紫晶山茶" not in shared.memory_prompt


async def anchored_episode(repository):
    root = await start(
        repository,
        statement="我准备参加英语考试，报名编号 " + ANCHOR,
        topic="英语考试",
        when="2026-11-01",
    )
    ended, _ = await independent(
        repository,
        root["episode_id"],
        "我参加的英语考试已经结束了",
        "independent-ended",
        when="2026-11-05",
    )
    return root, ended


async def test_incomplete_or_timezone_free_instants_never_degrade_to_day(repository):
    dated = await repository.put("dated", "我完成了白鹭项目", key="dated")
    when(repository, dated, "2026-11-05")
    for index, value in enumerate(
        (
            "2026-11-05T02:00:00",
            "2026-11-05T02:",
            "2026-11-05T02:00:00+08",
        )
    ):
        context = await prepare(
            repository, f"回顾 {value} 发生的事", identifier=f"bad-time-{index}"
        )
        assert_empty(context)
        assert "白鹭项目" not in context.memory_prompt


async def test_mixed_explicit_event_and_time_cannot_silently_drop_a_dimension(repository):
    root = await start(repository, when="2026-11-01")
    await append(
        repository,
        root["episode_id"],
        "ended",
        "我参加的考试已经结束了",
        when="2026-11-05",
    )
    context = await prepare(repository, f"事件 {root['episode_id']} 在 2026-11-05 发生了什么？")
    assert_empty(context)


async def test_empty_candidate_reports_cannot_upload_arbitrary_or_oversized_metadata(
    repository, monkeypatch
):
    real = repository.memory.candidates
    sentinel = "nqboundary_untrusted_report"
    for index, (field, value) in enumerate(
        (
            ("coverage", {"instruction": sentinel}),
            ("truncated", {"instruction": sentinel}),
            ("coverage", sentinel * 500),
            ("coverage", sentinel),
        )
    ):

        async def corrupt(*args, field=field, value=value, **kwargs):
            report = copy.deepcopy(await real(*args, **kwargs))
            assert report["items"] == []
            report[field] = value
            return report

        monkeypatch.setattr(repository.memory, "candidates", corrupt)
        context = await prepare(repository, "量子纠缠", identifier=f"bad-metadata-{index}")
        assert_empty(context)
        assert sentinel not in context.memory_prompt


async def test_hidden_media_derived_source_cannot_supply_current_event_progress(repository):
    root, ended = await anchored_episode(repository)
    settings = Settings()
    settings.tools.enabled = settings.vision.enabled = True
    settings.tools.allowed_names = ["vision.analyze"]
    settings.tools.allowed_scopes = [PRIVATE]
    repository.memory.settings = settings
    source = repository.source("vision-source")
    digest = "b" * 64
    with repository.store._connect() as conn:
        VisionService.persist(
            conn,
            {
                "event_id": source,
                "actor": OWNER,
                "scope": PRIVATE,
                "provider_id": "synthetic-boundary-vision",
                "local": True,
                "guess": VisualGuess(summary="考试已经结束", confidence=0.5),
                "images": [{"sha256": digest, "source": "qq-image:sha256:" + digest}],
            },
        )
        media = conn.execute("SELECT id FROM memories WHERE source_event=?", (source,)).fetchone()[
            0
        ]
        conn.execute("INSERT INTO memory_links VALUES(?,?)", (media, ended))

    probe = request(repository, "candidate-probe")
    report = await repository.memory.candidates(
        OWNER, PRIVATE, ANCHOR, request_event=probe, run_id=repository.run
    )
    finish(repository, probe)
    assert ended not in {item["memory_id"] for item in report["items"]}
    assert report["events"][0]["progress"]["current_state"] == "ended"
    context = await prepare(repository, ANCHOR)
    assert_empty(context)
    assert digest not in context.memory_prompt
    assert "synthetic-boundary-vision" not in context.memory_prompt
    assert root["episode_id"] not in {item["episode_id"] for item in context.retrieval["events"]}


async def test_hidden_hard_dependency_head_mismatch_invalidates_frozen_event_support(repository):
    root, ended = await anchored_episode(repository)
    dependency = await repository.put("dependency", "我喜欢白桦", key="dependency")
    with repository.store._connect() as conn:
        conn.execute("INSERT INTO memory_links VALUES(?,?)", (dependency, ended))
    context = await prepare(repository, ANCHOR)
    assert ended not in retrieved_ids(context)
    assert event(context, root["episode_id"])["current_state"] == "ended"
    assert await repository.memory.context_valid(OWNER, PRIVATE, context)

    with repository.store._connect() as conn:
        conn.execute("UPDATE memories SET content='我喜欢银杏' WHERE id=?", (dependency,))
        assert repository.memory._epoch(conn, OWNER) == context.epoch
    assert not await repository.memory.context_valid(OWNER, PRIVATE, context)
    assert_empty(await prepare(repository, ANCHOR, identifier="after-dependency-mismatch"))


@pytest.mark.parametrize("change", ["add_local", "repair_local"])
async def test_same_slot_local_shadowing_invalidates_shared_context_without_epoch_change(
    repository, change
):
    shared = await repository.put("shared", "我喜欢紫晶山茶")
    assert await repository.memory.share(OWNER, PRIVATE, shared) == shared
    if change == "repair_local":
        await repository.put("local", "我喜欢白开水", scope=GROUP)
        with repository.store._connect() as conn:
            conn.execute("UPDATE events SET status='model_failed' WHERE id='local'")
    context = await prepare(repository, "紫晶山茶", scope=GROUP)
    assert fact_ids(context) == {shared}
    assert await repository.memory.context_valid(OWNER, GROUP, context)

    if change == "add_local":
        await repository.put("local", "我喜欢白开水", scope=GROUP)
    else:
        with repository.store._connect() as conn:
            conn.execute("UPDATE events SET status='generated' WHERE id='local'")
    with repository.store._connect() as conn:
        assert repository.memory._epoch(conn, OWNER) == context.epoch
    assert not await repository.memory.context_valid(OWNER, GROUP, context)
    fresh = await prepare(repository, "紫晶山茶", scope=GROUP, identifier="after-local")
    assert shared not in fact_ids(fresh)
    assert "紫晶山茶" not in fresh.memory_prompt


async def test_narrow_profile_question_keeps_authenticated_person_route(repository):
    person = await repository.put("person", "我叫林澈", key="name", kind="person")
    linked = await repository.put("linked", "我喜欢天文", key="interest")
    await repository.put("other", "我喜欢音乐", key="music")
    about(repository, linked)
    context = await prepare(repository, "我的个人资料有哪些？")
    assert fact_ids(context) == {person, linked}
    assert all(
        "person" in selected(context, item)["relevance_sources"] for item in (person, linked)
    )


async def test_deleted_topic_question_does_not_recall_an_unrelated_ended_exam(repository):
    deleted = await repository.put("deleted", "我收藏青石地图", key="map")
    assert await repository.memory.delete(OWNER, PRIVATE, deleted)
    root = await start(repository, topic="英语考试")
    await append(repository, root["episode_id"], "ended", "我参加的英语考试已经结束了")
    context = await prepare(repository, "已经删除的青石地图在哪里？")
    assert context.memories == []
    assert context.retrieval["items"] == context.retrieval["events"] == []
    assert "英语考试" not in context.memory_prompt


async def test_pending_topic_question_does_not_recall_another_exam_from_generic_verb(repository):
    claim = await candidate(repository, "我可能参加星港训练", key="training")
    root = await start(repository, topic="英语考试")
    await append(repository, root["episode_id"], "ended", "我参加的英语考试已经结束了")
    context = await prepare(repository, "我可能参加星港训练的情况呢？")
    assert retrieved_ids(context) == {claim}
    assert fact_ids(context) == set()
    assert context.retrieval["events"] == []
    assert selected(context, claim)["pending"] is True
    assert selected(context, claim)["snippet"] is None
    assert "英语考试" not in context.memory_prompt
