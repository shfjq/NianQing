"""Cleanup is checked independently: leftover proof metadata blocks reconciliation."""

import pytest

from nianqing.privacy_reconciliation import ReconciliationError
from nianqing.recovery import RecoveryError
from nianqing.recovery_privacy import inspect
from tests.test_privacy_reconciliation import (
    intent,
    pending_committed,
    reconcile,
    rows,
)
from tests.test_privacy_reconciliation import role as role


async def test_online_pending_reconciliation_rejects_orphan_original_until_removed(
    role, monkeypatch
):
    original = next(r for r in rows(role, "audit") if r["category"] == "dialogue_origin_v1")
    identifier = await pending_committed(role, monkeypatch)
    assert not [r for r in rows(role, "audit") if r["category"] == "dialogue_origin_v1"]
    with role.store._connect() as c:
        c.execute(
            "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
            tuple(original[k] for k in ("at", "category", "event_id", "outcome")),
        )
    with pytest.raises(ReconciliationError, match="residual|unverified"):
        await reconcile(role, identifier)
    assert not [
        r
        for r in role.store.privacy_journal.load()
        if r["kind"] == "completed" and r["event_id"] == identifier
    ]
    with role.store._connect() as c:
        c.execute("DELETE FROM audit WHERE category='dialogue_origin_v1'")
    assert await reconcile(role, identifier)
    assert not rows(role, "memories")


async def test_isolated_residual_checker_detects_old_origin_with_exact_deletion_scope(
    role, monkeypatch
):
    original = next(r for r in rows(role, "audit") if r["category"] == "dialogue_origin_v1")
    await pending_committed(role, monkeypatch)
    with role.store._connect() as c:
        c.execute(
            "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
            tuple(original[k] for k in ("at", "category", "event_id", "outcome")),
        )
        with pytest.raises(RecoveryError, match="origin_remaining"):
            inspect(c, [intent(role)])


async def test_unverifiable_registered_consent_is_not_reported_as_clean(role):
    with role.store._connect() as c:
        c.execute(
            "INSERT INTO audit(at,category,event_id,outcome) VALUES('now','consent_sources_v1','broken','{}')"
        )
        with pytest.raises(RecoveryError, match="consent_proof_unverified"):
            inspect(c, [])


async def test_legacy_deletion_without_event_scope_is_explicitly_incomplete(role):
    with role.store._connect() as c:
        report = inspect(c, [{"targets": [{"memory_id": "old-unknown-deleted-id"}]}])
    assert report["origin_event_coverage"] is False
    assert report["all_writers_verified"] is False
    assert report["activation_enabled"] is False
