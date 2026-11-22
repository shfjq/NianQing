"""Local synthetic model assertions, not cloud, cryptographic or business tests."""

import copy
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from reference_model import (
    ControlState,
    Coordinator,
    Interrupted,
    Journal,
    PrefixOracle,
    Primary,
    Refused,
    Witness,
    commitment,
    identifier,
)


class ModelChecks(unittest.TestCase):
    def setUp(self):
        self.network = patch(
            "socket.create_connection", side_effect=AssertionError("network forbidden")
        )
        self.network.start()
        self.addCleanup(self.network.stop)
        self.dataset, self.deployment = identifier(), identifier()
        self.op, self.effect, self.session = identifier(), commitment(), identifier()
        self.genesis = Journal(identifier(), 0, commitment())
        self.prefixes = PrefixOracle(self.genesis)
        self.primary = Primary()
        self.witness = Witness(synthetic_independence_assumed=True)
        self.model = Coordinator(self.primary, self.witness, self.prefixes)

    def enroll(self):
        initial = self.model.initialize(
            self.deployment,
            self.dataset,
            self.op,
            self.effect,
            self.genesis,
            trusted_new_empty=True,
        )
        prepared = self.model.reserve(
            self.dataset, self.op, self.effect, initial.head, self.genesis
        )
        self.committed_state = commitment()
        current = self.model.finalize(
            self.dataset,
            self.op,
            self.effect,
            prepared.head,
            self.genesis,
            self.committed_state,
            self.session,
            local_proof_assumed=True,
        )
        return current

    def reserve_write(self, cp, *, crash=None, floor=None):
        self.write_op, self.write_effect = identifier(), commitment()
        return self.model.reserve(
            self.dataset,
            self.write_op,
            self.write_effect,
            cp.head,
            floor or cp.floor,
            session=cp.session,
            fence=cp.fence,
            crash=crash,
        )

    def test_normal_registration_three_checkpoints(self):
        cp = self.enroll()
        self.assertEqual((cp.seq, cp.generation, cp.schema, cp.status), (3, 1, 9, "COMMITTED"))
        self.assertEqual(self.model.business_admission(self.dataset, self.session, cp.fence), cp)
        self.assertEqual(len(self.primary.published[self.dataset].entries), 3)

    def test_untrusted_initialization_refused_without_writes(self):
        with self.assertRaises(Refused):
            self.model.initialize(self.deployment, self.dataset, self.op, self.effect, self.genesis)
        self.assertFalse(self.primary.published or self.primary.staged or self.witness.latest)

    def test_unique_dataset_even_under_other_deployment(self):
        self.enroll()
        before = self.primary.snapshot(), copy.deepcopy(self.witness.latest)
        with self.assertRaises(Refused):
            self.model.initialize(
                identifier(),
                self.dataset,
                identifier(),
                commitment(),
                self.genesis,
                trusted_new_empty=True,
            )
        self.assertEqual(before, (self.primary.snapshot(), self.witness.latest))

    def test_registration_retry_returns_original_without_reset(self):
        current = self.enroll()
        before = self.primary.snapshot(), copy.deepcopy(self.witness.latest)
        initial = self.model.initialize(
            self.deployment,
            self.dataset,
            self.op,
            self.effect,
            self.genesis,
            trusted_new_empty=True,
        )
        self.assertEqual((initial.seq, initial.status), (1, "INITIALIZING"))
        self.assertEqual(before, (self.primary.snapshot(), self.witness.latest))
        self.assertEqual(
            self.model.business_admission(self.dataset, self.session, current.fence), current
        )

    def test_registration_cannot_hide_missing_primary(self):
        self.enroll()
        self.primary.restore_test_snapshot(({}, {}))
        with self.assertRaises(Refused):
            self.model.initialize(
                self.deployment,
                self.dataset,
                self.op,
                self.effect,
                self.genesis,
                trusted_new_empty=True,
            )
        self.assertIn(self.dataset, self.witness.latest)

    def test_exact_sequence_predecessor_and_generation(self):
        old = self.enroll()
        prepared = self.reserve_write(old)
        self.assertEqual((prepared.seq, prepared.previous, prepared.generation), (4, old.head, 1))
        cp = self.model.finalize(
            self.dataset,
            self.write_op,
            self.write_effect,
            prepared.head,
            self.genesis,
            commitment(),
            self.session,
            local_proof_assumed=True,
        )
        self.assertEqual((cp.seq, cp.previous, cp.generation, cp.schema), (5, prepared.head, 2, 9))

    def test_old_checkpoint_cannot_reserve(self):
        cp = self.enroll()
        with self.assertRaisesRegex(Refused, "predecessor"):
            self.model.reserve(
                self.dataset,
                identifier(),
                commitment(),
                commitment(),
                cp.floor,
                session=cp.session,
                fence=cp.fence,
            )
        self.assertEqual(self.primary.published[self.dataset].checkpoint, cp)

    def test_same_operation_idempotent_without_extra_entry(self):
        cp = self.enroll()
        before = self.primary.snapshot(), copy.deepcopy(self.witness.latest)
        result = self.model.finalize(
            self.dataset,
            self.op,
            self.effect,
            commitment(),
            self.genesis,
            self.committed_state,
            self.session,
            local_proof_assumed=True,
        )
        self.assertEqual(result, cp)
        self.assertEqual(before, (self.primary.snapshot(), self.witness.latest))

    def test_same_operation_different_effect_refused(self):
        cp = self.enroll()
        before = self.primary.snapshot()
        with self.assertRaisesRegex(Refused, "operation_conflict"):
            self.model.record_auxiliary(self.dataset, self.op, commitment(), cp.head, commitment())
        self.assertEqual(before, self.primary.snapshot())

    def test_same_phase_different_result_refused(self):
        self.enroll()
        with self.assertRaisesRegex(Refused, "phase_conflict"):
            self.model.finalize(
                self.dataset,
                self.op,
                self.effect,
                commitment(),
                self.genesis,
                commitment(),
                self.session,
                local_proof_assumed=True,
            )

    def test_concurrent_cas_has_one_winner(self):
        cp = self.enroll()
        start = Barrier(8)

        def attempt(_):
            start.wait(timeout=5)
            try:
                return self.model.reserve(
                    self.dataset,
                    identifier(),
                    commitment(),
                    cp.head,
                    cp.floor,
                    session=cp.session,
                    fence=cp.fence,
                )
            except Refused:
                return None

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(attempt, range(8)))
        self.assertEqual(sum(r is not None for r in results), 1)
        self.assertEqual(self.primary.published[self.dataset].checkpoint.seq, 4)

    def test_wrong_session_and_fence_refused(self):
        cp = self.enroll()
        with self.assertRaises(Refused):
            self.model.business_admission(self.dataset, identifier(), cp.fence)
        with self.assertRaises(Refused):
            self.model.business_admission(self.dataset, self.session, cp.fence - 1)

    def test_prepared_does_not_admit_old_business_snapshot(self):
        cp = self.enroll()
        self.reserve_write(cp)
        with self.assertRaises(Refused):
            self.model.business_admission(self.dataset, self.session, cp.fence)

    def test_dataset_isolation(self):
        cp = self.enroll()
        with self.assertRaises(Refused):
            self.model.business_admission(identifier(), self.session, cp.fence)
        self.assertEqual(list(self.primary.published), [self.dataset])

    def test_floor_advances_before_local_candidate(self):
        cp = self.enroll()
        next_journal = self.prefixes.extend(self.genesis)
        prepared = self.reserve_write(cp, floor=next_journal)
        self.assertEqual(prepared.floor, next_journal)
        self.assertEqual(prepared.journal, self.genesis)
        with self.assertRaises(Refused):
            self.model.finalize(
                self.dataset,
                self.write_op,
                self.write_effect,
                prepared.head,
                self.genesis,
                commitment(),
                self.session,
                local_proof_assumed=True,
            )
        self.assertEqual(self.primary.published[self.dataset].checkpoint.floor, next_journal)

    def test_higher_journal_number_is_not_prefix_proof(self):
        cp = self.enroll()
        forged = Journal(self.genesis.ledger, 1000, commitment())
        with self.assertRaises(Refused):
            self.reserve_write(cp, floor=forged)

    def test_cross_ledger_prefix_refused(self):
        cp = self.enroll()
        foreign = Journal(identifier(), 0, commitment())
        self.prefixes.parents[foreign] = None
        with self.assertRaises(Refused):
            self.reserve_write(cp, floor=foreign)

    def test_no_local_proof_cannot_finalize(self):
        cp = self.enroll()
        prepared = self.reserve_write(cp)
        with self.assertRaisesRegex(Refused, "local_proof"):
            self.model.finalize(
                self.dataset,
                self.write_op,
                self.write_effect,
                prepared.head,
                self.genesis,
                commitment(),
                self.session,
            )
        self.assertEqual(self.primary.published[self.dataset].checkpoint, prepared)

    def test_old_primary_backup_detected(self):
        self.enroll()
        snapshot = self.primary.snapshot()
        cp = self.primary.published[self.dataset].checkpoint
        self.reserve_write(cp)
        latest = copy.deepcopy(self.witness.latest)
        self.primary.restore_test_snapshot(snapshot)
        with self.assertRaisesRegex(Refused, "rollback"):
            self.model.business_admission(self.dataset, self.session, cp.fence)
        self.assertEqual(self.witness.latest, latest)

    def test_same_checkpoint_sequence_control_rollback_detected(self):
        cp = self.enroll()
        snapshot = self.primary.snapshot()
        self.model.record_auxiliary(self.dataset, identifier(), commitment(), cp.head, commitment())
        current = self.primary.published[self.dataset]
        self.assertEqual(current.checkpoint, cp)
        self.primary.restore_test_snapshot(snapshot)
        with self.assertRaisesRegex(Refused, "rollback"):
            self.model.metadata(self.dataset)

    def test_missing_witness_not_silently_initialized(self):
        self.enroll()
        self.witness.latest.clear()  # Test-only fault injection, never an administrative API.
        with self.assertRaises(Refused):
            self.model.metadata(self.dataset)
        self.assertEqual(self.witness.latest, {})

    def test_witness_alone_rollback_detected(self):
        cp = self.enroll()
        old_witness = copy.deepcopy(self.witness.latest)
        self.reserve_write(cp)
        self.witness.latest = old_witness
        with self.assertRaises(Refused):
            self.model.metadata(self.dataset)

    def test_witness_unavailable_refuses_read_and_write(self):
        cp = self.enroll()
        before = self.primary.snapshot()
        self.witness.available = False
        with self.assertRaises(Refused):
            self.model.business_admission(self.dataset, self.session, cp.fence)
        with self.assertRaises(Refused):
            self.reserve_write(cp)
        self.assertEqual(before, self.primary.snapshot())

    def test_independence_unproven_refuses_bootstrap(self):
        self.witness.independent = False
        with self.assertRaises(Refused):
            self.model.initialize(
                self.deployment,
                self.dataset,
                self.op,
                self.effect,
                self.genesis,
                trusted_new_empty=True,
            )
        self.assertFalse(self.primary.published or self.primary.staged)

    def test_crash_after_stage_reconciles_same_operation(self):
        cp = self.enroll()
        with self.assertRaises(Interrupted):
            self.reserve_write(cp, crash="after_stage")
        with self.assertRaises(Refused):
            self.model.business_admission(self.dataset, self.session, cp.fence)
        self.assertEqual(self.primary.published[self.dataset].checkpoint, cp)
        recovered = Coordinator(self.primary, self.witness, self.prefixes).reconcile(self.dataset)
        self.assertEqual(recovered.seq, 4)
        self.assertFalse(self.primary.staged)

    def test_crash_after_witness_reconciles_without_reapply(self):
        cp = self.enroll()
        with self.assertRaises(Interrupted):
            self.reserve_write(cp, crash="after_witness")
        anchor = copy.deepcopy(self.witness.latest)
        recovered = self.model.reconcile(self.dataset)
        self.assertEqual(recovered.seq, 4)
        self.assertEqual(anchor, self.witness.latest)
        self.assertEqual(len(self.primary.published[self.dataset].entries), 4)

    def test_lost_published_response_is_idempotent(self):
        cp = self.enroll()
        with self.assertRaises(Interrupted):
            self.reserve_write(cp, crash="after_publish")
        before = self.primary.snapshot(), copy.deepcopy(self.witness.latest)
        self.model.reconcile(self.dataset)
        self.model.reconcile(self.dataset)
        self.assertEqual(before, (self.primary.snapshot(), self.witness.latest))

    def test_concurrent_reconciliation_keeps_single_result(self):
        cp = self.enroll()
        with self.assertRaises(Interrupted):
            self.reserve_write(cp, crash="after_witness")
        start = Barrier(8)

        def attempt(_):
            start.wait(timeout=5)
            return self.model.reconcile(self.dataset)

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(attempt, range(8)))
        self.assertEqual(len({r.head for r in results}), 1)
        self.assertEqual(len(self.primary.published[self.dataset].entries), 4)

    def test_reconciliation_failure_keeps_original_stage(self):
        cp = self.enroll()
        with self.assertRaises(Interrupted):
            self.reserve_write(cp, crash="after_stage")
        before = self.primary.snapshot()
        self.witness.available = False
        with self.assertRaises(Refused):
            self.model.reconcile(self.dataset)
        self.assertEqual(before, self.primary.snapshot())
        self.witness.available = True
        self.assertEqual(self.model.reconcile(self.dataset).seq, 4)

    def test_witness_cas_failure_keeps_stage_and_old_witness(self):
        cp = self.enroll()
        before = copy.deepcopy(self.witness.latest)
        with patch.object(self.witness, "cas", side_effect=Refused("injected_witness_failure")):
            with self.assertRaises(Refused):
                self.reserve_write(cp)
        self.assertEqual(self.witness.latest, before)
        self.assertEqual(self.primary.published[self.dataset].checkpoint, cp)
        self.assertIn(self.dataset, self.primary.staged)
        self.assertEqual(self.model.reconcile(self.dataset).seq, 4)

    def test_committed_journal_cannot_move_back_even_with_old_floor(self):
        cp = self.enroll()
        later = self.prefixes.extend(self.genesis)
        prepared = self.reserve_write(cp)
        cp = self.model.finalize(
            self.dataset,
            self.write_op,
            self.write_effect,
            prepared.head,
            later,
            commitment(),
            self.session,
            local_proof_assumed=True,
        )
        prepared = self.reserve_write(cp)
        with self.assertRaisesRegex(Refused, "journal_regression"):
            self.model.finalize(
                self.dataset,
                self.write_op,
                self.write_effect,
                prepared.head,
                self.genesis,
                commitment(),
                self.session,
                local_proof_assumed=True,
            )

    def test_staged_state_mismatch_is_not_guessed(self):
        cp = self.enroll()
        with self.assertRaises(Interrupted):
            self.reserve_write(cp, crash="after_stage")
        self.witness.latest[self.dataset] = commitment()  # Inconsistent synthetic authority.
        before = self.primary.snapshot()
        with self.assertRaisesRegex(Refused, "unproved"):
            self.model.reconcile(self.dataset)
        self.assertEqual(before, self.primary.snapshot())

    def test_operation_history_mutation_detected(self):
        self.enroll()
        with self.primary.lock:
            state = self.primary.published[self.dataset]
            self.primary.published[self.dataset] = ControlState(
                state.checkpoint, state.entries[:-1]
            )
        with self.assertRaises(Refused):
            self.model.metadata(self.dataset)

    def test_sequence_exhaustion_refuses_without_reset(self):
        cp = self.enroll()
        self.model.MAX_SEQ = cp.seq
        before = self.primary.snapshot()
        with self.assertRaisesRegex(Refused, "budget"):
            self.reserve_write(cp)
        self.assertEqual(before, self.primary.snapshot())

    def test_ledger_budget_refuses_without_clearing_entries(self):
        cp = self.enroll()
        self.model.MAX_ENTRIES = 3
        before = self.primary.snapshot()
        with self.assertRaisesRegex(Refused, "budget"):
            self.reserve_write(cp)
        self.assertEqual(before, self.primary.snapshot())

    def test_all_trust_domains_rollback_is_explicit_limitation(self):
        cp = self.enroll()
        old_primary, old_witness = self.primary.snapshot(), copy.deepcopy(self.witness.latest)
        self.reserve_write(cp)
        self.primary.restore_test_snapshot(old_primary)
        self.witness.latest = old_witness  # Violates independent latest-state premise.
        # This ACCEPTANCE demonstrates an unsupported guarantee; NOT protection success.
        self.assertEqual(self.model.business_admission(self.dataset, self.session, cp.fence), cp)


if __name__ == "__main__":
    unittest.main()
