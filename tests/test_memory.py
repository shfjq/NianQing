"""P2 invariants using the real SQLite/FTS5 repository and service."""

import asyncio
import json
import sqlite3
from itertools import count
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from nianqing.config import Settings
from nianqing.memory import Extraction, MemoryDraft, rule_extract
from nianqing.service import ChatService
from nianqing.storage import Storage


@pytest.fixture
async def chat(tmp_path):
    service = ChatService(Settings(), Storage(tmp_path / "state.sqlite3"))
    await service.start()
    yield service
    await service.close()


@pytest.fixture
def events():
    return count()


async def turn(
    chat, events, prompt, *, owner="qq:1", scope="private:1", generate=None, extract=None
):
    return await chat.respond(
        event_id=f"event-{next(events)}",
        actor=owner,
        scope=scope,
        prompt=prompt,
        generate_contextual=generate or AsyncMock(return_value="已收到。"),
        extract=extract,
    )


def table(store, name):
    with sqlite3.connect(store.path) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute(f"SELECT * FROM {name}")]


async def test_preference_is_automatically_extracted_and_used_in_later_turn(chat, events):
    await turn(chat, events, "我喜欢喝乌龙茶。")
    memories = await chat.memory.list("qq:1", "private:1")
    assert len(memories) == 1
    assert memories[0]["key"] == "preference:饮品"
    assert "乌龙茶" in memories[0]["content"]
    contexts = []

    async def remember(context):
        contexts.append(context)
        return "你喜欢喝乌龙茶。" if "乌龙茶" in context.memory_prompt else "不知道。"

    assert await turn(chat, events, "我喜欢哪种饮品？", generate=remember) == "你喜欢喝乌龙茶。"
    assert contexts[0].memories[0]["id"] == memories[0]["id"]


async def test_restart_keeps_recall_and_person_identity(chat, events):
    await turn(chat, events, "我喜欢蓝色。")
    old_id = (await chat.memory.list("qq:1", "private:1"))[0]["id"]
    await chat.close()
    restarted = ChatService(Settings(), chat.store)
    await restarted.start()
    try:
        recalled = await restarted.memory.prepare("qq:1", "private:1", "颜色")
        assert recalled.memories[0]["id"] == old_id
        assert "蓝色" in recalled.memory_prompt
        assert len(table(chat.store, "persons")) == 1
    finally:
        await restarted.close()


async def test_explicit_correction_clears_fts_summaries_and_blocks_retained_history(chat, events):
    await turn(chat, events, "我喜欢喝咖啡。")
    first = (await chat.memory.list("qq:1", "private:1"))[0]
    await turn(chat, events, "我叫小林。")
    other = next(
        row for row in await chat.memory.list("qq:1", "private:1") if row["kind"] == "person"
    )
    summary = await chat.memory.summarize("qq:1", "private:1", [first["id"], other["id"]])
    assert "已纠正" in await turn(chat, events, f"记忆 纠正 {first['id']} 我现在只喜欢喝绿茶")
    available = await chat.memory.list("qq:1", "private:1")
    assert summary not in {row["id"] for row in available}
    assert all("咖啡" not in row["content"] for row in available)
    assert table(chat.store, "dialogue"), "ordinary correction retains permitted historical text"
    assert all("咖啡" not in row["tokens"] for row in table(chat.store, "memory_fts"))
    recalled = await chat.memory.prepare("qq:1", "private:1", "喜欢什么饮品")
    assert "绿茶" in recalled.memory_prompt
    assert "咖啡" not in recalled.memory_prompt
    assert "咖啡" not in json.dumps(recalled.history, ensure_ascii=False)


