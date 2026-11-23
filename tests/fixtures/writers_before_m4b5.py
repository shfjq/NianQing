"""Frozen 6cfb159 writer methods, ONLY for constructing pre-upgrade fixtures.

No exact historical evidence is manufactured. Never imported by production.
Methods are copied from Git, with only relative import paths made absolute.
"""

import hashlib
import json
import sqlite3
from uuid import uuid4

from nianqing.goals import GoalService as CurrentGoalService
from nianqing.memory import SHARED, before_update, capture, tokenize
from nianqing.memory import MemoryStore as CurrentMemoryStore
from nianqing.social import SocialEvent, _assessment, _event
from nianqing.social import SocialService as CurrentSocialService
from nianqing.storage import utc_now


class LegacyMemoryStore(CurrentMemoryStore):
    def _summarize(self, owner, scope, ids, guard=None):
        from nianqing.memory_evidence import accessible

        ids = list(dict.fromkeys(ids))
        if not 2 <= len(ids) <= 8:
            raise ValueError("Choose 2 to 8 distinct memory IDs")
        conn = self.store._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            if guard is not None and (not guard(conn)):
                raise ValueError("Activity write permission was withdrawn")
            sources = [self._visible(conn, owner, scope, i) for i in ids]
            if any(
                row is None
                or row["epistemic"] not in {"reported", "observed"}
                or (not accessible(conn, owner, scope, row["id"]))
                for row in sources
            ):
                raise ValueError("Summary sources must be visible factual reports")
            target = SHARED if all(row["scope"] == SHARED for row in sources) else scope
            key = "summary:" + hashlib.sha256(json.dumps(sorted(ids)).encode()).hexdigest()
            existing = conn.execute(
                "SELECT id FROM memories WHERE owner=? AND scope=? AND key=?", (owner, target, key)
            ).fetchone()
            if existing:
                conn.rollback()
                return existing[0]
            source_revisions = [before_update(conn, row["id"]) for row in sources]
            text = "；".join(row["content"] for row in sources)[:1500]
            memory_id, now = (uuid4().hex, utc_now())
            first = sources[0]
            conn.execute(
                "INSERT INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    memory_id,
                    owner,
                    target,
                    scope,
                    "summary",
                    key,
                    text,
                    "derived_from:" + ",".join(ids),
                    first["source_event"],
                    min(row["confidence"] for row in sources),
                    "reported",
                    first["occurred_at"],
                    now,
                    tokenize(text),
                ),
            )
            conn.executemany("INSERT INTO memory_links VALUES(?,?)", [(i, memory_id) for i in ids])
            revision = capture(
                conn, memory_id, writer="memory.summarize", source_kind="unconfirmed"
            )
            if revision is not None:
                from nianqing.memory_evidence import _link

                for source_revision in source_revisions:
                    if source_revision is None:
                        raise ValueError("A summary source has no current version")
                    _link(conn, revision, "derived_from", source_revision, evidence=source_revision)
            conn.execute(
                "INSERT INTO audit(at,category,event_id,outcome) VALUES(?,?,?,?)",
                (now, "memory", memory_id, "summary_created"),
            )
            conn.commit()
            return memory_id
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()


class LegacyGoalService(CurrentGoalService):
    @staticmethod
    def _evidence(conn: sqlite3.Connection, ids: list[str], owner: str, scope: str) -> bool:
        if not ids:
            return True
        placeholders = ",".join("?" for _ in ids)
        rows = conn.execute(
            f"SELECT m.id,m.owner,m.scope,m.epistemic,e.status FROM memories m JOIN events e ON e.id=m.source_event WHERE m.id IN ({placeholders})",
            ids,
        ).fetchall()
        return len(rows) == len(ids) and all(
            row["owner"] == owner
            and row["scope"] in (scope, "@shared")
            and (row["epistemic"] in ("reported", "observed"))
            and (row["status"] == "generated")
            for row in rows
        )

    @staticmethod
    def _history(
        conn: sqlite3.Connection, goal_id: str, event_id: str, at: str, change: dict
    ) -> None:
        conn.execute(
            "INSERT INTO goal_history(id,goal_id,event_id,at,change) VALUES(?,?,?,?,?)",
            (uuid4().hex, goal_id, event_id, at, json.dumps(change, ensure_ascii=False)),
        )

    def _visible(self, conn: sqlite3.Connection, row: sqlite3.Row) -> bool:
        return self._evidence(conn, json.loads(row["evidence"]), row["owner"], row["scope"])


class LegacySocialService(CurrentSocialService):
    def apply(
        self,
        conn: sqlite3.Connection,
        event_id: str,
        actor: str,
        scope: str,
        appraisal,
        memory_id: str | None = None,
    ) -> bool:
        """Append inside the caller's successful memory/reply transaction, once."""
        assessment = _assessment(appraisal)
        source = self._source(conn, event_id, actor, scope)
        if assessment.kind != "neutral" and memory_id is None:
            raise ValueError("A non-neutral event requires its canonical source memory")
        if memory_id is not None:
            memory = conn.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
            if (
                memory is None
                or memory["owner"] != actor
                or memory["scope"] not in (scope, "@shared")
                or (memory["origin_scope"] != scope)
                or (memory["source_event"] != event_id)
                or (memory["epistemic"] not in ("observed", "reported"))
                or (memory["evidence"] != assessment.evidence)
                or (assessment.kind == "activity_success" and memory["epistemic"] != "observed")
            ):
                raise ValueError("Social evidence must match its canonical real source")
        result = conn.execute(
            "INSERT OR IGNORE INTO social_events (id,event_id,actor,scope,kind,emotion,intensity,importance,confidence,occurred_at,memory_id) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                uuid4().hex,
                event_id,
                actor,
                scope,
                assessment.kind,
                assessment.emotion,
                assessment.intensity,
                assessment.importance,
                assessment.confidence,
                source["created_at"],
                memory_id,
            ),
        )
        return result.rowcount == 1

    @staticmethod
    def _events(conn, actor: str | None = None, scope: str | None = None) -> list[SocialEvent]:
        clauses = [
            "s.active=1",
            "e.status='generated'",
            "e.actor=s.actor",
            "e.scope=s.scope",
            "(s.memory_id IS NULL OR (m.owner=s.actor AND m.epistemic IN ('reported','observed')))",
        ]
        parameters = []
        if actor is not None:
            clauses.append("s.actor=?")
            parameters.append(actor)
        if scope is not None:
            clauses.append("(s.scope=? OR m.scope='@shared')")
            parameters.append(scope)
        rows = conn.execute(
            "SELECT s.* FROM social_events s JOIN events e ON e.id=s.event_id LEFT JOIN memories m ON m.id=s.memory_id WHERE "
            + " AND ".join(clauses)
            + " ORDER BY s.occurred_at,s.rowid",
            parameters,
        ).fetchall()
        return [_event(row) for row in rows]
