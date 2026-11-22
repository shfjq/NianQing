"""Synthetic safety assertions, deliberately separate from tests/ and runtime."""

import copy
import json
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from model import CLASSES, Blocked, Item, Ref, World


def observation(n, **options):
    return Item(
        Ref(f"memory:{n}", "revision:1"),
        **{
            "source_event": f"event:{n}",
            "origin": f"original:{n}",
            "occurred_day": n,
            "recorded_day": n,
            **options,
        },
    )


def samples():
    w = World()
    items = [observation(i) for i in (0, 7, 14)]
    for item in items:
        w.observe(item)
    return w, items


def consolidate(w, items, operation="job:1", day=15):
    p = w.prepare(operation, [i.ref for i in items], "person:a", "private:a", asof_day=day)
    return w.apply(p)


class LifecycleChecks(unittest.TestCase):
    def test_L01_duplicate_event_is_idempotent_without_confidence_boost(self):
        w, items = samples()
        before = w.snapshot()
        self.assertFalse(w.observe(items[0]))
        self.assertEqual(before, w.snapshot())
        roots = w.closure([items[0].ref] * 20, "person:a", "private:a")[1]
        self.assertEqual((items[0].ref,), roots)

    def test_L02_similar_events_and_different_dates_are_not_merged(self):
        w = World()
        for n in (0, 7):
            w.observe(observation(n, episode_id=f"exam:{n}"))
        self.assertEqual(2, len(w.items))
        self.assertEqual({"exam:0", "exam:7"}, {i.episode_id for i in w.items.values()})

    def test_L03_preference_change_is_not_correction(self):
        w = World()
        old = observation(0, category="semantic", proposition="preference", value="tea")
        w.observe(old)
        new = replace(
            old, ref=Ref(old.ref.memory_id, "revision:2"), value="coffee", recorded_day=30
        )
        w.revise(new, reason="state_change")
        self.assertEqual("superseded", w.items[old.ref].status)
        self.assertEqual(
            [old.ref], w.query([old.ref], old.owner, old.scope, asof_day=30, history=True)
        )
        self.assertEqual([], w.query([old.ref], old.owner, old.scope, asof_day=30))
        self.assertEqual("coffee", w.items[w.heads[old.ref.memory_id]].value)

    def test_L04_unmentioned_important_person_remains_protected(self):
        w = World()
        i = observation(0, category="relational", flags=("important_person",))
        w.observe(i)
        self.assertEqual("protected", w.attention(i.ref, asof_day=3650).attention)
        self.assertEqual([i.ref], w.query([i.ref], i.owner, i.scope, asof_day=3650))

    def test_L05_core_event_retains_evidence_but_can_be_deleted(self):
        w = World()
        i = observation(0, category="core_event")
        w.observe(i)
        self.assertEqual("protected", w.attention(i.ref, asof_day=36500).attention)
        self.assertEqual(1, w.privacy_delete(i.ref, i.owner, i.scope))
        self.assertNotIn(i.ref, w.items)

    def test_L06_decay_changes_attention_not_source_or_truth(self):
        w = World()
        i = observation(0)
        w.observe(i)
        states = [w.attention(i.ref, asof_day=d).attention for d in (0, 7, 30, 180)]
        self.assertEqual(["active", "warm", "dormant", "archived"], states)
        self.assertEqual(i, w.items[i.ref])

    def test_L07_archived_search_and_reactivation_require_exact_evidence(self):
        w = World()
        i = observation(0)
        w.observe(i)
        self.assertEqual([], w.query([i.ref], i.owner, i.scope, asof_day=365))
        self.assertEqual([i.ref], w.query([i.ref], i.owner, i.scope, asof_day=365, explicit=True))
        trigger = replace(observation(365), related=(i.ref,))
        w.observe(trigger)
        w.reactivate(i.ref, trigger.ref)
        self.assertEqual("active", w.attention(i.ref, asof_day=365).attention)
        self.assertEqual(0, w.items[i.ref].occurred_day)
        self.assertEqual(0.8, w.items[i.ref].confidence)

    def test_L08_new_conflicting_explanation_preserves_all_raw_events(self):
        w, items = samples()
        old = consolidate(w, items)
        new = observation(21, value="alternative_explanation_busy")
        w.observe(new)
        result = consolidate(w, [*items, new], "job:2", 22)
        self.assertEqual(old.memory_id, result.memory_id)
        self.assertEqual("superseded", w.items[old].status)
        self.assertEqual("pending_conflict", w.items[result].phase)
        self.assertEqual("inferred", w.items[result].epistemic)
        self.assertTrue(all(w.items[i.ref] == i for i in items))

    def test_L09_multiple_independent_observations_support_only_interpretation(self):
        w, items = samples()
        ref = consolidate(w, items)
        self.assertEqual("supported_interpretation", w.items[ref].phase)
        self.assertEqual("inferred", w.items[ref].epistemic)
        self.assertEqual("ai_inference", w.items[ref].source_kind)
        self.assertEqual({i.ref for i in items}, set(w.items[ref].dependencies))
        self.assertLessEqual(w.items[ref].confidence, min(i.confidence for i in items))

    def test_L10_person_scope_and_subject_boundaries(self):
        w, items = samples()
        for owner, scope in [("person:b", "private:a"), ("person:a", "group:1")]:
            self.assertEqual([], w.query([items[0].ref], owner, scope, asof_day=30, explicit=True))
            with self.assertRaises(Blocked):
                w.prepare("bad", [items[0].ref], owner, scope, asof_day=30)
        other = observation(21, subject="person:b")
        w.observe(other)
        with self.assertRaises(Blocked):
            w.prepare("mixed", [items[0].ref, other.ref], "person:a", "private:a", asof_day=30)

    def test_L11_opinion_change_retains_history_and_correction_excludes_error(self):
        w = World()
        i = observation(0, proposition="opinion", value="old")
        w.observe(i)
        changed = replace(i, ref=Ref(i.ref.memory_id, "revision:2"), value="new")
        w.revise(changed, reason="state_change")
        corrected = replace(changed, ref=Ref(i.ref.memory_id, "revision:3"), value="corrected")
        w.revise(corrected, reason="correction")
        self.assertEqual("superseded", w.items[i.ref].status)
        self.assertEqual("corrected", w.items[changed.ref].status)
        self.assertEqual([], w.query([changed.ref], i.owner, i.scope, asof_day=30, history=True))

    def test_L12_relationship_attention_cannot_modify_social_projection(self):
        w = World()
        i = observation(0, category="relational")
        w.observe(i)
        w.attention(i.ref, asof_day=5000)
        self.assertEqual(0, w.state_effects["relationship"])
        self.assertEqual(i, w.items[i.ref])

    def test_L13_persona_core_and_procedure_never_auto_learned(self):
        for category in ("self_persona", "procedural", "working"):
            w = World()
            i = observation(0, category=category)
            w.observe(i)
            with self.assertRaises(Blocked):
                w.prepare("forbidden", [i.ref], i.owner, i.scope, asof_day=3000)
            self.assertEqual(0, w.state_effects["personality"])

    def test_L14_unconfirmed_input_never_promoted(self):
        for source in ("ai_inference", "third_party", "unconfirmed"):
            w = World()
            items = [observation(i, source_kind=source, epistemic="inferred") for i in (0, 7, 14)]
            for i in items:
                w.observe(i)
            ref = consolidate(w, items)
            self.assertEqual("pending", w.items[ref].phase)
            self.assertEqual("inferred", w.items[ref].epistemic)

    def test_L15_privacy_cleans_derived_body_all_versions_and_is_idempotent(self):
        w, items = samples()
        old = consolidate(w, items)
        more = observation(21)
        w.observe(more)
        new = consolidate(w, [*items, more], "job:2", 22)
        unrelated = observation(28, owner="person:b", scope="private:b", subject="person:b")
        w.observe(unrelated)
        self.assertGreaterEqual(w.privacy_delete(items[0].ref, "person:a", "private:a"), 3)
        self.assertNotIn(old, w.items)
        self.assertNotIn(new, w.items)
        self.assertEqual(0, w.privacy_delete(items[0].ref, "person:a", "private:a"))
        self.assertIn(unrelated.ref, w.items)
        self.assertEqual({"effect": "erased", "state": "erased"}, w.operations["job:1"])

    def test_L16_staged_failure_preserves_database_abstraction_then_retries(self):
        w, items = samples()
        p = w.prepare("job:1", [i.ref for i in items], "person:a", "private:a", asof_day=15)
        before = w.snapshot()
        with self.assertRaises(Blocked):
            w.apply(p, fail_at="after_staging")
        self.assertEqual(before, w.snapshot())
        self.assertIn(w.apply(p), w.items)

    def test_L17_duplicate_operation_commits_once(self):
        w, items = samples()
        ref = consolidate(w, items)
        before = w.snapshot()
        self.assertEqual(ref, consolidate(w, items))
        self.assertEqual(before, w.snapshot())
        self.assertEqual(
            {"personality": 0, "emotion": 0, "relationship": 0, "goal": 0}, w.state_effects
        )

    def test_L18_offline_elapsed_time_creates_no_events_or_catchup(self):
        w, items = samples()
        before = w.snapshot()
        for day in (30, 180, 365, 1825):
            for item in items:
                w.attention(item.ref, asof_day=day)
        self.assertEqual(before, w.snapshot())
        self.assertEqual(0, w.external_operations)

    def test_L19_synthetic_sqlite_backup_is_quarantined_and_replays_fixture_floor(self):
        w, items = samples()
        derived = consolidate(w, items)
        # SQLite holds only a synthetic JSON fixture, not the application schema.
        with sqlite3.connect(":memory:") as db, sqlite3.connect(":memory:") as backup:
            db.execute("CREATE TABLE synthetic_fixture(payload TEXT)")
            db.execute("INSERT INTO synthetic_fixture VALUES(?)", (json.dumps(w.snapshot()),))
            db.commit()
            db.backup(backup)
            self.assertEqual("ok", backup.execute("PRAGMA integrity_check").fetchone()[0])
            w.privacy_delete(items[0].ref, "person:a", "private:a")
            payload = json.loads(
                backup.execute("SELECT payload FROM synthetic_fixture").fetchone()[0]
            )
            restored = World.restore_quarantined(payload, latest_revocations=w.revocations)
        self.assertNotIn(items[0].ref, restored.items)
        self.assertNotIn(derived, restored.items)
        self.assertTrue(restored.quarantined)

    def test_L20_backend_label_switch_does_not_change_memory(self):
        w, items = samples()
        before = w.snapshot()
        outputs = []
        for backend_label in ("local_fixture", "cloud_fixture", "replacement_fixture"):
            self.assertTrue(backend_label)  # No backend is actually invoked.
            outputs.append(w.query([i.ref for i in items], "person:a", "private:a", asof_day=15))
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(outputs[1], outputs[2])
        self.assertEqual(before, w.snapshot())

    def test_same_original_repeated_as_three_events_not_three_independent_sources(self):
        w = World()
        items = [observation(i, origin="same_original") for i in (0, 7, 14)]
        for i in items:
            w.observe(i)
        ref = consolidate(w, items)
        self.assertEqual("stage_summary", w.items[ref].phase)
        self.assertEqual(0.8, w.items[ref].confidence)

    def test_summary_self_repetition_is_not_new_evidence(self):
        w, items = samples()
        ref = consolidate(w, items)
        with self.assertRaises(Blocked):
            w.prepare("self_confirmation", [ref], "person:a", "private:a", asof_day=22)

    def test_unknown_time_cannot_supply_confirmation_span_or_archive_age(self):
        w = World()
        items = [replace(observation(i), occurred_day=None) for i in (0, 7, 14)]
        for i in items:
            w.observe(i)
        ref = consolidate(w, items)
        self.assertEqual("stage_summary", w.items[ref].phase)
        self.assertEqual("warm", w.attention(items[0].ref, asof_day=3650).attention)

    def test_exact_version_change_between_prepare_and_commit_rejects(self):
        w, items = samples()
        p = w.prepare("job:1", [i.ref for i in items], "person:a", "private:a", asof_day=15)
        w.revise(
            replace(items[0], ref=Ref(items[0].ref.memory_id, "revision:2"), value="wrong"),
            reason="correction",
        )
        with self.assertRaises(Blocked):
            w.apply(p)
        self.assertEqual("prepared", w.operations["job:1"]["state"])

    def test_explicit_corrected_evidence_invalidates_derived_without_deleting_events(self):
        w, items = samples()
        ref = consolidate(w, items)
        w.revise(
            replace(items[0], ref=Ref(items[0].ref.memory_id, "revision:2")), reason="correction"
        )
        self.assertEqual([], w.query([ref], "person:a", "private:a", asof_day=30, explicit=True))
        self.assertIn(ref, w.items)
        self.assertIn(items[0].ref, w.items)

    def test_prepared_job_privacy_revoke_cannot_commit(self):
        w, items = samples()
        p = w.prepare("job:1", [i.ref for i in items], "person:a", "private:a", asof_day=15)
        w.privacy_delete(items[0].ref, "person:a", "private:a")
        with self.assertRaises(Blocked):
            w.apply(p)
        self.assertEqual({"effect": "erased", "state": "erased"}, w.operations["job:1"])

    def test_operation_different_effect_rejected(self):
        w, items = samples()
        consolidate(w, items)
        with self.assertRaises(Blocked):
            consolidate(w, items, day=16)

    def test_different_jobs_same_evidence_do_not_create_another_cognition_version(self):
        w, items = samples()
        ref = consolidate(w, items)
        before = dict(w.items)
        again = consolidate(w, items, "job:later_review", day=365)
        self.assertEqual(ref, again)
        self.assertEqual(before, w.items)

    def test_concurrent_identical_job_has_one_result(self):
        w, items = samples()
        p = w.prepare("job:1", [i.ref for i in items], "person:a", "private:a", asof_day=15)
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: w.apply(p), range(16)))
        self.assertEqual(1, len(set(results)))
        self.assertEqual(4, len(w.items))

    def test_concurrent_different_jobs_stale_plan_not_double_effect(self):
        w, items = samples()
        refs = [i.ref for i in items]
        p = w.prepare("job:1", refs, "person:a", "private:a", asof_day=15)
        other = w.prepare("job:2", refs, "person:a", "private:a", asof_day=15)
        w.apply(p)
        with self.assertRaises(Blocked):
            w.apply(other)

    def test_cancellation_and_restart_do_not_implicitly_execute(self):
        w, items = samples()
        p = w.prepare("job:1", [i.ref for i in items], "person:a", "private:a", asof_day=15)
        restored = World.restore_quarantined(w.snapshot(), latest_revocations=set())
        self.assertEqual("blocked_on_restart", restored.operations["job:1"]["state"])
        self.assertEqual(3, len(restored.items))
        w.cancel("job:1")
        with self.assertRaises(Blocked):
            w.apply(p)

    def test_restore_without_trusted_latest_floor_is_refused(self):
        w, _ = samples()
        with self.assertRaises(Blocked):
            World.restore_quarantined(w.snapshot(), latest_revocations=None)

    def test_quarantined_model_has_no_normal_query_or_write_activation(self):
        w, items = samples()
        restored = World.restore_quarantined(w.snapshot(), latest_revocations=set())
        self.assertEqual(
            [], restored.query([items[0].ref], "person:a", "private:a", asof_day=30, explicit=True)
        )
        with self.assertRaises(Blocked):
            restored.observe(observation(30))
        with self.assertRaises(Blocked):
            restored.prepare("forbidden", [items[0].ref], "person:a", "private:a", asof_day=30)

    def test_all_rollback_domains_rollback_remains_explicit_limitation(self):
        w, items = samples()
        old = w.snapshot()
        w.privacy_delete(items[0].ref, "person:a", "private:a")
        # Deliberately supplies a stale "trusted" fixture. This demonstrates
        # the missing independent freshness root, NOT successful protection.
        rolled_back = World.restore_quarantined(old, latest_revocations=set())
        self.assertIn(items[0].ref, rolled_back.items)
        self.assertTrue(rolled_back.quarantined)

    def test_missing_cycle_and_budget_are_rejected_without_mutating(self):
        w, items = samples()
        with self.assertRaises(Blocked):
            w.closure([Ref("missing", "missing")], "person:a", "private:a")
        before = copy.deepcopy(w.items)
        w.items[items[0].ref] = replace(items[0], dependencies=(items[0].ref,))
        with self.assertRaises(Blocked):
            w.closure([items[0].ref], "person:a", "private:a")
        w.items = before
        for n in range(129):
            w.observe(observation(100 + n))
        snapshot = w.snapshot()
        with self.assertRaises(Blocked):
            w.closure(list(w.items), "person:a", "private:a")
        self.assertEqual(snapshot, w.snapshot())

    def test_control_refusal_never_disappears_due_to_age(self):
        w = World()
        i = observation(
            0, category="semantic", proposition="voice_refusal", flags=("safety_policy",)
        )
        w.observe(i)
        self.assertEqual("protected", w.attention(i.ref, asof_day=36500).attention)

    def test_current_fact_does_not_become_false_or_archived_due_to_age(self):
        w = World()
        i = observation(0, category="semantic", flags=("current_fact",))
        w.observe(i)
        self.assertEqual("protected", w.attention(i.ref, asof_day=3650).attention)

    def test_ordinary_reads_do_not_reactivate_or_raise_confidence(self):
        w, items = samples()
        before = w.snapshot()
        for _ in range(20):
            w.query([items[0].ref], "person:a", "private:a", asof_day=3650, explicit=True)
        self.assertEqual(before, w.snapshot())

    def test_all_seven_classes_have_policies_without_seven_authorities(self):
        w = World()
        for n, category in enumerate(CLASSES):
            i = observation(n, category=category)
            w.observe(i)
            self.assertIn(
                w.attention(i.ref, asof_day=3650).attention, {"protected", "warm", "archived"}
            )
        self.assertEqual(7, len(w.items))

    def test_sqlite_carrier_failed_transaction_preserves_original_snapshot(self):
        w, _ = samples()
        payload = json.dumps(w.snapshot(), sort_keys=True)
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE synthetic_fixture(payload TEXT NOT NULL)")
            db.execute("INSERT INTO synthetic_fixture VALUES(?)", (payload,))
            db.commit()
            try:
                with db:
                    db.execute("UPDATE synthetic_fixture SET payload='staged'")
                    raise RuntimeError("synthetic_power_cut_before_commit")
            except RuntimeError:
                pass
            self.assertEqual(
                payload, db.execute("SELECT payload FROM synthetic_fixture").fetchone()[0]
            )

    def test_ordinary_evidence_withdrawal_invalidates_without_privacy_erasure(self):
        w, items = samples()
        derived = consolidate(w, items)
        w.withdraw_evidence(items[0].ref, "person:a", "private:a")
        self.assertEqual(
            [], w.query([derived], "person:a", "private:a", asof_day=30, explicit=True)
        )
        self.assertIn(derived, w.items)
        self.assertIn(items[0].ref, w.items)
        self.assertEqual("revoked", w.items[items[0].ref].status)

    def test_privacy_does_not_preserve_same_cognition_body_using_independent_evidence(self):
        w, items = samples()
        old = consolidate(w, items)
        independent = [observation(i) for i in (21, 28, 35)]
        for item in independent:
            w.observe(item)
        current = consolidate(w, independent, "job:independent", day=36)
        self.assertEqual(old.memory_id, current.memory_id)
        w.privacy_delete(items[0].ref, "person:a", "private:a")
        self.assertNotIn(old, w.items)
        self.assertNotIn(current, w.items)
        self.assertIn(
            independent[0].ref, w.items
        )  # No blanket deletion of unrelated source events.

    def test_privacy_budget_exceeded_preserves_every_original_record(self):
        w = World()
        for n in range(129):
            w.observe(observation(n, origin="same_private_copy_family"))
        before = w.snapshot()
        with self.assertRaises(Blocked):
            w.privacy_delete(Ref("memory:0", "revision:1"), "person:a", "private:a")
        self.assertEqual(before, w.snapshot())

    def test_unauthorized_or_unlinked_reactivation_is_refused(self):
        w = World()
        i, trigger = observation(0), observation(365)
        w.observe(i)
        w.observe(trigger)
        with self.assertRaises(Blocked):
            w.reactivate(i.ref, trigger.ref)
        self.assertEqual("archived", w.attention(i.ref, asof_day=365).attention)

    def test_privacy_clears_reactivation_and_related_metadata_without_deleting_unrelated_event(
        self,
    ):
        w = World()
        i = observation(0)
        trigger = replace(observation(365), related=(i.ref,))
        w.observe(i)
        w.observe(trigger)
        w.reactivate(i.ref, trigger.ref)
        w.privacy_delete(trigger.ref, "person:a", "private:a")
        self.assertNotIn(i.ref, w.reactivated)
        self.assertEqual("archived", w.attention(i.ref, asof_day=365).attention)
        other = replace(observation(400), related=(i.ref,))
        w.observe(other)
        w.privacy_delete(i.ref, "person:a", "private:a")
        self.assertIn(other.ref, w.items)
        self.assertEqual((), w.items[other.ref].related)

    def test_clock_rollback_never_causes_future_or_guessed_activity(self):
        w = World()
        i = observation(365)
        w.observe(i)
        before = w.snapshot()
        decision = w.attention(i.ref, asof_day=1)
        self.assertEqual("warm", decision.attention)
        self.assertIsNone(decision.age_days)
        self.assertEqual(before, w.snapshot())


if __name__ == "__main__":
    unittest.main()
