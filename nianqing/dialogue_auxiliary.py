"""Body-free, trusted input receipts for existing persona/social/goal renderers.

The caller brackets rendering with identical snapshots in read transactions.
Validation follows only frozen entities; new unrelated events/goals are not
retroactively added. Media and special-consent reply chains remain unverified.
"""

import hashlib
import json
import logging
from time import monotonic

from .goals import CLOSED, GoalService
from .memory_episode_links import _usable
from .memory_evidence import WRITER as CONFIRMATION_WRITER
from .memory_recall import RecallView
from .memory_support import REASSESSMENT_WRITER, live_event
from .persona import PersonaState
from .social import _event

MAX_ROWS = 128
MAX_REFS = 1024
MAX_SECONDS = 0.5
MAX_BYTES = 256_000


class UnavailableAuxiliary(RuntimeError):
    """Coverage is not known; never infer old provenance or grant permission."""


class InvalidAuxiliary(RuntimeError):
    """A known renderer input has lost its source, exact version, or permission."""


def _digest(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


class _Read:
    def __init__(self, conn, owner, scope, settings):
        if not conn.in_transaction or not owner or not scope or settings is None:
            raise UnavailableAuxiliary("auxiliary_snapshot_unavailable")
        self.conn, self.owner, self.scope, self.settings = conn, owner, scope, settings
        self.started = monotonic()
        self.view = RecallView(conn, owner, scope, settings)
        self.memories = {}
        self.references = 0

    def check(self):
        if self.references > MAX_REFS or monotonic() - self.started > MAX_SECONDS:
            raise UnavailableAuxiliary("auxiliary_budget_exhausted")

    def event(self, identifier, scope):
        self.check()
        row = self.conn.execute(
            "SELECT actor,scope,status FROM events WHERE id=?", (identifier,)
        ).fetchone()
        if (
            row is None
            or row["actor"] != self.owner
            or row["scope"] != scope
            or row["status"] != "generated"
            or not live_event(self.conn, identifier, self.owner, scope)
        ):
            raise InvalidAuxiliary("auxiliary_source_invalid")

    def memory(self, identifier):
        self.check()
        if identifier in self.memories:
            return self.memories[identifier]
        row, head = self.view.memory(identifier), self.view.head(identifier)
        binding = self.view.snapshot(identifier)
        if row is None or head is None or not binding or not self.view.visible(identifier):
            raise InvalidAuxiliary("auxiliary_memory_invalid")
        if head["source_kind"] == "ai_inference" or (
            head["writer"] in {CONFIRMATION_WRITER, REASSESSMENT_WRITER}
            and not _usable(self.view, row, head)
        ):
            raise InvalidAuxiliary("auxiliary_evidence_invalid")
        self.references += len(binding)
        self.check()
        record = {
            "memory_id": identifier,
            "revision_id": head["id"],
            "source_event": head["source_event"],
            "snapshot": [list(part) for part in binding],
        }
        self.memories[identifier] = record
        return record

    def ids(self, value):
        ids = json.loads(value)
        if (
            not isinstance(ids, list)
            or not ids
            or len(ids) > 16
            or any(not isinstance(item, str) or not item for item in ids)
            or len(set(ids)) != len(ids)
        ):
            raise UnavailableAuxiliary("auxiliary_evidence_unavailable")
        return ids

    def persona(self, *, static_only=False):
        row = self.conn.execute("SELECT value FROM persona WHERE id=1").fetchone()
        if row is None:
            raise UnavailableAuxiliary("auxiliary_persona_unavailable")
        state = PersonaState.model_validate_json(row["value"])
        if static_only:
            return {"state_hash": _digest(state.core.model_dump(mode="json")), "changes": []}
        changes = []
        # _project uses the latest history row for each field. Query those same
        # eight schema-defined fields, rather than loading unbounded history.
        for layer in ("evolving", "short_term"):
            model = getattr(state, layer)
            for field in type(model).model_fields:
                self.check()
                change = self.conn.execute(
                    "SELECT * FROM persona_history WHERE layer=? AND field=? ORDER BY rowid DESC LIMIT 1",
                    (layer, field),
                ).fetchone()
                if change is None:
                    continue
                ids = self.ids(change["evidence"])
                marks = ",".join("?" for _ in ids)
                sources = self.conn.execute(
                    f"SELECT id,owner,scope,epistemic FROM memories WHERE id IN ({marks})", ids
                ).fetchall()
                # Match the existing projection's visible fields exactly. An
                # invisible field is not an input, and grants no cross-scene ACL.
                if len(sources) != len(ids) or any(
                    source["owner"] != self.owner
                    or source["scope"] not in (self.scope, "@shared")
                    or source["epistemic"] not in {"reported", "observed"}
                    for source in sources
                ):
                    continue
                from .persona_sources import valid

                if not valid(self.conn, change, ids, self.owner, self.scope):
                    raise InvalidAuxiliary("auxiliary_persona_source_unverified")
                for identifier in ids:
                    self.memory(identifier)
                changes.append(
                    {
                        "id": change["id"],
                        "hash": _digest(dict(change)),
                        "refs": ids,
                        # Used by the generation-time before/after comparison.
                        # A later legitimate value change is not a correction
                        # of this older, independently supported experience.
                        "value_hash": _digest(getattr(model, field)),
                    }
                )
        return {"state_hash": _digest(state.core.model_dump(mode="json")), "changes": changes}

    def bound_persona(self, manifest):
        if (
            not isinstance(manifest, dict)
            or set(manifest) != {"state_hash", "changes"}
            or not isinstance(manifest["changes"], list)
            or len(manifest["changes"]) > 8
            or self.persona(static_only=True)["state_hash"] != manifest["state_hash"]
        ):
            return False
        seen = set()
        for entry in manifest["changes"]:
            self.check()
            if (
                not isinstance(entry, dict)
                or set(entry) != {"id", "hash", "refs", "value_hash"}
                or entry["id"] in seen
                or not isinstance(entry["value_hash"], str)
                or len(entry["value_hash"]) != 64
                or any(c not in "0123456789abcdef" for c in entry["value_hash"])
            ):
                return False
            seen.add(entry["id"])
            row = self.conn.execute(
                "SELECT * FROM persona_history WHERE id=?", (entry["id"],)
            ).fetchone()
            if (
                row is None
                or row["layer"] not in {"evolving", "short_term"}
                or _digest(dict(row)) != entry["hash"]
            ):
                return False
            ids = self.ids(row["evidence"])
            if ids != entry["refs"]:
                return False
            from .persona_sources import valid

            if not valid(self.conn, row, ids, self.owner, self.scope):
                return False
            for identifier in ids:
                self.memory(identifier)
        return True

    def social_row(self, row):
        if row is None or row["actor"] != self.owner or row["active"] != 1:
            raise InvalidAuxiliary("auxiliary_social_invalid")
        if row["scope"] != self.scope:
            memory = self.view.memory(row["memory_id"]) if row["memory_id"] else None
            if memory is None or memory["scope"] != "@shared":
                raise InvalidAuxiliary("auxiliary_social_permission_invalid")
        self.event(row["event_id"], row["scope"])
        _event(row)  # The original social projection's structured validation.
        from .writer_sources import social_valid

        if not social_valid(self.conn, row, self.scope):
            raise InvalidAuxiliary("auxiliary_social_write_source_unverified")
        if row["memory_id"]:
            self.memory(row["memory_id"])
            memory = self.view.memory(row["memory_id"])
            if memory["source_event"] != row["event_id"]:
                raise InvalidAuxiliary("auxiliary_social_source_mismatch")
        return {
            "id": row["id"],
            "event_id": row["event_id"],
            "scope": row["scope"],
            "hash": _digest(dict(row)),
            "memory_id": row["memory_id"],
        }

    def consent(self):
        row = self.conn.execute(
            "SELECT * FROM relationship_consents WHERE actor=? AND scope=? AND active=1",
            (self.owner, self.scope),
        ).fetchone()
        if row is not None:
            # Exact consent authority also depends on prior assistant messages.
            # Keep it partial until the history gate can prove those chains.
            raise UnavailableAuxiliary("auxiliary_consent_chain_unavailable")
        return None

    def goal(self, row):
        if (
            row is None
            or row["owner"] != self.owner
            or row["scope"] != self.scope
            or row["status"] in CLOSED
        ):
            raise InvalidAuxiliary("auxiliary_goal_invalid")
        self.event(row["source_event"], self.scope)
        if not GoalService._visible(self.conn, row):
            raise InvalidAuxiliary("auxiliary_goal_write_source_unverified")
        state = GoalService._state(row)
        for identifier in state.evidence_ids:
            self.memory(identifier)
        return {
            "id": row["id"],
            "source_event": row["source_event"],
            "hash": _digest(state.model_dump(mode="json")),
            "refs": list(state.evidence_ids),
        }


def _settings(settings):
    return _digest(
        {
            key: getattr(settings, key)
            for key in (
                "character_name",
                "character_background",
                "character_traits",
                "core_values",
                "core_principles",
                "affect_enabled",
            )
        }
    )


def _snapshot(conn, owner, scope, settings, *, static_only=False):
    """Return a bounded manifest inside the caller's current read transaction."""
    reader = _Read(conn, owner, scope, settings)
    persona = reader.persona(static_only=static_only)
    social, consent = [], None
    if settings.affect_enabled and not static_only:
        # Same selection and order as SocialService._events, with a hard bound.
        rows = conn.execute(
            """SELECT s.* FROM social_events s JOIN events e ON e.id=s.event_id
            LEFT JOIN memories m ON m.id=s.memory_id
            WHERE s.actor=? AND s.active=1 AND e.status='generated'
              AND e.actor=s.actor AND e.scope=s.scope
              AND (s.scope=? OR m.scope='@shared')
              AND (s.memory_id IS NULL OR (m.owner=s.actor AND m.epistemic IN ('reported','observed')))
            ORDER BY s.occurred_at,s.rowid LIMIT ?""",
            (owner, scope, MAX_ROWS + 1),
        ).fetchall()
        if len(rows) > MAX_ROWS:
            raise UnavailableAuxiliary("auxiliary_budget_exhausted")
        from .writer_sources import social_registered

        social = [reader.social_row(row) for row in rows if social_registered(conn, row["id"])]
        consent = reader.consent()
    rows = (
        []
        if static_only
        else conn.execute(
            "SELECT * FROM goals WHERE owner=? AND scope=? ORDER BY priority DESC,created_at,id LIMIT ?",
            (owner, scope, MAX_ROWS + 1),
        ).fetchall()
    )
    if len(rows) > MAX_ROWS:
        raise UnavailableAuxiliary("auxiliary_budget_exhausted")
    goals = []
    from .writer_sources import goal_registered

    for row in rows:
        # Unknown old state is omitted, not re-certified. A known but invalid
        # proof still reaches the strict reader and fails the current snapshot.
        if not goal_registered(conn, row["id"]):
            continue
        if row["status"] in CLOSED or not GoalService._evidence(
            conn, json.loads(row["evidence"]), owner, scope
        ):
            continue
        goals.append(reader.goal(row))
        if len(goals) == 6:
            break
    result = {
        "format": 1,
        "mode": "static_only" if static_only else "normal",
        "owner": owner,
        "scope": scope,
        "settings_hash": _settings(settings),
        "persona": persona,
        "social": social,
        "consent": consent,
        "goals": goals,
        "memories": [reader.memories[key] for key in sorted(reader.memories)],
    }
    reader.check()
    if len(json.dumps(result).encode()) > MAX_BYTES:
        raise UnavailableAuxiliary("auxiliary_budget_exhausted")
    return result


def snapshot(conn, owner, scope, settings, *, static_only=False):
    """Observe current inputs, distinguishing invalid sources from unknown coverage."""
    try:
        return _snapshot(conn, owner, scope, settings, static_only=static_only)
    except (UnavailableAuxiliary, InvalidAuxiliary):
        raise
    except Exception:
        raise UnavailableAuxiliary("auxiliary_snapshot_unavailable") from None


def validate(conn, owner, scope, settings, manifest):
    """Check only previously bound entities; never discover replacement sources."""
    try:
        if (
            not isinstance(manifest, dict)
            or set(manifest)
            != {
                "format",
                "mode",
                "owner",
                "scope",
                "settings_hash",
                "persona",
                "social",
                "consent",
                "goals",
                "memories",
            }
            or type(manifest["format"]) is not int
            or manifest["format"] != 1
            or manifest["mode"] not in {"normal", "static_only"}
            or (manifest["owner"], manifest["scope"]) != (owner, scope)
            or manifest["settings_hash"] != _settings(settings)
            or len(json.dumps(manifest).encode()) > MAX_BYTES
        ):
            return False
        reader = _Read(conn, owner, scope, settings)
        static_only = manifest["mode"] == "static_only"
        if not reader.bound_persona(manifest["persona"]):
            return False
        for section, maximum in (("social", MAX_ROWS), ("goals", 6), ("memories", MAX_REFS)):
            if not isinstance(manifest[section], list) or len(manifest[section]) > maximum:
                return False
        if static_only:
            return not manifest["persona"]["changes"] and not any(
                manifest[key] for key in ("social", "goals", "memories", "consent")
            )
        if not settings.affect_enabled and (manifest["social"] or manifest["consent"]):
            return False
        for entry in manifest["social"]:
            row = conn.execute("SELECT * FROM social_events WHERE id=?", (entry["id"],)).fetchone()
            if reader.social_row(row) != entry:
                return False
        if settings.affect_enabled and reader.consent() != manifest["consent"]:
            return False
        for entry in manifest["goals"]:
            row = conn.execute("SELECT * FROM goals WHERE id=?", (entry["id"],)).fetchone()
            if reader.goal(row) != entry:
                return False
        for entry in manifest["memories"]:
            if reader.memory(entry["memory_id"]) != entry:
                return False
        # Require every derived evidence ref above to be present in the capsule.
        if [reader.memories[key] for key in sorted(reader.memories)] != manifest["memories"]:
            return False
        reader.check()
        return True
    except (UnavailableAuxiliary, InvalidAuxiliary) as exc:
        # The exception class is a fixed diagnostic category. Exception values
        # and renderer inputs may be private and are never logged here.
        logging.getLogger(__name__).debug("auxiliary_validation_rejected:%s", type(exc).__name__)
        return False
    except Exception:
        logging.getLogger(__name__).debug("auxiliary_validation_rejected:unavailable")
        return False
