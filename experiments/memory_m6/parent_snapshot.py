"""Read-only M6 parent evidence and private, bounded diagnostic snapshots.

This is not production recovery activation, an anti-rollback authority, or an
authorization to call a model. In particular, a consistent parent does not prove
the original exception has been diagnosed. Every clone remains diagnostic-only.
An unfinished clone is deliberately retained and must never be reused.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import stat
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from nianqing import dialogue_reads, memory_v2, memory_versions
from nianqing.persistence import check_unlinked_path
from nianqing.privacy_journal import JournalError, PrivacyJournal
from nianqing.privacy_registry import binding, ensure
from nianqing.storage import Storage

from .config import campaign_sha256, request_plan
from .scenarios import sequences

SOURCE_COMMIT = "64e8cf41a62b9e7d15931202a3f9f8830fe9365d"
DELIVERY_COMMIT = "227cb949574ab5aa7a3f93f4b5d6ef96b0a05cdc"
PARENT_CAMPAIGN = "m6-minimum-20261203"
SEQUENCE = "preference-correction-recall"
DATABASE = f"evaluation/state/{SEQUENCE}/nianqing.sqlite3"
JOURNAL = DATABASE + ".privacy.json"
FIRST_RECORD = f"evaluation/sequence-{SEQUENCE}.json"
SECOND_RECORD = "evaluation/sequence-relationship-events-continuity.json"
MAX_FILES = 256
MAX_JSON_BYTES = 16 * 1024 * 1024
MAX_FILE_BYTES = 64 * 1024 * 1024
_HASH = re.compile(r"^[0-9a-f]{64}$")


class ParentSnapshotError(ValueError):
    """Only fixed codes leave the private inspector; no exception text is used."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class ParentEvidence:
    parent_run: Path = field(repr=False)
    manifest_sha256: str
    anchor_sha256: str
    campaign_id: str | None
    database_path: Path = field(repr=False)
    journal_path: Path = field(repr=False)
    database_sha256: str
    journal_sha256: str
    verified: bool
    gaps: tuple[str, ...]
    _turns_json: str = field(repr=False)
    _failed_json: str = field(repr=False)
    _checkpoint_json: str = field(repr=False)
    _verification_json: str = field(repr=False)

    @property
    def completed_turns(self):
        return tuple(json.loads(self._turns_json))

    @property
    def failed_turn(self):
        return json.loads(self._failed_json)

    @property
    def checkpoint(self):
        return json.loads(self._checkpoint_json)

    @property
    def verification(self):
        return json.loads(self._verification_json)


@dataclass(frozen=True)
class ParentClone:
    store: object = field(repr=False)
    evidence: ParentEvidence
    _report_json: str = field(repr=False)

    @property
    def report(self):
        return json.loads(self._report_json)


def _fail(code):
    raise ParentSnapshotError(code)


def _json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


def _digest(value):
    return hashlib.sha256(value).hexdigest()


def _identity(path):
    info = path.stat(follow_symlinks=False)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _bytes(path, maximum=MAX_FILE_BYTES):
    check_unlinked_path(path)
    before = _identity(path)
    if not stat.S_ISREG(path.stat(follow_symlinks=False).st_mode) or before[2] > maximum:
        _fail("M61_PARENT_FILE_INVALID")
    descriptor = os.open(
        path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    )
    with os.fdopen(descriptor, "rb") as stream:
        observed = os.fstat(stream.fileno())
        if (observed.st_dev, observed.st_ino) != before[:2]:
            _fail("M61_PARENT_CHANGED")
        data = stream.read(maximum + 1)
    if len(data) > maximum or before != _identity(path):
        _fail("M61_PARENT_CHANGED")
    check_unlinked_path(path)
    return data


def _load(path):
    def pairs(entries):
        result = {}
        for key, value in entries:
            if key in result:
                _fail("M61_PARENT_JSON_INVALID")
            result[key] = value
        return result

    try:
        return json.loads(
            _bytes(path, MAX_JSON_BYTES).decode("utf-8"),
            object_pairs_hook=pairs,
            parse_constant=lambda _: _fail("M61_PARENT_JSON_INVALID"),
        )
    except (UnicodeError, json.JSONDecodeError):
        _fail("M61_PARENT_JSON_INVALID")


