# Identity contracts (v1)

Canonical identity types shared across Baobab engines.

## Provider neutrality (Gate IAM-M1 / ADR-IAM-0019–0020)

- **Resolution key:** `issuer` + `subject` on `ExternalIdentity`. Changing identity runtime (Keycloak → Ory) MUST NOT invent a new principal solely because `provider_type` changed.
- **`provider_type`:** optional free string (`keycloak`, `ory`, `google`, `azure`, `unknown`, …). It is operational metadata only. It is **not** required and MUST NOT gate platform authorization.
- **Forbidden:** treating `keycloak_user_id` / `ory_identity_id` (or any provider-local primary key) as the Baobab canonical identity key.
- **Principal:** remains provider-independent (`principal.schema.json`).

Examples:

- `examples/external-identity-keycloak.json`
- `examples/external-identity-ory.json`


## Identity runtime profiles (MP2-A)

`provider-runtime-profile.schema.json` attaches identity facet verification to an existing CapabilityProvider and EngineInstance. `runtime-capability.schema.json` defines the closed runtime facet/status vocabulary and non-secret conformance evidence references. Runtime facets are not canonical platform capability keys.

Run `python scripts/validate-identity-runtime-contracts.py` and `python scripts/tests/test_identity_runtime_contracts.py` for schema, fixture and cross-field validation. These checks prove static publication consistency, not authoritative evidence approval or current runtime eligibility. All runtime-profile examples are synthetic and UNVERIFIED.

See [MP2-A authority, validation and remaining consumer requirements](../../../docs/architecture/iam-mp2-runtime-contracts.md).

## Federation trust and evidence (MP2-B)

`federation-trust.schema.json` and `federation-lifecycle.yaml` govern scoped canonical trust and disabled-trust semantics. `external-principal.schema.json` distinguishes unresolved adapter evidence from authoritative issuer-plus-subject mapping. `federated-assurance.schema.json` reuses existing OIDC AuthenticationAssurance and adds SAML provenance, UNKNOWN handling and explicit trust-scoped A1–A3 mapping. `federation-domain.schema.json` supplies their shared vocabulary. Existing identity/assurance schemas are unchanged.

Run `python scripts/validate-federation-contracts.py` and `python scripts/tests/test_federation_contracts.py`. Cross-field/transition checks supplement JSON Schema; current-time acceptance, authoritative reference/evidence approval and protocol verification remain runtime obligations. Both OIDC/SAML examples are synthetic, VERIFYING/UNRESOLVED/UNKNOWN and permit no federation login.

See [MP2-B semantics, compatibility and remaining consumer duties](../../../docs/architecture/iam-mp2-federation-contracts.md).

## Workload request scope syntax — Nabhold R0 convergence

`workload-token-request.schema.json` accepts the existing colon-separated
scope names from `authorization/v1/scope-registry.yaml`, including
`content:entry:resolve` and `content:entry:preview`. The earlier one-colon
pattern rejected the CMS scope already allocated to `nabhold-backend`.
This supports existing hierarchical scopes; one-colon scopes remain valid.
Workload/audience/scope lexical validation also requires absolute string end:
a final line terminator cannot exploit the usual dollar-anchor semantics.

No scope registration/allocation or workload status changes. A schema-valid
request is not a grant: the provider still requires an ACTIVE workload in the
correct environment, exact audience/scope ceilings and authenticated credential
evidence. `nabhold-backend` remains PROVISIONED until its separate qualification.
No credential, provider field, realm or grant type is accepted in this request.

Regression tests (`python scripts/tests/test_workload_token_contract.py`) validate
all declared workload scopes against the real schema and reject malformed
segments, whitespace, wildcards, duplicate/excess scopes and provider leakage.
IAM must update its pinned schema and lexical validator together before this
corrected contract is considered consumed by the issuer.

## Buyer identity handoff — ZuriBeans ZB-G03

`buyer-identity-handoff.schema.json` is the provider-neutral evidence a
confidential Digital Estate BFF presents to Trade for a B2B buyer operation
(IAM ADR-0010 section 0; ADR-IAM-0023 sections 39–45; ADR-IAM-0033). The BFF
holds the IAM tokens server-side and the browser holds only an opaque session
cookie.

