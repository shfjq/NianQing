"""Authenticated self-report evidence, not an LLM confirmation tool.

Claim rows remain inferred. Only a fresh, scene-bound, explicit self-report can
support a reported fact; neither repetition nor this workflow proves its truth.
All mutations use the existing SQLite transaction, revisions and privacy ledger.
"""

from __future__ import annotations

import json
import re
from uuid import uuid4

from .memory_changes import _preference_value, classify_change
from .memory_claims import record_change
from .memory_invalidation import retire_current
from .memory_versions import before_update, capture, remember_event, seen_event
from .persona import PersonaService
from .storage import utc_now

WRITER = "memory.claim_confirmation"
LIFECYCLE_WRITER = "memory.claim_lifecycle"
MAX_PRIVACY_CLOSURE_NODES = 2048
MAX_PRIVACY_COPY_EDGES = 8192


def trusted_request(conn, owner, scope, event_id, run_id):
    request = conn.execute(
        """SELECT e.* FROM events e JOIN runs r ON r.id=e.run_id
        WHERE e.id=? AND e.actor=? AND e.scope=? AND e.run_id=?
          AND e.status='processing' AND r.stopped_at IS NULL""",
        (event_id, owner, scope, run_id),
    ).fetchone()
    runtime = conn.execute("SELECT run_id FROM runtime_state WHERE id=1").fetchone()
    return request if request and (not runtime or runtime[0] == run_id) else None


def claim_row(conn, owner, scope, identifier):
    row = conn.execute(
        """SELECT m.* FROM memories m JOIN events e ON e.id=m.source_event
        WHERE m.id=? AND m.owner=? AND m.scope IN (?, '@shared')
          AND m.origin_scope=? AND m.kind='context' AND m.key LIKE 'claim:%'
          AND m.epistemic='inferred' AND e.actor=? AND e.scope=?
          AND (e.status='generated' OR (e.status='processing'
            AND EXISTS(SELECT 1 FROM runs r WHERE r.id=e.run_id AND r.stopped_at IS NULL)
            AND NOT EXISTS(SELECT 1 FROM runtime_state rt WHERE rt.id=1 AND rt.run_id!=e.run_id)
            AND EXISTS(SELECT 1 FROM memory_v2_meta v
              JOIN memory_revision_provenance p ON p.revision_id=v.current_revision_id
              WHERE v.memory_id=m.id AND p.writer IN
                ('memory.claim_confirmation','memory.claim_lifecycle'))))""",
        (identifier, owner, scope, scope, owner, scope),
    ).fetchone()
    if not row:
        return None, None
    try:
        payload = json.loads(row["content"])
        if not isinstance(payload, dict) or not isinstance(payload.get("claim"), str):
            return None, None
        return row, payload
    except (TypeError, ValueError):
        return None, None


def _value(statement, key, *, uncertain=False):
    """A deliberately small, exact subject/value recognizer. No entity guessing."""
    qualifiers = r"(?:可能|也许|或许|准备|打算|计划|现在|目前|已经|最近|最|想要|想|要)*"
    text = statement.strip(" 。！!，,；;\n")
    if not uncertain:
        qualifiers = r"(?:现在|目前|已经|最近|最)*"
    if key in {"residence", "person:residence", "fact:residence"}:
        match = re.fullmatch(
            r"我"
            + qualifiers
            + r"(?:住在|居住在|定居在|搬到|搬家到|迁居到)([^。！!，,；;\n]{1,60})",
            text,
        )
        return match[1].removesuffix("了").strip() if match else None
    if key.startswith("preference"):
        match = re.fullmatch(
            r"我" + qualifiers + r"(不再喜欢|不喜欢|喜欢|偏好)([^。！!，,；;\n]{1,60})",
            text,
        )
        return _preference_value("我" + match[1] + match[2]) if match else None
    return None


def _head(conn, identifier):
    return conn.execute(
        "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?", (identifier,)
    ).fetchone()[0]


