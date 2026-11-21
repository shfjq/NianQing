"""Persona tests use SQLite and real evidence rows; no model or QQ account is needed."""

import json

import pytest
from pydantic import ValidationError

from nianqing.config import Settings
from nianqing.persona import PersonaService, PersonaState
from nianqing.storage import Storage, utc_now


@pytest.fixture
async def persona(tmp_path):
    store = Storage(tmp_path / "persona.sqlite3")
    # Persona writes now use the real version/permission contract. Preserve all
    # domain assertions while supplying actual migrated synthetic evidence.
    store._initialize({})
    service = PersonaService(store)
    await service.ensure(Settings())
    return service


def evidence(
    persona, identifier, *, owner="qq:123", scope="private:123", epistemic="reported", event=None
):
    conn = persona.store._connect()
    try:
        with conn:
            event = event or f"event-{identifier}"
            now = utc_now()
            origin = "private:123" if scope == "@shared" else scope
            run = conn.execute("SELECT id FROM runs LIMIT 1").fetchone()[0]
            conn.execute("INSERT OR IGNORE INTO persons VALUES(?,?)", (owner, now))
            conn.execute(
                "INSERT OR IGNORE INTO events VALUES(?,?,?,'generated',?,?,?)",
                (event, origin, owner, now, now, run),
            )
            conn.execute(
                "INSERT INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    identifier,
                    owner,
                    scope,
                    origin,
                    "fact",
                    identifier,
                    "我喜欢" + identifier,
                    "我喜欢" + identifier,
                    event,
                    0.7,
                    epistemic,
                    now,
                    now,
                    identifier,
                ),
            )
            if epistemic != "fictional":
                from nianqing.memory_versions import capture

                capture(conn, identifier, writer="synthetic_fixture", source_kind="user_direct")
    finally:
        conn.close()


async def test_core_configuration_affects_rendered_prompt_and_survives_restart(persona):
    configured = Settings(character_name="小晴", character_traits="喜欢提出基于证据的不同意见")
    initial = await persona.ensure(configured)
    restarted = PersonaService(Storage(persona.store.path))
    assert await restarted.get() == initial
    prompt = await restarted.render()
    assert "小晴" in prompt
    assert "喜欢提出基于证据的不同意见" in prompt
    assert "evolving" in prompt


async def test_ordinary_interaction_cannot_modify_core(persona):
    evidence(persona, "m1")
    previous = await persona.get()
    with pytest.raises(ValueError, match="Only supported"):
        await persona.change(
            "core", "traits", ["完全改变"], ["m1"], owner="qq:123", scope="private:123"
        )
    assert await persona.get() == previous


async def test_evolving_layer_requires_three_distinct_real_events(persona):
    for identifier in ("m1", "m2", "m3"):
        evidence(persona, identifier)
    assert not await persona.change(
        "evolving", "interests", ["天文学"], ["m1", "m2"], owner="qq:123", scope="private:123"
    )
    assert await persona.change(
        "evolving", "interests", ["天文学"], ["m1", "m2", "m3"], owner="qq:123", scope="private:123"
    )
    assert (await persona.get()).evolving.interests == ["天文学"]
    state = await PersonaService(persona.store).ensure(Settings())
    assert state.evolving.interests == ["天文学"]


async def test_repeated_memories_from_one_event_cannot_force_growth(persona):
    for identifier in ("m1", "m2", "m3"):
        evidence(persona, identifier, event="one-event")
    assert not await persona.change(
        "evolving",
        "opinions",
        ["改变观点"],
        ["m1", "m2", "m3"],
        owner="qq:123",
        scope="private:123",
    )


@pytest.mark.parametrize("epistemic", ["inferred", "fictional"])
async def test_inference_or_fiction_cannot_become_experience(persona, epistemic):
    evidence(persona, "m1", epistemic=epistemic)
    assert not await persona.change(
        "short_term", "focus", ["虚构经历"], ["m1"], owner="qq:123", scope="private:123"
    )
    assert (await persona.get()).short_term.focus == []


