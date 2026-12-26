import json
import os
import tempfile
import unittest
from pathlib import Path

from patching.cli import EXIT_CLEAN, EXIT_FINDINGS, EXIT_INPUT_ERROR, main
from patching.inventory import Instance, Inventory, Stage
from patching.rules import Policy, lint, plan_rollout

HERE = Path(__file__).resolve().parent.parent
STAGES = (Stage(1, "canary"), Stage(2, "wave-1"))


def instance(name="web-01", group="web", stage="canary", checkin=0.5, critical=0, reboot=0.0):
    return Instance(name, group, stage, checkin, critical, reboot, "ORACLE_LINUX_9")


def inventory(instances, stages=STAGES):
    return Inventory(generated_at="2026-12-26T00:00:00Z", environment="prod", stages=stages, instances=tuple(instances))


def codes(report):
    return sorted({finding.code for finding in report.findings})


class CleanTests(unittest.TestCase):
    def test_a_healthy_estate_has_no_findings(self):
        report = lint(inventory([
            instance("web-01", group="web", stage="canary"),
            instance("db-01", group="db", stage="wave-1"),
        ]))
        self.assertEqual(report.findings, ())
        self.assertEqual(report.instances, 2)


class InstanceRuleTests(unittest.TestCase):
    def test_pat001_for_a_silent_agent(self):
        self.assertIn("PAT001", codes(lint(inventory([instance("a", checkin=10.0), instance("b", stage="wave-1")]))))

    def test_pat002_for_critical_updates_older_than_policy(self):
        self.assertIn("PAT002", codes(lint(inventory([instance("a", checkin=9.0, critical=3), instance("b", stage="wave-1")]))))

    def test_recent_critical_updates_do_not_fire_pat002(self):
        self.assertNotIn("PAT002", codes(lint(inventory([instance("a", checkin=1.0, critical=3), instance("b", stage="wave-1")]))))

    def test_pat003_for_a_reboot_waiting_too_long(self):
        self.assertIn("PAT003", codes(lint(inventory([instance("a", reboot=5.0), instance("b", stage="wave-1")]))))

    def test_a_short_reboot_wait_is_fine(self):
        self.assertNotIn("PAT003", codes(lint(inventory([instance("a", reboot=0.5), instance("b", stage="wave-1")]))))

    def test_pat004_for_an_empty_stage(self):
        self.assertIn("PAT004", codes(lint(inventory([instance("a"), instance("b")]))))

    def test_pat005_when_one_stage_holds_most_of_the_estate(self):
        members = [instance(f"web-{index}") for index in range(5)] + [instance("db-1", stage="wave-1")]
        report = lint(inventory(members))
        self.assertIn("PAT005", codes(report))

    def test_pat007_when_a_group_spans_two_stages(self):
        report = lint(inventory([instance("a", stage="canary"), instance("b", stage="wave-1")]))
        self.assertIn("PAT007", codes(report))

    def test_a_group_in_one_stage_is_fine(self):
        report = lint(inventory([
            instance("a", stage="canary"),
            instance("b", stage="canary"),
            instance("c", stage="wave-1", group="db"),
        ]))
        self.assertNotIn("PAT007", codes(report))


class RolloutTests(unittest.TestCase):
    def test_no_instances_means_no_windows(self):
        rollout = plan_rollout(0, Policy())
        self.assertEqual(rollout.windows, 0)
        self.assertEqual(rollout.batches, 0)

    def test_batches_round_up(self):
        rollout = plan_rollout(6, Policy(max_batch=5))
        self.assertEqual(rollout.batches, 2)

    def test_batches_per_window_follows_the_window(self):
        policy = Policy(max_batch=5, window_minutes=120, reboot_minutes=8)
        rollout = plan_rollout(12, policy)
        self.assertEqual(rollout.batches_per_window, 3)
        self.assertEqual(rollout.windows, 1)

    def test_a_slow_reboot_needs_more_windows(self):
        policy = Policy(max_batch=5, window_minutes=60, reboot_minutes=20)
        rollout = plan_rollout(20, policy)
        self.assertEqual(rollout.batches_per_window, 1)
        self.assertEqual(rollout.windows, 4)

    def test_a_negative_count_is_refused(self):
        with self.assertRaises(ValueError):
            plan_rollout(-1, Policy())

    def test_the_report_carries_the_rollout(self):
        report = lint(inventory([
            instance("a", critical=2),
            instance("b", stage="wave-1"),
            instance("c", stage="wave-1", reboot=4.0),
        ]))
        self.assertEqual(report.rollout.instances, 2)


class PolicyTests(unittest.TestCase):
    def test_the_defaults(self):
        policy = Policy()
        self.assertEqual(policy.max_batch, 5)
        self.assertEqual(policy.window_minutes, 120)

    def test_a_policy_file_is_read(self):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump({"max_batch": 2, "window_minutes": 60, "reboot_minutes": 15, "max_checkin_days": 1}, handle)
        handle.close()
        try:
            policy = Policy.from_file(handle.name)
        finally:
            os.unlink(handle.name)
        self.assertEqual(policy.max_batch, 2)
        self.assertEqual(policy.window_minutes, 60)
        self.assertEqual(policy.max_checkin_days, 1)

    def test_a_bad_batch_size_is_refused(self):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump({"max_batch": 0}, handle)
        handle.close()
        try:
            with self.assertRaises(ValueError):
                Policy.from_file(handle.name)
        finally:
            os.unlink(handle.name)

    def test_a_short_window_is_refused(self):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump({"window_minutes": 5}, handle)
        handle.close()
        try:
            with self.assertRaises(ValueError):
                Policy.from_file(handle.name)
        finally:
            os.unlink(handle.name)


class ReportTests(unittest.TestCase):
    def test_findings_are_sorted_by_severity(self):
        report = lint(inventory([
            instance("a", checkin=12.0),
            instance("b", stage="wave-1", reboot=5.0),
        ]))
        self.assertEqual(report.findings[0].severity, "high")

    def test_counts_and_filtering(self):
        report = lint(inventory([instance("a", checkin=12.0), instance("b", stage="wave-1")]))
        self.assertGreaterEqual(report.counts["high"], 1)
        self.assertTrue(report.at_or_above("high"))

    def test_the_report_serialises(self):
        payload = lint(inventory([instance("a"), instance("b", stage="wave-1")])).as_dict()
        self.assertEqual(payload["environment"], "prod")
        self.assertIn("rollout", payload)


class CliTests(unittest.TestCase):
    def test_the_sample_estate_reports_findings(self):
        code = main([str(HERE / "samples" / "inventory.json"), "--policy", str(HERE / "samples" / "policy.json"), "--fail-on", "high"])
        self.assertEqual(code, EXIT_FINDINGS)

    def test_json_output_is_clean(self):
        self.assertEqual(main([str(HERE / "samples" / "inventory.json"), "--json"]), EXIT_CLEAN)

    def test_a_missing_inventory_is_an_input_error(self):
        self.assertEqual(main([str(HERE / "samples" / "nope.json")]), EXIT_INPUT_ERROR)


if __name__ == "__main__":
    unittest.main()