def _relative(root, name):
    if not isinstance(name, str) or not name or "\\" in name or ":" in name or "\x00" in name:
        _fail("M61_PARENT_PATH_INVALID")
    path = PurePosixPath(name)
    if (
        path.is_absolute()
        or name != path.as_posix()
        or not path.parts
        or any(part in {".", ".."} for part in path.parts)
    ):
        _fail("M61_PARENT_PATH_INVALID")
    resolved = root.joinpath(*path.parts)
    check_unlinked_path(resolved)
    return resolved


def _file_snapshot(root, names, external):
    if _relative(root, DATABASE + ".restore-quarantine").exists():
        _fail("M61_PARENT_QUARANTINED")
    result = {name: _digest(_bytes(_relative(root, name))) for name in names}
    for suffix in ("-wal", "-shm", "-journal"):
        path = _relative(root, DATABASE + suffix)
        result[DATABASE + suffix] = _digest(_bytes(path)) if path.exists() else None
    for label, path in external.items():
        check_unlinked_path(path)
        result[label] = _digest(_bytes(path)) if path.exists() else None
    # A trusted private directory is required; this is not a hostile-path-race
    # guarantee. Do preserve the identity of every inspected ancestor.
    result["directory_identity"] = [
        [str(index), *_identity(path)[:2]] for index, path in enumerate((root, *root.parents))
    ]
    return result


def _visible_text(value):
    if isinstance(value, str):
        return value
    if (
        isinstance(value, list)
        and value
        and all(
            isinstance(part, dict)
            and set(part) == {"type", "text"}
            and part["type"] == "text"
            and isinstance(part["text"], str)
            for part in value
        )
    ):
        return "".join(part["text"] for part in value)
    _fail("M61_PARENT_WIRE_MISMATCH")


def _wire_matches(call, wire, ordinal):
    if not isinstance(wire, dict) or wire.get("logical_call") != ordinal:
        _fail("M61_PARENT_WIRE_MISMATCH")
    payload, arguments = wire.get("payload"), call.get("actual_llm_kwargs")
    if (
        not isinstance(payload, dict)
        or not isinstance(arguments, dict)
        or payload.get("model") != "deepseek-flash"
        or type(payload.get("max_tokens")) is not int
        or payload["max_tokens"] != 400
        or payload.get("stream") is not False
        or payload.get("tools")
        or payload.get("functions")
        or arguments.get("chat_provider_id") != "nianqing-deepseek-flash"
        or not isinstance(arguments.get("prompt"), str)
        or not isinstance(arguments.get("system_prompt"), str)
        or not isinstance(arguments.get("contexts"), list)
    ):
        _fail("M61_PARENT_WIRE_MISMATCH")
    expected = [{"role": "system", "content": arguments["system_prompt"]}]
    expected += arguments["contexts"]
    expected.append({"role": "user", "content": arguments["prompt"]})
    actual = payload.get("messages")
    if not isinstance(actual, list) or len(actual) != len(expected):
        _fail("M61_PARENT_WIRE_MISMATCH")
    for observed, original in zip(actual, expected, strict=True):
        if (
            not isinstance(observed, dict)
            or not isinstance(original, dict)
            or observed.get("role") != original.get("role")
            or _visible_text(observed.get("content")) != _visible_text(original.get("content"))
            or observed.get("reasoning_content", "") != ""
        ):
            _fail("M61_PARENT_WIRE_MISMATCH")


