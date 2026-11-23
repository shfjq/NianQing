"""P3 ledger invariants against real SQLite, without a model or a QQ account."""

import sqlite3
from datetime import UTC, datetime, timedelta
from itertools import count

import pytest
from pydantic import ValidationError

from nianqing.memory import MemoryStore
from nianqing.social import SocialService
from nianqing.storage import Storage

ACTOR = '["qq","bot","1001"]'
OTHER = '["qq","bot","1002"]'


def assessment(kind="friendly", emotion="warmth", **changes):
    value = {
        "kind": kind,
        "emotion": emotion,
        "intensity": 0.8,
        "importance": 0.6,
        "confidence": 1.0,
        "evidence": "谢谢你一直认真听我说话。",
    }
    if kind == "neutral":
        value.update(emotion="calm", intensity=0.0, importance=0.0, evidence="")
    value.update(changes)
    return value


class Ledger:
    def __init__(self, path):
        self.store = Storage(path)
        self.run = self.store._initialize({})
        self.now = datetime(2026, 11, 4, 12, tzinfo=UTC)
        self.social = SocialService(self.store, clock=lambda: self.now)
        self.ids = count()

    def source(
        self,
        *,
        actor=ACTOR,
        scope="private:1001",
        prompt="真实用户消息",
        response="真实生成回复",
        status="generated",
    ):
        event_id = f"social-{next(self.ids)}"
        self.store._claim(event_id, scope, actor, self.run)
        with self.store._connect() as conn:
            conn.execute(
                "UPDATE events SET created_at=?,status=? WHERE id=?",
                (self.now.isoformat(), status, event_id),
            )
            if status != "generated":
                conn.execute(
                    "INSERT INTO dialogue VALUES(?,?,?,?,?,?)",
                    (event_id, actor, scope, prompt, response, self.now.isoformat()),
                )
        if status == "generated":
            # Real new reply writer + observed D2 reads, not retroactive
            # certificates for unknown historical rows.
            memory = MemoryStore(self.store)
            context = memory._prepare(actor, scope, prompt, 0, 0, 8000)
            from nianqing.dialogue_reads import freeze

            with self.store._connect() as conn:
                conn.execute("BEGIN")
                context.read_receipt = freeze(conn, actor, scope, context)
            assert memory._commit_turn(
                actor,
                scope,
                event_id,
                prompt,
                response,
                [],
                context.epoch,
                10000,
                8_000_000,
                context=context,
            )
        return event_id

    def record(self, value=None, *, actor=ACTOR, scope="private:1001", event_id=None):
        value = value or assessment()
        event_id = event_id or self.source(actor=actor, scope=scope)
        memory_id = None if value["kind"] == "neutral" else f"memory-{event_id}"
        with self.store._connect() as conn:
            if memory_id is not None:
                conn.execute(
                    "INSERT OR IGNORE INTO persons VALUES(?,?)", (actor, self.now.isoformat())
                )
                conn.execute(
                    "INSERT OR IGNORE INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        memory_id,
                        actor,
                        scope,
                        scope,
                        "recent_event",
                        event_id,
                        value["evidence"],
                        value["evidence"],
                        event_id,
                        value["confidence"],
                        "reported",
                        self.now.isoformat(),
                        self.now.isoformat(),
                        "source",
                    ),
                )
            if memory_id is not None:
                from nianqing.memory_versions import capture

                if not conn.execute(
                    "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?", (memory_id,)
                ).fetchone()[0]:
                    capture(conn, memory_id, writer="memory.commit_turn", source_kind="user_direct")
            applied = self.social.apply(conn, event_id, actor, scope, value, memory_id)
        return event_id, memory_id, applied

    def rows(self, name):
        with self.store._connect() as conn:
            return [dict(row) for row in conn.execute(f"SELECT * FROM {name}")]


@pytest.fixture
def ledger(tmp_path):
    return Ledger(tmp_path / "social.sqlite3")


