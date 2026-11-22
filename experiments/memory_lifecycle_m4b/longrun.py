"""Seeded ten-year synthetic schedule and observable symbolic quality metrics."""

import hashlib
import json
import random
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path

from experiments.memory_lifecycle_m4b.lab import Blocked, Domain, Item, Lab, Ref

SPEC = Path(__file__).with_name("spec.json")


def run():
    spec = json.loads(SPEC.read_text())
    rng = random.Random(spec["seed"])
    world = Lab()
    events = []
    observations = []
    snapshots = []
    phase_history = []
    jobs = []
    owner, scope = "person:a", "private:a"
    pinned = []

    def observe(item):
        world.observe(item)
        observations.append(item)
        events.append({"kind": "supplied_event", "day": item.recorded_day, "ref": asdict(item.ref)})

    for n, flag in enumerate(
        [
            "important_person",
            "commitment_open",
            "identity_core",
            "safety_policy",
            "verified_important",
        ]
    ):
        i = Item(
            Ref(f"pin:{n}", "v1"),
            proposition=f"pin:{n}",
            flags=(flag,),
            origin=f"pin_origin:{n}",
            source_event=f"pin_event:{n}",
        )
        observe(i)
        pinned.append(i.ref)
    archive = Item(
        Ref("archive", "v1"),
        proposition="archived_topic",
        origin="archive_origin",
        source_event="archive_event",
    )
    observe(archive)
    preference = Item(
        Ref("cats", "v1"),
        category="semantic",
        proposition="preference:cat",
        value="likes_cat",
        origin="pref_origin:0",
        source_event="pref_event:0",
        flags=("current_fact",),
    )
    observe(preference)
    duplicate_ignored = 0
    privacy_erased = 0
    checks = Counter()
    timeline = []
    for day in range(3651):
        offline = any(a <= day <= b for a, b in spec["offline_ranges"])
        if not offline:
            if day % 7 == 0:
                for n in range(rng.randint(1, 3)):
                    person = rng.choice(spec["people"])
                    who = "person:" + person
                    place = (
                        "private:" + person
                        if rng.random() < 0.75
                        else "group:" + str(rng.randrange(2))
                    )
                    category = rng.choices(
                        list(spec["category_weights"]),
                        weights=list(spec["category_weights"].values()),
                    )[0]
                    i = Item(
                        Ref(f"random:{day}:{n}", "v1"),
                        owner=who,
                        scope=place,
                        subject=who,
                        category=category,
                        proposition=f"topic:{category}:{day // 30}",
                        value="symbolic:" + str(rng.randrange(1000)),
                        source_event=f"random_event:{day}:{n}",
                        origin=f"random_origin:{day}:{n}",
                        occurred_day=day,
                        recorded_day=day,
                        episode_id=f"distinct_episode:{day}:{n}",
                    )
                    observe(i)
                    duplicate_ignored += int(not world.observe(i))
            if day in (0, 7, 14, 21, 28):
                i = Item(
                    Ref(f"interaction:{day}", "v1"),
                    proposition="communication",
                    value="positive" if day < 28 else "unconfirmed_explanation",
                    source_kind="system_observation" if day < 28 else "third_party",
                    epistemic="observed" if day < 28 else "inferred",
                    origin=f"interaction_origin:{day}",
                    source_event=f"interaction_event:{day}",
                    occurred_day=day,
                    recorded_day=day,
                )
                observe(i)
            if day in (365, 1825):
                revised = replace(
                    preference,
                    ref=Ref("cats", f"v{2 if day == 365 else 3}"),
                    value="dislikes_cat" if day == 365 else "likes_cat",
                    source_event=f"pref_event:{day}",
                    origin=f"pref_origin:{day}",
                    occurred_day=day,
                    recorded_day=day,
                )
                world.revise(revised, reason="state_change")
                observations.append(revised)
                events.append({"kind": "state_change", "day": day, "ref": asdict(revised.ref)})
            if day in (21, 30, 180, 365, 1825, 3650):
                d = Domain(owner, scope, owner, "communication", 0, day)
                try:
                    p = world.prepare_complete(f"job:{day}", d, asof_day=day)
                    result = world.apply(p)
                    assert set(world.items[result].dependencies) == set(world.domain_refs(d))
                    checks["exact_source_coverage"] += 1
                    old_count = len(world.items)
                    assert world.apply(p) == result and len(world.items) == old_count
                    checks["idempotent_jobs"] += 1
                    phase_history.append(
                        {
                            "day": day,
                            "phase": world.items[result].phase,
                            "epistemic": world.items[result].epistemic,
                        }
                    )
                    jobs.append({"day": day, "status": "committed"})
                except Blocked as exc:
                    jobs.append({"day": day, "status": "blocked", "reason": str(exc)})
                events.append({"kind": "actual_synthetic_job", "day": day})
            if day == 1825:
                trigger = Item(
                    Ref("reactivation", "v1"),
                    proposition="archived_topic",
                    related=(archive.ref,),
                    source_event="reactivation_event",
                    origin="reactivation_origin",
                    occurred_day=day,
                    recorded_day=day,
                )
                observe(trigger)
                world.reactivate(archive.ref, trigger.ref)
                assert world.attention(archive.ref, asof_day=day).attention == "active"
                checks["reactivation"] += 1
            if day == 1830:
                target = Ref("interaction:0", "v1")
                privacy_erased += world.privacy_delete(target, owner, scope)
                events.append({"kind": "authorized_synthetic_privacy", "day": day})
                checks["privacy_erasure"] += int(target not in world.items)
        if day in spec["horizons"]:
            before = world.snapshot()
            counts = Counter(world.attention(r, asof_day=day).attention for r in world.items)
            assert before == world.snapshot()
            assert all(world.attention(r, asof_day=day).attention == "protected" for r in pinned)
            checks["important_retained"] += len(pinned)
            for person in spec["people"]:
                for r in list(world.items)[:25]:
                    chunks = world.context([r], "person:" + person, "private:" + person, day=day)
                    assert not chunks or (world.items[r].owner, world.items[r].scope) == (
                        "person:" + person,
                        "private:" + person,
                    )
                    checks["isolation_queries"] += 1
            historical = world.context(
                [Ref("cats", f"v{n}") for n in (1, 2, 3)], owner, scope, day=day, history=True
            )
            timeline = [
                {
                    "revision": c["ref"]["revision_id"],
                    "value": c["value"],
                    "historical": c["historical"],
                }
                for c in historical
            ]
            snapshots.append(
                {
                    "day": day,
                    "source_observations_supplied": len(observations),
                    "retained_records": len(world.items),
                    "historical_versions": sum(i.status != "current" for i in world.items.values()),
                    "derived_versions": sum(bool(i.dependencies) for i in world.items.values()),
                    "attention": dict(counts),
                    "by_class": dict(Counter(i.category for i in world.items.values())),
                    "cats_timeline": timeline,
                    "privacy_erased_records": privacy_erased,
                }
            )
    offline_generated = [
        e for e in events if any(a <= e["day"] <= b for a, b in spec["offline_ranges"])
    ]
    assert not offline_generated
    assert not any(world.state_effects.values()) and world.external_operations == 0
    assert [r["value"] for r in timeline] == ["likes_cat", "dislikes_cat", "likes_cat"]
    assert phase_history[0]["phase"] == "supported_interpretation"
    assert all(r["epistemic"] == "inferred" for r in phase_history)
    assert jobs[-1]["status"] == "blocked"  # no private resynthesis from old surviving evidence
    # Compare each original value/time/source with the surviving exact revision.
    retained = [i for i in observations if i.ref not in world.revocations]
    matched = sum(
        i.ref in world.items
        and (
            world.items[i.ref].value,
            world.items[i.ref].occurred_day,
            world.items[i.ref].source_event,
            world.items[i.ref].confidence,
            world.items[i.ref].epistemic,
            world.items[i.ref].owner,
            world.items[i.ref].scope,
        )
        == (i.value, i.occurred_day, i.source_event, i.confidence, i.epistemic, i.owner, i.scope)
        for i in retained
    )
    assert matched == len(retained)
    return {
        "synthetic_only": True,
        "seed": spec["seed"],
        "snapshots": snapshots,
        "jobs": jobs,
        "phase_history": phase_history,
        "events_supplied": len(events),
        "offline_events": len(offline_generated),
        "event_schedule_sha256": hashlib.sha256(
            json.dumps(events, sort_keys=True).encode()
        ).hexdigest(),
        "original_value_time_source_checks": {
            "matched": matched,
            "total": len(retained),
            "explicitly_erased": len(observations) - len(retained),
        },
        "checks": dict(checks),
        "duplicates_ignored": duplicate_ignored,
        "state_effects": world.state_effects,
        "actual_years_observed": 0,
        "unvalidated": "semantic origin independence and natural language quality",
    }
