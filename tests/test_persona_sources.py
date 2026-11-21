"""B2-B2-A trusted writer proofs: actual SQLite state, synthetic inputs only."""

import asyncio
import json
import sqlite3

import pytest
from test_dialogue_auxiliary import snapshot, valid
from test_memory_versions import GROUP, OWNER, PRIVATE, Repository
from test_safe_recovery import backup, checkpoint, rows

from nianqing import persona_sources
from nianqing.config import Settings
from nianqing.persona import PersonaService
from nianqing.recovery import RecoveryManager
from nianqing.storage import Storage

PRIVATE_VALUE = "私有计划标记七四九"


@pytest.fixture
async def repository(tmp_path):
    repository = Repository(tmp_path / "writer-sources.sqlite3")
    repository.memory.settings = Settings()
    await PersonaService(repository.store).ensure(Settings())
    return repository


async def change(repository, memory, *, owner=OWNER, scope=PRIVATE):
    return await PersonaService(repository.store).change(
        "short_term", "focus", [PRIVATE_VALUE], [memory], owner=owner, scope=scope
    )


def receipts(repository):
    return [row for row in repository.rows("audit") if row["category"] == persona_sources.CATEGORY]


async def test_write_records_actual_version_source_owner_scene_and_purpose_without_body(repository):
    memory = await repository.put("actual-input", "我喜欢私有花茶")
    assert await change(repository, memory)
    record = receipts(repository)[0]
    proof = json.loads(record["outcome"])
    history = repository.rows("persona_history")[-1]
    head = repository.revisions(memory)[-1]
    assert record["event_id"] == history["id"]
    assert proof["writer"] == "persona.change" and proof["purpose"] == "short_term.focus"
    assert (proof["owner"], proof["scope"]) == (OWNER, PRIVATE)
    assert proof["inputs"] == [
        {
            "memory_id": memory,
            "revision_id": head["id"],
            "source_event": "actual-input",
            "origin_scope": PRIVATE,
            "source_kind": "user_direct",
            "epistemic": "reported",
            "writer": "memory.commit_turn",
            "snapshot": [[memory, head["id"], PRIVATE]],
            "basis": [
                {
                    "memory_id": memory,
                    "revision_id": head["id"],
                    "source_event": "actual-input",
                    "origin_scope": PRIVATE,
                    "source_kind": "user_direct",
                    "epistemic": "reported",
                    "writer": "memory.commit_turn",
                }
            ],
        }
    ]
    assert "私有花茶" not in record["outcome"] and PRIVATE_VALUE not in record["outcome"]
    assert "API" not in record["outcome"]
    assert repository.revisions(memory) == [head]  # No fact/confidence mutation.
    assert PRIVATE_VALUE in await PersonaService(repository.store).render(OWNER, PRIVATE)


@pytest.mark.parametrize("source_kind", ["third_party", "ai_inference"])
async def test_untrusted_source_cannot_become_a_persona_experience(repository, source_kind):
    memory = await repository.put("actual-input", "我喜欢茶")
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE memory_revision_provenance SET source_kind=? WHERE revision_id=?",
            (source_kind, repository.revisions(memory)[0]["id"]),
        )
    assert not await change(repository, memory)
    assert receipts(repository) == []
    assert (await PersonaService(repository.store).get()).short_term.focus == []


@pytest.mark.parametrize("mutation", ["actor", "scope", "status", "version"])
async def test_write_refuses_invalid_source_or_untracked_version(repository, mutation):
    memory = await repository.put("actual-input", "我喜欢茶")
    with repository.store._connect() as conn:
        if mutation == "version":
            conn.execute("UPDATE memories SET content='无版本更改' WHERE id=?", (memory,))
        else:
            value = {"actor": "qq:other", "scope": GROUP, "status": "failed"}[mutation]
            conn.execute(f"UPDATE events SET {mutation}=? WHERE id='actual-input'", (value,))
    assert not await change(repository, memory)
    assert receipts(repository) == []


async def test_complete_dependency_chain_is_frozen_not_just_the_given_id(repository):
    root = await repository.put("root", "我喜欢茶", key="preference:茶")
    derived = await repository.put("derived", "我喜欢天文学", key="preference:兴趣")
    with repository.store._connect() as conn:
        conn.execute("INSERT INTO memory_links VALUES(?,?)", (root, derived))
    assert await change(repository, derived)
    proof = json.loads(receipts(repository)[0]["outcome"])
    assert {item[0] for item in proof["inputs"][0]["snapshot"]} == {root, derived}
    with repository.store._connect() as conn:
        conn.execute("UPDATE events SET status='failed' WHERE id='root'")
    assert PRIVATE_VALUE not in await PersonaService(repository.store).render(OWNER, PRIVATE)
    assert not await change(repository, derived)