- **Token:** a human (`actor_type: human`) IAM access token audience-bound to
  `baobab-trade`, with scope `trade:buy` and the BFF client as `azp`. Trade
  verifies signature and issuer against the IAM issuer metadata; the issuing
  runtime (Hydra first) is not named. Provider organisation, group, role,
  tenant or email claims are never buyer-membership evidence.
- **Request:** `requested_organisation_id` and `requested_country_code` are
  requests to be attested by the Control Plane and then checked against an
  active Trade buyer membership, never proofs. No tenant, principal,
  membership or role may be asserted.
- A commerce-engine (Medusa) customer token alone authorises no commerce
  operation.

`trade:buy` is registered human-only for `baobab-trade` with
`grants_authority: false`, and is granted to no client. Trade `v1`'s
`humanOidc` scheme now names the issuer's discovery document instead of
Keycloak realm URLs. Run `python scripts/tests/test_buyer_identity_handoff.py`.
These are static checks; signature, expiry, client allowlisting, canonical
Principal resolution and membership remain runtime obligations.

## Delegated human Principal resolution — ADR-SHARED-042 (CAA-01)

`principal-resolution.openapi.yaml` (v1.1) and `principal-resolution.schema.json`
define how a registered workload acting for an authenticated human obtains
that human's canonical Principal from the Control Plane. They implement
ADR-SHARED-042 sections 3 and 4.

- **Two credentials, never merged:** the caller authenticates with its own
  `baobab-control-plane` workload token. The human's IAM access token is
  carried in the body only as subject evidence.
- **A registered validator relationship.** The subject audience CP accepts
  from a caller is the caller's `subject_principal_audiences` entry in
  `workload-registry.yaml` (`baobab-trade` for Trade). CP never infers it from
  `allowed_audiences`, and a request cannot choose it.
- **The Control Plane verifies the evidence itself.** It checks the signature
  and issuer against its own issuer trust, then actor type, audience, scope,
  authorised party and expiry, and the token's current status by
  introspection. The caller cannot assert issuer, subject, Principal, email or
  customer identifiers.
- **`resolveDelegatedHumanPrincipal`**
  (`POST /internal/identity/v1/principals/resolve`, scope
  `identity:principal:resolve`) is read-only. An unknown identity is
  `IDENTITY_NOT_RESOLVED` and creates nothing.
- **`registerBuyerPrincipal`**
  (`POST /internal/identity/v1/principals/register-buyer`, scope
  `identity:principal:register-buyer`) is governed just-in-time registration
  of an eligible first-time buyer. The request declares `purpose:
  BUYER_ONBOARDING`, which must be approved for the BFF client. CP refuses an
  identity-link conflict (`IDENTITY_LINK_CONFLICT`; never resolved by email)
  and enforces abuse limits (`REGISTRATION_RATE_LIMITED`). It writes the
  Principal, ExternalIdentity, audit record and a
  `com.baobab-platform.identity.created.v1` outbox event in one transaction.
  It is idempotent per (issuer, subject) and establishes identity only.
- **A resolution carries no authority.** No tenant, Organisation membership,
  role, market or purchasing authority comes with it. Trade binds those in
  `trade/v2` `buyer-execution-context.schema.json`.

These are operations, not catalogued capabilities: no capability key is
registered for them. Both scopes are workload-only, `grants_authority: false`
and allocated to no workload. Run
`python scripts/tests/test_principal_resolution.py`.

## Buyer handoff v1.1 and buyer assurance policy (ADR-SHARED-042 CAA-03/CAA-04)

These follow the Platform Owner ruling of 22 October 2026 (ADR-SHARED-042 §14).

- **The BFF authenticates as itself.** In `buyer-identity-handoff.schema.json`
  v1.1, the estate BFF presents its own IAM workload token to Trade as the
  caller credential (`BffCallerTokenClaims`: actor `workload`, audience
  `baobab-trade`, scope `trade:buyer-handoff`). It carries the human access
  token in the body as subject evidence (`BuyerOperationHandoffRequest`).
  The BFF client must equal the human token's `azp`. Trade forwards the BFF
  token to the Control Plane as client evidence for the estate binding
  (`control-plane/v1/estate-client-binding`). The v1.0 shape authorises no
  operation that needs the Digital Estate.
