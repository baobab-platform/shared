# Baobab Trade order authority v2

[ADR-SHARED-039](../../../docs/adr/ADR-SHARED-039%20%E2%80%94%20Trade%20Order%20Authority%20and%20CP-Owned%20Seller%20Operating%20Bindings.md)
requires every consequential Trade operation to be classified and authorised at
its execution point, whatever API, workflow, administrator, background job or
database path starts it. `trade/v1` stays wire-compatible and unchanged.

## Files

- **`order-operations.yaml`** is the closed catalogue. Every class uses role
  `SELLER_OF_RECORD` and has its own activity. Catalogue `version: 1` makes the
  Trade-A classes activatable: `trade.order.commit`, `trade.order.create` and
  `trade.draft-order.finalize`. The Trade-B and Trade-C classes are reserved
  (`activatable: false`), so CP answers `OPERATION_NOT_ACTIVATED` for them and
  Trade refuses them by name.
- **`order-authority.schema.json`** holds two shapes:
  - `OrderAuthorityRequest`, sent by Trade to CP at
    `/internal/trade/v1/order-authority/resolve` with scope
    `trade-order-authority:resolve`;
  - `OrderAuthorityDecision`, CP's answer. `AUTHORIZED` lasts at most 30
    seconds, is bound to one binding version and one operation reference, and
    grants nothing.
- **`seller-operating-binding.schema.json`** defines the CP-owned, reusable,
  versioned Seller Operating Binding: its record, Trade's native-configuration
  attestation, the human lifecycle commands, the immutable transitions and the
  `trade.seller-operating-binding.changed` event payload. A binding is never
  scoped to a cart. It also holds binding discovery (Trade-A TA-01):
  `BindingResolveRequest`, sent to
  `/internal/trade/v1/seller-operating-bindings/resolve` with scope
  `trade-seller-binding:resolve`, and CP's recorded `BindingResolution`.
  `RESOLVED` names exactly one ACTIVE, in-effect binding version; every other
  outcome denies. Discovery is never authority.
- **`buyer-spend-budget.schema.json`** (ADR-SHARED-042 §14, Decision 5) is
  Trade's commercial spending-control ledger:
  - `BuyerSpendBudgetPolicy`: a versioned budget. Scopes are the mandatory
    calendar-month `MEMBERSHIP` budget, plus `AGREEMENT` (the agreement's
    term) and `ORGANISATION` (calendar-month, shared by members) wherever
    configured. Every applicable ceiling, and the per-transaction
    `SpendLimit`, must pass independently.
  - `BudgetPeriod`: start inclusive, end exclusive, local midnight on the 1st
    in the governing IANA zone (UTC by default).
  - `SpendLedgerEntry`: append-only `RESERVE`, `COMMIT` (conversion, never
    added consumption) and `RELEASE` (unused portion only), each idempotent
    and bound to one immutable purchase.
  - `BudgetCapacity`: available = limit − committed − reserved.

  ERP stays the accounting authority and Payments the funds-movement
  authority. `scripts/tests/test_buyer_spend_budget.py` holds the reference
  model of period and capacity rules.
- **`examples/`** holds synthetic fixtures for contract shape only.
  `binding-resolution-vectors.json` pins discovery precedence: zero, ambiguous,
  stale-digest and inactive matches, tenant and Organisation isolation,
  currency scope, superseded versions and effective dates.

## Ownership

CP is authoritative for:
- binding identity, scope, version and lifecycle;
- the tenant, Organisation, legal entity and market;
- the legal-actor decision.

Trade is authoritative for its native seller configuration, carried to CP only
as an opaque reference and a SHA-256 digest, and for cart and order
attribution.

## Binding lifecycle

| Step | Who acts | Result |
|---|---|---|
| Attest | Trade workload (`trade-seller-binding:attest`) | Nothing is authorised |
| Propose | Human maker | `PENDING_APPROVAL` |
| Approve | A different human checker | `APPROVED` |
| Activate | A third human operator, after CP revalidates | `ACTIVE` |
| Suspend, reinstate or revoke | Operator | `SUSPENDED`, `ACTIVE` again (a fresh activation) or `REVOKED` |

Only CP's durable commit of `ACTIVE` activates a binding. Neither the lifecycle
event nor Trade's projection is authority.

## Trade's obligations