def _link(conn, source, relation, target, *, evidence=None):
    conn.execute(
        """INSERT INTO memory_associations(id,source_revision,relation_type,
        target_revision,evidence_revision,status) VALUES(?,?,?,?,?,'active')""",
        (uuid4().hex, source, relation, target, evidence or source),
    )


def _audit(conn, event_id, outcome):
    conn.execute(
        "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,'memory_evidence',?,?)",
        (utc_now(), event_id, outcome),
    )


def _save_claim(conn, row, payload, event_id, change_kind, *, writer=LIFECYCLE_WRITER):
    from .memory import tokenize

    previous = before_update(conn, row["id"])
    content = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    evidence = (
        payload["confirmation"]["statement"]
        if payload.get("state") == "confirmed" and "confirmation" in payload
        else payload["claim"]
    )
    conn.execute(
        """UPDATE memories SET content=?,evidence=?,source_event=?,updated_at=?,tokens=?
        WHERE id=?""",
        (content, evidence, event_id, utc_now(), tokenize(content), row["id"]),
    )
    current = capture(
        conn,
        row["id"],
        writer=writer,
        source_kind=payload["source_kind"],
        write_kind="correction" if change_kind == "fact_correction" else "update",
        change_kind=change_kind,
    )
    _link(conn, current, "revises", previous)
    return current, previous


def privacy_closure(store, conn, identifiers):
    """Only C2 evidence copies join the bidirectional privacy-delete closure.

    Semantic links in general do not grant access or imply hard dependencies.
    Withdrawn C2 links still identify historical copies needing erasure.
    """
    affected = set(store._dependent_ids(conn, identifiers))
    if len(affected) > MAX_PRIVACY_CLOSURE_NODES:
        raise RuntimeError("privacy_closure_budget_exceeded")
    if not affected:
        return []
    owners = {
        conn.execute("SELECT owner FROM memories WHERE id=?", (identifier,)).fetchone()[0]
        for identifier in affected
    }
    if len(owners) != 1:
        raise RuntimeError("privacy_closure_owner_mismatch")
    owner = next(iter(owners))
    if conn.execute("PRAGMA user_version").fetchone()[0] < 8:
        return sorted(affected)
    # Only walk the reachable C2 copies. A global scan makes one unrelated
    # user's history consume another user's deletion budget, and can hide a
    # malformed cross-owner edge in an otherwise legitimate privacy request.
    inspected = set()
    edge_count = 0
    while pending := affected - inspected:
        identifier = min(pending)
        inspected.add(identifier)
        pairs = conn.execute(
            """SELECT s.memory_id,t.memory_id FROM memory_associations a
            JOIN memory_revisions s ON s.id=a.source_revision
            JOIN memory_revisions t ON t.id=a.target_revision
            JOIN memory_revision_provenance p ON p.revision_id=s.id
            WHERE a.relation_type='supports' AND p.writer=?
              AND (s.memory_id=? OR t.memory_id=?) LIMIT ?""",
            (WRITER, identifier, identifier, MAX_PRIVACY_COPY_EDGES - edge_count + 1),
        ).fetchall()
        edge_count += len(pairs)
        if edge_count > MAX_PRIVACY_COPY_EDGES:
            raise RuntimeError("privacy_closure_budget_exceeded")
        new = {other for pair in pairs for other in pair} - affected
        if new:
            expanded = set(store._dependent_ids(conn, sorted(new)))
            if len(affected | expanded) > MAX_PRIVACY_CLOSURE_NODES:
                raise RuntimeError("privacy_closure_budget_exceeded")
            for candidate in expanded:
                row = conn.execute("SELECT owner FROM memories WHERE id=?", (candidate,)).fetchone()
                if not row or row[0] != owner:
                    raise RuntimeError("privacy_closure_owner_mismatch")
            affected |= expanded
    return sorted(affected)


