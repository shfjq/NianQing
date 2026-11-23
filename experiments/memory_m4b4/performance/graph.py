"""Expand a real-service synthetic template; fixture_bulk, not business writes.

Preserves complete graph snapshots, including true admission decisions. IDs and
embedded references are remapped, special hashed keys/tokens rebuilt. Production
writers, classifications, ACLs, SQL, triggers and schema are unchanged.
"""

from __future__ import annotations

import hashlib
import json
import re

TABLES = (
    "events",
    "memories",
    "memory_revisions",
    "memory_revision_provenance",
    "memory_links",
    "memory_associations",
    "memory_write_receipts",
    "memory_turn_receipts",
    "audit",
    "dialogue",
    "dialogue_read_receipts",
    "dialogue_memory_reads",
    "dialogue_history_reads",
)


def snapshot(repo):
    with repo.store._connect() as conn:
        data = {
            table: [dict(row) for row in conn.execute(f"SELECT * FROM {table}")] for table in TABLES
        }
        data["memory_v2_meta"] = [dict(row) for row in conn.execute("SELECT * FROM memory_v2_meta")]
    return data


def mapper(data, block):
    # Every UUID token, including deleted/tombstone/embedded JSON references,
    # receives one deterministic remapping. Named source/request IDs map too.
    events = {row["id"] for row in data["events"]}
    named = r"(?:benchmark-request-\d{6}|m3b-scale-source-\d{6}|m4b4-source-\d{7}(?:-update)?|m4b4-observe-[0-9a-f]{32})"
    assert all(re.fullmatch(named, item) or re.fullmatch(r"[0-9a-f]{32}", item) for item in events)
    pattern = re.compile(r"\b[0-9a-f]{32}\b|" + named)
    cache = {}

    def identifier(value):
        if value not in cache:
            cache[value] = hashlib.sha256(f"m4b4-block-{block}:{value}".encode()).hexdigest()[:32]
        return cache[value]

    def value(item):
        return (
            pattern.sub(lambda match: identifier(match.group()), item)
            if isinstance(item, str)
            else item
        )

    return value, identifier


def expand(repo, metadata, target, progress=None):
    from nianqing.memory import tokenize
    from nianqing.memory_episode_links import _key

    data = snapshot(repo)
    template_size = len(data["memories"])
    assert data["dialogue"], "Template must retain actual dialogue receipts"
    metadata["structured"][0]["dialogue_event"] = data["dialogue"][-1]["event_id"]
    copies = (target // template_size) - 1
    if target % template_size:
        raise ValueError("Scale must be a whole number of complete template graphs")
    samples = []
    for block in range(1, copies + 1):
        value, identifier = mapper(data, block)
        with repo.store._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("PRAGMA defer_foreign_keys=ON")
            for table in TABLES:
                for original in data[table]:
                    row = {key: value(item) for key, item in original.items()}
                    if table == "events":
                        row["run_id"] = original["run_id"]
                    if table == "audit":
                        row.pop("id")
                    if table == "memories":
                        # Fixed owner/scope keep a nontrivial broad authorized
                        # matching fraction; ordinary slots need distinct keys.
                        if row["key"].startswith("episode-link:"):
                            payload = json.loads(row["content"])
                            row["key"] = _key(
                                payload["episode_revision_id"], payload["source_revision_id"]
                            )
                        elif row["key"].startswith("summary:"):
                            sources = sorted(
                                value(mid)
                                for mid in original["evidence"]
                                .removeprefix("derived_from:")
                                .split(",")
                            )
                            row["key"] = (
                                "summary:"
                                + hashlib.sha256(json.dumps(sources).encode()).hexdigest()
                            )
                        else:
                            row["key"] += f":fixture{block}"
                        row["tokens"] = (
                            tokenize(row["content"])
                            if row["content"] != original["content"]
                            else original["tokens"]
                        )
                    cols = ",".join(row)
                    conn.execute(
                        f"INSERT INTO {table}({cols}) VALUES({','.join('?' for _ in row)})",
                        tuple(row.values()),
                    )
            # INSERT trigger created NULL/untracked meta. Restore exact cloned
            # snapshots only after all revisions exist; this avoids head UPDATE
            # of memories and its O(N) legacy FTS deletion trigger.
            for original in data["memory_v2_meta"]:
                row = {key: value(item) for key, item in original.items()}
                conn.execute(
                    "UPDATE memory_v2_meta SET current_revision_id=?,primary_class=?,capture_state=?,metadata_version=? WHERE memory_id=?",
                    (
                        row["current_revision_id"],
                        row["primary_class"],
                        row["capture_state"],
                        row["metadata_version"],
                        row["memory_id"],
                    ),
                )
        if block in {1, copies // 2, copies}:
            samples.append(
                {
                    "block": block,
                    **{key: value(item) for key, item in metadata["structured"][0].items()},
                }
            )
        if progress and (block % 10 == 0 or block == copies):
            progress(
                {
                    "phase": "fixture_bulk_graph",
                    "blocks_completed": block + 1,
                    "memories": (block + 1) * template_size,
                }
            )
    metadata["fixture_bulk"] = {
        "template_memories": template_size,
        "graph_copies": copies,
        "service_generated_template_only": True,
        "sample_graphs": samples,
        "meaning": "Graph snapshots copied from actual service outputs, not repeated production business writes or independent user evidence",
    }
    metadata["size"] = target
    return metadata