def _turns(first, second, wires):
    if (
        first.get("id") != SEQUENCE
        or first.get("status") != "INCOMPLETE_STOPPED"
        or first.get("provider_calls") != 9
        or first.get("responses_received") != 9
        or second.get("id") != "relationship-events-continuity"
        or second.get("status") != "NOT_EXECUTED_AFTER_CAMPAIGN_STOP"
        or second.get("provider_calls") != 0
        or second.get("responses_received") != 0
        or not isinstance(wires, list)
        or len(wires) != 9
    ):
        _fail("M61_PARENT_PROGRESS_MISMATCH")
    turns, untouched = first.get("turns"), second.get("turns")
    corpus = sequences("minimum")
    if (
        not isinstance(turns, list)
        or len(turns) != 10
        or not isinstance(untouched, list)
        or len(untouched) != 10
    ):
        _fail("M61_PARENT_PROGRESS_MISMATCH")
    for records, case in ((turns, corpus[0]), (untouched, corpus[1])):
        for index, (row, expected) in enumerate(zip(records, case.turns, strict=True), 1):
            if (
                not isinstance(row, dict)
                or row.get("ordinal") != index
                or row.get("question") != expected.statement
            ):
                _fail("M61_PARENT_CORPUS_MISMATCH")
    count = 0
    for row, planned in zip(
        turns[:5], request_plan()["sequence_request_schedule"][0]["turns"][:5], strict=True
    ):
        calls = row.get("calls")
        expected = ["reply"] + ["memory_extraction"] * planned["eligible_extraction_requests"]
        if (
            row.get("status") != "COMPLETED"
            or row.get("event_status") != "generated"
            or not isinstance(row.get("event_id"), str)
            or not row["event_id"]
            or not isinstance(row.get("final_reply"), str)
            or not row["final_reply"].strip()
            or not isinstance(row.get("raw_reply"), str)
            or not row["raw_reply"].strip()
            or row.get("failure") is not None
            or not isinstance(calls, list)
            or [call.get("purpose") for call in calls] != expected
        ):
            _fail("M61_PARENT_COMPLETED_TURN_INVALID")
        for call in calls:
            if (
                call.get("submission_status") != "RESPONSE_RETURNED"
                or call.get("failure") is not None
                or not isinstance(call.get("raw_reply"), str)
            ):
                _fail("M61_PARENT_REQUEST_OUTCOME_UNKNOWN")
            count += 1
            _wire_matches(call, wires[count - 1], count)
        if calls[0]["raw_reply"] != row["raw_reply"]:
            _fail("M61_PARENT_COMPLETED_TURN_INVALID")
    failed = turns[5]
    if (
        count != 9
        or len({t["event_id"] for t in turns[:6]}) != 6
        or failed.get("status") != "STOPPED_UNVERIFIED_TURN"
        or failed.get("failure") != "PLUGIN_DID_NOT_COMMIT_EXPECTED_TURN"
        or failed.get("event_status") != "failed"
        or failed.get("calls") != []
        or failed.get("raw_reply") is not None
        or not isinstance(failed.get("input"), dict)
        or "actual_llm_kwargs" in failed["input"]
        or "chain" in failed["input"]
    ):
        _fail("M61_PARENT_FAILED_TURN_UNVERIFIED")
    for row in turns[6:] + untouched:
        if (
            row.get("calls") != []
            or row.get("input") is not None
            or row.get("raw_reply") is not None
            or row.get("final_reply") is not None
        ):
            _fail("M61_PARENT_UNEXPECTED_LATER_EXECUTION")
    return turns[:5], failed


