"""Synthetic bilateral consent provenance, never real QQ or a paid model."""

import asyncio
import json

import pytest

from nianqing.memory import MemoryDraft
from nianqing.social import SocialService
from tests.test_memory_versions import GROUP, OWNER, PRIVATE, Repository

AGREE = "我明确同意与你建立特殊亲密关系。"
END = "我决定结束我们的特殊亲密关系。"


@pytest.fixture
def repo(tmp_path):
    return Repository(tmp_path / "consents.sqlite3")


async def turn(repo, event, prompt, response="收到你的实际陈述。", *, remember=False):
    repo.source(event)
    context = await repo.memory.prepare(OWNER, PRIVATE, prompt, turns=0)
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    drafts = (
        [MemoryDraft(kind="recent_event", key=event, content=prompt, evidence=prompt)]
        if remember
        else []
    )
    assert await repo.memory.commit_turn(
        OWNER,
        PRIVATE,
        event,
        prompt,
        response,
        drafts,
        context.epoch,
        turns=6,
        context=context,
    )
    return next((r["id"] for r in repo.rows("memories") if r["key"] == event), None)


async def handshake(repo, *, suffix="", remember=False):
    first, second = "user-consent" + suffix, "character-consent" + suffix
    mid = await turn(repo, first, AGREE, remember=remember)
    await turn(repo, second, "你是否也同意这段明确关系？", AGREE)
    arguments = dict(
        actor=OWNER,
        scope=PRIVATE,
        user_event=first,
        character_event=second,
        user_evidence=AGREE,
        character_evidence=AGREE,
        authorized=True,
    )
    return arguments, mid


async def test_legacy_active_consent_is_not_trusted_current_relationship(repo):
    args, _ = await handshake(repo)
    with repo.store._connect() as conn:
        conn.execute(
            "INSERT INTO relationship_consents VALUES(?,?,?,?,0,1,NULL)",
            (OWNER, PRIVATE, args["user_event"], args["character_event"]),
        )
    assert (
        await SocialService(repo.store).relationship(OWNER, PRIVATE)
    ).relationship_type != "special"
    assert repo.rows("relationship_consents")[0]["active"] == 1


async def test_changed_dialogue_no_longer_supports_special_relationship(repo):
    args, _ = await handshake(repo)
    social = SocialService(repo.store)
    assert await social.consent(**args)
    with repo.store._connect() as conn:
        conn.execute(
            "UPDATE dialogue SET response='我并没有同意。' WHERE event_id=?",
            (args["character_event"],),
        )
    assert (await social.relationship(OWNER, PRIVATE)).relationship_type != "special"
    assert len(repo.rows("relationship_consents")) == 1


async def test_revoked_exact_source_no_longer_supports_special_relationship(repo):
    args, mid = await handshake(repo, remember=True)
    social = SocialService(repo.store)
    assert await social.consent(**args)
    with repo.store._connect() as conn:
        conn.execute("UPDATE memory_revisions SET status='retracted' WHERE memory_id=?", (mid,))
    assert (await social.relationship(OWNER, PRIVATE)).relationship_type != "special"


async def test_original_generated_body_cannot_be_replaced_before_handshake(repo):
    args, _ = await handshake(repo)
    with repo.store._connect() as conn:
        conn.execute(
            "UPDATE dialogue SET response='原本没有答应。' WHERE event_id=?",
            (args["character_event"],),
        )
    assert not await SocialService(repo.store).consent(**args)
    assert repo.rows("relationship_consents") == []
    assert not any(r["category"] == "consent_sources_v1" for r in repo.rows("audit"))


async def test_unknown_original_reply_is_not_certified_during_consent(repo):
    args, _ = await handshake(repo)
    with repo.store._connect() as conn:
        conn.execute(
            "DELETE FROM audit WHERE category='dialogue_origin_v1' AND event_id=?",
            (args["character_event"],),
        )
    before = repo.rows("audit")
    assert not await SocialService(repo.store).consent(**args)
    assert repo.rows("relationship_consents") == [] and repo.rows("audit") == before


