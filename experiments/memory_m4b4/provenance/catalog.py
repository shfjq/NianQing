"""Read-only source audit; does not import or initialize production code.

Enumerates literal/dynamic SQLite call sites and filesystem/provider boundaries.
It is a source map, not proof that arbitrary plugins or all runtime paths are safe.
"""

import argparse
import ast
import csv
import hashlib
import json
import re
from pathlib import Path

# source, exact-revision contract, permissions, deletion/recovery, tests, remaining risk
PROFILES = {
    "memory": (
        "event/user statement; captured source_kind is server classified",
        "controlled writers capture head; summarize freezes source revisions",
        "owner/current scope or explicit shared; context/epoch; management source gates",
        "bounded dependency_impact + journal + purge + queued invalidation; quarantine replay",
        "test_memory_versions.py;test_privacy_closure_boundaries.py;test_m4b4_provenance.py",
        "summary input gate weaker than RecallView; old unknown receipts; bounded closure",
    ),
    "memory_versions": (
        "writer-supplied trusted source family; raw SQL marked untracked",
        "immutable memory_revisions + provenance; before_update exact snapshot",
        "caller transaction; not an independent ACL authority",
        "FK/trigger deletion with root; raw changes invalidate head",
        "test_memory_versions.py;test_memory_versions_migration.py",
        "cannot prove arbitrary caller semantics or reconstruct lost history",
    ),
    "persona": (
        "configuration or persona_sources_v1 captured real inputs",
        "change freezes revision/source_kind/basis in same transaction; ensure is configuration",
        "owner/scope; reported/observed; source family; 3 events for evolving",
        "purge affected fields/history/receipt; same cleaner in isolated replay",
        "test_persona_sources.py;test_persona.py;test_m4b4_provenance.py",
        "legacy ID-only unknown; global field cannot be decomposed; no full state replay",
    ),
    "persona_sources": (
        "original input source_kind; no reclassification from current head",
        "persona_history.id bound exact inputs/basis/snapshot in audit",
        "RecallView and historical source/ACL validation; bounded",
        "delete receipts with affected persona history; isolated replay",
        "test_persona_sources.py",
        "receipt does not prove full generated-value semantics",
    ),
    "social": (
        "real event/canonical memory + verbatim appraisal; consent event pair",
        "mutable memory_id/event_id; no per-contribution immutable revision",
        "actor/scope/generated event; shared projection; consent chronology",
        "deactivate matching contribution/consent; no replay accumulation",
        "test_social.py;test_m4b4_provenance.py",
        "D-SOCIAL-MUTABLE; status/version integrity differs from RecallView; consent revision gap",
    ),
    "goals": (
        "completed plan event; explicit evidence IDs; empty evidence allowed for plan",
        "ID-only goal evidence; history JSON does not freeze actual input revision",
        "owner/exact goal scope; evidence owner/scope/epistemic/generated; optional caller guard",
        "purge explicit dependent goals/history; activity-specific goal invalidation; quarantine",
        "test_goals.py;test_online_activity_cleanup.py;test_m4b4_provenance.py",
        "D-GOAL-REVISION; no complete purpose/media/root/revision gate; no immutable rationale inputs",
    ),
    "activity": (
        "chat statement; trusted decision; actual internal completion event",
        "controlled memory capture; queued format2 actual read manifest",
        "runtime/run/cancel/halt/budget/cap and execution guards",
        "known tasks invalidated/redacted; recovery interrupts/expires; never replay effects",
        "test_activity_fences.py;test_queued_activity_reads.py;test_online_activity_cleanup.py",
        "multi-step summary/goal/completion not one COMMITTED operation; legacy terminal unknown",
    ),
    "qq": (
        "inbound actual observation; verified operation result; source system_observation",
        "experience/receipt captured; queued actual read revisions; receipt current operation check",
        "trusted route/policy/actor/scope/run/cap; final before dispatch",
        "cancel/redact known dependencies; late receipt guard; unknown result no automatic retry",
        "test_qq_social.py;test_queued_reads.py;test_online_activity_cleanup.py",
        "API accepted is not delivered/read; platform already received content outside local erase",
    ),
    "qq_ledger": (
        "inbound platform metadata; actual operation outcome; contact/request state",
        "operation identity plus format2 cap; contact/request state is mutable metadata",
        "storage primitive; production settings/policy guard required",
        "queued purge/redaction; running becomes unknown on recovery; no resend",
        "test_queued_reads.py;test_qq_social.py",
        "direct primitive is not an authorized sender; external platform and contact privacy lifecycle partial",
    ),
    "dialogue_reads": (
        "actual submitted context; unknown coverage explicit",
        "memory/revision/source/role/history/aux/context_v1 immutable receipt",
        "exact owner/scope/projection/context manifest; caller reply transaction",
        "D2 affected turn/reads cleanup; Schema9 quarantine inspect",
        "test_dialogue_reads.py;test_dialogue_read_recovery.py",
        "missing/legacy/partial receipts not upgraded; metadata remains private",
    ),
    "dialogue_auxiliary": (
        "persona/social/consent/goals actually rendered to context",
        "exact current read manifest; persona original write proof; goals/social historical write basis partial",
        "bounded owner/scope/current source/media/source-type validation",
        "D2 manifest/turn invalidation and isolated residual scan",
        "test_dialogue_auxiliary.py;test_persona_sources.py",
        "snapshot proves current read, not actual input of an older mutable state writer",
    ),
    "queued_reads": (
        "server-frozen actual contexts/evidence; never model-claimed sources",
        "format2 exact reads/history/aux/context_v1 plus full outgoing association guards",
        "per-context validation; owner/scope/policy/epoch/current source; bounds",
        "refs/invalidate; root closure redacts; isolated replay reads refs",
        "test_m4b3_queued_context.py;test_queued_activity_reads.py;test_queued_voice_reads.py",
        "format1 contextual rejected; pure association revocation not always proactive task cancellation",
    ),
    "storage": (
        "runtime/event/configuration/audit; managed SQLite snapshot",
        "schema/instance/journal binding; event uniqueness; not semantic revision evidence",
        "application filesystem and caller authority; startup journal checks",
        "journal startup fail closed; managed backup registration in recovery; no external erase",
        "integration/test_astrbot.py;test_privacy_reconciliation.py;test_safe_recovery.py",
        "backup bytes remain; startup is not independent freshness proof; logs/config lifecycle distinct",
    ),
    "timeline": (
        "actual UTC/runtime/recovery status; no invented offline events",
        "run identity and recoveries uniqueness; not memory revision inputs",
        "runtime ownership and current transaction",
        "interrupt/expire/pause; no social/goal progress replay",
        "test_timeline.py;test_activity_fences.py",
        "system history metadata not covered as arbitrary memory-root provenance",
    ),
    "tools": (
        "registered binding; actual tool request/result; fixed audit outcomes",
        "tool_call ID/run/permissions; no universal returned-data revision manifest",
        "allowlist/purpose/actor/scope/runtime/budget/final permission gate",
        "local tool_calls outcomes; provider/native side effects cannot be undone by memory deletion",
        "test_tools.py;test_media_source_access.py",
        "arbitrary registered/native third-party writer and provider retention unverifiable",
    ),
}

