"""M3-A1: local read-only recall, permissions before per-route LIMIT.

No new index, fact writer, semantic reranker or model tool. Candidate/version
identity and the C3 evidence contract survive recall; relevance is not truth.
"""

import re
import sqlite3
from time import perf_counter

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .memory_episode_links import _entry as link_entry
from .memory_episode_links import _rows as link_rows
from .memory_episode_links import _usable
from .memory_episodes import (
    ROOT_WRITER,
    STEP_WRITER,
    Step,
    _classify,
    _read_step,
    _receipts,
    _root,
    _when,
    stage_summary,
)
from .memory_event_progress import _time, build_progress
from .memory_evidence import accessible, trusted_request
from .memory_query import EvidenceView
from .memory_versions import _matches

MAX_ROUTE = 32
MAX_POOL = 96
MAX_AUTH = 512
MAX_EVENTS = 2
MAX_SQL_STEPS = 2_000_000
MAX_SECONDS = 0.75


class CandidateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    query: str = Field(default="", max_length=256)
    person_id: str | None = None
    episode_ids: tuple[str, ...] | list[str] = Field(default=(), max_length=MAX_EVENTS)
    since: str | None = None
    until: str | None = None
    include_history: bool = False
    limit: int = Field(default=10, ge=1, le=20)

    @model_validator(mode="after")
    def dimensions(self):
        if any(not re.fullmatch(r"[a-f0-9]{32}", e) for e in self.episode_ids):
            raise ValueError("Explicit event identities are required")
        self.episode_ids = tuple(dict.fromkeys(self.episode_ids))
        low, high = _when(self.since), _when(self.until)
        if low[0] and high[0] and (low[1] != high[1] or low[0] > high[0]):
            raise ValueError("Time bounds require ordered, identical precision")
        self.since, self.until = low[0], high[0]
        return self


class Exhausted(Exception):
    pass


class Budget:
    def __init__(self):
        self.start = perf_counter()
        self.checked = set()
        self.steps = 0
        self.exhausted = False

    def check(self, pair=None):
        if pair is not None and pair not in self.checked:
            if len(self.checked) >= MAX_AUTH:
                self.exhausted = True
                raise Exhausted
            self.checked.add(pair)
        if (
            len(self.checked) > MAX_AUTH
            or self.steps > MAX_SQL_STEPS
            or perf_counter() - self.start > MAX_SECONDS
        ):
            self.exhausted = True
            raise Exhausted

    def tick(self):
        self.steps += 1000
        try:
            self.check()
        except Exhausted:
            return 1
        return 0


class CandidateView(EvidenceView):
    """Request-local authorization cache, valid only within one DB snapshot."""

    def __init__(self, conn, owner, scope, settings, budget):
        super().__init__(conn, owner, scope, settings)
        self.budget, self.rows, self.revisions, self.heads, self.acl = budget, {}, {}, {}, {}

    def memory(self, identifier):
        self.budget.check()
        if identifier not in self.rows:
            self.rows[identifier] = super().memory(identifier)
        return self.rows[identifier]

    def revision(self, identifier):
        self.budget.check()
        if identifier not in self.revisions:
            self.revisions[identifier] = super().revision(identifier)
        return self.revisions[identifier]

    def head(self, identifier):
        self.budget.check()
        if identifier not in self.heads:
            self.heads[identifier] = super().head(identifier)
        return self.heads[identifier]

    def allowed(self, row, revision=None):
        if row is None:
            return False
        revision = revision or self.head(row["id"])
        pair = row["id"], revision["id"] if revision else None
        self.budget.check(pair)
        if pair not in self.acl:
            self.acl[pair] = super().allowed(row, revision)
        return self.acl[pair]

    def visible(self, identifier):
        return bool(self.allowed(self.memory(identifier), self.head(identifier)))

    def history_visible(self, revision_id):
        revision = self.revision(revision_id)
        return bool(
            revision
            and self.visible(revision["memory_id"])
            and self.allowed(self.memory(revision["memory_id"]), revision)
        )

    def authorized_link_rows(self, endpoint):
        # The same pre-LIMIT policy also applies inside reused C3 projections.
        return self.conn.execute(
            """SELECT m.id FROM memory_links l JOIN memories m ON m.id=l.derived_id
            WHERE l.source_id=? AND m.owner=? AND m.origin_scope=?
              AND m.kind='context' AND m.key LIKE 'episode-link:%'
              AND nianqing_candidate_visible(m.id)
            ORDER BY m.updated_at DESC,m.id LIMIT 65""",
            (endpoint, self.owner, self.scope),
        ).fetchall()

    def known_time(self, identifier, precision):
        row, head = self.memory(identifier), self.head(identifier)
        if row is None or head is None:
            return None
        time = time_of(head)
        return time["value"] if time["precision"] == precision else None


