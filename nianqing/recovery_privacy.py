"""Bounded replay and read-only checks on an already quarantined database.

This verifies named, trusted revocations, not every historical writer or media
file. It neither accesses a live data path nor appends to the privacy journal.
"""

import json

from .dependency_impact import _capsule, apply, plan
from .memory import MemoryStore
from .memory_evidence import privacy_closure
from .queued_reads import invalidate, refs
from .recovery import RecoveryError

MAX_TARGETS = 4096
MAX_ROWS = 16384
MAX_BYTES = 4 * 1024 * 1024


def replay_intents(records, backup_id):
    backup = next(
        (r for r in records if r["kind"] == "backup" and r["event_id"] == backup_id), None
    )
    if backup is None:
        raise RecoveryError("restore_backup_record_missing")
    sequence = backup["details"]["snapshot_checkpoint"]["sequence"]
    completed = {r["event_id"] for r in records if r["kind"] == "completed"}
    result = [
        r
        for r in records
        if r["kind"] == "intent" and (r["sequence"] > sequence or r["event_id"] not in completed)
    ]
    if any(t["owner"] != r["owner"] for r in result for t in r["targets"]):
        raise RecoveryError("restore_target_owner_mismatch")
    if len({target["memory_id"] for r in result for target in r["targets"]}) > MAX_TARGETS:
        raise RecoveryError("restore_privacy_audit_budget_exceeded")
    return result


def replay(conn, owner, ids, action):
    """Reuse the online known-dependency cleanup within the copy's transaction.

    Quarantine replay keeps the existing conservative withdrawal semantics.
    It does not reinterpret an old ordinary update as a live privacy request.
    Schema 8 has no read ledger and retains its previous replay policy.
    """
    affected = MemoryStore._dependent_ids(conn, ids)
    if conn.execute("PRAGMA user_version").fetchone()[0] < 9:
        MemoryStore._purge(conn, affected)
        return
    private = action in {"privacy_deleted", "source_revoked"}
    for _ in range(16):
        impact = plan(conn, owner, affected)
        if not private:
            break  # Ordinary withdrawals must not use the bidirectional copy closure.
        expanded = set(privacy_closure(MemoryStore, conn, list(impact.memory_ids)))
        if expanded <= set(impact.memory_ids):
            break
        affected = sorted(expanded)
    else:
        raise RecoveryError("restore_dependency_budget_exceeded")
    apply(conn, impact, private=True, reason="quarantine_replay")
    invalidate(conn, impact, private=True, reason="quarantine_replay")
    MemoryStore._invalidate_activity_goals(conn, impact, private=True)
    MemoryStore._purge(conn, list(impact.memory_ids))


