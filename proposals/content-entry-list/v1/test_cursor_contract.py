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
    [(problem["$id"], Resource.from_contents(problem)),
     (CURSOR_PATH.as_uri(), Resource.from_contents(cursor))]
)
cases = (
    ("InvalidCursor", 400, "INVALID_CURSOR", "invalid-cursor", "Invalid cursor"),
    ("CursorSnapshotUnavailable", 409, "CURSOR_SNAPSHOT_UNAVAILABLE",
     "cursor-snapshot-unavailable", "Cursor snapshot unavailable"),
    ("CursorExpired", 410, "CURSOR_EXPIRED", "cursor-expired", "Cursor expired"),
)


def response_validator(component):
    schema = api["components"]["responses"][component]["content"]["application/problem+json"]["schema"]
    return Draft202012Validator(
        {"$id": OPENAPI_PATH.as_uri(), **schema},
        registry=registry,
        format_checker=FormatChecker(),
    )


def payload(case):
    _, status, code, slug, title = case
    return {
        "status": status,
        "code": code,
        "type": "https://docs.baobab-platform.com/problems/" + slug,
        "title": title,
        "retryable": False,
        "correlation_id": "0b6f2c1e-6d0a-4f43-9c1a-2f1d6b1e9a40",
    }


class CursorContractTests(unittest.TestCase):
    def test_components_have_distinct_status_code_and_type(self):
        Draft202012Validator.check_schema(cursor)
        for expected in cases:
            validator = response_validator(expected[0])
            for actual in cases:
                with self.subTest(expected=expected[0], actual=actual[0]):
                    self.assertEqual(expected == actual, validator.is_valid(payload(actual)))
            for field in ("status", "code", "type", "title"):
                with self.subTest(component=expected[0], field=field):
                    wrong = payload(expected)
                    wrong[field] = payload(cases[(cases.index(expected) + 1) % len(cases)])[field]
                    self.assertFalse(validator.is_valid(wrong))

    def test_rejects_retry_and_response_data_that_could_disclose_binding(self):
        for case in cases:
            validator = response_validator(case[0])
            for field, value in (
                ("retryable", True), ("detail", "cross-context"),
                ("instance", "/private/snapshot"), ("errors", []),
                ("items", []), ("facets", []), ("cursor", "opaque"),
                ("snapshot_id", "internal"), ("context_id", "internal"),
            ):
                with self.subTest(component=case[0], field=field):
                    self.assertFalse(validator.is_valid(payload(case) | {field: value}))

    def test_components_require_no_store_and_do_not_expose_a_route(self):
        self.assertEqual({}, api["paths"])
        header = api["components"]["headers"]["CursorCacheControl"]
        self.assertEqual({"required": True, "schema": {"const": "no-store"}}, header)
        for case in cases:
            with self.subTest(component=case[0]):
                headers = api["components"]["responses"][case[0]]["headers"]
                self.assertEqual(
                    {"Cache-Control": {"$ref": "#/components/headers/CursorCacheControl"}},
                    headers,
                )
