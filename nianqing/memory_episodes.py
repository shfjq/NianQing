"""Small explicit episode identities and versioned self-report progress.

No topic matching, identity inference, causal reasoning or state-engine replay.
Identity rows stay immutable; current state is a bounded view over usable steps.
"""

import json
import re
from datetime import UTC, date, datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from .memory_evidence import _link, trusted_request
from .memory_query import EvidenceView
from .memory_versions import _matches, before_update, capture
from .storage import utc_now

MAX_STEPS = 64
ROOT_WRITER = "memory.episode_identity"
STEP_WRITER = "memory.episode_step"
StepKind = Literal["start", "progress", "end", "result"]


class Identity(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    format: Literal[1] = 1
    episode_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    topic: str = Field(min_length=1, max_length=120)
    participants: list[str] = Field(default_factory=list, max_length=1)
    reporter: str = Field(min_length=1)


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    format: Literal[1] = 1
    episode_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    sequence: int = Field(ge=1, le=MAX_STEPS)
    kind: StepKind
    state: Literal["planned", "in_progress", "ended", "result_reported", "unknown"]
    certainty: Literal["reported", "pending"]
    statement: str = Field(min_length=1, max_length=1500)
    when: str | None = None
    precision: Literal["unknown", "day", "instant"] = "unknown"
    corrects_revision_id: str | None = None


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _when(value):
    if value is None:
        return None, "unknown"
    if not isinstance(value, str):
        raise ValueError("An explicit ISO date or timezone-aware time is required")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return date.fromisoformat(value).isoformat(), "day"
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("An event instant requires an explicit timezone")
    return parsed.astimezone(UTC).isoformat(), "instant"


def _classify(statement, kind):
    third = re.search(
        r'他说|她说|别人说|有人说|听说|听到|听见|读到|据说|转述|引用|我猜(?!我)|[“”「」"]',
        statement,
    )
    uncertain = re.search(
        r"可能|也许|或许|大概|似乎|猜测|我猜|不确定|假设|如果|假如|万一|希望|但愿|比如|例如|梦见|想象|故事|虚构|扮演|是否|吗|呢|[?？]",
        statement,
    )
    clause = statement.strip()
    correction = re.fullmatch(r"我(?:之前|刚才|先前)?(?:记错|说错|写错)了[，,:：]\s*(我.+)", clause)
    if correction:
        clause = correction[1]
    own = re.match(r"(?:这次|本次)?我", clause)
    other = re.search(
        r"我的(?:朋友|同学|同事|家人|孩子|老师|父亲|母亲|哥哥|姐姐|弟弟|妹妹)", clause
    )
    if third or uncertain or not own or other:
        return "unknown", "pending", "third_party" if third or other else "unconfirmed"
    if re.search(
        r"(?:不|未|没|没有|不再|并不|从未|尚未|还没|还没有).{0,3}(?:准备|计划|打算|参加|开始|复习|报名)|取消|放弃|退出",
        clause,
    ):
        return "unknown", "pending", "unconfirmed"
    negated_result = re.search(r"(?:未|没|没有|尚未|还没|还没有).{0,4}(?:公布|发布|出来)", clause)
    published = re.match(
        r"(?:我的|我这次的).{0,8}(?:成绩|结果)(?:已经|已|刚刚|终于)?(?:公布|出来|发布)(?:了|啦|[，。！!]|$)",
        clause,
    )
    score = re.match(
        r"(?:我(?:这次)?(?:考试)?(?:考了|得了|考到)|我的(?:这次)?(?:考试)?成绩(?:是|为))\s*\d{1,4}(?:\.\d+)?分",
        clause,
    )
    passed = re.match(r"我(?:这次)?(?:没有|没)?通过(?:了)?(?:这次|本次)?(?:考试|考核|面试)", clause)
    result = (published and not negated_result) or score or passed
    ended = re.match(
        r"(?:(?:我的|我参加的).{0,8}(?:考试|活动|项目|面试|比赛|任务|工作|课程|旅行|手术|会议)(?:已经|已|刚刚|终于)?(?:结束|完成)|我(?:已经|刚刚|终于)?考完)(?:了|啦|[，。！!]|$)",
        clause,
    ) and not re.search(r"(?:未|没|没有|尚未|还没|还没有).{0,3}(?:结束|完成|考完)", clause)
    if kind == "result" and not result:
        return "unknown", "pending", "unconfirmed"
    if kind == "end" and not ended:
        return "unknown", "pending", "unconfirmed"
    if result:
        return "result_reported", "reported", "user_direct"
    if ended:
        return "ended", "reported", "user_direct"
    if re.match(r"我(?:现在|目前|这次)?(?:准备|计划|打算|将参加)", clause):
        return "planned", "reported", "user_direct"
    if re.match(
        r"我(?:现在|今天|已经|正在|这次|重新|再次)?(?:开始|参加|复习|学习|练习|报名|复查|申请|处理|检查|研究|阅读|收集|训练|工作|考试)",
        clause,
    ):
        return "in_progress", "reported", "user_direct"
    return "unknown", "pending", "unconfirmed"


def _root(view, identifier):
    row, head = view.memory(identifier), view.head(identifier)
    if (
        row is None
        or head is None
        or not view.allowed(row, head)
        or head["writer"] != ROOT_WRITER
        or head["status"] != "current"
        or not _matches(head, row)
    ):
        return None
    try:
        data = Identity.model_validate_json(row["content"])
    except ValueError:
        return None
    if (
        data.episode_id != identifier
        or data.reporter != view.owner
        or data.participants not in ([], [view.owner])
    ):
        return None
    return row, head, data


def _receipts(conn, identifier):
    rows = conn.execute(
        "SELECT outcome FROM audit WHERE category='episode_step' AND event_id=? ORDER BY id LIMIT 65",
        (identifier,),
    ).fetchall()
    if len(rows) > MAX_STEPS:
        raise ValueError("Episode receipt budget exceeded")
    result = []
    for index, row in enumerate(rows, 1):
        item = json.loads(row[0])
        if (
            not isinstance(item, dict)
            or set(item) != {"step_id", "sequence"}
            or type(item["sequence"]) is not int
            or item["sequence"] != index
            or not isinstance(item["step_id"], str)
        ):
            raise ValueError("Unverifiable episode receipt")
        result.append(item)
    return result


def _read_step(view, root_head, receipt):
    row, head = view.memory(receipt["step_id"]), view.head(receipt["step_id"])
    if (
        row is None
        or head is None
        or not view.allowed(row, head)
        or head["writer"] != STEP_WRITER
        or head["status"] != "current"
        or not _matches(head, row)
    ):
        return None
    try:
        step = Step.model_validate_json(row["content"])
        when = _when(step.when)
    except ValueError:
        return None
    if (
        step.episode_id != root_head["memory_id"]
        or step.sequence != receipt["sequence"]
        or not view.conn.execute(
            "SELECT 1 FROM memory_links WHERE source_id=? AND derived_id=?",
            (step.episode_id, row["id"]),
        ).fetchone()
        or not view.conn.execute(
            """SELECT 1 FROM memory_associations WHERE source_revision=? AND target_revision=?
            AND evidence_revision=? AND relation_type='derived_from' AND status='active'""",
            (root_head["id"], head["id"], head["id"]),
        ).fetchone()
    ):
        return None
    expected = _classify(step.statement, step.kind)
    if (step.state, step.certainty, head["source_kind"]) != expected:
        return None
    if row["epistemic"] != ("reported" if step.certainty == "reported" else "inferred"):
        return None
    if when != (step.when, step.precision) or row["evidence"] != step.statement:
        return None
    return row, head, step


def _insert(
    conn,
    owner,
    scope,
    identifier,
    kind,
    key,
    content,
    evidence,
    event_id,
    source_kind,
    writer,
    epistemic,
):
    from .memory import tokenize

    at = utc_now()
    conn.execute("INSERT OR IGNORE INTO persons VALUES(?,?)", (owner, at))
    conn.execute(
        "INSERT INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            identifier,
            owner,
            scope,
            scope,
            kind,
            key,
            content,
            evidence,
            event_id,
            0.8 if epistemic == "reported" else 0.5,
            epistemic,
            conn.execute("SELECT created_at FROM events WHERE id=?", (event_id,)).fetchone()[0],
            at,
            tokenize(content),
        ),
    )
    revision = capture(conn, identifier, writer=writer, source_kind=source_kind)
    conn.execute(
        "UPDATE memory_v2_meta SET primary_class='episodic' WHERE memory_id=?", (identifier,)
    )
    return revision


