# ADR-SHARED-046 — Context-Bound Content Entry Listing and Editorial Taxonomy Read Contract

**Status:** Proposed — no canonical capability or runtime contract is created by this ADR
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

## 2. Decision requested

Accept a separate, read-only Shared capability candidate named `content.entry.list`, complementary to but distinct from `content.entry.resolve`.

The candidate contract SHALL define a bounded collection-read operation over a caller-selected canonical `content_key`. The request SHALL use the same trusted PlatformContext model as content/v1 resolution. It SHALL support deterministic pagination and only explicitly declared, content-key-specific filters. It SHALL NOT expose arbitrary Payload query expressions, database fields, collection names or SQL-like operators.

This proposal does not add `content.entry.list` to `contracts/capability/v1/catalogue.yaml`, does not add it to the canonical capability definitions, and does not make it available for runtime resolution. Those changes require acceptance of this ADR and a subsequent contract implementation PR.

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

Published content is the default and only public result. Draft or unpublished entries may be included only when preview is explicitly requested, the caller has the separate `content:entry:preview` scope, and the response is `Cache-Control: no-store`. Listing does not grant preview authority.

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

The proposed continuation profile fixes the effective time, canonical filters, sort order, page size, publication mode and winning canonical representations for the traversal. Canonical filter encoding MUST define equivalent inputs and reject unknown or ambiguous parameters. Every continuation revalidates the caller's current authority. If the snapshot cannot be served within the current visibility rules, the provider MUST refuse the continuation and require a fresh listing. It MUST refuse tampered, expired or mismatched cursors without silently starting a new traversal.

Reusable public responses MUST vary by every effective context and query dimension, including tenant, LegalEntity, Digital Estate, Market, locale, effective time, content key, normalized filters, order, page size, cursor and contract version. If the cache cannot represent these dimensions safely, use `no-store`. Preview responses are always `no-store` and separately authorised, including when following a cursor.

## 5. Editorial taxonomy and content-specific schemas

The generic list response MUST NOT assume that free-text `topics`, content-type labels, slugs or Payload local IDs are canonical taxonomy identities.

The Shared contract implementation PR MUST publish a versioned content-specific schema for the article shape needed by ZuriBeans, including canonical content identity, slug as a URL representation, title, excerpt, structured body, publication time/state, market and locale scope, authors, managed media references, SEO metadata and a stable category/taxonomy reference.

The category projection MUST have a stable key and canonical identity, with a localized display label and slug. CMS remains authoritative for editorial taxonomy and publication. A Digital Estate may filter and present this data but may not author or independently govern it.

The response may expose category facets for a declared content key so that a consumer can implement visible-category navigation without treating an arbitrary page of records as the complete taxonomy. Facet counts and category visibility MUST be computed over the same context, publication and inheritance rules as the corresponding list.

Sitemap eligibility remains a consumer-visible content policy, not a claim of commercial authority. The content-specific schema must expose enough scope and canonical URL metadata for an estate to omit market-restricted entries from an unsegmented sitemap.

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

Negative tests are mandatory for cross-tenant context, mismatched market/locale claims, missing or invalid context, unauthorised preview, preview cache leakage, cross-context cursor replay, tampered/expired cursor, unsupported filters, ambiguous inheritance, duplicate canonical identities, unpublished or out-of-market disclosure and pagination boundary errors. Provider and estate qualification must demonstrate the same visibility rules for results, category facets and sitemap eligibility.

## 7. Alternatives considered

### Repeated `content.entry.resolve` calls

Rejected. The caller has no canonical enumeration mechanism and must not guess or maintain the provider's content-key inventory. It cannot implement complete pagination, category facets or sitemap enumeration.

### Direct Payload REST or database access from ZuriBeans

Rejected. It bypasses Shared contract authority, CP context validation and CMS provider isolation, and couples the estate to Payload internals.

### Keep a permanent file-backed Insights projection

Rejected as a final architecture. ZuriBeans ADR-0014 explicitly classifies the file provider as temporary and read-only. It is acceptable only until the CMS delivery contract and runtime binding exist.

### Extend `content.entry.resolve` to return collections

Rejected as the default proposal. Resolving one canonical entry and listing a collection have different cardinality, pagination, cursor, query and authorization semantics. A separate capability is easier to reason about and independently grant.

## 8. Authority and implementation sequence

If accepted:

1. Shared publishes the canonical request/response schemas, OpenAPI, capability definition and catalogue entry in a separate implementation PR.
2. CMS implements the route and Payload-backed Insights/taxonomy source using the accepted content inheritance policy, with positive and negative integration tests.
3. CP registers the CMS provider binding and engine-instance resolution through its accepted runtime model.
4. IAM provisions the least-privilege workload scope and current issuer credentials.
5. ZuriBeans pins the accepted Shared contract and CMS revision, implements the read-only adapter, reconciles canonical content identities, proves publication/market/locale parity and preserves public URL/redirect behaviour.
6. The file projection is removed only after independent parity and migration evidence is retained.

These are separate repository increments. This ADR does not authorise a provider binding, workload grant, preview access, CMS activation or production content delivery.

## 9. Acceptance boundary

Until this ADR is accepted and the follow-on canonical contract is merged:
- `content.entry.list` is not a canonical capability;
- no provider may declare it as implemented or supported;
- no CP binding or IAM grant may be created for it;
- no Digital Estate may consume the proposed operation;
- the existing file-backed ZuriBeans projection remains the explicitly temporary, read-only adapter under ZuriBeans ADR-0014.

This proposal is a design decision request, not implementation or qualification evidence.
