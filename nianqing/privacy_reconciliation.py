"""Explicit trusted reconciliation of the *online* authoritative role database.

Two phases: commit known private effects first, then re-lock and verify those
durable effects before appending completion. No startup auto-repair, restoration,
external actions, guessed sources or rewriting of the independent journal.
"""

import asyncio
import json
import logging
import sqlite3
from time import monotonic

from .dependency_impact import ImpactUnavailable, apply, plan
from .memory import MemoryStore
from .privacy_journal import JournalError
from .privacy_proof import BOUND, bound, capture, database_instance, parse
from .privacy_registry import binding
from .queued_reads import invalidate
from .storage import utc_now

MAX_PENDING = 128


class ReconciliationError(RuntimeError):
    """Fixed diagnostic only, never include bodies or filesystem paths."""


def _authority(store, conn, checkpoint):
    if (
        not store.path.is_file()
        or store.path.is_symlink()
        or any(p.is_symlink() for p in store.path.absolute().parents)
        or store.path.with_name(store.path.name + ".restore-quarantine").exists()
        or conn.execute("PRAGMA user_version").fetchone()[0] != 9
    ):
        raise ReconciliationError("online_authority_required")
    if checkpoint is None or binding(conn) != checkpoint.get("ledger_id"):
        raise ReconciliationError("online_trusted_checkpoint_required")
    if conn.execute(
        "SELECT 1 FROM audit WHERE category='privacy_applied' AND outcome='replayed_in_quarantine' LIMIT 1"
    ).fetchone():
        raise ReconciliationError("online_quarantine_replay_not_proof")


def _record(records, identifier):
    intents = [r for r in records if r["kind"] == "intent"]
    completed = {r["event_id"] for r in records if r["kind"] == "completed"}
    if sum(r["event_id"] not in completed for r in intents) > MAX_PENDING:
        raise ReconciliationError("online_pending_budget_exceeded")
    record = next((r for r in intents if r["event_id"] == identifier), None)
    if record is None:
        raise ReconciliationError("online_intent_missing")
    try:
        proof = parse(record)
    except (ValueError, TypeError, KeyError):
        raise ReconciliationError("online_legacy_or_action_unverified") from None
    return record, proof, identifier in completed


def _applied(conn, record, ledger_id):
    marks = conn.execute(
        "SELECT outcome FROM audit WHERE category='privacy_applied' AND event_id=? LIMIT 2",
        (record["event_id"],),
    ).fetchall()
    proofs = conn.execute(
        "SELECT outcome FROM audit WHERE category=? AND event_id=? LIMIT 2",
        (BOUND, record["event_id"]),
    ).fetchall()
    if not marks and not proofs:
        return False
    if (
        len(marks) != 1
        or len(proofs) != 1
        or marks[0][0] != record["action"]
        or proofs[0][0] != bound(record, ledger_id)
    ):
        raise ReconciliationError("online_commit_binding_mismatch")
    return True


def _postcondition(conn, record, proof):
    if database_instance(conn) != proof.database_instance:
        raise ReconciliationError("online_authority_instance_mismatch")
    # This is a fresh read of the selected online DB, not a quarantine report or
    # privacy_applied flag taken on trust. Reuse only the named-residual checker.
    from .recovery import RecoveryError, _fts_check
    from .recovery_privacy import inspect

    try:
        _fts_check(conn)
        inspect(conn, [record])
    except (RecoveryError, ValueError, TypeError, KeyError):
        raise ReconciliationError("online_private_residual_or_unknown") from None
    for event in proof.event_ids:
        identity = conn.execute("SELECT actor FROM events WHERE id=?", (event,)).fetchone()
        receipt = conn.execute(
            "SELECT owner,status,coverage FROM dialogue_read_receipts WHERE event_id=?", (event,)
        ).fetchone()
        if (
            identity is None
            or identity[0] != record["owner"]
            or receipt is None
            or receipt["owner"] != record["owner"]
            or receipt["status"] != "partial"
            or json.loads(receipt["coverage"]) != ["long_term_and_history", "privacy_erased"]
            or conn.execute("SELECT 1 FROM dialogue WHERE event_id=?", (event,)).fetchone()
            or conn.execute(
                "SELECT 1 FROM audit WHERE category IN ('dialogue_origin_v1','activity_execution_v1') AND event_id=?",
                (event,),
            ).fetchone()
            or conn.execute(
                "SELECT 1 FROM dialogue_history_reads WHERE event_id=? OR history_event_id=?",
                (event, event),
            ).fetchone()
        ):
            raise ReconciliationError("online_reply_erasure_unverified")
    # New persona receipts are proof metadata, not recoverable private state.
    # Orphaned receipts from an unregistered writer cannot be certified clean.
    targets = {t["memory_id"] for t in record["targets"]}
    started, size = monotonic(), 0
    for index, row in enumerate(
        conn.execute("SELECT outcome FROM audit WHERE category='persona_sources_v1' LIMIT 16385"), 1
    ):
        size += len(row[0].encode())
        if index > 16384 or size > 4 * 1024 * 1024 or monotonic() - started > 1:
            raise ReconciliationError("online_proof_scan_budget_exceeded")
        data = json.loads(row[0])
        if any(
            item["memory_id"] in targets or any(part[0] in targets for part in item["snapshot"])
            for item in data["inputs"]
        ):
            raise ReconciliationError("online_persona_proof_residual")


