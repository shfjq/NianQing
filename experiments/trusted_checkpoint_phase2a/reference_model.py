"""Synthetic in-memory reference model, NEVER a production authority or wire SDK.

No network, SQLite, business imports, credentials, signatures or persistent store.
Locks and immutable snapshots model atomic steps, not cloud service durability.
Local proof and prefix trust are injected test assumptions, not actual validators.
"""

from __future__ import annotations

import copy
import hashlib
import json
import secrets
import threading
from dataclasses import asdict, dataclass, replace


def identifier():
    return secrets.token_hex(16)


def commitment():
    return secrets.token_hex(32)


def digest(value):
    """Model-only hash; NOT Phase 1 JCS/envelope/signature conformance."""
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


class Refused(RuntimeError):
    pass


class Interrupted(RuntimeError):
    pass


@dataclass(frozen=True)
class Journal:
    ledger: str
    sequence: int
    head: str


class PrefixOracle:
    """A fixture supplies authenticated edges; numeric order alone is NOT proof."""

    def __init__(self, genesis):
        self.parents = {genesis: None}

    def extend(self, parent):
        if parent not in self.parents:
            raise Refused("unknown_prefix")
        child = Journal(parent.ledger, parent.sequence + 1, commitment())
        self.parents[child] = parent
        return child

    def includes(self, head, floor):
        for _ in range(64):
            if head not in self.parents:
                return False
            if head == floor:
                return True
            head = self.parents[head]
            if head is None:
                return False
        return False


@dataclass(frozen=True)
class Checkpoint:
    deployment: str
    dataset: str
    seq: int
    previous: str | None
    status: str
    generation: int | None
    state: str | None
    journal: Journal | None
    floor: Journal
    session: str | None = None
    fence: int = 0
    pending: tuple[str, str] | None = None
    schema: int = 9
    lineage: int = 1
    authority_epoch: int = 1
    policy_epoch: int = 1

    @property
    def head(self):
        return digest(asdict(self))


@dataclass(frozen=True)
class Entry:
    operation: str
    effect: str
    phase: str
    payload: str
    result: Checkpoint


@dataclass(frozen=True)
class ControlState:
    checkpoint: Checkpoint
    entries: tuple[Entry, ...] = ()

    @property
    def root(self):
        # Bind ALL operation results, not only checkpoint_seq/head.
        return digest(asdict(self))


class Primary:
    def __init__(self):
        self.published = {}
        self.staged = {}
        self.lock = threading.RLock()

    def snapshot(self):
        with self.lock:
            return copy.deepcopy((self.published, self.staged))

    def restore_test_snapshot(self, snapshot):
        """Fault injection only; intentionally leaves witness unchanged."""
        with self.lock:
            self.published, self.staged = copy.deepcopy(snapshot)


class Witness:
    def __init__(self, *, synthetic_independence_assumed=False):
        self.independent = synthetic_independence_assumed
        self.available = True
        self.latest = {}
        self.lock = threading.RLock()

    def read(self, dataset):
        with self.lock:
            if not self.available or not self.independent:
                raise Refused("witness_unavailable_or_independence_unproven")
            return self.latest.get(dataset)

    def cas(self, dataset, expected, target):
        with self.lock:
            current = self.read(dataset)
            if current != expected:
                raise Refused("witness_cas_conflict")
            if target is None:
                raise Refused("witness_cannot_reset")
            self.latest[dataset] = target


