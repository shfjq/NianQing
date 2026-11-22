"""M3-B bounded, explainable ordering of authorized exact-version candidates.

Relevance and evidence quality are separate features, never a truth probability.
No model, embeddings, persistent cache, state writer or nickname resolution.
Policies are compared on development/validation fixtures before release; frozen
holdout data is for evaluation, not for fitting constants in this module.
"""

import re
from typing import Literal

import jieba
from pydantic import Field

from .memory_candidates import CandidateRequest, CandidateView, Exhausted
from .memory_relevance import STOP_WORDS, WRAPPERS, QueryTerms, analyse, assess, semantic_text

POLICY_VERSION = "m3b-ordinal-v1"
QUESTION = frozenset(
    "需要 要 带 做 做了 写 写着 标注 最后 开始 完成 成绩 结束 中途 哪天 怎样 哪儿 "
    "经历 发生 后续 什么样 怎样的 安全 承诺 结果 进展 情况 身份 这场 这两种 说法 有何 区别 着 地 得 过".split()
)


def query_terms(spec):
    """Bounded query grammar, not source rewriting or semantic model inference.

    Conjoin meaningful parts inside each topic; do not OR a weak overlapping
    suffix of a specific name into a separate recall permission.
    """
    text = re.sub(r"事件\s*[:：]?\s*[a-f0-9]{32}", "", spec.query)
    if spec.since or spec.until:
        text = re.sub(r"\d{4}-\d{2}-\d{2}(?:[Tt][\d:.+-]*[Zz]?)?", "", text)
    original = analyse(text)
    if original.literals:
        return original
    focus = re.search(
        r"(?:要|需要)(?:做哪些|做什么|做好|做)?([^？?。]{2,16}?)(?:准备|注意事项)[？?。]*$", text
    )
    if focus:
        # An explicit question frame separates its requested topic from setting
        # prose. This is literal query-role parsing, not a synonym or fact claim.
        text = focus[1]
    # Explicit coordination and spaces denote separate requested topics, but a
    # name's token-internal character (for example 和 in 共和国) is not split.
    if re.search(r"两种.*(?:区别|比较|对比)", text):
        text = re.sub(r"这?两种.*$", "", text)
    groups, alternatives = [], [[]]
    for token in jieba.lcut(text):
        if token in {"和", "与", "或者", "或", "以及", "分别", "对比", "比较"} or token.isspace():
            alternatives.append([])
        elif re.search(r"\w", token) and token not in STOP_WORDS | WRAPPERS | QUESTION:
            alternatives[-1].append(token.lower())
    for alternative in alternatives:
        parts = tuple(dict.fromkeys(alternative))[:12]
        if parts and len("".join(parts)) >= 2:
            groups.append(("".join(parts), parts))
    if original.slots or original.category:
        # A slot itself is a structured topic; surrounding question prose must
        # not make a valid short question require those words in the fact.
        groups = []
    return QueryTerms(
        tuple(groups[:4]),
        (),
        original.weak,
        original.slots,
        original.category,
        tuple(dict.fromkeys(t for _, parts in groups for t in parts))
        or (original.search_terms if original.slots or original.category else ()),
    )


PROFILES = {
    "lexicographic": (
        "topic",
        "task",
        "polarity",
        "intent",
        "person",
        "event",
        "time",
        "relationship",
        "evidence",
        "importance",
        "confidence",
    ),
    "intent_first": (
        "intent",
        "person",
        "event",
        "time",
        "topic",
        "task",
        "polarity",
        "relationship",
        "evidence",
        "importance",
        "confidence",
    ),
    "evidence_first": (
        "topic",
        "task",
        "polarity",
        "evidence",
        "intent",
        "person",
        "event",
        "time",
        "relationship",
        "importance",
        "confidence",
    ),
}


class RankingRequest(CandidateRequest):
    subject_id: str | None = Field(default=None, min_length=1, max_length=256)
    intent: Literal["auto", "current", "historical", "person", "event", "time", "relationship"] = (
        "auto"
    )
    strategy: Literal["lexicographic", "intent_first", "evidence_first"] = "lexicographic"