def _database(path, journal, completed, failed):
    if path.read_bytes()[18:20] != bytes((2, 2)):
        _fail("M61_PARENT_WAL_NOT_SEALED")
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        if conn.execute("PRAGMA user_version").fetchone()[0] != 9:
            _fail("M61_PARENT_SCHEMA_UNSUPPORTED")
        expected_events = {r["event_id"] for r in completed} | {failed["event_id"]}
        present_events = {row[0] for row in conn.execute("SELECT id FROM events LIMIT 7")}
        if present_events != expected_events:
            _fail("M61_PARENT_PROGRESS_MISMATCH")
        for table, limit in (
            ("memories", 512),
            ("memory_revisions", 512),
            ("dialogue_read_receipts", 5),
            ("dialogue_memory_reads", 5120),
            ("dialogue_history_reads", 320),
        ):
            if len(conn.execute(f"SELECT 1 FROM {table} LIMIT ?", (limit + 1,)).fetchall()) > limit:
                _fail("M61_PARENT_INSPECTION_BUDGET_EXHAUSTED")
        Storage._check_database(conn)
        memory_v2.integrity_check(conn, check_capture_scope=False)
        memory_versions.integrity_check(conn)
        dialogue_reads.integrity_check(conn)
        # Read-only FTS content checks; never issue an FTS rebuild/integrity write.
        if conn.execute("""SELECT 1 FROM memories m LEFT JOIN memory_fts f ON f.memory_id=m.id
            WHERE f.memory_id IS NULL OR f.tokens!=m.tokens
            UNION ALL SELECT 1 FROM memory_fts f LEFT JOIN memories m ON m.id=f.memory_id WHERE m.id IS NULL
            UNION ALL SELECT 1 FROM memory_fts GROUP BY memory_id HAVING count(*)!=1 LIMIT 1""").fetchone():
            _fail("M61_PARENT_DATABASE_INVALID")
        if binding(conn) != journal.checkpoint()["ledger_id"]:
            _fail("M61_PARENT_JOURNAL_INVALID")
        records = journal.load()
        done = {r["event_id"] for r in records if r["kind"] == "completed"}
        if any(r["kind"] == "intent" and r["event_id"] not in done for r in records):
            _fail("M61_PARENT_PENDING_PRIVACY_INTENT")
        try:
            # Binding is already present; this existing registry check reads
            # all intent/applied markers without creating or completing one.
            # The immutable SQLite connection would also reject a write.
            ensure(conn, journal)
        except JournalError:
            _fail("M61_PARENT_JOURNAL_INVALID")
        retained = failed["input"].get("retained_history_rows")
        history = failed["input"].get("history")
        reads = failed["input"].get("read_receipt")
        if (
            not isinstance(retained, list)
            or not isinstance(history, list)
            or not isinstance(reads, dict)
            or len(retained) > 3
        ):
            _fail("M61_PARENT_RECEIPTS_INVALID")
        prior = {row["event_id"]: row for row in completed}
        retained_ids = []
        failed_identity = failed.get("identity", {})
        actor_scope = (failed_identity.get("actor"), failed_identity.get("scope"))
        if any(not isinstance(value, str) or not value for value in actor_scope):
            _fail("M61_PARENT_RECEIPTS_INVALID")
        for entry in retained:
            original = entry.get("row") if isinstance(entry, dict) else None
            if (
                not isinstance(original, dict)
                or set(original) != {"event_id", "prompt", "response"}
                or original.get("event_id") not in prior
            ):
                _fail("M61_PARENT_RECEIPTS_INVALID")
            event_id = original["event_id"]
            persisted = conn.execute(
                "SELECT * FROM dialogue WHERE event_id=?", (event_id,)
            ).fetchone()
            if (
                persisted is None
                or {key: persisted[key] for key in original} != original
                or (persisted["owner"], persisted["scope"]) != actor_scope
                or original["prompt"] != prior[event_id]["question"]
                or original["response"] != prior[event_id]["final_reply"]
            ):
                _fail("M61_PARENT_RECEIPTS_INVALID")
            retained_ids.append(event_id)
        if len(set(retained_ids)) != len(retained_ids) or len(history) != 2 * len(retained_ids):
            _fail("M61_PARENT_RECEIPTS_INVALID")
        used = []
        for index in range(0, len(history), 2):
            question, answer = history[index : index + 2]
            if (
                not isinstance(question, dict)
                or not isinstance(answer, dict)
                or question.get("role") != "user"
                or answer.get("role") != "assistant"
            ):
                _fail("M61_PARENT_RECEIPTS_INVALID")
            matches = [
                event_id
                for event_id in retained_ids
                if prior[event_id]["question"] == _visible_text(question.get("content"))
                and prior[event_id]["final_reply"] == _visible_text(answer.get("content"))
            ]
            if len(matches) != 1:
                _fail("M61_PARENT_RECEIPTS_INVALID")
            used.extend(matches)
        if (
            set(used) != set(retained_ids)
            or len(set(used)) != len(used)
            or {r[0] for r in reads.get("history", [])} != set(used)
        ):
            _fail("M61_PARENT_RECEIPTS_INVALID")
        historical = []
        for row in completed:
            event = conn.execute("SELECT * FROM events WHERE id=?", (row["event_id"],)).fetchone()
            identity = row.get("identity", {})
            if (
                not event
                or event["status"] != "generated"
                or (identity.get("actor"), identity.get("scope")) != actor_scope
                or (event["actor"], event["scope"])
                != (identity.get("actor"), identity.get("scope"))
            ):
                _fail("M61_PARENT_RECEIPTS_INVALID")
            dialogue = conn.execute(
                "SELECT prompt,response FROM dialogue WHERE event_id=?", (row["event_id"],)
            ).fetchone()
            if dialogue and (dialogue["prompt"], dialogue["response"]) != (
                row["question"],
                row["final_reply"],
            ):
                _fail("M61_PARENT_RECEIPTS_INVALID")
            if dialogue is None and row["event_id"] in retained_ids:
                _fail("M61_PARENT_RECEIPTS_INVALID")
            observed = row.get("committed_reads")
            if not isinstance(observed, dict):
                _fail("M61_PARENT_RECEIPTS_INVALID")
            for table in (
                "dialogue_read_receipts",
                "dialogue_memory_reads",
                "dialogue_history_reads",
            ):
                actual = [
                    dict(item)
                    for item in conn.execute(
                        f"SELECT * FROM {table} WHERE event_id=?", (row["event_id"],)
                    )
                ]
                expected = observed.get(table, [])
                same = sorted(_json(r) for r in actual) == sorted(_json(r) for r in expected)
                if (
                    not same
                    and table == "dialogue_read_receipts"
                    and len(actual) == len(expected) == 1
                    and row["event_id"] not in retained_ids
                ):
                    current, original = actual[0], expected[0]
                    before_flags = json.loads(original["coverage"])
                    after_flags = json.loads(current["coverage"])
                    same = (
                        original["status"] in {"recorded", "partial"}
                        and current["status"] == "partial"
                        and after_flags == before_flags + ["dependency_invalidated"]
                        and {k: v for k, v in original.items() if k not in {"status", "coverage"}}
                        == {k: v for k, v in current.items() if k not in {"status", "coverage"}}
                    )
                if not same:
                    _fail("M61_PARENT_RECEIPTS_INVALID")
            historical.append(
                {
                    "event_id": row["event_id"],
                    "dialogue_body": "retained" if dialogue else "not_present_not_reconstructed",
                    "selected_by_original_failed_turn": row["event_id"] in retained_ids,
                }
            )
        for read in conn.execute("SELECT * FROM dialogue_memory_reads"):
            version = conn.execute(
                "SELECT memory_id,source_event,owner_snapshot FROM memory_revisions WHERE id=?",
                (read["revision_id"],),
            ).fetchone()
            owner = conn.execute(
                "SELECT owner FROM dialogue_read_receipts WHERE event_id=?", (read["event_id"],)
            ).fetchone()
            # A corrected/superseded exact revision may legitimately occur in
            # past reads; do not replace it with or require today's head.
            if (
                not version
                or not owner
                or tuple(version) != (read["memory_id"], read["source_event"], owner[0])
            ):
                _fail("M61_PARENT_RECEIPTS_INVALID")
        if conn.execute(
            "SELECT 1 FROM memories WHERE owner!=? OR origin_scope!=? LIMIT 1", actor_scope
        ).fetchone():
            _fail("M61_PARENT_RECEIPTS_INVALID")
        prior = conn.execute(
            "SELECT status FROM events WHERE id=?", (failed["event_id"],)
        ).fetchone()
        if not prior or prior[0] != "failed":
            _fail("M61_PARENT_FAILED_TURN_UNVERIFIED")
        for table, column in (
            ("dialogue", "event_id"),
            ("dialogue_read_receipts", "event_id"),
            ("memory_turn_receipts", "event_id"),
            ("memories", "source_event"),
            ("memory_revisions", "source_event"),
        ):
            if conn.execute(
                f"SELECT 1 FROM {table} WHERE {column}=? LIMIT 1", (failed["event_id"],)
            ).fetchone():
                _fail("M61_PARENT_FAILED_TURN_UNVERIFIED")
        return {
            "historical_dialogue": historical,
            "retained_history_event_ids": retained_ids,
            "current_D2_admission": "REQUIRED_AGAIN_BEFORE_ANY_CONTEXT_USE",
        }
    finally:
        conn.close()


