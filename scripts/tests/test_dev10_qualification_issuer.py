"""Unit fixtures for the independently executed DEV-10 issuer (no credentials)."""
import re
import urllib.error
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dev10_qualification_issuer as issuer


class ProviderOutageTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parents[2]
        self.action_sha, self.provider_ref = issuer.provider_checkout_contract(self.root)
        self.job = {
            "id": 144006327941, "check_run_id": 144006327941,
            "conclusion": "failure",
            "steps": [
                {"name": "Run actions/checkout@" + self.action_sha, "conclusion": "success"},
                {"name": "Run actions/checkout@" + self.action_sha, "conclusion": "failure"},
                {"name": "Run python3 -B scripts/check_dev10_matrix.py --provider-root .dev10-provider",
                 "conclusion": "skipped"}
            ]
        }
        fatal = ("fatal: unable to access 'https://github.com/baobab-platform/baobab-dev/': "
                 "The requested URL returned error: 403")
        self.log = "\n".join([
            "##[group]Run actions/checkout@" + self.action_sha,
            "repository: baobab-platform/shared",
            "##[group]Run actions/checkout@" + self.action_sha,
            "with:",
            "  repository: baobab-platform/baobab-dev",
            "  ref: " + self.provider_ref,
            "  path: .dev10-provider",
            "  persist-credentials: false",
            "##[group]Getting Git version info",
            "remote: Access to this repository has been disabled by GitHub staff.",
            "##[error]" + fatal,
            "##[group]Removing auth"
        ])

    def test_only_exact_staff_disabled_provider_checkout_is_accepted(self):
        from unittest.mock import patch
        self.assertTrue(issuer.provider_checkout_log_matches(self.root, self.job, self.log))
        with patch.object(issuer, "fetch_job_logs", return_value=self.log):
            evidence = issuer.source_acquisition_evidence("token", self.root, self.job)
        self.assertTrue(evidence["verified_outage"])
        self.assertEqual(evidence["classification"],
                         "GITHUB_STAFF_DISABLED_PROVIDER_REPOSITORY_HTTP_403")
        self.assertEqual(evidence["http_status"], 403)
        self.assertRegex(evidence["job_log_sha256"], r"^[0-9a-f]{64}$")

    def test_wrong_target_ref_and_non_403_fail_closed(self):
        from unittest.mock import patch
        for changed in (
            self.log.replace("baobab-platform/baobab-dev", "baobab-platform/other"),
            self.log.replace("ref: " + self.provider_ref, "ref: " + "0" * 40),
            self.log.replace("ref: " + self.provider_ref, "ref: invalid-ref"),
            self.log.replace("error: 403", "error: 404"),
            self.log.replace("Access to this repository has been disabled by GitHub staff.",
                             "Repository not found"),
            self.log.replace("remote: Access to this repository has been disabled by GitHub staff.",
                             "fatal: unable to access: Could not resolve host")
        ):
            self.assertFalse(issuer.provider_checkout_log_matches(self.root, self.job, changed))
            with patch.object(issuer, "fetch_job_logs", return_value=changed):
                self.assertIsNone(issuer.source_acquisition_blocked(
                    "token", self.root, self.job))

    def test_validator_execution_or_failure_is_never_excused(self):
        from unittest.mock import patch
        job = dict(self.job, steps=[dict(step) for step in self.job["steps"]])
        for conclusion in ("success", "failure"):
            job["steps"][2]["conclusion"] = conclusion
            self.assertFalse(issuer.provider_checkout_log_matches(self.root, job, self.log))
            with patch.object(issuer, "fetch_job_logs", return_value=self.log):
                self.assertFalse(issuer.source_acquisition_blocked("token", self.root, job))

    def test_unrecognised_checkout_failure_is_blocked_not_exempted(self):
        from unittest.mock import patch
        altered = self.log.replace("error: 403", "error: 404")
        with patch.object(issuer, "fetch_job_logs", return_value=altered):
            self.assertIsNone(issuer.source_acquisition_blocked("token", self.root, self.job))

    def test_unavailable_logs_are_unverified_not_an_outage_exception(self):
        from unittest.mock import patch
        with patch.object(issuer, "fetch_job_logs",
                          side_effect=urllib.error.URLError("log endpoint unavailable")):
            self.assertIsNone(issuer.source_acquisition_blocked("token", self.root, self.job))


class TokenLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.installation = {
            "app_id": issuer.APP_ID,
            "account": {"login": "baobab-platform"},
            "repository_selection": "selected",
            "suspended_at": None,
            "permissions": {
                "actions": "read", "checks": "write", "contents": "read",
                "metadata": "read", "pull_requests": "read"
            }
        }
        self.token_permissions = {
            "actions": "read", "checks": "write", "contents": "read",
            "metadata": "read", "pull_requests": "read"
        }

    def run_auth(self, token_response, repository_response=None):
        from types import SimpleNamespace
        from unittest.mock import patch
        responses = [
            {"id": issuer.APP_ID, "slug": "baobab-qualification"},
            self.installation,
            token_response
        ]
        if repository_response is not None:
            responses.append(repository_response)
        calls = []
        def fake_api(token, path, method="GET", payload=None):
            calls.append((path, method))
            if path == "/installation/token" and method == "DELETE":
                return None
            return responses.pop(0)
        with patch.object(issuer, "api", side_effect=fake_api), \
             patch.object(issuer.subprocess, "run",
                          return_value=SimpleNamespace(stdout=b"signature")):
            result = None
            error = None
            try:
                result = issuer.authenticate("test-private-key")
            except ValueError as caught:
                error = caught
        return result, error, calls

    def test_permission_failure_revokes_created_token(self):
        result, error, calls = self.run_auth(
            {"token": "short-lived-token", "permissions": {"checks": "read"}})
        self.assertIsNone(result)
        self.assertIsInstance(error, ValueError)
        self.assertEqual(calls[-1], ("/installation/token", "DELETE"))

    def test_repository_scope_failure_revokes_created_token(self):
        result, error, calls = self.run_auth(
            {"token": "short-lived-token", "permissions": self.token_permissions},
            {"total_count": 2, "repositories": [{"id": issuer.REPO_ID}, {"id": 99}]})
        self.assertIsNone(result)
        self.assertIsInstance(error, ValueError)
        self.assertEqual(calls[-1], ("/installation/token", "DELETE"))

    def test_preprovisioned_statuses_grant_is_not_requested(self):
        self.installation["permissions"]["statuses"] = "write"
        result, error, calls = self.run_auth(
            {"token": "short-lived-token", "permissions": self.token_permissions},
            {"total_count": 1, "repositories": [{"id": issuer.REPO_ID}]})
        self.assertEqual(result, "short-lived-token")
        self.assertIsNone(error)
        self.assertNotIn(("/installation/token", "DELETE"), calls)

    def test_successful_authentication_returns_scoped_token_without_early_revoke(self):
        result, error, calls = self.run_auth(
            {"token": "short-lived-token", "permissions": self.token_permissions},
            {"total_count": 1, "repositories": [{"id": issuer.REPO_ID}]})
        self.assertEqual(result, "short-lived-token")
        self.assertIsNone(error)
        self.assertNotIn(("/installation/token", "DELETE"), calls)