def time_of(revision):
    if revision["writer"] == STEP_WRITER:
        try:
            step = Step.model_validate_json(revision["content"])
            if _when(step.when) != (step.when, step.precision):
                return {"value": None, "precision": "unknown", "basis": "unknown"}
            return _time(revision, step)
        except ValueError:
            return {"value": None, "precision": "unknown", "basis": "unknown"}
    return _time(revision)


class Recall:
    def __init__(self, view):
        self.view, self.contexts, self.incomplete = view, {}, False
        self.entry_maps = {}

    def event(self, identifier):
        if identifier in self.contexts:
            return self.contexts[identifier]
        root = _root(self.view, identifier)
        if root is None:
            return None
        if len(self.contexts) >= MAX_EVENTS:
            self.incomplete = True
            return None
        receipts = _receipts(self.view.conn, identifier)
        stages = [(r, _read_step(self.view, root[1], r)) for r in receipts]
        state, _, fence = stage_summary(stages)
        full_entries = []
        progress = build_progress(
            self.view, root, stages, state, fence, 20, capture_entries=full_entries
        )
        self.entry_maps[identifier] = {(e["id"], e["revision_id"]): e for e in full_entries}
        context = {"episode_id": identifier, "revision_id": root[1]["id"], "progress": progress}
        self.contexts[identifier] = context
        self.view.budget.check()
        return context

    def related(self, row, revision):
        roots = {}
        if revision["writer"] == ROOT_WRITER:
            roots[row["id"]] = "confirmed"
        elif revision["writer"] == STEP_WRITER:
            try:
                roots[Step.model_validate_json(row["content"]).episode_id] = "confirmed"
            except ValueError:
                pass
        else:
            for linked in link_rows(self.view, row["id"]):
                link = link_entry(self.view, linked[0])
                if (
                    link
                    and link["status"] != "different"
                    and link["memory_id"] == row["id"]
                    and link["source_revision_id"] == revision["id"]
                ):
                    roots[link["episode_id"]] = link["status"]
        return roots

    def item(self, identifier, revision_id, reasons):
        row, head = self.view.memory(identifier), self.view.head(identifier)
        revision = self.view.revision(revision_id) if revision_id else head
        if row is None or head is None or revision is None or not self.view.allowed(row, revision):
            return None
        current = revision["id"] == head["id"]
        state = self.view.state(row, revision)
        usable = (
            current
            and revision["status"] == "current"
            and _matches(head, row)
            and _usable(self.view, row, head)
            and accessible(self.view.conn, self.view.owner, self.view.scope, identifier)
        )
        status = "current_fact" if usable else "pending"
        if not current:
            status = "corrected" if revision["status"] == "corrected" else "historical"
        elif state in {"withdrawn", "corrected", "historical"} or not _matches(head, row):
            status = "invalidated"
        role, eligible, supports = "background", False, False
        conflict, pending, gap, event_ids, context_ids = False, status == "pending", False, [], []
        invalid, unresolved = status == "invalidated", False
        associations = self.related(row, revision) if current else {}
        for root_id, association_status in associations.items():
            context = self.event(root_id)
            if association_status == "confirmed" and context is not None:
                event_ids.append(root_id)
            if context is None:
                pending, gap, unresolved = True, True, True
                continue
            context_ids.append(root_id)
            progress = context["progress"]
            match = self.entry_maps[root_id].get((identifier, revision["id"]))
            if match:
                priorities = {
                    "background": 0,
                    "membership": 1,
                    "progress": 2,
                    "correction": 3,
                    "conflict": 4,
                }
                if priorities[match["role"]] > priorities[role]:
                    role = match["role"]
                eligible |= match["eligible"]
                supports |= match["supports_current"]
                pending |= match["evidence_status"] == "pending"
                invalid |= match["evidence_status"] in {"withdrawn", "invalidated"}
                conflict |= match["role"] == "conflict"
            else:
                pending, unresolved = True, True
            gap |= progress["state_basis"] == "evidence_gap"
        if associations:
            status = (
                "conflict"
                if conflict
                else "invalidated"
                if invalid
                else "pending"
                if pending
                else "background_event"
            )
            if pending or invalid or gap or unresolved:
                eligible, supports = False, False
            if conflict:
                supports = False
        if (
            current
            and usable
            and not associations
            and (
                row["kind"] in {"recent_event", "self_experience", "relationship"}
                or _classify(row["evidence"], "progress")[0] != "unknown"
            )
        ):
            status = "background_event" if usable else status
        snippet = None
        if (
            current
            and usable
            and status not in {"pending", "invalidated"}
            and _matches(head, row)
            and accessible(self.view.conn, self.view.owner, self.view.scope, identifier)
        ):
            if revision["writer"] == STEP_WRITER:
                snippet = Step.model_validate_json(row["content"]).statement[:240]
            elif not row["content"].lstrip().startswith(("{", "[")):
                snippet = row["content"][:240]
        if snippet is not None:
            snippet = "".join(c for c in snippet if c.isprintable() or c in "\n\t")[:240]
        return {
            "memory_id": identifier,
            "revision_id": revision["id"],
            "current_revision_id": head["id"],
            "kind": row["kind"],
            "epistemic": revision["epistemic"],
            "source_kind": revision["source_kind"],
            "source_event": revision["source_event"],
            "revision_status": revision["status"],
            "is_current": current,
            "status": status,
            "snippet": snippet,
            "relevance_sources": sorted(reasons),
            "episode_ids": event_ids,
            "possible_episode_ids": [e for e, s in associations.items() if s != "confirmed"],
            "association_states": associations,
            "event_context_ids": context_ids,
            "role": role,
            "eligible": eligible,
            "supports_current": supports,
            "conflict": conflict,
            "pending": pending,
            "gap": gap,
            "coverage": "current_accessible_evidence_only",
            "truncated": len(context_ids) != len(associations)
            or any(self.contexts[e]["progress"]["truncated"] for e in context_ids),
            "event_time": time_of(revision),
            "confidence": revision["confidence"],
            "fact_eligible": status == "current_fact" and not (conflict or pending or gap),
        }


