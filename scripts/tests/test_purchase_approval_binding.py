"""Contract, digest-vector and protocol-model tests for purchase approval binding.

These tests do not claim to exercise IAM, CP or Trade runtime/DB behaviour.
Those source-pinned integration tests are required before consumer adoption.
"""
import base64
import copy
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import unicodedata
import unittest

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"
SCHEMA_PATH = CONTRACTS / "trade/v2/purchase-approval-binding.schema.json"
VECTORS_PATH = CONTRACTS / "trade/v2/purchase-approval-binding.digest-vectors.json"
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
VECTORS = json.loads(VECTORS_PATH.read_text(encoding="utf-8"))
PROFILE = "BAOBAB_TRADE_PURCHASE_APPROVAL_V1"
SAFE_INTEGER = 9007199254740991


def no_duplicate_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key: {key}")
        result[key] = value
    return result


def parse_binding_json(raw_json):
    """Parse untrusted binding JSON without losing duplicate object keys."""
    if not isinstance(raw_json, str):
        raise TypeError("binding JSON input must be text")
    return json.loads(
        raw_json,
        object_pairs_hook=no_duplicate_pairs,
        parse_constant=lambda value: (_ for _ in ()).throw(
            ValueError(f"non-finite JSON number: {value}")
        ),
    )


def load_json(path):
    return parse_binding_json(path.read_text(encoding="utf-8"))


def canonical_binding_bytes(raw_json):
    """Required wire-input path: reject duplicates before schema checks/digesting."""
    document = parse_binding_json(raw_json)
    if not isinstance(document, dict):
        raise ValueError("purchase approval binding JSON must be an object")
    return canonical_bytes(document)


def validate_canonical_value(value):
    if value is None or isinstance(value, bool):
        return
    if isinstance(value, int):
        if abs(value) > SAFE_INTEGER:
            raise ValueError("integer exceeds the interoperable safe range")
        return
    if isinstance(value, float):
        raise ValueError("floating-point values are forbidden in digest inputs")
    if isinstance(value, str):
        if unicodedata.normalize("NFC", value) != value:
            raise ValueError("digest strings must be Unicode NFC")
        if any(0xD800 <= ord(character) <= 0xDFFF for character in value):
            raise ValueError("unpaired surrogate code points are forbidden")
        return
    if isinstance(value, list):
        for item in value:
            validate_canonical_value(item)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str) or unicodedata.normalize("NFC", key) != key:
                raise ValueError("digest object keys must be NFC strings")
            validate_canonical_value(key)
            validate_canonical_value(item)
        return
    raise ValueError(f"unsupported digest input type: {type(value).__name__}")


def canonical_string(value):
    """Encode one JSON string with the profile's single permitted escape form."""
    validate_canonical_value(value)
    short_escapes = {
        '"': '\\"',
        '\\': '\\\\',
        '\b': '\\b',
        '\t': '\\t',
        '\n': '\\n',
        '\f': '\\f',
        '\r': '\\r',
    }
    pieces = ['"']
    for character in value:
        if character in short_escapes:
            pieces.append(short_escapes[character])
        elif ord(character) <= 0x1F:
            pieces.append(f"\\u{ord(character):04x}")
        else:
            pieces.append(character)
    pieces.append('"')
    return "".join(pieces)


def canonical_json(document):
    validate_canonical_value(document)
    if document is None:
        return "null"
    if document is True:
        return "true"
    if document is False:
        return "false"
    if isinstance(document, int):
        return str(document)
    if isinstance(document, str):
        return canonical_string(document)
    if isinstance(document, list):
        return "[" + ",".join(canonical_json(item) for item in document) + "]"
    if isinstance(document, dict):
        return "{" + ",".join(
            canonical_string(key) + ":" + canonical_json(document[key])
            for key in sorted(document)
        ) + "}"
    raise ValueError(f"unsupported digest input type: {type(document).__name__}")


def canonical_bytes(document):
    return canonical_json(document).encode("utf-8")


def normalize_purchase_facts(document):
    validate_preimage("PurchaseFactsV1", document)
    result = copy.deepcopy(document)
    line_ids = {line["line_id"] for line in result["lines"]}
    if len(line_ids) != len(result["lines"]):
        raise ValueError("duplicate purchase line identity")
    charge_ids = {
        (charge["component_kind"], charge["source_reference"])
        for charge in result["charges"]
    }
    if len(charge_ids) != len(result["charges"]):
        raise ValueError("duplicate purchase charge identity")
    result["lines"] = sorted(
        result["lines"], key=lambda line: (line["position"], line["line_id"])
    )
    result["charges"] = sorted(
        result["charges"],
        key=lambda charge: (charge["component_kind"], charge["source_reference"]),
    )
    return result


def normalize_valuation(document):
    result = copy.deepcopy(document)
    result["components"] = sorted(
        result["components"],
        key=lambda component: (
            component["component_kind"],
            component["source_reference"],
        ),
    )
    return result


def domain_digest(domain, document):
    payload = domain.encode("ascii") + b"\x00" + canonical_bytes(document)
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def transaction_digest(document):
    return domain_digest(
        "baobab.trade.purchase-approval.transaction.v1",
        normalize_purchase_facts(document),
    )


def authority_digest(document):
    validate_preimage("AuthorityFactsV1", document)
    return domain_digest(
        "baobab.trade.purchase-approval.authority.v1",
        document,
    )


def authentication_binding(document):
    validate_preimage("AuthenticationFactsV1", document)
    return domain_digest(
        "baobab.trade.purchase-approval.authentication.v1",
        document,
    )


def valuation_digest(document):
    binding = {
        "basis": document["basis"],
        "buyer_commitment_amount_minor": document["buyer_commitment_amount_minor"],
        "components": normalize_valuation(document)["components"],
        "currency": document["currency"],
        "maximum_commitment_reference": document.get("maximum_commitment_reference"),
        "resource_id": document["resource_id"],
        "resource_version": document["resource_version"],
        "transaction_digest": document["transaction_digest"],
    }
    return "sha256:" + hashlib.sha256(canonical_bytes(binding)).hexdigest()


