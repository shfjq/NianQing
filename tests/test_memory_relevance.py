"""M3-A2-D1 lexical relevance over synthetic SQLite and real prepare requests."""

from unittest.mock import AsyncMock

import pytest
from test_claim_evidence import GROUP, OWNER, PRIVATE, Repository, candidate, request
from test_episode_memory import append, start
from test_memory_fusion import event, fact_ids, prepare, retrieved_ids, selected

from nianqing.config import Settings
from nianqing.goals import GoalDraft, GoalService
from nianqing.persona import PersonaService
from nianqing.social import SocialService

OTHER = "qq:relevance-other"


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "memory-relevance.sqlite3")


def assert_no_recall(context):
    assert context.retrieval["status"] == "fused"
    assert context.memories == []
    assert context.retrieval["items"] == context.retrieval["events"] == []


async def test_deleted_old_tea_question_does_not_recall_unrelated_record(repository):
    old = await repository.put("old-tea", "我喜欢紫晶山茶", key="old-drink")
    assert await repository.memory.delete(OWNER, PRIVATE, old)
    noise = await repository.put("noise", "我保管星空观测记录", key="astronomy")

    context = await prepare(repository, "已经失效的紫晶山茶旧记录还在吗？")

    assert_no_recall(context)
    assert noise not in retrieved_ids(context)
    assert "星空观测" not in context.memory_prompt


@pytest.mark.parametrize(
    ("word", "statement"),
    [
        ("记录", "我保管星空观测记录"),
        ("信息", "我保存银杏的信息"),
        ("内容", "我整理松林的内容"),
        ("资料", "我保管白鹭的资料"),
        ("历史", "我研究明代历史"),
        ("有效", "我的图书证仍然有效"),
    ],
)
async def test_only_a_shared_generic_word_does_not_support_a_topic(repository, word, statement):
    noise = await repository.put("noise", statement, key="unrelated")

    context = await prepare(repository, f"紫晶山茶{word}")

    assert_no_recall(context)
    assert noise not in retrieved_ids(context)
    assert statement not in context.memory_prompt


async def test_topic_plus_record_keeps_real_record_and_rejects_other_records(repository):
    wanted = await repository.put("wanted", "我保管白鹭项目的实验记录", key="research-notes")
    noise = await repository.put("noise", "我保管松林项目的实验记录", key="other-notes")

    context = await prepare(repository, "白鹭项目记录")

    assert retrieved_ids(context) == fact_ids(context) == {wanted}
    assert selected(context, wanted)["snippet"] == "我保管白鹭项目的实验记录"
    assert noise not in retrieved_ids(context)


@pytest.mark.parametrize(
    ("statement", "query", "key", "kind"),
    [
        ("我收藏行车记录仪", "行车记录仪", "equipment", "fact"),
        ("我喜欢历史学习", "历史学习", "study-interest", "fact"),
        ("我叫史航", "史航", "name", "person"),
        ("我保管花粉过敏病历", "花粉过敏病历", "medical-notes", "fact"),
        ("我保管酵母培养实验记录", "酵母培养实验记录", "lab-notes", "fact"),
    ],
)
async def test_generic_substrings_do_not_disable_real_content(
    repository, statement, query, key, kind
):
    wanted = await repository.put("wanted", statement, key=key, kind=kind)

    context = await prepare(repository, query)

    assert wanted in retrieved_ids(context)
    assert selected(context, wanted)["snippet"] == statement
    assert statement in context.memory_prompt


@pytest.mark.parametrize(
    ("statement", "key", "query"),
    [
        ("我喜欢蓝色", "preference:颜色", "我喜欢的颜色"),
        ("我喜欢喝茶", "preference:饮品", "我喜欢的饮品"),
        ("我住在北京", "residence", "我的居住地"),
    ],
)
async def test_short_color_drink_and_residence_slots_remain_available(
    repository, statement, key, query
):
    wanted = await repository.put("wanted", statement, key=key)
    await repository.put("noise", "我保管天文记录", key="unrelated")

    context = await prepare(repository, query)

    assert fact_ids(context) == retrieved_ids(context) == {wanted}
    assert statement in context.memory_prompt