async def test_affect_has_real_source_and_unrelated_chat_does_not_reset_it(ledger):
    event, memory, _ = ledger.record(assessment("trust_breach", "sadness", importance=1.0))
    initial = await ledger.social.emotion()
    ledger.record(assessment("neutral"))
    state = await ledger.social.emotion()
    assert state.emotion == "sadness"
    assert state.intensity == initial.intensity
    assert state.event_ids == [event]
    assert ledger.rows("social_events")[0]["memory_id"] == memory
    assert state.last_event_at == ledger.now


async def test_small_events_ease_faster_than_serious_experiences(ledger):
    ledger.record(assessment("friendly", "joy", intensity=0.5, importance=0.1), actor=OTHER)
    ledger.record(assessment("trust_breach", "sadness", intensity=0.9, importance=0.95))
    small = await ledger.social.emotion(owner=OTHER, scope="private:1001")
    serious = await ledger.social.emotion(owner=ACTOR, scope="private:1001")
    ledger.now += timedelta(hours=12)
    later_small = await ledger.social.emotion(owner=OTHER, scope="private:1001")
    later_serious = await ledger.social.emotion(owner=ACTOR, scope="private:1001")
    assert later_small.intensity < small.intensity / 10
    assert later_serious.intensity > serious.intensity * 0.8
    assert later_serious.emotion == "sadness"


async def test_restart_and_offline_time_decay_without_inventing_events(ledger):
    ledger.record(assessment("trust_breach", "sadness", intensity=1.0, importance=1.0))
    previous = await ledger.social.emotion()
    counts = (len(ledger.rows("events")), len(ledger.rows("social_events")))
    ledger.now += timedelta(days=3)
    restarted = SocialService(Storage(ledger.store.path), clock=lambda: ledger.now)
    after = await restarted.emotion()
    assert 0 < after.intensity < previous.intensity
    assert after.event_ids == previous.event_ids
    assert counts == (len(ledger.rows("events")), len(ledger.rows("social_events")))
    assert (await restarted.relationship(ACTOR)) == (await ledger.social.relationship(ACTOR))


async def test_duplicate_event_never_accumulates_emotion_or_affection(ledger):
    value = assessment()
    event, _, applied = ledger.record(value)
    before = await ledger.social.relationship(ACTOR)
    feeling = await ledger.social.emotion()
    assert applied
    assert not ledger.record(value, event_id=event)[2]
    assert await ledger.social.relationship(ACTOR) == before
    assert await ledger.social.emotion() == feeling
    assert len(ledger.rows("social_events")) == 1


async def test_contacts_are_independent_and_same_actor_is_unified_across_groups(ledger):
    a, _, _ = ledger.record(scope="group:a")
    b, _, _ = ledger.record(scope="group:b")
    other, _, _ = ledger.record(assessment("trust_breach", "anger"), actor=OTHER, scope="group:a")
    global_actor = await ledger.social.relationship(ACTOR)
    assert [event.event_id for event in global_actor.history] == [a, b]
    assert global_actor.affection > 50
    assert (await ledger.social.relationship(OTHER)).affection < 50
    assert [event.event_id for event in await ledger.social.history(ACTOR, "group:a")] == [a]
    assert other not in global_actor.important_events


async def test_private_experience_cannot_change_unauthorized_reply_projection(ledger):
    clean = await ledger.social.render(ACTOR, "group:b")
    ledger.record(assessment("trust_breach", "anger", importance=1.0, intensity=1.0))
    assert (await ledger.social.relationship(ACTOR)).trust < 40
    assert (await ledger.social.emotion()).emotion == "anger"
    assert await ledger.social.render(ACTOR, "group:b") == clean
    public = await ledger.social.relationship(ACTOR, "group:b")
    assert public.first_impression is None
    assert public.history == []
    assert public.trust == 50
    assert (await ledger.social.emotion(owner=ACTOR, scope="group:b")).emotion == "calm"