Trade must:
- deny once `min(expires_at, its own receipt time + 30 s)` has passed;
- deny when its current native-configuration digest differs from the attested one;
- store the binding id and version and the CP `decision_id` with every committed order.

A Trade decision is never money-movement authority (`payments/v2`) and never
ERP posting authority (`erp/v2`). This contract activates no workload and
certifies no commerce. Production stays denied.

## Buyer execution context — ADR-SHARED-042 (CAA-01)

`buyer-execution-context.schema.json` is the `TradeBuyerExecutionContext`
Trade derives on the server for one buyer operation, and its
`BuyerOperationDecision`. It records the verified chain behind the decision:

- the CP human Principal and its ExternalIdentity;
- the selected, CP-attested canonical Organisation, and the Trade
  BuyerOrganisation that maps to it;
- the current BuyerMembership and its revision;
- Trade's own CP context and, for order commitment, the seller of record;
- the exact operation, resource version and transaction digest;
- the policy revision, approvals and decision.

Rules:
- **Server-built only.** No client, browser, Medusa customer JWT or job may
  submit it as a source of truth.
- **Human actors only.** Machine procurement needs its own versioned
  delegation profile (ADR-SHARED-042 section 8) before activation.
- **Bounded lifetime.** At most 60 seconds, and never later than the earliest
  evidence it rests on.
- **Not executable on its own.** `APPROVAL_REQUIRED` is not purchase
  permission. Buyer `ALLOW` executes nothing without the seller decision
  (`order-authority.schema.json`) and a native fence.
- **No probing.** Reasons about an Organisation the actor cannot act for are
  never more specific than `BUYER_NOT_AUTHORISED`.

Not yet defined, and still CAA-01 work: the machine-mandate delegation
profile. Run `python scripts/tests/test_buyer_execution_context.py`.

### Buyer-authority receipt (`buyer-authority-receipt.schema.json`)

ADR-SHARED-042 sections 9 and 12 (CAA-01, coupled to CAA-06). The buyer
counterpart of the ADR-SHARED-039 seller order-authority receipt, never a
replacement for it.

- **`BuyerAuthorityReceipt`:** the immutable fact Trade records when the
  buyer decision is `ALLOW` for `trade.order.commit`, `trade.order.create`
  or `trade.draft-order.finalize` (Decision 6: every binding B2B order
  commitment). It copies the context's actor, Organisation,
  membership revision, Market, resource version, digest, amount, currency,
  policy revision and seller of record, and names the operation reference
  the seller decision is bound to and the Decision 5 spend reservation at
  its exact hold revision (a rollover makes the receipt stale).
- **`BuyerAuthorityConsumption`:** its one consumption, written in the same
  native transaction that commits the order, consumes the seller receipt and
  converts the reservation. Unique per receipt.
- **`consumptionRefusal`:** why a fence refused, each mapped to a closed
  decision reason.

Rules:
- **Server-built only**, and only for `ALLOW`. No other outcome produces a
  receipt.
- **Bounded lifetime.** At most 60 seconds, never later than its context.
- **Consumed once**, only with a seller receipt for the same operation
  reference, only while every bound fact equals the native record and the
  membership revision is unchanged, and only with a current reservation.
- **Activates nothing.** No route, capability or grant is registered.

Run `python scripts/tests/test_buyer_authority_receipt.py`.

### Buyer commitment valuation (`buyer-commitment-valuation.schema.json`)

ADR-SHARED-042 section 14, Decision 7. The amount spend control reserves and
commits: the complete, finalised buyer purchase obligation in the transaction
currency's minor units (`buyer_commitment_amount_minor`).

- **Components** are merchandise, item and order discounts (zero or
  negative, deducted once), shipping, handling, insurance, service charges,
  tax, duties and import charges billed through the seller, and refundable
  deposits charged as part of the obligation. Tender (gift cards, wallet,
  store credit, payment already collected, credit terms) is never a
  component.
- **Basis** is `FINAL_PRICED`, or `GOVERNED_MAXIMUM` with the separately
  governed maximum-price commitment it rests on. An estimate never
  authorises a commitment.
- **Binding.** The amount populates `amount_minor` of the execution context,
  the buyer receipt and the spend reservation, and its `valuation_digest`
  (canonical SHA-256 of the binding fields) is bound into each. Any material
  change is a new valuation, digest and authorization evaluation.