class WorkflowFailureContractTests(unittest.TestCase):
    def test_only_provider_failure_or_skip_explains_dev10_workflow_failure(self):
        self.assertTrue(issuer.dev10_workflow_failure_explained(
            "success", "success", "success"))
        self.assertTrue(issuer.dev10_workflow_failure_explained(
            "failure", "failure", "failure"))
        self.assertTrue(issuer.dev10_workflow_failure_explained(
            "failure", "skipped", "failure"))
        self.assertFalse(issuer.dev10_workflow_failure_explained(
            "failure", "success", "failure"))
        self.assertFalse(issuer.dev10_workflow_failure_explained(
            "failure", "failure", "success"))
        self.assertFalse(issuer.dev10_workflow_failure_explained(
            "cancelled", "failure", "failure"))


class CandidateAggregateLogTests(unittest.TestCase):
    def test_candidate_log_must_show_exact_component_results_and_execution(self):
        job = {
            "conclusion": "failure",
            "steps": [{
                "name": "Evaluate existing DEV-10 evidence without granting authority",
                "conclusion": "failure"
            }]
        }
        log = "\n".join([
            "2026-12-03T05:00:00Z source-matrix=failure",
            "2026-12-03T05:00:00Z independent-regressions=success",
            "2026-12-03T05:00:00Z private-consumer=success",
            "::error::DEV-10 evidence incomplete or unsuccessful; no qualification granted"
        ])
        self.assertTrue(issuer.candidate_aggregate_log_matches(
            job, "failure", "success", "success", "failure", log))
        self.assertFalse(issuer.candidate_aggregate_log_matches(
            job, "success", "success", "success", "failure", log))
        self.assertFalse(issuer.candidate_aggregate_log_matches(
            job, "failure", "failure", "success", "failure", log))
        skipped = {"conclusion": "failure", "steps": [{
            "name": "Evaluate existing DEV-10 evidence without granting authority",
            "conclusion": "skipped"
        }]}
        self.assertFalse(issuer.candidate_aggregate_log_matches(
            skipped, "failure", "success", "success", "failure", log))

    def test_success_candidate_log_requires_explicit_candidate_only_message(self):
        job = {
            "conclusion": "success",
            "steps": [{
                "name": "Evaluate existing DEV-10 evidence without granting authority",
                "conclusion": "success"
            }]
        }
        log = "\n".join([
            "2026-12-03T05:00:00Z source-matrix=success",
            "2026-12-03T05:00:00Z independent-regressions=success",
            "2026-12-03T05:00:00Z private-consumer=success",
            "DEV-10 evidence aggregate passed; candidate only, not protected applicability or programme acceptance"
        ])
        self.assertTrue(issuer.candidate_aggregate_log_matches(
            job, "success", "success", "success", "success", log))
        self.assertFalse(issuer.candidate_aggregate_log_matches(
            job, "success", "success", "success", "success", log.replace(
                "candidate only, not protected applicability or programme acceptance", "passed")))


class CandidateAggregateTests(unittest.TestCase):
    def test_candidate_result_must_match_all_component_jobs(self):
        self.assertTrue(issuer.candidate_aggregate_consistent(
            "success", "success", "success", "success"))
        self.assertTrue(issuer.candidate_aggregate_consistent(
            "failure", "success", "success", "failure"))
        self.assertTrue(issuer.candidate_aggregate_consistent(
            "skipped", "success", "success", "failure"))
        self.assertFalse(issuer.candidate_aggregate_consistent(
            "failure", "success", "success", "success"))
        self.assertFalse(issuer.candidate_aggregate_consistent(
            "success", "success", "success", "failure"))
        self.assertFalse(issuer.candidate_aggregate_consistent(
            "success", "success", "success", "skipped"))


class WorkflowDispatchTests(unittest.TestCase):
    def test_workflow_run_passes_associated_pr_source_head(self):
        root = Path(__file__).resolve().parents[2]
        workflow = (root / "docs/engineering/templates/dev10-qualification-issuer.yml").read_text()
        self.assertIn(
            "HEAD_SHA: ${{ inputs.head || github.event.workflow_run.pull_requests[0].head.sha }}",
            workflow)
        self.assertNotIn(
            "HEAD_SHA: ${{ inputs.head || github.event.workflow_run.head_sha }}",
            workflow)