MEDIA = (
    "media hash/provider/event with ai_inference; control preference is user_direct",
    "captured memory revision/privacy_caps; TTS artifact hash/metadata not a full lifecycle receipt",
    "destination/purpose/local-cloud policy; current input and final handoff checks",
    "known SQL derivatives cleared; normal owned temporary cleanup; no provider/host shared-file erase",
    "test_media_source_access.py;test_speech.py;test_audio.py;test_tts.py;test_queued_voice_reads.py",
    "crash leftovers; Provider retention/shared output ownership; configuration revocation not all journaled",
)
EVIDENCE = (
    "trusted request/run and original source family; AI inferred containers remain inferred",
    "exact memory revisions + typed associations + operation receipts; no association revision ID",
    "EvidenceView/RecallView owner/scope/source/media and source status",
    "typed/hard dependency closure; root/version/association cleanup; known quarantine replay",
    "test_claim_evidence.py;test_episode_links.py;test_memory_candidates.py;test_memory_context.py",
    "typed semantic relation is not automatically hard deletion edge; legacy/unknown not reconstructed",
)
PRIVACY = (
    "trusted journal intent/opaque IDs/action and bound online proof; not new knowledge",
    "ledger sequence/hash/identity + SQLite exact proof; Schema8/9 only",
    "trusted latest checkpoint; same writer transaction; bounded/reject unknown",
    "pending exact reconciliation; isolated replay/inspect/seal; activation disabled",
    "test_privacy_journal.py;test_privacy_reconciliation.py;test_recovery_privacy_audit.py;test_recovery_preflight.py",
    "all_writers_verified=False/media_files_scanned=False; whole DB+journal rollback freshness unproved",
)
READS = (
    "authorized current or historical evidence; inherited original source family",
    "exact heads/source revisions/associations; context_v1 frozen refs where enabled",
    "owner/scope/source/media/history validators and budgets; defaults disabled for fusion/rank/compact",
    "no independent knowledge DB; transient projection invalidated/revalidated; D2 consumed receipts",
    "test_history_validation.py;test_memory_context.py;test_memory_fusion.py;test_memory_ranking_semantics.py",
    "cache/RAM/OS artifacts not byte-erased; bounded query coverage is not open-world completeness",
)

