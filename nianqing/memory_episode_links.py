"""Bounded event membership candidates; confirmation never confirms source truth.

Use the existing memory/version store. Both endpoints own a hard deletion
dependency on the inferred link record, never on each other. No state replay.
"""

import hashlib
import re
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from .memory_episodes import ROOT_WRITER, STEP_WRITER, _insert, _read_step, _receipts, _root
from .memory_evidence import WRITER as CLAIM_WRITER
from .memory_evidence import _link, accessible, trusted_request
from .memory_query import EvidenceView
from .memory_support import REASSESSMENT_WRITER, proofs
from .memory_versions import _matches, before_update, capture
from .storage import utc_now

WRITER = "memory.episode_link"
MAX_SCAN = 32
MAX_LINKS = 64
PREFIX = "episode-link:"


class Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    format: Literal[1] = 1
    episode_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    episode_revision_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    memory_id: str = Field(min_length=1, max_length=256)
    source_revision_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    state: Literal["possible", "confirmed", "different", "withdrawn"] = "possible"
    reasons: list[
        Literal["topic_overlap", "same_reporter", "event_type_overlap", "known_date_overlap"]
    ] = Field(min_length=1, max_length=4)


def _limit(value, maximum):
    if type(value) is not int or not 1 <= value <= maximum:
        raise ValueError("Invalid event association query budget")


def _source(view, identifier):
    row, head = view.memory(identifier), view.head(identifier)
    if (
        row is None
        or head is None
        or not view.allowed(row, head)
        or head["status"] != "current"
        or not _matches(head, row)
        or not accessible(view.conn, view.owner, view.scope, identifier)
        or head["writer"] in {WRITER, ROOT_WRITER, STEP_WRITER}
        or row["key"].startswith((PREFIX, "episode:", "episode-step:"))
    ):
        return None
    return row, head


def _usable(view, row, head):
    if row["epistemic"] not in {"reported", "observed"}:
        return False
    if head["writer"] in {CLAIM_WRITER, REASSESSMENT_WRITER}:
        return any(p["role"] == "primary" for p in proofs(view.conn, head, access_scope=view.scope))
    return head["source_kind"] in {"user_direct", "system_observation"}


def _rows(view, endpoint):
    reader = getattr(view, "authorized_link_rows", None)
    if reader is not None:
        return reader(endpoint)
    return view.conn.execute(
        """SELECT m.id FROM memory_links l JOIN memories m ON m.id=l.derived_id
        WHERE l.source_id=? AND m.owner=? AND m.origin_scope=?
          AND m.kind='context' AND m.key LIKE 'episode-link:%'
        ORDER BY m.updated_at DESC,m.id LIMIT 65""",
        (endpoint, view.owner, view.scope),
    ).fetchall()


def _record(view, identifier):
    row, head = view.memory(identifier), view.head(identifier)
    if (
        row is None
        or head is None
        or not view.allowed(row, head)
        or head["writer"] != WRITER
        or head["source_kind"] != "unconfirmed"
        or head["status"] != "current"
        or row["epistemic"] != "inferred"
        or not _matches(head, row)
        or not row["key"].startswith(PREFIX)
    ):
        return None
    try:
        data = Candidate.model_validate_json(row["content"])
    except ValueError:
        return None
    if row["key"] != _key(data.episode_revision_id, data.source_revision_id):
        return None
    expected = (
        "episode_membership_candidate"
        if data.state == "possible"
        else _statement(
            {"confirmed": "confirm", "different": "reject", "withdrawn": "withdraw"}[data.state],
            data,
        )
    )
    if row["evidence"] != expected:
        return None
    return row, head, data


def _binding(view, candidate_head, target):
    return view.conn.execute(
        """SELECT 1 FROM memory_associations WHERE source_revision=?
        AND relation_type='derived_from' AND target_revision=?
        AND evidence_revision=? AND status='active'""",
        (candidate_head, target, candidate_head),
    ).fetchone()