class TerminalEvidenceTests(unittest.TestCase):
    def make_run(self, conclusion="success", created="2026-12-03T05:00:00Z", attempt=1):
        source_head, run_head, base = "b" * 40, "c" * 40, "a" * 40
        association = {
            "number": 501,
            "base": {"ref": "main", "sha": base, "repo": {"id": issuer.REPO_ID}},
            "head": {"ref": "feature", "sha": source_head, "repo": {"id": issuer.REPO_ID}}
        }
        return {
            "id": 1, "created_at": created, "status": "completed",
            "conclusion": conclusion, "run_attempt": attempt,
            "path": ".github/workflows/ci.yml", "event": "pull_request",
            "head_branch": "feature", "head_sha": run_head,
            "repository": {"id": issuer.REPO_ID},
            "head_repository": {"id": issuer.REPO_ID},
            "pull_requests": [association]
        }

    def test_run_binding_keeps_source_and_top_level_run_sha_distinct(self):
        run = self.make_run()
        self.assertNotEqual(run["head_sha"], run["pull_requests"][0]["head"]["sha"])
        self.assertTrue(issuer.run_bound(
            run, 501, "a" * 40, "b" * 40, "feature", ".github/workflows/ci.yml"))
        self.assertFalse(issuer.run_bound(
            run, 502, "a" * 40, "b" * 40, "feature", ".github/workflows/ci.yml"))
        self.assertFalse(issuer.run_bound(
            run, 501, "d" * 40, "b" * 40, "feature", ".github/workflows/ci.yml"))
        self.assertFalse(issuer.run_bound(
            run, 501, "a" * 40, "d" * 40, "feature", ".github/workflows/ci.yml"))
        fork = dict(run, head_repository={"id": 999})
        self.assertFalse(issuer.run_bound(
            fork, 501, "a" * 40, "b" * 40, "feature", ".github/workflows/ci.yml"))
        self.assertFalse(issuer.run_bound(
            run, 501, "a" * 40, "b" * 40, "feature", ".github/workflows/other.yml"))

    def test_jobs_for_selects_by_pr_association_not_top_level_sha(self):
        from unittest.mock import patch
        run = self.make_run()
        workflow_listing = {"total_count": 1, "workflow_runs": [run]}
        job = {"id": 2, "name": "Canonical CI / Result", "run_id": 1,
               "head_sha": run["head_sha"], "status": "completed", "run_attempt": 1,
               "conclusion": "success"}
        jobs_listing = {"total_count": 1, "jobs": [job]}
        calls = []
        def fake_api(token, path, method="GET", payload=None):
            calls.append(path)
            return workflow_listing if "/actions/workflows/" in path else jobs_listing
        with patch.object(issuer, "api", side_effect=fake_api):
            actual_run, jobs = issuer.jobs_for("token", 501, "a" * 40, "b" * 40, "feature", "ci.yml")
        self.assertNotIn("head_sha=", calls[0])
        self.assertIn("branch=feature", calls[0])
        self.assertEqual(actual_run["head_sha"], "c" * 40)
        self.assertEqual(jobs["Canonical CI / Result"]["source_head_sha"], "b" * 40)
        self.assertEqual(jobs["Canonical CI / Result"]["workflow_run_head_sha"], "c" * 40)
        receipt = issuer.workflow_receipt(actual_run, "a" * 40, "b" * 40)
        self.assertEqual(receipt["workflow_run_head_sha"], "c" * 40)
        self.assertEqual(receipt["source_head_sha"], "b" * 40)
        self.assertEqual(receipt["base_sha"], "a" * 40)

    def test_latest_bound_run_sha_returns_top_level_sha_for_source_associated_pr(self):
        from unittest.mock import patch
        run = self.make_run()
        with patch.object(issuer, "api", return_value={
            "total_count": 1, "workflow_runs": [run]
        }):
            self.assertEqual(
                issuer.latest_bound_run_sha("token", 501, "a" * 40, "b" * 40, "feature"),
                "c" * 40)

    def test_jobs_for_rejects_nonterminal_workflow_conclusion(self):
        from unittest.mock import patch
        run = self.make_run(conclusion="cancelled")
        listing = {"total_count": 1, "workflow_runs": [run]}
        with patch.object(issuer, "api", return_value=listing):
            with self.assertRaises(ValueError):
                issuer.jobs_for("token", 501, "a" * 40, "b" * 40, "feature", "ci.yml")

    def test_jobs_for_does_not_fall_back_to_older_success_when_newer_run_pending(self):
        from unittest.mock import patch
        older = self.make_run(conclusion="success", created="2026-12-03T04:00:00Z")
        newer = self.make_run(conclusion=None, created="2026-12-03T05:30:00Z")
        newer["status"] = "in_progress"
        listing = {"total_count": 2, "workflow_runs": [older, newer]}
        with patch.object(issuer, "api", return_value=listing):
            with self.assertRaises(ValueError):
                issuer.jobs_for("token", 501, "a" * 40, "b" * 40, "feature", "ci.yml")

    def test_jobs_for_rejects_duplicate_named_jobs(self):
        from unittest.mock import patch
        run = self.make_run()
        workflow_listing = {"total_count": 1, "workflow_runs": [run]}
        job = {"id": 2, "name": "Canonical CI / Result", "run_id": 1,
               "head_sha": run["head_sha"], "status": "completed", "run_attempt": 1,
               "conclusion": "success"}
        jobs_listing = {"total_count": 2, "jobs": [job, dict(job, id=3)]}
        with patch.object(issuer, "api", side_effect=[workflow_listing, jobs_listing]):
            with self.assertRaises(ValueError):
                issuer.jobs_for("token", 501, "a" * 40, "b" * 40, "feature", "ci.yml")

    def test_jobs_for_rejects_stale_attempt(self):
        from unittest.mock import patch
        run = self.make_run(attempt=2)
        workflow_listing = {"total_count": 1, "workflow_runs": [run]}
        stale_job = {"id": 2, "name": "Canonical CI / Result", "run_id": 1,
                     "head_sha": run["head_sha"], "status": "completed",
                     "run_attempt": 1, "conclusion": "success"}
        jobs_listing = {"total_count": 1, "jobs": [stale_job]}
        with patch.object(issuer, "api", side_effect=[workflow_listing, jobs_listing]):
            with self.assertRaises(ValueError):
                issuer.jobs_for("token", 501, "a" * 40, "b" * 40, "feature", "ci.yml")

    def test_checked_job_binds_check_run_id_sha_and_conclusion(self):
        from unittest.mock import patch
        source_head, run_head = "b" * 40, "c" * 40
        job = {"id": 2, "name": "Canonical CI / Result", "conclusion": "success",
               "source_head_sha": source_head, "workflow_run_head_sha": run_head,
               "head_sha": run_head, "run_attempt": 1, "workflow_run_attempt": 1}
        check = {"id": 2, "app": {"id": issuer.ACTIONS_ID}, "name": job["name"],
                 "head_sha": run_head, "status": "completed", "conclusion": "success"}
        with patch.object(issuer, "api", return_value=check):
            result = issuer.checked_job(
                "token", {job["name"]: job}, job["name"], source_head)
        self.assertEqual(result["check_run_id"], 2)
        self.assertEqual(result["check_conclusion"], "success")
        with self.assertRaises(ValueError):
            issuer.checked_job("token", {}, job["name"], source_head)

        for change in (
            {"head_sha": source_head},
            {"conclusion": "failure"},
            {"name": "wrong context"},
            {"app": {"id": 999}}
        ):
            invalid = dict(check, **change)
            with patch.object(issuer, "api", return_value=invalid):
                with self.assertRaises(ValueError):
                    issuer.checked_job(
                        "token", {job["name"]: job}, job["name"], source_head)