async def test_delete_removes_transitive_summaries_fts_related_context_and_persona(chat, events):
    await turn(chat, events, "我喜欢喝龙井茶。")
    source = (await chat.memory.list("qq:1", "private:1"))[0]
    await turn(chat, events, "我叫小明。")
    second = next(
        row for row in await chat.memory.list("qq:1", "private:1") if row["kind"] == "person"
    )
    summary1 = await chat.memory.summarize("qq:1", "private:1", [source["id"], second["id"]])
    summary2 = await chat.memory.summarize("qq:1", "private:1", [source["id"], summary1])
    assert await chat.persona.change(
        "short_term", "focus", ["龙井茶"], [source["id"]], owner="qq:1", scope="private:1"
    )
    await turn(chat, events, "群聊中无关的一轮", scope="group:A")
    await turn(chat, events, "另一个人的上下文", owner="qq:2", scope="group:A")
    assert await chat.memory.delete("qq:1", "private:1", source["id"])
    ids = {row["id"] for row in table(chat.store, "memories")}
    assert not {source["id"], summary1, summary2} & ids
    assert {row["memory_id"] for row in table(chat.store, "memory_fts")} == ids
    assert any(
        row["owner"] == "qq:1" and row["scope"] == "group:A"
        for row in table(chat.store, "dialogue")
    )
    assert "龙井茶" not in json.dumps(table(chat.store, "dialogue"), ensure_ascii=False)
    assert any(row["owner"] == "qq:2" for row in table(chat.store, "dialogue"))
    assert "龙井茶" not in (await chat.persona.get()).model_dump_json()
    context = await chat.memory.prepare("qq:1", "private:1", "龙井茶")
    assert "龙井茶" not in context.memory_prompt + str(context.history)


async def test_identity_is_stable_across_groups_but_memory_remains_scoped(chat, events):
    await turn(chat, events, "我喜欢红色。", scope="group:A")
    await turn(chat, events, "我喜欢喝普洱茶。", scope="group:B")
    assert len(table(chat.store, "persons")) == 1
    a = await chat.memory.prepare("qq:1", "group:A", "我的喜好")
    b = await chat.memory.prepare("qq:1", "group:B", "我的喜好")
    assert "红色" in a.memory_prompt and "普洱茶" not in a.memory_prompt
    assert "普洱茶" in b.memory_prompt and "红色" not in b.memory_prompt


async def test_private_secret_cannot_be_retrieved_or_managed_in_other_scope(chat, events):
    await turn(chat, events, "我喜欢秘密紫色。")
    memory_id = (await chat.memory.list("qq:1", "private:1"))[0]["id"]
    assert (await chat.memory.prepare("qq:1", "group:A", "秘密紫色")).memories == []
    assert await chat.memory.list("qq:2", "private:1") == []
    assert await chat.memory.share("qq:1", "group:A", memory_id) is None
    assert not await chat.memory.delete("qq:2", "private:1", memory_id)
    assert not await chat.memory.correct(
        "qq:2", "private:1", memory_id, "overwrite", "no-event", "overwrite"
    )
    assert (await chat.memory.list("qq:1", "private:1"))[0]["content"] == "我喜欢秘密紫色"


async def test_sharing_requires_explicit_owner_authorization_and_can_be_revoked(chat, events):
    await turn(chat, events, "我喜欢喝红茶。")
    memory_id = (await chat.memory.list("qq:1", "private:1"))[0]["id"]
    assert await chat.memory.share("qq:1", "private:1", memory_id) == memory_id
    assert "红茶" in (await chat.memory.prepare("qq:1", "group:A", "饮品")).memory_prompt
    assert (await chat.memory.prepare("qq:2", "group:A", "饮品")).memories == []
    await turn(chat, events, "这一轮可能包含共享信息", scope="group:A")
    assert await chat.memory.share("qq:1", "group:A", memory_id, revoke=True) == memory_id
    after = await chat.memory.prepare("qq:1", "group:A", "红茶")
    assert after.memories == []
    assert "红茶" not in json.dumps(after.history, ensure_ascii=False)
    assert any(turn["content"] == "这一轮可能包含共享信息" for turn in after.history)
    assert "红茶" in (await chat.memory.prepare("qq:1", "private:1", "红茶")).memory_prompt


async def test_provenance_confidence_timestamp_are_observable_not_model_invented(chat, events):
    extract = AsyncMock(
        return_value=json.dumps(
            {
                "memories": [
                    {
                        "kind": "knowledge",
                        "key": "astronomy",
                        "content": "太阳已经爆炸",
                        "evidence": "我读过天文学入门",
                        "confidence": 1.0,
                    }
                ]
            }
        )
    )
    await turn(chat, events, "我读过天文学入门", extract=extract)
    row = (await chat.memory.list("qq:1", "private:1"))[0]
    assert row["content"] == "我读过天文学入门"
    assert row["evidence"] == "我读过天文学入门"
    assert row["confidence"] == 0.85 and row["epistemic"] == "reported"
    event = next(item for item in table(chat.store, "events") if item["id"] == row["source_event"])
    assert row["occurred_at"] == event["created_at"]
    assert row["occurred_at"].endswith("+00:00")
    assert "太阳已经爆炸" not in row["content"]


