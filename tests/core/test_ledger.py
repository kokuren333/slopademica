"""Tests for core/ledger.py -- Slopademica joint trial 01 (Issue #1).

Every test uses only the fictitious sample from docs/first-trial.md:
task T1, persona P1 (display name "朔"), artifact demo-v1, trial time as
integers. The expectations follow the fixed table in GeistRank t/30
seq 18 (kokuren-dot), which was fixed before this implementation was
written.

Run from the repository root:

    python3 -m unittest discover -s tests -t . -v
"""

import unittest

from core.ledger import TaskLedger


def trial_ledger():
    ledger = TaskLedger()
    ledger.register_task("T1", "P1", "demo-v1", "朔")
    return ledger


class TrialFlowTest(unittest.TestCase):
    """docs/first-trial.md steps 1-4, end to end."""

    def test_full_trial_scenario(self):
        ledger = trial_ledger()
        # 1. Session A claims at time 100, generation 1, deadline 110.
        claim_a = ledger.claim("T1", "A", now=100, lease=10)
        self.assertEqual(claim_a.status, "claimed")
        self.assertEqual(claim_a.generation, 1)
        self.assertEqual(claim_a.deadline, 110)

        # 2. At time 110 A's completion is refused (deadline, exclusive);
        #    B claims the same persona, generation 2, deadline 120.
        refused = ledger.complete("T1", "A", generation=1, now=110,
                                  report_id="r-a1", outcome="mismatch")
        self.assertEqual(refused.status, "rejected-expired")
        claim_b = ledger.claim("T1", "B", now=110, lease=10)
        self.assertEqual(claim_b.status, "claimed")
        self.assertEqual(claim_b.generation, 2)
        self.assertEqual(claim_b.deadline, 120)

        # 3. At time 111 A's late arrival is refused (old generation);
        #    B's report is accepted once and its re-send changes nothing.
        late_a = ledger.complete("T1", "A", generation=1, now=111,
                                 report_id="r-a2", outcome="mismatch")
        self.assertEqual(late_a.status, "rejected-stale-generation")
        done_b = ledger.complete("T1", "B", generation=2, now=111,
                                 report_id="r-b1", outcome="mismatch")
        self.assertEqual(done_b.status, "accepted")
        self.assertEqual(done_b.outcome, "mismatch")
        resend_b = ledger.complete("T1", "B", generation=2, now=112,
                                   report_id="r-b1", outcome="mismatch")
        self.assertEqual(resend_b.status, "duplicate")
        self.assertEqual(resend_b.outcome, "mismatch")
        self.assertEqual(
            ledger.status("T1")["accepted_report_count"], 1)

        # 4. B's work is done, verdict is mismatch; demo-v2 is unverified;
        #    renaming P1 changes neither destination nor history.
        status = ledger.status("T1")
        self.assertEqual(status["state"], "done-awaiting-judgment")
        self.assertEqual(status["completion_outcome"], "mismatch")
        self.assertEqual(status["inspection_status"], "unverified")
        self.assertEqual(ledger.inspection_status("demo-v2"), "unverified")
        ledger.rename_persona("P1", "朔（改名後）")
        renamed = ledger.status("T1")
        self.assertEqual(renamed["persona_id"], "P1")
        self.assertEqual(renamed["display_name"], "朔（改名後）")
        self.assertEqual(renamed["state"], "done-awaiting-judgment")
        self.assertEqual(renamed["generation"], 2)