class CheckPublicationTests(unittest.TestCase):
    def test_summary_contains_real_newlines_and_creates_check(self):
        from unittest.mock import patch
        source_head, base, check_sha = "b" * 40, "a" * 40, "c" * 40
        existing = {"total_count": 0, "check_runs": []}
        created = {"id": 77, "app": {"id": issuer.APP_ID}, "head_sha": check_sha,
                   "name": issuer.CONTEXT, "conclusion": "success",
                   "external_id": "res02:501:" + base + ":" + source_head + ":" + check_sha}
        calls = []
        def fake_api(token, path, method="GET", payload=None):
            calls.append((path, method, payload))
            return existing if method == "GET" else created
        with patch.object(issuer, "api", side_effect=fake_api):
            check = issuer.upsert_qualification_check(
                "token", 501, base, source_head, check_sha, "success", "passed", {"decision": "PASS"})
        self.assertEqual(check["id"], 77)
        summary = calls[1][2]["output"]["summary"]
        self.assertIn("\n", summary)
        self.assertNotIn("\\n", summary)

    def test_valid_evidence_publishes_on_workflow_test_sha_not_source_head(self):
        from unittest.mock import patch
        base, source_head, run_sha = "a" * 40, "b" * 40, "c" * 40
        pr = {"merge_commit_sha": "d" * 40}
        record = {
            "approval_reference": "https://github.com/baobab-platform/shared/pull/500#pullrequestreview-900",
            "custodian": "shared-release-custody", "revocation_source": "authority record",
            "effective_at": "2026-12-03T00:00:00Z", "expires_at": "2026-12-10T00:00:00Z",
            "evaluator_commit": "e" * 40,
            "sha256": {
                "scripts/dev10_qualification_issuer.py": "1" * 64,
                "scripts/dev10_gate_routing.py": "2" * 64
            }
        }
        evidence = {"qualification_check_sha": run_sha}
        with patch.dict(issuer.os.environ, {"GITHUB_SHA": base}):
            with patch.object(issuer, "bound_pr", return_value=pr):
                with patch.object(issuer, "evaluate",
                                  return_value=("success", "passed", {}, evidence)):
                    with patch.object(issuer, "read_authority", return_value=record):
                        with patch.object(issuer, "verify_release_approval",
                                          return_value={"review_id": 900}):
                            with patch.object(issuer, "upsert_qualification_check",
                                              return_value={"id": 77}) as upsert:
                                issuer.issue_for_pr(
                                    "token", Path("."), 501, base, source_head,
                                    "authority-json", record, {"review_id": 900})
        self.assertEqual(upsert.call_args.args[3], source_head)
        self.assertEqual(upsert.call_args.args[4], run_sha)
        self.assertNotEqual(upsert.call_args.args[4], source_head)

    def test_blocked_publication_reconciles_existing_source_and_merge_checks(self):
        from unittest.mock import patch
        base, head, merge = "a" * 40, "b" * 40, "c" * 40
        pr = {"number": 501, "merge_commit_sha": merge}
        pr["base"] = {"ref": "main", "sha": base, "repo": {"id": issuer.REPO_ID}}
        pr["head"] = {"sha": head, "ref": "feature", "repo": {"id": issuer.REPO_ID}}
        source_check = {"name": issuer.CONTEXT, "app": {"id": issuer.APP_ID},
                        "head_sha": head, "external_id": "res02:501:" + base + ":" + head}
        merge_check = {"name": issuer.CONTEXT, "app": {"id": issuer.APP_ID},
                       "head_sha": merge, "external_id": "res02:501:" + base + ":" + head}
        with patch.object(issuer, "bound_open_pr", return_value=pr), \
             patch.object(issuer, "latest_bound_run_sha", return_value=None), \
             patch.object(issuer, "api", side_effect=[
                 {"total_count": 1, "check_runs": [source_check]},
                 {"total_count": 1, "check_runs": [merge_check]}
             ]), \
             patch.object(issuer, "upsert_qualification_check", side_effect=[
                 {"id": 1}, {"id": 2}
             ]) as upsert:
            issuer.publish_blocked("token", 501, base, head, "record", ValueError("expired"))
        self.assertEqual(upsert.call_count, 2)
        self.assertEqual(upsert.call_args_list[0].args[4], head)
        self.assertEqual(upsert.call_args_list[1].args[4], merge)

    def test_base_change_updates_existing_check_for_same_head(self):
        from unittest.mock import patch
        source_head, base, check_sha = "b" * 40, "c" * 40, "d" * 40
        existing = {"total_count": 1, "check_runs": [{
            "id": 77, "name": issuer.CONTEXT, "app": {"id": issuer.APP_ID},
            "head_sha": check_sha,
            "external_id": "res02:501:" + "a" * 40 + ":" + source_head + ":" + check_sha
        }]}
        updated = {"id": 77, "app": {"id": issuer.APP_ID}, "head_sha": check_sha,
                   "name": issuer.CONTEXT, "conclusion": "action_required",
                   "external_id": "res02:501:" + base + ":" + source_head + ":" + check_sha}
        calls = []
        def fake_api(token, path, method="GET", payload=None):
            calls.append((path, method, payload))
            return existing if method == "GET" else updated
        with patch.object(issuer, "api", side_effect=fake_api):
            issuer.upsert_qualification_check(
                "token", 501, base, source_head, check_sha, "action_required", "blocked", {"decision": "BLOCKED"})
        self.assertEqual(calls[1][0], issuer.PREFIX + "/check-runs/77")
        self.assertEqual(calls[1][1], "PATCH")
        self.assertEqual(calls[1][2]["external_id"], updated["external_id"])


