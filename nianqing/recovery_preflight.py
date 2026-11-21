"""Fresh, serialized checks of a sealed recovery candidate; activation stays off.

A returned report is evidence of a check, not a reusable switching capability.
A later caller must re-enter this check with an independently trusted latest head.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .privacy_journal import JournalError
from .privacy_registry import binding, ensure
from .recovery import RecoveryError, _digest, _manifest_data, _verify_database


def _seal(current, prepared, trusted_checkpoint):
    if not isinstance(prepared, dict) or trusted_checkpoint is None:
        raise RecoveryError("restore_preflight_proof_required")
    preparation_id = prepared.get("preparation_id")
    if not isinstance(preparation_id, str) or len(preparation_id) != 32:
        raise RecoveryError("restore_preparation_unsealed")
    row = current.execute(
        "SELECT outcome FROM audit WHERE category='recovery_prepared' AND event_id=?",
        (preparation_id,),
    ).fetchone()
    if row is None:
        raise RecoveryError("restore_preparation_unsealed")
    seal = json.loads(row[0])
    if (
        seal.get("format") != 1
        or seal.get("preparation_id") != preparation_id
        or seal.get("checkpoint") != trusted_checkpoint
        or prepared.get("checkpoint") != seal["checkpoint"]
        or prepared.get("candidate_sha256") != seal.get("candidate_sha256")
        or prepared.get("quarantined") is not True
    ):
        raise RecoveryError("restore_preparation_stale_or_changed")
    return seal


def _candidate(manager, prepared, seal):
    candidate = Path(prepared["database_path"])
    marker = candidate.with_name(candidate.name + ".restore-quarantine")
    if candidate.resolve() in {
        manager.store.path.resolve(),
        manager.store.privacy_journal_path.resolve(),
    }:
        raise RecoveryError("restore_preflight_path_conflict")
    marker_data = _manifest_data(marker)
    if marker_data != {"state": "quarantined", "prepared": True, **seal}:
        raise RecoveryError("restore_preparation_marker_changed")
    if _digest(candidate) != seal["candidate_sha256"]:
        raise RecoveryError("restore_preparation_candidate_changed")
    return candidate


def _stopped(candidate_conn, records):
    settings = json.loads(
        candidate_conn.execute("SELECT value FROM settings WHERE id=1").fetchone()[0]
    )
    if settings.get("enabled") is not False or settings.get("autonomy_enabled") is not False:
        raise RecoveryError("restore_candidate_not_stopped")
    if any(
        settings.get(name, {}).get("enabled") is not False
        for name in ("qq", "tools", "vision", "speech", "tts")
    ):
        raise RecoveryError("restore_candidate_outbound_enabled")
    if candidate_conn.execute("SELECT 1 FROM runtime_state WHERE halted!=1").fetchone():
        raise RecoveryError("restore_candidate_runtime_active")
    for table in ("activities", "qq_operations"):
        if candidate_conn.execute(
            f"SELECT 1 FROM {table} WHERE status IN ('pending','running') LIMIT 1"
        ).fetchone():
            raise RecoveryError("restore_candidate_work_pending")
    for record in records:
        if (
            record["kind"] == "intent"
            and not candidate_conn.execute(
                "SELECT 1 FROM audit WHERE category='privacy_applied' AND event_id=?",
                (record["event_id"],),
            ).fetchone()
        ):
            raise RecoveryError("restore_candidate_privacy_unreconciled")


def _audit_rejection(manager):
    # This is intentionally best-effort: a busy/unavailable DB cannot be written
    # safely. Do not turn audit failure into permission to proceed.
    conn = None
    try:
        conn = manager._current()
        conn.execute("PRAGMA busy_timeout=0")
        with conn:
            conn.execute(
                "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,'recovery_preflight_rejected',?,'preflight_rejected_no_activation')",
                (datetime.now(UTC).isoformat(), uuid4().hex),
            )
    except (OSError, RuntimeError, sqlite3.Error):
        logging.getLogger(__name__).warning("restore_preflight_audit_unavailable")
    finally:
        if conn is not None:
            conn.close()


def preflight(manager, prepared, trusted_checkpoint):
    from .recovery_privacy import inspect, replay_intents

    current = None
    candidate_conn = None
    try:
        current = manager._current()
        current.execute("PRAGMA busy_timeout=0")
        current.execute("BEGIN IMMEDIATE")
        # Fixed lock order: live DB -> journal -> candidate DB. The journal guard
        # includes completion/revocation appends that occur outside SQL commits.
        with manager.store.privacy_journal.checked_checkpoint(trusted_checkpoint) as records:
            if binding(current) != trusted_checkpoint["ledger_id"]:
                raise RecoveryError("restore_preflight_lineage_mismatch")
            ensure(current, manager.store.privacy_journal)
            seal = _seal(current, prepared, trusted_checkpoint)
            if any(
                r["kind"] == "backup_revoked" and r["event_id"] == seal["backup_id"]
                for r in records
            ):
                raise RecoveryError("restore_preflight_backup_revoked")
            candidate = _candidate(manager, prepared, seal)
            # mode=rw refuses to create missing candidates; BEGIN IMMEDIATE keeps
            # cooperating SQLite writers from changing the checked candidate.
            candidate_conn = sqlite3.connect(
                candidate.resolve().as_uri() + "?mode=rw", uri=True, timeout=0
            )
            candidate_conn.row_factory = sqlite3.Row
            candidate_conn.execute("BEGIN IMMEDIATE")
            _verify_database(candidate, trusted_checkpoint["ledger_id"])
            _stopped(candidate_conn, records)
            privacy_audit = inspect(candidate_conn, replay_intents(records, seal["backup_id"]))
            # Re-read path/marker and hash while the candidate writer lock holds.
            _candidate(manager, prepared, seal)
            manager.store.privacy_journal.verify(trusted_checkpoint)
            outcome = json.dumps(
                {
                    "state": "passed_no_activation",
                    "preparation_id": seal["preparation_id"],
                    "checkpoint": trusted_checkpoint,
                    "activation_enabled": False,
                },
                sort_keys=True,
            )
            current.execute(
                """INSERT INTO audit(at,category,event_id,outcome)
                SELECT ?,'recovery_preflight',?,? WHERE NOT EXISTS(
                  SELECT 1 FROM audit WHERE category='recovery_preflight' AND event_id=?)""",
                (
                    datetime.now(UTC).isoformat(),
                    seal["preparation_id"],
                    outcome,
                    seal["preparation_id"],
                ),
            )
            current.commit()
            return {
                "preparation_id": seal["preparation_id"],
                "preflight_id": seal["preparation_id"],
                "database_path": str(candidate),
                "candidate_sha256": seal["candidate_sha256"],
                "checkpoint": trusted_checkpoint,
                "quarantined": True,
                "activation_enabled": False,
                "requires_revalidation": True,
                "privacy_audit": privacy_audit,
            }
    except (
        OSError,
        RuntimeError,
        sqlite3.Error,
        TypeError,
        ValueError,
        KeyError,
        AttributeError,
        IndexError,
    ) as exc:
        if current is not None:
            current.rollback()
        _audit_rejection(manager)
        if isinstance(exc, RecoveryError):
            raise
        if isinstance(exc, sqlite3.OperationalError) and "locked" in str(exc).lower():
            raise RecoveryError("restore_preflight_busy") from None
        if isinstance(exc, JournalError):
            raise RecoveryError("restore_preflight_journal_untrusted") from None
        raise RecoveryError("restore_preflight_rejected") from None
    finally:
        if candidate_conn is not None:
            candidate_conn.rollback()
            candidate_conn.close()
        if current is not None:
            current.close()