def _entry(view, identifier):
    record = _record(view, identifier)
    if record is None:
        return None
    row, head, data = record
    root, source = _root(view, data.episode_id), _source(view, data.memory_id)
    frozen_root = view.revision(data.episode_revision_id)
    frozen_source = view.revision(data.source_revision_id)
    if (
        root is None
        or source is None
        or not frozen_root
        or not frozen_source
        or not view.allowed(root[0], frozen_root)
        or not view.allowed(source[0], frozen_source)
        or any(
            not view.conn.execute(
                "SELECT 1 FROM memory_links WHERE source_id=? AND derived_id=?",
                (endpoint, identifier),
            ).fetchone()
            for endpoint in (data.episode_id, data.memory_id)
        )
    ):
        return None
    exact = (
        root[1]["id"] == data.episode_revision_id
        and source[1]["id"] == data.source_revision_id
        and _binding(view, head["id"], data.episode_revision_id)
        and _binding(view, head["id"], data.source_revision_id)
    )
    status, reason = data.state, "explicit_self_report" if data.state == "confirmed" else data.state
    if data.state not in {"different", "withdrawn"}:
        if not exact:
            status, reason = "invalidated", "version_or_basis_changed"
        elif not _usable(view, *source):
            status, reason = (
                ("invalidated", "source_no_longer_supported")
                if data.state == "confirmed"
                else ("insufficient", "source_unconfirmed")
            )
        elif (
            data.state == "confirmed"
            and not view.conn.execute(
                """SELECT 1 FROM memory_associations WHERE source_revision=?
            AND target_revision=? AND relation_type='co_occurs'
            AND evidence_revision=? AND status='active'""",
                (data.episode_revision_id, data.source_revision_id, head["id"]),
            ).fetchone()
        ):
            status, reason = "invalidated", "confirmation_withdrawn"
    return {
        "candidate_id": identifier,
        "revision_id": head["id"],
        "episode_id": data.episode_id,
        "episode_revision_id": data.episode_revision_id,
        "memory_id": data.memory_id,
        "source_revision_id": data.source_revision_id,
        "source_event": frozen_source["source_event"],
        "decision_event": head["source_event"] if data.state != "possible" else None,
        "source_kind": frozen_source["source_kind"],
        "source_epistemic": frozen_source["epistemic"],
        "status": status,
        "reason": reason,
        "reasons": data.reasons,
        "independent": False,
        "basis_valid": bool(exact),
    }


def episode_links(view, episode_id, limit=5):
    _limit(limit, 20)
    rows = _rows(view, episode_id)
    items = [entry for row in rows[:MAX_LINKS] if (entry := _entry(view, row[0]))]
    return {"items": items[:limit], "truncated": len(rows) > MAX_LINKS or len(items) > limit}


def _tokens(text):
    from .memory import tokenize

    stop = {"已经", "之前", "准备", "参加", "我的", "那场", "跟你", "说的", "之后", "现在"}
    return list(dict.fromkeys(t for t in tokenize(text).split() if len(t) >= 2 and t not in stop))


def _event_type(text):
    for name, pattern in (
        ("exam", r"考试|考核|面试"),
        ("project", r"项目|任务"),
        ("travel", r"旅行|旅游"),
        ("activity", r"活动|会议|比赛"),
    ):
        if re.search(pattern, text):
            return name
    return None


def _key(root_revision, source_revision):
    return PREFIX + hashlib.sha256((root_revision + ":" + source_revision).encode()).hexdigest()


def _audit(conn, category, request_event, outcome):
    conn.execute(
        """INSERT INTO audit(at,category,event_id,outcome) SELECT ?,?,?,? WHERE NOT EXISTS
        (SELECT 1 FROM audit WHERE category=? AND event_id=?)""",
        (utc_now(), category, request_event, outcome, category, request_event),
    )