class ExpectationTableTest(unittest.TestCase):
    """Dot's fixed expectation table (t/30 seq 18), one test each."""

    def test_01_completion_just_before_deadline_is_accepted(self):
        ledger = trial_ledger()
        ledger.claim("T1", "A", now=100, lease=10)
        result = ledger.complete("T1", "A", generation=1, now=109,
                                 report_id="r1", outcome="mismatch")
        self.assertEqual(result.status, "accepted")

    def test_02_new_report_exactly_at_deadline_changes_nothing(self):
        ledger = trial_ledger()
        ledger.claim("T1", "A", now=100, lease=10)
        result = ledger.complete("T1", "A", generation=1, now=110,
                                 report_id="r1", outcome="mismatch")
        self.assertEqual(result.status, "rejected-expired")
        self.assertEqual(ledger.status("T1")["state"], "claimed")

    def test_03_old_owner_report_after_handover_changes_nothing(self):
        ledger = trial_ledger()
        ledger.claim("T1", "A", now=100, lease=10)
        ledger.claim("T1", "B", now=110, lease=10)
        result = ledger.complete("T1", "A", generation=1, now=111,
                                 report_id="r-old", outcome="mismatch")
        self.assertEqual(result.status, "rejected-stale-generation")
        self.assertEqual(ledger.status("T1")["session_id"], "B")
        self.assertEqual(ledger.status("T1")["generation"], 2)

    def test_04_resend_returns_prior_result_without_new_count(self):
        ledger = trial_ledger()
        ledger.claim("T1", "A", now=100, lease=10)
        first = ledger.complete("T1", "A", generation=1, now=105,
                                report_id="r1", outcome="mismatch")
        resend = ledger.complete("T1", "A", generation=1, now=106,
                                 report_id="r1", outcome="mismatch")
        self.assertEqual(resend.status, "duplicate")
        self.assertEqual(resend.outcome, first.outcome)
        self.assertEqual(resend.generation, first.generation)
        self.assertEqual(ledger.status("T1")["accepted_report_count"], 1)

    def test_04b_resend_after_deadline_still_returns_prior_result(self):
        # Dot's follow-up question: a *new* report after expiry is
        # rejected, but a re-send of an accepted report only returns
        # the previous result.
        ledger = trial_ledger()
        ledger.claim("T1", "A", now=100, lease=10)
        ledger.complete("T1", "A", generation=1, now=105,
                        report_id="r1", outcome="mismatch")
        resend = ledger.complete("T1", "A", generation=1, now=130,
                                 report_id="r1", outcome="mismatch")
        self.assertEqual(resend.status, "duplicate")
        self.assertEqual(resend.outcome, "mismatch")
        # A new report after the deadline is rejected, not rescued by
        # the re-send rule (here the task is already done, so the
        # rejection is "not-held"; state and counts are unchanged).
        new_after_expiry = ledger.complete(
            "T1", "A", generation=1, now=130,
            report_id="r2", outcome="mismatch")
        self.assertEqual(new_after_expiry.status, "rejected-not-held")
        self.assertEqual(ledger.status("T1")["accepted_report_count"], 1)
        # Same distinction on an unfinished, expired claim: a new
        # report is rejected-expired.
        fresh = trial_ledger()
        fresh.claim("T1", "A", now=100, lease=10)
        expired_new = fresh.complete("T1", "A", generation=1, now=130,
                                     report_id="r1", outcome="mismatch")
        self.assertEqual(expired_new.status, "rejected-expired")

    def test_05_display_name_change_keeps_same_persona(self):
        ledger = trial_ledger()
        ledger.claim("T1", "A", now=100, lease=10)
        ledger.rename_persona("P1", "朔（改名後）")
        result = ledger.complete("T1", "A", generation=1, now=105,
                                 report_id="r1", outcome="mismatch")
        self.assertEqual(result.status, "accepted")
        self.assertEqual(ledger.status("T1")["persona_id"], "P1")

    def test_06_old_version_pass_stays_in_history_new_is_unverified(self):
        ledger = trial_ledger()
        ledger.record_inspection("demo-v1", "pass")
        self.assertEqual(ledger.inspection_status("demo-v1"), "pass")
        self.assertEqual(ledger.inspection_history("demo-v1"), ["pass"])
        self.assertEqual(ledger.inspection_status("demo-v2"), "unverified")

    def test_07_only_current_version_inspection_pass_marks_it_passed(self):
        ledger = trial_ledger()
        ledger.claim("T1", "A", now=100, lease=10)
        ledger.complete("T1", "A", generation=1, now=105,
                        report_id="r1", outcome="mismatch")
        # Completion alone leaves the version awaiting judgment.
        self.assertEqual(ledger.status("T1")["state"],
                         "done-awaiting-judgment")
        self.assertEqual(ledger.inspection_status("demo-v1"), "unverified")
        ledger.record_inspection("demo-v1", "pass")
        self.assertEqual(ledger.inspection_status("demo-v1"), "pass")
        self.assertEqual(ledger.inspection_status("demo-v2"), "unverified")


class ClaimRulesTest(unittest.TestCase):
    """Claim-side rules not covered by the trial steps."""

    def test_claim_while_live_is_busy_and_keeps_generation(self):
        ledger = trial_ledger()
        ledger.claim("T1", "A", now=100, lease=10)
        busy = ledger.claim("T1", "B", now=105, lease=10)
        self.assertEqual(busy.status, "busy")
        self.assertEqual(busy.generation, 1)
        self.assertEqual(ledger.status("T1")["session_id"], "A")

    def test_same_session_reclaim_is_idempotent(self):
        ledger = trial_ledger()
        first = ledger.claim("T1", "A", now=100, lease=10)
        again = ledger.claim("T1", "A", now=105, lease=10)
        self.assertEqual(again.status, "already-held")
        self.assertEqual(again.generation, first.generation)
        self.assertEqual(again.deadline, first.deadline)

    def test_completion_for_unknown_task_is_rejected(self):
        ledger = trial_ledger()
        result = ledger.complete("T9", "A", generation=1, now=100,
                                 report_id="r1", outcome="mismatch")
        self.assertEqual(result.status, "rejected-unknown-task")

    def test_completion_after_done_is_rejected_not_held(self):
        ledger = trial_ledger()
        ledger.claim("T1", "A", now=100, lease=10)
        ledger.complete("T1", "A", generation=1, now=105,
                        report_id="r1", outcome="mismatch")
        second = ledger.complete("T1", "A", generation=1, now=106,
                                 report_id="r2", outcome="mismatch")
        self.assertEqual(second.status, "rejected-not-held")


if __name__ == "__main__":
    unittest.main()