OWNER_SCOPE = {
    "memory": "owner/scope arguments; memories.owner/scope/origin_scope; version owner_snapshot/scope_at_capture",
    "persona": "global singleton persona; change proof owner/scope; configuration has no personal event owner",
    "persona_sources": "receipt owner/scope + each original input origin_scope; singleton field is global",
    "social": "social_events.actor/scope; canonical memory owner/origin_scope; optional global admin aggregate",
    "goals": "goals.owner/exact scope; evidence same owner and scope or @shared; no goal cross-scope sharing",
    "activity": "activities.owner/scope and runtime_state.run_id; goal owner/scope; per-task input cap",
    "qq": "trusted route actor/scope/platform_id/self_id/user_id/group_id; event origin scene",
    "qq_ledger": "actor/scope plus platform_id/self_id/user_id/group_id; mutable contact/request metadata",
    "storage": "events.actor/scope + run_id; global configuration/runtime and audit with category-specific binding",
    "timeline": "global runtime run_id/recoveries; explicit owner/scope of each paused goal",
    "tools": "tool_call actor/scope/event_id/run_id and registered purpose/side-effect permission",
}

SEMANTIC_ENDPOINTS = {
    "main": {"initialize", "qq_input", "chat", "_reply", "_generate_social"},
    "appraisal": {"rule_appraise", "validate_proposal"},
    "memory_changes": {"classify_change", "controlled_drafts"},
    "memory_event_progress": {"build_progress"},
    "memory_relevance": {"analyse", "semantic_text", "assess"},
    "context_codec": {"encode", "decode"},
    "config": {"system_prompt", "resolve_data_path"},
    "communication": {
        "namespaced",
        "exact_subject",
        "exact_scene",
        "exact_target",
        "source_boundary",
        "scoped",
        "no_false_delivery",
    },
    "memory_context": {"assemble", "_document", "_fact", "_event", "_history"},
    "memory_fusion": {"assemble", "projection", "evidence_bindings"},
    "memory_ranking": {"search", "query_terms"},
}


def owner_scope(module):
    if module in OWNER_SCOPE:
        return OWNER_SCOPE[module]
    if (
        module.startswith("privacy_")
        or module.startswith("recovery")
        or module == "dependency_impact"
    ):
        return "journal ledger_id + explicit target owner/IDs; candidate bound to registered DB; no global erase claim"
    return "explicit owner/actor and current scope; original source scope and snapshot ACL remain authoritative"