async def test_english_exam_records_do_not_pull_in_a_math_exam(repository):
    english = await start(
        repository,
        "english",
        "我准备参加英语考试并保留报名记录",
        topic="英语考试",
        when="2026-11-01",
    )
    maths = await start(
        repository,
        "maths",
        "我准备参加数学考试并保留报名记录",
        topic="数学考试",
        when="2026-11-02",
    )
    english_end = await append(
        repository,
        english["episode_id"],
        "english-ended",
        "我参加的英语考试已经结束了",
        when="2026-11-05",
    )
    maths_end = await append(
        repository,
        maths["episode_id"],
        "maths-ended",
        "我参加的数学考试已经结束了",
        when="2026-11-06",
    )

    context = await prepare(repository, "英语考试记录")

    assert english["step_id"] in retrieved_ids(context)
    assert english_end["step_id"] in retrieved_ids(context)
    assert not {maths["episode_id"], maths["step_id"], maths_end["step_id"]} & retrieved_ids(
        context
    )
    assert {item["episode_id"] for item in context.retrieval["events"]} == {english["episode_id"]}
    assert event(context, english["episode_id"])["current_state"] == "ended"
    assert "数学考试" not in context.memory_prompt


async def test_unrelated_key_cannot_supply_the_missing_content_topic(repository):
    noise = await repository.put("mislabelled", "我喜欢白开水", key="notes:紫晶山茶记录")

    context = await prepare(repository, "紫晶山茶记录")

    assert_no_recall(context)
    assert noise not in retrieved_ids(context)
    assert "白开水" not in context.memory_prompt


@pytest.mark.parametrize("title", ["记录", "颜色", "饮品", "喜好", "近期经历"])
async def test_literal_generic_title_is_a_real_topic_not_a_global_blacklist(repository, title):
    wanted = await repository.put("book", f"我收藏《{title}》", key="book", kind="knowledge")
    await repository.put("noise", "我保管园艺记录", key="notes")
    context = await prepare(repository, f"《{title}》这本书呢？")
    assert retrieved_ids(context) == {wanted}
    assert selected(context, wanted)["relevance_level"] == "explicit"
    assert selected(context, wanted)["relevance_basis"] == "literal_name"


async def test_broad_recall_is_still_checked_for_topic_weak_and_missing_evidence(
    repository, monkeypatch
):
    wanted = await repository.put("tea-topic", "我保管珊瑚薄荷茶记录", key="tea-topic")
    await repository.put("weak", "我保管园艺记录", key="weak")
    await repository.put("missing", "我喜欢蓝色", key="missing")
    original = repository.memory.candidates

    async def broad(owner, scope, **kwargs):
        return await original(owner, scope, **{**kwargs, "query": "记录 蓝色"})

    monkeypatch.setattr(repository.memory, "candidates", broad)
    context = await prepare(repository, "珊瑚薄荷茶记录")
    assert retrieved_ids(context) == {wanted}
    assert context.retrieval["relevance"] == {"weak_rejected": 1, "insufficient_rejected": 1}
    assert selected(context, wanted)["relevance_level"] == "explicit"
    assert selected(context, wanted)["confidence"] == repository.rows("memories")[0]["confidence"]


async def test_single_character_name_components_cannot_disappear_from_topic_evidence(
    repository, monkeypatch
):
    import nianqing.memory_relevance as policy

    wanted = await repository.put("tea-name", "我保管珊瑚薄荷茶记录", key="tea-name")
    wrong = await repository.put("ointment-name", "我保管珊瑚薄荷膏记录", key="ointment-name")
    original_cut = policy.jieba.lcut
    monkeypatch.setattr(
        policy.jieba,
        "lcut",
        lambda text: (
            ["珊瑚", "薄荷", "茶", "记录"] if text == "珊瑚薄荷茶记录" else original_cut(text)
        ),
    )
    original = repository.memory.candidates
    recalled = []

    async def broad(owner, scope, **kwargs):
        report = await original(owner, scope, **{**kwargs, "query": "珊瑚"})
        recalled.extend(item["memory_id"] for item in report["items"])
        return report

    monkeypatch.setattr(repository.memory, "candidates", broad)
    context = await prepare(repository, "珊瑚薄荷茶记录")
    assert wrong in recalled and retrieved_ids(context) == {wanted}
    assert context.retrieval["relevance"]["weak_rejected"] == 1


