"""Unit fixtures for the independently executed DEV-10 issuer (no credentials)."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dev10_qualification_issuer as issuer


class DecisionTests(unittest.TestCase):
    def test_required(self):
        self.assertEqual(issuer.decide("REQUIRED", ["success"] * 5, "failure", [], False)[0],
                         "failure")
        self.assertEqual(issuer.decide("REQUIRED", ["success"] * 5, "failure", [], True)[0],
                         "action_required")
        for result in ("cancelled", "skipped", "", "unknown"):
            self.assertEqual(issuer.decide("REQUIRED", ["success"] * 5, result, [], False)[0],
                             "action_required")
        self.assertEqual(issuer.decide("REQUIRED", ["success"] * 5, "success", [], False)[0],
                         "success")

    def test_chart_scope(self):
        route = "CANDIDATE_NOT_APPLICABLE"
        self.assertEqual(issuer.decide(route, ["success"] * 5, "failure",
                                       ["success"] * 2, True)[0], "success")
        self.assertEqual(issuer.decide(route, ["success"] * 5, "failure",
                                       ["success"] * 2, False)[0], "failure")
        self.assertEqual(issuer.decide(route, ["success"] * 5, "failure",
                                       ["failure", "success"], True)[0], "failure")
        for outcome in ([], ["success"], ["success", "skipped"]):
            self.assertEqual(issuer.decide(route, ["success"] * 5, "failure", outcome, True)[0],
                             "action_required")

    def test_engineering_failure_and_incomplete(self):
        for route in ("REQUIRED", "CANDIDATE_NOT_APPLICABLE"):
            self.assertEqual(issuer.decide(route, ["success", "failure"], "success",
                                           ["success"] * 2, True)[0], "failure")
            for value in ("cancelled", "skipped", "", None):
                self.assertEqual(issuer.decide(route, ["success", value], "success",
                                               ["success"] * 2, True)[0], "action_required")
        with self.assertRaises(ValueError):
            issuer.decide("UNKNOWN", ["success"], "success", [], False)

    def test_required_provider_unavailable_is_blocked(self):
        self.assertEqual(issuer.decide("REQUIRED", ["success"] * 5,
                                       "failure", [], True)[0], "action_required")
        self.assertEqual(issuer.decide("REQUIRED", ["success"] * 5,
                                       "failure", [], False)[0], "failure")
        for value in ("cancelled", "skipped", "", None):
            self.assertEqual(issuer.decide("REQUIRED", ["success"] * 5,
                                           value, [], False)[0], "action_required")

    def test_experience_failure_and_incomplete(self):
        self.assertEqual(issuer.decide("CANDIDATE_NOT_APPLICABLE", ["success"] * 5,
                                       "failure", ["failure", "success"], True)[0], "failure")
        for outcomes in ([], ["success"], ["success", "skipped"], ["success", None]):
            self.assertEqual(issuer.decide("CANDIDATE_NOT_APPLICABLE", ["success"] * 5,
                                           "failure", outcomes, True)[0], "action_required")

    def test_executed_source_failure_not_excused(self):
        job = {"conclusion": "failure", "steps": [
            {"name": "Run actions/checkout@pin", "conclusion": "success"},
            {"name": "Run actions/checkout@pin", "conclusion": "failure"},
            {"name": "Run python3 -B scripts/check_dev10_matrix.py", "conclusion": "skipped"}]}
        self.assertTrue(issuer.source_acquisition_blocked(job))
        job["steps"][2]["conclusion"] = "failure"
        self.assertFalse(issuer.source_acquisition_blocked(job))
        job["steps"][2]["conclusion"] = "skipped"
        job["steps"][1]["conclusion"] = "success"
        self.assertFalse(issuer.source_acquisition_blocked(job))

    def test_exact_run_binding(self):
        base, head = "a" * 40, "b" * 40
        repo = {"id": issuer.REPO_ID}
        run = {"event": "pull_request", "head_sha": head, "path": ".github/workflows/ci.yml",
               "repository": repo, "head_repository": repo, "pull_requests": [{
                   "number": 494, "base": {"sha": base, "ref": "main", "repo": repo},
                   "head": {"sha": head, "repo": repo}}]}
        self.assertTrue(issuer.run_bound(run, 494, base, head, run["path"]))
        self.assertFalse(issuer.run_bound(run, 495, base, head, run["path"]))
        self.assertFalse(issuer.run_bound(run, 494, "c" * 40, head, run["path"]))
        self.assertFalse(issuer.run_bound(run, 494, base, "c" * 40, run["path"]))
        self.assertFalse(issuer.run_bound(run, 494, base, head, ".github/workflows/other.yml"))
        run["head_repository"] = {"id": 0}
        self.assertFalse(issuer.run_bound(run, 494, base, head, run["path"]))


if __name__ == "__main__":
    unittest.main()