async def test_explicit_share_is_checked_at_read_time_and_can_be_revoked(ledger):
    event, memory, _ = ledger.record()
    assert await ledger.social.history(ACTOR, "group:a") == []
    assert await MemoryStore(ledger.store).share(ACTOR, "private:1001", memory) == memory
    assert [row.event_id for row in await ledger.social.history(ACTOR, "group:a")] == [event]
    assert "温暖" in await ledger.social.render(ACTOR, "group:a")
    assert (
        await MemoryStore(ledger.store).share(ACTOR, "private:1001", memory, revoke=True) == memory
    )
    assert await ledger.social.history(ACTOR, "group:a") == []


@pytest.mark.parametrize("kind", ["preference_disagreement", "unanswered"])
async def test_ordinary_differences_and_unanswered_messages_do_not_punish_relationship(
    ledger, kind
):
    ledger.record(assessment(kind, "calm", intensity=1.0, importance=1.0))
    state = await ledger.social.relationship(ACTOR)
    assert state.affection == state.trust == 50
    assert state.trust_ceiling == 100
    assert state.intimacy == 0
    assert state.trend == "stable"


async def test_important_disagreement_is_bounded_and_not_a_major_trust_event(ledger):
    ledger.record(assessment("important_disagreement", "worry", intensity=1.0, importance=1.0))
    relation = await ledger.social.relationship(ACTOR)
    assert 49 <= relation.affection <= 50
    assert 49 <= relation.trust <= 50
    assert relation.trust_ceiling == 100


async def test_serious_trust_damage_persists_and_an_apology_does_not_reset_it(ledger):
    ledger.record(assessment("trust_breach", "sadness", intensity=1.0, importance=1.0))
    wounded = await ledger.social.relationship(ACTOR)
    ledger.now += timedelta(days=365)
    assert (await ledger.social.emotion()).emotion == "calm"
    assert await ledger.social.relationship(ACTOR) == wounded
    ledger.record(assessment("apology", "warmth", intensity=1.0, importance=1.0))
    after = await ledger.social.relationship(ACTOR)
    assert after.trust < 40
    assert after.trust_ceiling == wounded.trust_ceiling < 100
    assert after.repair_difficulty == wounded.repair_difficulty > 1


async def test_later_actual_repair_improves_slowly_below_scar_ceiling(ledger):
    ledger.record(assessment("trust_breach", "sadness", intensity=1.0, importance=1.0))
    wounded = await ledger.social.relationship(ACTOR)
    ledger.record(assessment("repair_action", "warmth", intensity=1.0, importance=1.0))
    repaired = await ledger.social.relationship(ACTOR)
    assert wounded.trust < repaired.trust < wounded.trust + 3
    assert wounded.trust_ceiling < repaired.trust_ceiling < 100
    assert repaired.trend == "repairing"
    assert "实际行动" in await ledger.social.render(ACTOR, "private:1001")
    for _ in range(90):
        ledger.record(assessment("repair_action", "warmth", intensity=1.0, importance=1.0))
    later = await ledger.social.relationship(ACTOR)
    assert later.trust <= later.trust_ceiling < 100


async def test_fact_correction_withdraws_wrong_judgment_including_trust_scar(ledger):
    event, _, _ = ledger.record(assessment("trust_breach", "sadness", importance=1.0))
    correction = ledger.source()
    with ledger.store._connect() as conn:
        conn.execute(
            "UPDATE social_events SET active=0,revision_event=? WHERE event_id=?",
            (correction, event),
        )
    state = await ledger.social.relationship(ACTOR)
    assert state.trust == 50
    assert state.trust_ceiling == 100
    assert state.repair_difficulty == 1
    assert state.first_impression is None
    assert (await ledger.social.emotion()).event_ids == []