async def test_container_fields_and_bare_episode_uuid_are_not_topic_evidence(repository):
    root = await start(repository, topic="英语考试")
    await append(repository, root["episode_id"], "ended", "我参加的英语考试已经结束了")

    for index, query in enumerate((root["episode_id"], "episode_id", "sequence", "reported")):
        context = await prepare(repository, query, identifier=f"container-{index}")
        assert_no_recall(context)


async def test_uncertain_topic_is_metadata_and_generic_record_noise_is_excluded(repository):
    claim = await candidate(
        repository, "我可能喜欢紫晶山茶", identifier="pending-tea", key="preference:饮品"
    )
    noise = await repository.put("noise", "我保管星空观测记录", key="unrelated")

    context = await prepare(repository, "紫晶山茶记录")

    assert retrieved_ids(context) == {claim}
    item = selected(context, claim)
    assert item["status"] == "pending" and item["pending"] is True
    assert item["snippet"] is None and item["supports_current"] is False
    assert context.memories == [] and noise not in retrieved_ids(context)
    assert "我可能喜欢紫晶山茶" not in context.memory_prompt


async def test_relevant_conflicting_records_never_become_confirmed_facts(repository):
    root = await start(repository, "english", "我准备参加英语考试", topic="英语考试")
    first = await append(
        repository, root["episode_id"], "ninety", "我的考试成绩是90分", kind="result"
    )
    second = await append(
        repository,
        root["episode_id"],
        "eighty-eight",
        "我的考试成绩是88分",
        kind="result",
    )

    context = await prepare(repository, f"事件 {root['episode_id']} 英语考试记录")

    for step in (first, second):
        item = selected(context, step["step_id"])
        assert item["status"] == "conflict" and item["conflict"] is True
        assert item["snippet"] is None and item["supports_current"] is False
        assert step["step_id"] not in fact_ids(context)
    assert event(context, root["episode_id"])["current_state"] == "unknown"
    assert "我的考试成绩是90分" not in context.memory_prompt
    assert "我的考试成绩是88分" not in context.memory_prompt


async def test_relevance_still_requires_live_source_owner_scope_and_not_deleted(repository):
    wanted = await repository.put("wanted", "我保管紫晶山茶记录", key="own")
    await repository.put("other-owner", "我保管紫晶山茶记录", key="other", owner=OTHER)
    await repository.put("other-scope", "我保管紫晶山茶记录", key="group", scope=GROUP)
    deleted = await repository.put("deleted", "我保管紫晶山茶记录甲", key="deleted")
    revoked = await repository.put("revoked", "我保管紫晶山茶记录乙", key="revoked")
    failed = await repository.put("failed", "我保管紫晶山茶记录丙", key="failed")
    assert await repository.memory.delete(OWNER, PRIVATE, deleted)
    assert await repository.memory.revoke_source(OWNER, PRIVATE, revoked)
    with repository.store._connect() as conn:
        conn.execute("UPDATE events SET status='model_failed' WHERE id='failed'")

    context = await prepare(repository, "紫晶山茶记录")

    assert fact_ids(context) == retrieved_ids(context) == {wanted}
    assert not {deleted, revoked, failed} & retrieved_ids(context)


