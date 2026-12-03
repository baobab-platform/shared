# ADR-SHARED-046 — Context-Bound Content Entry Listing and Editorial Taxonomy Read Contract

**Status:** Accepted — normative Shared contract architecture; canonical capability registration and runtime activation remain separately gated
**Date:** 2026-11-30
**Decision Class:** Shared Contract Architecture / Content Delivery
**Contract Authority:** `baobab-platform/shared`
**Runtime Authority:** `baobab-platform/baobab-cp`
**Identity Authority:** `baobab-platform/baobab-iam`
**Provider Authority:** `baobab-platform/baobab-cms`
**Related accepted decisions:**
- ADR-SHARED-007 — Canonical Capability Contracts, Composition Registry and Cross-Engine Provider Model
- ADR-SHARED-017 — Canonical Capability Catalogue, Provider Declaration, Engine Registry and Runtime Capability Convergence
- CMS ADR-0011 — Payload as the Baobab Content Engine
- CMS ADR-0013 — Canonical Content Identity and External Mapping
- CMS ADR-0014 — Digital Estate, Market, Locale and Content Inheritance
- ZuriBeans ADR-0014 — Insights Content Projection and CMS Authority

## 1. Context and observed gap

The accepted Shared content/v1 contract currently defines one operation: `content.entry.resolve`, which resolves a single entry by canonical content key and trusted context. It does not define collection listing, pagination, category/taxonomy projection or sitemap enumeration.

The CMS already has a Payload-backed `Insights` collection. However, the current `payload-source.ts` resolver registry exposes only `home`, `navigation`, `footer`, `site-settings` and `group-profile`; it does not expose an Insights collection operation.

The accepted ZuriBeans ADR-0014 defines a read-only provider boundary that requires:
- listing published articles for a market and optional category;
- resolving a published article by slug and market;
- listing categories visible in that market;
- listing globally safe sitemap slugs.

Those requirements cannot be fulfilled by repeatedly guessing individual content keys and calling `content.entry.resolve`. Nor may the estate query Payload directly or become a second editorial authority.

This is a contract gap, not a reason to move editorial ownership into a Digital Estate.

## 2. Accepted decision

Accept a separate, read-only Shared capability named `content.entry.list`, complementary to but distinct from `content.entry.resolve`.

The candidate contract SHALL define a bounded collection-read operation over a caller-selected canonical `content_key`. The request SHALL use the same trusted PlatformContext model as content/v1 resolution. It SHALL support deterministic pagination and only explicitly declared, content-key-specific filters. It SHALL NOT expose arbitrary Payload query expressions, database fields, collection names or SQL-like operators.

This ADR accepts the architecture and normative boundary for `content.entry.list`. It does not itself add the operation to `contracts/capability/v1/catalogue.yaml`, publish canonical request/response schemas, or make it available for runtime resolution. Those changes require a separate Shared contract implementation PR after the relevant cross-repository owners have confirmed their integration-specific obligations.

## 3. Proposed operation semantics

The candidate operation is a workload-authenticated `POST /v1/content/list` with a required `context_id` query parameter and a versioned JSON request body.

The request is expected to carry:
- the tenant identifier as a claim, which MUST equal the tenant resolved from the caller's current CP PlatformContext;
- a canonical `content_key`;
- optional legal-entity, digital-estate, market and locale claims, each checked against the trusted context;
- an optional effective timestamp;
- an optional preview request;
- a bounded page size and opaque continuation cursor;
- only filters declared by the selected content-key schema.

The provider MUST validate the PlatformContext for the actual caller. Missing or malformed context is a client error; a context that cannot be validated, or a tenant/context mismatch, is refused without disclosing the tenant behind the context. CP unavailability fails closed.

Published content is the default and only public result. Draft or unpublished entries may be included only when preview is explicitly requested, the caller has an IAM-approved preview scope for the listing operation, and the response is `Cache-Control: no-store`. The existing resolve contract names `content:entry:preview`. Reusing that scope for listing requires an explicit IAM decision; an existing resolve grant does not establish listing or preview authority.

## 4. Determinism, inheritance and pagination

The provider MUST apply the content type's accepted CMS ADR-0014 inheritance policy before pagination. It MUST NOT expose duplicate representations of one canonical content identity where a more specific eligible representation wins. Ambiguous matches are errors, not arbitrary first-row selection.

