import json
import unittest
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource


DIRECTORY = Path(__file__).resolve().parent
ROOT = DIRECTORY.parents[2]
PROBLEM_PATH = ROOT / "contracts/errors/v1/problem-details.schema.json"
CURSOR_PATH = DIRECTORY / "cursor-problem.schema.json"
OPENAPI_PATH = DIRECTORY / "cursor-responses.openapi.yaml"

problem = json.loads(PROBLEM_PATH.read_text(encoding="utf-8"))
cursor = json.loads(CURSOR_PATH.read_text(encoding="utf-8"))
api = yaml.safe_load(OPENAPI_PATH.read_text(encoding="utf-8"))

registry = Registry().with_resources(
    [
        (problem["$id"], Resource.from_contents(problem)),
        (CURSOR_PATH.as_uri(), Resource.from_contents(cursor)),
    ]
)
CASES = (
    {
        "component": "InvalidCursor",
        "example": "invalidCursor",
        "status": 400,
        "code": "INVALID_CURSOR",
        "slug": "invalid-cursor",
        "title": "Invalid cursor",
        "definition": "invalid",
    },
    {
        "component": "CursorSnapshotUnavailable",
        "example": "snapshotUnavailable",
        "status": 409,
        "code": "CURSOR_SNAPSHOT_UNAVAILABLE",
        "slug": "cursor-snapshot-unavailable",
        "title": "Cursor snapshot unavailable",
        "definition": "snapshotUnavailable",
    },
    {
        "component": "CursorExpired",
        "example": "cursorExpired",
        "status": 410,
        "code": "CURSOR_EXPIRED",
        "slug": "cursor-expired",
        "title": "Cursor expired",
        "definition": "expired",
    },
)
CORRELATION_ID = "0b6f2c1e-6d0a-4f43-9c1a-2f1d6b1e9a40"


def payload(case):
    return {
        "status": case["status"],
        "code": case["code"],
        "type": "https://docs.baobab-platform.com/problems/" + case["slug"],
        "title": case["title"],
        "retryable": False,
        "correlation_id": CORRELATION_ID,
    }


def response_validator(case):
    response = api["components"]["responses"][case["component"]]
    schema = response["content"]["application/problem+json"]["schema"]
    root_schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": OPENAPI_PATH.as_uri(),
        **schema,
    }
    return Draft202012Validator(
        root_schema,
        registry=registry,
        format_checker=FormatChecker(),
    )


class CursorContractTests(unittest.TestCase):
    def test_closed_problem_schema_and_external_base_reference(self):
        Draft202012Validator.check_schema(cursor)
        self.assertEqual(
            "https://contracts.baobab-platform.com/errors/v1/problem-details.schema.json",
            cursor["allOf"][0]["$ref"],
        )
        self.assertIs(problem["additionalProperties"], False)
        validator = Draft202012Validator(
            cursor, registry=registry, format_checker=FormatChecker()
        )
        for case in CASES:
            with self.subTest(case=case["component"]):
                self.assertTrue(validator.is_valid(payload(case)))

    def test_every_status_code_type_title_pair_is_exclusive(self):
        for expected in CASES:
            validator = response_validator(expected)
            for actual in CASES:
                with self.subTest(expected=expected["component"], actual=actual["component"]):
                    self.assertEqual(
                        expected is actual,
                        validator.is_valid(payload(actual)),
                    )

    def test_required_problem_fields_and_formats_are_enforced(self):
        validator = Draft202012Validator(
            cursor, registry=registry, format_checker=FormatChecker()
        )
        for case in CASES:
            valid = payload(case)
            for field in valid:
                with self.subTest(case=case["component"], missing=field):
                    missing = dict(valid)
                    del missing[field]
                    self.assertFalse(validator.is_valid(missing))
            for bad_id in ("not-a-uuid", "00000000-0000-0000-0000-000000000000"):
                with self.subTest(case=case["component"], correlation_id=bad_id):
                    self.assertFalse(
                        validator.is_valid(valid | {"correlation_id": bad_id})
                    )

    def test_rejects_retry_and_binding_or_content_disclosure(self):
        forbidden = {
            "retryable": True,
            "detail": "cursor belongs to another tenant",
            "instance": "/private/snapshots/123",
            "errors": [],
            "items": [],
            "facets": [],
            "cursor": "replacement",
            "snapshot_id": "internal-snapshot",
            "context_id": "private-context",
            "tenant_id": "private-tenant",
            "content_key": "private-content-key",
            "query_fingerprint": "private-query-fingerprint",
            "debug": "signature mismatch",
            "reason": "wrong tenant",
            "unexpected": True,
        }
        for case in CASES:
            validator = response_validator(case)
            for field, value in forbidden.items():
                with self.subTest(component=case["component"], field=field):
                    self.assertFalse(validator.is_valid(payload(case) | {field: value}))

    def test_openapi_examples_resolve_and_validate_against_each_response(self):
        for case in CASES:
            with self.subTest(component=case["component"]):
                response = api["components"]["responses"][case["component"]]
                media = response["content"]["application/problem+json"]
                example = media["examples"][case["example"]]["value"]
                self.assertEqual(payload(case), example)
                self.assertTrue(response_validator(case).is_valid(example))

    def test_openapi_components_are_closed_no_store_and_not_activated(self):
        self.assertEqual("3.1.0", api["openapi"])
        self.assertEqual({}, api["paths"])
        self.assertNotIn("servers", api)
        self.assertNotIn("security", api)
        self.assertEqual(
            {"InvalidCursor", "CursorSnapshotUnavailable", "CursorExpired"},
            set(api["components"]["responses"]),
        )

        header = api["components"]["headers"]["CursorCacheControl"]
        self.assertIs(header["required"], True)
        self.assertEqual(
            {"type": "string", "const": "no-store"},
            header["schema"],
        )
        for case in CASES:
            with self.subTest(component=case["component"]):
                response = api["components"]["responses"][case["component"]]
                self.assertEqual(case["status"], response["x-baobab-http-status"])
                self.assertTrue(response["description"].startswith(
                    "HTTP " + str(case["status"])
                ))
                self.assertEqual(
                    {"Cache-Control": {"$ref": "#/components/headers/CursorCacheControl"}},
                    response["headers"],
                )
                media = response["content"]["application/problem+json"]
                self.assertEqual(
                    [
                        {"$ref": "./cursor-problem.schema.json"},
                        {"$ref": "./cursor-problem.schema.json#/$defs/" + case["definition"]},
                    ],
                    media["schema"]["allOf"],
                )


if __name__ == "__main__":
    unittest.main()