def verify_pending_commits(conn, journal):
    """Startup verifies pending committed effects; it never completes or replays."""
    records = journal.load()
    completed = {r["event_id"] for r in records if r["kind"] == "completed"}
    for record in records:
        if record["kind"] != "intent" or record["event_id"] in completed:
            continue
        try:
            record, proof, _ = _record(records, record["event_id"])
            if not _applied(conn, record, binding(conn)):
                raise ReconciliationError("online_durable_commit_required")
            _postcondition(conn, record, proof)
        except (ReconciliationError, ValueError, TypeError, KeyError, sqlite3.Error):
            raise JournalError("privacy_pending_requires_trusted_review") from None


class PendingIntentReconciler:
    """Not a model tool. The operator supplies the current trusted checkpoint."""

    def __init__(self, store):
        self.store = store

    def _connection(self):
        if (
            not self.store.path.is_file()
            or self.store.path.is_symlink()
            or any(p.is_symlink() for p in self.store.path.absolute().parents)
            or self.store.path.with_name(self.store.path.name + ".restore-quarantine").exists()
        ):
            raise ReconciliationError("online_authority_required")
        return self.store._connect()

    def _prepare(self, identifier, checkpoint):
        conn = self._connection()
        try:
            conn.execute("BEGIN IMMEDIATE")
            _authority(self.store, conn, checkpoint)
            with self.store.privacy_journal.checked_checkpoint(checkpoint) as records:
                record, proof, completed = _record(records, identifier)
                if database_instance(conn) != proof.database_instance:
                    raise ReconciliationError("online_authority_instance_mismatch")
                if _applied(conn, record, checkpoint["ledger_id"]):
                    _postcondition(conn, record, proof)
                    conn.commit()
                    return "already_completed" if completed else "committed_pending_completion"
                if completed:
                    raise ReconciliationError("online_completed_without_commit")
                for other in records:
                    if (
                        other["kind"] == "intent"
                        and other["event_id"] != identifier
                        and not conn.execute(
                            "SELECT 1 FROM audit WHERE category='privacy_applied' AND event_id=?",
                            (other["event_id"],),
                        ).fetchone()
                    ):
                        raise ReconciliationError("online_other_unapplied_intent")
                ids = [t["memory_id"] for t in record["targets"]]
                if capture(conn, ids, record["owner"], record["action"]) != proof.model_dump(
                    mode="json"
                ):
                    raise ReconciliationError("online_uncommitted_state_unverified")
                impact = plan(conn, record["owner"], ids)
                if set(impact.memory_ids) != set(ids):
                    raise ReconciliationError("online_dependency_scope_changed")
                apply(conn, impact, private=True, reason="online_reconciliation")
                invalidate(conn, impact, private=True, reason="online_reconciliation")
                MemoryStore._invalidate_activity_goals(conn, impact, private=True)
                MemoryStore._purge(conn, ids)
                MemoryStore._invalidate(conn, record["owner"])
                conn.execute(
                    "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,'privacy_applied',?,?)",
                    (utc_now(), identifier, record["action"]),
                )
                conn.execute(
                    "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
                    (utc_now(), BOUND, identifier, bound(record, checkpoint["ledger_id"])),
                )
                _postcondition(conn, record, proof)
                conn.execute(
                    "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,'privacy_reconciliation',?,'private_replayed')",
                    (utc_now(), identifier),
                )
                conn.commit()
                return "verified_uncommitted_replayed"
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _finish(self, identifier, checkpoint):
        conn = self._connection()
        try:
            conn.execute("BEGIN IMMEDIATE")
            _authority(self.store, conn, checkpoint)
            journal = self.store.privacy_journal
            records = journal.verify(checkpoint)
            record, proof, completed = _record(records, identifier)
            if not _applied(conn, record, checkpoint["ledger_id"]):
                raise ReconciliationError("online_durable_commit_required")
            _postcondition(conn, record, proof)
            # Domain effects are already durable. A failure after append may
            # lose only this final diagnostic audit, never the deletion itself.
            latest = journal.complete_checked(identifier, checkpoint)
            if not completed:
                conn.execute(
                    "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,'privacy_reconciliation',?,'completion_verified')",
                    (utc_now(), identifier),
                )
            conn.commit()
            return latest
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _reconcile(self, identifier, checkpoint):
        if not isinstance(checkpoint, dict):
            raise ReconciliationError("online_trusted_checkpoint_required")
        try:
            state = self._prepare(identifier, checkpoint)
            latest = self._finish(identifier, checkpoint)
            return {
                "status": "verified",
                "previous_state": state,
                "uncommitted_cause": "not_started_or_rolled_back"
                if state == "verified_uncommitted_replayed"
                else None,
                "checkpoint": latest,
                "scope": "known_online_private_dependencies",
                "all_writers_verified": False,
            }
        except ReconciliationError:
            logging.getLogger(__name__).warning("privacy_reconciliation_refused")
            raise
        except JournalError:
            logging.getLogger(__name__).warning("privacy_reconciliation_journal_unverified")
            raise ReconciliationError("online_journal_unverified") from None
        except sqlite3.Error:
            logging.getLogger(__name__).warning("privacy_reconciliation_sql_unverified")
            raise ReconciliationError("online_sql_transaction_unverified") from None
        except (ValueError, TypeError, KeyError, ImpactUnavailable):
            logging.getLogger(__name__).warning("privacy_reconciliation_unverified")
            raise ReconciliationError("online_evidence_unverified") from None

    async def reconcile(self, identifier, *, trusted_checkpoint):
        return await asyncio.to_thread(self._reconcile, identifier, trusted_checkpoint)
