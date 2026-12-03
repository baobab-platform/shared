#!/usr/bin/env python3
import copy
from datetime import datetime, timedelta
import importlib.util
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

SCRIPT = Path(__file__).resolve().parents[1] / 'validate-identity-runtime-contracts.py'
spec = importlib.util.spec_from_file_location('runtime_contracts', SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class RuntimeProfiles(unittest.TestCase):
    def setUp(self):
        self.profile = json.loads((m.IDENTITY / 'examples/runtime-profile-hydra.json').read_text())

    def verified(self):
        p = copy.deepcopy(self.profile)
        p['capability_observations'][0].update(verification_status='VERIFIED', evidence={
            'evidence_reference': 'ref_ciconformance', 'artifact_digest': p['artifact_digest'],
            'observed_at': '2026-10-04T09:00:00Z', 'expires_at': '2026-10-05T09:00:00Z'})
        return p

    def test_examples_and_verified(self):
        m.main()
        self.assertEqual([], m.validate_profile(self.verified()))

    def test_verified_requires_evidence(self):
        self.profile['capability_observations'][0]['verification_status'] = 'VERIFIED'
        self.assertTrue(m.validate_profile(self.profile))

    def test_nonverified_cannot_claim_evidence(self):
        for status in ('UNVERIFIED', 'UNSUPPORTED', 'DEPLOYMENT_DEPENDENT'):
            with self.subTest(status=status):
                p = self.verified()
                p['capability_observations'][0]['verification_status'] = status
                self.assertTrue(m.validate_profile(p))

    def test_evidence_artifact_and_dates(self):
        for key, value in [('artifact_digest', 'sha256:' + 'b'*64),
                           ('observed_at', '2026-10-06T09:00:00Z'),
                           ('expires_at', self.profile['published_at']),
                           ('expires_at', '2026-10-01T09:00:00Z'),
                           ('observed_at', '2026-10-04T09:00:00'),
                           ('evidence_reference', 'evr_wrongdomain')]:
            with self.subTest(key=key, value=value):
                p = self.verified()
                p['capability_observations'][0]['evidence'][key] = value
                self.assertTrue(m.validate_profile(p))

    def test_duplicate_facet_with_different_status(self):
        p = self.profile
        item = copy.deepcopy(p['capability_observations'][0])
        item['verification_status'] = 'UNSUPPORTED'
        p['capability_observations'].append(item)
        self.assertTrue(m.validate_profile(p))

    def test_enums_fail_closed(self):
        for key, value in [('verification_status', ' VERIFIED '), ('verification_status', 'ACTIVE'),
                           ('capability', 'PASSKEY '), ('capability', 'identity.authentication.perform')]:
            p = copy.deepcopy(self.profile)
            p['capability_observations'][0][key] = value
            self.assertTrue(m.validate_profile(p))

    def test_identifiers_and_bounds(self):
        for key, value in [('provider_id', 'keycloak'), ('engine_instance_id', 'provider_hydra'),
                           ('configuration_reference', 'https://example.com/secret'),
                           ('security_domain_reference', 'tenant_abc'), ('artifact_digest', 'latest'),
                           ('revision', 0), ('published_at', '2026-10-04'),
                           ('capability_observations', [])]:
            p = copy.deepcopy(self.profile)
            p[key] = value
            self.assertTrue(m.validate_profile(p))

    def test_business_health_and_credentials_rejected(self):
        for key in ('tenant_id', 'organisation_id', 'lifecycle', 'health', 'provider_type', 'client_secret'):
            p = copy.deepcopy(self.profile)
            p[key] = 'sensitive-value-must-not-appear'
            errors = m.validate_profile(p)
            self.assertTrue(errors)
            self.assertNotIn(p[key], str(errors))
        for key in ('token', 'private_key', 'logs'):
            p = self.verified()
            p['capability_observations'][0]['evidence'][key] = 'secret'
            self.assertTrue(m.validate_profile(p))

    def test_historical_publication_is_not_current_eligibility(self):
        # Static validation intentionally does not decide current runtime selection.
        p = self.verified()
        p['published_at'] = '2020-01-01T09:15:00Z'
        p['capability_observations'][0]['evidence'].update(
            observed_at='2020-01-01T09:00:00Z', expires_at='2020-01-02T09:00:00Z')
        self.assertEqual([], m.validate_profile(p))


class SessionRiskObservationShape(unittest.TestCase):
    schema = json.loads((m.IDENTITY / "session-risk-observation.schema.json").read_text())
    request = {
        "issuer": "https://issuer.example.test",
        "subject": "synthetic-subject",
        "session_id": "synthetic-session",
        "operation": "HIGH_VALUE_APPROVAL",
        "nonce": "a" * 48,
    }
    observation = request | {
        "level": "medium",
        "observed_at": "2026-11-29T00:00:20Z",
        "recovery_state": "clear",
        "recovery_checked_through": "2026-11-29T00:00:10Z",
        "risk_reference": "ref_synthetic_risk",
        "recovery_reference": "ref_synthetic_recovery",
    }

    def validator(self, definition):
        return Draft202012Validator(
            self.schema | {"$ref": f"#/$defs/{definition}"},
            format_checker=FormatChecker(),
        )

    def test_closed_request_and_observation_shapes(self):
        Draft202012Validator.check_schema(self.schema)
        for name, example in (("ObserveRequest", self.request), ("Observation", self.observation)):
            validator = self.validator(name)
            with self.subTest(name=name):
                self.assertTrue(validator.is_valid(example))
                self.assertFalse(validator.is_valid(example | {"access_token": "synthetic"}))
                for key in example:
                    self.assertFalse(validator.is_valid({k: v for k, v in example.items() if k != key}))

    def test_request_and_response_share_tuple_constraints(self):
        for name, example in (("ObserveRequest", self.request), ("Observation", self.observation)):
            validator = self.validator(name)
            for patch in (
                {"issuer": "http://issuer.example.test"},
                {"operation": "UNREGISTERED"},
                {"session_id": ""},
                {"nonce": "A" * 48},
                {"nonce": "a" * 47},
            ):
                with self.subTest(name=name, patch=patch):
                    self.assertFalse(validator.is_valid(example | patch))

    def test_refuses_unknown_states_and_malformed_evidence(self):
        validator = self.validator("Observation")
        for patch in (
            {"level": "unknown"},
            {"recovery_state": "unknown"},
            {"observed_at": "2026-11-29T00:00:20"},
            {"recovery_checked_through": "invalid"},
            {"risk_reference": "https://issuer.example.test/risk"},
            {"recovery_reference": None},
            {"authority_granted": True},
        ):
            with self.subTest(patch=patch):
                self.assertFalse(validator.is_valid(self.observation | patch))

    def test_original_references_match_the_full_iam_token(self):
        validator = self.validator("Observation")
        for field in ("risk_reference", "recovery_reference"):
            for value in ("ref_a0_-a0_-", "ref_" + "a" * 128):
                with self.subTest(field=field, value=value):
                    self.assertTrue(validator.is_valid(self.observation | {field: value}))
            for value in (
                "ref_abcdefgh\n",
                "ref_abcdefgh\r\n",
                "ref_abcdefgh\u2028",
                "ref_ABCDEFGH",
                "ref_abcdefg",
                "ref_" + "a" * 129,
            ):
                with self.subTest(field=field, value=value):
                    self.assertFalse(validator.is_valid(self.observation | {field: value}))

    def matches_synthetic_exchange(self, response, started_at, received_at):
        # Wire semantics only. This test model assumes an authenticated channel
        # and never evaluates producer trust, nonce consumption or source custody.
        if not self.validator("Observation").is_valid(response):
            return False
        if any(response[key] != value for key, value in self.request.items()):
            return False
        observed = datetime.fromisoformat(response["observed_at"])
        watermark = datetime.fromisoformat(response["recovery_checked_through"])
        earliest = received_at - timedelta(seconds=30)
        return started_at <= observed <= received_at and earliest <= watermark <= observed

    def test_valid_shape_does_not_accept_a_different_request_tuple(self):
        started = datetime.fromisoformat("2026-11-29T00:00:15Z")
        received = datetime.fromisoformat("2026-11-29T00:00:30Z")
        self.assertTrue(self.matches_synthetic_exchange(self.observation, started, received))
        for key, value in (
            ("issuer", "https://other.example.test"),
            ("subject", "another-subject"),
            ("session_id", "another-session"),
            ("operation", "BUYER_COMMIT"),
            ("nonce", "b" * 48),
        ):
            with self.subTest(key=key):
                response = self.observation | {key: value}
                self.assertTrue(self.validator("Observation").is_valid(response))
                self.assertFalse(self.matches_synthetic_exchange(response, started, received))

    def test_observation_and_recovery_watermark_boundaries(self):
        started = datetime.fromisoformat("2026-11-29T00:00:15Z")
        received = datetime.fromisoformat("2026-11-29T00:00:30Z")
        for name, observed, watermark, valid in (
            ("at start", "00:00:15Z", "00:00:00Z", True),
            ("at receipt", "00:00:30Z", "00:00:00Z", True),
            ("watermark at observation", "00:00:20Z", "00:00:20Z", True),
            ("before start", "00:00:14.999999Z", "00:00:00Z", False),
            ("future observation", "00:00:30.000001Z", "00:00:00Z", False),
            ("stale watermark", "00:00:20Z", "02:59:59.999999+03:00", False),
            ("watermark ahead of observation", "00:00:20Z", "00:00:21Z", False),
            ("same instants with offsets", "02:00:15+02:00", "02:00:00+02:00", True),
        ):
            with self.subTest(name=name):
                response = self.observation | {
                    "observed_at": "2026-11-29T" + observed,
                    "recovery_checked_through": "2026-11-29T" + watermark,
                }
                self.assertTrue(self.validator("Observation").is_valid(response))
                self.assertEqual(valid, self.matches_synthetic_exchange(response, started, received))
        self.assertFalse(self.matches_synthetic_exchange(self.observation, received, started))

    def test_session_risk_proposal_stays_private_until_owner_and_runtime_acceptance(self):
        identity = m.IDENTITY
        readme = (identity / "README.md").read_text(encoding="utf-8")
        capabilities = (identity / "capabilities.yaml").read_text(encoding="utf-8")
        authority_policy = (identity / "runtime-authority-policy.yaml").read_text(encoding="utf-8")

        self.assertIn("Owner acceptance register", readme)
        self.assertIn("No cross-repository owner acceptance is recorded", readme)
        self.assertIn("Runtime qualification matrix — not implemented by this proposal", readme)
        for scenario in (
            "single-use nonce/replay semantics",
            "source generation",
            "trusted-clock reversal",
            "outside the freshness window",
            "source-generation change without verified reset",
            "revoked key/credential",
            "Missing, unavailable, partial or contradictory risk/recovery evidence",
            "Provider session IDs or original references exposed to browser",
        ):
            with self.subTest(scenario=scenario):
                self.assertIn(scenario, readme)

        # The schema is deliberately additive and must not become a capability,
        # workload grant, runtime facet or provider binding in this proposal.
        self.assertNotIn("session-risk-observation", capabilities)
        self.assertNotIn("session-risk", authority_policy)


if __name__ == '__main__':
    unittest.main()