class RankingView(CandidateView):
    def __init__(self, *args, episode_ids=()):
        super().__init__(*args)
        self.episode_ids = frozenset(episode_ids)
        self.link_rows = {}

    def visible(self, identifier):
        row = self.memory(identifier)
        if (
            row is None
            or row["owner"] != self.owner
            or row["origin_scope"] != self.scope
            or row["scope"] not in (self.scope, "@shared")
        ):
            return False
        return bool(self.allowed(row, self.head(identifier)))

    def authorized_link_rows(self, endpoint):
        rows = self.all_link_rows(endpoint)
        if not self.episode_ids:
            return rows
        from .memory_episode_links import _entry

        result = []
        for row in rows:
            link = _entry(self, row[0])
            if link is None:
                result.append(row)  # Preserve the original unknown/gap handling.
                continue
            if link["episode_id"] not in self.episode_ids:
                continue
            if link["status"] != "confirmed" and any(
                other
                and other["status"] == "confirmed"
                and other["episode_id"] not in self.episode_ids
                for candidate in self.all_link_rows(link["memory_id"])
                if (other := _entry(self, candidate[0]))
            ):
                # A discovery hint for B must not import evidence explicitly
                # bound to A into B's view. This changes neither stored links
                # nor their truth/permissions; it limits the requested domain.
                continue
            result.append(row)
        return result

    def all_link_rows(self, endpoint):
        if endpoint in self.link_rows:
            return self.link_rows[endpoint]
        # CROSS JOIN keeps the source_id primary-key seek outermost. The old
        # join can be reordered into a full owner-memory scan for every item.
        rows = self.conn.execute(
            """SELECT m.id FROM memory_links l CROSS JOIN memories m
            ON m.id=l.derived_id WHERE l.source_id=? AND m.owner=?
            AND m.origin_scope=? AND m.kind='context' AND m.key LIKE 'episode-link:%'
            AND nianqing_candidate_visible(m.id)
            ORDER BY m.updated_at DESC,m.id LIMIT 65""",
            (endpoint, self.owner, self.scope),
        ).fetchall()
        if self.episode_ids and len(rows) > 64:
            self.budget.exhausted = True
            raise Exhausted
        self.link_rows[endpoint] = rows
        return rows