The contract MUST define a deterministic order for each listable content key. For editorial articles, the proposed default is publication time descending with canonical content identity as a stable tie-breaker. A provider MUST reject unsupported sort/filter fields rather than silently ignore them.

The continuation cursor MUST be opaque to the caller and bound to at least:
- tenant and validated context identity;
- content key;
- effective time;
- filters and sort order;
- contract major version;
- the provider's pagination snapshot or equivalent stable continuation state.

A cursor from a different context or query MUST be rejected. Repeated pages MUST NOT duplicate or omit records within the documented snapshot semantics. The contract must specify cursor expiry and the response for an expired cursor.

The proposed continuation profile fixes the effective time, canonical filters, sort order, page size, publication mode and winning canonical representations for the traversal. The contract implementation MUST define a versioned canonicalization algorithm for the complete query tuple. It MUST materialize defaults before fingerprinting and produce the same fingerprint for semantically equivalent requests. An omitted field and its explicitly supplied default are equivalent only when the declared field semantics make them equivalent. Explicit null MUST be rejected unless allowed by the field schema, and MUST remain distinct from omission or a default whenever its semantics differ. Duplicate, unknown and ambiguous parameters MUST be rejected. The cursor MUST bind to the resulting fingerprint and the contract major version. A continuation that changes any bound dimension, including page size, MUST be rejected.

Each traversal MUST use one stable snapshot. The provider MUST identify the snapshot by an immutable revision, database snapshot or equivalent stable continuation state and bind that identity into the cursor. All pages MUST be evaluated against the same publication, temporal eligibility, inheritance-policy version and winning canonical representations. The provider MUST NOT silently advance to a newer snapshot between pages. If the original snapshot is no longer available, it MUST return `409 CURSOR_SNAPSHOT_UNAVAILABLE` and require a new listing; it MUST NOT continue against a different snapshot or silently restart.

Cursors MUST be integrity-protected and unforgeable. They MUST NOT expose credentials, internal database identifiers or other sensitive claims in readable form. The provider MUST enforce a server-controlled maximum cursor lifetime configured for the content-key contract; clients MUST NOT extend it. The response containing a continuation cursor MUST expose its absolute `expires_at`, and the exact maximum lifetime MUST be specified and approved in the implementation contract before that contract is accepted. An expired cursor MUST return `410 CURSOR_EXPIRED`. A malformed, tampered, cross-context, cross-query or wrong-version cursor MUST return `400 INVALID_CURSOR` without disclosing which binding failed. Current authority MUST be revalidated on every continuation; revoked or insufficient authority MUST return the normal authorization denial and MUST NOT be overridden by a still-valid cursor. No error may cause the provider to return a first page or broaden visibility implicitly.

Snapshot stability does not preserve permission to serve withdrawn content. If current publication or scope policy makes a snapshot ineligible for the caller, the provider MUST refuse the continuation as `409 CURSOR_SNAPSHOT_UNAVAILABLE` after current authorization succeeds. It MUST NOT return withdrawn entries, stale facet counts or stale sitemap evidence, or silently drop entries from the snapshot and continue. The caller may begin a new listing under current policy.

For editorial article listing, the proposed stable order is publication time descending, then canonical content identity ascending as a unique tie-breaker. The implementation schema MUST define a finite page-size range and default. The requested page size is fixed for the traversal and cannot be changed on continuation. Unsupported orderings and page sizes MUST be rejected rather than silently clamped or ignored.

Reusable public responses MUST vary by every effective context and query dimension, including tenant, LegalEntity, Digital Estate, Market, locale, effective time, content key, normalized filters, order, page size, cursor, publication mode, snapshot and contract/policy version. A shared cache MUST NOT reuse a response across distinct effective contexts. Context-sensitive public responses may be cached only when the cache key demonstrably partitions on the complete canonical context/query fingerprint and the serving path enforces current authorization and publication policy on every hit, including the first page. Otherwise they MUST use `Cache-Control: no-store`. Preview responses are always `no-store` and separately authorised, including when following a cursor.

## 5. Editorial taxonomy and content-specific schemas

The generic list response MUST NOT assume that free-text `topics`, content-type labels, slugs or Payload local IDs are canonical taxonomy identities.