def discover(store, owner, scope, memory_id, request_event, run_id, limit):
    _limit(limit, 5)
    conn = store.store._connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        if not trusted_request(conn, owner, scope, request_event, run_id):
            return {"status": "unavailable"}
        view = EvidenceView(conn, owner, scope, store.settings)
        source = _source(view, memory_id)
        if source is None:
            return {"status": "unavailable"}
        terms = _tokens(source[0]["content"])[:12]
        if not terms:
            return {"status": "available", "items": [], "truncated": False}
        query = " OR ".join('"' + t.replace('"', '""') + '"' for t in terms)
        rows = conn.execute(
            """SELECT m.id FROM memory_fts JOIN memories m ON m.id=memory_fts.memory_id
            WHERE memory_fts MATCH ? AND m.owner=? AND m.origin_scope=?
              AND m.scope IN (?, '@shared') AND m.kind='context' AND m.key LIKE 'episode:%'
            ORDER BY bm25(memory_fts),m.id LIMIT 33""",
            (query, owner, scope, scope),
        ).fetchall()
        ranked = []
        for row in rows[:MAX_SCAN]:
            root = _root(view, row[0])
            if root is None or not set(terms).intersection(_tokens(root[2].topic)):
                continue
            reasons = ["topic_overlap", "same_reporter"]
            category = _event_type(source[0]["content"])
            if category and category == _event_type(root[2].topic):
                reasons.append("event_type_overlap")
            receipts = _receipts(conn, root[0]["id"])
            first = _read_step(view, root[1], receipts[0]) if receipts else None
            at = source[1]["event_time_start"]
            if (
                at
                and first
                and first[2].when
                and first[2].precision == source[1]["event_time_precision"]
                and at[:10] == first[2].when[:10]
            ):
                reasons.append("known_date_overlap")
            ranked.append((len(reasons), root[0]["id"], root[1]["id"], reasons))
        ranked.sort(key=lambda item: (-item[0], item[1]))
        items, truncated = [], len(rows) > MAX_SCAN or len(ranked) > limit
        for _, root_id, root_revision, reasons in ranked[:limit]:
            key = _key(root_revision, source[1]["id"])
            existing = conn.execute(
                "SELECT id FROM memories WHERE owner=? AND origin_scope=? AND kind='context' AND key=?",
                (owner, scope, key),
            ).fetchone()
            if existing:
                identifier = existing[0]
            else:
                if (
                    len(_rows(view, root_id)) >= MAX_LINKS
                    or len(_rows(view, memory_id)) >= MAX_LINKS
                ):
                    truncated = True
                    continue
                identifier = uuid4().hex
                data = Candidate(
                    episode_id=root_id,
                    episode_revision_id=root_revision,
                    memory_id=memory_id,
                    source_revision_id=source[1]["id"],
                    reasons=reasons,
                )
                revision = _insert(
                    conn,
                    owner,
                    scope,
                    identifier,
                    "context",
                    key,
                    data.model_dump_json(),
                    "episode_membership_candidate",
                    request_event,
                    "unconfirmed",
                    WRITER,
                    "inferred",
                )
                for endpoint in (root_id, memory_id):
                    conn.execute("INSERT INTO memory_links VALUES(?,?)", (endpoint, identifier))
                for target in (root_revision, source[1]["id"]):
                    _link(conn, revision, "derived_from", target, evidence=revision)
            entry = _entry(view, identifier)
            if entry:
                items.append(entry)
        _audit(conn, "episode_link_discovery", request_event, "bounded_candidates_only")
        conn.commit()
        return {"status": "available", "items": items, "truncated": truncated}
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def _statement(action, data):
    if action == "withdraw":
        return f"我撤销记忆 {data.memory_id} 与事件 {data.episode_id} 的关联"
    return f"我确认记忆 {data.memory_id} {'属于' if action == 'confirm' else '不属于'}事件 {data.episode_id}"


