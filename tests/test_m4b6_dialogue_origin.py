"""Real reply writes bind original bodies atomically; no synthetic backfill."""

import pytest

from nianqing.dialogue_origin import CATEGORY, read
from tests.test_dialogue_reads import commit
from tests.test_dialogue_reads import prepare as prepare_unobserved
from tests.test_memory_versions import OWNER, PRIVATE, Repository


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "origin.sqlite3")


def original(repository, event):
    with repository.store._connect() as conn:
        conn.execute("BEGIN")
        return read(conn, event, OWNER, PRIVATE)


async def prepare(repository, event, **options):
    context = await prepare_unobserved(repository, event, **options)
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    return context


async def test_real_new_reply_has_body_free_original_and_idempotent_receipt(repository):
    ctx = await prepare(repository, "fresh", turns=0)
    assert await commit(repository, "fresh", ctx, prompt="一条私人输入", reply="一条私人输出")
    proof = original(repository, "fresh")
    assert proof and proof["event_id"] == "fresh"
    assert "私人" not in str(proof)
    rows = [r for r in repository.rows("audit") if r["category"] == CATEGORY]
    assert await commit(repository, "fresh", ctx, prompt="一条私人输入", reply="一条私人输出")
    assert [r for r in repository.rows("audit") if r["category"] == CATEGORY] == rows


@pytest.mark.parametrize("fault", ["response", "prompt", "receipt", "missing", "duplicate"])
async def test_mutating_origin_or_reads_never_uses_today_state_as_original(repository, fault):
    ctx = await prepare(repository, "fresh", turns=0)
    assert await commit(repository, "fresh", ctx)
    before = original(repository, "fresh")
    assert before
    with repository.store._connect() as conn:
        if fault in {"response", "prompt"}:
            conn.execute(f"UPDATE dialogue SET {fault}='not the original' WHERE event_id='fresh'")
        elif fault == "receipt":
            conn.execute("UPDATE dialogue_read_receipts SET at='changed' WHERE event_id='fresh'")
        elif fault == "missing":
            conn.execute("DELETE FROM audit WHERE category=?", (CATEGORY,))
        else:
            conn.execute(
                "INSERT INTO audit(at,category,event_id,outcome) SELECT at,category,event_id,outcome FROM audit WHERE category=?",
                (CATEGORY,),
            )
    assert original(repository, "fresh") is None


async def test_origin_and_reply_rollback_if_origin_registration_fails(repository):
    ctx = await prepare(repository, "fresh", turns=0)
    before = repository.rows("dialogue"), repository.rows("dialogue_read_receipts")
    with repository.store._connect() as conn:
        conn.execute(
            "CREATE TRIGGER origin_failure BEFORE INSERT ON audit WHEN NEW.category='dialogue_origin_v1' BEGIN SELECT RAISE(ABORT,'origin-failure'); END"
        )
    with pytest.raises(Exception, match="origin-failure"):
        await commit(repository, "fresh", ctx)
    assert (repository.rows("dialogue"), repository.rows("dialogue_read_receipts")) == before
    assert not [r for r in repository.rows("audit") if r["category"] == CATEGORY]


async def test_pruning_is_not_privacy_deletion_but_source_deletion_cleans_original(repository):
    mid = await repository.put("root", "我喜欢星图茶")
    ctx = await prepare(repository, "reply", query="星图茶", turns=0)
    assert await commit(repository, "reply", ctx)
    proof = original(repository, "reply")
    assert proof
    with repository.store._connect() as conn:
        conn.execute("DELETE FROM dialogue WHERE event_id='reply'")
    assert original(repository, "reply") == proof
    assert await repository.memory.delete(OWNER, PRIVATE, mid)
    assert original(repository, "reply") is None
    assert not [
        r
        for r in repository.rows("audit")
        if r["category"] == CATEGORY and r["event_id"] == "reply"
    ]