Run `python scripts/tests/test_buyer_commitment_valuation.py`.

### Native commitment classification (`native-commitment-classification.schema.json`)

ADR-SHARED-042 section 14, Decision 8. Trade's immutable record of whether a
native commitment (cart, quotation, draft order or order) is B2B or B2C,
derived from a current CP estate commerce profile attestation
(`control-plane/v1/estate-commerce-profile.schema.json`) and verified against
Trade's own buyer relationship.

- **B2B** names a BuyerOrganisation with a membership or an approved machine
  mandate; **B2C** names a consumer context under its own governed policy.
  A missing Organisation is never proof of B2C, and there is no `MIXED`.
- **The fence** selects the regime from this record: B2B needs the buyer
  receipt, the seller receipt and the spend reservation in the order's own
  transaction; B2C needs the seller receipt and its own controls.
  `classificationRefusal` lists the closed refusals. No known classification
  means no native order commitment.

Run `python scripts/tests/test_estate_commerce_classification.py`.

### High-value purchase approval attempt (`purchase-approval-binding.schema.json`)

**Status: proposal for review.** The wire profile is not approved for consumer pins or
runtime use. Use this draft for design review and schema tests only.

Proposed initial connected IAM-N06 A3 profile for the existing
`trade.purchase-approval.decide` operation. The first qualified outcome is
`APPROVED` on a persistent, pending Trade PurchaseApproval. The approval row
revision and underlying cart or quotation version have independent lifecycles.
A resource without current authoritative version and valuation is ineligible.
The approver and initiator must be different canonical Principals.

Trade reads the complete current obligation and currency from its governed
commercial records. The applicable, versioned step-up rule determines whether
that amount crosses the A3 threshold in the same currency. `ABOVE` requires `amount_minor > threshold_minor`; `AT_OR_ABOVE` requires `amount_minor >= threshold_minor`, so equality qualifies only under the latter comparison. The Trade approval
policy that triggers escalation and the approver's spending ceiling remain
separate inputs. Zero or multiple applicable rules, an unavailable source,
and an amount that fails the selected comparison are ineligible for this
profile.

IAM verifies the WebAuthn ceremony and binds assurance to the current issuer,
subject and provider/BFF sessions. IAM vouches for assurance only. CP resolves
the current canonical Principal, Tenant and seller LegalEntity and supplies
the applicable platform policy decision. Trade checks its independent buyer
policy, authoritative purchase facts and pending approval under the execution
fence. ZuriBeans forwards only the actor's intent and opaque identifiers from a
confidential BFF with the original browser session. Raw session identifiers,
proofs and transaction claims must stay out of browser-visible evidence,
logs, telemetry and business events. OAuth login and consent do not redeem
approval proof.

The current authenticated binding, CP and Trade authority state, approval
revision, purchase version, amount/currency, digest, outcome and rule must
all match the attempted decision. Missing or different evidence refuses the
transition. Recheck authority and commercial facts immediately before the
write. A stable attempt ID with different facts or a reused proof for another
attempt cannot execute. A denied or failed authorization makes no business
change. In one Trade database transaction the owner must fence the proof ID,
transition the pending approval and record the outcome. Rollback removes the
uncommitted redemption and outcome. An ambiguous response is resolved by
authorized readback of the original outcome on the same bound attempt before
anything is re-executed. An IAM handoff issued more than once for the same
ceremony must retain its original proof and attempt identities. Source pins,
original authorization and domain outcome evidence, and independent replay
and failure readback are required for DEV-07/DEV-11 acceptance.

### Versioned digest profile

The binding uses `digest_profile: BAOBAB_TRADE_PURCHASE_APPROVAL_V1`.
It defines three separate SHA-256 domains; the existing
`BuyerCommitmentValuation.valuation_digest` remains the independent digest
defined by `buyer-commitment-valuation.schema.json` and is not silently
reinterpreted.

Canonical JSON bytes for this profile are defined as follows:

1. Parse the original UTF-8 JSON text with a parser that preserves object
   member pairs and rejects duplicate decoded member names at every nesting
   level. Reject duplicates before schema validation or digest calculation.
   Ordinary parsing into a map/object is insufficient if it silently keeps
   the first or last duplicate. Escaped spellings that decode to the same
   name (for example `"a"` and `"\u0061"`) are duplicates. The reference
   entry point is `canonical_binding_bytes(raw_json)`, which uses this
   rejecting parse path. JSON Schema validation after a lossy parse cannot
   recover duplicate members.
