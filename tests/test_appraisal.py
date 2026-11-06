"""P3 source interpretation, transactional integration and schema compatibility."""

import json
import sqlite3
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError
from schema_fixtures import remove_v2_extensions_for_legacy_fixture

from nianqing.appraisal import Appraisal, rule_appraise, validate_proposal
from nianqing.config import Settings
from nianqing.service import ChatService
from nianqing.storage import Storage


@pytest.mark.parametrize(
    "statement,kind",
    [
        ("谢谢你一直认真倾听", "friendly"),
        ("我理解你的想法", "understanding"),
        ("我已帮你完成检查", "help"),
        ("我向你道歉", "apology"),
        ("我的偏好和你不同", "preference_disagreement"),
        ("我不喜欢这个颜色", "preference_disagreement"),
        ("我们在这个重要问题上有分歧", "important_disagreement"),
        ("我故意欺骗了你", "trust_breach"),
        ("我已经撤下泄露的资料", "repair_action"),
    ],
)
def test_real_explicit_interactions_have_bounded_grounded_interpretation(statement, kind):
    value = rule_appraise(statement)
    assert value.kind == kind
    assert value.evidence in statement
    assert 0 <= value.intensity <= 1 and 0 <= value.importance <= 1


@pytest.mark.parametrize(
    "statement",
    [
        "我故意欺骗了你是假的",
        "我故意欺骗了你这句话不是真的",
        "我不会谢谢你",
        "我没说对不起",
        "我没有辱骂你",
        "她怀疑我故意欺骗了你",
        "他说：我故意欺骗了你",
        "假设我故意欺骗了你",
        "我故意欺骗了你吗",
        "这是台词：我故意欺骗了你",
        "我不是向你道歉",
        "不用道歉",
        "没有谢谢你",
        "今天没有收到回复",
        "他以为我故意骗了你",
        "普通天气消息",
    ],
)
def test_denials_questions_quotes_and_ordinary_silence_are_not_accusations(statement):
    assert rule_appraise(statement).kind == "neutral"


def test_model_cannot_override_real_conflict_with_unbounded_or_unfounded_state():
    statement = "感谢你认真倾听"
    base = Appraisal()
    value = {
        "kind": "friendly",
        "emotion": "warmth",
        "intensity": 1.0,
        "importance": 1.0,
        "confidence": 1.0,
        "evidence": statement,
    }
    accepted = validate_proposal(json.dumps(value), statement, base)
    assert accepted.kind == "friendly"
    assert accepted.intensity <= 0.35 and accepted.importance <= 0.4
    assert validate_proposal(json.dumps({**value, "emotion": "anger"}), statement, base) == base
    for kind in ["trust_breach", "repair_action", "important_disagreement", "unanswered"]:
        rejected = {**value, "kind": kind}
        if kind == "unanswered":
            rejected.update(emotion="calm", intensity=0.0, importance=0.0)
        assert validate_proposal(json.dumps(rejected), statement, base) == base
    assert validate_proposal(json.dumps({**value, "confidence": 0.1}), statement, base) == base
    assert validate_proposal(json.dumps({**value, "evidence": "invented"}), statement, base) == base
    denied = {**value, "kind": "disrespect", "emotion": "sadness", "evidence": "辱骂你"}
    assert validate_proposal(json.dumps(denied), "我没有辱骂你", base) == base


@pytest.mark.parametrize(
    "patch",
    [
        {"trust_delta": -100},
        {"actor": "other"},
        {"scope": "@shared"},
        {"relationship_type": "special"},
        {"intensity": 1.1},
        {"confidence": float("nan")},
    ],
)
def test_model_cannot_supply_critical_state_fields(patch):
    with pytest.raises(ValidationError):
        Appraisal.model_validate(
            {"kind": "friendly", "emotion": "warmth", "evidence": "谢谢你", **patch}
        )


async def test_social_apply_failure_rolls_back_memory_context_and_relation(tmp_path, monkeypatch):
    chat = ChatService(Settings(), Storage(tmp_path / "state.sqlite3"))
    await chat.start()
    original = chat.social.apply

    def fail_after_write(*args, **kwargs):
        original(*args, **kwargs)
        raise sqlite3.OperationalError("controlled failure")

    monkeypatch.setattr(chat.social, "apply", fail_after_write)
    try:
        answer = await chat.respond(
            event_id="failure",
            actor="qq:1",
            scope="private:1",
            prompt="谢谢你",
            generate=AsyncMock(return_value="正常回复"),
        )
        assert "未完成" in answer
        with chat.store._connect() as conn:
            for table in ("memories", "dialogue", "social_events"):
                assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
            assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert (await chat.social.relationship("qq:1")).first_impression is None
    finally:
        await chat.close()


async def test_distinct_thanks_are_separate_real_events_but_replay_is_suppressed(tmp_path):
    chat = ChatService(Settings(), Storage(tmp_path / "state.sqlite3"))
    await chat.start()
    try:
        for event_id in ["one", "two", "two"]:
            await chat.respond(
                event_id=event_id,
                actor="qq:1",
                scope="private:1",
                prompt="谢谢你",
                generate=AsyncMock(return_value="不客气"),
            )
        assert len(await chat.social.history("qq:1", "private:1")) == 2
        with chat.store._connect() as conn:
            assert conn.execute("SELECT count(*) FROM memories").fetchone()[0] == 2
    finally:
        await chat.close()


async def test_schema2_upgrade_preserves_memory_persona_without_inventing_social_history(tmp_path):
    path = tmp_path / "v2.sqlite3"
    chat = ChatService(Settings(), Storage(path))
    await chat.start()
    await chat.respond(
        event_id="legacy",
        actor="qq:1",
        scope="private:1",
        prompt="我喜欢蓝色",
        generate=AsyncMock(return_value="已收到"),
    )
    persona = (await chat.persona.get()).model_dump()
    memory = await chat.memory.list("qq:1", "private:1")
    await chat.close()
    # Reconstruct the actual pre-P3 schema; all P2 tables and data remain intact.
    with sqlite3.connect(path) as conn:
        for table in (
            "tool_calls",
            "qq_operations",
            "qq_requests",
            "qq_contacts",
            "qq_inbound",
            "activity_decisions",
            "activity_triggers",
            "activity_budget",
            "recoveries",
            "runtime_state",
            "activities",
            "goal_history",
            "goals",
        ):
            conn.execute(f"DROP TABLE {table}")
        remove_v2_extensions_for_legacy_fixture(conn)
        conn.execute("DROP TABLE relationship_consents")
        conn.execute("DROP TABLE social_events")
        conn.execute("PRAGMA user_version=2")
    restarted = ChatService(Settings(), Storage(path))
    await restarted.start()
    try:
        assert await restarted.memory.list("qq:1", "private:1") == memory
        assert (await restarted.persona.get()).model_dump() == persona
        assert (await restarted.social.emotion()).emotion == "calm"
        assert await restarted.social.history("qq:1", "private:1") == []
        with restarted.store._connect() as conn:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == Storage.SCHEMA_VERSION
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        await restarted.close()