def accessible(conn, owner, scope, memory_id):
    """A shared fact remains bounded by its primary confirmation source ACL."""
    if conn.execute("PRAGMA user_version").fetchone()[0] < 8:
        return True
    from .memory_support import REASSESSMENT_WRITER, proofs

    primaries = conn.execute(
        """WITH RECURSIVE sources(id) AS (
            SELECT ? UNION SELECT l.source_id FROM memory_links l JOIN sources s ON l.derived_id=s.id
        ) SELECT r.*,p.writer FROM sources x CROSS JOIN memory_v2_meta v ON v.memory_id=x.id
        CROSS JOIN memory_revisions r ON r.id=v.current_revision_id
        CROSS JOIN memory_revision_provenance p ON p.revision_id=r.id
        WHERE p.writer IN (?,?) AND r.epistemic IN ('reported','observed')""",
        (memory_id, WRITER, REASSESSMENT_WRITER),
    ).fetchall()
    for target in primaries:
        valid = proofs(conn, target, access_scope=scope)
        if any(p["role"] == "primary" for p in valid):
            continue
        if target["writer"] == REASSESSMENT_WRITER:
            return False
        # Legacy C2-A primary remains readable under its old contract; it
        # cannot stand in as an independent supplementary statement.
        legacy = conn.execute(
            """SELECT s.content FROM memory_associations a
        JOIN memory_revisions s ON s.id=a.source_revision
        JOIN memory_revisions t ON t.id=a.target_revision
        JOIN memory_revision_provenance p ON p.revision_id=s.id
        JOIN memory_v2_meta cv ON cv.current_revision_id=s.id AND cv.memory_id=s.memory_id
        JOIN memories c ON c.id=s.memory_id
        JOIN events e ON e.id=t.source_event
        JOIN runs r ON r.id=e.run_id
        WHERE a.target_revision=? AND a.relation_type='supports' AND p.writer=?
          AND s.source_event=t.source_event AND c.owner=? AND c.scope IN (?, '@shared')
          AND s.status='current' AND c.source_event=s.source_event AND c.epistemic='inferred'
          AND e.actor=? AND e.scope=c.origin_scope AND (e.status='generated' OR
            (e.status='processing' AND r.stopped_at IS NULL AND NOT EXISTS
              (SELECT 1 FROM runtime_state rt WHERE rt.id=1 AND rt.run_id!=e.run_id)))""",
            (target["id"], WRITER, owner, scope, owner),
        ).fetchone()
        try:
            data = json.loads(legacy[0]) if legacy else None
        except (TypeError, ValueError):
            return False
        if not isinstance(data, dict) or "confirmation" in data or data.get("state") != "confirmed":
            return False
    return True