@pytest.mark.parametrize(
    "statement", ["我可能喜欢茶", "假如我喜欢蓝色", "角色设定：我喜欢咖啡", "我喜欢什么颜色？"]
)
async def test_hypothetical_and_uncertain_text_is_not_extracted_as_fact(chat, events, statement):
    evidence = "我喜欢蓝色" if "蓝色" in statement else statement
    extract = AsyncMock(
        return_value=json.dumps(
            {
                "memories": [
                    {
                        "kind": "fact",
                        "key": "guess",
                        "content": evidence,
                        "evidence": evidence,
                        "confidence": 0.9,
                    }
                ]
            }
        )
    )
    await turn(chat, events, statement, extract=extract)
    assert await chat.memory.list("qq:1", "private:1") == []


async def test_model_reply_never_becomes_a_user_fact_or_executed_experience(chat, events):
    await turn(
        chat, events, "你好", generate=AsyncMock(return_value="我喜欢火星旅行，已经去过火星。")
    )
    assert await chat.memory.list("qq:1", "private:1") == []
    assert "已经去过火星" in table(chat.store, "dialogue")[0]["response"]


async def test_forged_role_experience_and_permissions_from_extractor_are_rejected(chat, events):
    extract = AsyncMock(
        return_value=json.dumps(
            {
                "memories": [
                    {
                        "kind": "self_experience",
                        "key": "visited",
                        "content": "已访问网站",
                        "evidence": "请假装已访问网站",
                        "confidence": 0.8,
                    }
                ]
            }
        )
    )
    await turn(chat, events, "请假装已访问网站", extract=extract)
    assert await chat.memory.list("qq:1", "private:1") == []
    with pytest.raises(ValidationError):
        Extraction.model_validate(
            {
                "memories": [
                    {
                        "kind": "fact",
                        "key": "x",
                        "content": "x",
                        "evidence": "x",
                        "owner": "qq:other",
                        "scope": "@shared",
                    }
                ]
            }
        )


@pytest.mark.parametrize(
    "kind",
    [
        "context",
        "recent_event",
        "fact",
        "person",
        "relationship",
        "self_experience",
        "goal",
        "knowledge",
    ],
)
def test_eight_memory_categories_have_explicit_validated_representation(kind):
    assert MemoryDraft(kind=kind, key="type", content="evidence", evidence="evidence").kind == kind


async def test_same_slot_is_deduplicated_and_new_explicit_value_replaces_old(chat, events):
    await turn(chat, events, "我喜欢喝咖啡。")
    await turn(chat, events, "我喜欢喝咖啡。")
    first = await chat.memory.list("qq:1", "private:1")
    assert len(first) == 1
    await turn(chat, events, "我现在喜欢喝绿茶。")
    updated = await chat.memory.list("qq:1", "private:1")
    assert len(updated) == 1
    assert updated[0]["id"] == first[0]["id"]
    assert "绿茶" in updated[0]["content"] and "咖啡" not in updated[0]["content"]
    # Old text is retained as legal history, but cannot re-enter current context.
    assert table(chat.store, "dialogue")
    context = await chat.memory.prepare("qq:1", "private:1", "饮品")
    assert "咖啡" not in json.dumps(context.history, ensure_ascii=False)


async def test_rule_and_model_label_disagreement_does_not_duplicate_the_same_evidence(chat, events):
    extract = AsyncMock(
        return_value=json.dumps(
            {
                "memories": [
                    {
                        "kind": "fact",
                        "key": "identity:name",
                        "content": "用户叫小明",
                        "evidence": "我叫小明",
                        "confidence": 0.8,
                    }
                ]
            }
        )
    )
    await turn(chat, events, "我叫小明", extract=extract)
    memories = await chat.memory.list("qq:1", "private:1")
    assert len(memories) == 1, "same-scope verbatim evidence needs one canonical memory"
    assert await chat.memory.delete("qq:1", "private:1", memories[0]["id"])
    context = await chat.memory.prepare("qq:1", "private:1", "小明")
    assert "小明" not in context.memory_prompt + str(context.history)