async def test_short_term_history_has_evidence_and_preserves_core(persona):
    evidence(persona, "m1")
    previous = await persona.get()
    assert await persona.change(
        "short_term", "focus", ["学习行星知识"], ["m1"], owner="qq:123", scope="private:123"
    )
    assert (await persona.get()).core == previous.core
    conn = persona.store._connect()
    try:
        row = conn.execute("SELECT * FROM persona_history WHERE layer='short_term'").fetchone()
        assert json.loads(row["evidence"]) == ["m1"]
        assert row["at"].endswith("+00:00")
    finally:
        conn.close()


async def test_persona_cannot_become_a_private_memory_leak(persona):
    evidence(persona, "m1")
    assert await persona.change(
        "short_term", "focus", ["私聊秘密主题"], ["m1"], owner="qq:123", scope="private:123"
    )
    assert "私聊秘密主题" in await persona.render("qq:123", "private:123")
    assert "私聊秘密主题" not in await persona.render("qq:123", "group:1")
    assert "私聊秘密主题" not in await persona.render("qq:456", "private:123")
    assert "私聊秘密主题" not in await persona.render()


async def test_explicit_shared_evidence_can_influence_persona_in_other_scope(persona):
    evidence(persona, "shared", scope="@shared")
    assert await persona.change(
        "short_term", "wishes", ["探索公开话题"], ["shared"], owner="qq:123", scope="private:123"
    )
    assert "探索公开话题" in await persona.render("qq:123", "group:1")
    assert "探索公开话题" not in await persona.render("qq:456", "group:1")


async def test_change_cannot_mix_owners_or_private_scopes(persona):
    evidence(persona, "other-owner", owner="qq:456")
    evidence(persona, "other-scope", scope="group:2")
    for identifier in ("other-owner", "other-scope", "missing"):
        assert not await persona.change(
            "short_term", "focus", ["越权信息"], [identifier], owner="qq:123", scope="private:123"
        )


async def test_forgetting_evidence_clears_persona_derivatives_and_history(persona):
    evidence(persona, "m1")
    assert await persona.change(
        "short_term", "focus", ["应被遗忘"], ["m1"], owner="qq:123", scope="private:123"
    )
    previous_core = (await persona.get()).core
    conn = persona.store._connect()
    try:
        with conn:
            assert PersonaService.purge_evidence(conn, ["m1"])
            conn.execute("DELETE FROM memories WHERE id='m1'")
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM persona_history WHERE layer='short_term'"
            ).fetchone()[0]
            == 0
        )
    finally:
        conn.close()
    state = await persona.get()
    assert state.core == previous_core
    assert state.short_term.focus == []
    assert "应被遗忘" not in await persona.render("qq:123", "private:123")


async def test_config_edit_preserves_other_layers_and_has_configuration_provenance(persona):
    evidence(persona, "m1")
    await persona.change(
        "short_term", "temporary_interests", ["音乐"], ["m1"], owner="qq:123", scope="private:123"
    )
    state = await persona.ensure(Settings(character_background="新的正式背景"))
    assert state.core.background == "新的正式背景"
    assert state.short_term.temporary_interests == ["音乐"]
    conn = persona.store._connect()
    try:
        records = conn.execute("SELECT evidence FROM persona_history WHERE layer='core'").fetchall()
        assert len(records) == 2
        assert all(json.loads(row["evidence"]) == {"source": "configuration"} for row in records)
    finally:
        conn.close()


@pytest.mark.parametrize("values", [[""], ["a" * 201], ["x"] * 17, "not-a-list"])
async def test_persona_change_payload_is_bounded_and_validated(persona, values):
    evidence(persona, "m1")
    with pytest.raises(ValidationError):
        await persona.change(
            "short_term", "focus", values, ["m1"], owner="qq:123", scope="private:123"
        )


async def test_corrupt_persona_is_rejected_instead_of_silently_reset(persona):
    conn = persona.store._connect()
    try:
        with conn:
            conn.execute("UPDATE persona SET value=? WHERE id=1", ('{"invalid":true}',))
    finally:
        conn.close()
    with pytest.raises(ValidationError):
        await persona.get()
    with pytest.raises(ValidationError):
        await persona.ensure(Settings())


def test_model_defaults_do_not_share_mutable_lists():
    from nianqing.persona import CorePersona

    core = CorePersona(name="晴", background="", traits="", values="", principles="")
    one, two = PersonaState(core=core), PersonaState(core=core)
    one.evolving.interests.append("天文学")
    assert two.evolving.interests == []