class PublicationRaceTests(unittest.TestCase):
    def test_ref_change_before_publication_replaces_result_with_blocked(self):
        from unittest.mock import patch
        pr = {"state": "open", "draft": False,
              "base": {"ref": "main", "sha": "a" * 40, "repo": {"id": issuer.REPO_ID}},
              "head": {"sha": "b" * 40, "repo": {"id": issuer.REPO_ID}}}
        record = {
            "approval_reference": "approval", "custodian": "custodian",
            "revocation_source": "revocations", "effective_at": "2026-12-03T04:00:00Z",
            "expires_at": "2026-12-10T04:00:00Z", "evaluator_commit": "c" * 40,
            "sha256": {
                "scripts/dev10_qualification_issuer.py": "d" * 64,
                "scripts/dev10_gate_routing.py": "e" * 64
            }
        }
        with patch.dict(issuer.os.environ, {"GITHUB_SHA": "a" * 40}), \
             patch.object(issuer, "bound_pr", side_effect=[pr, ValueError("head moved")]), \
             patch.object(issuer, "evaluate", return_value=(
                 "success", "passed", {"provider_qualification": "REQUIRED"},
                 {"qualification_check_sha": "f" * 40})), \
             patch.object(issuer, "read_authority", return_value=record), \
             patch.object(issuer, "verify_release_approval", return_value={"approved": True}), \
             patch.object(issuer, "publish_blocked") as blocked, \
             patch.object(issuer, "upsert_qualification_check") as publish:
            issuer.issue_for_pr("token", Path("."), 501, "a" * 40, "b" * 40,
                                "authority", record, {"approved": True})
        blocked.assert_called_once()
        publish.assert_not_called()