def _source_metadata(external, gaps):
    present = {}
    for name, path in external.items():
        if not path.exists():
            gaps.append(name + "_missing")
            continue
        present[name] = _load(path)
    started, finished = present.get("control_started"), present.get("control_finished")
    if started is not None and (
        not isinstance(started, dict)
        or started.get("format") != "nianqing-m6-dsh-once-started/1"
        or started.get("corpus_sha256") != campaign_sha256()
        or started.get("max_calls") != 37
        or started.get("max_output_tokens_per_request") != 400
        or started.get("provider_id") != "nianqing-deepseek-flash"
        or started.get("model") != "deepseek-flash"
        or started.get("automatic_retry") is not False
    ):
        _fail("M61_PARENT_CONTROL_INVALID")
    if finished is not None and (
        not isinstance(finished, dict)
        or finished.get("status") != "FAILED_NO_RETRY"
        or finished.get("exit_code") != 2
        or finished.get("automatic_retry") is not False
    ):
        _fail("M61_PARENT_CONTROL_INVALID")
    package, delivery = present.get("source_package"), present.get("delivery_receipt")
    if package is not None and (
        not isinstance(package, dict)
        or package.get("source_commit") != SOURCE_COMMIT
        or package.get("corpus_sha256") != campaign_sha256()
        or package.get("schema") != 9
        or package.get("maximum_api_requests") != 37
    ):
        _fail("M61_PARENT_SOURCE_METADATA_INVALID")
    if delivery is not None and (
        not isinstance(delivery, dict)
        or delivery.get("deliveryCommit") != DELIVERY_COMMIT
        or delivery.get("sourceCommit") != SOURCE_COMMIT
        or delivery.get("status") != "VERIFIED_EXTRACTED_NOT_RUN"
    ):
        _fail("M61_PARENT_SOURCE_METADATA_INVALID")
    return PARENT_CAMPAIGN if started is not None else None