2. Reject unknown fields, floating-point numbers and non-finite values.
   Monetary values are safe-range integers in minor units. Quantities/rates
   are canonical decimal strings (no exponent or leading plus); their
   declared precision is preserved.
3. Require all string values and object keys, including nested inputs, to
   already be in Unicode NFC. Reject non-NFC input before sorting or
   serializing; the canonicalizer does not normalize or rewrite text.
   Reject unpaired UTF-16 surrogate code points; accepted strings must be
   sequences of Unicode scalar values. Identifiers and references remain
   constrained by their referenced schemas.
4. Encode canonical JSON as UTF-8 with no byte-order mark and no insignificant
   whitespace. Apply exactly these string escaping rules:
   - Escape quotation mark as `\"` and reverse solidus as `\\`.
   - Use the short escapes `\b`, `\t`, `\n`, `\f` and `\r`
     for U+0008, U+0009, U+000A, U+000C and U+000D.
   - Encode every other U+0000–U+001F control character as lowercase-hex
     `\u00xx` with exactly four hexadecimal digits.
   - Emit every other Unicode scalar directly as UTF-8, including non-ASCII
     characters and U+2028/U+2029. Do not escape solidus.
   These rules are exhaustive: no alternative valid-JSON escape spelling is
   canonical. The three `canonical_json_vectors` in the shared vector file
   cover controls, quote, reverse solidus, nested values, U+2028/U+2029 and
   supplementary-plane Unicode.
5. Sort object keys by ascending Unicode scalar/code-point value, not by
   locale or UTF-16 code-unit order. Arrays are not generically sorted:
   transaction lines are ordered by `position` then `line_id`; valuation
   charges use the existing valuation rule `component_kind` then
   `source_reference`; any other set-like collection must name its stable
   sort key in this profile. A change in line position changes the digest.
6. Missing and explicit `null` are distinct. A field may be null only where
   its profile explicitly permits null.
7. In PurchaseFactsV1, each `line_id` must be unique across all positions and
   each charge must have a unique `(component_kind, source_reference)` pair.
   Reject duplicates before sorting or hashing, even if the repeated entries
   are byte-identical. Distinct line identities can share a position and
   still have a deterministic order. The existing BuyerCommitmentValuation
   digest profile is unchanged.

For an input object `X`, compute:

```text
canonical = UTF8(canonical-json-v1(X))
digest = "sha256:" + lowercase_hex(
  SHA256(UTF8(domain) || 0x00 || canonical)
)
```

The exact domains are:

- `baobab.trade.purchase-approval.transaction.v1`
- `baobab.trade.purchase-approval.authority.v1`
- `baobab.trade.purchase-approval.authentication.v1`

The input objects are closed and versioned. Their machine-readable definitions are the
`$defs/PurchaseFactsV1`, `$defs/AuthorityFactsV1` and
`$defs/AuthenticationFactsV1` schemas in
`purchase-approval-binding.schema.json`; each digest function validates its
complete preimage against its corresponding closed schema before sorting or
hashing. Nested objects are closed as well. All three preimages require every
listed field; none currently has optional or nullable members. Unknown fields,
missing fields, type substitutions, out-of-range integers and malformed
formats are rejected. The purchase line and charge element shapes, identity
rules and permitted charge kinds are part of `PurchaseFactsV1`, not consumer
inference.


**PurchaseFactsV1** (transaction digest) contains the profile, Tenant, seller
LegalEntity, canonical and buyer Organisation,
Market, purchase kind/ID/version, currency code and minor-unit scale,
Incoterm and commercial-terms revision, ordered line identities/positions,
product and variant identities, quantities, unit prices, line discounts and
tax, plus every other buyer-payable charge and source reference (freight,
duty, handling, insurance and other valuation components). Trade reconstructs
this object from the persisted pending approval and authoritative cart or
quotation; no browser-supplied total or digest is accepted.

**AuthorityFactsV1** (authority digest) contains the profile, approval ID and
revision, Trade approval-policy revision, initiator and approver Principal,
approver-role revision, Tenant, seller LegalEntity, canonical and buyer
Organisation, BuyerMembership ID/revision, seller-binding ID/version,
current CP context and capability-decision reference, Market, currency/scale,
and the complete step-up rule (policy revision, currency, threshold and
comparison). The digest is a snapshot identity, not a substitute for
re-resolving current authority immediately before execution.