async def test_shared_relevant_record_is_accessible_only_until_sharing_is_revoked(repository):
    wanted = await repository.put("wanted", "我保管紫晶山茶记录", key="tea-notes")
    assert await repository.memory.share(OWNER, PRIVATE, wanted) == wanted

    context = await prepare(repository, "紫晶山茶记录", scope=GROUP, identifier="shared")

    assert fact_ids(context) == retrieved_ids(context) == {wanted}
    assert selected(context, wanted)["coverage"] == "shared_current_only"
    assert (
        await prepare(repository, "紫晶山茶记录", owner=OTHER, scope=GROUP, identifier="other")
    ).memories == []
    assert await repository.memory.share(OWNER, GROUP, wanted, revoke=True) == wanted
    assert not await repository.memory.context_valid(OWNER, GROUP, context)
    assert_no_recall(await prepare(repository, "紫晶山茶记录", scope=GROUP, identifier="revoked"))


async def test_default_disabled_and_explicit_false_keep_the_complete_legacy_context(
    repository, monkeypatch
):
    noise = await repository.put("noise", "我保管星空观测记录", key="unrelated")
    probe = AsyncMock(side_effect=AssertionError("disabled fusion searched candidates"))
    monkeypatch.setattr(repository.memory, "candidates", probe)

    default = await repository.memory.prepare(OWNER, PRIVATE, "紫晶山茶记录", turns=0)
    explicit = await repository.memory.prepare(OWNER, PRIVATE, "紫晶山茶记录", turns=0, fuse=False)

    assert Settings().memory_fusion_enabled is False
    assert default == explicit
    assert default.retrieval == {"status": "legacy"}
    assert fact_ids(default) == {noise}
    probe.assert_not_awaited()


async def test_relevance_reads_do_not_change_social_persona_goals_or_other_tables(repository):
    wanted = await repository.put("tea", "我喜欢紫晶山茶", key="preference:饮品")
    await repository.put("noise", "我保管星空观测记录", key="astronomy")
    persona = PersonaService(repository.store)
    await persona.ensure(Settings())
    assert await persona.change(
        "short_term", "focus", ["紫晶山茶"], [wanted], owner=OWNER, scope=PRIVATE
    )
    assert await GoalService(repository.store).create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="short_term",
            title="回顾紫晶山茶",
            reason="来自合成陈述",
            criteria="检查相关记录",
            evidence_ids=[wanted],
        ),
        repository.source("goal-source"),
    )
    with repository.store._connect() as conn:
        SocialService(repository.store).apply(
            conn,
            "tea",
            OWNER,
            PRIVATE,
            {
                "kind": "friendly",
                "emotion": "warmth",
                "intensity": 0.4,
                "importance": 0.4,
                "confidence": 1.0,
                "evidence": "我喜欢紫晶山茶",
            },
            wanted,
        )
        tables = [
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        ]
    active = request(repository, "read-only")
    before = {table: repository.rows(table) for table in tables}

    for query in ("紫晶山茶记录", "无关主题资料", "记录"):
        context = await repository.memory.prepare(
            OWNER,
            PRIVATE,
            query,
            turns=0,
            fuse=True,
            request_event=active,
            run_id=repository.run,
        )
        assert context.retrieval["status"] == "fused"

    assert {table: repository.rows(table) for table in tables} == before


@pytest.mark.parametrize("query", ["", "？", "记录", "信息", "内容", "资料", "历史", "有效"])
async def test_no_topic_or_only_generic_words_conservatively_return_empty(repository, query):
    await repository.put("noise", "我保存有效的历史资料和信息内容记录", key="archive")
    await repository.put("tea", "我喜欢紫晶山茶", key="preference:饮品")

    assert_no_recall(await prepare(repository, query))


@pytest.mark.parametrize(
    ("query", "statement", "key", "kind"),
    [
        ("我的喜好", "我喜欢紫晶山茶", "preference:饮品", "fact"),
        ("近期经历", "我参观了白鹭展览", "museum-visit", "recent_event"),
    ],
)
async def test_explicit_preference_and_recent_experience_categories_keep_recall(
    repository, query, statement, key, kind
):
    wanted = await repository.put("wanted", statement, key=key, kind=kind)
    noise = await repository.put("noise", "我保管松林资料", key="unrelated")

    context = await prepare(repository, query)

    assert wanted in retrieved_ids(context)
    assert noise not in retrieved_ids(context)
    assert statement in context.memory_prompt