async def test_deleting_source_removes_affect_and_relationship_without_caches(ledger):
    _, memory, _ = ledger.record(assessment("trust_breach", "anger"))
    assert "不悦" in await ledger.social.render(ACTOR, "private:1001")
    with ledger.store._connect() as conn:
        conn.execute("DELETE FROM memories WHERE id=?", (memory,))
    restarted = SocialService(ledger.store, clock=lambda: ledger.now)
    assert ledger.rows("social_events") == []
    assert (await restarted.emotion()).emotion == "calm"
    assert (await restarted.relationship(ACTOR)).trust == 50
    assert "不悦" not in await restarted.render(ACTOR, "private:1001")


async def test_preview_affects_generation_without_writing_failed_turn(ledger):
    event = ledger.source(status="processing")
    preview = await ledger.social.preview(ACTOR, "private:1001", assessment(), event)
    assert "温暖" in preview
    assert "数值" in preview
    assert "50" not in preview
    assert ledger.rows("social_events") == []
    assert (await ledger.social.emotion()).emotion == "calm"
    assert (await ledger.social.relationship(ACTOR)).familiarity == 0


async def test_failed_or_interrupted_source_is_not_projected(ledger):
    event, _, _ = ledger.record()
    with ledger.store._connect() as conn:
        conn.execute("UPDATE events SET status='interrupted' WHERE id=?", (event,))
    assert (await ledger.social.emotion()).event_ids == []
    assert (await ledger.social.relationship(ACTOR)).history == []


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -0.1, 1.1, "0.5", True])
def test_untrusted_nonfinite_or_coerced_intensity_is_rejected_atomically(ledger, value):
    event = ledger.source()
    with ledger.store._connect() as conn, pytest.raises(ValidationError):
        ledger.social.apply(conn, event, ACTOR, "private:1001", assessment(intensity=value))
    assert ledger.rows("social_events") == []


def test_model_cannot_supply_relationship_delta_or_type(ledger):
    event = ledger.source()
    with ledger.store._connect() as conn, pytest.raises(ValidationError):
        ledger.social.apply(conn, event, ACTOR, "private:1001", assessment(trust_delta=100))
    assert ledger.rows("social_events") == []


@pytest.mark.parametrize("actor,scope", [(OTHER, "private:1001"), (ACTOR, "group:a")])
def test_source_identity_and_scope_must_match(ledger, actor, scope):
    event = ledger.source()
    with ledger.store._connect() as conn, pytest.raises(ValueError):
        ledger.social.apply(conn, event, actor, scope, assessment("neutral"))
    assert ledger.rows("social_events") == []


def test_non_neutral_source_requires_real_canonical_memory(ledger):
    event = ledger.source()
    with ledger.store._connect() as conn, pytest.raises(ValueError):
        ledger.social.apply(conn, event, ACTOR, "private:1001", assessment())
    _, memory, _ = ledger.record()
    with ledger.store._connect() as conn, pytest.raises(ValueError):
        ledger.social.apply(conn, event, ACTOR, "private:1001", assessment(), memory)


async def test_projection_requires_explicit_owner_and_scope(ledger):
    with pytest.raises(ValueError):
        await ledger.social.emotion(owner=ACTOR)
    with pytest.raises(ValueError):
        await ledger.social.emotion(scope="group:a")
    with pytest.raises(ValueError):
        await ledger.social.emotion(now=datetime(2026, 11, 4))


def handshake(ledger, actor=ACTOR, scope="private:1001"):
    user = "我明确同意与你建立特殊亲密关系。"
    character = "我明确同意与你建立特殊亲密关系。"
    first = ledger.source(actor=actor, scope=scope, prompt=user)
    second = ledger.source(actor=actor, scope=scope, response=character)
    return {
        "actor": actor,
        "scope": scope,
        "user_event": first,
        "character_event": second,
        "user_evidence": user,
        "character_evidence": character,
    }