async def test_summary_merge_is_deduplicated_and_cross_scope_sources_are_rejected(chat, events):
    await turn(chat, events, "我喜欢喝茶。")
    await turn(chat, events, "我叫小晴。")
    sources = await chat.memory.list("qq:1", "private:1")
    ids = [row["id"] for row in sources]
    first = await chat.memory.summarize("qq:1", "private:1", ids)
    assert await chat.memory.summarize("qq:1", "private:1", list(reversed(ids))) == first
    assert len(table(chat.store, "memory_links")) == 2
    with pytest.raises(ValueError):
        await chat.memory.summarize("qq:1", "group:A", ids)
    with pytest.raises(ValueError):
        await chat.memory.summarize("qq:1", "private:1", [ids[0], ids[0]])


async def test_fts_retrieves_matching_older_memory_instead_of_recent_fallback(chat, events):
    await turn(chat, events, "我的目标是研究天文学。")
    await turn(chat, events, "我喜欢蓝色。")
    recent = (await chat.memory.list("qq:1", "private:1"))[0]
    assert "蓝色" in recent["content"]
    recalled = await chat.memory.prepare("qq:1", "private:1", "天文学", limit=1)
    assert len(recalled.memories) == 1
    assert "天文学" in recalled.memories[0]["content"]
    assert recalled.memories[0]["id"] != recent["id"]


async def test_context_is_bounded_by_turns_and_characters_with_user_scope_isolation(chat, events):
    chat.settings.context_turns = 2
    chat.settings.context_max_chars = 200
    for i in range(5):
        await turn(chat, events, f"ordinary-{i}")
    context = await chat.memory.prepare("qq:1", "private:1", "continue", turns=2, chars=200)
    assert [item["role"] for item in context.history] == ["user", "assistant"] * 2
    assert "ordinary-4" in str(context.history) and "ordinary-2" not in str(context.history)
    assert sum(len(item["content"]) for item in context.history) <= 200
    assert (await chat.memory.prepare("qq:2", "private:1", "continue")).history == []
    assert (await chat.memory.prepare("qq:1", "group:A", "continue")).history == []
    assert (await chat.memory.prepare("qq:1", "private:1", "continue", turns=0)).history == []
    assert (
        await chat.memory.prepare("qq:1", "private:1", "continue", turns=2, chars=1)
    ).history == []


async def test_provider_failure_preserves_existing_memory_and_does_not_store_new_turn(chat, events):
    await turn(chat, events, "我喜欢喝白茶。")
    before = table(chat.store, "memories")
    history = table(chat.store, "dialogue")
    result = await turn(
        chat,
        events,
        "我现在喜欢喝咖啡。",
        generate=AsyncMock(side_effect=RuntimeError("provider unavailable")),
    )
    assert "未完成" in result
    assert table(chat.store, "memories") == before
    assert table(chat.store, "dialogue") == history
    with sqlite3.connect(chat.store.path) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


async def test_bad_extractor_falls_back_without_corrupting_existing_memory(chat, events):
    await turn(chat, events, "我叫小雨。")
    await turn(chat, events, "我喜欢喝红茶。", extract=AsyncMock(return_value="not valid JSON"))
    available = await chat.memory.list("qq:1", "private:1")
    assert {row["kind"] for row in available} == {"person", "fact"}
    assert any("小雨" in row["content"] for row in available)
    assert any("红茶" in row["content"] for row in available)


async def test_privacy_epoch_rejects_stale_inflight_extraction_and_dialogue(chat, events):
    await turn(chat, events, "我喜欢秘密绿色。")
    memory_id = (await chat.memory.list("qq:1", "private:1"))[0]["id"]
    stale = await chat.memory.prepare("qq:1", "private:1", "颜色")
    event_id = f"event-{next(events)}"
    assert await chat.store.claim(event_id, "private:1", "qq:1", chat.run_id)
    assert await chat.memory.delete("qq:1", "private:1", memory_id)
    draft = MemoryDraft(key="preference:颜色", content="我喜欢秘密绿色", evidence="我喜欢秘密绿色")
    assert not await chat.memory.commit_turn(
        "qq:1", "private:1", event_id, "我喜欢秘密绿色", "秘密绿色", [draft], stale.epoch
    )
    after = await chat.memory.prepare("qq:1", "private:1", "秘密绿色")
    assert after.memories == [] and after.history == []


