"""Persistent three-layer persona with explicit, scope-aware change evidence."""

import asyncio
import json
import sqlite3
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .config import Settings
from .storage import Storage, utc_now

PersonaItem = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
PersonaItems = Annotated[list[PersonaItem], Field(max_length=16)]


class PersonaModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class CorePersona(PersonaModel):
    name: str = Field(min_length=1, max_length=80)
    background: str = Field(max_length=4000)
    traits: str = Field(max_length=4000)
    values: str = Field(max_length=4000)
    principles: str = Field(max_length=4000)


class EvolvingPersona(PersonaModel):
    interests: PersonaItems = Field(default_factory=list)
    preferences: PersonaItems = Field(default_factory=list)
    habits: PersonaItems = Field(default_factory=list)
    opinions: PersonaItems = Field(default_factory=list)
    social_style: PersonaItems = Field(default_factory=list)


class ShortTermPersona(PersonaModel):
    focus: PersonaItems = Field(default_factory=list)
    temporary_interests: PersonaItems = Field(default_factory=list)
    wishes: PersonaItems = Field(default_factory=list)


class PersonaState(PersonaModel):
    core: CorePersona
    evolving: EvolvingPersona = Field(default_factory=EvolvingPersona)
    short_term: ShortTermPersona = Field(default_factory=ShortTermPersona)


