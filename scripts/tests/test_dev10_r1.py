"""DEV10-R1 source-only contract regression. No hosted Codespaces or image proof."""
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import check_dev10_matrix

MATRIX = ROOT / ".baobab/dev10-toolchain-matrix.json"
TARGET = ROOT / ".baobab/dev10-target-toolchains.json"


class Dev10R1Tests(unittest.TestCase):
    def setUp(self):
        self.matrix = json.loads(MATRIX.read_text())
        self.target = json.loads(TARGET.read_text())

    def test_merged_source_matches_target_policy_and_no_implicit_adoption(self):
        self.assertEqual(self.matrix["provider"]["source_sha"], self.target["provider_source_sha"])
        self.assertEqual(self.target["state"], "PREFERRED_TARGET_NOT_ENGINEERING_QUALIFIED")
        self.assertEqual(self.target["current_effective_source"]["node"], "24")
        self.assertEqual(self.target["targets"]["node"]["series"], "26")
        self.assertEqual(self.target["current_effective_source"]["pnpm"], "11.24.0")
        self.assertEqual(self.target["targets"]["pnpm"]["series"], "12")
        self.assertEqual(self.target["targets"]["java"]["major"], 21)
        self.assertEqual(self.target["targets"]["postgresql"]["major"], 17)

    def test_all_consumer_snapshots_are_closed_and_immutable(self):
        rows = self.matrix["repositories"]
        self.assertEqual(len(rows), 13)
        self.assertEqual(len({row["repo"] for row in rows}), 13)
        self.assertIn("nabhold", {row["repo"] for row in rows})
        for row in rows:
            self.assertFalse(row["fresh_codespace_observed"])
            self.assertFalse(row["upgrade_branch_qualified"])
            self.assertEqual(row["evidence_urls"], [f'https://github.com/baobab-platform/{row["repo"]}/tree/{row["source_sha"]}'])

    def test_native_engine_specific_exceptions_are_not_fabricated(self):
        rows = {row["repo"]: row for row in self.matrix["repositories"]}
        self.assertEqual(rows["baobab-subscriptions"]["native_services"][0]["image"], "postgres:17-alpine")
        self.assertIn("ghcr.io/devcontainers/features/rust:1", rows["baobab-payments"]["features"])
        self.assertEqual(rows["baobab-payments"]["native_services"][0]["image"], "postgres:16-alpine")
        self.assertIsNone(rows["baobab-tms"]["environment_profile"])
        self.assertIn("PR29", rows["baobab-tms"]["gaps"][0])

    def test_protected_and_runtime_acceptance_remains_denied(self):
        for key in ("clean_codespace_qualified", "fleet_upgrade_qualified",
                    "postgres_physical_migration_qualified", "production_authorized"):
            self.assertIs(self.matrix[key], False)


class RecoveryPreflightTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.snapshot = root / "snapshot"
        config = self.snapshot / "config"
        config.mkdir(parents=True)
        self.capabilities = config / "capabilities.yaml"
        self.capabilities.write_bytes(b"capabilities:\n  base:\n    tool: test\n")
        self.versions = config / "versions.lock"
        self.versions.write_bytes(b"tool=1.0\n")
        self.policy_path = root / "policy.json"
        self.policy = {
            "schema": "dev10-source-recovery-preflight.v1",
            "repository": "baobab-platform/baobab-dev",
            "source_sha": "a" * 40,
            "capabilities_sha256": hashlib.sha256(self.capabilities.read_bytes()).hexdigest(),
            "versions_lock_sha256": hashlib.sha256(self.versions.read_bytes()).hexdigest(),
        }
        self.model = root / "shared"
        baobab = self.model / ".baobab"
        baobab.mkdir(parents=True)
        self.matrix_path = baobab / MATRIX.name
        self.matrix = json.loads(MATRIX.read_text())
        self.matrix["provider"].update(
            {key: self.policy[key] for key in ("source_sha", "capabilities_sha256", "versions_lock_sha256")}
        )
        self.matrix["provider"]["merge_observation"]["merged_main_sha"] = self.policy["source_sha"]
        self.write_matrix()
        target = json.loads(TARGET.read_text())
        target["provider_source_sha"] = self.policy["source_sha"]
        (baobab / TARGET.name).write_text(json.dumps(target))
        self.catalogue = baobab / "environment-profiles.json"
        self.catalogue.write_text('{"profiles": {"base": {"capabilities": ["tool"]}}}')
        self.policy_digest = self.write_policy()
        self.enterContext(patch.object(check_dev10_matrix, "ROOT", self.model))

    def write_matrix(self):
        self.matrix_path.write_text(json.dumps(self.matrix))

    def write_policy(self):
        self.policy_path.write_text(json.dumps(self.policy))
        return hashlib.sha256(self.policy_path.read_bytes()).hexdigest()

    def preflight(self):
        check_dev10_matrix.preflight(self.snapshot, self.policy_path, self.policy_digest)

    def test_exact_offline_bytes_pass_preflight_and_qualification_remains_blocked(self):
        output = io.StringIO()
        with patch.object(check_dev10_matrix.subprocess, "run") as run, redirect_stdout(output):
            self.preflight()
        run.assert_not_called()
        report = json.loads(output.getvalue())
        self.assertEqual(report["status"], "PREFLIGHT_PASSED")
        self.assertEqual(report["qualification"], "BLOCKED_UNVERIFIED_PROVENANCE")
        self.assertEqual(report["source_sha"], self.policy["source_sha"])
        self.assertEqual(report["policy_sha256"], self.policy_digest)

    def test_symlinked_snapshot_components_are_refused(self):
        for path in (self.snapshot, self.snapshot / "config", self.capabilities, self.versions):
            with self.subTest(path=path):
                external = self.snapshot.parent / "external"
                path.rename(external)
                path.symlink_to(external, target_is_directory=external.is_dir())
                output = io.StringIO()
                with redirect_stdout(output), self.assertRaises(OSError):
                    self.preflight()
                self.assertEqual(output.getvalue(), "")
                path.unlink()
                external.rename(path)

    def test_fifo_and_oversize_source_are_refused(self):
        self.versions.unlink()
        os.mkfifo(self.versions)
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaisesRegex(ValueError, "regular"):
            self.preflight()
        self.versions.unlink()
        with self.versions.open("wb") as stream:
            stream.truncate(check_dev10_matrix.MAX_EVIDENCE_BYTES + 1)
        with redirect_stdout(output), self.assertRaisesRegex(ValueError, "oversize"):
            self.preflight()
        self.assertEqual(output.getvalue(), "")

    def test_missing_snapshot_file_stops_verification(self):
        self.versions.unlink()
        with self.assertRaises(FileNotFoundError):
            self.preflight()

    def test_digest_rejects_changed_exact_bytes(self):
        self.versions.write_bytes(b"tool=1.0\r\n")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            self.preflight()

    def test_matching_replacement_policy_and_bytes_cannot_replace_the_anchor(self):
        self.versions.write_bytes(b"tool=2.0\n")
        changed_digest = hashlib.sha256(self.versions.read_bytes()).hexdigest()
        self.matrix["provider"]["versions_lock_sha256"] = changed_digest
        self.write_matrix()
        self.policy["versions_lock_sha256"] = changed_digest
        self.write_policy()
        with self.assertRaisesRegex(ValueError, "independently supplied digest"):
            self.preflight()

    def test_duplicate_authority_field_is_rejected_even_when_bytes_are_anchored(self):
        data = json.dumps(self.policy)
        encoded = data[:-1] + ', "source_sha": "' + self.policy["source_sha"] + '"}'
        self.policy_path.write_text(encoded)
        self.policy_digest = hashlib.sha256(self.policy_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "duplicate JSON field"):
            self.preflight()

    def test_protected_policy_rejects_missing_or_unexpected_fields(self):
        original = self.policy.copy()
        for change in ("missing", "unexpected"):
            with self.subTest(change=change):
                self.policy = original.copy()
                if change == "missing":
                    del self.policy["capabilities_sha256"]
                else:
                    self.policy["qualification"] = "PASS"
                self.policy_digest = self.write_policy()
                with self.assertRaisesRegex(ValueError, "invalid recovery policy fields"):
                    self.preflight()

    def test_protected_policy_rejects_malformed_candidate_hash(self):
        self.policy["versions_lock_sha256"] = "sha256:" + self.policy["versions_lock_sha256"]
        self.policy_digest = self.write_policy()
        with self.assertRaisesRegex(ValueError, "invalid recovery policy value: versions_lock_sha256"):
            self.preflight()

    def test_v151_source_and_lock_do_not_replace_historical_policy(self):
        self.policy["source_sha"] = "13493b24d6af1a9e7bddf7df9be555d1c06a635d"
        self.policy["versions_lock_sha256"] = "11a6dd97a5a9f9e82737537845c66bf828f5e14c6e8669338f66b6a113ea31cb"
        self.policy_digest = self.write_policy()
        with self.assertRaisesRegex(ValueError, "disagree: source_sha"):
            self.preflight()

    def test_wrong_provider_commit_is_refused_even_with_an_anchored_policy(self):
        self.policy["source_sha"] = "b" * 40
        self.policy_digest = self.write_policy()
        with self.assertRaisesRegex(ValueError, "disagree: source_sha"):
            self.preflight()

    def test_capability_drift_remains_a_failure(self):
        self.catalogue.write_text('{"profiles": {"base": {"capabilities": ["missing"]}}}')
        with self.assertRaisesRegex(ValueError, "profile capability drift"):
            self.preflight()

    def test_read_model_must_not_claim_runtime_qualification(self):
        self.matrix["clean_codespace_qualified"] = True
        self.write_matrix()
        with self.assertRaisesRegex(ValueError, "invalid DEV-10 matrix"):
            self.preflight()


if __name__ == "__main__":
    unittest.main()