def instant(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def valid_proof_window(challenge, proof, checked_at):
    issued = instant(challenge["issued_at"])
    challenge_expires = instant(challenge["expires_at"])
    authenticated = instant(proof["authenticated_at"])
    proof_expires = instant(proof["expires_at"])
    return (
        issued < challenge_expires <= issued + timedelta(seconds=90)
        and issued <= authenticated < challenge_expires
        and authenticated < proof_expires <= authenticated + timedelta(seconds=30)
        and authenticated <= checked_at < proof_expires
    )


def valuation_reconciles(valuation, purchase_facts):
    """Require an exact source-level crosswalk from PurchaseFactsV1 to valuation components.

    Line sources are deterministic: line_id, line_id + ':discount', and
    line_id + ':tax'. Every other component maps one-to-one to a purchase
    charge by (component_kind, source_reference). V1 has no unbound external
    valuation sources or implicit aggregation.
    """
    expected = {}
    try:
        for line in purchase_facts["lines"]:
            merchandise = Decimal(line["quantity"]) * line["unit_price_minor"]
            if merchandise != merchandise.to_integral_value():
                return False
            expected[("MERCHANDISE", line["line_id"])] = int(merchandise)
            expected[("ITEM_DISCOUNT", line["line_id"] + ":discount")] = line["discount_minor"]
            expected[("TAX", line["line_id"] + ":tax")] = line["tax_minor"]
        for charge in purchase_facts["charges"]:
            identity = (charge["component_kind"], charge["source_reference"])
            if identity in expected:
                return False
            expected[identity] = charge["amount_minor"]
        actual = {}
        for component in valuation["components"]:
            identity = (component["component_kind"], component["source_reference"])
            if identity in actual:
                return False
            actual[identity] = component["amount_minor"]
        return (
            actual == expected
            and sum(actual.values()) == valuation["buyer_commitment_amount_minor"]
        )
    except (KeyError, TypeError, InvalidOperation, ValueError):
        return False


def coherent(binding, valuation, transaction_input, *, checked_at, authority_input=None, authentication_input=None):
    # Semantic coherence is evaluated only after both public wire documents
    # satisfy their canonical schemas and all referenced contract definitions.
    if not VALIDATOR.is_valid(binding) or not VALUATION_VALIDATOR.is_valid(valuation):
        return False
    authority = AUTHORITY if authority_input is None else authority_input
    authentication = AUTHENTICATION if authentication_input is None else authentication_input
    if binding["digest_profile"] != PROFILE:
        return False
    if binding["approval_id"] != authority["approval_id"]:
        return False
    if binding["approval_revision"] != authority["approval_revision"]:
        return False
    if binding["authority_digest"] != authority_digest(authority):
        return False
    if binding["authentication_binding"] != authentication_binding(authentication):
        return False
    # AUTHENTICATION represents independently authenticated IAM fixture facts.
    # A matching digest alone does not bind the copy of these facts on the wire.
    for key in (
        "operation", "iam_assurance_operation", "attempt_id", "idempotency_key",
        "challenge", "proof", "transaction_digest", "authority_digest",
        "valuation_id", "valuation_digest", "amount_minor", "currency", "currency_scale",
    ):
        if binding[key] != authentication[key]:
            return False
    if binding["purchase"] != transaction_input["purchase"]:
        return False
    if binding["transaction_digest"] != transaction_digest(transaction_input):
        return False
    if not valuation_reconciles(valuation, transaction_input):
        return False
    if binding["valuation_digest"] != valuation_digest(valuation):
        return False
    for binding_key, authority_key in (
        ("approval_policy_revision", "approval_policy_revision"),
        ("approver_role_revision", "approver_role_revision"),
        ("approver_principal_id", "approver_principal_id"),
        ("initiator_principal_id", "initiator_principal_id"),
        ("tenant_id", "tenant_id"),
        ("seller_legal_entity_id", "seller_legal_entity_id"),
        ("canonical_organisation_id", "canonical_organisation_id"),
        ("buyer_organisation_id", "buyer_organisation_id"),
        ("buyer_membership_id", "buyer_membership_id"),
        ("membership_revision", "buyer_membership_revision"),
        ("seller_binding_reference", "seller_binding_reference"),
        ("cp_context_id", "cp_context_id"),
        ("capability_decision_reference", "capability_decision_reference"),
        ("market_id", "market_id"),
        ("step_up_rule", "step_up_rule"),
    ):
        if binding[binding_key] != authority[authority_key]:
            return False
    for binding_key, transaction_key in (
        ("tenant_id", "tenant_id"),
        ("seller_legal_entity_id", "seller_legal_entity_id"),
        ("canonical_organisation_id", "canonical_organisation_id"),
        ("buyer_organisation_id", "buyer_organisation_id"),
        ("market_id", "market_id"),
    ):
        if binding[binding_key] != transaction_input[transaction_key]:
            return False
    if binding["iam_assurance_operation"] != "HIGH_VALUE_APPROVAL":
        return False
    if binding["initiator_principal_id"] == binding["approver_principal_id"]:
        return False
    if binding["amount_minor"] != valuation["buyer_commitment_amount_minor"]:
        return False
    if binding["currency"] != valuation["currency"]:
        return False
    if binding["valuation_id"] != valuation["valuation_id"]:
        return False
    if binding["valuation_digest"] != valuation["valuation_digest"]:
        return False
    if binding["transaction_digest"] != valuation["transaction_digest"]:
        return False
    if binding["purchase"]["id"] != valuation["resource_id"]:
        return False
    if binding["purchase"]["version"] != valuation["resource_version"]:
        return False
    if binding["currency"] != transaction_input["currency"]["code"]:
        return False
    if binding["currency_scale"] != transaction_input["currency"]["scale"]:
        return False
    if authority["currency"]["code"] != transaction_input["currency"]["code"]:
        return False
    if authority["currency"]["scale"] != transaction_input["currency"]["scale"]:
        return False
    if authority["currency"]["code"] != binding["currency"] or authority["currency"]["scale"] != binding["currency_scale"]:
        return False
    if binding["step_up_rule"]["currency"] != binding["currency"]:
        return False
    threshold = binding["step_up_rule"]["threshold_minor"]
    amount = binding["amount_minor"]
    comparison = binding["step_up_rule"]["comparison"]
    if comparison == "ABOVE" and not amount > threshold:
        return False
    if comparison == "AT_OR_ABOVE" and not amount >= threshold:
        return False

    return valid_proof_window(binding["challenge"], binding["proof"], checked_at)


def replay_disposition(existing, incoming):
    if existing["idempotency_key"] == incoming["idempotency_key"]:
        if (
            existing["attempt_id"] == incoming["attempt_id"]
            and existing["binding_digest"] == incoming["binding_digest"]
        ):
            return "RETURN_ORIGINAL_OUTCOME"
        return "IDEMPOTENCY_CONFLICT"
    if existing["proof_id"] == incoming["proof_id"]:
        return "PROOF_REPLAY"
    if (
        existing["approval_id"] == incoming["approval_id"]
        and existing["approval_revision"] == incoming["approval_revision"]
        and existing["state"] in {"APPROVED", "REJECTED", "CANCELLED"}
    ):
        return "TERMINAL_APPROVAL_NO_REEXECUTION"
    return "NEW_ATTEMPT"


REGISTRY = Registry()
for schema_path in CONTRACTS.rglob("*.json"):
    dependency = load_json(schema_path)
    if isinstance(dependency, dict) and isinstance(dependency.get("$id"), str):
        REGISTRY = REGISTRY.with_resource(
            dependency["$id"], Resource.from_contents(dependency)
        )
VALIDATOR = Draft202012Validator(
    SCHEMA, registry=REGISTRY, format_checker=FormatChecker()
)
PREIMAGE_VALIDATORS = {
    name: Draft202012Validator(
        {"$ref": SCHEMA["$id"] + "#/$defs/" + name},
        registry=REGISTRY,
        format_checker=FormatChecker(),
    )
    for name in ("PurchaseFactsV1", "AuthorityFactsV1", "AuthenticationFactsV1")
}

def validate_preimage(name, document):
    errors = sorted(PREIMAGE_VALIDATORS[name].iter_errors(document), key=lambda error: list(error.path))
    if errors:
        error = errors[0]
        location = ".".join(str(part) for part in error.path) or "$"
        raise ValueError(f"invalid {name} at {location}: {error.message}")
VALUATION_SCHEMA = load_json(CONTRACTS / "trade/v2/buyer-commitment-valuation.schema.json")
VALUATION_VALIDATOR = Draft202012Validator(
    VALUATION_SCHEMA, registry=REGISTRY, format_checker=FormatChecker()
)

TRANSACTION_VECTOR = next(v for v in VECTORS["vectors"] if v["name"] == "purchase-facts-v1")
AUTHORITY_VECTOR = next(v for v in VECTORS["vectors"] if v["name"] == "authority-facts-v1")
AUTHENTICATION_VECTOR = next(v for v in VECTORS["vectors"] if v["name"] == "authentication-facts-v1")
VALUATION_VECTOR = next(v for v in VECTORS["vectors"] if v["name"] == "buyer-commitment-valuation-existing-profile")
TRANSACTION = TRANSACTION_VECTOR["input"]
AUTHORITY = AUTHORITY_VECTOR["input"]
AUTHENTICATION = AUTHENTICATION_VECTOR["input"]
CHECKED_AT = instant("2026-12-03T12:00:15Z")

VALUATION = {
    "valuation_id": "019a0915-a8c0-7000-8000-000000000007",
    "resource_id": "quote_synthetic01",
    "resource_version": 12,
    "transaction_digest": TRANSACTION_VECTOR["expected_digest"],
    "currency": "ZAR",
    "basis": "FINAL_PRICED",
    "components": [
        {"component_kind": "MERCHANDISE", "amount_minor": 200000, "determination": "FINAL", "source_reference": "line_001"},
        {"component_kind": "ITEM_DISCOUNT", "amount_minor": -10000, "determination": "FINAL", "source_reference": "line_001:discount"},
        {"component_kind": "TAX", "amount_minor": 18000, "determination": "FINAL", "source_reference": "line_001:tax"},
        {"component_kind": "MERCHANDISE", "amount_minor": 200000, "determination": "FINAL", "source_reference": "line_002"},
        {"component_kind": "ITEM_DISCOUNT", "amount_minor": 0, "determination": "FINAL", "source_reference": "line_002:discount"},
        {"component_kind": "TAX", "amount_minor": 36000, "determination": "FINAL", "source_reference": "line_002:tax"},
        {"component_kind": "SHIPPING", "amount_minor": 15000, "determination": "FINAL", "source_reference": "shipping_001"},
        {"component_kind": "HANDLING", "amount_minor": 5000, "determination": "FINAL", "source_reference": "handling_001"},
        {"component_kind": "INSURANCE", "amount_minor": 2000, "determination": "FINAL", "source_reference": "insurance_001"},
        {"component_kind": "DUTY_AND_IMPORT_CHARGE", "amount_minor": 0, "determination": "FINAL", "source_reference": "duty_001"},
    ],
    "buyer_commitment_amount_minor": 466000,
    "valued_at": "2026-12-03T11:58:00Z",
}
VALUATION["valuation_digest"] = valuation_digest(VALUATION)

# The authentication preimage binds the exact valuation profile fixture used
# by this conformance case; the independent golden vector above remains fixed.
AUTHENTICATION = copy.deepcopy(AUTHENTICATION)
AUTHENTICATION.update({
    "transaction_digest": TRANSACTION_VECTOR["expected_digest"],
    "authority_digest": AUTHORITY_VECTOR["expected_digest"],
    "valuation_id": VALUATION["valuation_id"],
    "valuation_digest": VALUATION["valuation_digest"],
    "amount_minor": VALUATION["buyer_commitment_amount_minor"],
    "currency": VALUATION["currency"],
    "currency_scale": TRANSACTION["currency"]["scale"],
})

BINDING = {
    "operation": "trade.purchase-approval.decide",
    "iam_assurance_operation": AUTHENTICATION["iam_assurance_operation"],
    "intended_decision": "APPROVED",
    "digest_profile": PROFILE,
    "attempt_id": AUTHENTICATION["attempt_id"],
    "idempotency_key": AUTHENTICATION["idempotency_key"],
    "challenge": AUTHENTICATION["challenge"],
    "proof": AUTHENTICATION["proof"],
    "authentication_binding": authentication_binding(AUTHENTICATION),
    "approver_principal_id": AUTHORITY["approver_principal_id"],
    "initiator_principal_id": AUTHORITY["initiator_principal_id"],
    "approver_role_revision": AUTHORITY["approver_role_revision"],
    "tenant_id": AUTHORITY["tenant_id"],
    "seller_legal_entity_id": AUTHORITY["seller_legal_entity_id"],
    "canonical_organisation_id": AUTHORITY["canonical_organisation_id"],
    "buyer_organisation_id": AUTHORITY["buyer_organisation_id"],
    "buyer_membership_id": AUTHORITY["buyer_membership_id"],
    "membership_revision": AUTHORITY["buyer_membership_revision"],
    "seller_binding_reference": AUTHORITY["seller_binding_reference"],
    "cp_context_id": AUTHORITY["cp_context_id"],
    "capability_decision_reference": AUTHORITY["capability_decision_reference"],
    "market_id": AUTHORITY["market_id"],
    "approval_id": AUTHORITY["approval_id"],
    "approval_revision": AUTHORITY["approval_revision"],
    "approval_policy_revision": AUTHORITY["approval_policy_revision"],
    "purchase": TRANSACTION["purchase"],
    "amount_minor": VALUATION["buyer_commitment_amount_minor"],
    "currency": VALUATION["currency"],
    "currency_scale": TRANSACTION["currency"]["scale"],
    "valuation_id": VALUATION["valuation_id"],
    "valuation_digest": VALUATION["valuation_digest"],
    "transaction_digest": TRANSACTION_VECTOR["expected_digest"],
    "step_up_rule": AUTHORITY["step_up_rule"],
    "authority_digest": AUTHORITY_VECTOR["expected_digest"],
}


class PurchaseApprovalBindingTests(unittest.TestCase):
    def test_digest_preimages_are_closed_and_validate_every_golden_vector(self):
        for name, vector in (("PurchaseFactsV1", TRANSACTION_VECTOR), ("AuthorityFactsV1", AUTHORITY_VECTOR), ("AuthenticationFactsV1", AUTHENTICATION_VECTOR)):
            with self.subTest(preimage=name):
                validate_preimage(name, vector["input"])
                self.assertEqual(vector["expected_digest"], {
                    "PurchaseFactsV1": transaction_digest,
                    "AuthorityFactsV1": authority_digest,
                    "AuthenticationFactsV1": authentication_binding,
                }[name](vector["input"]))
                missing = copy.deepcopy(vector["input"])
                del missing[next(iter(missing))]
                with self.assertRaisesRegex(ValueError, "invalid " + name):
                    {"PurchaseFactsV1": transaction_digest, "AuthorityFactsV1": authority_digest, "AuthenticationFactsV1": authentication_binding}[name](missing)
                extra = copy.deepcopy(vector["input"])
                extra["unregistered_field"] = "not-permitted"
                with self.assertRaisesRegex(ValueError, "invalid " + name):
                    {"PurchaseFactsV1": transaction_digest, "AuthorityFactsV1": authority_digest, "AuthenticationFactsV1": authentication_binding}[name](extra)
        malformed = copy.deepcopy(TRANSACTION)
        malformed["lines"][0]["unregistered_line_fact"] = "not-permitted"
        with self.assertRaisesRegex(ValueError, "invalid PurchaseFactsV1"):
            transaction_digest(malformed)
        malformed = copy.deepcopy(TRANSACTION)
        malformed["lines"][0]["unit_price_minor"] = "100000"
        with self.assertRaisesRegex(ValueError, "invalid PurchaseFactsV1"):
            transaction_digest(malformed)
        malformed = copy.deepcopy(AUTHORITY)
        malformed["currency"]["unexpected"] = 2
        with self.assertRaisesRegex(ValueError, "invalid AuthorityFactsV1"):
            authority_digest(malformed)
        malformed = copy.deepcopy(AUTHORITY)
        malformed["currency"]["scale"] = "2"
        with self.assertRaisesRegex(ValueError, "invalid AuthorityFactsV1"):
            authority_digest(malformed)
        malformed = copy.deepcopy(AUTHENTICATION)
        malformed["challenge"]["unexpected"] = "not-permitted"
        with self.assertRaisesRegex(ValueError, "invalid AuthenticationFactsV1"):
            authentication_binding(malformed)
        malformed = copy.deepcopy(AUTHENTICATION)
        malformed["iam_assurance_operation"] = "A2_SESSION"
        with self.assertRaisesRegex(ValueError, "invalid AuthenticationFactsV1"):
            authentication_binding(malformed)
        malformed = copy.deepcopy(AUTHENTICATION)
        malformed["amount_minor"] = "466000"
        with self.assertRaisesRegex(ValueError, "invalid AuthenticationFactsV1"):
            authentication_binding(malformed)

    def test_authority_currency_and_scale_must_match_transaction_and_binding(self):
        for field, value in (("code", "UGX"), ("scale", 0)):
            with self.subTest(field=field):
                changed_authority = copy.deepcopy(AUTHORITY)
                changed_authority["currency"][field] = value
                changed_authentication = copy.deepcopy(AUTHENTICATION)
                changed_authentication["authority_digest"] = authority_digest(changed_authority)
                changed_binding = copy.deepcopy(BINDING)
                changed_binding["authority_digest"] = changed_authentication["authority_digest"]
                changed_binding["authentication_binding"] = authentication_binding(changed_authentication)
                self.assertFalse(coherent(
                    changed_binding, VALUATION, TRANSACTION, checked_at=CHECKED_AT,
                    authority_input=changed_authority, authentication_input=changed_authentication,
                ))

    def test_valuation_components_reconcile_exactly_to_purchase_sources(self):
        self.assertTrue(valuation_reconciles(VALUATION, TRANSACTION))
        changed = copy.deepcopy(VALUATION)
        changed["components"][0]["amount_minor"] += 100
        changed["components"][1]["amount_minor"] -= 100
        changed["valuation_digest"] = valuation_digest(changed)
        self.assertEqual(VALUATION["buyer_commitment_amount_minor"], changed["buyer_commitment_amount_minor"])
        self.assertFalse(valuation_reconciles(changed, TRANSACTION))
        self.assertFalse(coherent(BINDING, changed, TRANSACTION, checked_at=CHECKED_AT))

        changed_reference = copy.deepcopy(VALUATION)
        changed_reference["components"][0]["source_reference"] = "unmapped_merchandise_source"
        changed_reference["valuation_digest"] = valuation_digest(changed_reference)
        self.assertFalse(valuation_reconciles(changed_reference, TRANSACTION))
        self.assertFalse(coherent(BINDING, changed_reference, TRANSACTION, checked_at=CHECKED_AT))

    def test_valuation_total_equals_the_reconciled_component_sum(self):
        changed = copy.deepcopy(VALUATION)
        changed["buyer_commitment_amount_minor"] += 1
        changed["valuation_digest"] = valuation_digest(changed)
        self.assertFalse(valuation_reconciles(changed, TRANSACTION))
        self.assertFalse(coherent(BINDING, changed, TRANSACTION, checked_at=CHECKED_AT))

    def test_valuation_crosswalk_handles_exact_fractional_minor_units_and_rejects_rounding(self):
        purchase = copy.deepcopy(TRANSACTION)
        line = purchase["lines"][0]
        line["quantity"] = "0.5"
        line["unit_price_minor"] = 200

        valuation = copy.deepcopy(VALUATION)
        merchandise = next(
            component for component in valuation["components"]
            if component["component_kind"] == "MERCHANDISE"
            and component["source_reference"] == line["line_id"]
        )
        merchandise["amount_minor"] = 100
        valuation["buyer_commitment_amount_minor"] = sum(
            component["amount_minor"] for component in valuation["components"]
        )
        valuation["valuation_digest"] = valuation_digest(valuation)
        self.assertTrue(valuation_reconciles(valuation, purchase))

        purchase["lines"][0]["quantity"] = "0.333"
        purchase["lines"][0]["unit_price_minor"] = 100
        self.assertFalse(valuation_reconciles(valuation, purchase))

    def test_step_up_comparison_has_exact_threshold_boundary_semantics(self):
        for comparison, expected in (("ABOVE", False), ("AT_OR_ABOVE", True)):
            with self.subTest(comparison=comparison):
                authority = copy.deepcopy(AUTHORITY)
                authority["step_up_rule"]["threshold_minor"] = BINDING["amount_minor"]
                authority["step_up_rule"]["comparison"] = comparison

                authentication = copy.deepcopy(AUTHENTICATION)
                authentication["authority_digest"] = authority_digest(authority)

                binding = copy.deepcopy(BINDING)
                binding["step_up_rule"] = copy.deepcopy(authority["step_up_rule"])
                binding["authority_digest"] = authentication["authority_digest"]
                binding["authentication_binding"] = authentication_binding(authentication)

                self.assertEqual(
                    expected,
                    coherent(
                        binding, VALUATION, TRANSACTION, checked_at=CHECKED_AT,
                        authority_input=authority, authentication_input=authentication,
                    ),
                )

    def test_closed_versioned_shape_and_supported_purchase_sources(self):
        Draft202012Validator.check_schema(SCHEMA)
        self.assertTrue(VALIDATOR.is_valid(BINDING))
        cart = dict(BINDING, purchase={"kind": "CART", "id": "cart_synthetic01", "version": 2})
        self.assertTrue(VALIDATOR.is_valid(cart))

    def test_every_binding_fact_is_required(self):
        for key in BINDING:
            with self.subTest(key=key):
                incomplete = copy.deepcopy(BINDING)
                del incomplete[key]
                self.assertFalse(VALIDATOR.is_valid(incomplete))

    def test_nested_challenge_and_proof_facts_are_required_and_closed(self):
        for container, key in (
            ("challenge", "id"),
            ("challenge", "nonce_digest"),
            ("challenge", "issued_at"),
            ("challenge", "expires_at"),
            ("proof", "id"),
            ("proof", "authenticated_at"),
            ("proof", "expires_at"),
        ):
            with self.subTest(container=container, key=key):
                incomplete = copy.deepcopy(BINDING)
                del incomplete[container][key]
                self.assertFalse(VALIDATOR.is_valid(incomplete))
        self.assertFalse(VALIDATOR.is_valid(dict(BINDING, challenge=dict(BINDING["challenge"], raw_nonce="secret"))))
        self.assertFalse(VALIDATOR.is_valid(dict(BINDING, proof=dict(BINDING["proof"], bearer_token="secret"))))

    def test_rejects_wrong_operation_and_unbound_or_unsafe_claims(self):
        for changes in (
            {"operation": "trade.order.commit"},
            {"operation": "HIGH_VALUE_APPROVAL"},
            {"iam_assurance_operation": "trade.purchase-approval.decide"},
            {"intended_decision": "REJECTED"},
            {"browser_amount": 1},
            {"access_token": "raw"},
            {"proof_token": "raw"},
            {"authentication_binding": "opaque-session"},
            {"seller_legal_entity_id": "legacy_alias"},
            {"currency": "zar"},
            {"currency_scale": 5},
            {"approval_revision": 0},
            {"amount_minor": 0},
            {"step_up_rule": dict(BINDING["step_up_rule"], threshold_minor=0)},
            {"idempotency_key": "not-a-uuid"},
        ):
            with self.subTest(changes=changes):
                self.assertFalse(VALIDATOR.is_valid(dict(BINDING, **changes)))

    def test_all_external_schema_references_resolve(self):
        self.assertTrue(VALIDATOR.is_valid(BINDING))
        self.assertTrue(VALUATION_VALIDATOR.is_valid(VALUATION))

    def test_digest_vectors_match_canonical_bytes_and_expected_sha256(self):
        for vector in VECTORS["vectors"]:
            with self.subTest(vector=vector["name"]):
                document = vector["input"]
                if vector["name"] == "purchase-facts-v1":
                    canonical = canonical_bytes(normalize_purchase_facts(document))
                elif vector["name"] == "buyer-commitment-valuation-existing-profile":
                    canonical = canonical_bytes(normalize_valuation(document))
                else:
                    canonical = canonical_bytes(document)
                self.assertEqual(vector["canonical_utf8"].encode("utf-8"), canonical)
                if vector["domain"] is None:
                    actual = "sha256:" + hashlib.sha256(canonical).hexdigest()
                else:
                    actual = domain_digest(vector["domain"], document if vector["name"] != "purchase-facts-v1" else normalize_purchase_facts(document))
                self.assertEqual(vector["expected_digest"], actual)

    def test_nonce_vector_is_32_bytes_and_matches_sha256(self):
        raw = base64.urlsafe_b64decode(VECTORS["nonce_vector"]["raw_base64url"] + "===")
        self.assertEqual(32, len(raw))
        self.assertEqual(
            VECTORS["nonce_vector"]["sha256"],
            "sha256:" + hashlib.sha256(raw).hexdigest(),
        )

    def test_transaction_digest_changes_for_every_material_purchase_fact(self):
        base = transaction_digest(TRANSACTION)
        mutations = []

        changed = copy.deepcopy(TRANSACTION)
        changed["lines"][0]["quantity"] = "2.001"
        mutations.append(("quantity", changed))
        changed = copy.deepcopy(TRANSACTION)
        changed["lines"][0]["unit_price_minor"] += 1
        mutations.append(("unit price", changed))
        changed = copy.deepcopy(TRANSACTION)
        changed["lines"][0]["position"] = 2
        mutations.append(("line position", changed))
        changed = copy.deepcopy(TRANSACTION)
        changed["lines"][0]["discount_minor"] -= 1
        mutations.append(("discount", changed))
        changed = copy.deepcopy(TRANSACTION)
        changed["lines"][0]["tax_minor"] += 1
        mutations.append(("tax", changed))
        changed = copy.deepcopy(TRANSACTION)
        changed["charges"][0]["amount_minor"] += 1
        mutations.append(("duty", changed))
        changed = copy.deepcopy(TRANSACTION)
        changed["charges"][1]["amount_minor"] += 1
        mutations.append(("handling", changed))
        changed = copy.deepcopy(TRANSACTION)
        changed["charges"][2]["amount_minor"] += 1
        mutations.append(("insurance", changed))
        changed = copy.deepcopy(TRANSACTION)
        changed["charges"][3]["amount_minor"] += 1
        mutations.append(("freight", changed))
        for label, key, value in (
            ("incoterm", "incoterm", "CIF"),
            ("terms revision", "terms_revision", "terms_2026_11_02"),
            ("market", "market_id", "zuribeans_ug"),
            ("seller", "seller_legal_entity_id", "SYNTHETIC-LE-02"),
            ("tenant", "tenant_id", "tn_other"),
            ("currency scale", "currency", {"code": "ZAR", "scale": 3}),
            ("currency code", "currency", {"code": "UGX", "scale": 0}),
            ("purchase version", "purchase", dict(TRANSACTION["purchase"], version=13)),
            ("buyer organisation", "buyer_organisation_id", "b2borg_other"),
            ("canonical organisation", "canonical_organisation_id", "2c8e4f6a-1b3d-4e5f-8a7c-9d0e1f2a3b4d"),
            ("purchase kind", "purchase", dict(TRANSACTION["purchase"], kind="CART")),
            ("purchase id", "purchase", dict(TRANSACTION["purchase"], id="cart_synthetic01")),
        ):
            changed = copy.deepcopy(TRANSACTION)
            changed[key] = value
            mutations.append((label, changed))

        for label, changed in mutations:
            with self.subTest(label=label):
                self.assertNotEqual(base, transaction_digest(changed))

    def test_semantic_collection_order_is_canonical_but_line_position_is_bound(self):
        reversed_lines = copy.deepcopy(TRANSACTION)
        reversed_lines["lines"].reverse()
        self.assertEqual(transaction_digest(TRANSACTION), transaction_digest(reversed_lines))
        reversed_charges = copy.deepcopy(TRANSACTION)
        reversed_charges["charges"].reverse()
        self.assertEqual(transaction_digest(TRANSACTION), transaction_digest(reversed_charges))
        moved = copy.deepcopy(TRANSACTION)
        moved["lines"][0]["position"], moved["lines"][1]["position"] = (
            moved["lines"][1]["position"], moved["lines"][0]["position"]
        )
        self.assertNotEqual(transaction_digest(TRANSACTION), transaction_digest(moved))

    def test_purchase_digest_rejects_duplicate_collection_identities(self):
        for field, mutation, error in (
            ("lines", {}, "duplicate purchase line identity"),
            ("lines", {"position": 99}, "duplicate purchase line identity"),
            ("charges", {}, "duplicate purchase charge identity"),
            ("charges", {"amount_minor": 1}, "duplicate purchase charge identity"),
        ):
            with self.subTest(collection=field, mutation=mutation):
                purchase = copy.deepcopy(TRANSACTION)
                purchase[field].append(dict(purchase[field][0], **mutation))
                with self.assertRaisesRegex(ValueError, error):
                    transaction_digest(purchase)

    def test_distinct_lines_at_same_position_are_sorted_by_identity(self):
        purchase = copy.deepcopy(TRANSACTION)
        purchase["lines"][1]["position"] = purchase["lines"][0]["position"]
        expected = transaction_digest(purchase)
        purchase["lines"].reverse()
        self.assertEqual(expected, transaction_digest(purchase))

    def test_authority_digest_changes_for_principal_relationship_and_policy_facts(self):
        base = authority_digest(AUTHORITY)
        mutations = (
            ("approval id", "approval_id", "b2bapr_other"),
            ("approval revision", "approval_revision", 8),
            ("approver", "approver_principal_id", "019a0915-a8c0-7000-8000-000000000009"),
            ("initiator", "initiator_principal_id", "019a0915-a8c0-7000-8000-000000000008"),
            ("membership revision", "buyer_membership_revision", 9),
            ("approver role revision", "approver_role_revision", 6),
            ("approval policy", "approval_policy_revision", "approval_policy_2026_11_02"),
            ("market", "market_id", "zuribeans_ug"),
            ("tenant", "tenant_id", "tn_other"),
            ("seller", "seller_legal_entity_id", "SYNTHETIC-LE-02"),
            ("CP decision", "capability_decision_reference", "synthetic:cp-decision/02"),
            ("CP context", "cp_context_id", "6f1c2a9e-4b7d-4c1e-9a3f-2d5e8b7c1a41"),
        )
        for label, key, value in mutations:
            with self.subTest(label=label):
                changed = copy.deepcopy(AUTHORITY)
                changed[key] = value
                self.assertNotEqual(base, authority_digest(changed))
        changed = copy.deepcopy(AUTHORITY)
        changed["seller_binding_reference"]["binding_version"] += 1
        self.assertNotEqual(base, authority_digest(changed))
        changed = copy.deepcopy(AUTHORITY)
        changed["step_up_rule"]["threshold_minor"] += 1
        self.assertNotEqual(base, authority_digest(changed))

    def test_authentication_binding_changes_for_every_handoff_identity(self):
        base = authentication_binding(AUTHENTICATION)
        mutations = (
            ("issuer", "issuer", "https://iam-other.example.test"),
            ("subject", "subject", "sub_other"),
            ("provider session", "provider_session_binding", "sha256:" + "3" * 64),
            ("BFF session", "bff_session_binding", "sha256:" + "4" * 64),
            ("attempt", "attempt_id", "019a0915-a8c0-7000-8000-000000000005"),
            ("idempotency", "idempotency_key", "019a0915-a8c0-7000-8000-000000000006"),
            ("valuation ID", "valuation_id", "019a0915-a8c0-7000-8000-000000000008"),
            ("valuation digest", "valuation_digest", "sha256:" + "6" * 64),
            ("amount", "amount_minor", 466001),
            ("currency", "currency", "UGX"),
            ("currency scale", "currency_scale", 0),
        )
        for label, key, value in mutations:
            with self.subTest(label=label):
                changed = copy.deepcopy(AUTHENTICATION)
                changed[key] = value
                self.assertNotEqual(base, authentication_binding(changed))
        for label, key, value in (
            ("challenge id", "id", "challenge_synthetic_02"),
            ("nonce", "nonce_digest", "sha256:" + "5" * 64),
            ("challenge expiry", "expires_at", "2026-12-03T12:00:29Z"),
        ):
            with self.subTest(label=label):
                changed = copy.deepcopy(AUTHENTICATION)
                changed["challenge"][key] = value
                self.assertNotEqual(base, authentication_binding(changed))
        for label, key, value in (
            ("proof id", "id", "proof_synthetic_02"),
            ("proof expiry", "expires_at", "2026-12-03T12:00:29Z"),
        ):
            with self.subTest(label=label):
                changed = copy.deepcopy(AUTHENTICATION)
                changed["proof"][key] = value
                self.assertNotEqual(base, authentication_binding(changed))

    def test_coherence_requires_binding_and_valuation_schema_conformance(self):
        extra_binding = copy.deepcopy(BINDING)
        extra_binding["unregistered_claim"] = "not-authoritative"
        self.assertFalse(coherent(extra_binding, VALUATION, TRANSACTION, checked_at=CHECKED_AT))

        malformed_valuation = copy.deepcopy(VALUATION)
        malformed_valuation["components"][0]["determination"] = "UNVERIFIED"
        malformed_valuation["valuation_digest"] = valuation_digest(malformed_valuation)
        self.assertFalse(VALUATION_VALIDATOR.is_valid(malformed_valuation))
        self.assertFalse(coherent(BINDING, malformed_valuation, TRANSACTION, checked_at=CHECKED_AT))

    def test_binding_matches_complete_valuation_and_separate_actors(self):
        self.assertTrue(coherent(BINDING, VALUATION, TRANSACTION, checked_at=CHECKED_AT))
        self.assertEqual([], list(VALUATION_VALIDATOR.iter_errors(VALUATION)))
        self.assertEqual(466000, VALUATION["buyer_commitment_amount_minor"])
        self.assertEqual(BINDING["amount_minor"], VALUATION["buyer_commitment_amount_minor"])

    def test_rejects_cross_field_mismatch_and_stale_or_ineligible_values(self):
        cases = []
        changed = copy.deepcopy(BINDING)
        changed["approver_principal_id"] = changed["initiator_principal_id"]
        cases.append(("same initiator and approver", changed))
        changed = copy.deepcopy(BINDING)
        changed["approval_revision"] += 1
        cases.append(("approval revision mismatch", changed))
        changed = copy.deepcopy(BINDING)
        changed["tenant_id"] = "tn_other"
        cases.append(("tenant mismatch", changed))
        changed = copy.deepcopy(BINDING)
        changed["seller_legal_entity_id"] = "SYNTHETIC-LE-02"
        cases.append(("seller mismatch", changed))
        changed = copy.deepcopy(BINDING)
        changed["membership_revision"] += 1
        cases.append(("membership revision mismatch", changed))
        changed = copy.deepcopy(BINDING)
        changed["capability_decision_reference"] = "synthetic:cp-decision/02"
        cases.append(("CP decision mismatch", changed))
        changed = copy.deepcopy(BINDING)
        changed["amount_minor"] += 1
        cases.append(("amount mismatch", changed))
        changed = copy.deepcopy(BINDING)
        changed["currency"] = "UGX"
        cases.append(("currency mismatch", changed))
        changed = copy.deepcopy(BINDING)
        changed["currency_scale"] += 1
        cases.append(("currency scale mismatch", changed))
        changed = copy.deepcopy(BINDING)
        changed["step_up_rule"]["currency"] = "UGX"
        cases.append(("step-up currency mismatch", changed))
        changed = copy.deepcopy(BINDING)
        changed["purchase"]["version"] += 1
        cases.append(("stale purchase version", changed))
        changed = copy.deepcopy(BINDING)
        changed["valuation_digest"] = "sha256:" + "0" * 64
        cases.append(("valuation digest mismatch", changed))
        changed = copy.deepcopy(BINDING)
        changed["transaction_digest"] = "sha256:" + "0" * 64
        cases.append(("transaction digest mismatch", changed))
        changed = copy.deepcopy(BINDING)
        changed["step_up_rule"]["threshold_minor"] = changed["amount_minor"] + 1
        cases.append(("threshold not met", changed))
        for label, changed in cases:
            with self.subTest(label=label):
                self.assertFalse(coherent(changed, VALUATION, TRANSACTION, checked_at=CHECKED_AT))

    def test_rejects_substituted_facts_with_unchanged_digests(self):
        for patch in (
            {"attempt_id": "019a0915-a8c0-7000-8000-000000000005"},
            {"idempotency_key": "019a0915-a8c0-7000-8000-000000000006"},
            {"challenge": dict(BINDING["challenge"], nonce_digest="sha256:" + "5" * 64)},
            {"proof": dict(BINDING["proof"], id="proof_synthetic_02")},
            {"proof": dict(BINDING["proof"], expires_at="2026-12-03T12:00:29Z")},
            {"approver_principal_id": "019a0915-a8c0-7000-8000-000000000009"},
            {"purchase": dict(BINDING["purchase"], kind="CART")},
        ):
            with self.subTest(field=next(iter(patch))):
                changed = dict(BINDING, **patch)
                self.assertTrue(VALIDATOR.is_valid(changed))
                self.assertFalse(coherent(changed, VALUATION, TRANSACTION, checked_at=CHECKED_AT))
        changed_valuation = copy.deepcopy(VALUATION)
        changed_valuation["components"][0]["source_reference"] = "replacement_merchandise"
        self.assertFalse(coherent(BINDING, changed_valuation, TRANSACTION, checked_at=CHECKED_AT))
        changed_purchase = copy.deepcopy(TRANSACTION)
        changed_purchase["lines"][0]["unit_price_minor"] += 1
        self.assertFalse(coherent(BINDING, VALUATION, changed_purchase, checked_at=CHECKED_AT))

    def test_challenge_and_proof_lifetimes_are_bounded(self):
        challenge, proof = BINDING["challenge"], BINDING["proof"]
        self.assertTrue(valid_proof_window(challenge, proof, CHECKED_AT))
        self.assertFalse(valid_proof_window(
            dict(challenge, expires_at="2026-12-03T12:00:31Z"), proof, CHECKED_AT
        ))
        self.assertFalse(valid_proof_window(
            challenge, dict(proof, expires_at="2026-12-03T12:00:31Z"), CHECKED_AT
        ))
        self.assertFalse(valid_proof_window(
            challenge, dict(proof, authenticated_at=challenge["expires_at"]), CHECKED_AT
        ))
        self.assertFalse(valid_proof_window(
            dict(challenge, expires_at=challenge["issued_at"]), proof, CHECKED_AT
        ))
        self.assertFalse(coherent(
            BINDING, VALUATION, TRANSACTION, checked_at=instant(proof["expires_at"])
        ))
        self.assertFalse(coherent(
            BINDING, VALUATION, TRANSACTION, checked_at=instant("2026-12-03T11:59:59Z")
        ))

    def test_idempotency_and_replay_protocol_vectors(self):
        for vector in VECTORS["replay_vectors"]:
            with self.subTest(vector=vector["name"]):
                self.assertEqual(
                    vector["expected"],
                    replay_disposition(vector["existing"], vector["incoming"]),
                )

    def test_canonicalizer_rejects_float(self):
        with self.assertRaises(ValueError):
            canonical_bytes({"amount": 1.5})

    def test_canonicalizer_uses_language_independent_escape_vectors(self):
        for vector in VECTORS["canonical_json_vectors"]:
            with self.subTest(vector=vector["name"]):
                actual = canonical_bytes(vector["input"])
                self.assertEqual(vector["canonical_utf8"].encode("utf-8"), actual)
                self.assertEqual(
                    vector["expected_digest"],
                    domain_digest(
                        "baobab.trade.purchase-approval.canonical-json.v1",
                        vector["input"],
                    ),
                )

    def test_wire_parser_is_the_binding_input_canonicalization_path(self):
        raw_json = json.dumps(BINDING, ensure_ascii=False)
        self.assertEqual(canonical_bytes(BINDING), canonical_binding_bytes(raw_json))
        with self.assertRaisesRegex(ValueError, "must be an object"):
            canonical_binding_bytes('["not","a","binding"]')

    def test_wire_parser_rejects_root_and_nested_duplicate_keys_before_digest(self):
        duplicate_documents = (
            '{"operation":"first","operation":"second"}',
            '{"challenge":{"id":"first","id":"second"}}',
            '{"operation":"first","\\u006fperation":"second"}',
        )
        for raw_json in duplicate_documents:
            with self.subTest(raw_json=raw_json):
                with self.assertRaisesRegex(ValueError, "duplicate JSON object key"):
                    canonical_binding_bytes(raw_json)

    def test_wire_parser_rejects_unpaired_surrogate(self):
        with self.assertRaisesRegex(ValueError, "unpaired surrogate"):
            canonical_binding_bytes('{"value":"\\ud800"}')

    def test_canonicalizer_requires_pre_normalized_text(self):
        for vector in VECTORS["canonical_text_vectors"]:
            with self.subTest(vector=vector["name"]):
                if "error" in vector:
                    with self.assertRaisesRegex(ValueError, vector["error"]):
                        canonical_bytes(vector["input"])
                else:
                    self.assertEqual(
                        bytes.fromhex(vector["expected_utf8_hex"]),
                        canonical_bytes(vector["input"]),
                    )


if __name__ == "__main__":
    unittest.main()
