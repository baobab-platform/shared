"""Unit fixtures for the independently executed DEV-10 issuer (no credentials)."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dev10_qualification_issuer as issuer


class ReleaseApprovalTests(unittest.TestCase):
    def setUp(self):
        self.record = {"approver": "release-approver"}
        self.environment = {
            "name": "dev10-qualification",
            "id": 9876,
            "deployment_branch_policy": {"protected_branches": True,
                                         "custom_branch_policies": False},
            "protection_rules": [{
                "type": "required_reviewers",
                "prevent_self_review": True,
                "reviewers": [{
                    "type": "User",
                    "reviewer": {"id": 12345, "login": "release-approver"}
                }]
            }]
        }
        self.approvals = [{
            "state": "approved",
            "user": {"id": 12345, "login": "release-approver"},
            "comment": "Approved evaluator and policy pair",
            "environments": [{"id": 9876, "name": "dev10-qualification",
                              "updated_at": "2026-12-03T05:00:00Z"}]
        }]

    def test_configured_independent_approver_is_bound_to_run_approval(self):
        result = issuer.validate_release_approval(
            self.environment, self.approvals, self.record)
        self.assertEqual(result["approver_id"], 12345)
        self.assertEqual(result["approver"], "release-approver")
        self.assertEqual(result["environment_id"], 9876)
        self.assertEqual(result["approved_at"], "2026-12-03T05:00:00Z")

    def test_unconfigured_or_different_approver_is_rejected(self):
        approvals = [dict(self.approvals[0],
                          user={"id": 999, "login": "other-user"})]
        with self.assertRaises(ValueError):
            issuer.validate_release_approval(self.environment, approvals, self.record)

    def test_unapproved_or_wrong_environment_is_rejected(self):
        for approval in (
            dict(self.approvals[0], state="rejected"),
            dict(self.approvals[0], environments=[{"id": 9876, "name": "other"}]),
            dict(self.approvals[0], state="pending")
        ):
            with self.assertRaises(ValueError):
                issuer.validate_release_approval(
                    self.environment, [approval], self.record)

    def test_missing_reviewer_or_self_review_protection_is_rejected(self):
        environment = dict(self.environment, protection_rules=[])
        with self.assertRaises(ValueError):
            issuer.validate_release_approval(environment, self.approvals, self.record)
        environment = dict(self.environment,
                           deployment_branch_policy={"protected_branches": False,
                                                      "custom_branch_policies": True})
        with self.assertRaises(ValueError):
            issuer.validate_release_approval(environment, self.approvals, self.record)
        environment = {"name": "dev10-qualification",
                       "deployment_branch_policy": {"protected_branches": True,
                                                    "custom_branch_policies": False},
                       "protection_rules": [{
                           "type": "required_reviewers",
                           "prevent_self_review": False,
                           "reviewers": self.environment["protection_rules"][0]["reviewers"]
                       }]}
        with self.assertRaises(ValueError):
            issuer.validate_release_approval(environment, self.approvals, self.record)


class ProtectedInputTests(unittest.TestCase):
    def test_protected_evaluator_workflow_and_test_changes_block(self):
        for path in issuer.FILES:
            self.assertEqual(issuer.changed_protected_inputs([path]), [path])
        self.assertEqual(issuer.changed_protected_inputs([
            "packages/experience-charts/src/index.ts",
            "README.md"
        ]), [])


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
