"""Trusted auxiliary receipts use synthetic sources, never a QQ or model API."""

import copy
import json

import pytest
from test_claim_evidence import GROUP, OWNER, PRIVATE, Repository

from nianqing import dialogue_auxiliary as auxiliary
from nianqing.appraisal import Appraisal, rule_appraise
from nianqing.config import Settings
from nianqing.goals import GoalDraft, GoalService
from nianqing.persona import PersonaService
from nianqing.social import SocialService


@pytest.fixture
async def repository(tmp_path):
    repository = Repository(tmp_path / "auxiliary.sqlite3")
    await PersonaService(repository.store).ensure(Settings())
    return repository


def snapshot(repository, settings=None, *, owner=OWNER, scope=PRIVATE, static_only=False):
    with repository.store._connect() as conn:
        conn.execute("BEGIN")
        return auxiliary.snapshot(
            conn, owner, scope, settings or Settings(), static_only=static_only
        )


def valid(repository, manifest, settings=None, *, owner=OWNER, scope=PRIVATE):
    with repository.store._connect() as conn:
        conn.execute("BEGIN")
        return auxiliary.validate(conn, owner, scope, settings or Settings(), manifest)


def social(repository, event_id="neutral", **options):
    repository.source(event_id, **options)
    with repository.store._connect() as conn:
        SocialService(repository.store).apply(
            conn, event_id, options.get("owner", OWNER), options.get("scope", PRIVATE), Appraisal()
        )


async def goal(repository, identifier="goal", *, evidence=(), title="学习琥珀花茶知识"):
    repository.source(identifier)
    return await GoalService(repository.store).create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="short_term",
            title=title,
            reason="真实合成经历",
            criteria="完成合成目标",
            evidence_ids=list(evidence),
        ),
        identifier,
    )


async def test_static_persona_and_neutral_social_are_bounded_known_inputs(repository):
    social(repository)
    before = {
        table: repository.rows(table)
        for table in ("persona", "persona_history", "social_events", "goals", "memories")
    }
    manifest = snapshot(repository)
    assert manifest["format"] == 1 and manifest["memories"] == []
    assert len(manifest["social"]) == 1 and manifest["social"][0]["event_id"] == "neutral"
    assert valid(repository, manifest)
    assert {table: repository.rows(table) for table in before} == before


async def test_new_unrelated_social_event_does_not_change_frozen_validation(repository):
    social(repository, "first")
    manifest = snapshot(repository)
    social(repository, "later")
    assert snapshot(repository) != manifest
    assert valid(repository, manifest)


async def test_new_goal_is_not_retroactively_added_to_old_receipt(repository):
    initial = await goal(repository, title="原有的合成目标")
    manifest = snapshot(repository)
    await goal(repository, "new-goal", title="另一个合成目标")
    assert len(snapshot(repository)["goals"]) == 2
    assert manifest["goals"][0]["id"] == initial.id
    assert valid(repository, manifest)


async def test_goal_exact_source_and_memory_versions_are_retained_without_body(repository):
    memory = await repository.put("evidence", "我喜欢琥珀花茶")
    created = await goal(repository, evidence=[memory])
    manifest = snapshot(repository)
    assert manifest["goals"][0]["id"] == created.id
    assert manifest["goals"][0]["source_event"] == "goal"
    assert manifest["memories"][0]["memory_id"] == memory
    assert manifest["memories"][0]["revision_id"] == repository.revisions(memory)[-1]["id"]
    assert "琥珀花茶" not in json.dumps(manifest, ensure_ascii=False)
    assert valid(repository, manifest)
    await repository.put("new-evidence", "我现在喜欢星空花茶")
    assert not valid(repository, manifest)


async def test_bound_goal_progress_change_invalidates_old_manifest(repository):
    created = await goal(repository)
    manifest = snapshot(repository)
    with repository.store._connect() as conn:
        conn.execute("UPDATE goals SET progress=0.25 WHERE id=?", (created.id,))
    assert not valid(repository, manifest)