def _save_receipt(conn, request_event, operation, episode_id, step_id, revision):
    response = {
        "operation": operation,
        "episode_id": episode_id,
        "step_id": step_id,
        "revision_id": revision,
    }
    conn.execute(
        "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,'episode_receipt',?,?)",
        (utc_now(), request_event, _json(response)),
    )
    return response


def write_episode(
    store,
    operation,
    owner,
    scope,
    topic,
    statement,
    episode_id,
    step_id,
    request_event,
    run_id,
    kind,
    when,
):
    from .memory import tokenize

    if operation not in {"start", "append", "correct"} or kind not in {
        "start",
        "progress",
        "end",
        "result",
    }:
        raise ValueError("Unsupported episode operation")
    if operation == "append" and kind == "start":
        raise ValueError("New identities require an explicit start")
    if not isinstance(statement, str) or not statement.strip() or len(statement) > 1500:
        raise ValueError("An original statement is required")
    if operation == "start" and not isinstance(topic, str):
        raise ValueError("An explicit topic is required")
    when, precision = _when(when)
    state, certainty, source_kind = _classify(statement, kind)
    conn = store.store._connect()
    intent = None
    try:
        conn.execute("BEGIN IMMEDIATE")
        if not trusted_request(conn, owner, scope, request_event, run_id):
            return {"status": "denied"}
        view = EvidenceView(conn, owner, scope, store.settings)
        old_receipt = conn.execute(
            "SELECT outcome FROM audit WHERE category='episode_receipt' AND event_id=?",
            (request_event,),
        ).fetchone()
        if old_receipt:
            previous = json.loads(old_receipt[0])
            if (
                previous.get("operation") != operation
                or (episode_id and previous.get("episode_id") != episode_id)
                or (step_id and previous.get("step_id") != step_id)
                or not _root(view, previous["episode_id"])
                or not view.memory(previous["step_id"])
            ):
                return {"status": "denied"}
            return {**previous, "status": "already_recorded"}
        if operation == "start":
            episode_id = uuid4().hex
            identity = Identity(
                episode_id=episode_id,
                topic=topic.strip(),
                reporter=owner,
                participants=[owner] if certainty == "reported" else [],
            )
            root_revision = _insert(
                conn,
                owner,
                scope,
                episode_id,
                "context",
                "episode:" + episode_id,
                identity.model_dump_json(),
                topic,
                request_event,
                "unconfirmed",
                ROOT_WRITER,
                "inferred",
            )
            receipts = []
        else:
            root = _root(view, episode_id)
            if root is None:
                return {"status": "denied"}
            root_revision = root[1]["id"]
            receipts = _receipts(conn, episode_id)
        old_revision = None
        if operation == "correct":
            receipt = next((r for r in receipts if r["step_id"] == step_id), None)
            existing = _read_step(view, view.revision(root_revision), receipt) if receipt else None
            if existing is None:
                return {"status": "denied"}
            row, head, previous_step = existing
            old_revision, sequence = head["id"], receipt["sequence"]
            if (previous_step.statement, previous_step.kind, previous_step.when) == (
                statement,
                kind,
                when,
            ):
                response = _save_receipt(
                    conn, request_event, operation, episode_id, step_id, old_revision
                )
                conn.commit()
                return {**response, "status": "already_recorded"}
        else:
            previous = (
                _read_step(view, view.revision(root_revision), receipts[-1]) if receipts else None
            )
            if previous and (previous[2].statement, previous[2].kind, previous[2].when) == (
                statement,
                kind,
                when,
            ):
                response = _save_receipt(
                    conn, request_event, operation, episode_id, previous[0]["id"], previous[1]["id"]
                )
                conn.commit()
                return {**response, "status": "already_recorded"}
            if len(receipts) >= MAX_STEPS:
                return {"status": "denied"}
            step_id, sequence = uuid4().hex, len(receipts) + 1
        step = Step(
            episode_id=episode_id,
            sequence=sequence,
            kind=kind,
            state=state,
            certainty=certainty,
            statement=statement,
            when=when,
            precision=precision,
            corrects_revision_id=old_revision,
        )
        content = step.model_dump_json()
        if old_revision:
            # Correct only this source and its derived outputs. Never reapply
            # social events or treat normal progression as a fact correction.
            affected = store._dependent_ids(conn, [step_id])
            intent = store._privacy_intent(conn, affected, owner, "episode_step_corrected")
            store._purge(conn, [i for i in affected if i != step_id])
            store._purge_growth(conn, [step_id])
            from .persona import PersonaService

            PersonaService.purge_evidence(conn, [step_id])
            store._withdraw_social(conn, [step_id], request_event)
            before_update(conn, step_id)
            conn.execute(
                """UPDATE memories SET content=?,evidence=?,source_event=?,epistemic=?,
                confidence=min(confidence,?),updated_at=?,tokens=? WHERE id=?""",
                (
                    content,
                    statement,
                    request_event,
                    "reported" if certainty == "reported" else "inferred",
                    0.8 if certainty == "reported" else 0.5,
                    utc_now(),
                    tokenize(content),
                    step_id,
                ),
            )
            revision = capture(
                conn,
                step_id,
                writer=STEP_WRITER,
                source_kind=source_kind,
                write_kind="correction",
                change_kind="fact_correction",
            )
            _link(conn, revision, "revises", old_revision)
        else:
            revision = _insert(
                conn,
                owner,
                scope,
                step_id,
                "recent_event",
                f"episode-step:{episode_id}:{sequence}",
                content,
                statement,
                request_event,
                source_kind,
                STEP_WRITER,
                "reported" if certainty == "reported" else "inferred",
            )
            conn.execute("INSERT INTO memory_links VALUES(?,?)", (episode_id, step_id))
            conn.execute(
                "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,'episode_step',?,?)",
                (utc_now(), episode_id, _json({"step_id": step_id, "sequence": sequence})),
            )
        conn.execute(
            """UPDATE memory_revisions SET change_kind=?,event_time_start=?,event_time_precision=?,
            event_time_basis=? WHERE id=?""",
            (
                "fact_correction" if old_revision else "temporal_update",
                when if precision == "instant" else None,
                precision,
                "unknown" if when is None else "reported",
                revision,
            ),
        )
        _link(conn, root_revision, "derived_from", revision, evidence=revision)
        response = _save_receipt(conn, request_event, operation, episode_id, step_id, revision)
        if old_revision:
            store._invalidate(conn, owner)
        conn.commit()
        store._privacy_complete([intent])
        return {
            **response,
            "status": "pending"
            if certainty == "pending"
            else "created"
            if operation == "start"
            else "corrected"
            if old_revision
            else "recorded",
        }
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def stage_summary(stages):
    """Shared legacy stage projection, distinct from verified reality."""
    state, basis, fence, candidates = "unknown", "insufficient", False, []
    for _, current in stages:
        if current is None:
            fence = True
            candidates.clear()
        elif current[2].certainty == "reported":
            fence = False
            candidates.append(current[2])
        elif current[2].corrects_revision_id:
            fence = True
            candidates.clear()
    if candidates and not fence:
        precisions = {s.precision for s in candidates}
        if len(precisions) == 1 and "unknown" not in precisions:
            newest = max(s.when for s in candidates)
            states = {s.state for s in candidates if s.when == newest}
            state = next(iter(states)) if len(states) == 1 else "unknown"
            basis = "reported_time" if len(states) == 1 else "conflicting_reports"
        else:
            state, basis = candidates[-1].state, "latest_self_report"
    return state, basis, fence