**AuthenticationFactsV1** (authentication binding) contains the profile,
IAM issuer and subject, provider-session binding, confidential BFF-session
binding, both the Trade operation (`trade.purchase-approval.decide`) and its
explicit IAM assurance-operation mapping (`HIGH_VALUE_APPROVAL`),
`attempt_id`, `idempotency_key`, challenge ID, SHA-256 of the raw challenge
nonce, challenge issue/expiry times, one-use proof ID, proof
authentication/expiry times, valuation ID/digest/amount/currency/scale, and
the transaction and authority digests. Raw provider/BFF session identifiers,
WebAuthn assertion bytes and bearer credentials are never included in the
binding or browser response.

The V1 valuation-to-purchase crosswalk is exact and source-preserving; it
permits neither implicit aggregation nor unbound external components:

- Each PurchaseFactsV1 line produces exactly three valuation components:
  `MERCHANDISE` with `source_reference = line_id` and amount equal to
  `quantity × unit_price_minor`; `ITEM_DISCOUNT` with
  `source_reference = line_id + ":discount"` and the exact signed
  `discount_minor`; and `TAX` with `source_reference = line_id + ":tax"`
  and the exact `tax_minor`. Quantity multiplication uses exact decimal
  arithmetic and must resolve to an integer minor-unit amount.
- The sum of all reconciled valuation component amounts must equal `buyer_commitment_amount_minor`; a self-consistent valuation digest cannot override a component-total mismatch.
- Each PurchaseFactsV1 charge produces exactly one valuation component with
  the same `component_kind`, `source_reference` and `amount_minor`.
  The V1 charge kinds are `ORDER_DISCOUNT`, `SHIPPING`, `HANDLING`,
  `INSURANCE`, `SERVICE_CHARGE`, `DUTY_AND_IMPORT_CHARGE` and
  `REFUNDABLE_DEPOSIT`. Their signs follow the existing valuation rules:
  discounts are non-positive; other charges are non-negative.
- Every expected source appears once, every valuation component maps to one
  expected source, and no duplicate or additional component is accepted.
  V1 does not aggregate multiple lines/charges into a component, infer a
  source reference, or accept an external source absent from PurchaseFactsV1.
  A future need for aggregation or another authoritative source requires a
  separately versioned profile and schema change.

This means a recomputed valuation digest and unchanged total do not make a
changed component allocation acceptable: the exact source identity and amount
must still reconcile to the immutable purchase facts.

AuthorityFactsV1 currency code and minor-unit scale MUST each equal the
PurchaseFactsV1 transaction currency code and scale, the binding's
`currency`/`currency_scale`, the valuation currency and the step-up rule
currency. A separately valid authority digest with a different monetary
context is incoherent and MUST be refused.

The transaction digest is also copied into the existing
`BuyerCommitmentValuation`. Its `valuation_digest` must match the exact
valuation ID, purchase ID/version, transaction digest, currency and complete
`buyer_commitment_amount_minor`; the binding's `amount_minor` and
`currency` must equal that valuation. `currency_scale` must match the
governed currency metadata. The step-up rule currency must equal the
transaction currency. The digest never authorizes stale facts: every bound
version and authority reference is re-read at execution.

The shared golden vectors are in
`contracts/trade/v2/purchase-approval-binding.digest-vectors.json`.
`scripts/tests/test_purchase_approval_binding.py` is the reference
implementation for the profile and checks canonical bytes, expected digests,
raw-input duplicate rejection and material-change invalidation. Its coherence
model first validates the outer binding and existing BuyerCommitmentValuation
against their complete schemas (including resolved external references), then
checks the cross-document semantic invariants; schema-invalid inputs cannot
be treated as coherent merely because a digest can be recomputed. Every
consumer must use a duplicate-preserving/rejecting parser before schema
validation and digest calculation; it must not accept a binding that has
already passed through a parser that can discard duplicate object members.
The `canonical_json_vectors` provide language-independent byte and digest
fixtures for the normative escaping rules. Vectors are synthetic and are not
connected qualification evidence.

### IAM challenge and proof lifecycle