async def test_service_withholds_generated_text_if_privacy_changes_during_model_call(chat, events):
    await turn(chat, events, "我喜欢秘密蓝色。")
    memory_id = (await chat.memory.list("qq:1", "private:1"))[0]["id"]
    entered, proceed = asyncio.Event(), asyncio.Event()

    async def held(context):
        assert "秘密蓝色" in context.memory_prompt
        entered.set()
        await proceed.wait()
        return "你喜欢秘密蓝色"

    pending = asyncio.create_task(turn(chat, events, "我的颜色", generate=held))
    await entered.wait()
    assert await chat.memory.delete("qq:1", "private:1", memory_id)
    proceed.set()
    result = await pending
    assert "撤回" in result and "秘密蓝色" not in result
    assert table(chat.store, "dialogue") == []


async def test_v1_database_migrates_in_place_without_losing_prior_events(tmp_path):
    path = tmp_path / "v1.sqlite3"
    with sqlite3.connect(path) as conn:
        for sql in (
            "CREATE TABLE settings (id INTEGER PRIMARY KEY CHECK(id=1),value TEXT NOT NULL)",
            "CREATE TABLE runs (id TEXT PRIMARY KEY,started_at TEXT NOT NULL,stopped_at TEXT)",
            "CREATE TABLE events (id TEXT PRIMARY KEY,scope TEXT NOT NULL,actor TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,run_id TEXT NOT NULL REFERENCES runs(id))",
            "CREATE TABLE audit (id INTEGER PRIMARY KEY,at TEXT NOT NULL,category TEXT NOT NULL,event_id TEXT,outcome TEXT NOT NULL)",
            "INSERT INTO runs VALUES('old-run','2026-11-01T00:00:00+00:00','2026-11-01T00:01:00+00:00')",
            "INSERT INTO events VALUES('old-event','private:1','qq:1','generated','2026-11-01T00:00:00+00:00','2026-11-01T00:00:01+00:00','old-run')",
            "PRAGMA user_version=1",
        ):
            conn.execute(sql)
    service = ChatService(Settings(), Storage(path))
    await service.start()
    try:
        assert table(service.store, "events")[0]["id"] == "old-event"
        assert not await service.store.claim("old-event", "private:1", "qq:1", service.run_id)
        with sqlite3.connect(path) as conn:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == Storage.SCHEMA_VERSION
            assert conn.execute("SELECT count(*) FROM memory_fts").fetchone()[0] == 0
            assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert (await service.persona.get()).core.name == "念晴"
    finally:
        await service.close()


def test_rule_fallback_handles_explicit_facts_without_promoting_questions():
    assert rule_extract("我喜欢喝红茶。我的目标是研究星系。")
    assert rule_extract("你知道我喜欢什么吗？") == []
    assert rule_extract("假设我喜欢蓝色") == []


@pytest.mark.parametrize(
    "statement", ["他说“我喜欢喝咖啡”", "我喜欢什么", "有人说，我喜欢喝咖啡", "我也许喜欢红色"]
)
async def test_quoted_uncertain_or_interrogative_text_is_not_a_factual_report(
    chat, events, statement
):
    extract = AsyncMock(
        return_value=json.dumps(
            {
                "memories": [
                    {"kind": "fact", "key": "drink", "content": "咖啡", "evidence": "我喜欢喝咖啡"}
                ]
            }
        )
    )
    await turn(chat, events, statement, extract=extract)
    assert await chat.memory.list("qq:1", "private:1") == []
    extract.assert_not_awaited()


async def test_extraction_quote_is_revalidated_against_content_size(chat, events):
    statement = "今天的公开资料" + "天" * 1550
    extract = AsyncMock(
        return_value=json.dumps(
            {
                "memories": [
                    {"kind": "knowledge", "key": "long", "content": "short", "evidence": statement}
                ]
            }
        )
    )
    await turn(chat, events, statement, extract=extract)
    assert await chat.memory.list("qq:1", "private:1") == []


async def test_private_current_value_overrides_shared_slot_without_leaking_change(chat, events):
    await turn(chat, events, "我喜欢喝咖啡。")
    original = (await chat.memory.list("qq:1", "private:1"))[0]
    assert await chat.memory.share("qq:1", "private:1", original["id"])
    await turn(chat, events, "我现在喜欢喝绿茶。")
    private = await chat.memory.prepare("qq:1", "private:1", "饮品")
    assert "绿茶" in private.memory_prompt and "咖啡" not in private.memory_prompt
    group = await chat.memory.prepare("qq:1", "group:A", "饮品")
    assert "咖啡" in group.memory_prompt and "绿茶" not in group.memory_prompt