async def test_visible_persona_change_binds_its_precise_evidence(repository):
    memory = await repository.put("evidence", "我喜欢琥珀花茶")
    assert await PersonaService(repository.store).change(
        "short_term", "focus", ["探索合成资料"], [memory], owner=OWNER, scope=PRIVATE
    )
    manifest = snapshot(repository)
    assert len(manifest["persona"]["changes"]) == 1
    assert manifest["persona"]["changes"][0]["refs"] == [memory]
    assert valid(repository, manifest)
    with repository.store._connect() as conn:
        conn.execute("UPDATE events SET status='failed' WHERE id='evidence'")
    assert not valid(repository, manifest)
    with pytest.raises(auxiliary.InvalidAuxiliary):
        snapshot(repository)


async def test_other_scope_persona_evidence_is_not_given_new_access(repository):
    memory = await repository.put("private-evidence", "我喜欢琥珀花茶")
    assert await PersonaService(repository.store).change(
        "short_term", "focus", ["探索合成资料"], [memory], owner=OWNER, scope=PRIVATE
    )
    group = snapshot(repository, scope=GROUP)
    assert group["memories"] == [] and group["persona"]["changes"] == []
    assert valid(repository, group, scope=GROUP)
    assert not valid(repository, group, owner="qq:another", scope=GROUP)


@pytest.mark.parametrize("mutation", ["failed", "inactive", "changed"])
async def test_bound_social_source_and_row_changes_are_detected(repository, mutation):
    social(repository)
    manifest = snapshot(repository)
    with repository.store._connect() as conn:
        if mutation == "failed":
            conn.execute("UPDATE events SET status='failed' WHERE id='neutral'")
        elif mutation == "inactive":
            conn.execute("UPDATE social_events SET active=0 WHERE event_id='neutral'")
        else:
            conn.execute("UPDATE social_events SET intensity=0.5 WHERE event_id='neutral'")
    assert not valid(repository, manifest)


async def test_active_legacy_consent_cannot_be_promoted_by_the_auxiliary_reader(repository):
    repository.source("consent-user")
    repository.source("consent-character")
    with repository.store._connect() as conn:
        conn.execute(
            "INSERT INTO relationship_consents VALUES(?,?,?,?,0,1,NULL)",
            (OWNER, PRIVATE, "consent-user", "consent-character"),
        )
    manifest = snapshot(repository)
    assert manifest["consent"] is None
    assert (
        await SocialService(repository.store).relationship(OWNER, PRIVATE)
    ).relationship_type != "special"
    assert len(repository.rows("relationship_consents")) == 1
    assert not [r for r in repository.rows("audit") if r["category"] == "consent_sources_v1"]


async def test_social_bound_is_real_not_silent_truncation(repository, monkeypatch):
    social(repository, "one")
    social(repository, "two")
    monkeypatch.setattr(auxiliary, "MAX_ROWS", 1)
    with pytest.raises(auxiliary.UnavailableAuxiliary, match="budget"):
        snapshot(repository)


async def test_core_settings_and_tampered_capsule_are_rejected(repository):
    manifest = snapshot(repository)
    changed = Settings(character_name="另一角色")
    assert not valid(repository, manifest, changed)
    malformed = copy.deepcopy(manifest)
    malformed["memories"] = [{"memory_id": "invented"}]
    assert not valid(repository, malformed)
    malformed = copy.deepcopy(manifest)
    malformed["arbitrary_private_text"] = "不允许的额外字段"
    assert not valid(repository, malformed)


async def test_snapshot_requires_a_consistent_read_transaction(repository):
    with repository.store._connect() as conn, pytest.raises(auxiliary.UnavailableAuxiliary):
        auxiliary.snapshot(conn, OWNER, PRIVATE, Settings())