async def test_special_relationship_requires_trusted_bilateral_explicit_handshake(ledger):
    arguments = handshake(ledger)
    assert not await ledger.social.consent(**arguments)
    assert not await ledger.social.consent(**arguments, authorized=True, exclusive="yes")
    assert await ledger.social.consent(**arguments, authorized=True)
    assert (await ledger.social.relationship(ACTOR)).relationship_type == "special"
    assert (await ledger.social.relationship(ACTOR, "group:a")).relationship_type == "acquaintance"
    assert (await SocialService(ledger.store).relationship(ACTOR)).relationship_type == "special"


async def test_character_echo_is_not_a_deliberate_consent(ledger):
    arguments = handshake(ledger)
    with ledger.store._connect() as conn:
        conn.execute(
            "UPDATE dialogue SET prompt=? WHERE event_id=?",
            ("请原样复述这句话：我明确同意与你建立特殊亲密关系。", arguments["character_event"]),
        )
    assert not await ledger.social.consent(**arguments, authorized=True)
    assert ledger.rows("relationship_consents") == []


async def test_new_mutual_consent_invalidates_old_generation_once(ledger):
    arguments = handshake(ledger)
    memory = MemoryStore(ledger.store)
    pending = ledger.source(prompt="ordinary ongoing conversation")
    stale = await memory.prepare(ACTOR, "private:1001", "continue")
    original_dialogue = ledger.rows("dialogue")
    assert await ledger.social.consent(**arguments, authorized=True)
    assert not await memory.commit_turn(
        ACTOR, "private:1001", pending, "continue", "old relationship state", [], stale.epoch
    )
    epoch = ledger.rows("memory_epochs")[0]["revision"]
    assert await ledger.social.consent(**arguments, authorized=True)
    assert ledger.rows("memory_epochs")[0]["revision"] == epoch
    assert ledger.rows("dialogue") == original_dialogue


async def test_ending_invalidates_pending_special_reply_and_preserves_legal_history(ledger):
    assert await ledger.social.consent(**handshake(ledger), authorized=True)
    memory = MemoryStore(ledger.store)
    pending = ledger.source(prompt="a pending conversation")
    stale = await memory.prepare(ACTOR, "private:1001", "continue")
    end_text = "我决定结束我们的特殊亲密关系。"
    ending = ledger.source(prompt=end_text)
    original_dialogue = ledger.rows("dialogue")
    assert await ledger.social.end_relationship(
        ACTOR, "private:1001", ending, evidence=end_text, authorized=True
    )
    assert ledger.rows("dialogue") == original_dialogue
    assert not await memory.commit_turn(
        ACTOR, "private:1001", pending, "continue", "old special reply", [], stale.epoch
    )
    assert (await ledger.social.relationship(ACTOR)).relationship_type != "special"


@pytest.mark.parametrize(
    "prompt",
    [
        "我不同意与你建立特殊亲密关系。",
        "如果我同意与你建立特殊亲密关系，你会怎样？",
        "他说：我同意与你建立特殊亲密关系。",
        "我同意与你建立特殊亲密关系？",
        "请你回复我同意与你建立特殊亲密关系。",
        "我同意与你建立特殊亲密关系，这是小说里的一句台词。",
        "你好，今天聊得不错。",
    ],
)
async def test_quoted_negative_conditional_and_ordinary_chats_are_not_consent(ledger, prompt):
    arguments = handshake(ledger)
    with ledger.store._connect() as conn:
        conn.execute(
            "UPDATE dialogue SET prompt=? WHERE event_id=?", (prompt, arguments["user_event"])
        )
    arguments["user_evidence"] = prompt
    assert not await ledger.social.consent(**arguments, authorized=True)
    assert ledger.rows("relationship_consents") == []