The Shared contract implementation PR MUST publish a versioned content-specific schema for the article shape needed by ZuriBeans, including canonical content identity, slug as a URL representation, title, excerpt, structured body, publication time/state, market and locale scope, authors, managed media references, SEO metadata and a stable category/taxonomy reference.

The category projection MUST have a stable key and canonical identity, with a localized display label and slug. CMS remains authoritative for editorial taxonomy and publication. A Digital Estate may filter and present this data but may not author or independently govern it.

The response may expose category facets for a declared content key so that a consumer can implement visible-category navigation without treating an arbitrary page of records as the complete taxonomy. Facet identity MUST be the CMS-governed canonical taxonomy identity, never a display label, slug or Payload local ID. Facet counts and category visibility MUST be computed over the same snapshot, context, publication, temporal eligibility and inheritance rules as the corresponding list. A facet response MUST carry the same query/snapshot identity as the list it describes; facets MUST NOT be inferred from only the current page.

Sitemap eligibility remains a consumer-visible content policy, not a claim of commercial authority. The content-specific schema must expose enough scope and canonical URL metadata for an estate to omit market-restricted entries from an unsegmented sitemap. For ZuriBeans, the unsegmented sitemap MUST contain only canonical entries visible in every enabled market, consistent with ZuriBeans ADR-0014; it MUST NOT use the union of market-specific entries. Sitemap enumeration MUST use the same published-only, temporal, inheritance and canonical-identity rules as listing, over a stable snapshot. A market-specific sitemap MUST be explicitly bound to that market context.

## 6. Security and privacy invariants

The accepted contract MUST preserve:
- tenant isolation by server-derived CP context, never by request-body authority;
- legal-entity, digital-estate, market and locale consistency with the validated context;
- published-only public reads;
- explicit preview scope and no-store responses;
- least-privilege workload scopes;
- bounded request sizes and page sizes;
- opaque, context-bound cursors;
- no arbitrary field projection or filter expression;
- no Payload local IDs as cross-engine identity;
- no direct CMS database access from an estate;
- no public exposure of draft, unpublished or out-of-market content.

Negative tests are mandatory for cross-tenant context, mismatched market/locale claims, missing or invalid context, unauthorised preview, preview cache leakage, cross-context cursor replay, tampered/expired cursor, wrong query fingerprint, changed page size, unsupported filters/orderings, duplicate query parameters, ambiguous inheritance, duplicate canonical identities, snapshot loss between pages, stale policy/publication state, unpublished or out-of-market disclosure, cache-key collision across contexts and pagination boundary errors. Positive tests MUST prove that equivalent canonical queries produce the same fingerprint, all pages retain one snapshot and order, page boundaries have no duplicate or omitted canonical identities, and facets/sitemap eligibility match the list's visibility predicate. Provider and estate qualification must demonstrate the same visibility rules for results, category facets and sitemap eligibility.

The implementation qualification MUST also exercise a withdrawn entry after
page one (a later continuation returns `409 CURSOR_SNAPSHOT_UNAVAILABLE`
with no stale entries or facets), a first-page cache hit after authorization
revocation (the normal authorization denial), and a resolve-only preview
grant (listing preview is refused). Compare omitted fields with explicitly
supplied defaults and schema-allowed nulls according to their declared
semantics.

## 7. Alternatives considered

### Repeated `content.entry.resolve` calls

Rejected. The caller has no canonical enumeration mechanism and must not guess or maintain the provider's content-key inventory. It cannot implement complete pagination, category facets or sitemap enumeration.

### Direct Payload REST or database access from ZuriBeans

Rejected. It bypasses Shared contract authority, CP context validation and CMS provider isolation, and couples the estate to Payload internals.

### Keep a permanent file-backed Insights projection

Rejected as a final architecture. ZuriBeans ADR-0014 explicitly classifies the file provider as temporary and read-only. It is acceptable only until the CMS delivery contract and runtime binding exist.

### Extend `content.entry.resolve` to return collections

Rejected as the default proposal. Resolving one canonical entry and listing a collection have different cardinality, pagination, cursor, query and authorization semantics. A separate capability is easier to reason about and independently grant.

## 8. Authority and accountable owners