The proposed handoff is aligned to the current IAM-N06 A3 source profile:
IAM mints a 32-byte cryptographically random nonce and an opaque challenge ID;
the challenge is bound to the exact current issuer, subject, provider session,
BFF session, RP/origin, credential and IAM `HIGH_VALUE_APPROVAL` assurance
operation mapped to Trade `trade.purchase-approval.decide`. Its expiry is no
later than 90 seconds after issue and is shortened to the earliest current
IAM/provider/BFF evidence expiry. The challenge is atomically consumed
once. The binding stores only the nonce SHA-256, challenge ID and timestamps;
the raw nonce is not persisted here.

After a successful RP-bound assertion, the IAM proof expires no later than
30 seconds after authentication and no later than the current IAM evidence,
provider-session or BFF-session expiry. The proof ID is opaque, unique and
one-use; it is not a bearer credential. A challenge or proof that is expired,
replayed, session-mismatched, operation-mismatched or revoked is refused.

These 90-second challenge and 30-second proof ceilings reflect the inspected
IAM-N06 implementation. They do **not** establish a Trade handoff: the current
IAM proof is held in the IAM BFF proof store and the source does not yet expose
the cross-service proof-reference response required here. The `proof.id`
field is a required future IAM interface output. No consumer may adopt this
profile until IAM has implemented and independently qualified that handoff.

### Attempt, idempotency and atomic outcome

`attempt_id` identifies one server-minted challenge/proof attempt; it is not
idempotency by itself. Trade also mints an `idempotency_key`, scoped to
`(tenant_id, seller_legal_entity_id, approval_id, operation)`. Both identities
and the complete binding digest are immutable for the attempt.

The Trade persistence contract MUST enforce:

- one attempt identity per scoped attempt;
- one idempotency key per scoped decision;
- one Trade proof-consumption row per `proof.id`;
- the same idempotency key plus the same complete binding returns the original
  immutable outcome without re-execution;
- the same idempotency key with a different binding is a conflict;
- the same proof ID under another attempt or idempotency key is replay and is
  refused;
- a new challenge requires a new attempt and idempotency key.

The approval transition MUST execute in one Trade database transaction:
lock the pending PurchaseApproval; re-read its approval revision, purchase
version, complete valuation, current CP/Trade authority and applicable policy;
verify the exact digest/profile and unexpired IAM proof; insert the unique
proof-consumption row; transition the approval; and persist the immutable
outcome (and any required outbox record). The proof-consumption row, approval
transition and outcome either all commit or all roll back. Two concurrent
sessions cannot both win. If the response is lost or commit status is
ambiguous, Trade first reads the outcome by the same scoped idempotency key
and binding digest; it never repeats the mutation before that readback.

The authenticated IAM response must be verifiable by Trade over an
independently approved private workload channel and bound to the exact
operation, attempt, challenge, proof, transaction and authority digests. The
proof reference must be stable for retries of that same attempt and cannot be
redeemed for another operation. The exact transport/producer authentication
mechanism remains an IAM/CP owner decision; this proposal does not select or
activate one.

### Accountable owners, acceptance and inspected source pins

**Platform Owner — @sknabusiu** is accountable for platform-wide architectural
direction, acceptance within Shared's contract authority, and sequencing and
tracking the dependent owner decisions and delivery increments. **Shared is an
accountable owner** for the canonical purchase-approval operation boundary,
wire contract, digest profile, versioning, compatibility and security invariants.

At the Platform Owner's direction, **@bjnabs is the interim accountable owner**
for the Trade, IAM, CP and ZuriBeans integration decisions for this handoff.
`baobab-engineering/platform-engineering` is the engineering team supporting
the work. The appointment does not record approval of any integration decision.

No cross-repository owner acceptance for this complete purchase-approval
handoff is recorded by this Shared proposal. Each integration owner must
record its decision against the exact Shared schema revision and its exact
source commit in the owning repository's review or decision record. Shared
or Platform Owner acceptance within Shared's authority does not supply those
decisions on the other owners' behalf.

