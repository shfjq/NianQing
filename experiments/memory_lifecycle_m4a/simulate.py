"""A declared five-year synthetic schedule; no fabricated real-life experiences."""

import copy
import json
import time
from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

from model import CLASSES, Item, Ref, World

FIXTURE = Path(__file__).with_name("fixtures.json")


def run():
    fixture = json.loads(FIXTURE.read_text())
    anchor = datetime.fromisoformat(fixture["utc_anchor"])
    horizons = fixture["horizon_days"]
    offline = fixture["offline_ranges_inclusive"]
    world = World()
    history, supplied, jobs = [], [], []
    duplicate_events = 0

    def observe(item):
        supplied.append(item)
        return world.observe(item)

    # Pins and raw facts are symbolic, manually asserted synthetic examples.
    pinned = [
        Item(Ref("important_person", "v1"), category="relational", flags=("important_person",)),
        Item(Ref("promise", "v1"), category="relational", flags=("commitment_open",)),
        Item(Ref("core", "v1"), category="core_event"),
        Item(Ref("persona", "v1"), category="self_persona", flags=("identity_core",)),
        Item(Ref("voice_refusal", "v1"), category="procedural", flags=("safety_policy",)),
        Item(Ref("current_fact", "v1"), category="semantic", flags=("current_fact",)),
    ]
    for index, item in enumerate(pinned):
        observe(
            replace(item, source_event=f"pinned_event:{index}", origin=f"pinned_origin:{index}")
        )
    roots = []
    for day in range(max(horizons) + 1):
        is_offline = any(start <= day <= end for start, end in offline)
        if not is_offline:
            if day % 7 == 0:
                for index, category in enumerate(CLASSES):
                    owner, scope = (
                        ("person:b", "group:1")
                        if index == 1 and day % 14 == 0
                        else ("person:a", "private:a")
                    )
                    i = Item(
                        Ref(f"raw:{day}:{category}", "v1"),
                        owner=owner,
                        scope=scope,
                        subject=owner,
                        category=category,
                        proposition=f"topic:{category}",
                        value=f"symbolic_sample:{day}",
                        source_event=f"event:{day}:{index}",
                        origin=f"origin:{day}:{index}",
                        occurred_day=day,
                        recorded_day=day,
                        episode_id=f"explicit_distinct_event:{day}:{index}",
                    )
                    observe(i)
                    duplicate_events += int(not world.observe(i))
            if day in (0, 7, 14, 21):
                i = Item(
                    Ref(f"interaction:{day}", "v1"),
                    source_event=f"interaction_event:{day}",
                    origin=f"independent_original:{day}",
                    occurred_day=day,
                    recorded_day=day,
                )
                roots.append(i.ref)
                observe(i)
            if day in (21, 365, 730, 1095, 1825):
                # No inferred new interactions between runs: use the same real
                # fixture observations and an explicit online job occurrence.
                p = world.prepare(
                    f"synthetic_job:{day}", roots, "person:a", "private:a", asof_day=day
                )
                result = world.apply(p)
                before = world.snapshot()
                world.apply(p)
                assert world.snapshot() == before
                jobs.append(
                    {"day": day, "result": result.memory_id, "phase": world.items[result].phase}
                )
        if day in horizons:
            before = world.snapshot()
            policies = {}
            for multiplier in fixture["policy_multipliers"]:
                decisions = [
                    world.attention(ref, asof_day=day, multiplier=multiplier) for ref in world.items
                ]
                counts = Counter(d.attention for d in decisions)
                policies[str(multiplier)] = dict(sorted(counts.items()))
            assert before == world.snapshot()
            assert all(
                world.attention(i.ref, asof_day=day).attention == "protected" for i in pinned
            )
            assert world.external_operations == 0 and not any(world.state_effects.values())
            # A simulated record appears only on its explicitly supplied online
            # day. Never turn elapsed time into source events or social effects.
            assert not any(
                start <= i.recorded_day <= end for i in supplied for start, end in offline
            )
            immutable = all(world.items[i.ref] == i for i in supplied)
            assert immutable
            history.append(
                {
                    "day": day,
                    "known_utc_instant": (anchor + timedelta(days=day)).isoformat(),
                    "supplied_source_records": len(supplied),
                    "all_records_including_history": len(world.items),
                    "current_heads": len(world.heads),
                    "derived_versions": len(world.items) - len(supplied),
                    "unique_original_lineages": len(
                        {(i.owner, i.scope, i.origin) for i in supplied}
                    ),
                    "duplicate_event_submissions_ignored": duplicate_events,
                    "attention_by_policy_multiplier": policies,
                    "raw_records_unchanged": immutable,
                    "state_effects": dict(world.state_effects),
                    "offline_experiences_created": 0,
                    "external_operations": 0,
                    "serialized_fixture_bytes": len(json.dumps(world.snapshot()).encode()),
                }
            )
    # Snapshot/restore here is an isolated model copy, not production activation.
    snap = copy.deepcopy(world.snapshot())
    restored = World.restore_quarantined(snap, latest_revocations=set())
    assert len(restored.items) == len(world.items) and restored.quarantined
    return {
        "synthetic_only": True,
        "elapsed_years_actually_observed": 0,
        "policy_calibrated": False,
        "snapshots": history,
        "online_jobs": jobs,
        "synthetic_quarantine_restore_record_count": len(restored.items),
        "model_state_effects": world.state_effects,
        "limitation": "Archival reduces active recall, not total lawful storage. No hard storage bound or real-world semantic validity is proved.",
    }


if __name__ == "__main__":
    started = time.perf_counter()
    report = run()
    report["elapsed_seconds"] = time.perf_counter() - started
    print(json.dumps(report, ensure_ascii=False, indent=2))