def read_episode(store, owner, scope, episode_id, request_event, run_id, limit):
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("Episode query limit must be between 1 and 20")
    unavailable = {"status": "unavailable"}
    conn = store.store._connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        if not trusted_request(conn, owner, scope, request_event, run_id):
            return unavailable
        view = EvidenceView(conn, owner, scope, store.settings)
        root = _root(view, episode_id)
        if root is None:
            return unavailable
        receipts = _receipts(conn, episode_id)
        confirmed, uncertain, invalidated, entries = [], [], [], []
        progress_stages = []
        for receipt in receipts:
            current = _read_step(view, root[1], receipt)
            progress_stages.append((receipt, current))
            if current is None:
                entries.append(("invalidated", dict(receipt)))
                continue
            row, head, step = current
            entry = {
                "step_id": row["id"],
                "revision_id": head["id"],
                "source_event": head["source_event"],
                "source_kind": head["source_kind"],
                **step.model_dump(),
            }
            entry["history"] = []
            for old in conn.execute(
                "SELECT id FROM memory_revisions WHERE memory_id=? AND id!=? ORDER BY revision_no DESC LIMIT 4",
                (row["id"], head["id"]),
            ):
                revision = view.revision(old[0])
                if revision and view.allowed(row, revision):
                    entry["history"].append(
                        {
                            "revision_id": revision["id"],
                            "status": revision["status"],
                            "source_event": revision["source_event"],
                        }
                    )
            tag = "confirmed" if step.certainty == "reported" else "uncertain"
            entries.append((tag, entry))
        state, state_basis, fence = stage_summary(progress_stages)
        remaining = 6000
        for tag, entry in entries[-limit:]:
            if "statement" in entry:
                if len(entry["statement"]) > remaining:
                    continue
                remaining -= len(entry["statement"])
            {"confirmed": confirmed, "uncertain": uncertain, "invalidated": invalidated}[
                tag
            ].append(entry)
        visible = sorted(confirmed + uncertain, key=lambda e: e["sequence"])
        days = {}
        for entry in confirmed:
            if entry["precision"] == "day":
                days.setdefault(entry["when"], []).append(entry["step_id"])
        participants = [owner] if any(tag == "confirmed" for tag, _ in entries) else []
        response = {
            "status": "available",
            "episode_id": episode_id,
            "topic": root[2].topic,
            "participants": participants,
            "reporter": owner,
            "current_state": state,
            "state_basis": state_basis,
            "confirmed": confirmed,
            "uncertain": uncertain,
            "invalidated": invalidated,
            "reported_order": [e["step_id"] for e in visible],
            "date_order": [{"date": day, "step_ids": days[day]} for day in sorted(days)],
            "instant_order": [
                e["step_id"]
                for e in sorted(
                    (e for e in confirmed if e["precision"] == "instant"), key=lambda e: e["when"]
                )
            ],
            "unknown_time": [e["step_id"] for e in confirmed if e["when"] is None],
            "truncated": len(entries) > limit
            or len(visible) + len(invalidated) < min(limit, len(entries)),
        }
        from .memory_episode_links import episode_links

        response["associations"] = episode_links(view, episode_id)
        from .memory_event_progress import build_progress

        response["progress"] = build_progress(view, root, progress_stages, state, fence, limit)
        conn.execute(
            """INSERT INTO audit(at,category,event_id,outcome)
            SELECT ?,'episode_query',?,'episode_inspected' WHERE NOT EXISTS
            (SELECT 1 FROM audit WHERE category='episode_query' AND event_id=?)""",
            (utc_now(), request_event, request_event),
        )
        conn.commit()
        return response
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
