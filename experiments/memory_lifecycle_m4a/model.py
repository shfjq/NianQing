"""M4-A synthetic state-machine model. Never import this from the plugin.

IDs, subjects, source bindings, event links and flags are fixture assertions,
not authentication, semantic inference, real-time observations or production
privacy proofs. No nianqing imports, network, file discovery or scheduling.
"""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import asdict, dataclass, replace
from threading import RLock

CLASSES = (
    "working",
    "episodic",
    "semantic",
    "relational",
    "self_persona",
    "procedural",
    "core_event",
)
# Illustrative days only: deliberately not product defaults or calibrated truth.
THRESHOLDS = {
    "working": (1, 7, 14),
    "episodic": (7, 30, 180),
    "semantic": (365, 730, 1825),
    "relational": (90, 365, 1095),
    "self_persona": (90, 365, 1095),
    "procedural": (365, 730, 1825),
    "core_event": (365, 730, 1825),
}
PROTECTED = frozenset(
    {
        "important_person",
        "commitment_open",
        "identity_core",
        "safety_policy",
        "unresolved_conflict",
        "verified_important",
        "current_fact",
    }
)
MAX_NODES, MAX_DEPTH = 128, 8


class Blocked(ValueError):
    pass


@dataclass(frozen=True, order=True)
class Ref:
    memory_id: str
    revision_id: str


@dataclass(frozen=True)
class Item:
    ref: Ref
    owner: str = "person:a"
    scope: str = "private:a"
    subject: str = "person:a"
    category: str = "episodic"
    proposition: str = "communication_pattern"
    value: str = "sample_positive"
    source_event: str = "fixture_event"
    origin: str = "fixture_original"
    source_kind: str = "system_observation"
    epistemic: str = "observed"
    confidence: float = 0.8
    occurred_day: int | None = 0
    recorded_day: int = 0
    status: str = "current"
    episode_id: str | None = None
    flags: tuple[str, ...] = ()
    dependencies: tuple[Ref, ...] = ()
    related: tuple[Ref, ...] = ()
    phase: str = "raw"


@dataclass(frozen=True)
class Decision:
    attention: str
    reasons: tuple[str, ...]
    age_days: int | None


@dataclass(frozen=True)
class Plan:
    operation_id: str
    effect: str
    generation: int
    owner: str
    scope: str
    roots: tuple[Ref, ...]
    dependencies: tuple[Ref, ...]
    phase: str
    asof_day: int
    subject: str
    proposition: str
    value: str