The authority split below identifies the accountable owner for each decision domain. **The Platform Owner, @sknabusiu, is an accountable owner** for platform-wide architectural direction, acceptance of this cross-repository decision within the Shared authority boundary, and ensuring that dependent owner decisions and delivery increments are sequenced and tracked. **Shared is an accountable owner** as well, not merely the repository in which this ADR is stored: Shared owns the canonical operation boundary, contract shape, versioning, cursor/error semantics and security invariants. The Shared architecture-owner approval is recorded in [PR #478's approval review](https://github.com/baobab-platform/shared/pull/478#pullrequestreview-6173185439), against the reviewed ADR revision `bbefe6d07811a634c4918154a04ac3b87d8f8106`.

Acceptance of this ADR records the decision within Shared's contract authority. It does not purport to approve decisions owned by other repositories or bind their implementation choices. Each cross-repository owner remains accountable for confirming its own integration-specific semantics before the follow-on implementation that depends on them is approved.

| Accountable owner | Decision domain owned | Required evidence before dependent implementation |
| --- | --- | --- |
| **Platform Owner — @sknabusiu** | Platform-wide architectural direction, acceptance of this cross-repository decision within Shared's authority boundary, and accountability for sequencing and tracking dependent owner decisions and delivery increments | Platform Owner acceptance recorded in [Shared PR #478](https://github.com/baobab-platform/shared/pull/478) against this accepted ADR revision |
| **Shared — contract authority** | Operation boundary, canonical request/response shape, cursor and error semantics, pagination limits, compatibility/versioning and security invariants | Shared architecture-owner approval recorded in [PR #478](https://github.com/baobab-platform/shared/pull/478#pullrequestreview-6173185439) against the reviewed ADR revision |
| CMS | Insights article schema, canonical taxonomy identity, publication/temporal eligibility, supported scope dimensions and content-specific inheritance policy | CMS content-owner decision identifying the schema and applicable CMS ADR revision |
| Control Plane (CP) | Caller-bound PlatformContext validation, context dimensions, runtime/provider boundary and failure semantics | CP runtime-owner decision identifying the accepted context contract and binding boundary |
| IAM | Whether a listing-specific preview scope is required, its exact least-privilege meaning, issuance/authorization policy and revocation behaviour | IAM security-owner decision; no scope or grant is created by this ADR |
| ZuriBeans | Consumer query needs, category/facet semantics, market/locale behaviour, sitemap intersection rule, URL/redirect parity and migration exit criteria | ZuriBeans content/estate-owner decision against its accepted ADR-0014 |

The CMS, CP, IAM and ZuriBeans decisions MUST be recorded by their accountable owners in the relevant repository's review or decision record and identify the exact Shared ADR revision reviewed. Any disagreement MUST be resolved in the owning repository and reflected in this ADR or its implementation contract before dependent implementation proceeds. Silence, reviewer assignment or a downstream implementation assumption is not approval by that owner.

## 9. Authority and implementation sequence

After the Shared ADR is accepted and the relevant cross-repository owner decisions above are recorded for the semantics used by the implementation:

1. Shared publishes the canonical request/response schemas, OpenAPI, capability definition and catalogue entry in a separate implementation PR.
2. CMS implements the route and Payload-backed Insights/taxonomy source using the accepted content inheritance policy, with positive and negative integration tests.
3. CP registers the CMS provider binding and engine-instance resolution through its accepted runtime model.
4. IAM provisions only the least-privilege workload scope explicitly approved for listing. The existing resolve preview scope conveys no listing authority by itself.
5. ZuriBeans pins the accepted Shared contract and CMS revision, implements the read-only adapter, reconciles canonical content identities, proves publication/market/locale parity and preserves public URL/redirect behaviour.
6. The file projection is removed only after independent parity and migration evidence is retained.

These are separate repository increments. This ADR does not authorise a provider binding, workload grant, preview access, CMS activation or production content delivery.

## 10. Acceptance boundary

Until the follow-on canonical contract is implemented and merged:
- `content.entry.list` is not a canonical capability;
- no provider may declare it as implemented or supported;
- no CP binding or IAM grant may be created for it;
- no Digital Estate may consume the proposed operation;
- the existing file-backed ZuriBeans projection remains the explicitly temporary, read-only adapter under ZuriBeans ADR-0014.

This accepted ADR is a normative architecture decision, not canonical contract implementation, provider qualification, consumer parity or operational acceptance evidence.