def inspect(conn, intents):
    """Refuse known residuals; report unknown coverage without guessing repairs."""
    targets = {target["memory_id"] for record in intents for target in record["targets"]}
    if len(targets) > MAX_TARGETS:
        raise RecoveryError("restore_privacy_audit_budget_exceeded")
    remaining_rows, remaining_bytes = MAX_ROWS, MAX_BYTES

    def scan(sql):
        nonlocal remaining_rows, remaining_bytes
        for row in conn.execute(sql + " LIMIT ?", (remaining_rows + 1,)):
            remaining_rows -= 1
            remaining_bytes -= sum(len(value.encode()) for value in row if isinstance(value, str))
            if remaining_rows < 0 or remaining_bytes < 0:
                raise RecoveryError("restore_privacy_audit_budget_exceeded")
            yield row

    for table, column in (
        ("memories", "id"),
        ("memory_revisions", "memory_id"),
        ("memory_fts", "memory_id"),
    ):
        if any(row[0] in targets for row in scan(f"SELECT {column} FROM {table}")):
            raise RecoveryError("restore_privacy_target_remaining")
    report = {
        "format": 1,
        "coverage": "bounded_known_dependencies_only",
        "replayed_targets": len(targets),
        "read_ledger_available": conn.execute("PRAGMA user_version").fetchone()[0] >= 9,
        "unknown_dialogue_receipts": 0,
        "missing_dialogue_receipts": 0,
        "unknown_terminal_tasks": 0,
        "all_writers_verified": False,
        "media_files_scanned": False,
        "activation_enabled": False,
    }
    exact_events = set()
    report["origin_event_coverage"] = True
    for record in intents:
        if not record.get("details", {}).get("online_v1"):
            report["origin_event_coverage"] = False
            continue
        from .privacy_proof import parse

        try:
            exact_events.update(parse(record).event_ids)
        except (ValueError, TypeError, KeyError):
            raise RecoveryError("restore_origin_scope_unverified") from None
        if len(exact_events) > MAX_ROWS:
            raise RecoveryError("restore_privacy_audit_budget_exceeded")
    for row in scan(
        "SELECT event_id FROM audit WHERE category IN ('dialogue_origin_v1','activity_execution_v1')"
    ):
        if row[0] in exact_events:
            raise RecoveryError("restore_privacy_origin_remaining")
    from .consent_sources import refs as consent_refs

    for row in scan("SELECT outcome FROM audit WHERE category='consent_sources_v1'"):
        try:
            mids, _rids, events, complete = consent_refs(json.loads(row[0]))
        except (ValueError, TypeError):
            raise RecoveryError("restore_consent_proof_unverified") from None
        if not complete:
            raise RecoveryError("restore_consent_proof_unverified")
        if mids & targets or events & exact_events:
            raise RecoveryError("restore_privacy_consent_remaining")
    report["registered_origin_consent_checked"] = True
    if report["read_ledger_available"]:
        if any(row[0] in targets for row in scan("SELECT memory_id FROM dialogue_memory_reads")):
            raise RecoveryError("restore_privacy_read_remaining")
        for row in scan("SELECT owner,scope,status,coverage FROM dialogue_read_receipts"):
            coverage = json.loads(row["coverage"])
            if not isinstance(coverage, list):
                raise RecoveryError("restore_read_coverage_unverified")
            unknown = row["status"] != "recorded" or "long_term_and_history" not in coverage
            for value in coverage:
                if isinstance(value, dict) and set(value) == {"auxiliary_v1"}:
                    mids, _versions, _events, complete = _capsule(
                        value["auxiliary_v1"], row["owner"], row["scope"]
                    )
                    if mids & targets:
                        raise RecoveryError("restore_privacy_auxiliary_remaining")
                    unknown |= not complete
                elif value != "long_term_and_history":
                    unknown = True
            # Fixed privacy tombstones have no source content to account for.
            if coverage == ["long_term_and_history", "privacy_erased"]:
                unknown = False
            report["unknown_dialogue_receipts"] += int(unknown)
        report["missing_dialogue_receipts"] = sum(
            1
            for _ in scan(
                "SELECT d.event_id FROM dialogue d LEFT JOIN dialogue_read_receipts r "
                "ON d.event_id=r.event_id WHERE r.event_id IS NULL"
            )
        )
    else:
        report["missing_dialogue_receipts"] = sum(1 for _ in scan("SELECT event_id FROM dialogue"))
    for table in ("goals", "activity_decisions", "persona_history"):
        for row in scan(f"SELECT evidence FROM {table}"):
            evidence = json.loads(row["evidence"])
            if table == "persona_history" and evidence == {"source": "configuration"}:
                continue  # Existing explicit administrator-configuration contract.
            if not isinstance(evidence, list) or not all(
                isinstance(item, str) for item in evidence
            ):
                raise RecoveryError("restore_auxiliary_evidence_unverified")
            if set(evidence) & targets:
                raise RecoveryError("restore_privacy_evidence_remaining")
    for table in ("activities", "qq_operations"):
        for row in scan(f"SELECT payload,evidence,status FROM {table}"):
            read = refs(row["payload"])
            evidence = json.loads(row["evidence"])
            if not isinstance(evidence, list):
                raise RecoveryError("restore_task_evidence_unverified")
            if set(evidence) & targets or read["memory_ids"] & targets:
                raise RecoveryError("restore_privacy_task_remaining")
            if row["status"] not in {"pending", "running"} and not read["known"]:
                report["unknown_terminal_tasks"] += 1
    return report