def profile(module):
    if module in PROFILES:
        return PROFILES[module]
    if module == "memory_invalidation":
        return (
            "current source retirement; preserves real past experience anchors",
            "known memory links and exact state/evidence rows; no guessed source reconstruction",
            "bounded complete plan; owner mismatch/unknown evidence abort caller transaction",
            "retire stale derivatives; cancel/redact affected pending tasks; preserve deletion anchors",
            "test_memory_versions.py;test_privacy_closure_boundaries.py;test_online_activity_cleanup.py",
            "normal retirement is not privacy erase; legacy JSON evidence scan is bounded",
        )
    if module == "memory_v2":
        return (
            "migration captures existing current snapshot only; original source family unknown",
            "legacy_current_snapshot with unknown time; raw SQL trigger marks untracked or invalidated",
            "caller migration transaction; stable owner/origin scope; no invented historical grant",
            "FK/trigger cleanup; startup integrity check; old backups remain independent copies",
            "test_memory_v2_migration.py;test_memory_versions_migration.py",
            "migration capture cannot prove original lost input or past versions; no schema change in M4-B4",
        )
    if module in {"appraisal", "memory_changes"}:
        return (
            "verbatim statement or explicitly bounded model proposal; user_direct/third_party/ai uncertainty classification",
            "pure classifier; no independent durable revision or truth certificate",
            "downstream writer must enforce actor/scope/evidence and source family",
            "no persistent state owned here; derived effects follow actual writer cleanup",
            "test_appraisal.py;test_memory_change_rules.py;test_social.py",
            "classification is heuristic; repetition is not independent evidence or confidence gain",
        )
    if module == "config":
        return (
            "administrator configuration; never personal experience",
            "current Settings and settings hash; no memory source revision",
            "management/configuration authority and local filesystem ownership",
            "configuration changes are not all memory-ID journal entries; host config copies remain",
            "integration/test_astrbot.py;test_communication.py",
            "all host/config backups and permission revocation lifecycle are not memory-root erase coverage",
        )
    if module in {"communication", "host_bridge", "qq_port", "qq_adapter"}:
        return (
            "trusted framework/platform subject/scene/account/target and actual transport result; no independent cognition",
            "immutable route/operation identity and exact source fields; knowledge revisions belong to downstream services",
            "identity/type/scene binding plus production policy and final before_dispatch guard; type validation alone grants nothing",
            "local effects through original operation ledger; platform/provider/host copies remain outside local erase",
            "test_communication.py;integration/test_ingress_astrbot.py;integration/test_record_port_astrbot.py",
            "third-party port internals/remote storage unknown; API acceptance is not external delivery/read",
        )
    if module in {"context_codec", "memory_relevance"}:
        return (
            "caller-supplied structured context or lexical query/row; no new source event",
            "pure encoding/decoding/scoring preserves supplied refs; does not independently validate a revision",
            "caller must perform source/owner/scope/current-head validation; codec/score is not an authorization token",
            "no durable store owned here; actual consumed projection belongs in D2/queue receipt",
            "test_memory_context.py;test_memory_relevance.py;test_memory_fusion.py",
            "serialization or score never proves factual truth, independent evidence, or current permission",
        )
    if module == "emotes":
        return (
            "explicitly authorized resource manifest source/license/tags/hash/actors/scopes; not inferred personal facts",
            "exact manifest entry and SHA256 artifact; not a memory revision",
            "bounded manifest/resource roots, actor/scope, symlink/path/hash/format checks",
            "read-only catalog; file ownership stays with authorized resource collection; no automatic memory-root erase",
            "test_emotes.py;integration/test_emote_astrbot.py",
            "external resource ownership/copies/manifest backups require their own lifecycle; tags cannot become personal knowledge",
        )
    if module in {
        "vision",
        "speech",
        "tts",
        "voice_choice",
        "voice_send",
        "media_provenance",
        "images",
        "audio",
        "emotes",
        "emote_send",
        "onebot_record",
    }:
        return MEDIA
    if (
        module.startswith("privacy_")
        or module.startswith("recovery")
        or module == "dependency_impact"
    ):
        return PRIVACY
    if module in {
        "memory_claims",
        "memory_evidence",
        "memory_support",
        "memory_episodes",
        "memory_episode_links",
    }:
        return EVIDENCE
    return READS