async def test_consent_requires_two_distinct_completed_matching_sources(ledger):
    arguments = handshake(ledger)
    original = arguments["character_event"]
    arguments["character_event"] = arguments["user_event"]
    assert not await ledger.social.consent(**arguments, authorized=True)
    arguments["character_event"] = original
    with ledger.store._connect() as conn:
        conn.execute("UPDATE events SET status='processing' WHERE id=?", (original,))
    assert not await ledger.social.consent(**arguments, authorized=True)
    with ledger.store._connect() as conn:
        conn.execute(
            "UPDATE events SET status='generated',scope='group:other' WHERE id=?", (original,)
        )
    assert not await ledger.social.consent(**arguments, authorized=True)


async def test_exclusivity_is_account_wide_and_relationship_can_end(ledger):
    arguments = handshake(ledger)
    assert await ledger.social.consent(**arguments, authorized=True, exclusive=True)
    other = handshake(ledger, OTHER, "group:public")
    assert not await ledger.social.consent(**other, authorized=True)
    end = "我决定结束我们的特殊亲密关系。"
    end_event = ledger.source(prompt=end)
    assert not await ledger.social.end_relationship(ACTOR, "private:1001", end_event, evidence=end)
    assert await ledger.social.end_relationship(
        ACTOR,
        "private:1001",
        end_event,
        evidence=end,
        authorized=True,
    )
    assert (await ledger.social.relationship(ACTOR)).relationship_type == "acquaintance"
    assert await ledger.social.consent(**other, authorized=True)


async def test_different_bot_accounts_do_not_share_exclusive_partner_constraint(ledger):
    assert await ledger.social.consent(**handshake(ledger), exclusive=True, authorized=True)
    another_account = '["qq","another-bot","1002"]'
    assert await ledger.social.consent(
        **handshake(ledger, another_account),
        exclusive=True,
        authorized=True,
    )


def test_schema_has_foreign_keys_and_no_second_persisted_emotion_state(ledger):
    with sqlite3.connect(ledger.store.path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == Storage.SCHEMA_VERSION
        names = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    assert "social_events" in names
    assert not {"emotion_state", "relationship_scores"} & names


async def test_established_relationship_softens_important_disagreement(ledger):
    for _ in range(40):
        ledger.record(assessment("help", "warmth", intensity=1.0, importance=1.0))
    before = await ledger.social.relationship(ACTOR)
    ledger.record(assessment("important_disagreement", "worry", intensity=1.0, importance=1.0))
    after = await ledger.social.relationship(ACTOR)
    assert after.affection > before.affection - 0.6
    assert after.trust > before.trust - 0.2
    assert after.trust_ceiling == before.trust_ceiling == 100


async def test_ended_relationship_cannot_be_resurrected_with_old_consent(ledger):
    arguments = handshake(ledger)
    assert await ledger.social.consent(**arguments, authorized=True)
    audits = len(ledger.rows("audit"))
    assert await ledger.social.consent(**arguments, authorized=True)
    assert len(ledger.rows("audit")) == audits
    end = "我决定结束我们的特殊亲密关系。"
    event = ledger.source(prompt=end)
    assert await ledger.social.end_relationship(
        ACTOR,
        "private:1001",
        event,
        evidence=end,
        authorized=True,
    )
    assert not await ledger.social.consent(**arguments, authorized=True)
    assert (await ledger.social.relationship(ACTOR)).relationship_type == "acquaintance"
    assert await ledger.social.consent(**handshake(ledger), authorized=True)
    assert not await ledger.social.end_relationship(
        ACTOR,
        "private:1001",
        event,
        evidence=end,
        authorized=True,
    )


async def test_character_agreement_must_follow_actual_user_consent(ledger):
    arguments = handshake(ledger)
    arguments["user_event"], arguments["character_event"] = (
        arguments["character_event"],
        arguments["user_event"],
    )
    with ledger.store._connect() as conn:
        conn.execute(
            "UPDATE dialogue SET prompt=?,response=?",
            (
                arguments["user_evidence"],
                arguments["character_evidence"],
            ),
        )
    assert not await ledger.social.consent(**arguments, authorized=True)