async def test_exact_source_receipt_body_free_and_duplicate_consent_is_idempotent(repo):
    args, mid = await handshake(repo, remember=True)
    before_history = repo.rows("dialogue")
    social = SocialService(repo.store)
    assert all(await asyncio.gather(*(social.consent(**args) for _ in range(5))))
    proofs = [r for r in repo.rows("audit") if r["category"] == "consent_sources_v1"]
    assert len(proofs) == 1
    proof = json.loads(proofs[0]["outcome"])
    assert proof["actor"] == OWNER and proof["scope"] == PRIVATE
    assert {r["event_id"] for r in proof["sources"]} == {
        args["user_event"],
        args["character_event"],
    }
    assert any(
        r["memory_id"] == mid and r["revision_id"] == repo.revisions(mid)[0]["id"]
        for r in proof["reads"]
    )
    assert AGREE not in proofs[0]["outcome"]
    assert repo.rows("dialogue") == before_history
    assert repo.rows("social_events") == []
    assert (await social.relationship(OWNER, PRIVATE)).relationship_type == "special"
    assert (
        await SocialService(repo.store).relationship(OWNER, PRIVATE)
    ).relationship_type == "special"
    assert (await social.relationship(OWNER, GROUP)).relationship_type != "special"


async def test_legitimate_bounded_dialogue_trimming_preserves_original_consent(repo):
    args, _ = await handshake(repo)
    social = SocialService(repo.store)
    assert await social.consent(**args)
    for i in range(8):
        await turn(repo, f"normal-{i}", "合成普通聊天")
    assert not {args["user_event"], args["character_event"]}.intersection(
        row["event_id"] for row in repo.rows("dialogue")
    )
    assert (await social.relationship(OWNER, PRIVATE)).relationship_type == "special"


@pytest.mark.parametrize(
    "fault", ["origin", "legacy_unknown", "missing_reads", "active_row", "source_scope"]
)
async def test_changed_source_or_grant_metadata_never_uses_today_as_old_authority(repo, fault):
    args, _ = await handshake(repo)
    social = SocialService(repo.store)
    assert await social.consent(**args)
    with repo.store._connect() as conn:
        if fault == "origin":
            conn.execute(
                "DELETE FROM audit WHERE category='dialogue_origin_v1' AND event_id=?",
                (args["character_event"],),
            )
        elif fault == "legacy_unknown":
            conn.execute(
                "UPDATE dialogue_read_receipts SET status='legacy_unknown' WHERE event_id=?",
                (args["character_event"],),
            )
        elif fault == "missing_reads":
            conn.execute(
                "DELETE FROM dialogue_read_receipts WHERE event_id=?", (args["character_event"],)
            )
        elif fault == "active_row":
            conn.execute("UPDATE relationship_consents SET exclusive=1 WHERE actor=?", (OWNER,))
        else:
            conn.execute("UPDATE events SET scope=? WHERE id=?", (GROUP, args["character_event"]))
    proof_before = [r for r in repo.rows("audit") if r["category"] == "consent_sources_v1"]
    assert (await social.relationship(OWNER, PRIVATE)).relationship_type != "special"
    assert not await social.consent(**args)
    assert [r for r in repo.rows("audit") if r["category"] == "consent_sources_v1"] == proof_before


async def test_explicit_end_preserves_lawful_history_and_cannot_replay_old_grant(repo):
    args, _ = await handshake(repo)
    social = SocialService(repo.store)
    assert await social.consent(**args)
    await turn(repo, "end", END)
    before = repo.rows("dialogue")
    assert await social.end_relationship(OWNER, PRIVATE, "end", evidence=END, authorized=True)
    assert repo.rows("dialogue") == before
    assert not await social.end_relationship(OWNER, PRIVATE, "end", evidence=END, authorized=True)
    assert not await social.consent(**args)
    assert (await social.relationship(OWNER, PRIVATE)).relationship_type != "special"
    assert len([r for r in repo.rows("audit") if r["category"] == "consent_ended_v1"]) == 1