class Scanner(ast.NodeVisitor):
    def __init__(self, path):
        self.path, self.stack, self.rows = path, [], {}

    def visit_ClassDef(self, node):
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    def visit_FunctionDef(self, node):
        self.stack.append(node.name)
        self.rows[(".".join(self.stack), node.lineno)] = dict(sql=[], boundaries=[])
        self.generic_visit(node)
        self.stack.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Call(self, node):
        name = ast.unparse(node.func)
        key = next((k for k in reversed(self.rows) if k[0] == ".".join(self.stack)), None)
        if key is not None:
            if name.rsplit(".", 1)[-1] in {"execute", "executemany", "executescript"} and node.args:
                argument = node.args[0]
                literal = " ".join(
                    n.value
                    for n in ast.walk(argument)
                    if isinstance(n, ast.Constant) and isinstance(n.value, str)
                )
                operations = sorted(
                    set(
                        re.findall(
                            r"\b(SELECT|INSERT|UPDATE|DELETE|CREATE|PRAGMA|BEGIN)\b", literal, re.I
                        )
                    )
                )
                tables = sorted(
                    set(
                        re.findall(
                            r"\b(?:FROM|JOIN|UPDATE|INTO|TABLE)\s+([a-z_][a-z_0-9]*)", literal, re.I
                        )
                    )
                )
                # Adapter execute calls have no SQL keywords and remain boundary records.
                if (
                    operations
                    or name.rsplit(".", 1)[-1] in {"executemany", "executescript"}
                    or name.startswith(
                        ("conn.", "current.", "candidate_conn.", "lookup.", "self.conn.")
                    )
                ):
                    self.rows[key]["sql"].append(
                        dict(
                            line=node.lineno,
                            operations=operations,
                            tables=tables,
                            dynamic=not isinstance(argument, ast.Constant),
                        )
                    )
            if re.search(
                r"(?:read_text|read_bytes|write_text|write_bytes|unlink|replace|rename|copy2|copyfile|TemporaryDirectory|mkstemp|fsync|backup|provider|get_audio|get_text|text_chat|llm_generate|request_llm|call_action|invoke|before_dispatch|_local_bytes|_read_bounded|record_to_segment|extract_audio|extract_images|\.send|\.post|\.open|\.generate|\.transcribe|\.synthesize|\.analyze|\.execute)$",
                name,
            ) or name in {
                "session.get",
                "client.get",
                "stream.write",
                "stream.read",
                "asyncio.to_thread",
                "asyncio.create_subprocess_exec",
                "generate",
                "generate_contextual",
            }:
                item = dict(line=node.lineno, call=name)
                if name == "asyncio.to_thread" and node.args:
                    item["delegated_call"] = ast.unparse(node.args[0])
                self.rows[key]["boundaries"].append(item)
        self.generic_visit(node)