class SweepTests(unittest.TestCase):
    def setUp(self):
        self.pr = {
            "number": 501,
            "base": {"ref": "main", "sha": "a" * 40, "repo": {"id": issuer.REPO_ID}},
            "head": {"sha": "b" * 40, "repo": {"id": issuer.REPO_ID}}
        }

    def test_valid_authority_sweep_reconciles_current_open_prs(self):
        from unittest.mock import patch
        with patch.object(issuer, "read_authority", return_value={"authority": True}), \
             patch.object(issuer, "verify_release_approval", return_value={"approved": True}), \
             patch.object(issuer, "api", return_value=[self.pr]), \
             patch.object(issuer, "issue_for_pr") as issue:
            self.assertEqual(issuer.sweep_open_prs("token", Path("."), "record"), 0)
        issue.assert_called_once_with(
            "token", Path("."), 501, "a" * 40, "b" * 40,
            "record", {"authority": True}, {"approved": True})

    def test_revoked_authority_replaces_existing_results_with_blocked(self):
        from unittest.mock import patch
        with patch.object(issuer, "read_authority", side_effect=ValueError("revoked")), \
             patch.object(issuer, "api", return_value=[self.pr]), \
             patch.object(issuer, "publish_blocked") as blocked:
            self.assertEqual(issuer.sweep_open_prs("token", Path("."), "record"), 0)
        blocked.assert_called_once()
        self.assertEqual(blocked.call_args.args[1:4], (501, "a" * 40, "b" * 40))

    def test_closed_or_fork_pull_requests_are_not_reconciled(self):
        from unittest.mock import patch
        fork = {
            "number": 502, "state": "open",
            "base": {"ref": "main", "sha": "a" * 40, "repo": {"id": issuer.REPO_ID}},
            "head": {"sha": "b" * 40, "repo": {"id": 999}}
        }
        closed = dict(self.pr, number=503, state="closed")
        with patch.object(issuer, "read_authority", return_value={"authority": True}), \
             patch.object(issuer, "verify_release_approval", return_value={"approved": True}), \
             patch.object(issuer, "api", return_value=[fork, closed]), \
             patch.object(issuer, "issue_for_pr") as issue:
            self.assertEqual(issuer.sweep_open_prs("token", Path("."), "record"), 0)
        issue.assert_not_called()

    def test_base_only_movement_reconciles_the_current_base_head_pair(self):
        from unittest.mock import patch
        moved = dict(self.pr, base={
            "ref": "main", "sha": "c" * 40, "repo": {"id": issuer.REPO_ID}})
        with patch.object(issuer, "read_authority", return_value={"authority": True}), \
             patch.object(issuer, "verify_release_approval", return_value={"approved": True}), \
             patch.object(issuer, "api", return_value=[moved]), \
             patch.object(issuer, "issue_for_pr") as issue:
            self.assertEqual(issuer.sweep_open_prs("token", Path("."), "record"), 0)
        self.assertEqual(issue.call_args.args[3:5], ("c" * 40, "b" * 40))

    def test_head_force_push_reconciles_the_new_source_head(self):
        from unittest.mock import patch
        moved = dict(self.pr, head={
            "sha": "d" * 40, "repo": {"id": issuer.REPO_ID}})
        with patch.object(issuer, "read_authority", return_value={"authority": True}), \
             patch.object(issuer, "verify_release_approval", return_value={"approved": True}), \
             patch.object(issuer, "api", return_value=[moved]), \
             patch.object(issuer, "issue_for_pr") as issue:
            self.assertEqual(issuer.sweep_open_prs("token", Path("."), "record"), 0)
        self.assertEqual(issue.call_args.args[3:5], ("a" * 40, "d" * 40))

    def test_revoked_approval_after_evaluation_blocks_publication(self):
        from unittest.mock import patch
        pr = {"state": "open", "draft": False,
              "base": {"ref": "main", "sha": "a" * 40, "repo": {"id": issuer.REPO_ID}},
              "head": {"sha": "b" * 40, "repo": {"id": issuer.REPO_ID}}}
        record = {
            "approval_reference": "approval", "custodian": "custodian",
            "revocation_source": "revocations", "effective_at": "2026-12-03T04:00:00Z",
            "expires_at": "2026-12-10T04:00:00Z", "evaluator_commit": "c" * 40,
            "sha256": {
                "scripts/dev10_qualification_issuer.py": "d" * 64,
                "scripts/dev10_gate_routing.py": "e" * 64
            }
        }
        with patch.dict(issuer.os.environ, {"GITHUB_SHA": "a" * 40}), \
             patch.object(issuer, "bound_pr", return_value=pr), \
             patch.object(issuer, "evaluate", return_value=(
                 "success", "passed", {"provider_qualification": "REQUIRED"},
                 {"qualification_check_sha": "f" * 40})), \
             patch.object(issuer, "read_authority", return_value=record), \
             patch.object(issuer, "verify_release_approval",
                          side_effect=ValueError("approval superseded")), \
             patch.object(issuer, "publish_blocked") as blocked, \
             patch.object(issuer, "upsert_qualification_check") as publish:
            issuer.issue_for_pr("token", Path("."), 501, "a" * 40, "b" * 40,
                                "authority", record, {"approved": True})
        blocked.assert_called_once()
        publish.assert_not_called()


    def test_stale_base_is_blocked_before_evaluation(self):
        from unittest.mock import patch
        with patch.dict(issuer.os.environ, {"GITHUB_SHA": "c" * 40}), \
             patch.object(issuer, "publish_blocked") as blocked, \
             patch.object(issuer, "bound_pr") as bound, \
             patch.object(issuer, "evaluate") as evaluate:
            issuer.issue_for_pr("token", Path("."), 501, "a" * 40, "b" * 40,
                                "record", {}, {})
        blocked.assert_called_once()
        bound.assert_not_called()
        evaluate.assert_not_called()


