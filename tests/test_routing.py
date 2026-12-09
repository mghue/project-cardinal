"""Offline policy checks. These do not establish real model execution."""
import json
import unittest
from a3_assistant.routing import Availability, Decision, Route, Task, audit_record, choose


class RoutingTests(unittest.TestCase):
    def test_local_only_cannot_leak_when_laptop_offline(self):
        result = choose(Task("private_extract", 500, local_only=True), Availability(False, True))
        self.assertEqual(result.route, Route.UNAVAILABLE)

    def test_local_only_cannot_overflow_to_cloud(self):
        result = choose(Task("private_extract", 65536, local_only=True), Availability(True, True))
        self.assertEqual(result.route, Route.UNAVAILABLE)

    def test_simple_task_runs_locally(self):
        result = choose(Task("short_summary", 500, simple=True), Availability(True, True))
        self.assertEqual(result.route, Route.LOCAL)

    def test_reasoning_overrides_simple_hint(self):
        result = choose(Task("planning", 1000, simple=True, reasoning_heavy=True), Availability(True, True))
        self.assertEqual(result.route, Route.CLOUD)

    def test_output_budget_counts_toward_context(self):
        result = choose(Task("summary", 64000, simple=True), Availability(True, True))
        self.assertEqual(result.reason, "local_context_exceeded")
        self.assertEqual(result.route, Route.CLOUD)

    def test_simulated_rate_limit_is_reversible(self):
        task = Task("planning", 1000, reasoning_heavy=True)
        self.assertEqual(choose(task, Availability(True, True, simulate_cloud_429=True)).route, Route.LOCAL)
        self.assertEqual(choose(task, Availability(True, True)).route, Route.CLOUD)

    def test_both_providers_unavailable(self):
        self.assertEqual(choose(Task("summary", 500), Availability(False, False)).route, Route.UNAVAILABLE)

    def test_success_log_needs_model_evidence(self):
        with self.assertRaises(ValueError):
            audit_record(Task("summary", 500), Decision(Route.LOCAL, "simple_task"),
                         actual_model=None, succeeded=True, latency_ms=12)

    def test_structured_audit_output(self):
        record = json.loads(audit_record(Task("summary", 500), Decision(Route.LOCAL, "simple_task"),
                                        actual_model="test-model", succeeded=True, latency_ms=12))
        self.assertEqual(record["actual_model"], "test-model")
        self.assertNotIn("messages", record)


if __name__ == "__main__":
    unittest.main()