def build(root):
    files = [root / "main.py", *sorted((root / "nianqing").rglob("*.py"))]
    sources, entries, templates, wrappers, execute_sites = [], [], [], [], []
    for path in files:
        relative = str(path.relative_to(root))
        raw = path.read_bytes()
        sources.append(dict(path=relative, sha256=hashlib.sha256(raw).hexdigest()))
        tree = ast.parse(raw, filename=relative)
        scanner = Scanner(relative)
        scanner.visit(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and ast.unparse(node.func).rsplit(".", 1)[-1] in {
                "execute",
                "executemany",
                "executescript",
            }:
                execute_sites.append(
                    dict(path=relative, line=node.lineno, call=ast.unparse(node.func))
                )
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and re.search(
                    r"\b(?:SELECT\s|INSERT\s+|UPDATE\s+\w+\s+SET|DELETE\s+FROM|CREATE\s+(?:TABLE|TRIGGER))",
                    node.value,
                    re.I,
                )
            ):
                templates.append(
                    dict(
                        path=relative,
                        line=node.lineno,
                        tables=sorted(
                            set(
                                re.findall(
                                    r"\b(?:FROM|JOIN|UPDATE|INTO|TABLE)\s+([a-z_][a-z_0-9]*)",
                                    node.value,
                                    re.I,
                                )
                            )
                        ),
                    )
                )
            if isinstance(node, ast.Call) and ast.unparse(node.func) in {"budget.fetch", "scan"}:
                wrappers.append(dict(path=relative, line=node.lineno, call=ast.unparse(node.func)))
        for (function, line), details in scanner.rows.items():
            semantic = function.rsplit(".", 1)[-1] in SEMANTIC_ENDPOINTS.get(path.stem, set())
            if not details["sql"] and not details["boundaries"] and not semantic:
                continue
            module = path.stem
            source, revision, permissions, deletion, tests, risk = profile(module)
            if relative == "main.py":
                source = "framework inbound/hook/command/configuration; delegates trusted services"
                revision = "delegated exact reads/versions; framework/provider storage not fully inspectable"
                permissions = "HostBridge identity/scene; service management and route gates"
                deletion = "delegates local memory/journal/recovery; host/provider caches not automatically deleted"
                tests = "integration/test_ingress_astrbot.py;integration/test_record_port_astrbot.py;test_communication.py"
                risk = "host plugins/providers and raw framework logs outside local source proof"
            status = "partial"
            if module == "persona_sources" or (
                module == "persona" and function.endswith("._change")
            ):
                status = "implemented"
            if module in {"queued_reads", "dialogue_reads", "memory_versions"}:
                status = "implemented"
            if module in {"tools", "host_bridge", "qq_adapter"} and details["boundaries"]:
                status = (
                    "unverifiable"
                    if module == "tools" and ".register_native" in function
                    else "partial"
                )
            entries.append(
                dict(
                    id=f"D{len(entries) + 1:03d}",
                    path=relative,
                    line=line,
                    entry=function,
                    tables_or_data=";".join(
                        sorted({t for q in details["sql"] for t in q["tables"]})
                    )
                    or "projection/files/provider/transport",
                    operations=";".join(
                        sorted({o for q in details["sql"] for o in q["operations"]})
                    )
                    or ("pure input projection/classification" if semantic else "I/O boundary"),
                    sql_call_lines=";".join(str(q["line"]) for q in details["sql"]),
                    io_call_lines=";".join(str(q["line"]) for q in details["boundaries"]),
                    owner_scope=owner_scope(module),
                    source_source_kind=source,
                    exact_revision=revision,
                    permissions=permissions,
                    deletion_dependencies=deletion,
                    failure_recovery="caller-owned rollback/claim/recovery rules; inspect source map; external ACK uncertainty is not SQL rollback",
                    existing_tests=tests,
                    remaining_risk=risk,
                    status=status,
                    sql_sites=details["sql"],
                    io_boundaries=details["boundaries"],
                )
            )
    return dict(
        scope="main.py and every nianqing/**/*.py; static SQL and selected I/O boundary source map",
        caveat="Not a runtime reachability proof; dynamic SQL table names and third-party internals are unresolved, not certified",
        sources=sources,
        entries=entries,
        literal_sql_templates=templates,
        delegated_sql_wrapper_sites=wrappers,
        files_without_selected_sites=[
            s["path"] for s in sources if s["path"] not in {e["path"] for e in entries}
        ],
        dynamic_sql_without_local_keywords=[
            dict(path=e["path"], entry=e["entry"], line=s["line"])
            for e in entries
            for s in e["sql_sites"]
            if not s["operations"]
        ],
        unclassified_execute_sites=[
            s
            for s in execute_sites
            if (s["path"], s["line"])
            not in {(e["path"], q["line"]) for e in entries for q in e["sql_sites"]}
        ],
        omitted_execute_sites=[
            s
            for s in execute_sites
            if (s["path"], s["line"])
            not in {
                (e["path"], q["line"]) for e in entries for q in e["sql_sites"] + e["io_boundaries"]
            }
        ],
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path.cwd())
    options = parser.parse_args()
    report = build(options.root)
    destination = options.root / "experiments/memory_m4b4/provenance/source_scan.json"
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    rows = [
        {k: v for k, v in entry.items() if k not in {"sql_sites", "io_boundaries"}}
        for entry in report["entries"]
    ]
    with (options.root / "docs/memory-v2/M4-B4-writer-matrix.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(
        json.dumps(
            dict(
                source_files=len(report["sources"]),
                entries=len(rows),
                sql_sites=sum(len(e["sql_sites"]) for e in report["entries"]),
            )
        )
    )


if __name__ == "__main__":
    main()