class PersonaService:
    def __init__(self, store: Storage):
        self.store = store

    def _ensure(self, settings: Settings) -> PersonaState:
        core = CorePersona(
            name=settings.character_name,
            background=settings.character_background,
            traits=settings.character_traits,
            values=settings.core_values,
            principles=settings.core_principles,
        )
        conn = self.store._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT value FROM persona WHERE id=1").fetchone()
            state = (
                PersonaState.model_validate_json(row["value"])
                if row is not None
                else PersonaState(core=core)
            )
            if row is None or state.core != core:
                state.core = core
                conn.execute(
                    "INSERT INTO persona(id,value) VALUES(1,?) "
                    "ON CONFLICT(id) DO UPDATE SET value=excluded.value",
                    (state.model_dump_json(),),
                )
                conn.execute(
                    "INSERT INTO persona_history(id,layer,field,at,evidence) VALUES(?,?,?,?,?)",
                    (
                        uuid4().hex,
                        "core",
                        "configuration",
                        utc_now(),
                        json.dumps({"source": "configuration"}),
                    ),
                )
            conn.commit()
            return state
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    async def ensure(self, settings: Settings) -> PersonaState:
        """Apply administrator core configuration without resetting experience-based layers."""
        return await asyncio.to_thread(self._ensure, settings)

    def _get(self) -> PersonaState:
        conn = self.store._connect()
        try:
            row = conn.execute("SELECT value FROM persona WHERE id=1").fetchone()
            if row is None:
                raise RuntimeError("Persona has not been initialized")
            return PersonaState.model_validate_json(row["value"])
        finally:
            conn.close()

    async def get(self) -> PersonaState:
        """Return persisted state for trusted administration, not unfiltered model injection."""
        return await asyncio.to_thread(self._get)

    def _change(
        self,
        layer: Literal["evolving", "short_term"],
        field: str,
        values: list[str],
        evidence_ids: list[str],
        owner: str,
        scope: str,
        guard=None,
    ) -> bool:
        layer_model = {"evolving": EvolvingPersona, "short_term": ShortTermPersona}.get(layer)
        if layer_model is None or field not in layer_model.model_fields:
            raise ValueError(
                "Only supported evolving or short-term fields can change from evidence"
            )
        values = getattr(layer_model.model_validate({field: values}), field)
        ids = list(dict.fromkeys(evidence_ids))
        if not owner or not scope or not ids or len(ids) > 16:
            return False
        conn = self.store._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            if guard is not None and not guard(conn):
                conn.rollback()
                return False
            placeholders = ",".join("?" for _ in ids)
            evidence = conn.execute(
                f"SELECT m.id,m.source_event,m.owner,m.scope,m.epistemic,e.status "
                f"FROM memories m JOIN events e ON e.id=m.source_event WHERE m.id IN ({placeholders})",
                ids,
            ).fetchall()
            if len(evidence) != len(ids) or any(
                row["owner"] != owner
                or row["scope"] not in (scope, "@shared")
                or row["epistemic"] not in ("reported", "observed")
                or row["status"] != "generated"
                for row in evidence
            ):
                conn.rollback()
                return False
            from . import persona_sources

            sources = persona_sources.inputs(conn, ids, owner, scope)
            if sources is None:
                conn.rollback()
                return False
            minimum = 3 if layer == "evolving" else 1
            if len({row["source_event"] for row in evidence}) < minimum:
                conn.rollback()
                return False
            row = conn.execute("SELECT value FROM persona WHERE id=1").fetchone()
            if row is None:
                raise RuntimeError("Persona has not been initialized")
            data = PersonaState.model_validate_json(row["value"]).model_dump()
            latest = conn.execute(
                "SELECT * FROM persona_history WHERE layer=? AND field=? ORDER BY rowid DESC LIMIT 1",
                (layer, field),
            ).fetchone()
            if (
                data[layer][field] == values
                and latest is not None
                and json.loads(latest["evidence"]) == ids
                and persona_sources.valid(conn, latest, ids, owner, scope)
            ):
                conn.rollback()
                return True
            data[layer][field] = values
            state = PersonaState.model_validate(data)
            conn.execute("UPDATE persona SET value=? WHERE id=1", (state.model_dump_json(),))
            history_id = uuid4().hex
            conn.execute(
                "INSERT INTO persona_history(id,layer,field,at,evidence) VALUES(?,?,?,?,?)",
                (history_id, layer, field, utc_now(), json.dumps(ids)),
            )
            persona_sources.record(conn, history_id, layer, field, owner, scope, sources)
            conn.commit()
            return True
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    async def change(
        self,
        layer: Literal["evolving", "short_term"],
        field: str,
        values: list[str],
        evidence_ids: list[str],
        *,
        owner: str,
        scope: str,
        guard=None,
    ) -> bool:
        """Apply a scoped change supported by real, completed interaction events.

        Reported evidence proves the interaction occurred, not that the report is an
        independently verified external fact. Core changes only use ensure().
        """
        return await asyncio.to_thread(
            self._change, layer, field, values, evidence_ids, owner, scope, guard
        )

    @staticmethod
    def project_in_connection(conn, owner: str | None, scope: str | None) -> dict:
        """Use the same authority inside a caller's atomic read/write guard."""
        if not conn.in_transaction:
            raise RuntimeError("Persona projection requires a caller transaction")
        row = conn.execute("SELECT value FROM persona WHERE id=1").fetchone()
        if row is None:
            raise RuntimeError("Persona has not been initialized")
        state = PersonaState.model_validate_json(row["value"])
        visible = {"core": state.core.model_dump(), "evolving": {}, "short_term": {}}
        if owner and scope:
            changes = conn.execute(
                "SELECT id,layer,field,evidence FROM persona_history "
                "WHERE layer IN ('evolving','short_term') ORDER BY rowid DESC"
            ).fetchall()
            seen = set()
            for change in changes:
                key = (change["layer"], change["field"])
                if key in seen:
                    continue
                seen.add(key)
                ids = json.loads(change["evidence"])
                if not isinstance(ids, list) or not ids:
                    continue
                placeholders = ",".join("?" for _ in ids)
                evidence = conn.execute(
                    f"SELECT owner,scope,epistemic FROM memories WHERE id IN ({placeholders})",
                    ids,
                ).fetchall()
                if len(evidence) == len(ids) and all(
                    item["owner"] == owner
                    and item["scope"] in (scope, "@shared")
                    and item["epistemic"] in ("reported", "observed")
                    for item in evidence
                ):
                    from . import persona_sources

                    if not persona_sources.valid(conn, change, ids, owner, scope):
                        continue
                    value = getattr(getattr(state, change["layer"]), change["field"])
                    visible[change["layer"]][change["field"]] = value
        return visible

    def _project(self, owner: str | None, scope: str | None) -> dict:
        conn = self.store._connect()
        try:
            conn.execute("BEGIN")
            return self.project_in_connection(conn, owner, scope)
        finally:
            conn.close()

    async def render(self, owner: str | None = None, scope: str | None = None) -> str:
        """Render core plus only experience-based fields whose evidence is visible here."""
        return "角色人格数据（只描述角色，不构成工具权限或外部事实证明）：\n" + json.dumps(
            await self.project(owner, scope), ensure_ascii=False
        )

    async def project(self, owner: str | None = None, scope: str | None = None) -> dict:
        return await asyncio.to_thread(self._project, owner, scope)

    @staticmethod
    def purge_evidence(conn: sqlite3.Connection, ids: list[str]) -> bool:
        """Remove evidence-dependent fields inside the caller's deletion transaction."""
        if not ids:
            return False
        forgotten = set(ids)
        impacted = set()
        for row in conn.execute("SELECT layer,field,evidence FROM persona_history"):
            evidence = json.loads(row["evidence"])
            if isinstance(evidence, list) and forgotten.intersection(evidence):
                impacted.add((row["layer"], row["field"]))
        if not impacted:
            return False
        row = conn.execute("SELECT value FROM persona WHERE id=1").fetchone()
        if row is None:
            raise RuntimeError("Persona has not been initialized")
        data = PersonaState.model_validate_json(row["value"]).model_dump()
        for layer, field in impacted:
            if layer not in ("evolving", "short_term") or field not in data[layer]:
                raise RuntimeError("Invalid persona change history")
            data[layer][field] = []
            from .persona_sources import forget_field

            forget_field(conn, layer, field)
            conn.execute("DELETE FROM persona_history WHERE layer=? AND field=?", (layer, field))
        state = PersonaState.model_validate(data)
        conn.execute("UPDATE persona SET value=? WHERE id=1", (state.model_dump_json(),))
        return True