async def test_consent_proof_failure_rolls_back_grant_and_epoch(repo):
    args, _ = await handshake(repo)
    before = {name: repo.rows(name) for name in ("audit", "dialogue", "memory_epochs")}
    with repo.store._connect() as conn:
        conn.execute(
            "CREATE TRIGGER fail_consent_proof BEFORE INSERT ON audit WHEN NEW.category='consent_sources_v1' BEGIN SELECT RAISE(ABORT,'consent_proof_failure'); END"
        )
    with pytest.raises(Exception, match="consent_proof_failure"):
        await SocialService(repo.store).consent(**args)
    assert repo.rows("relationship_consents") == []
    assert {name: repo.rows(name) for name in before} == before


async def test_consent_depends_on_its_exact_upstream_history_versions(repo):
    await turn(repo, "prior", "合成上游实际输入")
    repo.source("user-consent")
    context = await repo.memory.prepare(OWNER, PRIVATE, AGREE, turns=6)
    await repo.memory.capture_reads(OWNER, PRIVATE, context)
    assert context.history
    assert await repo.memory.commit_turn(
        OWNER, PRIVATE, "user-consent", AGREE, "收到", [], context.epoch, turns=6, context=context
    )
    await turn(repo, "character-consent", "你的真实选择是什么？", AGREE)
    args = dict(
        actor=OWNER,
        scope=PRIVATE,
        user_event="user-consent",
        character_event="character-consent",
        user_evidence=AGREE,
        character_evidence=AGREE,
        authorized=True,
    )
    social = SocialService(repo.store)
    assert await social.consent(**args)
    with repo.store._connect() as conn:
        conn.execute("UPDATE dialogue SET response='未跟踪的上游改动' WHERE event_id='prior'")
    assert (await social.relationship(OWNER, PRIVATE)).relationship_type != "special"


async def test_private_source_delete_cleans_registered_consent_not_unrelated_history(repo):
    args, mid = await handshake(repo, remember=True)
    assert await SocialService(repo.store).consent(**args)
    assert await repo.memory.delete(OWNER, PRIVATE, mid)
    assert not any(r["category"] == "consent_sources_v1" for r in repo.rows("audit"))
    assert (
        await SocialService(repo.store).relationship(OWNER, PRIVATE)
    ).relationship_type != "special"


async def test_new_explicit_grant_preserves_unknown_old_control_row_without_certifying_it(repo):
    await turn(repo, "old-user", AGREE)
    await turn(repo, "old-character", "过去的单独事件", AGREE)
    with repo.store._connect() as conn:
        conn.execute(
            "INSERT INTO relationship_consents VALUES(?,?,?,?,1,0,?)",
            (OWNER, PRIVATE, "old-user", "old-character", "old-user"),
        )
    original = repo.rows("relationship_consents")[0]
    args, _ = await handshake(repo)
    assert await SocialService(repo.store).consent(**args)
    history = [
        json.loads(r["outcome"])
        for r in repo.rows("audit")
        if r["category"] == "consent_state_history_v1"
    ]
    assert len(history) == 1 and history[0]["state"] == original
    assert history[0]["classification"] == "historical_metadata"
    assert history[0]["authorizing"] is False and history[0]["original_proof_present"] is False
    assert repo.rows("relationship_consents")[0]["user_event"] == args["user_event"]


async def test_end_history_metadata_is_removed_with_private_evidence(repo):
    args, mid = await handshake(repo, remember=True)
    social = SocialService(repo.store)
    assert await social.consent(**args)
    await turn(repo, "end", END)
    assert await social.end_relationship(OWNER, PRIVATE, "end", evidence=END, authorized=True)
    assert any(r["category"] == "consent_state_history_v1" for r in repo.rows("audit"))
    assert await repo.memory.delete(OWNER, PRIVATE, mid)
    assert not any(
        r["category"] in {"consent_sources_v1", "consent_state_history_v1"}
        for r in repo.rows("audit")
    )


