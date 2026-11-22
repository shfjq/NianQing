"""Additional bounded guards around the frozen M4-A symbolic world, not runtime."""

from dataclasses import asdict, dataclass

from experiments.memory_lifecycle_m4a.model import (
    Blocked,
    Item,
    Ref,
    World,
    commitment,
)

__all__ = ["Blocked", "Item", "Ref", "Lab", "Domain"]


@dataclass(frozen=True)
class Domain:
    owner: str
    scope: str
    subject: str
    proposition: str
    start_day: int = 0
    end_day: int = 3650


class Lab(World):
    """Fixture ACL and explicit domain are assumptions, not real authentication."""

    def __init__(self):
        super().__init__()
        self.denied = set()
        self.domains = {}
        self.cache = {}
        self.privacy_blocked_domains = set()

    def deny(self, ref):
        with self.lock:
            self.denied.add(ref)
            self.generation += 1

    def closure(self, refs, owner, scope, *, historical=False):
        deps, roots = super().closure(refs, owner, scope, historical=historical)
        if set(deps) & self.denied:
            raise Blocked("fixture_permission_revoked")
        return deps, roots

    def domain_refs(self, domain):
        if domain.start_day > domain.end_day:
            raise Blocked("invalid_time_window")
        selected = []
        for item in self.items.values():
            if len(selected) >= 128:
                raise Blocked("domain_coverage_budget")
            if (
                item.dependencies
                or item.status != "current"
                or self.heads.get(item.ref.memory_id) != item.ref
                or (item.owner, item.scope, item.subject, item.proposition)
                != (domain.owner, domain.scope, domain.subject, domain.proposition)
            ):
                continue
            if item.occurred_day is None:
                raise Blocked("unknown_time_domain_coverage")
            if domain.start_day <= item.occurred_day <= domain.end_day:
                self.closure([item.ref], domain.owner, domain.scope)
                selected.append(item.ref)
        return tuple(sorted(selected))

    def prepare_complete(self, operation_id, domain, *, asof_day, selected=None):
        with self.lock:
            if (
                domain.owner,
                domain.scope,
                domain.subject,
                domain.proposition,
            ) in self.privacy_blocked_domains:
                raise Blocked("private_topic_cannot_be_resynthesized_from_old_evidence")
            state = self.operations.get(operation_id, {}).get("state")
            if state in {"cancelled", "blocked_on_restart", "erased"}:
                raise Blocked("terminal_operation_cannot_be_resurrected")
            if domain.end_day > asof_day:
                raise Blocked("future_coverage_not_observed")
            if operation_id in self.domains and self.domains[operation_id][0] != domain:
                raise Blocked("operation_domain_changed")
            refs = self.domain_refs(domain)
            if selected is not None and tuple(sorted(set(selected))) != refs:
                raise Blocked("incomplete_counterevidence_domain")
            p = super().prepare(operation_id, refs, domain.owner, domain.scope, asof_day=asof_day)
            self.domains[operation_id] = (domain, refs)
            return p

    def apply(self, plan, *, fail_at=None):
        with self.lock:
            binding = self.domains.get(plan.operation_id)
            if binding is None or self.domain_refs(binding[0]) != binding[1]:
                raise Blocked("domain_changed_before_commit")
            return super().apply(plan, fail_at=fail_at)

    def context(self, refs, owner, scope, *, day, history=False):
        """Structured disclosure oracle with exact refs; not a second D2 ledger."""
        key = (tuple(refs), owner, scope, day, history)
        visible = self.query(refs, owner, scope, asof_day=day, explicit=True, history=history)
        deps = set()
        for ref in visible:
            deps.update(self.closure([ref], owner, scope, historical=history)[0])
        signature = commitment([asdict(self.items[r]) for r in sorted(deps)])
        stamp = (self.generation, signature)
        if key not in self.cache or self.cache[key][0] != stamp:
            chunks = [
                {
                    "ref": asdict(ref),
                    "value": self.items[ref].value,
                    "epistemic": self.items[ref].epistemic,
                    "phase": self.items[ref].phase,
                    "historical": history and self.items[ref].status != "current",
                    "dependencies": [
                        asdict(r) for r in self.closure([ref], owner, scope, historical=history)[0]
                    ],
                }
                for ref in visible
            ]
            self.cache[key] = (stamp, chunks)
        return self.cache[key][1]

    def privacy_delete(self, ref, owner, scope):
        item = self.items.get(ref)
        count = super().privacy_delete(ref, owner, scope)
        if item:
            self.privacy_blocked_domains.add((owner, scope, item.subject, item.proposition))
        self.cache.clear()  # This experiment has no external/cache-file copies.
        return count
