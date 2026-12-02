"""Run the workflow's scan step against reduced Trivy v0.73.0 archive scans.

The captures use a scratch image, an Alpine package fixture, and an inert
LOW-severity marker rule. Null, malformed and mismatched reports are fault
injections. The test aligns capture subjects with the stubbed Docker image.
"""

import copy
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml


HERE = Path(__file__).resolve().parent
WORKFLOW = HERE.parent / "workflows" / "reusable-foundation-container.yml"
STEPS = yaml.safe_load(WORKFLOW.read_text())["jobs"]["container"]["steps"]
SCAN = next(step for step in STEPS if step.get("id") == "scan")["run"]
CAPTURES = json.loads((HERE / "fixtures" / "trivy-v0.73-container.json").read_text())
IMAGE = "foundation-scan:" + "f" * 40
IMAGE_ID = "sha256:" + "a" * 64
PRIVATE_MARKER = "synthetic-match-not-for-evidence"


def report(kind):
    result = copy.deepcopy(CAPTURES[kind])
    # Map the archive fixture's subject to the Docker daemon test identity.
    result["ArtifactName"] = IMAGE
    result["Metadata"]["ImageID"] = IMAGE_ID
    return result


class ContainerScanTest(unittest.TestCase):
    def run_scan(self, *, secret=None, vuln=None, waived=False, fail_scanner=False, ignore=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            secret = report("empty") if secret is None else secret
            vuln = report("empty") if vuln is None else vuln
            for kind, payload in (("secret", secret), ("vuln", vuln)):
                if payload is not False:
                    (root / f"{kind}-fixture").write_text(
                        payload if isinstance(payload, str) else json.dumps(payload)
                    )
            checkout = root / "checkout"
            checkout.mkdir()
            for name in ("trivy.yaml", ".trivyignore", "trivy-secret.yaml"):
                (checkout / name).write_text("synthetic untrusted scanner configuration")
            docker = root / "docker"
            docker.write_text(
                "#!/usr/bin/env bash\n"
                "test \"$1 $2 $3\" = \"image inspect $IMAGE\" || exit 22\n"
                f"printf '%s\\n' '{{\"Id\":\"{IMAGE_ID}\",\"Os\":\"linux\",\"Architecture\":\"amd64\"}}'\n"
            )
            trivy = root / "trivy"
            trivy.write_text(
                """#!/usr/bin/env bash
set -eu
kind= output= config=unset ignorefile=unset secret_config=unset
[[ "${PWD%/*}" == "$RUNNER_TEMP" && "${PWD##*/}" == foundation-scan-private.* ]]
while (( $# )); do
  case $1 in
    --config) config=$2; shift ;;
    --ignorefile) ignorefile=$2; shift ;;
    --secret-config) secret_config=$2; shift ;;
    --scanners) kind=$2; shift ;;
    --output) output=$2; shift ;;
    --exit-code) test "$2" = 0; shift ;;
  esac
  shift
done
printf '%s\\n' "$kind" >> "$RUNNER_TEMP/invocations"
if [[ -e "$RUNNER_TEMP/$kind-fixture" ]]; then
  cp "$RUNNER_TEMP/$kind-fixture" "$output"
fi
if [[ "$kind" == vuln && "$FAIL_SCANNER" == yes ]]; then
  echo synthetic-match-not-for-evidence >&2
  exit 42
fi
"""
            )
            for executable in (docker, trivy):
                executable.chmod(0o755)
            output = root / "output"
            output.touch()
            env = os.environ | {
                "PATH": f"{tmp}:{os.environ['PATH']}",
                "IMAGE": IMAGE,
                "RUNNER_TEMP": tmp,
                "GITHUB_OUTPUT": str(output),
                "GITHUB_SHA": "f" * 40,
                "GITHUB_REPOSITORY": "example/consumer",
                "GITHUB_RUN_ID": "321",
                "GITHUB_RUN_ATTEMPT": "2",
                "GITHUB_WORKFLOW_REF": "example/consumer/.github/workflows/ci.yml@refs/heads/main",
                "GITHUB_STEP_SUMMARY": str(root / "summary"),
                "IGNORE_UNFIXED": str(ignore).lower(),
                "VULNERABILITY_SCAN_WAIVED": str(waived).lower(),
                "FAIL_SCANNER": "yes" if fail_scanner else "no",
            }
            run = subprocess.run(
                ["bash", "-c", SCAN], cwd=checkout, env=env, capture_output=True, text=True, timeout=15
            )
            evidence_paths = list(root.glob("foundation-scan-evidence.*/scan.json"))
            self.assertLessEqual(len(evidence_paths), 1)
            serialized = evidence_paths[0].read_text() if evidence_paths else ""
            self.assertEqual(bool(serialized), bool(output.read_text()))
            self.assertNotIn(PRIVATE_MARKER, serialized + run.stdout + run.stderr)
            self.assertEqual(list(root.glob("foundation-scan-private.*")), [])
            evidence = json.loads(serialized) if serialized else None
            return run.returncode, run.stdout, evidence, (root / "invocations").read_text().split()

    def test_accepts_missing_null_or_empty_results_on_a_bound_report(self):
        for shape in ("missing", None, []):
            with self.subTest(shape=shape):
                empty = report("empty")
                if shape != "missing":
                    empty["Results"] = shape
                code, log, evidence, scans = self.run_scan(secret=empty, vuln=empty, ignore=True)
                self.assertEqual(code, 0, log)
                self.assertEqual(scans, ["secret", "vuln"])
                self.assertEqual(evidence["image"]["id"], IMAGE_ID)
                self.assertEqual(evidence["image"]["arch"], "amd64")
                self.assertEqual(evidence["evidence_type"], "SCAN_EVIDENCE_ONLY")
                self.assertTrue(evidence["ignore_unfixed"])
                self.assertEqual(evidence["vulnerability_scan"], "SCANNED")
                self.assertEqual(evidence["secrets"], [])
                self.assertEqual(evidence["vulnerabilities"], [])

    def test_blocks_vulnerability_only_secret_only_and_mixed_findings(self):
        for has_secret, has_vuln in ((False, True), (True, False), (True, True)):
            with self.subTest(secret=has_secret, vuln=has_vuln):
                secret = report("secret" if has_secret else "empty")
                vuln = report("vulnerability" if has_vuln else "empty")
                code, log, evidence, _ = self.run_scan(secret=secret, vuln=vuln)
                self.assertEqual(code, 1)
                self.assertIn("secret findings always block" if has_secret else "blocking vulnerabilities", log)
                self.assertEqual(bool(evidence["secrets"]), has_secret)
                self.assertEqual(bool(evidence["vulnerabilities"]), has_vuln)

    def test_existing_vulnerability_exception_does_not_waive_secrets(self):
        code, log, evidence, scans = self.run_scan(secret=report("secret"), waived=True)
        self.assertEqual(code, 1)
        self.assertIn("secret findings always block", log)
        self.assertEqual(scans, ["secret"])
        self.assertEqual(evidence["vulnerability_scan"], "WAIVED")
        self.assertEqual(evidence["vulnerabilities"], [])

    def test_mixed_inventory_retains_both_finding_types(self):
        code, log, evidence, _ = self.run_scan(vuln=report("mixed"))
        self.assertEqual(code, 1)
        self.assertIn("secret findings always block", log)
        self.assertEqual(evidence["secrets"], [{"rule_id": "fixture-marker", "severity": "LOW"}])
        self.assertTrue(evidence["vulnerabilities"])

    def test_existing_vulnerability_exception_is_explicit(self):
        code, log, evidence, scans = self.run_scan(waived=True)
        self.assertEqual(code, 0, log)
        self.assertEqual(scans, ["secret"])
        self.assertEqual(evidence["vulnerability_scan"], "WAIVED")

    def test_refuses_malformed_or_unbound_evidence(self):
        bad_identity = report("empty")
        bad_identity["Metadata"]["ImageID"] = "sha256:" + "b" * 64
        bad_platform = report("empty")
        bad_platform["Metadata"]["ImageConfig"]["architecture"] = "arm64"
        bad_results = report("empty") | {"Results": False}
        bad_item = report("empty") | {"Results": [{"Target": "test", "Secrets": {}}]}
        multi_document = json.dumps(report("empty")) + "\n" + json.dumps(report("empty"))
        for invalid in (False, "", "{", {}, bad_identity, bad_platform, bad_results, bad_item, multi_document):
            with self.subTest(invalid=invalid):
                code, log, evidence, _ = self.run_scan(vuln=invalid)
                self.assertEqual(code, 1)
                self.assertIn("report is missing, malformed or for a different image", log)
                self.assertIsNone(evidence)

    def test_process_failure_never_certifies_provided_results(self):
        code, log, evidence, _ = self.run_scan(vuln=report("vulnerability"), fail_scanner=True)
        self.assertEqual(code, 1)
        self.assertIn("scanner failed (exit 42)", log)
        self.assertIsNone(evidence)


if __name__ == "__main__":
    unittest.main()