@pytest.mark.parametrize("phase", ["before_commit", "after_commit"])
async def test_process_exit_preserves_atomic_grant_and_repeat_is_not_a_new_effect(repo, phase):
    import subprocess
    import sys

    args, _ = await handshake(repo)
    source = """
import asyncio,os,sys,json
from pathlib import Path
from nianqing.storage import Storage
from nianqing.social import SocialService
from nianqing import consent_sources
path,phase,encoded=sys.argv[1:]
original=consent_sources.record
def record(*args,**kwargs):
    original(*args,**kwargs)
    if phase=='before_commit':os._exit(71)
consent_sources.record=record
assert asyncio.run(SocialService(Storage(Path(path))).consent(**json.loads(encoded)))
os._exit(72)
"""
    result = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "-c", source, str(repo.store.path), phase, json.dumps(args)],
        timeout=20,
        check=False,
        capture_output=True,
    )
    assert result.returncode == (71 if phase == "before_commit" else 72), result.stderr
    expected = int(phase == "after_commit")
    assert len(repo.rows("relationship_consents")) == expected
    assert len([r for r in repo.rows("audit") if r["category"] == "consent_sources_v1"]) == expected
    assert await SocialService(repo.store).consent(**args)
    assert len(repo.rows("relationship_consents")) == 1
    assert len([r for r in repo.rows("audit") if r["category"] == "consent_sources_v1"]) == 1


async def test_dependency_budget_exhaustion_cannot_create_unproven_grant(repo, monkeypatch):
    from nianqing import history_validation

    args, _ = await handshake(repo)
    monkeypatch.setattr(history_validation, "MAX_NODES", 0)
    assert not await SocialService(repo.store).consent(**args)
    assert repo.rows("relationship_consents") == []
    assert not any(r["category"] == "consent_sources_v1" for r in repo.rows("audit"))


async def test_real_auxiliary_none_does_not_retroactively_create_a_consent_cycle(repo):
    from nianqing import consent_sources
    from nianqing.config import Settings
    from nianqing.history_validation import HistoryValidator
    from nianqing.memory_recall import RecallView
    from nianqing.persona import PersonaService

    repo.memory.settings = Settings()
    persona, social = PersonaService(repo.store), SocialService(repo.store)
    await persona.ensure(Settings())

    async def rendered(event, prompt, response):
        repo.source(event)
        context = await repo.memory.prepare(OWNER, PRIVATE, prompt, turns=0)
        snapshot = await repo.memory.auxiliary_snapshot(OWNER, PRIVATE)
        context.persona_prompt = await persona.render(owner=OWNER, scope=PRIVATE)
        context.social_prompt = await social.render(OWNER, PRIVATE)
        await repo.memory.bind_auxiliary(OWNER, PRIVATE, context, snapshot)
        await repo.memory.capture_reads(OWNER, PRIVATE, context)
        assert await repo.memory.commit_turn(
            OWNER, PRIVATE, event, prompt, response, [], context.epoch, turns=6, context=context
        )
        return snapshot

    assert (await rendered("user", AGREE, "收到明确选择。"))["consent"] is None
    assert (await rendered("character", "这是你的真实选择吗？", AGREE))["consent"] is None
    arguments = dict(
        actor=OWNER,
        scope=PRIVATE,
        user_event="user",
        character_event="character",
        user_evidence=AGREE,
        character_evidence=AGREE,
        authorized=True,
    )
    assert await social.consent(**arguments)
    assert (await social.relationship(OWNER, PRIVATE)).relationship_type == "special"
    with repo.store._connect() as conn:
        conn.execute("BEGIN")
        assert consent_sources.snapshot(conn, OWNER, PRIVATE)
        assert HistoryValidator(RecallView(conn, OWNER, PRIVATE, Settings())).validate("character")
    current = await rendered("normal", "普通后续互动", "正常回应。")
    assert current["consent"] is not None
    with repo.store._connect() as conn:
        conn.execute("BEGIN")
        assert HistoryValidator(RecallView(conn, OWNER, PRIVATE, Settings())).validate("normal")