def search(store, owner, scope, query, request_event, run_id, *, _ranking=None, **options):
    from .memory import tokenize

    spec = CandidateRequest(query=query, **options)
    empty = {
        "items": [],
        "events": [],
        "read_only": True,
        "local_only": True,
        "coverage": "bounded_authorized_candidates",
    }
    if spec.person_id is not None and spec.person_id != owner:
        return {**empty, "status": "unavailable", "truncated": False}
    terms = list(dict.fromkeys(t for t in tokenize(spec.query).split() if len(t) >= 2))[:12]
    if _ranking is not None:
        from .memory_ranking import query_terms

        ranking_terms = query_terms(_ranking)
        terms = list(ranking_terms.search_terms)[:12]
    policy = store.settings.model_dump() if store.settings is not None else None
    conn = store.store._connect()
    budget, routes, pool = Budget(), {}, {}
    epoch = None
    try:
        conn.execute("PRAGMA query_only=ON")
        conn.execute("BEGIN")
        if not trusted_request(conn, owner, scope, request_event, run_id):
            return {**empty, "status": "unavailable", "truncated": False}
        epoch = store._epoch(conn, owner)
        view_type = CandidateView
        if _ranking is not None:
            from .memory_ranking import RankingView

            view_type = RankingView
        view_options = {"episode_ids": spec.episode_ids} if _ranking is not None else {}
        view = view_type(conn, owner, scope, store.settings, budget, **view_options)
        recall = Recall(view)
        conn.create_function("nianqing_candidate_visible", 1, view.visible)
        conn.create_function("nianqing_history_visible", 1, view.history_visible)
        conn.create_function("nianqing_candidate_time", 2, view.known_time)
        conn.set_progress_handler(budget.tick, 1000)
        scoped = "m.owner=? AND m.origin_scope=? AND m.scope IN (?, '@shared')"
        base = scoped + " AND nianqing_candidate_visible(m.id)"
        args = (owner, scope, scope)
        if _ranking is not None and _ranking.subject_id is not None:
            if not conn.execute(
                "SELECT 1 FROM persons WHERE id=?", (_ranking.subject_id,)
            ).fetchone():
                return {**empty, "status": "unavailable", "truncated": False}
            if _ranking.subject_id != owner:
                scoped += """ AND EXISTS(SELECT 1 FROM memory_v2_meta sv
                    JOIN memory_associations sa ON sa.source_revision=sv.current_revision_id
                    WHERE sv.memory_id=m.id AND sa.relation_type='about_person'
                    AND sa.target_person=? AND sa.evidence_revision=sv.current_revision_id
                    AND sa.status='active')"""
                args = (*args, _ranking.subject_id)
                base = scoped + " AND nianqing_candidate_visible(m.id)"
        truncated = False

        def route(name, sql, params):
            nonlocal truncated
            budget.check()
            rows = conn.execute(sql + " LIMIT ?", (*params, MAX_ROUTE + 1)).fetchall()
            routes[name] = [(r[0], r[1] if len(r) > 1 else None) for r in rows[:MAX_ROUTE]]
            truncated |= len(rows) > MAX_ROUTE

        if terms and not (_ranking is not None and spec.episode_ids):
            match = " OR ".join('"' + t.replace('"', '""') + '"' for t in terms)
            if _ranking is not None and ranking_terms.literals:
                # FTS stores jieba-tokenized words, not a title as one token.
                # Retrieve all bounded title parts, then require the exact
                # quoted name in Ranker. No OR expansion to unrelated suffixes.
                match = " OR ".join(
                    "("
                    + " AND ".join(
                        '"' + t.replace('"', '""') + '"' for t in tokenize(name).split()[:12]
                    )
                    + ")"
                    for name in ranking_terms.literals
                    if tokenize(name).split()
                )
            elif _ranking is not None and ranking_terms.topics:
                match = " OR ".join(
                    "(" + " AND ".join('"' + t.replace('"', '""') + '"' for t in parts) + ")"
                    for _, parts in ranking_terms.topics
                )
            if _ranking is None:
                keyword_sql = (
                    "SELECT m.id FROM memory_fts JOIN memories m ON m.id=memory_fts.memory_id WHERE memory_fts MATCH ? AND "
                    + base
                    + " ORDER BY bm25(memory_fts),m.id"
                )
            else:
                # Stream bounded FTS hits instead of materializing every match.
                # RankingView.visible repeats coarse owner/scene checks BEFORE
                # deep ACL even if SQLite reorders WHERE predicates. ACL still
                # precedes LIMIT; CROSS JOIN keeps FTS as the driving iterator.
                keyword_sql = (
                    "SELECT m.id FROM memory_fts CROSS JOIN memories m ON m.id=memory_fts.memory_id WHERE memory_fts MATCH ? AND "
                    + "CASE WHEN "
                    + scoped
                    + " THEN nianqing_candidate_visible(m.id) ELSE 0 END"
                )
            route("keyword", keyword_sql, (match, *args))
        if _ranking is not None:
            lexical = ranking_terms
            slots = list(lexical.slots)
            if "residence" in slots:
                slots.extend(("person:residence", "fact:residence"))
            selectors, params = [], []
            if slots:
                selectors.append("m.key IN (" + ",".join("?" for _ in slots) + ")")
                params.extend(slots)
            if lexical.category == "preference":
                selectors.append("m.key LIKE 'preference:%'")
            elif lexical.category == "recent":
                selectors.append("m.kind IN ('recent_event','self_experience')")
            if selectors:
                route(
                    "keyword",
                    "SELECT m.id FROM memories m WHERE "
                    + base
                    + " AND ("
                    + " OR ".join(selectors)
                    + ") ORDER BY m.id",
                    (*args, *params),
                )
            if _ranking.subject_id:
                route(
                    "person",
                    "SELECT m.id FROM memories m WHERE "
                    + base
                    + (" AND m.kind='person'" if _ranking.subject_id == owner else ""),
                    args,
                )
        if spec.person_id:
            route(
                "person",
                """WITH chosen AS MATERIALIZED (SELECT m.id FROM memories m
                JOIN memory_v2_meta v ON v.memory_id=m.id WHERE """
                + scoped
                + """ AND (m.kind='person' OR EXISTS
                (SELECT 1 FROM memory_associations a WHERE a.source_revision=v.current_revision_id
                AND a.relation_type='about_person' AND a.target_person=? AND a.status='active'
                AND a.evidence_revision=v.current_revision_id)))
                SELECT m.id FROM chosen c JOIN memories m ON m.id=c.id
                WHERE nianqing_candidate_visible(m.id) ORDER BY m.updated_at DESC,m.id""",
                (*args, owner),
            )
        if _ranking is not None and (spec.since or spec.until):
            from .memory_ranking import time_route

            time_route(view, spec, route, scoped, args)
        if _ranking is None and (spec.since or spec.until):
            precision = _when(spec.since or spec.until)[1]
            route(
                "time",
                """WITH timed AS MATERIALIZED (
                SELECT m.id,CASE WHEN r.event_time_precision='day' THEN COALESCE(
                  CASE WHEN p.writer='memory.episode_step' AND json_valid(r.content)
                    THEN json_extract(r.content,'$.when') END,substr(r.event_time_start,1,10))
                  ELSE r.event_time_start END AS at
                FROM memories m JOIN memory_v2_meta v ON v.memory_id=m.id
                JOIN memory_revisions r ON r.id=v.current_revision_id
                JOIN memory_revision_provenance p ON p.revision_id=r.id WHERE """
                + scoped
                + """ AND r.event_time_precision=? AND r.event_time_basis IN ('reported','observed')),
                chosen AS MATERIALIZED (SELECT id FROM timed WHERE at IS NOT NULL
                  AND (? IS NULL OR julianday(at)>=julianday(?))
                  AND (? IS NULL OR julianday(at)<=julianday(?)))
                SELECT m.id FROM chosen c JOIN memories m ON m.id=c.id
                WHERE nianqing_candidate_visible(m.id)
                AND nianqing_candidate_time(m.id,?) IS NOT NULL
                AND (? IS NULL OR nianqing_candidate_time(m.id,?)>=?)
                AND (? IS NULL OR nianqing_candidate_time(m.id,?)<=?)
                ORDER BY nianqing_candidate_time(m.id,?),m.id""",
                (
                    *args,
                    precision,
                    spec.since,
                    spec.since,
                    spec.until,
                    spec.until,
                    precision,
                    spec.since,
                    precision,
                    spec.since,
                    spec.until,
                    precision,
                    spec.until,
                    precision,
                ),
            )
        for index, root_id in enumerate(spec.episode_ids):
            if not view.visible(root_id) or recall.event(root_id) is None:
                return {**empty, "status": "unavailable", "truncated": False}
            receipts = _receipts(conn, root_id)
            ids = [root_id, *(r["step_id"] for r in receipts)]
            for linked in link_rows(view, root_id):
                link = link_entry(view, linked[0])
                if link and link["status"] != "different":
                    source = view.memory(link["memory_id"])
                    head = view.head(link["memory_id"])
                    confirmed = {
                        e
                        for e, state in recall.related(source, head).items()
                        if state == "confirmed"
                    }
                    if confirmed and root_id not in confirmed:
                        continue
                    ids.append(link["memory_id"])
            ids = list(dict.fromkeys(ids))
            marks = ",".join("?" for _ in ids)
            route(
                "event" + str(index),
                "WITH chosen AS MATERIALIZED (SELECT m.id FROM memories m WHERE "
                + scoped
                + f" AND m.id IN ({marks})) SELECT m.id FROM chosen c JOIN memories m ON m.id=c.id"
                + " WHERE nianqing_candidate_visible(m.id) ORDER BY m.updated_at DESC,m.id",
                (*args, *ids),
            )
        if spec.include_history and terms:
            patterns = [
                "%" + t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
                for t in terms
            ]
            text = " OR ".join("r.content LIKE ? ESCAPE '\\'" for _ in patterns)
            route(
                "history_keyword",
                "WITH chosen AS MATERIALIZED (SELECT m.id,r.id AS revision_id,r.revision_no FROM memory_revisions r JOIN memories m ON m.id=r.memory_id JOIN memory_v2_meta v ON v.memory_id=m.id WHERE "
                + scoped
                + " AND r.id!=v.current_revision_id AND ("
                + text
                + ")) SELECT m.id,c.revision_id FROM chosen c JOIN memories m ON m.id=c.id"
                + " WHERE nianqing_candidate_visible(m.id) AND nianqing_history_visible(c.revision_id) ORDER BY c.revision_no DESC,c.revision_id",
                (*args, *patterns),
            )
        # Simple route interleaving, not semantic reranking or a truth score.
        for offset in range(MAX_ROUTE):
            for name, records in routes.items():
                if offset < len(records):
                    identifier, revision = records[offset]
                    revision = revision or view.head(identifier)["id"]
                    key = identifier, revision
                    if key not in pool and len(pool) >= MAX_POOL:
                        truncated = True
                        continue
                    pool.setdefault(key, set()).add("event" if name.startswith("event") else name)
        items = []
        for (identifier, revision), reasons in pool.items():
            budget.check()
            item = recall.item(identifier, revision, reasons)
            if item:
                items.append(item)
        ranker = None
        if _ranking is not None:
            from .memory_ranking import Ranker

            ranker = Ranker(view, _ranking)
            items = ranker.select(items)
            budget.check()
        result = {
            **empty,
            "status": "available",
            "items": items[: spec.limit],
            "events": list(recall.contexts.values()),
            "epoch": epoch,
            "truncated": truncated or recall.incomplete or len(items) > spec.limit,
            "metrics": {
                "route_candidates": {k: len(v) for k, v in routes.items()},
                "pool_candidates": len(pool),
                "acl_checks": len(budget.checked),
                "vm_steps_sampled": budget.steps,
                "sql_elapsed_ms": (perf_counter() - budget.start) * 1000,
            },
        }
        if ranker is not None:
            from .memory_ranking import POLICY_VERSION

            result["ranking"] = [
                ranker.explanations[(i["memory_id"], i["revision_id"])] for i in result["items"]
            ]
            result["ranking_policy"] = {
                "version": POLICY_VERSION,
                "strategy": _ranking.strategy,
                "intent": ranker.intent,
            }
            result["metrics"]["ranked_candidates"] = len(items)
            needed_events = {e for item in result["items"] for e in item["event_context_ids"]}
            result["events"] = [e for e in result["events"] if e["episode_id"] in needed_events]
        conn.commit()
    except (Exhausted, sqlite3.OperationalError):
        if not budget.exhausted:
            raise
        result = {
            **empty,
            "status": "budget_exhausted",
            "epoch": epoch,
            "truncated": True,
            "metrics": {
                "acl_checks": len(budget.checked),
                "vm_steps_sampled": budget.steps,
                "sql_elapsed_ms": (perf_counter() - budget.start) * 1000,
            },
        }
    finally:
        conn.set_progress_handler(None, 0)
        conn.close()
    # Do not hand a stale snapshot across a normal correction/delete boundary.
    check = store.store._connect()
    try:
        if _ranking is not None and result["status"] == "available":
            # A source can be changed by an unsupported writer without advancing
            # owner epoch. Reproject exact selected evidence in a fresh snapshot.
            check.execute("PRAGMA query_only=ON")
            check.execute("BEGIN")
            fresh_budget = Budget()
            fresh_view = view_type(
                check, owner, scope, store.settings, fresh_budget, **view_options
            )
            fresh_recall = Recall(fresh_view)
            check.create_function("nianqing_candidate_visible", 1, fresh_view.visible)
            check.set_progress_handler(fresh_budget.tick, 1000)
            from .memory_ranking import Ranker

            fresh_ranker = Ranker(fresh_view, _ranking)
            safe = trusted_request(check, owner, scope, request_event, run_id)
            for old in result["items"]:
                fresh = fresh_recall.item(
                    old["memory_id"], old["revision_id"], old["relevance_sources"]
                )
                if (
                    fresh != old
                    or fresh_ranker.features(fresh)
                    != ranker.explanations[(old["memory_id"], old["revision_id"])]
                ):
                    safe = False
                    break
            # Event conclusions consume stages beyond the top-k item. A
            # selected root can retain the same gap/pending flags even when an
            # unselected result's source was revoked. Recheck the FULL disclosed
            # C3 view, not just flags/features or owner epoch.
            expected_events = sorted(result["events"], key=lambda e: e["episode_id"])
            event_ids = {e["episode_id"] for e in expected_events}
            actual_events = sorted(
                (e for e in fresh_recall.contexts.values() if e["episode_id"] in event_ids),
                key=lambda e: e["episode_id"],
            )
            if actual_events != expected_events:
                safe = False
            fresh_budget.check()
            if not safe:
                return {**empty, "status": "stale", "truncated": True, "epoch": epoch}
        if epoch != store._epoch(check, owner) or policy != (
            store.settings.model_dump() if store.settings is not None else None
        ):
            return {**empty, "status": "stale", "truncated": True, "epoch": epoch}
    except (Exhausted, sqlite3.OperationalError):
        if _ranking is None:
            raise
        return {**empty, "status": "stale", "truncated": True, "epoch": epoch}
    finally:
        check.set_progress_handler(None, 0)
        check.close()
    return result