def _inspect(parent_run):
    root = Path(parent_run).absolute()
    check_unlinked_path(root)
    if not root.is_dir():
        _fail("M61_PARENT_PATH_INVALID")
    root = root.resolve()
    if _relative(root, DATABASE + ".restore-quarantine").exists():
        _fail("M61_PARENT_QUARANTINED")
    manifest = _load(root / "manifest.json")
    if (
        not isinstance(manifest, dict)
        or manifest.get("campaign") != "M6"
        or manifest.get("business_version") != "v0.6.0a41"
        or manifest.get("schema") != 9
        or manifest.get("plan_name") != "minimum"
        or manifest.get("synthetic_only") is not True
        or manifest.get("status") != "INCOMPLETE_WITH_FAILURE"
        or manifest.get("corpus_sha256") != campaign_sha256()
        or manifest.get("wire_request_attempts") != 9
        or manifest.get("responses_received") != 9
        or manifest.get("artifact_hashing", {}).get("complete") is not True
    ):
        _fail("M61_PARENT_MANIFEST_INVALID")
    hashes = manifest.get("files")
    needed = {
        DATABASE,
        JOURNAL,
        FIRST_RECORD,
        SECOND_RECORD,
        "summary.json",
        "native-wire-requests.json",
    }
    if (
        not isinstance(hashes, dict)
        or not needed <= set(hashes)
        or len(hashes) > MAX_FILES
        or "manifest.json" in hashes
    ):
        _fail("M61_PARENT_MANIFEST_INVALID")
    total_bytes = 0
    for name, digest in hashes.items():
        total_bytes += _relative(root, name).stat().st_size
        if total_bytes > MAX_FILE_BYTES:
            _fail("M61_PARENT_INSPECTION_BUDGET_EXHAUSTED")
        if (
            not isinstance(digest, str)
            or not _HASH.fullmatch(digest)
            or _digest(_bytes(_relative(root, name))) != digest
        ):
            _fail("M61_PARENT_HASH_MISMATCH")
    if any(name.endswith(("-wal", "-shm", "-journal")) for name in hashes):
        _fail("M61_PARENT_MANIFEST_INVALID")
    sealing = manifest.get("database_sealing", {})
    sealed = sealing.get("databases")
    if (
        sealing.get("status") != "CHECKPOINTED_AND_VERIFIED"
        or not isinstance(sealed, list)
        or len(sealed) != 1
    ):
        _fail("M61_PARENT_WAL_NOT_SEALED")
    row = sealed[0]
    if (
        row.get("path") != DATABASE
        or row.get("schema") != 9
        or row.get("journal_mode") != "wal"
        or row.get("integrity_check") != "ok"
        or row.get("checkpoint") != {"busy": 0, "log_frames": 0, "checkpointed_frames": 0}
    ):
        _fail("M61_PARENT_WAL_NOT_SEALED")
    wal = _relative(root, DATABASE + "-wal")
    if wal.exists() and wal.stat().st_size or _relative(root, DATABASE + "-journal").exists():
        _fail("M61_PARENT_WAL_NOT_SEALED")
    bundle = root.parent.parent
    external = {
        "control_started": bundle / "control" / (PARENT_CAMPAIGN + ".started.json"),
        "control_finished": bundle / "control" / (PARENT_CAMPAIGN + ".finished.json"),
        "source_package": bundle / "package-manifest.json",
        "delivery_receipt": bundle.parent.parent / "delivery-receipt.json",
    }
    before = _file_snapshot(root, {"manifest.json", *hashes}, external)
    first, second, wire = (
        _load(root / FIRST_RECORD),
        _load(root / SECOND_RECORD),
        _load(root / "native-wire-requests.json"),
    )
    completed, failed = _turns(first, second, wire)
    summary = _load(root / "summary.json")
    if (
        not isinstance(summary, dict)
        or summary.get("wire_request_attempts") != 9
        or summary.get("responses_received") != 9
        or summary.get("provider_calls") != 9
        or summary.get("completed_turns") != 5
    ):
        _fail("M61_PARENT_PROGRESS_MISMATCH")
    journal = PrivacyJournal(_relative(root, JOURNAL))
    try:
        checkpoint = journal.checkpoint()
    except Exception:
        _fail("M61_PARENT_JOURNAL_INVALID")
    database_report = _database(_relative(root, DATABASE), journal, completed, failed)
    gaps = []
    if first.get("execution_kind") != "real_provider" or any(
        t.get("response_origin") != "real_provider" for t in completed
    ):
        gaps.append("parent_not_real_provider")
    campaign = _source_metadata(external, gaps)
    after = _file_snapshot(root, {"manifest.json", *hashes}, external)
    if before != after:
        _fail("M61_PARENT_CHANGED")
    verification = {
        "format": "nianqing-m61-parent-evidence/1",
        "verified": not gaps,
        "gaps": gaps,
        "proof_scope": "local_cooperative_artifact_consistency_not_external_freshness_or_billing",
        "parent_request_reservations": 9,
        "parent_reply_responses": 5,
        "parent_extraction_responses": 4,
        "remaining_maximum_requests": 28,
        "remaining_reply_requests": 15,
        "remaining_extraction_requests": 13,
        "source_commit_observed": SOURCE_COMMIT if "source_package_missing" not in gaps else None,
        "delivery_commit_observed": DELIVERY_COMMIT
        if "delivery_receipt_missing" not in gaps
        else None,
        "original_exception_type": "UNKNOWN",
        "eligible_for_paid_continuation": False,
        "parent_file_hashes": before,
        "parent_unchanged": True,
        "real_model_calls_by_inspector": 0,
        "database_evidence": database_report,
    }
    return ParentEvidence(
        root,
        before["manifest.json"],
        _digest(_json(before).encode()),
        campaign,
        _relative(root, DATABASE),
        _relative(root, JOURNAL),
        hashes[DATABASE],
        hashes[JOURNAL],
        not gaps,
        tuple(gaps),
        _json(completed),
        _json(failed),
        _json(checkpoint),
        _json(verification),
    )