- **`assurance-policy.schema.json`** is the versioned buyer assurance policy.
  - It is scoped to one trusted issuer and the Trade audience.
  - It has three canonical profiles: `BUYER_SESSION`, `BUYER_COMMITMENT` and
    `BUYER_ADMINISTRATION`. The operation-to-profile mapping is fixed by the
    contract, so no policy can downgrade an operation.
  - `acr` values match exactly, with no ordering. Required methods and
    authentication freshness apply where a profile sets them; a future
    `auth_time` is not fresh.
  - Only an `APPROVED` policy within its effective interval is enforced.
    Anything else denies with `OPERATION_NOT_ACTIVATED`. Evidence that fails a
    profile is `ASSURANCE_INSUFFICIENT`.
  - IAM owns the values and their evidence. The example is synthetic and a
    `DRAFT`.

  This policy is distinct from `administration/v1/assurance-policy.yaml`, which
  ranks the workforce realm for administrative authority.

Neither scope is allocated to any workload, and nothing is activated. Run
`python scripts/tests/test_buyer_identity_handoff.py` and
`python scripts/tests/test_assurance_policy.py`.

## Estate BFF human token profile (ADR-SHARED-042 CAA-03/CAA-04)

A confidential estate BFF that obtains human buyer tokens registers a
`human_token_profile` on its `workload-registry.yaml` entry:

- `purpose: ESTATE_BFF_BUYER`;
- `audiences`: the human resource audiences it may request;
- `scopes`: human-only scopes issued for those audiences.

IAM grants a buyer token no audience or scope outside the profile, and only
after authentication.

The profile and the `trade:buyer-handoff` scope are always held together, so
the BFF that obtains a buyer token is also the client that authenticates to
Trade when presenting it. Only a `client_credentials` (confidential) client
qualifies, and `baobab-control-plane` is never a profile audience.

`validate-authorization-contracts.rb` enforces all of this, and no workload
holds a profile yet. Run `python scripts/tests/test_authorization_contracts.py`.

## Proposed private current-session risk observation

`session-risk-observation.schema.json` describes the private exchange used by
the candidate reader in IAM #202. The schema is a non-authorising proposal for
design review and shape tests. Production consumers require an IAM Security
and CP-approved producer and transport profile, plus evidence from the actual
recovery source. It has no public route, catalogue binding,
or issuance, recovery, step-up, privileged approval or business authority.

- The consumer records request start and response receipt using a trusted
  UTC clock. `observed_at` is the producer's time of the current risk
  readback for this request. It must fall between start and receipt,
  inclusive.
  `recovery_checked_through` is the time through which the authoritative
  recovery stream has been verified complete for the same session binding.
  It must be at or before `observed_at`. Both times must be within the
  preceding 30 seconds at receipt (age exactly 30 seconds is in bounds).
  Compare instants including their offsets. The candidate reader allows no future
  clock skew and refuses clock reversal. Further freshness checks use the
  earlier timestamp so they never extend the watermark's lifetime.
- A timestamp is insufficient to establish completeness. The producer must
  resolve the authoritative recovery source and its partitions for the
  bound session and retain the source generation, cursor positions and
  gap-free readback behind `recovery_reference`. An unknown partition,
  incomplete history, cursor regression or unverified reset precludes a
  clear observation. Owners must qualify this evidence before consumption.
- Use an authenticated private channel and a separately governed workload
  grant. Bind each response to the expected producer, the exact outstanding
  request tuple and a fresh, single-attempt nonce. An echoed nonce only
  correlates the exchange. IAM Security and CP must review the transport
  trust profile, credential rotation, revocation and replay behavior before
  an exact-source consumer is approved.
- Resolve Principal and tenant from current trusted authority using the bound
  issuer, subject and provider session. The observation is an advisory risk
  input. It cannot supply tenant, Principal, recovery or approval authority.
  A fresh response from an unexpected producer or for a different request
  fails closed, even if its JSON and nonce are valid.
- Missing, stale, incomplete, contradictory, unavailable, unauthorized or
  revoked evidence refuses assurance. A `hold` or `suspicious` observation
  does not satisfy a clear-recovery requirement. Keep provider session IDs
  and raw references within the server boundary. Retain original evidence
  in restricted custody with access logging and owner-defined retention.
  Exclude it from browser responses, routine logs, telemetry dimensions and
  business events.

JSON Schema only checks wire shape. Run
`python scripts/tests/test_identity_runtime_contracts.py` for the shape tests
and synthetic request/response correlation and clock-boundary tests. Passing
those tests does not authenticate a producer, verify recovery completeness or
demonstrate replay protection.