def commitment(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


class World:
    def __init__(self):
        self.items: dict[Ref, Item] = {}
        self.heads: dict[str, Ref] = {}
        self.operations: dict[str, dict] = {}
        self.plans: dict[str, Plan] = {}
        self.reactivated: dict[Ref, Ref] = {}
        self.revocations: set[Ref] = set()
        self.generation = 0
        self.lock = RLock()
        self.quarantined = False
        self.external_operations = 0
        self.state_effects = {"personality": 0, "emotion": 0, "relationship": 0, "goal": 0}

    def _writable(self):
        if self.quarantined:
            raise Blocked("quarantine_has_no_runtime_activation")

    def observe(self, item):
        """Insert a fixture, not a model-generated event or extracted assertion."""
        with self.lock:
            self._writable()
            if item.category not in CLASSES or item.status != "current" or item.dependencies:
                raise Blocked("invalid_fixture_input")
            if item.ref in self.revocations:
                raise Blocked("privacy_floor")
            if item.ref in self.items:
                if self.items[item.ref] != item:
                    raise Blocked("same_version_different_effect")
                return False
            if item.ref.memory_id in self.heads:
                raise Blocked("explicit_revision_required")
            self.items[item.ref] = item
            self.heads[item.ref.memory_id] = item.ref
            self.generation += 1
            return True

    def revise(self, item, *, reason):
        with self.lock:
            self._writable()
            if reason not in {"state_change", "correction"}:
                raise Blocked("unknown_revision_reason")
            old = self.heads.get(item.ref.memory_id)
            if old is None or item.ref in self.items or item.ref in self.revocations:
                raise Blocked("invalid_revision")
            previous = self.items[old]
            if (previous.owner, previous.scope, previous.subject) != (
                item.owner,
                item.scope,
                item.subject,
            ):
                raise Blocked("identity_change")
            self.items[old] = replace(
                previous, status="superseded" if reason == "state_change" else "corrected"
            )
            self.items[item.ref] = item
            self.heads[item.ref.memory_id] = item.ref
            self.generation += 1

    def closure(self, refs, owner, scope, *, historical=False):
        """Bounded exact-version validation. Archive state is never source ACL."""
        seen, active, roots = set(), set(), set()

        def visit(ref, depth):
            if ref in active:
                raise Blocked("dependency_cycle")
            if ref in seen:
                return
            if depth > MAX_DEPTH or len(seen) >= MAX_NODES:
                raise Blocked("dependency_budget")
            item = self.items.get(ref)
            if (
                item is None
                or ref in self.revocations
                or (item.owner, item.scope) != (owner, scope)
                or item.status not in ({"current", "superseded"} if historical else {"current"})
                or (not historical and self.heads.get(ref.memory_id) != ref)
            ):
                raise Blocked("source_unavailable")
            active.add(ref)
            seen.add(ref)
            if item.dependencies:
                for parent in item.dependencies:
                    visit(parent, depth + 1)
            else:
                roots.add(ref)
            active.remove(ref)

        for ref in refs:
            visit(ref, 0)
        return tuple(sorted(seen)), tuple(sorted(roots))

    def attention(self, ref, *, asof_day, multiplier=1):
        item = self.items[ref]
        try:
            self.closure([ref], item.owner, item.scope)
        except Blocked:
            return Decision("invalid", ("source_or_version_unavailable",), None)
        flags = set(item.flags)
        if item.category == "core_event" or flags & PROTECTED:
            return Decision("protected", tuple(sorted(flags & PROTECTED)) or ("core_event",), None)
        if item.category == "procedural":
            # Unconfirmed procedure never becomes executable policy by ageing.
            return Decision("protected", ("procedure_requires_explicit_basis",), None)
        if item.category == "self_persona" and "temporary_state" not in flags:
            return Decision("protected", ("persona_authority_unchanged",), None)
        if item.occurred_day is None:
            return Decision("warm", ("unknown_event_time_no_guessed_age",), None)
        clock = item.occurred_day
        trigger = self.reactivated.get(ref)
        if trigger:
            try:
                self.closure([trigger], item.owner, item.scope)
            except Blocked:
                return Decision("warm", ("reactivation_evidence_invalid",), None)
            clock = max(clock, self.items[trigger].recorded_day)
        if asof_day < clock:
            return Decision("warm", ("clock_uncertain_no_negative_age",), None)
        age = asof_day - clock
        a, b, c = (d * multiplier for d in THRESHOLDS[item.category])
        state = "active" if age < a else "warm" if age < b else "dormant" if age < c else "archived"
        return Decision(state, ("illustrative_class_age_band",), age)

    def query(self, refs, owner, scope, *, asof_day, explicit=False, history=False):
        if self.quarantined:
            return []
        found = []
        for ref in refs:
            try:
                self.closure([ref], owner, scope, historical=history)
            except Blocked:
                continue
            if (
                history
                or explicit
                or self.attention(ref, asof_day=asof_day).attention
                in {"active", "warm", "protected"}
            ):
                found.append(ref)
        return found

    def reactivate(self, ref, trigger):
        with self.lock:
            self._writable()
            item, event = self.items[ref], self.items[trigger]
            self.closure([ref, trigger], item.owner, item.scope)
            if ref not in event.related or event.subject != item.subject or trigger == ref:
                raise Blocked("no_trusted_explicit_link")
            if event.source_kind not in {"user_direct", "system_observation"}:
                raise Blocked("not_real_fixture_observation")
            if self.reactivated.get(ref) != trigger:
                self.reactivated[ref] = trigger
                self.generation += 1

    def prepare(self, operation_id, refs, owner, scope, *, asof_day):
        with self.lock:
            self._writable()
            refs = tuple(refs)
            if any(self.items.get(r) and self.items[r].dependencies for r in refs):
                raise Blocked("summary_is_not_a_new_interaction")
            deps, roots = self.closure(refs, owner, scope)
            inputs = [self.items[r] for r in roots]
            if not inputs or len({(i.subject, i.proposition) for i in inputs}) != 1:
                raise Blocked("no_exact_subject_proposition")
            if any(i.category in {"working", "procedural", "self_persona"} for i in inputs):
                raise Blocked("not_automatic_cognition_input")
            if any(
                i.source_kind not in {"system_observation", "user_direct"}
                or i.epistemic not in {"observed", "reported"}
                for i in inputs
            ):
                phase = "pending"
            elif len({i.value for i in inputs}) > 1:
                phase = "pending_conflict"
            else:
                origins = {i.origin for i in inputs}
                days = [i.occurred_day for i in inputs]
                # Three independently rooted interactions over >=7 known days
                # only make a supported *interpretation*, never a true fact.
                sufficient = len(origins) >= 3 and all(d is not None for d in days)
                spread = max(days) - min(days) if sufficient else 0
                phase = (
                    "supported_interpretation" if sufficient and spread >= 7 else "stage_summary"
                )
            example = inputs[0]
            value = example.value if len({i.value for i in inputs}) == 1 else "unresolved"
            body = [
                owner,
                scope,
                sorted((r.memory_id, r.revision_id) for r in deps),
                phase,
                asof_day,
                "illustrative-policy-v1",
            ]
            effect = commitment(body)
            prior = self.operations.get(operation_id)
            if prior and (prior["state"] == "erased" or prior["effect"] != effect):
                raise Blocked("operation_reuse_conflict")
            plan = Plan(
                operation_id,
                effect,
                self.generation,
                owner,
                scope,
                roots,
                deps,
                phase,
                asof_day,
                example.subject,
                example.proposition,
                value,
            )
            if prior and prior["state"] == "committed":
                return replace(plan, generation=-1)
            self.plans[operation_id] = plan
            self.operations[operation_id] = {"effect": effect, "state": "prepared"}
            return plan

    def apply(self, plan, *, fail_at=None):
        with self.lock:
            self._writable()
            op = self.operations.get(plan.operation_id)
            if not op or op["effect"] != plan.effect or op["state"] == "erased":
                raise Blocked("unknown_operation")
            if op["state"] == "committed":
                return op["result"]
            if self.plans.get(plan.operation_id) != plan or plan.generation != self.generation:
                raise Blocked("stale_preparation")
            deps, roots = self.closure(plan.dependencies, plan.owner, plan.scope)
            if deps != plan.dependencies or roots != plan.roots:
                raise Blocked("dependency_change")
            # Copy-on-write is only a transaction abstraction, not durability.
            items, heads, operations = copy.deepcopy((self.items, self.heads, self.operations))
            mid = (
                "cognition:"
                + commitment([plan.owner, plan.scope, plan.subject, plan.proposition])[:20]
            )
            semantic_effect = commitment(
                [
                    sorted((r.memory_id, r.revision_id) for r in plan.dependencies),
                    plan.phase,
                    plan.value,
                    "illustrative-policy-v1",
                ]
            )
            ref = Ref(mid, "version:" + semantic_effect[:20])
            old = heads.get(mid)
            if ref != old:
                if ref in items:
                    raise Blocked("cannot_reactivate_an_old_interpretation_version")
                if old:
                    items[old] = replace(items[old], status="superseded")
                items[ref] = Item(
                    ref,
                    plan.owner,
                    plan.scope,
                    plan.subject,
                    "semantic",
                    plan.proposition,
                    plan.value,
                    "synthetic_job:" + plan.operation_id,
                    "derived:" + plan.effect,
                    "ai_inference",
                    "inferred",
                    min(self.items[r].confidence for r in roots),
                    None,
                    plan.asof_day,
                    dependencies=plan.dependencies,
                    phase=plan.phase,
                )
            heads[mid] = ref
            if fail_at == "after_staging":
                raise Blocked("injected_transaction_failure")
            operations[plan.operation_id] = {
                "effect": plan.effect,
                "state": "committed",
                "result": ref,
            }
            self.items, self.heads, self.operations = items, heads, operations
            self.plans.pop(plan.operation_id, None)
            self.generation += 1
            return ref

    def cancel(self, operation_id):
        with self.lock:
            if self.operations.get(operation_id, {}).get("state") == "prepared":
                self.operations[operation_id]["state"] = "cancelled"
                self.plans.pop(operation_id, None)

    def withdraw_evidence(self, ref, owner, scope):
        """Ordinary evidence invalidation, NOT the app's private revoke_source API."""
        with self.lock:
            item = self.items.get(ref)
            if item is None or (item.owner, item.scope) != (owner, scope):
                raise Blocked("evidence_authority_mismatch")
            if item.status != "revoked":
                self.items[ref] = replace(item, status="revoked")
                self.generation += 1

    def privacy_delete(self, ref, owner, scope):
        with self.lock:
            if ref not in self.items:
                if ref in self.revocations:
                    return 0
                raise Blocked("unknown_privacy_target")
            item = self.items[ref]
            if (item.owner, item.scope) != (owner, scope):
                raise Blocked("privacy_authority_mismatch")
            affected = {
                r
                for r, i in self.items.items()
                if i.owner == owner
                and i.scope == scope
                and (r.memory_id == ref.memory_id or i.origin == item.origin)
            }
            while True:
                if len(affected) > MAX_NODES:
                    raise Blocked("privacy_closure_budget")
                families = {r.memory_id for r in affected}
                expanded = affected | {
                    r
                    for r, i in self.items.items()
                    if set(i.dependencies) & affected or r.memory_id in families
                }
                if expanded == affected:
                    break
                affected = expanded
            if any((self.items[r].owner, self.items[r].scope) != (owner, scope) for r in affected):
                raise Blocked("unseparable_cross_scope_dependency")
            for r in affected:
                self.items.pop(r)
                self.reactivated.pop(r, None)
                if self.heads.get(r.memory_id) == r:
                    self.heads.pop(r.memory_id)
            self.reactivated = {
                r: trigger for r, trigger in self.reactivated.items() if trigger not in affected
            }
            for r, remaining in list(self.items.items()):
                if set(remaining.related) & affected:
                    self.items[r] = replace(
                        remaining,
                        related=tuple(
                            parent for parent in remaining.related if parent not in affected
                        ),
                    )
            for operation_id, operation in list(self.operations.items()):
                plan = self.plans.get(operation_id)
                if (
                    operation.get("result") in affected
                    or plan
                    and set(plan.dependencies) & affected
                ):
                    self.operations[operation_id] = {"effect": "erased", "state": "erased"}
                    self.plans.pop(operation_id, None)
            self.revocations |= affected
            self.generation += 1
            return len(affected)

    def snapshot(self):
        """Explicit synthetic serialization; never discovers a user's files."""
        with self.lock:
            return {
                "format": "m4a-synthetic-only-v1",
                "generation": self.generation,
                "items": [asdict(self.items[r]) for r in sorted(self.items)],
                "operations": {
                    k: {**v, **({"result": asdict(v["result"])} if "result" in v else {})}
                    for k, v in sorted(self.operations.items())
                },
                "reactivated": [
                    [asdict(k), asdict(v)] for k, v in sorted(self.reactivated.items())
                ],
                "revocations": [asdict(r) for r in sorted(self.revocations)],
                "state_effects": dict(self.state_effects),
            }

    @classmethod
    def restore_quarantined(cls, snapshot, *, latest_revocations):
        # The argument is a trusted fixture assumption. It cannot establish
        # freshness when SSD/database/journal all rolled back together.
        if latest_revocations is None or snapshot.get("format") != "m4a-synthetic-only-v1":
            raise Blocked("trusted_latest_deletion_state_required")
        world = cls()
        for value in snapshot["items"]:
            item = Item(
                **{
                    **value,
                    "ref": Ref(**value["ref"]),
                    "dependencies": tuple(Ref(**r) for r in value["dependencies"]),
                    "related": tuple(Ref(**r) for r in value["related"]),
                    "flags": tuple(value["flags"]),
                }
            )
            world.items[item.ref] = item
            if item.status == "current":
                world.heads[item.ref.memory_id] = item.ref
        world.operations = {
            k: {**v, **({"result": Ref(**v["result"])} if "result" in v else {})}
            for k, v in snapshot["operations"].items()
        }
        world.revocations = {Ref(**r) for r in snapshot["revocations"]}
        world.reactivated = {Ref(**k): Ref(**v) for k, v in snapshot["reactivated"]}
        world.generation = snapshot["generation"]
        for operation in world.operations.values():
            if operation["state"] == "prepared":
                operation["state"] = "blocked_on_restart"
        for ref in latest_revocations:
            if ref in world.items:
                item = world.items[ref]
                world.privacy_delete(ref, item.owner, item.scope)
        world.revocations |= set(latest_revocations)
        world.quarantined = True
        return world
