"""Regression cases for the proposed DEV-10 applicability classifier."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dev10_gate_routing import evaluate

CHART = "packages/experience-charts/src/index.ts"
CHART_TEST = "packages/experience-charts/tests/charts.test.ts"
WORKFLOW = ".github/workflows/dev10-tooling.yml"
TRUST = ".baobab/dev10-toolchain-matrix.json"


class RoutingTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Synthetic Fixture")
        self.git("config", "user.email", "synthetic@example.test")
        for path in (CHART, CHART_TEST, WORKFLOW, TRUST):
            self.write(path, f"fixture for {path}")
        self.base = self.commit()

    def git(self, *args):
        return subprocess.run(
            ["git", "-C", str(self.root), *args], capture_output=True, text=True, check=True
        ).stdout.strip()

    def write(self, path, contents="fixture"):
        destination = self.root / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(contents)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "Synthetic PR state")
        return self.git("rev-parse", "HEAD")

    def evaluate_head(self):
        return evaluate(self.root, self.base, self.commit())

    def test_chart_scope_is_a_candidate_and_engineering_is_required(self):
        self.write(CHART, "chart change that its existing tests may reject")
        self.write(CHART_TEST, "changed test")
        report = self.evaluate_head()
        self.assertEqual(report["execution_mode"], "SHADOW_ONLY")
        self.assertEqual(report["repository_engineering"], "REQUIRED")
        self.assertEqual(report["provider_qualification"], "CANDIDATE_NOT_APPLICABLE")
        self.assertEqual({row["path"] for row in report["paths"]}, {CHART, CHART_TEST})

    def test_mixed_diff_needs_provider_checks(self):
        self.write(CHART, "chart change")
        self.write(WORKFLOW, "qualification workflow changed")
        self.write(TRUST, "provider evidence changed")
        report = self.evaluate_head()
        self.assertEqual(report["provider_qualification"], "REQUIRED")
        self.assertEqual({row["path"] for row in report["paths"]}, {CHART, WORKFLOW, TRUST})

    def test_rename_out_of_provider_scope_cannot_be_hidden(self):
        (self.root / CHART).unlink()
        (self.root / WORKFLOW).rename(self.root / CHART)
        report = self.evaluate_head()
        self.assertEqual(report["provider_qualification"], "REQUIRED")
        self.assertEqual({row["path"] for row in report["paths"]}, {CHART, WORKFLOW})

    def test_symlink_substitution_is_outside_scope(self):
        (self.root / CHART).unlink()
        (self.root / CHART).symlink_to(self.root / TRUST)
        self.assertEqual(self.evaluate_head()["provider_qualification"], "REQUIRED")

    def test_unknown_path_with_control_character_is_preserved_and_requires_provider_checks(self):
        unusual = "packages/experience-charts/src/index.ts\nextra"
        self.write(unusual)
        report = self.evaluate_head()
        self.assertEqual(report["paths"][0]["path"], unusual)
        self.assertEqual(report["provider_qualification"], "REQUIRED")

    def test_empty_diff_needs_provider_checks(self):
        report = evaluate(self.root, self.base, self.base)
        self.assertEqual(report["provider_qualification"], "REQUIRED")
        self.assertEqual(report["reason"], "empty_diff")

    def test_head_behind_exact_base_needs_provider_checks(self):
        self.git("switch", "-qc", "candidate")
        self.write(CHART, "chart change")
        head = self.commit()
        self.git("switch", "-q", "main")
        self.write(TRUST, "base changed provider evidence")
        base = self.commit()
        report = evaluate(self.root, base, head)
        self.assertEqual(report["merge_base_sha"], self.base)
        self.assertEqual(report["provider_qualification"], "REQUIRED")

    def test_ref_or_missing_commit_is_not_a_classifiable_input(self):
        with self.assertRaisesRegex(ValueError, "exact Git commit SHAs"):
            evaluate(self.root, "main", self.base)
        with self.assertRaises(subprocess.CalledProcessError):
            evaluate(self.root, "b" * 40, self.base)

    def test_shallow_history_is_not_a_classifiable_input(self):
        shallow = self.root / "shallow"
        self.git("clone", "--quiet", "--depth=1", self.root.as_uri(), str(shallow))
        with self.assertRaisesRegex(ValueError, "complete Git history"):
            evaluate(shallow, self.base, self.base)


if __name__ == "__main__":
    unittest.main()