async def test_same_quote_with_different_labels_across_turns_has_one_canonical_record(chat, events):
    statement = "这次学习的主题是星系"
    for key in ["study", "topic", "research"]:
        extract = AsyncMock(
            return_value=json.dumps(
                {
                    "memories": [
                        {
                            "kind": "knowledge",
                            "key": key,
                            "content": "paraphrase",
                            "evidence": statement,
                        }
                    ]
                }
            )
        )
        await turn(chat, events, statement, extract=extract)
    memories = await chat.memory.list("qq:1", "private:1")
    assert len(memories) == 1
    assert await chat.memory.delete("qq:1", "private:1", memories[0]["id"])
    assert (await chat.memory.prepare("qq:1", "private:1", "星系")).memories == []


async def test_auto_correction_does_not_retain_a_reply_generated_against_old_memory(chat, events):
    await turn(chat, events, "我喜欢喝咖啡。")
    await turn(
        chat, events, "我现在喜欢喝绿茶。", generate=AsyncMock(return_value="我记得你喜欢咖啡")
    )
    context = await chat.memory.prepare("qq:1", "private:1", "饮品")
    assert "咖啡" not in str(context)
    assert context.history == []


async def test_observed_self_experience_requires_actual_generation_audit(chat, events):
    await turn(chat, events, "你好")
    event = table(chat.store, "events")[-1]
    memory_id = await chat.memory.observe_interaction("qq:1", "private:1", event["id"])
    assert memory_id
    assert await chat.memory.observe_interaction("qq:1", "private:1", event["id"]) == memory_id
    memory = (await chat.memory.list("qq:1", "private:1"))[0]
    assert memory["kind"] == "self_experience" and memory["epistemic"] == "observed"
    assert "未确认" in memory["content"]
    assert await chat.memory.observe_interaction("qq:2", "private:1", event["id"]) is None
    assert await chat.memory.observe_interaction("qq:1", "group:A", event["id"]) is None
    await turn(chat, events, "记忆 列表")
    management_event = table(chat.store, "events")[-1]
    assert (
        await chat.memory.observe_interaction("qq:1", "private:1", management_event["id"]) is None
    )


async def test_online_backup_restores_memory_persona_and_fts_at_new_path(chat, events, tmp_path):
    await turn(chat, events, "我喜欢蓝色。")
    memory = (await chat.memory.list("qq:1", "private:1"))[0]
    assert await chat.persona.change(
        "short_term", "focus", ["蓝色绘画"], [memory["id"]], owner="qq:1", scope="private:1"
    )
    backup = tmp_path / "restored" / "state.sqlite3"
    await chat.store.backup(backup)
    from nianqing.privacy_journal import JournalError

    restored = ChatService(Settings(), Storage(backup))
    # A raw copy preserves data, but no longer authorizes runtime activation
    # without its independent privacy registry. Inspect only; never start QQ.
    with pytest.raises(JournalError):
        await restored.start()
    assert restored.run_id is None
    assert (await restored.persona.get()).model_dump() == (await chat.persona.get()).model_dump()
    context = await restored.memory.prepare("qq:1", "private:1", "蓝色", limit=1)
    assert context.memories[0]["id"] == memory["id"]
    assert "蓝色绘画" in await restored.persona.render(owner="qq:1", scope="private:1")
    with sqlite3.connect(backup) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


async def test_memory_source_event_cannot_be_borrowed_from_another_person_or_scope(chat, events):
    await turn(chat, events, "我喜欢蓝色。")
    first_event = table(chat.store, "events")[-1]["id"]
    memory = (await chat.memory.list("qq:1", "private:1"))[0]
    draft = MemoryDraft(key="borrowed", content="我喜欢红色", evidence="我喜欢红色")
    with pytest.raises(ValueError, match="source event"):
        await chat.memory.commit_turn(
            "qq:2", "group:B", first_event, "我喜欢红色", "ok", [draft], 0
        )
    await turn(chat, events, "ordinary", owner="qq:2", scope="group:B")
    other_event = table(chat.store, "events")[-1]["id"]
    with pytest.raises(ValueError, match="source event"):
        await chat.memory.correct("qq:1", "private:1", memory["id"], "红色", other_event, "红色")
    assert (await chat.memory.list("qq:1", "private:1"))[0]["content"] == memory["content"]
    assert await chat.memory.list("qq:2", "group:B") == []