def decide(store, owner, scope, identifier, action, statement, request_event, run_id):
    from .memory import tokenize

    if action not in {"confirm", "reject", "withdraw"}:
        raise ValueError("Unsupported event membership decision")
    conn = store.store._connect()
    intent = None
    try:
        conn.execute("BEGIN IMMEDIATE")
        if not trusted_request(conn, owner, scope, request_event, run_id):
            return {"status": "denied", "reason": "untrusted_request"}
        view = EvidenceView(conn, owner, scope, store.settings)
        record, entry = _record(view, identifier), _entry(view, identifier)
        if record is None or entry is None:
            return {"status": "denied", "reason": "unavailable"}
        row, head, data = record
        expected = _statement(action, data)
        if not isinstance(statement, str) or statement.strip(" 。！!\n") != expected:
            return {"status": "insufficient", "reason": "explicit_statement_required"}
        target = {"confirm": "confirmed", "reject": "different", "withdraw": "withdrawn"}[action]
        prior = conn.execute(
            "SELECT outcome FROM audit WHERE category='episode_link_decision' AND event_id=?",
            (request_event,),
        ).fetchone()
        receipt = identifier + ":" + action
        if prior and prior[0] != receipt:
            return {"status": "denied", "reason": "request_already_used"}
        if action == "confirm":
            if not entry["basis_valid"] or entry["status"] not in {
                "possible",
                "confirmed",
                "different",
                "withdrawn",
            }:
                return {"status": "insufficient", "reason": entry["reason"]}
            source = _source(view, data.memory_id)
            if source is None or not _usable(view, *source):
                return {"status": "insufficient", "reason": "source_unconfirmed"}
            if source[1]["id"] != data.source_revision_id:
                return {"status": "insufficient", "reason": "version_or_basis_changed"}
            rivals = _rows(view, data.memory_id)
            if len(rivals) > MAX_LINKS:
                return {"status": "denied", "reason": "association_budget"}
            for rival in rivals:
                other = _entry(view, rival[0])
                if (
                    other
                    and other["status"] == "confirmed"
                    and other["episode_id"] != data.episode_id
                ):
                    return {"status": "insufficient", "reason": "another_event_confirmed"}
            same_event = _rows(view, data.episode_id)
            if len(same_event) > MAX_LINKS:
                return {"status": "denied", "reason": "association_budget"}
            for link in same_event:
                other = _entry(view, link[0])
                if other is None:
                    continue
                if (
                    other["status"] == "confirmed"
                    and other["source_event"] == entry["source_event"]
                    and other["candidate_id"] != identifier
                ):
                    return {"status": "insufficient", "reason": "same_source_event"}
        if data.state == target and entry["status"] == target:
            _audit(conn, "episode_link_decision", request_event, receipt)
            conn.commit()
            return {**entry, "status": "already_recorded"}
        if prior:
            return {"status": "denied", "reason": "request_already_used"}
        # Only the link and its derivatives lose evidence. Endpoints are not
        # rewritten, erased, re-appraised or credited for the confirmation.
        if data.state == "confirmed":
            affected = store._dependent_ids(conn, [identifier])
            intent = store._privacy_intent(conn, affected, owner, "episode_link_withdrawn")
            store._purge(conn, [i for i in affected if i != identifier])
            store._purge_growth(conn, [identifier])
            from .persona import PersonaService

            PersonaService.purge_evidence(conn, [identifier])
            store._withdraw_social(conn, [identifier], request_event)
            store._invalidate(conn, owner)
        data.state = target
        before_update(conn, identifier)
        content = data.model_dump_json()
        conn.execute(
            """UPDATE memories SET content=?,evidence=?,source_event=?,updated_at=?,tokens=? WHERE id=?""",
            (content, expected, request_event, utc_now(), tokenize(content), identifier),
        )
        revision = capture(
            conn,
            identifier,
            writer=WRITER,
            source_kind="unconfirmed",
            write_kind="update",
            change_kind="revocation" if action != "confirm" else "temporal_update",
        )
        for ref in (data.episode_revision_id, data.source_revision_id):
            _link(conn, revision, "derived_from", ref, evidence=revision)
        _link(conn, revision, "revises", head["id"])
        if action == "confirm":
            _link(
                conn,
                data.episode_revision_id,
                "co_occurs",
                data.source_revision_id,
                evidence=revision,
            )
        _audit(conn, "episode_link_decision", request_event, receipt)
        result = _entry(view, identifier)
        conn.commit()
        store._privacy_complete([intent])
        return result
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def inspect(store, owner, scope, identifier, request_event, run_id):
    conn = store.store._connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        if not trusted_request(conn, owner, scope, request_event, run_id):
            return {"status": "unavailable"}
        view = EvidenceView(conn, owner, scope, store.settings)
        entry = _entry(view, identifier)
        if entry is None:
            return {"status": "unavailable"}
        _audit(conn, "episode_link_query", request_event, "metadata_only")
        conn.commit()
        return {"status": "available", "item": entry}
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