def confirm(store, owner, scope, identifier, statement, request_event, run_id):
    from .memory import MemoryDraft, tokenize

    conn = store.store._connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row, payload = claim_row(conn, owner, scope, identifier)
        if not trusted_request(conn, owner, scope, request_event, run_id) or row is None:
            return {"status": "denied"}
        if not isinstance(statement, str) or not statement.strip() or len(statement) > 1500:
            return {"status": "denied"}
        kind, key = payload.get("requested_kind"), payload.get("requested_key", "")
        # Validate even redundant confirmations: "yes" or a different value
        # must not be acknowledged as a newly accepted personal statement.
        candidate = _value(payload["claim"], key, uncertain=True)
        if (
            kind != "fact"
            or payload.get("source_kind") not in {"user_direct", "unconfirmed"}
            or candidate is None
            or _value(statement, key) != candidate
        ):
            _audit(conn, request_event, "confirmation_pending_subject_or_value_unproven")
            conn.commit()
            return {"status": "pending", "claim_id": identifier}
        if payload.get("state") == "confirmed":
            supported = conn.execute(
                """SELECT 1 FROM memories m JOIN memory_v2_meta v ON v.memory_id=m.id
                WHERE m.id=? AND m.owner=? AND m.scope IN (?, '@shared')
                  AND m.epistemic IN ('reported','observed') AND v.current_revision_id=?""",
                (payload["fact_id"], owner, scope, payload["fact_revision"]),
            ).fetchone()
            if supported:
                remember_event(conn, identifier, request_event)
                conn.commit()
                return {
                    "status": "already_confirmed",
                    "claim_id": identifier,
                    "memory_id": payload["fact_id"],
                }
            return {"status": "pending", "claim_id": identifier}
        if seen_event(conn, identifier, request_event):
            return {"status": "denied"}
        draft = MemoryDraft(
            kind=kind, key=key, content=statement, evidence=statement, confidence=0.8
        )
        old = conn.execute(
            "SELECT * FROM memories WHERE owner=? AND scope=? AND kind=? AND key=?",
            (owner, scope, kind, key),
        ).fetchone()
        decision = classify_change(
            old=dict(old) if old else None,
            content=statement,
            evidence=statement,
            statement=statement,
            kind=kind,
            key=key,
        )
        if decision.pending or decision.source_kind != "user_direct":
            _audit(conn, request_event, "confirmation_pending_relation_unproven")
            conn.commit()
            return {"status": "pending", "claim_id": identifier}
        if (
            old
            and conn.execute(
                """WITH RECURSIVE ancestors(id) AS (
              SELECT ? UNION SELECT l.source_id FROM memory_links l JOIN ancestors a
              ON l.derived_id=a.id WHERE NOT(l.source_id=? AND l.derived_id=?)
            ) SELECT 1 FROM ancestors WHERE id=?""",
                (identifier, old["id"], identifier, old["id"]),
            ).fetchone()
        ):
            _audit(conn, request_event, "confirmation_pending_dependency_cycle")
            conn.commit()
            return {"status": "pending", "claim_id": identifier}
        unchanged = (
            old
            and old["epistemic"] in {"reported", "observed"}
            and (decision.reason.startswith("same_") or old["content"] == statement)
        )
        # A fresh supplementary statement does not invalidate the original
        # independently reported fact, its source turn or its other copies.
        intent = store._privacy_intent(
            conn,
            [identifier]
            if unchanged
            else store._dependent_ids(conn, [identifier] + ([old["id"]] if old else [])),
            owner,
            "claim_confirmed",
            protected_memory_ids=[old["id"]] if unchanged else (),
        )
        # Replace C1's old-fact -> comparison-candidate dependency. Keeping it
        # would erase the candidate on update and create a hard evidence cycle.
        if old:
            conn.execute(
                "DELETE FROM memory_links WHERE source_id=? AND derived_id=?",
                (old["id"], identifier),
            )
        target = old["id"] if old else uuid4().hex
        if unchanged:
            remember_event(conn, target, request_event)
        elif old:
            before_update(conn, target)
            if decision.category == "correction":
                store._purge(conn, [i for i in store._dependent_ids(conn, [target]) if i != target])
                PersonaService.purge_evidence(conn, [target])
                store._withdraw_social(conn, [target], request_event, [old["source_event"]])
                store._purge_growth(conn, [target])
            else:
                retire_current(conn, target, request_event)
            conn.execute(
                """UPDATE memories SET content=?,evidence=?,source_event=?,confidence=?,
                epistemic='reported',updated_at=?,tokens=? WHERE id=?""",
                (
                    statement,
                    statement,
                    request_event,
                    draft.confidence,
                    utc_now(),
                    tokenize(statement),
                    target,
                ),
            )
        else:
            at = conn.execute(
                "SELECT created_at FROM events WHERE id=?", (request_event,)
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    target,
                    owner,
                    scope,
                    scope,
                    kind,
                    key,
                    statement,
                    statement,
                    request_event,
                    draft.confidence,
                    "reported",
                    at,
                    utc_now(),
                    tokenize(statement),
                ),
            )
        if not unchanged:
            revision = capture(
                conn,
                target,
                writer=WRITER,
                source_kind="user_direct",
                write_kind=("correction" if decision.category == "correction" else "update")
                if old
                else "initial",
                change_kind=decision.change_kind,
            )
            record_change(conn, target, revision, decision)
            conn.execute("INSERT OR IGNORE INTO memory_links VALUES(?,?)", (identifier, target))
        else:
            revision = _head(conn, target)
        payload.update(
            state="confirmed",
            fact_id=target,
            fact_revision=revision,
            source_kind="user_direct",
            independently_verified=False,
        )
        from .memory_support import ConfirmationEvidence

        payload["confirmation"] = ConfirmationEvidence(
            statement=statement,
            source_event=request_event,
            target_revision=revision,
            role="supplementary" if unchanged else "primary",
        ).model_dump()
        current, _ = _save_claim(
            conn, row, payload, request_event, "legacy_current_snapshot", writer=WRITER
        )
        _link(conn, current, "supports", revision, evidence=current)
        if not unchanged:
            _link(conn, revision, "derived_from", current, evidence=current)
        store._invalidate(conn, owner)
        _audit(conn, request_event, "confirmed_self_report_not_independent_verification")
        conn.commit()
        store._privacy_complete([intent])
        return {"status": "confirmed", "claim_id": identifier, "memory_id": target}
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def _supported_targets(conn, identifier):
    targets = conn.execute(
        """SELECT DISTINCT t.*,s.source_event AS supporting_event,s.id AS supporting_revision,
        v.current_revision_id FROM memory_associations a
        JOIN memory_revisions s ON s.id=a.source_revision
        JOIN memory_revision_provenance p ON p.revision_id=s.id
        JOIN memory_revisions t ON t.id=a.target_revision
        JOIN memories m ON m.id=t.memory_id
        JOIN memory_v2_meta v ON v.memory_id=m.id
        WHERE s.memory_id=? AND a.relation_type='supports' AND p.writer=? LIMIT ?""",
        (identifier, WRITER, MAX_PRIVACY_COPY_EDGES + 1),
    ).fetchall()
    if len(targets) > MAX_PRIVACY_COPY_EDGES:
        raise RuntimeError("evidence_reassessment_budget_exceeded")
    return targets


