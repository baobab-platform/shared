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
that amount crosses the A3 threshold in the same currency. The Trade approval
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

This proposal leaves the HTTP transport, reviewed issuer profile and digest
construction for companion approval. Schema validation alone establishes
neither matching authority nor single-use execution.

#### Adoption criteria

- Reconstruct the binding in Trade from the persisted pending approval and
  the authoritative cart or quotation. Resolve the monetary scale from the
  governed currency contract and the threshold from exactly one effective
  policy revision in that currency. Recheck initiator and approver separation
  by canonical Principal, plus mandate, role, tenant, seller and Market scope.
- Before publishing consumer pins, agree on a versioned, deterministic byte
  encoding and distinct digest domains for purchase and authority facts.
  Golden vectors must cover line order and quantity, discounts, tax, freight,
  duties, handling, insurance, commercial terms, currency scale, seller,
  Market and purchase version. Authority vectors must bind policy and
  relationship revisions. A matching digest cannot replace live rechecks.
- The authenticated IAM handoff must bind the challenge nonce, issuer,
  subject, provider session, confidential BFF session, attempt and exact
  purchase digest. Fence unique proof consumption and the attempt's immutable
  outcome in the Trade-owned database transaction with the approval change.
  Qualify rollback, two concurrent sessions and lost-response readback against
  PostgreSQL before wiring the profile.
- Review the wire contract and exact source pins with Shared, Trade, IAM, CP
  and ZuriBeans. This proposal leaves proof envelope and transport
  registration to that review.