class ReleaseApprovalTests(unittest.TestCase):
    def setUp(self):
        self.commit = "a" * 40
        self.policy_digest = "b" * 64
        self.record = {
            "approver": "release-approver",
            "evaluator_commit": self.commit,
            "approval_reference":
                "https://github.com/baobab-platform/shared/pull/490#pullrequestreview-123",
            "effective_at": "2026-12-03T04:00:00Z",
            "expires_at": "2026-12-10T04:00:00Z",
            "sha256": {"scripts/dev10_gate_routing.py": self.policy_digest}
        }
        self.environment = {
            "name": "dev10-qualification",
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
        self.pull = {
            "number": 490, "merged_at": "2026-12-03T05:01:00Z", "merge_commit_sha": "c" * 40,
            "base": {"ref": "main", "repo": {"id": issuer.REPO_ID}},
            "head": {"sha": self.commit, "repo": {"id": issuer.REPO_ID}},
            "user": {"id": 777}
        }
        self.reviews = [{
            "id": 123, "state": "APPROVED", "commit_id": self.commit,
            "user": {"id": 12345, "login": "release-approver"},
            "body": ("RES-02-EVALUATOR-APPROVAL" + chr(10) +
                     "evaluator_commit: " + self.commit + chr(10) +
                     "policy_sha256: " + self.policy_digest),
            "submitted_at": "2026-12-03T05:00:00Z"
        }]

    def validate(self, pull=None, reviews=None, environment=None):
        from unittest.mock import patch
        with patch.object(issuer, "git", return_value=b""):
            return issuer.validate_release_approval(
                environment or self.environment, pull or self.pull,
                reviews if reviews is not None else self.reviews,
                self.record, Path("."))

    def test_configured_independent_review_authorises_exact_pair(self):
        result = self.validate()
        self.assertEqual(result["approver_id"], 12345)
        self.assertEqual(result["approval_pr"], 490)
        self.assertEqual(result["approval_review_id"], 123)
        self.assertEqual(result["review_commit"], self.commit)
        self.assertEqual(result["policy_sha256"], self.policy_digest)

    def test_wrong_approver_or_pr_author_cannot_authorise(self):
        review = dict(self.reviews[0], user={"id": 999, "login": "other-user"})
        with self.assertRaises(ValueError):
            self.validate(reviews=[review])
        pull = dict(self.pull, user={"id": 12345})
        with self.assertRaises(ValueError):
            self.validate(pull=pull)

    def test_review_must_bind_exact_commit_and_policy_digest(self):
        for review in (
            dict(self.reviews[0], commit_id="d" * 40),
            dict(self.reviews[0], body="RES-02-EVALUATOR-APPROVAL"),
            dict(self.reviews[0], state="COMMENTED")
        ):
            with self.assertRaises(ValueError):
                self.validate(reviews=[review])

    def test_later_reviewer_decision_revokes_prior_approval(self):
        later = dict(self.reviews[0], id=124, state="CHANGES_REQUESTED",
                     submitted_at="2026-12-03T05:30:00Z")
        with self.assertRaises(ValueError):
            self.validate(reviews=self.reviews + [later])

    def test_review_must_fall_within_authority_effective_window(self):
        review = dict(self.reviews[0], submitted_at="2026-12-02T23:59:00Z")
        with self.assertRaises(ValueError):
            self.validate(reviews=[review])
        review = dict(self.reviews[0], submitted_at="2026-12-10T04:00:00Z")
        with self.assertRaises(ValueError):
            self.validate(reviews=[review])

    def test_approval_pr_must_be_merged_into_main(self):
        for pull in (
            dict(self.pull, merged_at=None),
            dict(self.pull, base={"ref": "other", "repo": {"id": issuer.REPO_ID}}),
            dict(self.pull, head={"sha": "d" * 40, "repo": {"id": issuer.REPO_ID}})
        ):
            with self.assertRaises(ValueError):
                self.validate(pull=pull)

    def test_approver_must_be_in_configured_registry(self):
        environment = dict(self.environment, name="other")
        with self.assertRaises(ValueError):
            self.validate(environment=environment)
        environment = dict(self.environment, protection_rules=[{
            "type": "required_reviewers",
            "reviewers": [{
                "type": "User",
                "reviewer": {"id": 999, "login": "different-user"}
            }]
        }])
        with self.assertRaises(ValueError):
            self.validate(environment=environment)

    def test_approval_review_history_is_paginated_and_bounded(self):
        from unittest.mock import patch
        first = [{"id": i} for i in range(1, 101)]
        second = [{"id": 101}]
        with patch.object(issuer, "api", side_effect=[first, second]) as api:
            reviews = issuer.fetch_approval_reviews("token", 490)
        self.assertEqual(len(reviews), 101)
        self.assertEqual(api.call_count, 2)
        with patch.object(issuer, "api", return_value=[{"id": 1}] * 100):
            with self.assertRaises(ValueError):
                issuer.fetch_approval_reviews("token", 490)


    def test_approval_reference_must_be_exact_shared_review(self):
        self.assertEqual(issuer.approval_reference(
            "https://github.com/baobab-platform/shared/pull/490#pullrequestreview-123"),
            (490, 123))
        for value in (
            "https://github.com/baobab-platform/shared/pull/490",
            "https://github.com/other/repo/pull/490#pullrequestreview-123",
            "https://github.com.evil/baobab-platform/shared/pull/490#pullrequestreview-123",
            "https://github.com/baobab-platform/other/pull/490#pullrequestreview-123",
            "https://github.com/baobab-platform/shared/pull/0490#pullrequestreview-123",
            "https://github.com/baobab-platform/shared/pull/490?query=1#pullrequestreview-123",
            "https://github.com/baobab-platform/shared/pull/490#issuecomment-123",
            "https://github.com/baobab-platform/shared/pull/490#pullrequestreview-123x"
        ):
            with self.assertRaises(ValueError):
                issuer.approval_reference(value)


class ProtectedInputTests(unittest.TestCase):
    def test_approval_bundle_covers_all_protected_inputs(self):
        root = Path(__file__).resolve().parents[2]
        bundle = issuer.approval_bundle(root)
        self.assertEqual(set(bundle["sha256"]), set(issuer.approved_files(root)))
        self.assertEqual(bundle["policy_sha256"],
                         bundle["sha256"]["scripts/dev10_gate_routing.py"])
        self.assertRegex(bundle["evaluator_commit"], r"^[0-9a-f]{40}$")
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]{64}", value)
                            for value in bundle["sha256"].values()))
        self.assertIn(".node-version", bundle["sha256"])
        self.assertIn("fixtures/dev10-private-consumer/package.json", bundle["sha256"])
        self.assertIn("fixtures/dev10-private-consumer/pnpm-lock.yaml", bundle["sha256"])

    def test_protected_evaluator_workflow_and_test_changes_block(self):
        for path in issuer.FILES:
            self.assertEqual(issuer.changed_protected_inputs([path]), [path])
        self.assertEqual(issuer.changed_protected_inputs([
            "packages/experience-charts/src/index.ts",
            "README.md"
        ]), [])
        self.assertEqual(issuer.changed_protected_inputs([
            "scripts/check_dev10_matrix.py",
            "scripts/dev10_qualification_candidate.sh",
            "scripts/tests/test_dev10_r1.py",
            "scripts/tests/test_dev10_qualification_candidate.sh",
            "scripts/codespaces/private-npm.mjs",
            ".node-version",
            "fixtures/dev10-private-consumer/package.json",
            "fixtures/dev10-private-consumer/pnpm-lock.yaml"
        ]), [
            ".node-version",
            "fixtures/dev10-private-consumer/package.json",
            "fixtures/dev10-private-consumer/pnpm-lock.yaml",
            "scripts/check_dev10_matrix.py",
            "scripts/codespaces/private-npm.mjs",
            "scripts/dev10_qualification_candidate.sh",
            "scripts/tests/test_dev10_qualification_candidate.sh",
            "scripts/tests/test_dev10_r1.py"
        ])
        self.assertEqual(issuer.changed_protected_inputs([
            ".github/workflows/reusable-foundation-security.yml",
            ".github/actions/new-local-action/action.yaml",
            ".github/foundation-tests/new-test.py",
            ".baobab/new-policy.json"
        ]), [
            ".baobab/new-policy.json",
            ".github/actions/new-local-action/action.yaml",
            ".github/foundation-tests/new-test.py",
            ".github/workflows/reusable-foundation-security.yml"
        ])
        root = Path(__file__).resolve().parents[2]
        approved = issuer.approved_files(root)
        self.assertIn(".github/workflows/reusable-foundation-security.yml", approved)
        self.assertIn(".github/actions/derive-value-from-yaml/action.yml", approved)
        self.assertIn(".github/foundation-tests/test_development_environment.py", approved)
        self.assertIn(".baobab/repository.yaml", approved)
        self.assertIn("scripts/codespaces/private-npm.mjs", approved)
        self.assertIn("scripts/check_dev10_matrix.py", approved)
        self.assertIn("scripts/tests/test_dev10_r1.py", approved)


