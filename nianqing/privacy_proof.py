"""Body-free preconditions for a bounded subset of new online private intents.

This is evidence metadata, not another memory authority. Legacy records and
unknown writers remain unverified. No plaintext, content hash or model output
is copied into the independent journal.
"""

import hashlib
import json
import os
import stat
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PRIVATE_ACTIONS = {"privacy_deleted", "source_revoked"}
BOUND = "privacy_online_bound_v1"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class Version(_Model):
    memory_id: str = Field(min_length=1, max_length=256)
    revision_id: str = Field(min_length=1, max_length=256)
    scope: str = Field(min_length=1, max_length=1024)
    origin_scope: str = Field(min_length=1, max_length=1024)
    source_event: str = Field(min_length=1, max_length=1024)
    source_status: Literal["processing", "generated"]
    source_kind: str = Field(min_length=1, max_length=64)
    writer: str = Field(min_length=1, max_length=100)


class Proof(_Model):
    format: Literal[1] = 1
    database_instance: str = Field(pattern=r"^[0-9a-f]{64}$")
    versions: list[Version] = Field(min_length=1, max_length=1024)
    revision_ids: list[str] = Field(max_length=16384)
    event_ids: list[str] = Field(max_length=4096)
    activity_events: list[str] = Field(max_length=4096)
    epoch: int = Field(ge=0)
    audit_watermark: int = Field(ge=0)


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def database_instance(conn):
    """Local file identity only; not a portable or anti-rollback trust root.

    Copying/replacing a DB invalidates pending reconciliation. No path is stored.
    A future trusted migration must handle such pending cases explicitly.
    """
    try:
        path = next(row[2] for row in conn.execute("PRAGMA database_list") if row[1] == "main")
        info = os.stat(path, follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode) or not info.st_ino:
            raise ValueError
        return digest({"device": info.st_dev, "inode": info.st_ino})
    except (OSError, ValueError, StopIteration):
        raise ValueError("online_file_identity_unavailable") from None


def parse(record):
    details = record["details"]
    if record["schema"] != 9 or record["action"] not in PRIVATE_ACTIONS:
        raise ValueError("online_action_unverified")
    if set(details) != {"online_v1"} or len(json.dumps(details).encode()) > 1024 * 1024:
        raise ValueError("online_proof_unavailable")
    proof = Proof.model_validate(details["online_v1"])
    ids = [v.memory_id for v in proof.versions]
    if (
        len(ids) != len(set(ids))
        or set(ids) != {t["memory_id"] for t in record["targets"]}
        or any(t["owner"] != record["owner"] for t in record["targets"])
        or len(set(proof.event_ids)) != len(proof.event_ids)
        or len(set(proof.revision_ids)) != len(proof.revision_ids)
    ):
        raise ValueError("online_proof_identity_mismatch")
    return proof


def capture(conn, ids, owner, action):
    from .dependency_impact import ImpactUnavailable, plan
    from .memory import MemoryStore
    from .memory_query import EvidenceView
    from .memory_versions import _matches

    if action not in PRIVATE_ACTIONS or conn.execute("PRAGMA user_version").fetchone()[0] != 9:
        return None
    try:
        impact = plan(conn, owner, ids)
        if set(impact.memory_ids) != set(ids) or impact.missing_receipts:
            return None
        if impact.unknown_receipts:
            # Existing privacy tombstones contain no model inputs. They do not
            # make every later independent deletion unverifiable. Do not relax
            # the history gate: require absent body and absent read edges.
            erased = 0
            for receipt in conn.execute(
                "SELECT event_id,status,coverage FROM dialogue_read_receipts WHERE owner=? LIMIT 4097",
                (owner,),
            ):
                eid = receipt["event_id"]
                if (
                    receipt["status"] == "partial"
                    and json.loads(receipt["coverage"])
                    == ["long_term_and_history", "privacy_erased"]
                    and not conn.execute(
                        "SELECT 1 FROM dialogue WHERE event_id=?", (eid,)
                    ).fetchone()
                    and not conn.execute(
                        "SELECT 1 FROM dialogue_memory_reads WHERE event_id=?", (eid,)
                    ).fetchone()
                    and not conn.execute(
                        "SELECT 1 FROM dialogue_history_reads WHERE event_id=? OR history_event_id=?",
                        (eid, eid),
                    ).fetchone()
                ):
                    erased += 1
            if erased != impact.unknown_receipts:
                return None
        versions = []
        view = EvidenceView(conn, owner, "", None)
        for mid in sorted(ids):
            row, head = view.memory(mid), view.head(mid)
            event = (
                conn.execute(
                    "SELECT actor,scope,status FROM events WHERE id=?", (row["source_event"],)
                ).fetchone()
                if row
                else None
            )
            if (
                row is None
                or head is None
                or head["status"] != "current"
                or row["owner"] != owner
                or not _matches(head, row)
                or event is None
                or (event["actor"], event["scope"]) != (owner, row["origin_scope"])
                or event["status"] not in {"processing", "generated"}
            ):
                return None
            versions.append(
                Version(
                    memory_id=mid,
                    revision_id=head["id"],
                    scope=row["scope"],
                    origin_scope=row["origin_scope"],
                    source_event=row["source_event"],
                    source_status=event["status"],
                    source_kind=head["source_kind"],
                    writer=head["writer"],
                )
            )
        proof = Proof(
            database_instance=database_instance(conn),
            versions=versions,
            revision_ids=list(impact.revision_ids),
            event_ids=list(impact.event_ids),
            activity_events=list(impact.derived_activity_events),
            epoch=MemoryStore._epoch(conn, owner),
            audit_watermark=conn.execute(
                "SELECT coalesce(max(id),0) FROM audit WHERE category NOT IN ('lifecycle','model','message')"
            ).fetchone()[0],
        ).model_dump(mode="json")
        return proof if len(json.dumps(proof).encode()) <= 1024 * 1024 else None
    except (ImpactUnavailable, ValueError, TypeError, KeyError):
        return None


def bound(record, ledger_id):
    return json.dumps(
        {"format": 1, "intent_hash": record["hash"], "ledger_id": ledger_id}, sort_keys=True
    )
