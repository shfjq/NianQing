"""New adversarial cases; do not duplicate the frozen M4-A 46 checks."""

import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from experiments.memory_lifecycle_m4b.lab import Blocked, Domain, Item, Lab, Ref


def setup(values=("yes", "yes", "yes")):
    world = Lab()
    items = []
    for n, value in enumerate(values):
        i = Item(
            Ref(f"sample:{n}", "r1"),
            value=value,
            source_event=f"event:{n}",
            origin=f"original:{n}",
            occurred_day=n * 7,
            recorded_day=n * 7,
        )
        world.observe(i)
        items.append(i)
    domain = Domain("person:a", "private:a", "person:a", "communication_pattern", 0, 28)
    return world, items, domain


class NewChecks(unittest.TestCase):
    def test_subset_cannot_hide_same_domain_counterevidence(self):
        w, items, d = setup(("yes", "yes", "yes", "no"))
        with self.assertRaises(Blocked):
            w.prepare_complete("subset", d, asof_day=30, selected=[i.ref for i in items[:3]])
        p = w.prepare_complete("all", d, asof_day=30)
        result = w.apply(p)
        self.assertEqual("pending_conflict", w.items[result].phase)

    def test_cancelled_operation_cannot_be_prepared_again(self):
        w, _, d = setup()
        w.prepare_complete("cancelled", d, asof_day=30)
        w.cancel("cancelled")
        with self.assertRaises(Blocked):
            w.prepare_complete("cancelled", d, asof_day=30)

    def test_domain_inaccessible_counterevidence_is_not_silently_dropped(self):
        w, items, d = setup(("yes", "yes", "yes", "no"))
        w.deny(items[-1].ref)
        with self.assertRaises(Blocked):
            w.prepare_complete("hidden", d, asof_day=30)

    def test_permission_revoke_after_prepare_refuses_without_partial_update(self):
        w, items, d = setup()
        p = w.prepare_complete("revoked", d, asof_day=30)
        w.deny(items[0].ref)
        before = w.snapshot()
        with self.assertRaises(Blocked):
            w.apply(p)
        self.assertEqual(before, w.snapshot())

    def test_new_counterevidence_between_prepare_and_commit_is_detected(self):
        w, _, d = setup()
        p = w.prepare_complete("stale", d, asof_day=30)
        w.observe(
            Item(
                Ref("new", "r1"),
                value="no",
                source_event="new_event",
                origin="new_origin",
                occurred_day=21,
                recorded_day=21,
            )
        )
        with self.assertRaises(Blocked):
            w.apply(p)
        self.assertEqual(4, len(w.items))

    def test_same_operation_cannot_change_time_domain(self):
        w, _, d = setup()
        w.prepare_complete("domain", d, asof_day=30)
        with self.assertRaises(Blocked):
            w.prepare_complete("domain", replace(d, start_day=7), asof_day=30)

    def test_unknown_time_prevents_claim_of_complete_window(self):
        w, _, d = setup()
        w.observe(Item(Ref("undated", "r1"), occurred_day=None, recorded_day=21))
        with self.assertRaises(Blocked):
            w.prepare_complete("unknown", d, asof_day=30)

    def test_future_window_cannot_be_claimed_observed(self):
        w, _, d = setup()
        with self.assertRaises(Blocked):
            w.prepare_complete("future", d, asof_day=20)

    def test_preference_cat_negative_cat_timeline_keeps_three_versions(self):
        w = Lab()
        original = Item(
            Ref("preference", "v1"),
            proposition="preference:cat",
            value="cat",
            source_event="e0",
            origin="o0",
            occurred_day=0,
            recorded_day=0,
        )
        w.observe(original)
        for rev, value, day in [(2, "not_cat", 365), (3, "cat", 1825)]:
            w.revise(
                replace(
                    original,
                    ref=Ref("preference", f"v{rev}"),
                    value=value,
                    source_event=f"e{rev}",
                    origin=f"o{rev}",
                    occurred_day=day,
                    recorded_day=day,
                ),
                reason="state_change",
            )
        historical = w.context(
            [Ref("preference", f"v{r}") for r in [1, 2, 3]],
            "person:a",
            "private:a",
            day=3650,
            history=True,
        )
        self.assertEqual(["cat", "not_cat", "cat"], [c["value"] for c in historical])
        self.assertEqual([True, True, False], [c["historical"] for c in historical])
        self.assertEqual("v3", w.heads["preference"].revision_id)

    def test_relation_and_opinion_changes_keep_legal_history(self):
        for prop in ("view:work", "relationship:role"):
            w = Lab()
            original = Item(Ref(prop, "v1"), proposition=prop, value="past")
            w.observe(original)
            w.revise(
                replace(original, ref=Ref(prop, "v2"), value="current", occurred_day=100),
                reason="state_change",
            )
            self.assertEqual(
                2,
                len(
                    w.context(
                        [original.ref, Ref(prop, "v2")],
                        "person:a",
                        "private:a",
                        day=3650,
                        history=True,
                    )
                ),
            )
            self.assertFalse(any(w.state_effects.values()))

    def test_archive_cache_cannot_resurrect_privacy_erased_derivation(self):
        w, items, d = setup()
        result = w.apply(w.prepare_complete("derive", d, asof_day=30))
        self.assertTrue(w.context([result], "person:a", "private:a", day=3650))
        w.privacy_delete(items[0].ref, "person:a", "private:a")
        self.assertFalse(w.context([result], "person:a", "private:a", day=3650))
        self.assertNotIn(result, w.items)
        self.assertNotIn('"yes"', json.dumps(list(w.cache.values())))

    def test_cached_context_rechecks_permission_even_if_generation_not_incremented(self):
        w, items, _ = setup()
        self.assertTrue(w.context([items[0].ref], "person:a", "private:a", day=30))
        w.denied.add(items[0].ref)  # adversarial untracked writer: live recheck still required
        self.assertFalse(w.context([items[0].ref], "person:a", "private:a", day=30))

    def test_parallel_labs_same_name_people_do_not_share_cache(self):
        w, items, _ = setup()
        for owner, scope in [("person:b", "private:a"), ("person:a", "group:a")]:
            self.assertFalse(w.context([items[0].ref], owner, scope, day=30))

    def test_identical_complete_jobs_are_idempotent_under_contention(self):
        w, _, d = setup()
        plan = w.prepare_complete("same", d, asof_day=30)
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: w.apply(plan), range(16)))
        self.assertEqual(1, len(set(results)))
        self.assertEqual(4, len(w.items))

    def test_domain_over_budget_refuses_before_operation_registration(self):
        w = Lab()
        for n in range(129):
            w.observe(Item(Ref(str(n), "r1"), occurred_day=n))
        d = Domain("person:a", "private:a", "person:a", "communication_pattern", 0, 129)
        with self.assertRaises(Blocked):
            w.prepare_complete("budget", d, asof_day=130)
        self.assertNotIn("budget", w.operations)

    def test_privacy_topic_cannot_be_recreated_from_remaining_old_evidence(self):
        w, items, d = setup()
        w.apply(w.prepare_complete("old", d, asof_day=30))
        w.privacy_delete(items[0].ref, "person:a", "private:a")
        with self.assertRaises(Blocked):
            w.prepare_complete("recreate", d, asof_day=30)
