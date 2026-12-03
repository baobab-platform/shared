# ADR-SHARED-046 — continuation error contract review

This draft covers the three cursor failure responses owned by Shared. It is
review material for [Shared #496](https://github.com/baobab-platform/shared/issues/496).
The schemas and response components are not canonical consumer pins.

Validate the caller's current authority before returning a cursor-specific
problem. Authorization denial and CP unavailability use their own responses.
For an authorized call, treat malformed, tampered, cross-context, wrong-query
and wrong-version cursors identically. An authenticated and correctly bound
cursor may separately be expired or refer to an unavailable snapshot.
Withdrawing content or changing its eligibility may invalidate the snapshot.
Return a single non-cacheable problem without entries, facets, a replacement
cursor, or a reason identifying the failed binding.

| HTTP status | Code | Client action |
| --- | --- | --- |
| 400 | `INVALID_CURSOR` | Discard the cursor. Correct the request before starting a new listing. |
| 409 | `CURSOR_SNAPSHOT_UNAVAILABLE` | Discard the cursor and start a fresh listing under current policy. |
| 410 | `CURSOR_EXPIRED` | Discard the cursor and start a fresh listing. |

`retryable: false` applies to the failed continuation. A fresh listing is a
separate request. These components do not define a route, an authentication
profile, article data, a provider binding, or catalogue registration.

Run `python -m unittest discover -s proposals/content-entry-list/v1 -p 'test_*.py'`
with the Shared Foundation Python requirements installed.