async def test_static_only_omits_invalid_dynamic_persona_evidence(repository):
    memory = await repository.put("evidence", "我喜欢琥珀花茶")
    assert await PersonaService(repository.store).change(
        "short_term", "focus", ["探索合成资料"], [memory], owner=OWNER, scope=PRIVATE
    )
    with repository.store._connect() as conn:
        conn.execute("UPDATE events SET status='failed' WHERE id='evidence'")
    with pytest.raises(auxiliary.InvalidAuxiliary):
        snapshot(repository)
    manifest = snapshot(repository, static_only=True)
    assert manifest["mode"] == "static_only"
    assert manifest["persona"]["changes"] == manifest["memories"] == []
    assert manifest["social"] == manifest["goals"] == []
    assert memory not in json.dumps(manifest)
    assert valid(repository, manifest)


async def test_static_only_rejects_core_changes_and_injected_dynamic_evidence(repository):
    manifest = snapshot(repository, static_only=True)
    assert valid(repository, manifest)
    malformed = copy.deepcopy(manifest)
    malformed["social"] = [{"id": "unverified"}]
    assert not valid(repository, malformed)
    await PersonaService(repository.store).ensure(Settings(character_name="新角色"))
    assert not valid(repository, manifest)


async def test_static_only_manifest_ignores_new_dynamic_goals_and_social_events(repository):
    manifest = snapshot(repository, static_only=True)
    await goal(repository)
    social(repository)
    assert snapshot(repository, static_only=True) == manifest
    assert valid(repository, manifest)


async def test_disabled_affect_never_binds_unused_social_inputs(repository):
    social(repository)
    settings = Settings(affect_enabled=False)
    manifest = snapshot(repository, settings)
    assert manifest["social"] == [] and manifest["consent"] is None
    with repository.store._connect() as conn:
        conn.execute("UPDATE events SET status='failed' WHERE id='neutral'")
    assert valid(repository, manifest, settings)


async def test_new_visible_persona_experience_does_not_invalidate_old_core_only_input(repository):
    before = snapshot(repository)
    memory = await repository.put("new-persona-evidence", "我喜欢琥珀花茶")
    assert await PersonaService(repository.store).change(
        "short_term", "temporary_interests", ["研究合成花茶"], [memory], owner=OWNER, scope=PRIVATE
    )
    after = snapshot(repository)
    assert after != before  # A rendering-time change is still observable.
    assert before["persona"]["changes"] == []
    assert after["persona"]["changes"][0]["refs"] == [memory]
    assert valid(repository, before)


async def test_captured_persona_history_row_cannot_disappear_or_change_source(repository):
    memory = await repository.put("bound-persona-evidence", "我喜欢琥珀花茶")
    persona = PersonaService(repository.store)
    assert await persona.change(
        "short_term", "focus", ["原有合成关注"], [memory], owner=OWNER, scope=PRIVATE
    )
    before = snapshot(repository)
    assert await persona.change(
        "short_term", "focus", ["新的合成关注"], [memory], owner=OWNER, scope=PRIVATE
    )
    assert snapshot(repository) != before
    assert valid(repository, before)  # Legal later state does not rewrite earlier evidence.
    bound_id = before["persona"]["changes"][0]["id"]
    with repository.store._connect() as conn:
        conn.execute("DELETE FROM persona_history WHERE id=?", (bound_id,))
    assert not valid(repository, before)


async def test_canonical_friendly_quote_is_supported_without_promoting_it_to_verified_fact(
    repository,
):
    memory = await repository.put(
        "friendly-source", "谢谢你", kind="recent_event", key="social:friendly-source"
    )
    revision = repository.revisions(memory)[-1]
    assert revision["source_kind"] == "unconfirmed" and revision["epistemic"] == "reported"
    with repository.store._connect() as conn:
        SocialService(repository.store).apply(
            conn, "friendly-source", OWNER, PRIVATE, rule_appraise("谢谢你"), memory_id=memory
        )
    manifest = snapshot(repository)
    assert manifest["memories"][0]["memory_id"] == memory
    assert valid(repository, manifest)
    assert repository.revisions(memory)[-1] == revision
    with repository.store._connect() as conn:
        conn.execute("UPDATE events SET status='failed' WHERE id='friendly-source'")
    assert not valid(repository, manifest)