def _retract_support(store, conn, identifier, event_id):
    """Only retract the primary current evidence, never a newer independent fact."""
    from .memory_support import primary, proofs, reproject

    targets = _supported_targets(conn, identifier)
    retained = []
    for target in targets:
        root = target["memory_id"]
        # A redundant confirmation of an independently reported row is only
        # supplementary support, not authority to invalidate that original row.
        if not primary(conn, target, target["supporting_revision"], target["supporting_event"]):
            continue
        if target["id"] == target["current_revision_id"]:
            candidates = proofs(
                conn, target, exclude_claim=identifier, exclude_events=[target["supporting_event"]]
            )
            if candidates:
                reproject(store, conn, target, candidates, event_id, target["supporting_event"])
                retained.append(root)
                conn.execute(
                    "UPDATE memory_revisions SET status='retracted' WHERE id=?", (target["id"],)
                )
                continue
            store._purge(conn, [i for i in store._dependent_ids(conn, [root]) if i != root])
            PersonaService.purge_evidence(conn, [root])
            store._withdraw_social(conn, [root], event_id, [target["supporting_event"]])
            store._purge_growth(conn, [root])
            before_update(conn, root)
            conn.execute(
                """UPDATE memories SET epistemic='inferred',confidence=min(confidence,0.6),
                source_event=?,updated_at=? WHERE id=?""",
                (event_id, utc_now(), root),
            )
            capture(
                conn,
                root,
                writer=LIFECYCLE_WRITER,
                source_kind="unconfirmed",
                write_kind="update",
                change_kind="revocation",
            )
        conn.execute(
            "UPDATE memory_revisions SET status='retracted' WHERE id=? AND status!='current'",
            (target["id"],),
        )
    return sorted(set(retained))