### Owner acceptance register — required before any consumer adoption

This register records the approval boundary, not an assertion that approval has
been obtained. **No cross-repository owner acceptance is recorded by this
Shared proposal.** IAM #202 is the reader companion; its source alone does not
qualify the producer or supply owner sign-off.

| Owner | Required agreement | Required evidence |
| --- | --- | --- |
| Shared identity-contract owner | Exact request/response tuple, operation vocabulary, timestamp semantics, error/failure vocabulary, compatibility and versioning | Approval against the exact Shared schema and README revision |
| IAM Security / risk authority owner | Producer identity, authenticated transport, workload identity and least-privilege grant, exact request/response binding, single-use nonce/replay semantics, risk-state meaning and fail-closed mapping | IAM-owned decision/review record plus source-pinned producer tests |
| IAM recovery-source owner | Authoritative source, source generation, partition inventory, cursor identity/positions, gap detection, reset/regression handling and completeness proof | Original source evidence and positive/negative recovery-cursor tests |
| CP identity/runtime owner | Current Principal and tenant resolution, exact current-session binding, trusted clock, current authority/revocation checks and consumer denial behaviour | CP-owned decision/review record plus exact-source integration tests |
| IAM cryptographic / Infrastructure owner | Private trust anchor, certificate/workload credential custody, rotation, overlap, revocation and emergency response | Approved trust profile and rotation/revocation test evidence |
| IAM Privacy / security-operations owner | Classification, minimum disclosure, restricted evidence access, access audit, retention and telemetry exclusions | Approved retention/access policy and leakage/access-control tests |
| Consuming service owner | Exact schema pin, operation-specific use, no browser exposure and no conversion of risk evidence into business authority | Consumer-owned approval and end-to-end negative tests |

An acknowledgement MUST identify the exact Shared schema revision and be
recorded in the owning repository. Shared review approval, a requested
reviewer, a linked implementation PR, or silence does not substitute for an
owner decision. Any unrecorded or disputed agreement remains outstanding.

### Runtime qualification matrix — not implemented by this proposal

The following tests MUST run in the IAM producer and CP/consumer implementation
repositories against the actual source-pinned composition before any consumer
adopts this contract. They are not claimed as passing by Shared's schema tests.

| Scenario | Required result |
| --- | --- |
| Valid, authenticated producer; exact outstanding request tuple; current session; complete recovery source; timestamps within the 30-second window | Accept only as an advisory observation for the bound operation; it grants no authority |
| Unknown, forged or unexpected producer; untrusted transport identity; unknown or revoked key/credential | Refuse assurance; never interpret as low/clear |
| Issuer, subject, Principal, tenant, session or operation mismatch | Reject the response and preserve the denial reason without disclosing sensitive identifiers |
| Reused, expired, mismatched or concurrently consumed nonce | Reject; a nonce is single-attempt and cannot replay a prior observation |
| `observed_at` before request start, after response receipt, or outside the freshness window | Reject |
| Future timestamp, trusted-clock reversal or untrusted clock source | Reject |
| `recovery_checked_through` after `observed_at`, stale at receipt or regressing | Refuse clear recovery |
| Missing/unknown source partition, source-generation change without verified reset, cursor gap, regression or incomplete readback | Refuse clear recovery |
| Missing, unavailable, partial or contradictory risk/recovery evidence | Fail closed; absence is not `low` or `clear` |
| Credential/key rotation and revocation during a request or between requests | Apply the current trust state; revoked credentials cannot authenticate a response |
| Provider session IDs or original references exposed to browser, ordinary logs, telemetry dimensions or business events | Test fails; evidence remains in restricted server-side custody |
| Unauthorized evidence access or retention beyond the approved purpose/period | Deny and emit the required restricted audit evidence |

A positive test MUST retain source identity, source generation/partition/cursor
identity, exact request binding, trusted start/receipt times, policy revision
and original evidence references in restricted evidence custody. Negative
tests MUST prove that no failure path returns a default observation,
reuses an earlier observation, or downgrades unknown evidence to `clear`.

Until the owner agreements and runtime matrix are independently satisfied,
this remains a private, additive schema proposal. It does not register a
capability, allocate a workload grant, mount a route, enable a producer,
establish a CP binding, or authorize recovery, step-up, privileged execution
or business activity.
