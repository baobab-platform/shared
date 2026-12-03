"""Metadata-only tests for the DEV-10 Environment custody audit."""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import audit_dev10_environment_custody as audit


class EnvironmentCustodyAuditTests(unittest.TestCase):
    def setUp(self):
        self.responses = {
            "/repos/baobab-platform/shared/environments/dev10-qualification": {
                "id": 123,
                "can_admins_bypass": False,
                "deployment_branch_policy": {
                    "protected_branches": True,
                    "custom_branch_policies": False,
                },
                "protection_rules": [{
                    "type": "required_reviewers",
                    "prevent_self_review": True,
                    "reviewers": [{
                        "type": "User",
                        "reviewer": {"id": 456, "name": "release-approver"},
                    }],
                }],
            },
            "/repos/baobab-platform/shared/environments/dev10-qualification/secrets?per_page=100&page=1": {
                "total_count": 1, "secrets": [{"name": audit.SECRET_NAME}],
            },
            "/repos/baobab-platform/shared/actions/secrets?per_page=100&page=1": {
                "total_count": 0, "secrets": [],
            },
            "/orgs/baobab-platform/actions/secrets?per_page=100&page=1": {
                "total_count": 0, "secrets": [],
            },
            "/users/release-approver": {"id": 456, "login": "release-approver"},
        }

    def run_audit(self):
        def fake_request(token, path):
            return self.responses[path]
        with patch.object(audit, "request", side_effect=fake_request):
            return audit.audit("metadata-only-token", "baobab-platform/shared",
                               "dev10-qualification", "release-approver")

    def test_complete_non_secret_custody_witness(self):
        result = self.run_audit()
        self.assertEqual(result["result"], "PASS")
        self.assertFalse(result["secret_values_read"])
        self.assertFalse(result["secret_values_emitted"])
        self.assertTrue(all(result["checks"].values()))
        rendered = str(result)
        self.assertNotIn("private-key-value", rendered)

    def test_repository_duplicate_fails_closed(self):
        self.responses[
            "/repos/baobab-platform/shared/actions/secrets?per_page=100&page=1"
        ] = {"total_count": 1, "secrets": [{"name": audit.SECRET_NAME}]}
        result = self.run_audit()
        self.assertEqual(result["result"], "FAIL")
        self.assertFalse(result["checks"]["repository_secret_absent"])

    def test_organisation_duplicate_fails_closed(self):
        self.responses[
            "/orgs/baobab-platform/actions/secrets?per_page=100&page=1"
        ] = {"total_count": 1, "secrets": [{"name": audit.SECRET_NAME}]}
        result = self.run_audit()
        self.assertEqual(result["result"], "FAIL")
        self.assertFalse(result["checks"]["organisation_secret_absent"])

    def test_missing_environment_secret_fails_closed(self):
        self.responses[
            "/repos/baobab-platform/shared/environments/dev10-qualification/secrets?per_page=100&page=1"
        ] = {"total_count": 0, "secrets": []}
        result = self.run_audit()
        self.assertEqual(result["result"], "FAIL")
        self.assertFalse(result["checks"]["environment_secret_present"])

    def test_missing_reviewer_or_environment_protection_fails_closed(self):
        self.responses[
            "/repos/baobab-platform/shared/environments/dev10-qualification"
        ]["protection_rules"] = []
        result = self.run_audit()
        self.assertEqual(result["result"], "FAIL")
        self.assertFalse(result["checks"]["expected_independent_reviewer_configured"])
        self.assertFalse(result["checks"]["prevent_self_review_enabled"])

    def test_unobservable_scope_is_not_reported_as_absent(self):
        def denied(token, path):
            if path.startswith("/orgs/"):
                raise audit.AuditError("GitHub API returned HTTP 403 for organisation secret metadata")
            return self.responses[path]
        with patch.object(audit, "request", side_effect=denied):
            with self.assertRaises(audit.AuditError):
                audit.audit("metadata-only-token", "baobab-platform/shared",
                            "dev10-qualification", "release-approver")


if __name__ == "__main__":
    unittest.main()