class DecisionTests(unittest.TestCase):
    def test_required(self):
        self.assertEqual(issuer.decide("REQUIRED", ["success"] * 5, "failure", [], False)[0],
                         "failure")
        self.assertEqual(issuer.decide("REQUIRED", ["success"] * 5, "failure", [], True)[0],
                         "action_required")
        self.assertEqual(issuer.decide("REQUIRED", ["success"] * 5, "failure", [], None)[0],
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
                                       ["success"] * 2, None)[0], "action_required")
        self.assertEqual(issuer.decide(route, ["success"] * 5, "failure",
                                       ["failure", "success"], True)[0], "failure")
        for outcome in ([], ["success"], ["success", "skipped"]):
            self.assertEqual(issuer.decide(route, ["success"] * 5, "failure", outcome, True)[0],
                             "action_required")

        self.assertEqual(issuer.decide(route, ["success"] * 5, "skipped",
                                       ["success"] * 2, False)[0], "success")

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
        from unittest.mock import patch
        root = Path(__file__).resolve().parents[2]
        action_sha, _ = issuer.provider_checkout_contract(root)
        job = {"id": 144006327941, "check_run_id": 144006327941,
               "conclusion": "failure", "steps": [
                   {"name": "Run actions/checkout@" + action_sha, "conclusion": "success"},
                   {"name": "Run actions/checkout@" + action_sha, "conclusion": "failure"},
                   {"name": "Run python3 -B scripts/check_dev10_matrix.py --provider-root .dev10-provider",
                    "conclusion": "failure"}]}
        self.assertFalse(issuer.source_acquisition_blocked("token", root, job))
        job["steps"][2]["conclusion"] = "skipped"
        job["steps"][1]["conclusion"] = "success"
        with patch.object(issuer, "fetch_job_logs", return_value="unrelated checkout failure"):
            self.assertFalse(issuer.source_acquisition_blocked("token", root, job))

    def test_exact_run_binding(self):
        base, head = "a" * 40, "b" * 40
        repo = {"id": issuer.REPO_ID}
        run = {"event": "pull_request", "head_sha": "d" * 40,
               "head_branch": "feature", "path": ".github/workflows/ci.yml",
               "run_attempt": 1, "repository": repo, "head_repository": repo,
               "pull_requests": [{
                   "number": 494, "base": {"sha": base, "ref": "main", "repo": repo},
                   "head": {"sha": head, "ref": "feature", "repo": repo}}]}
        self.assertTrue(issuer.run_bound(run, 494, base, head, "feature", run["path"]))
        self.assertFalse(issuer.run_bound(run, 495, base, head, "feature", run["path"]))
        self.assertFalse(issuer.run_bound(run, 494, "c" * 40, head, "feature", run["path"]))
        self.assertFalse(issuer.run_bound(run, 494, base, "c" * 40, "feature", run["path"]))
        self.assertFalse(issuer.run_bound(run, 494, base, head, "other", run["path"]))
        self.assertFalse(issuer.run_bound(run, 494, base, head, "feature",
                                          ".github/workflows/other.yml"))
        run["head_repository"] = {"id": 0}
        self.assertFalse(issuer.run_bound(run, 494, base, head, "feature", run["path"]))


class IssuerWorkflowCustodyTests(unittest.TestCase):
    def test_issuer_job_uses_protected_environment_for_app_private_key(self):
        root = Path(__file__).resolve().parents[2]
        workflow = (root / "docs/engineering/templates/dev10-qualification-issuer.yml").read_text()
        self.assertFalse((root / ".github/workflows/dev10-qualification-issuer.yml").exists())
        self.assertTrue(workflow.startswith("# NON-EXECUTABLE COMMISSIONING TEMPLATE."))
        self.assertIn("Do not copy or activate it as part of PR #494.", workflow)
        self.assertRegex(workflow, r"(?m)^    environment: dev10-qualification$")
        self.assertIn("DEV10_QUALIFICATION_APP_PRIVATE_KEY: ${{ secrets.DEV10_QUALIFICATION_APP_PRIVATE_KEY }}", workflow)
        self.assertNotIn("environment: ${{", workflow)

    def test_environment_documentation_does_not_claim_workflow_file_isolation(self):
        root = Path(__file__).resolve().parents[2]
        document = (root / "docs/engineering/dev10-routing-authority.md").read_text()
        self.assertIn("does **not** cryptographically bind the secret to one workflow file", document)
        self.assertIn("absence of same-named repository- and organisation-level secrets", document)
        self.assertIn("service owner must explicitly accept", document)
        self.assertNotIn("ensures the secret is not available to other repository workflows", document)


if __name__ == "__main__":
    unittest.main()