async def test_writer_budget_exhaustion_is_a_refusal_not_partial_registration(
    repository, monkeypatch
):
    from nianqing import dialogue_auxiliary

    root = await repository.put("root", "我喜欢茶", key="preference:茶")
    derived = await repository.put("derived", "我喜欢天文学", key="preference:兴趣")
    with repository.store._connect() as conn:
        conn.execute("INSERT INTO memory_links VALUES(?,?)", (root, derived))
    monkeypatch.setattr(dialogue_auxiliary, "MAX_REFS", 1)
    assert not await change(repository, derived)
    assert receipts(repository) == []
    assert (await PersonaService(repository.store).get()).short_term.focus == []


async def test_existing_c2_confirmation_remains_usable_without_promoting_its_container(repository):
    from test_claim_evidence import candidate, confirm, withdraw

    claim = await candidate(repository)
    confirmed = await confirm(repository, claim)
    repository.store._finish("confirm", "generated", "synthetic_fixture")
    assert await change(repository, confirmed["memory_id"])
    assert PRIVATE_VALUE in await PersonaService(repository.store).render(OWNER, PRIVATE)
    assert (
        next(row for row in repository.rows("memories") if row["id"] == claim)["epistemic"]
        == "inferred"
    )
    await withdraw(repository, claim)
    assert PRIVATE_VALUE not in await PersonaService(repository.store).render(OWNER, PRIVATE)


@pytest.mark.parametrize("kind", ["unconfirmed", "system_observation"])
async def test_accepted_input_keeps_its_original_source_kind_and_epistemic(repository, kind):
    memory = await repository.put("actual-input", "我喜欢茶")
    with repository.store._connect() as conn:
        conn.execute(
            "UPDATE memory_revision_provenance SET source_kind=? WHERE revision_id=?",
            (kind, repository.revisions(memory)[0]["id"]),
        )
    assert await change(repository, memory)
    proof = json.loads(receipts(repository)[0]["outcome"])["inputs"][0]
    assert proof["source_kind"] == kind and proof["epistemic"] == "reported"
    assert repository.revisions(memory)[0]["source_kind"] == kind
    assert repository.revisions(memory)[0]["epistemic"] == "reported"


@pytest.mark.parametrize("operation", ["version", "revoke", "delete", "unshare"])
async def test_stale_basis_cannot_rebind_or_reenter_auxiliary_context(repository, operation):
    memory = await repository.put("actual-input", "我喜欢茶")
    if operation == "unshare":
        assert await repository.memory.share(OWNER, PRIVATE, memory)
    assert await change(repository, memory)
    manifest = snapshot(repository)
    if operation == "version":
        assert await repository.put("changed", "我现在喜欢咖啡") == memory
    elif operation == "revoke":
        assert await repository.memory.revoke_source(OWNER, PRIVATE, memory)
    elif operation == "delete":
        assert await repository.memory.delete(OWNER, PRIVATE, memory)
    else:
        assert await repository.memory.share(OWNER, PRIVATE, memory, revoke=True)
    assert not valid(repository, manifest)
    projected = await PersonaService(repository.store).render(OWNER, PRIVATE)
    if operation == "version":
        assert PRIVATE_VALUE in projected  # A lawful past experience remains real.
    else:
        assert PRIVATE_VALUE not in projected
    if operation in {"delete", "revoke"}:
        assert receipts(repository) == []


async def test_shared_proof_grants_no_new_identity_or_scene_permission(repository):
    memory = await repository.put("actual-input", "我喜欢茶")
    assert await change(repository, memory)
    service = PersonaService(repository.store)
    assert PRIVATE_VALUE not in await service.render(OWNER, GROUP)
    assert PRIVATE_VALUE not in await service.render("qq:other", PRIVATE)
    assert not await change(repository, memory, owner="qq:other")
    assert not await change(repository, memory, scope=GROUP)


async def test_missing_legacy_proof_stays_unknown_without_rewriting_persisted_state(repository):
    memory = await repository.put("actual-input", "我喜欢茶")
    assert await change(repository, memory)
    original = repository.rows("persona")
    with repository.store._connect() as conn:
        conn.execute("DELETE FROM audit WHERE category=?", (persona_sources.CATEGORY,))
    assert PRIVATE_VALUE not in await PersonaService(repository.store).render(OWNER, PRIVATE)
    assert repository.rows("persona") == original
    assert receipts(repository) == []  # No retrospective attribution to today's head.
    safe = await repository.memory.auxiliary_snapshot(OWNER, PRIVATE)
    assert safe["mode"] == "static_only"


