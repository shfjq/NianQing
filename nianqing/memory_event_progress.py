"""Read-only, bounded event evidence projection, never a new fact writer.

Membership, usable progress and truth are separate. Preserve exact source
versions, unknown time and C3-B's invalidation fence; do not replay state.
"""

import re
from datetime import UTC, datetime

from .memory_episode_links import MAX_LINKS, _entry, _record, _rows, _source
from .memory_episodes import _classify

CORRECTION = r"我(?:之前|刚才|先前)?(?:记错|说错|写错)了[，,:：]\s*(我.+)"
PUBLICATION = (
    r"(?:我的|我这次的).{0,8}(?:成绩|结果)(?:已经|已|刚刚|终于)?(?:公布|出来|发布)(?:了|啦)?"
)
SCORE_PUBLICATION = r"(?:我的(?:这次)?(?:考试)?成绩|我这次的(?:考试)?成绩)(?:已经|已|刚刚|终于)?(?:公布|出来|发布)(?:了|啦)?"
UNCERTAIN = r"可能|也许|或许|假设|如果|猜|希望|不确定|据说|听说|转述|引用|[?？]"


def _instant(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is not None and parsed.utcoffset() is not None:
            return parsed.astimezone(UTC).isoformat()
    except ValueError:
        pass
    return None


def _time(head, step=None):
    if step is not None:
        return {
            "value": step.when,
            "precision": step.precision,
            "basis": "reported" if step.when else "unknown",
        }
    value = _instant(head["event_time_start"])
    precision, basis = head["event_time_precision"], head["event_time_basis"]
    if not value or precision not in {"day", "instant"} or basis not in {"reported", "observed"}:
        return {"value": None, "precision": "unknown", "basis": "unknown"}
    return {
        "value": value[:10] if precision == "day" else value,
        "precision": precision,
        "basis": basis,
    }


def _base(identifier, head=None, *, step=None):
    return {
        "id": identifier,
        "revision_id": head["id"] if head else None,
        "source_event": head["source_event"] if head else None,
        "source_kind": head["source_kind"] if head else None,
        "role": "membership",
        "claim_role": "membership",
        "evidence_status": "pending",
        "state": "unknown",
        "eligible": False,
        "supports_current": False,
        "reason": "membership_only",
        "outcome": None,
        "event_time": _time(head, step)
        if head
        else {"value": None, "precision": "unknown", "basis": "unknown"},
        **{
            key: _instant(head[key]) if head else None
            for key in ("asserted_at", "received_at", "recorded_at")
        },
        "late": None,
        "corrects_revision_id": None,
        "duplicate_of": None,
    }


def _atom(text):
    """One complete result clause only; no multi-subject/multi-score guessing."""
    text = text.strip(" 。！!\n")
    score = re.fullmatch(
        r"(?:(?:我(?:这次)?(?:考试)?(?:考了|得了|考到)|我的(?:这次)?(?:考试)?成绩(?:是|为))\s*"
        r"|" + SCORE_PUBLICATION + r"[，,]\s*(?:得了|考了|分数是))"
        r"(\d{1,4}(?:\.\d{1,4})?)分",
        text,
    )
    if score:
        whole, _, fraction = score[1].partition(".")
        fraction = "".join(str(int(digit)) for digit in fraction)
        value = str(int(whole))
        if fraction.rstrip("0"):
            value += "." + fraction.rstrip("0")
        return {"slot": "score", "value": value}
    passed = re.fullmatch(
        r"我(?:这次)?(没有|没)?通过(?:了)?(?:这次|本次)?(?:考试|考核|面试)了?", text
    )
    if passed:
        return {"slot": "assessment_outcome", "value": "failed" if passed[1] else "passed"}
    return None


def _correction_target(view, row, head, specific):
    target = specific or (
        head["previous_revision_id"] if head["change_kind"] == "fact_correction" else None
    )
    previous = view.revision(target) if target else None
    if (
        previous
        and previous["memory_id"] == row["id"]
        and previous["status"] == "corrected"
        and view.allowed(row, previous)
    ):
        return target
    return None


def _qualify(view, row, head, *, step=None):
    result = _base(row["id"], head, step=step)
    # Only the original plain evidence clause is interpreted. No media/claim
    # JSON, generated paraphrase, provider/path or processing event is a report.
    text = row["evidence"].strip()
    if len(text) > 2000 or text.startswith(("{", "[")):
        result["reason"] = "structured_source_not_interpreted"
        return result
    state, certainty, _ = _classify(text, step.kind if step else "progress")
    correction = re.fullmatch(CORRECTION, text)
    target = _correction_target(view, row, head, step.corrects_revision_id if step else None)
    role = (
        "correction" if correction or target or (step and step.corrects_revision_id) else "progress"
    )
    result.update(role=role, claim_role=role, corrects_revision_id=target)
    if role == "correction" and not target:
        result["reason"] = "correction_target_unresolved"
        return result
    if head["source_kind"] not in {"user_direct", "system_observation"} or head[
        "epistemic"
    ] not in {"reported", "observed"}:
        result["reason"] = "original_report_required"
        return result
    if certainty != "reported":
        if (
            not step
            and not re.search(UNCERTAIN + r"|准备|计划|开始|正在|结束|考完|成绩|结果|通过", text)
            and role != "correction"
        ):
            result.update(
                role="background",
                claim_role="background",
                reason="related_background",
                evidence_status="observed"
                if head["source_kind"] == "system_observation"
                else "reported",
            )
        else:
            result["reason"] = "insufficient_progress_statement"
        return result
    clause = correction[1] if correction else text
    outcome = _atom(clause) if state == "result_reported" else None
    if (
        state == "result_reported"
        and not outcome
        and not re.fullmatch(PUBLICATION + r"[。！!]?", clause)
    ):
        result["reason"] = "unsupported_result_detail"
        return result
    result.update(
        state=state,
        outcome=outcome,
        evidence_status="observed" if head["source_kind"] == "system_observation" else "reported",
        eligible=True,
        supports_current=True,
        reason="validated_progress_clause",
    )
    return result


def _linked(view, root_id):
    rows = _rows(view, root_id)
    entries, gap, hidden = [], False, False
    for row in rows[:MAX_LINKS]:
        link = _entry(view, row[0])
        if link is None:
            hidden = True
            continue
        record = _record(view, row[0])
        head = view.revision(link["source_revision_id"])
        entry = _base(link["memory_id"], head)
        entry.update(
            candidate_id=link["candidate_id"],
            association_status=link["status"],
            association_revision_id=link["revision_id"],
            reason=link["reason"],
        )
        if link["status"] == "confirmed":
            source = _source(view, link["memory_id"])
            if source:
                entry.update(_qualify(view, *source))
        elif link["status"] in {"withdrawn", "invalidated"}:
            entry["evidence_status"] = link["status"]
            # A formerly usable membership can leave a gap, never a cached
            # result. Old source bodies are not interpreted to fill that gap.
            prior = view.revision(record[1]["previous_revision_id"]) if record else None
            gap |= bool(record and record[2].state == "confirmed") or bool(
                prior
                and view.allowed(record[0], prior)
                and '"state":"confirmed"' in prior["content"]
            )
        elif link["status"] == "different":
            entry["evidence_status"] = "excluded"
        entries.append(entry)
    return entries, gap, hidden or len(rows) > MAX_LINKS


def _late(entries):
    ordered = sorted(
        (e for e in entries if e["eligible"] and e["received_at"]),
        key=lambda e: (e["received_at"], e["revision_id"]),
    )
    latest = {}
    # Equal receipt times do not establish ingestion order between records.
    for received in sorted({e["received_at"] for e in ordered}):
        batch = [e for e in ordered if e["received_at"] == received]
        for entry in batch:
            time = entry["event_time"]
            if time["value"]:
                entry["late"] = bool(
                    latest.get(time["precision"]) and time["value"] < latest[time["precision"]]
                )
        for entry in batch:
            time = entry["event_time"]
            if time["value"]:
                latest[time["precision"]] = max(
                    latest.get(time["precision"], time["value"]), time["value"]
                )


def _conflicts(entries):
    groups = {}
    for entry in entries:
        if entry["supports_current"] and entry["outcome"]:
            atom = entry["outcome"]
            groups.setdefault(atom["slot"], {}).setdefault(atom["value"], []).append(entry)
    result = []
    for slot, values in groups.items():
        if len(values) < 2:
            continue
        affected = [entry for batch in values.values() for entry in batch]
        for entry in affected:
            entry.update(role="conflict", supports_current=False)
        result.append(
            {
                "slot": slot,
                "values": sorted(values)[:8],
                "revision_ids": [e["revision_id"] for e in affected[:8]],
                "truncated": len(values) > 8 or len(affected) > 8,
            }
        )
    return result[:8]


def _state(entries, conflicts, gap):
    if conflicts:
        return "unknown", "result_conflict"
    if gap:
        return "unknown", "evidence_gap"
    active = [e for e in entries if e["supports_current"]]
    if not active:
        return "unknown", "insufficient"
    states = {e["state"] for e in active}
    if len(states) == 1:
        return next(iter(states)), "consistent_available_reports"
    precisions = {e["event_time"]["precision"] for e in active}
    if len(precisions) == 1 and "unknown" not in precisions:
        newest = max(e["event_time"]["value"] for e in active)
        states = {e["state"] for e in active if e["event_time"]["value"] == newest}
        return (
            (next(iter(states)), "reported_time")
            if len(states) == 1
            else ("unknown", "temporal_ambiguity")
        )
    return "unknown", "unordered_reports"


def build_progress(view, root, stages, stage_state, stage_fence, limit, *, capture_entries=None):
    """Called only inside the original authenticated event query transaction."""
    entries, segment = [], []
    for receipt, current in stages:
        if current is None:
            entry = _base(receipt["step_id"])
            entry.update(evidence_status="invalidated", reason="stage_unavailable")
        else:
            row, head, step = current
            entry = _qualify(view, row, head, step=step)
        entries.append(entry)
        if current is None or (current[2].corrects_revision_id and not entry["eligible"]):
            for previous in segment:
                previous["supports_current"] = False
            segment.clear()
        elif entry["supports_current"]:
            segment.append(entry)
    linked, gap, incomplete = _linked(view, root[0]["id"])
    entries.extend(linked)
    seen = {}
    for entry in entries:
        if not entry["eligible"]:
            continue
        key = (
            entry["source_event"],
            entry["state"],
            str(entry["outcome"]),
            str(entry["event_time"]),
        )
        if key in seen:
            entry.update(
                duplicate_of=seen[key],
                evidence_status="duplicate",
                eligible=False,
                supports_current=False,
            )
        else:
            seen[key] = entry["id"]
    _late(entries)
    count = len({e["source_event"] for e in entries if e["supports_current"]})
    conflicts = _conflicts(entries)
    state, basis = _state(entries, conflicts, stage_fence or gap or incomplete)
    if capture_entries is not None:
        capture_entries.extend(entries)
    visible = entries[-limit:]
    days = {}
    for entry in visible:
        time = entry["event_time"]
        if entry["eligible"] and time["precision"] == "day":
            days.setdefault(time["value"], []).append(entry["id"])
    return {
        "stage_state": stage_state,
        "current_state": state,
        "state_basis": basis,
        "result_status": "conflict"
        if conflicts
        else "reported"
        if state == "result_reported"
        else "pending",
        "entries": visible,
        "conflicts": conflicts,
        "timeline": {
            "date_order": [{"date": day, "ids": days[day]} for day in sorted(days)],
            "instant_order": [
                e["id"]
                for e in sorted(
                    (
                        e
                        for e in visible
                        if e["eligible"] and e["event_time"]["precision"] == "instant"
                    ),
                    key=lambda e: e["event_time"]["value"],
                )
            ],
            "received_order": [
                e["id"]
                for e in sorted(
                    (e for e in visible if e["received_at"]),
                    key=lambda e: (e["received_at"], e["id"]),
                )
            ],
            "unknown_time": [e["id"] for e in visible if e["event_time"]["value"] is None],
            "late_records": [e["id"] for e in visible if e["late"]],
        },
        "source_event_count": count,
        "truncated": incomplete or len(entries) > limit,
        "coverage": "current_accessible_evidence_only",
        "read_only": True,
    }
