"""Durable QQ operation receipts and route metadata, never a relationship database.

A reservation survives transport failure. Unknown outcomes are terminal so a restart
cannot repeat a possibly successful external operation. The caller supplies the
current runtime/policy guard, evaluated inside the claim transaction.
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from . import queued_reads
from .timeline import to_utc

TERMINAL = {
    "sent",
    "verified",
    "accepted",
    "unsupported",
    "failed",
    "unknown",
    "cancelled",
    "denied",
    "expired",
}
CONTACT_FLAGS = {"known", "is_friend", "declined", "dnd", "blocked"}


def _time(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return to_utc(value)


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _record(row):
    if row is None:
        return None
    result = dict(row)
    for name in ("payload", "evidence", "result"):
        if name in result:
            result[name] = json.loads(result[name])
    for name in CONTACT_FLAGS:
        if name in result:
            result[name] = bool(result[name])
    return result


class QQLedger:
    def __init__(self, store, clock=None, settings=None):
        self.store = store
        self.clock = clock or (lambda: datetime.now(UTC))
        self.settings = settings

    def now(self):
        return to_utc(self.clock())

    async def db(self, operation):
        def run():
            conn = self.store._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                result = operation(conn)
                conn.commit()
                return result
            except BaseException:
                conn.rollback()
                raise
            finally:
                conn.close()

        return await asyncio.to_thread(run)

    async def inbound(self, data):
        """Deduplicate a real platform event; never retain its message text here."""
        now = self.now().isoformat()
        kind = data["kind"]
        if kind not in {"message", "poke", "friend_request"}:
            raise ValueError("Unsupported QQ inbound kind")
        if not data.get("event_id"):
            raise ValueError("A stable platform event ID is required")
        if kind == "friend_request" and not data.get("request_flag"):
            raise ValueError("A real request flag is required")

        def insert(conn):
            if not conn.execute(
                "INSERT OR IGNORE INTO qq_inbound VALUES(?,?,?)", (data["event_id"], kind, now)
            ).rowcount:
                return False
            route = (
                data["platform_id"],
                data["self_id"],
                data["user_id"],
                data.get("group_id") or "",
            )
            old = conn.execute(
                "SELECT * FROM qq_contacts WHERE platform_id=? AND self_id=? AND user_id=? AND group_id=?",
                route,
            ).fetchone()
            appropriate = (
                kind == "message"
                and bool(data.get("text", "").strip())
                and data.get("appropriate", True)
                and not data.get("declined", False)
            )
            declined = bool(old["declined"]) if old else False
            if data.get("declined"):
                declined = True
            if data.get("restore_contact"):
                declined = False
            person_unanswered = conn.execute(
                "SELECT coalesce(max(unanswered),0) FROM qq_contacts WHERE platform_id=? AND self_id=? AND user_id=?",
                route[:3],
            ).fetchone()[0]
            unanswered = 0 if appropriate else person_unanswered
            interacted = now if appropriate else old["last_interaction_at"] if old else None
            values = (
                *route,
                data["actor"],
                data["scope"],
                1,
                int(data.get("is_friend", old["is_friend"] if old else False)),
                unanswered,
                int(declined),
                old["dnd"] if old else 0,
                old["blocked"] if old else 0,
                interacted,
                now,
            )
            conn.execute(
                "INSERT INTO qq_contacts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(platform_id,self_id,user_id,group_id) DO UPDATE SET actor=excluded.actor,scope=excluded.scope,known=excluded.known,is_friend=excluded.is_friend,unanswered=excluded.unanswered,declined=excluded.declined,last_interaction_at=excluded.last_interaction_at,updated_at=excluded.updated_at",
                values,
            )
            if appropriate:
                conn.execute(
                    "UPDATE qq_contacts SET unanswered=0,updated_at=? WHERE platform_id=? AND self_id=? AND user_id=?",
                    (now, *route[:3]),
                )
            if kind == "friend_request":
                conn.execute(
                    "INSERT OR IGNORE INTO qq_requests VALUES(?,?,?,?,?,?,?,'pending',?,?)",
                    (
                        *route[:2],
                        data["request_flag"],
                        data["user_id"],
                        data["actor"],
                        data["scope"],
                        data["event_id"],
                        now,
                        now,
                    ),
                )
            return True

        return await self.db(insert)

    async def contact(self, platform_id, self_id, user_id, group_id=None):
        return await self.db(
            lambda conn: _record(
                conn.execute(
                    "SELECT * FROM qq_contacts WHERE platform_id=? AND self_id=? AND user_id=? AND group_id=?",
                    (platform_id, self_id, user_id, group_id or ""),
                ).fetchone()
            )
        )

    async def set_contact(self, platform_id, self_id, user_id, group_id=None, **changes):
        if not changes or not set(changes) <= CONTACT_FLAGS | {"unanswered"}:
            raise ValueError("Unsupported contact metadata change")
        for key, value in changes.items():
            if key in CONTACT_FLAGS and type(value) is not bool:
                raise ValueError("Contact flags must be boolean")
            if key == "unanswered" and (type(value) is not int or value < 0):
                raise ValueError("Invalid unanswered count")
        fields = ",".join(f"{key}=?" for key in changes)

        def update(conn):
            if "unanswered" in changes:
                conn.execute(
                    "UPDATE qq_contacts SET unanswered=?,updated_at=? WHERE platform_id=? AND self_id=? AND user_id=?",
                    (changes["unanswered"], self.now().isoformat(), platform_id, self_id, user_id),
                )
            return bool(
                conn.execute(
                    f"UPDATE qq_contacts SET {fields},updated_at=? WHERE platform_id=? AND self_id=? AND user_id=? AND group_id=?",
                    (
                        *changes.values(),
                        self.now().isoformat(),
                        platform_id,
                        self_id,
                        user_id,
                        group_id or "",
                    ),
                ).rowcount
            )

        return await self.db(update)

    async def targets(self):
        return await self.db(
            lambda conn: [
                _record(r)
                for r in conn.execute(
                    "SELECT * FROM qq_contacts ORDER BY last_interaction_at DESC,updated_at DESC LIMIT 256"
                )
            ]
        )

    async def enqueue(self, data, *, guard=None, read_operation_id=None):
        now = self.now()
        due = _time(data.get("due_at") or now)
        expires = _time(data.get("expires_at") or due + timedelta(hours=2))
        if expires <= due:
            raise ValueError("QQ operation expiry must follow due time")
        evidence = list(dict.fromkeys(data.get("evidence", [])))
        if len(evidence) > 64 or not all(isinstance(i, str) for i in evidence):
            raise ValueError("Invalid operation evidence")
        payload = _json(data.get("payload", {}))
        if len(payload) > 50000 or not isinstance(data.get("payload", {}), dict):
            raise ValueError("Invalid operation payload")
        if not data.get("dedup_key"):
            raise ValueError("A durable deduplication key is required")

        def insert(conn):
            if guard is not None and not guard(conn):
                from .memory import MemoryContextChanged

                raise MemoryContextChanged
            old = conn.execute(
                "SELECT id FROM qq_operations WHERE dedup_key=?", (data["dedup_key"],)
            ).fetchone()
            if old:
                return old[0]
            # Only this trusted insertion boundary issues the reserved receipt.
            # A caller/model-supplied envelope is discarded, never accepted.
            stored_payload = queued_reads.body(data.get("payload", {}))
            if read_operation_id is not None:
                prior = conn.execute(
                    "SELECT * FROM qq_operations WHERE id=?", (read_operation_id,)
                ).fetchone()
                if (
                    prior is None
                    or prior["kind"] not in {"private_message", "group_message"}
                    or prior["status"] != "cancelled"
                    or json.loads(prior["result"]).get("error") != "voice_selected"
                    or any(
                        prior[key] != (data.get(key) or "")
                        for key in (
                            "platform_id",
                            "self_id",
                            "user_id",
                            "group_id",
                            "actor",
                            "scope",
                        )
                    )
                    or not queued_reads.validate(
                        conn, data["actor"], data["scope"], prior["payload"], self.settings
                    )
                ):
                    from .memory import MemoryContextChanged

                    raise MemoryContextChanged
                stored_payload[queued_reads.KEY] = json.loads(prior["payload"])[queued_reads.KEY]
            else:
                stored_payload[queued_reads.KEY] = queued_reads.bind(
                    conn,
                    data["actor"],
                    data["scope"],
                    contexts=(getattr(guard, "read_context", None),),
                    evidence=evidence,
                    settings=self.settings,
                )
            if (
                conn.execute(
                    "SELECT count(*) FROM qq_operations WHERE status='pending'"
                ).fetchone()[0]
                >= 100
            ):
                raise ValueError("QQ pending queue limit")
            identifier = uuid4().hex
            conn.execute(
                "INSERT INTO qq_operations VALUES(?,?,?,?,?,?,?,?,'pending',?,?,?,?,?,?,NULL,NULL,'{}',?)",
                (
                    identifier,
                    data["platform_id"],
                    data["self_id"],
                    data["user_id"],
                    data.get("group_id") or "",
                    data["actor"],
                    data["scope"],
                    data["kind"],
                    _json(stored_payload),
                    _json(evidence),
                    data.get("event_id"),
                    now.isoformat(),
                    due.isoformat(),
                    expires.isoformat(),
                    data["dedup_key"],
                ),
            )
            return identifier

        return await self.db(insert)

    async def operation(self, identifier):
        return await self.db(
            lambda conn: _record(
                conn.execute("SELECT * FROM qq_operations WHERE id=?", (identifier,)).fetchone()
            )
        )

    async def pending(self):
        def read(conn):
            self._expire(conn)
            return [
                _record(r)
                for r in conn.execute(
                    "SELECT * FROM qq_operations WHERE status='pending' AND due_at<=? ORDER BY due_at,rowid LIMIT 100",
                    (self.now().isoformat(),),
                )
            ]

        return await self.db(read)

    def _expire(self, conn):
        self._retire_requests(
            conn,
            conn.execute(
                "SELECT * FROM qq_operations WHERE status='pending' AND expires_at<=? AND kind='friend_request'",
                (self.now().isoformat(),),
            ).fetchall(),
            "deferred",
        )
        return conn.execute(
            "UPDATE qq_operations SET status='expired',finished_at=?,result=? WHERE status='pending' AND expires_at<=?",
            (
                self.now().isoformat(),
                '{"status":"expired","error":"expired_no_replay"}',
                self.now().isoformat(),
            ),
        ).rowcount

    async def claim(self, identifier, guard=None):
        def reserve(conn):
            self._expire(conn)
            row = conn.execute(
                "SELECT * FROM qq_operations WHERE id=? AND status='pending' AND due_at<=?",
                (identifier, self.now().isoformat()),
            ).fetchone()
            if row is None or (guard is not None and not guard(conn)):
                return None
            # Standalone ledgers are storage primitives, not authorized senders.
            # Production services always supply settings and their policy guard.
            if self.settings is not None and not queued_reads.validate(
                conn, row["actor"], row["scope"], row["payload"], self.settings
            ):
                conn.execute(
                    "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
                    (
                        self.now().isoformat(),
                        "queue_dependency",
                        row["event_id"],
                        "queued_dependency_unavailable",
                    ),
                )
                return None
            conn.execute(
                "UPDATE qq_operations SET status='running',started_at=? WHERE id=?",
                (self.now().isoformat(), identifier),
            )
            payload = json.loads(row["payload"])
            if (
                row["kind"] == "private_message"
                or (row["kind"] == "voice_message" and not row["group_id"])
            ) and not payload.get("explicit_request", False):
                conn.execute(
                    "UPDATE qq_contacts SET unanswered=unanswered+1,updated_at=? WHERE platform_id=? AND self_id=? AND user_id=?",
                    (self.now().isoformat(), row["platform_id"], row["self_id"], row["user_id"]),
                )
            return _record(
                conn.execute("SELECT * FROM qq_operations WHERE id=?", (identifier,)).fetchone()
            )

        return await self.db(reserve)

    async def finish(self, identifier, result):
        if hasattr(result, "model_dump"):
            result = result.model_dump(mode="json")
        status = result.get("status")
        if status not in TERMINAL:
            raise ValueError("Only actual terminal QQ outcomes can be recorded")
        # Transport data can echo content/tokens. The durable receipt keeps only fixed
        # outcome metadata; any authorised knowledge belongs in the canonical memory.
        receipt = {key: result[key] for key in ("status", "external_id", "error") if key in result}

        def complete(conn):
            row = conn.execute("SELECT * FROM qq_operations WHERE id=?", (identifier,)).fetchone()
            if row is None or row["status"] not in {"pending", "running"}:
                return False
            if row["status"] != "running" and status in {"sent", "verified", "accepted", "unknown"}:
                return False
            conn.execute(
                "UPDATE qq_operations SET status=?,finished_at=?,result=? WHERE id=?",
                (status, self.now().isoformat(), _json(receipt), identifier),
            )
            if row["kind"] == "friend_request":
                payload = json.loads(row["payload"])
                flag = payload.get("request_flag")
                request_status = None
                if (
                    status in {"accepted", "verified", "sent"}
                    and type(payload.get("approve")) is bool
                ):
                    request_status = "accepted" if payload["approve"] else "rejected"
                elif status == "unknown":
                    request_status = "unknown"
                elif status in {"cancelled", "failed", "unsupported"}:
                    request_status = "deferred"
                if flag and request_status:
                    origins = (
                        ("pending", "deferred", "processing")
                        if row["status"] == "running"
                        else ("pending", "deferred")
                    )
                    marks = ",".join("?" for _ in origins)
                    conn.execute(
                        f"UPDATE qq_requests SET status=?,updated_at=? WHERE platform_id=? AND self_id=? AND flag=? AND status IN ({marks})",
                        (
                            request_status,
                            self.now().isoformat(),
                            row["platform_id"],
                            row["self_id"],
                            flag,
                            *origins,
                        ),
                    )
            conn.execute(
                "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
                (self.now().isoformat(), "qq_operation", row["event_id"], status),
            )
            return True

        return await self.db(complete)

    async def recover(self):
        def recover(conn):
            now = self.now().isoformat()
            self._retire_requests(
                conn,
                conn.execute(
                    "SELECT * FROM qq_operations WHERE status='running' AND kind='friend_request'"
                ).fetchall(),
                "unknown",
            )
            self._retire_requests(
                conn,
                conn.execute(
                    "SELECT * FROM qq_operations WHERE status='pending' AND due_at<=? AND kind='friend_request'",
                    (now,),
                ).fetchall(),
                "deferred",
            )
            interrupted = conn.execute(
                "UPDATE qq_operations SET status='unknown',finished_at=?,result=? WHERE status='running'",
                (now, '{"status":"unknown","error":"interrupted_no_retry"}'),
            ).rowcount
            expired = conn.execute(
                "UPDATE qq_operations SET status='expired',finished_at=?,result=? WHERE status='pending' AND due_at<=?",
                (now, '{"status":"expired","error":"offline_no_replay"}', now),
            ).rowcount
            if interrupted or expired:
                conn.execute(
                    "INSERT INTO audit(at,category,outcome) VALUES(?,?,?)",
                    (now, "qq_recovery", "interrupted_or_expired_no_replay"),
                )
            return {"unknown": interrupted, "expired": expired}

        return await self.db(recover)

    def _retire_requests(self, conn, operations, status):
        for row in operations:
            flag = json.loads(row["payload"]).get("request_flag")
            if flag:
                origins = (
                    ("pending", "deferred", "processing")
                    if row["status"] == "running"
                    else ("pending", "deferred")
                )
                marks = ",".join("?" for _ in origins)
                conn.execute(
                    f"UPDATE qq_requests SET status=?,updated_at=? WHERE platform_id=? AND self_id=? AND flag=? AND status IN ({marks})",
                    (
                        status,
                        self.now().isoformat(),
                        row["platform_id"],
                        row["self_id"],
                        flag,
                        *origins,
                    ),
                )

    @staticmethod
    def counts_in(conn, platform_id, self_id, user_id, group_id, day_start, day_end):
        rows = conn.execute(
            "SELECT kind,payload,user_id,group_id FROM qq_operations WHERE platform_id=? AND self_id=? AND started_at>=? AND started_at<?",
            (
                platform_id,
                self_id,
                _time(day_start).isoformat(),
                _time(day_end).isoformat(),
            ),
        ).fetchall()
        result = {"private_today": 0, "group_today": 0, "poke_today": 0, "operation_today": 0}
        for row in rows:
            if json.loads(row["payload"]).get("explicit_request", False):
                continue
            if row["kind"] == "private_message" or (
                row["kind"] == "voice_message" and not row["group_id"]
            ):
                result["private_today"] += int(row["user_id"] == user_id)
            elif row["kind"] == "group_message" or (
                row["kind"] == "voice_message" and row["group_id"]
            ):
                result["group_today"] += int(bool(group_id) and row["group_id"] == group_id)
            elif row["kind"] == "poke":
                result["poke_today"] += int(row["user_id"] == user_id)
            else:
                result["operation_today"] += 1
        return result

    async def counts(self, platform_id, self_id, user_id, group_id, day_start, day_end):
        return await self.db(
            lambda conn: self.counts_in(
                conn, platform_id, self_id, user_id, group_id, day_start, day_end
            )
        )

    async def audit(self, kind, reason, event_id=None):
        if not re.fullmatch(r"[a-z0-9_:.-]{1,120}", kind) or not re.fullmatch(
            r"[a-z0-9_:.-]{1,160}", reason
        ):
            raise ValueError("Audit requires a fixed outcome category")
        await self.db(
            lambda conn: (
                conn.execute(
                    "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
                    (self.now().isoformat(), "qq:" + kind, event_id, reason),
                ).rowcount
            )
        )

    async def cancel_group(self, platform_id, self_id, group_id):
        return await self.db(
            lambda conn: (
                conn.execute(
                    "UPDATE qq_operations SET status='cancelled',finished_at=?,result=? WHERE platform_id=? AND self_id=? AND group_id=? AND status IN ('pending','running')",
                    (
                        self.now().isoformat(),
                        '{"status":"cancelled","error":"group_left"}',
                        platform_id,
                        self_id,
                        group_id,
                    ),
                ).rowcount
            )
        )

    async def requests(self, status="pending"):
        return await self.db(
            lambda conn: [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM qq_requests WHERE status=? ORDER BY received_at LIMIT 100",
                    (status,),
                )
            ]
        )

    async def request(self, flag, platform_id, self_id):
        return await self.db(
            lambda conn: _record(
                conn.execute(
                    "SELECT * FROM qq_requests WHERE flag=? AND platform_id=? AND self_id=?",
                    (flag, platform_id, self_id),
                ).fetchone()
            )
        )

    async def set_request(self, flag, platform_id, self_id, status):
        if status not in {"pending", "processing", "deferred", "accepted", "rejected", "unknown"}:
            raise ValueError("Invalid friend request state")
        return bool(
            await self.db(
                lambda conn: (
                    conn.execute(
                        "UPDATE qq_requests SET status=?,updated_at=? WHERE flag=? AND platform_id=? AND self_id=? AND status IN ('pending','deferred','processing')",
                        (status, self.now().isoformat(), flag, platform_id, self_id),
                    ).rowcount
                )
            )
        )

    @staticmethod
    def purge(conn, ids, allowed_scope=None):
        """Withdraw source-dependent plans, retaining redacted dedup tombstones."""
        forgotten = set(ids)
        if not forgotten:
            return
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='qq_operations'"
        ).fetchone():
            return
        for row in conn.execute("SELECT id,status,evidence,scope FROM qq_operations").fetchall():
            if not forgotten.intersection(json.loads(row["evidence"])) or (
                allowed_scope is not None and row["scope"] == allowed_scope
            ):
                continue
            status = "cancelled" if row["status"] in {"pending", "running"} else row["status"]
            conn.execute(
                "UPDATE qq_operations SET status=?,payload='{}',evidence='[]',result=? WHERE id=?",
                (status, '{"status":"redacted","error":"source_withdrawn"}', row["id"]),
            )