@pytest.mark.parametrize("mutation", ["purpose", "owner", "version", "duplicate", "invalid"])
async def test_corrupt_or_misbound_proof_is_not_an_authorization(repository, mutation):
    memory = await repository.put("actual-input", "我喜欢茶")
    assert await change(repository, memory)
    receipt = receipts(repository)[0]
    proof = json.loads(receipt["outcome"])
    if mutation == "purpose":
        proof["purpose"] = "evolving.interests"
    elif mutation == "owner":
        proof["owner"] = "qq:other"
    elif mutation == "version":
        proof["inputs"][0]["revision_id"] = "unverifiable"
    with repository.store._connect() as conn:
        if mutation == "duplicate":
            conn.execute(
                "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
                tuple(receipt[key] for key in ("at", "category", "event_id", "outcome")),
            )
        else:
            conn.execute(
                "UPDATE audit SET outcome=? WHERE id=?",
                ("unreadable" if mutation == "invalid" else json.dumps(proof), receipt["id"]),
            )
    assert PRIVATE_VALUE not in await PersonaService(repository.store).render(OWNER, PRIVATE)


async def test_repeat_and_concurrent_writes_are_idempotent_and_preserve_domain_state(repository):
    memory = await repository.put("actual-input", "我喜欢茶")
    before = {name: repository.rows(name) for name in ("memories", "social_events", "goals")}
    assert all(await asyncio.gather(*(change(repository, memory) for _ in range(4))))
    assert len(receipts(repository)) == 1
    assert len(repository.rows("persona_history")) == 2  # Core plus one actual change.
    assert {name: repository.rows(name) for name in before} == before
    restarted = PersonaService(Storage(repository.store.path))
    assert PRIVATE_VALUE in await restarted.render(OWNER, PRIVATE)
    with repository.store._connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


async def test_receipt_insert_failure_rolls_back_persona_and_history(repository):
    memory = await repository.put("actual-input", "我喜欢茶")
    before = {name: repository.rows(name) for name in ("persona", "persona_history", "audit")}
    with repository.store._connect() as conn:
        conn.execute(
            "CREATE TRIGGER fail_source BEFORE INSERT ON audit "
            "WHEN new.category='persona_sources_v1' BEGIN SELECT RAISE(ABORT,'synthetic'); END"
        )
    with pytest.raises(sqlite3.IntegrityError, match="synthetic"):
        await change(repository, memory)
    assert {name: repository.rows(name) for name in before} == before


async def test_privacy_delete_rolls_back_if_proof_cleanup_fails(repository):
    memory = await repository.put("actual-input", "我喜欢茶")
    assert await change(repository, memory)
    before = {
        name: repository.rows(name)
        for name in ("memories", "persona", "persona_history", "memory_revisions")
    }
    with repository.store._connect() as conn:
        conn.execute(
            "CREATE TRIGGER fail_source_delete BEFORE DELETE ON audit "
            "WHEN old.category='persona_sources_v1' BEGIN SELECT RAISE(ABORT,'synthetic'); END"
        )
    with pytest.raises(sqlite3.IntegrityError, match="synthetic"):
        await repository.memory.delete(OWNER, PRIVATE, memory)
    assert {name: repository.rows(name) for name in before} == before
    assert len(receipts(repository)) == 1
    # Durable pending intent is intentionally not reconciled by this stage.


async def test_quarantined_old_backup_also_cleans_new_persona_proof(repository, tmp_path):
    memory = await repository.put("actual-input", "我喜欢私有花茶")
    assert await change(repository, memory)
    source, _ = await backup(repository, tmp_path)
    assert await repository.memory.delete(OWNER, PRIVATE, memory)
    assert receipts(repository) == []
    manager = RecoveryManager(repository.store)
    trusted = checkpoint(repository)
    restored = await manager.prepare_restore(
        source, tmp_path / "isolated.sqlite3", trusted_checkpoint=trusted
    )
    destination = restored["database_path"]
    assert rows(destination, "memories") == []
    assert not any(
        row["category"] == persona_sources.CATEGORY for row in rows(destination, "audit")
    )
    assert PRIVATE_VALUE not in str(rows(destination, "persona"))
    checked = await manager.preflight_restore(restored, trusted_checkpoint=trusted)
    assert checked["activation_enabled"] is False
    assert any(row["category"] == persona_sources.CATEGORY for row in rows(source, "audit"))


async def test_gate_diagnostic_is_body_free_and_does_not_weaken_rejection(repository, caplog):
    memory = await repository.put("actual-input", "我喜欢私有花茶")
    context = await repository.memory.prepare(OWNER, PRIVATE, "私有花茶")
    assert memory in context.recall_state["memories"]
    with repository.store._connect() as conn:
        conn.execute("UPDATE events SET status='failed' WHERE id='actual-input'")
    with caplog.at_level("DEBUG", logger="nianqing.memory"):
        assert not await repository.memory.context_valid(OWNER, PRIVATE, context)
    assert "memory_context_rejected:memory_version_or_permission" in caplog.text
    assert "私有花茶" not in caplog.text and OWNER not in caplog.text