def inspect_parent(parent_run):
    """Inspect only frozen artifacts. Unknown source metadata remains explicit."""
    try:
        return _inspect(parent_run)
    except ParentSnapshotError:
        raise
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        RuntimeError,
        sqlite3.Error,
    ):
        raise ParentSnapshotError("M61_PARENT_EVIDENCE_UNAVAILABLE") from None


def clone_parent(evidence, target_db, *, storage_factory=Storage.for_synthetic_test):
    """Create a private diagnostic clone, keeping exact IDs, versions and journal.

    Prepare/run must each create a fresh clone and bind a new policy while its
    directory is empty. Do not re-sign a policy for an arbitrary preexisting DB.
    The returned store keeps its original scope token for this process only.
    """
    if not isinstance(evidence, ParentEvidence):
        _fail("M61_PARENT_EVIDENCE_UNAVAILABLE")
    try:
        current = inspect_parent(evidence.parent_run)
    except ParentSnapshotError:
        raise ParentSnapshotError("M61_PARENT_CHANGED") from None
    if current.anchor_sha256 != evidence.anchor_sha256:
        _fail("M61_PARENT_CHANGED")
    target = Path(target_db).absolute()
    try:
        check_unlinked_path(target)
        if (
            not target.parent.is_dir()
            or next(target.parent.iterdir(), None) is not None
            or target.resolve().is_relative_to(evidence.parent_run.parent.parent)
        ):
            _fail("M61_TARGET_NOT_FRESH")
        store = storage_factory(target)
        if (
            store.path.resolve() != target.resolve()
            or store.privacy_journal_path.resolve()
            != target.with_name(target.name + ".privacy.json").resolve()
            or store.persistence.profile != "synthetic-windows-file-sync-v1"
        ):
            _fail("M61_TARGET_POLICY_INVALID")
        store.persistence.preflight_database(target)
        store.persistence.preflight_journal(store.privacy_journal_path)
        descriptor = os.open(
            target, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600
        )
        os.close(descriptor)
        source = sqlite3.connect(evidence.database_path.as_uri() + "?mode=ro&immutable=1", uri=True)
        destination = None
        try:
            destination = sqlite3.connect(target)
            destination.execute("PRAGMA synchronous=FULL")
            source.backup(destination)
        finally:
            if destination is not None:
                destination.close()
            source.close()
        descriptor = os.open(target, os.O_RDWR | getattr(os, "O_BINARY", 0))
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        journal_bytes = _bytes(evidence.journal_path)
        if _digest(journal_bytes) != evidence.journal_sha256:
            _fail("M61_PARENT_CHANGED")
        with store.privacy_journal_path.open("xb") as output:
            output.write(journal_bytes)
            output.flush()
            os.fsync(output.fileno())
        if os.name != "nt":
            descriptor = os.open(target.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        _database(target, store.privacy_journal, current.completed_turns, current.failed_turn)
        if store.privacy_journal.checkpoint() != evidence.checkpoint:
            _fail("M61_PARENT_JOURNAL_INVALID")
        try:
            latest = inspect_parent(evidence.parent_run)
        except ParentSnapshotError:
            raise ParentSnapshotError("M61_PARENT_CHANGED") from None
        if latest.anchor_sha256 != evidence.anchor_sha256:
            _fail("M61_PARENT_CHANGED")
        report = {
            "format": "nianqing-m61-diagnostic-clone/1",
            "status": "DIAGNOSTIC_SNAPSHOT_VERIFIED",
            "parent_anchor_sha256": evidence.anchor_sha256,
            "parent_campaign_id": evidence.campaign_id,
            "snapshot_method": "SQLITE_BACKUP_API_READ_ONLY_SEALED_PARENT",
            "parent_unchanged": True,
            "schema": 9,
            "preserved_completed_turns": 5,
            "preserved_failed_event": True,
            "parent_evidence_verified": evidence.verified,
            "parent_evidence_gaps": list(evidence.gaps),
            "database_bytes_may_differ_because_backup_is_logical": True,
            "journal_bytes_preserved": True,
            "directory_sync": os.name != "nt",
            "persistence": store.persistence_report(),
            "hardware_power_loss_verified": False,
            "eligible_for_paid_continuation": False,
            "original_exception_type": "UNKNOWN",
            "real_model_calls": 0,
            "next_action": "OFFLINE_EXACT_PARENT_REPRODUCTION_ONLY",
        }
        return ParentClone(store, evidence, _json(report))
    except ParentSnapshotError:
        raise
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        RuntimeError,
        sqlite3.Error,
    ):
        raise ParentSnapshotError("M61_CLONE_FAILED") from None