class Coordinator:
    MAX_ENTRIES = 64
    MAX_SEQ = 2**64 - 1

    def __init__(self, primary, witness, prefixes):
        self.primary, self.witness, self.prefixes = primary, witness, prefixes

    def metadata(self, dataset):
        anchor = self.witness.read(dataset)
        with self.primary.lock:
            state = self.primary.published.get(dataset)
            if dataset in self.primary.staged:
                raise Refused("pending_control_update")
            if state is None or anchor is None or state.root != anchor:
                raise Refused("root_missing_or_rollback")
            return state

    def business_admission(self, dataset, session, fence):
        state = self.metadata(dataset)
        cp = state.checkpoint
        if cp.status != "COMMITTED" or cp.session != session or cp.fence != fence:
            raise Refused("session_or_status_invalid")
        if cp.journal is None or not self.prefixes.includes(cp.journal, cp.floor):
            raise Refused("privacy_floor_unsatisfied")
        return cp

    def _publish(self, dataset, base, target, crash=None):
        with self.primary.lock:
            if dataset in self.primary.staged:
                raise Refused("pending_control_update")
            current = self.primary.published.get(dataset)
            if (current.root if current else None) != base:
                raise Refused("primary_cas_conflict")
            self.primary.staged[dataset] = target
        if crash == "after_stage":
            raise Interrupted(crash)
        # No primary transaction lock is held during the simulated witness RPC.
        self.witness.cas(dataset, base, target.root)
        if crash == "after_witness":
            raise Interrupted(crash)
        self.reconcile(dataset)
        if crash == "after_publish":
            raise Interrupted(crash)
        return target.checkpoint

    def reconcile(self, dataset):
        with self.primary.lock:
            target = self.primary.staged.get(dataset)
            old = self.primary.published.get(dataset)
        anchor = self.witness.read(dataset)
        if target is None:
            return self.metadata(dataset).checkpoint
        base = old.root if old else None
        if anchor == base:
            self.witness.cas(dataset, base, target.root)
        elif anchor != target.root:
            raise Refused("unproved_staged_result")
        with self.primary.lock:
            if self.primary.staged.get(dataset) != target:
                # Another reconciler may already have published the identical target.
                if self.primary.published.get(dataset) == target:
                    return target.checkpoint
                raise Refused("staged_result_changed")
            self.primary.published[dataset] = target
            del self.primary.staged[dataset]
        return target.checkpoint

    def initialize(self, deployment, dataset, operation, effect, floor, *, trusted_new_empty=False):
        if not trusted_new_empty or floor.sequence != 0 or floor not in self.prefixes.parents:
            raise Refused("trusted_empty_bootstrap_required")
        if self.witness.read(dataset) is not None:
            prior = self.metadata(dataset).entries[0]
            if (
                prior.result.deployment != deployment
                or prior.operation != operation
                or prior.effect != effect
                or prior.result.floor != floor
            ):
                raise Refused("dataset_already_registered")
            return prior.result  # Original result, never a new registration or permit.
        cp = Checkpoint(deployment, dataset, 1, None, "INITIALIZING", None, None, None, floor)
        state = ControlState(cp, (Entry(operation, effect, "INITIALIZE", effect, cp),))
        return self._publish(dataset, None, state)

    def _transition(self, dataset, operation, effect, phase, payload, expected, build, crash):
        state = self.metadata(dataset)
        for entry in state.entries:
            if entry.operation == operation:
                if entry.effect != effect:
                    raise Refused("operation_conflict")
                if entry.phase == phase:
                    if entry.payload != payload:
                        raise Refused("phase_conflict")
                    # Historical result, NOT a fresh business-admission permit.
                    return entry.result
        cp = state.checkpoint
        if cp.head != expected:
            raise Refused("predecessor_conflict")
        if len(state.entries) >= self.MAX_ENTRIES or cp.seq >= self.MAX_SEQ:
            raise Refused("model_budget_exhausted")
        candidate = build(cp)
        entry = Entry(operation, effect, phase, payload, candidate)
        return self._publish(
            dataset, state.root, ControlState(candidate, state.entries + (entry,)), crash
        )

    def reserve(
        self, dataset, operation, effect, expected, floor, *, session=None, fence=0, crash=None
    ):
        def build(cp):
            if cp.status == "INITIALIZING":
                prior = self.metadata(dataset).entries[0]
                if (prior.operation, prior.effect) != (operation, effect):
                    raise Refused("enrollment_binding_invalid")
            elif cp.status == "COMMITTED":
                self.business_admission(dataset, session, fence)
            else:
                raise Refused("transition_not_allowed")
            if not self.prefixes.includes(floor, cp.floor):
                raise Refused("privacy_floor_regression_or_unproved")
            return replace(
                cp,
                seq=cp.seq + 1,
                previous=cp.head,
                status="PREPARED",
                floor=floor,
                pending=(operation, effect),
            )

        payload = digest({"floor": asdict(floor), "session": session, "fence": fence})
        return self._transition(
            dataset, operation, effect, "RESERVE", payload, expected, build, crash
        )

    def finalize(
        self,
        dataset,
        operation,
        effect,
        expected,
        journal,
        state_commitment,
        session,
        *,
        local_proof_assumed=False,
        crash=None,
    ):
        def build(cp):
            if not local_proof_assumed:
                raise Refused("local_proof_unverified")
            if cp.status != "PREPARED" or cp.pending != (operation, effect):
                raise Refused("transition_not_allowed")
            if not self.prefixes.includes(journal, cp.floor):
                raise Refused("privacy_floor_unsatisfied")
            if cp.journal is not None and not self.prefixes.includes(journal, cp.journal):
                raise Refused("journal_regression")
            return replace(
                cp,
                seq=cp.seq + 1,
                previous=cp.head,
                status="COMMITTED",
                generation=(cp.generation or 0) + 1,
                journal=journal,
                state=state_commitment,
                session=session,
                fence=cp.fence + 1,
                pending=None,
            )

        payload = digest(
            {"journal": asdict(journal), "state": state_commitment, "session": session}
        )
        return self._transition(
            dataset, operation, effect, "FINALIZE", payload, expected, build, crash
        )

    def record_auxiliary(
        self, dataset, operation, effect, expected, evidence_commitment, *, crash=None
    ):
        """Model auxiliary control evidence, NOT a real handoff/permission grant."""
        return self._transition(
            dataset,
            operation,
            effect,
            "AUXILIARY",
            evidence_commitment,
            expected,
            lambda cp: cp,
            crash,
        )
