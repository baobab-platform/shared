# ADR-SHARED-046 — continuation error contract review

This is a Shared-owned, proposal-only increment for [Shared issue #496](https://github.com/baobab-platform/shared/issues/496). It defines reusable problem schemas and OpenAPI response components for the three continuation failures specified by accepted ADR-SHARED-046. It is not a canonical consumer pin.

## Evaluation order and outcomes

The provider MUST validate the caller's current authority for the requested context before returning any cursor-specific outcome. Authentication failure, authorization denial, malformed or missing context, and Control Plane unavailability retain their own existing responses. A cursor MUST NOT bypass current authority checks, including on a cache hit.

After current authority succeeds:

1. A malformed, tampered, cross-context, cross-query, wrong-version, or otherwise incorrectly bound cursor returns **400 INVALID_CURSOR**. These cases MUST be indistinguishable. The response MUST NOT identify the failed binding.
2. A correctly authenticated and bound cursor whose server-controlled validity window has ended returns **410 CURSOR_EXPIRED**.
3. A valid, unexpired cursor whose original snapshot is unavailable or no longer eligible under current publication, temporal, inheritance, or scope policy returns **409 CURSOR_SNAPSHOT_UNAVAILABLE**. This includes withdrawal after an earlier page. The provider MUST NOT silently switch snapshots, restart at page one, or return stale entries, facets, or sitemap evidence.

Expiry is evaluated before snapshot availability. An expired cursor therefore receives 410 without a snapshot-availability lookup or disclosure. This makes the outcome deterministic when both conditions could apply.

| HTTP status | Code | Problem type | Client action |
| --- | --- | --- | --- |
| 400 | INVALID_CURSOR | https://docs.baobab-platform.com/problems/invalid-cursor | Discard the cursor; correct the request before starting a new listing |
| 409 | CURSOR_SNAPSHOT_UNAVAILABLE | https://docs.baobab-platform.com/problems/cursor-snapshot-unavailable | Discard the cursor and start a fresh listing under current policy |
| 410 | CURSOR_EXPIRED | https://docs.baobab-platform.com/problems/cursor-expired | Discard the cursor and start a fresh listing |

## Response invariants

- Every response is application/problem+json, carries Cache-Control: no-store, and has the matching HTTP status, stable problem type, title, machine code, correlation ID and retryable: false.
- retryable: false applies to the failed continuation. Starting a new listing is a separate request, not a retry of that continuation.
- The response MUST NOT include detail, instance, field-level errors, entries, facets, a replacement cursor, snapshot/context/tenant identifiers, query fingerprints, or diagnostics that reveal which binding failed.
- No outcome may broaden visibility or return a first page implicitly.
- The existing RFC 9457 problem-details schema remains the common base. This proposal only narrows it for cursor failures.

## Scope boundary

These components do not define a route, authentication profile, cursor encoding, article data, provider binding, capability catalogue registration, or runtime activation. The CMS, CP, IAM and ZuriBeans owner decisions recorded as pending in #496 remain prerequisites for the dependent listing implementation. This increment does not satisfy or waive those decisions.

## Verification

Run:

    python -m unittest discover -s proposals/content-entry-list/v1 -p 'test_*.py'

The same suite is run by Shared's canonical CI. It validates the Draft 2020-12 schema, resolves the existing problem-details reference and the OpenAPI-local schema references offline, checks every positive/negative status-code-type combination, validates the published examples, and verifies the no-route/no-store proposal boundary.