| Accountable owner | Required acceptance |
| --- | --- |
| **Platform Owner — @sknabusiu** | Platform architecture decision within Shared's authority; sequencing and tracking of the dependent owner decisions and increments |
| **Shared — contract authority** | Operation boundary, digest profile, wire schema, closed field sets, versioning, compatibility, security invariants and golden vectors |
| **Trade — @bjnabs (interim)** | Authoritative PurchaseApproval lifecycle, source reconstruction, policy and valuation rechecks, scoped idempotency, unique proof fence and one-transaction PostgreSQL outcome |
| **IAM — @bjnabs (interim)** | Operation-specific A3 challenge/proof handoff, producer identity, 32-byte nonce/90-second challenge, 30-second proof, exact session/operation/attempt binding, one-use proof reference and revocation |
| **CP — @bjnabs (interim)** | Current canonical Principal, Tenant, buyer Organisation/membership, seller LegalEntity/binding, Market and decision-reference resolution |
| **ZuriBeans — @bjnabs (interim)** | Confidential BFF session binding, actor-intent forwarding, no browser-supplied authority/proof and no sensitive evidence leakage |

The source snapshots inspected for this review are **reference snapshots, not
approved pins or connected qualification**:

| Repository | Inspected `main` commit | Current limitation relevant to this proposal |
| --- | --- | --- |
| Shared | `c6854e8d7853ce3f8ccccbb9f231bc9e5bb10af5` | Current main revalidated 3 December 2026; this PR's contract remains Proposed |
| IAM | `c076c065cbd969046aa48ea2b58042ee7e4ed9ff` | N06 source has the 90s/30s A3 proof profile, but no Trade-facing proof-reference handoff |
| Trade | `ea1f5551eab9bc8d4235b35b2be9726b2168ada8` | #240 adds policy-revision checks; no authoritative pending-approval endpoint/lifecycle or atomic proof/outcome transaction |
| CP | `e51fb89a9c48a4cdab2cd77eaa2d752175999e03` | ADR-BCP-028 remains Proposed; no connected approval handoff |
| ZuriBeans | `01ff94e96eac79ba4f2cf3f0c7b8224eee085ecc` | Consumer owner acceptance and exact source pin are not recorded here |

The source pins were revalidated against each repository's current `main` on
3 December 2026. Shared had advanced one commit from the earlier
`5f1b6579...` snapshot to `c6854e8d...`; the other four recorded commits
remain identical to their respective current `main` refs. This is a source
freshness check only, not owner approval or runtime qualification.

The IAM #151 merge and Trade #240 merge do not constitute acceptance of this
cross-service protocol: their own records retain connected operation and
proof/outcome integration as outstanding. A Shared review, requested
reviewer, merged companion change, or silence cannot substitute for the
owner's explicit decision. Revalidate all source pins immediately before
consumer adoption.

### Required qualification tests before consumer adoption

- **Shared contract:** golden digest vectors for line reordering, quantity,
  price, discounts, tax, freight, duties, handling, insurance, Incoterm,
  commercial-terms revision, currency scale, seller, buyer, Market, approval
  revision and purchase version; authority mutations for Principal,
  membership/role, seller binding, CP context and policy; authentication
  mutations for issuer, subject, provider/BFF session, nonce, challenge,
  proof, attempt and idempotency identity.
- **Trade runtime:** wrong tenant/Organisation/seller/Market, same initiator
  and approver, non-pending/expired approval and stale approval/purchase versions,
  zero/multiple step-up rules,
  threshold/currency/scale mismatch, valuation mismatch, expired proof,
  duplicate proof, idempotency-key reuse with changed binding, concurrent
  approval attempts, rollback at every write boundary and lost-response
  readback against PostgreSQL.
- **IAM runtime:** wrong issuer/subject/provider/BFF session, wrong operation
  or attempt, nonce replay, challenge expiry, proof expiry, revoked session or
  credential, repeated proof handoff and proof-ID reuse.
- **CP runtime:** Principal/tenant/membership/seller-binding/Market mismatch,
  revoked or superseded decision, changed policy revision and unavailable
  authority source.
- **ZuriBeans BFF:** original browser-session binding, actor intent only,
  replay/CSRF negatives, and proof/session/reference exclusion from browser
  responses, logs, telemetry and business events.

These tests must run against exact source pins in the owning repositories and
retain original outcome/evidence identities. Shared schema and golden-vector
tests do not prove a connected A3 ceremony, IAM proof handoff, CP authorization,
Trade transaction or production readiness.

Until all owner decisions and runtime gates are evidenced, this remains a
private, additive proposal. It does not register an endpoint/capability,
allocate a workload grant, enable an issuer policy, execute a purchase
approval or authorize a business commitment.