def time_route(view, spec, route, scoped, args):
    from .memory_episodes import _when

    precision = _when(spec.since or spec.until)[1]
    route(
        "time",
        """WITH known AS MATERIALIZED (
        SELECT r.* FROM memory_revisions r WHERE r.owner_snapshot=?
        AND r.origin_scope_snapshot=? AND r.scope_at_capture IN (?, '@shared')
        AND r.event_time_precision=? AND r.event_time_basis IN ('reported','observed')
        AND r.status='current'), timed AS MATERIALIZED (
        SELECT r.id AS revision_id,r.memory_id,
        CASE WHEN r.event_time_precision='day' THEN COALESCE(
          CASE WHEN p.writer='memory.episode_step' AND json_valid(r.content)
            THEN json_extract(r.content,'$.when') END,substr(r.event_time_start,1,10))
          ELSE r.event_time_start END AS at FROM known r
        JOIN memory_revision_provenance p ON p.revision_id=r.id),
        chosen AS MATERIALIZED (SELECT * FROM timed WHERE at IS NOT NULL
          AND (? IS NULL OR julianday(at)>=julianday(?))
          AND (? IS NULL OR julianday(at)<=julianday(?)))
        SELECT m.id FROM chosen c CROSS JOIN memories m ON m.id=c.memory_id
        JOIN memory_v2_meta v ON v.memory_id=m.id AND v.current_revision_id=c.revision_id
        WHERE """
        + scoped
        + """ AND nianqing_candidate_visible(m.id)
        AND nianqing_candidate_time(m.id,?) IS NOT NULL
        AND (? IS NULL OR nianqing_candidate_time(m.id,?)>=?)
        AND (? IS NULL OR nianqing_candidate_time(m.id,?)<=?)
        ORDER BY nianqing_candidate_time(m.id,?),m.id""",
        (
            view.owner,
            view.scope,
            view.scope,
            precision,
            spec.since,
            spec.since,
            spec.until,
            spec.until,
            *args,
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


class Ranker:
    def __init__(self, view, spec):
        self.view, self.spec = view, spec
        self.query = query_terms(spec)
        self.intent = spec.intent
        if self.intent == "auto":
            self.intent = (
                "historical"
                if spec.include_history and re.search(r"以前|过去|之前|历史|原先|当时", spec.query)
                else "event"
                if spec.episode_ids
                else "time"
                if spec.since or spec.until
                else "relationship"
                if re.search(r"关系|相处|合作|帮助|信任|朋友", spec.query)
                else "person"
                if spec.person_id or spec.subject_id
                else "current"
            )
        self.explanations = {}
        self.social = None
        if view.settings is not None:
            from .dialogue_auxiliary import _Read

            self.social = _Read(view.conn, view.owner, view.scope, view.settings)

    def people(self, revision):
        return [
            r[0]
            for r in self.view.conn.execute(
                """SELECT DISTINCT a.target_person FROM memory_associations a
            JOIN persons p ON p.id=a.target_person WHERE a.source_revision=?
            AND a.relation_type='about_person' AND a.status='active'
            AND a.evidence_revision=? ORDER BY a.target_person LIMIT 17""",
                (revision["id"], revision["id"]),
            )
        ]

    def importance(self, row, revision):
        # Kind/class is only a weak, disclosed prior; it never admits a result.
        value, basis = (
            int(row["kind"] in {"recent_event", "self_experience", "relationship"}),
            "kind_prior",
        )
        meta = self.view.conn.execute(
            "SELECT primary_class FROM memory_v2_meta WHERE memory_id=?", (row["id"],)
        ).fetchone()
        if meta and meta[0] == "core_event":
            value, basis = max(value, 1), "declared_class_weak_prior"
        if self.social is not None and revision["id"] == self.view.head(row["id"])["id"]:
            social = self.view.conn.execute(
                """SELECT * FROM social_events WHERE memory_id=? AND actor=?
                AND scope=? AND event_id=? AND active=1""",
                (row["id"], self.view.owner, self.view.scope, revision["source_event"]),
            ).fetchone()  # event_id is UNIQUE; no pre-ACL LIMIT or broad state scan.
            if social is not None:
                from .dialogue_auxiliary import InvalidAuxiliary, UnavailableAuxiliary

                try:
                    self.social.social_row(social)
                    value, basis = (
                        max(value, int(social["importance"] * 4)),
                        "verified_social_event",
                    )
                except (InvalidAuxiliary, UnavailableAuxiliary, ValueError):
                    pass  # No guessed state when auxiliary evidence is unknown.
        return value, basis

    def features(self, item):
        self.view.budget.check()
        row, revision = self.view.memory(item["memory_id"]), self.view.revision(item["revision_id"])
        if row is None or revision is None:
            return None
        historical = not item["is_current"]
        if item["status"] == "invalidated" or (
            historical and (not self.spec.include_history or self.intent == "current")
        ):
            return None
        # Use the actual authorized historical revision for matching, never its
        # current row's replacement content. Historical output stays metadata-only.
        match_row = {**dict(row), "content": revision["content"]}
        relevance = assess(self.query, match_row)
        people = self.people(revision)
        if len(people) > 16:
            return None  # Unresolved identity fan-out is not a guessed match.
        subject = self.spec.subject_id
        if subject and subject != self.view.owner and subject not in people:
            return None
        confirmed = set(item["episode_ids"])
        possible = set(item["possible_episode_ids"])
        chosen = set(self.spec.episode_ids)
        event = 2 if chosen & confirmed else 1 if chosen & possible else 0
        person = (
            2 if subject in people else 1 if self.spec.person_id and row["kind"] == "person" else 0
        )
        if subject == self.view.owner and row["kind"] == "person":
            person = max(person, 1)
        time = int(
            bool((self.spec.since or self.spec.until) and "time" in item["relevance_sources"])
        )
        structured = bool(event or person or time)
        has_topic = bool(
            self.query.topics or self.query.literals or self.query.slots or self.query.category
        )
        # A structured selector is not permission to ignore a supplied topic.
        contextual = bool(event or (person and self.intent == "relationship"))
        if has_topic and relevance.level != "explicit" and not contextual:
            return None
        if not has_topic and not structured:
            return None
        if chosen and not event:
            return None
        if (self.spec.since or self.spec.until) and not time:
            return None
        topic = (
            3 if relevance.basis == "literal_name" else 2 if relevance.level == "explicit" else 0
        )
        if self.intent == "historical":
            intent = 3 if historical and item["status"] == "historical" else 1
        elif self.intent == "event":
            intent = {
                "conflict": 3,
                "correction": 3,
                "progress": 2,
                "membership": 1,
                "background": 0,
            }[item["role"]]
            # The event ID provides membership, while the question asks for a
            # particular phase. This changes relevance only, never event truth.
            try:
                from .memory_episodes import STEP_WRITER, Step

                step = (
                    Step.model_validate_json(revision["content"])
                    if revision["writer"] == STEP_WRITER
                    else None
                )
                if step and re.search(r"结果|成绩|结束|完成", self.spec.query):
                    intent += 2 * int(step.kind in {"result", "end"})
            except ValueError:
                pass
        elif self.intent == "relationship":
            intent = 3 if row["kind"] == "relationship" else 1
        elif self.intent == "person":
            intent = person
        elif self.intent == "time":
            intent = time
        else:
            intent = (
                3 if item["fact_eligible"] else 2 if item["status"] == "background_event" else 1
            )
        evidence = {
            "system_observation": 4,
            "user_direct": 3,
            "third_party": 1,
            "ai_inference": 0,
            "unconfirmed": 0,
        }.get(item["source_kind"], 0)
        if item["pending"] or item["epistemic"] == "inferred" or item["conflict"] or item["gap"]:
            evidence = min(evidence, 1)
        importance, importance_basis = self.importance(row, revision)
        features = {
            "topic": topic,
            "task": min(
                3,
                sum(
                    cue in self.spec.query and cue in semantic_text(match_row)
                    for cue in (
                        "承诺",
                        "安全",
                        "带",
                        "帮助",
                        "合作",
                        "修复",
                        "成绩",
                        "职业",
                        "校准",
                        "清洁",
                    )
                ),
            ),
            "polarity": int(
                bool(re.search(r"不|没|未", self.spec.query))
                or not any(
                    re.search(
                        r"(?:没有|未曾|从未|没)(?:参加|参与|进行|安排)?" + re.escape(part),
                        semantic_text(match_row),
                    )
                    for _, parts in self.query.topics
                    for part in parts
                    if len(part) >= 2
                )
            ),
            "intent": intent,
            "person": person,
            "event": event,
            "time": time,
            "relationship": int(row["kind"] == "relationship" and bool(person)),
            "evidence": evidence,
            "importance": importance,
            "confidence": item["confidence"],
        }
        return {
            "memory_id": item["memory_id"],
            "revision_id": item["revision_id"],
            "features": features,
            "relevance": {
                "level": "explicit" if relevance.level == "explicit" else "structured",
                "basis": relevance.basis if relevance.level == "explicit" else "verified_selector",
            },
            "subject_ids": people,
            "temporal": {
                "state": item["status"],
                "event_time": item["event_time"],
                "valid_from": revision["valid_from"],
                "valid_to": revision["valid_to"],
                "asserted_at": revision["asserted_at"],
            },
            "importance_basis": importance_basis,
            "truth_probability": None,
            "evidence_qualifier": "self_report_not_independent_verification"
            if item["source_kind"] == "user_direct"
            else item["source_kind"],
        }

    def select(self, items):
        accepted = []
        for item in items:
            explanation = self.features(item)
            if explanation is not None:
                accepted.append(item)
                self.explanations[(item["memory_id"], item["revision_id"])] = explanation
        fields = PROFILES[self.spec.strategy]
        accepted.sort(
            key=lambda item: (
                *(
                    -self.explanations[(item["memory_id"], item["revision_id"])]["features"][field]
                    for field in fields
                ),
                item["memory_id"],
                item["revision_id"],
            )
        )
        # One version is one candidate. Multiple routes or repeated statements
        # never create extra votes; event evidence remains a complete C3 view.
        return accepted


def search(store, owner, scope, query, request_event, run_id, **options):
    from .memory_candidates import search as candidates

    spec = RankingRequest(query=query, **options)
    candidate_options = {k: getattr(spec, k) for k in CandidateRequest.model_fields if k != "query"}
    return candidates(
        store, owner, scope, query, request_event, run_id, _ranking=spec, **candidate_options
    )