def change_evidence(store, owner, scope, identifier, event_id, run_id, *, correction=None):
    """Withdraw evidence or correct its claim, retaining restricted versions."""
    conn = store.store._connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row, payload = claim_row(conn, owner, scope, identifier)
        if not trusted_request(conn, owner, scope, event_id, run_id) or row is None:
            return {"status": "denied"}
        if seen_event(conn, identifier, event_id):
            if correction is None and payload.get("state") == "revoked":
                return {"status": "already_withdrawn"}
            if (
                correction is not None
                and payload.get("state") == "pending"
                and row["source_event"] == event_id
            ):
                return {"status": "pending"}
            return {"status": "denied"}
        if correction is None and payload.get("state") == "revoked":
            remember_event(conn, identifier, event_id)
            conn.commit()
            return {"status": "already_withdrawn", "claim_id": identifier}
        if correction is not None:
            from .memory import MemoryDraft

            MemoryDraft(key="correction", content=correction, evidence=correction)
            if payload.get("state", "pending") == "pending" and payload["claim"] == correction:
                remember_event(conn, identifier, event_id)
                conn.commit()
                return {"status": "pending", "claim_id": identifier}
        from .memory_support import primary

        targets = _supported_targets(conn, identifier)
        primary_roots = {
            target["memory_id"]
            for target in targets
            if target["id"] == target["current_revision_id"]
            and primary(conn, target, target["supporting_revision"], target["supporting_event"])
        }
        protected = {target["memory_id"] for target in targets} - primary_roots
        invalidated_versions = {
            target["id"]
            for target in targets
            if primary(conn, target, target["supporting_revision"], target["supporting_event"])
        }
        intent = store._privacy_intent(
            conn,
            [identifier, *sorted(primary_roots)],
            owner,
            "claim_evidence_revoked",
            protected_memory_ids=protected,
            invalidated_revision_ids=invalidated_versions,
        )
        retained = _retract_support(store, conn, identifier, event_id)
        # Direct downstream claim summaries/state also lose their authority.
        # Keep fact roots (including an independently updated one) and histories.
        fact_roots = {
            r[0]
            for r in conn.execute(
                """SELECT t.memory_id FROM memory_associations a
                JOIN memory_revisions s ON s.id=a.source_revision
                JOIN memory_revisions t ON t.id=a.target_revision
                WHERE s.memory_id=? AND a.relation_type='supports'""",
                (identifier,),
            )
        }
        conn.executemany(
            "DELETE FROM memory_links WHERE source_id=? AND derived_id=?",
            [(identifier, root) for root in fact_roots],
        )
        # The retained typed links continue to supply privacy-delete reachability.
        store._purge(
            conn,
            [
                i
                for i in store._dependent_ids(conn, [identifier])
                if i != identifier and i not in fact_roots
            ],
        )
        PersonaService.purge_evidence(conn, [identifier])
        store._withdraw_social(conn, [identifier], event_id)
        store._purge_growth(conn, [identifier])
        payload = dict(payload)
        payload.update(state="revoked" if correction is None else "pending")
        payload.pop("fact_id", None)
        payload.pop("fact_revision", None)
        payload.pop("confirmation", None)
        if correction is not None:
            from .memory_versions import classify_statement

            payload.update(
                claim=correction,
                source_kind=classify_statement(correction),
                classification="uncertain",
            )
        _, previous = _save_claim(
            conn, row, payload, event_id, "revocation" if correction is None else "fact_correction"
        )
        if correction is None:
            conn.execute("UPDATE memory_revisions SET status='retracted' WHERE id=?", (previous,))
        store._invalidate(conn, owner)
        _audit(
            conn,
            event_id,
            "evidence_withdrawn" if correction is None else "evidence_corrected_pending",
        )
        conn.commit()
        store._privacy_complete([intent])
        return {
            "status": "withdrawn" if correction is None else "pending",
            "claim_id": identifier,
            "retained_memory_ids": retained,
        }
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
