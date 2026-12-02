# ADR-SHARED-047 — Development Environment Provider Independence, Supply-Chain Trust and Engineering Continuity

**Status: Accepted**  
**Date: 2 December 2026**  
**Decision owner:** Platform Owner direction, 2 December 2026.  
**Applies to:** all Baobab repositories, engines, infrastructure tools and digital estates.  
**Programme:** EA v2.3 / EA-DEV / EA-XB; primarily DEV-10, DEV-14 and DEV-15.

## 1. Context, decision boundary and evidence

The restriction of baobab-dev, recorded by GitHub at 2026-11-25T10:17:34Z and still observed on 2 December 2026 (HTTP 403), exposed a critical engineering continuity risk. A shared development environment is sound; coupling normative requirements, implementation, distribution, verification and downstream qualification to one live source is not.

The 2 December Engineering Dependency Risk and Resilience Audit enumerated 19 repositories and reached the 100-result open PR search limit. It inspected representative workflows and contracts, not every repository or PR. The following are dated observations, not assertions about the present state of every consumer:

| Evidence | Observation |
| --- | --- |
| Shared, CP, Trade and IAM environment declarations | All name baobab-dev; Shared minimum 1.5.1-frontend, others 1.4.4. CP/IAM/Trade already accommodate layered tools. |
| [Shared #478](https://github.com/baobab-platform/shared/pull/478), [run 46432392034](https://github.com/baobab-platform/shared/actions/runs/46432392034) | source-matrix failed on provider checkout (403), before substantive tests; private-consumer and other sampled workflows passed. |
| [Shared #477](https://github.com/baobab-platform/shared/pull/477) | Provider checkout failed; independent browser assertion also failed because MapLibre worker URL did not match installed runtime. |
| [Trade #252](https://github.com/baobab-platform/baobab-trade/pull/252) | All 11 returned workflows passed; outage is not a universal explanation for failures. |

Shared's [environment schema](../../contracts/development-environment/schema.yaml), [profile catalogue](../../.baobab/environment-profiles.json) and [environment validator](../../scripts/development_environment.py) embed provider identity. The validator's SOURCE_ONLY classification is correct. Foundation's registry manifest inspection establishes accessibility, not signature, provenance, effective inventory or host security.

[DEV-10 tooling workflow](../../.github/workflows/dev10-tooling.yml) pins provider commit eb9fb92f043c782acff5d87c77301d9a9e8b80dd and checks out .dev10-provider before invoking check_dev10_matrix.py with --provider-root. Pinning protects source identity but not availability. The [matrix validator](../../scripts/check_dev10_matrix.py) checks provider source identity, exact SHA-256 of capabilities.yaml and versions.lock, capability consistency, consumer source identities, effective versus preferred versions and unsupported qualification claims. The [matrix](../../.baobab/dev10-toolchain-matrix.json) is READ_MODEL_NOT_AUTHORITY; [preferred targets](../../.baobab/dev10-target-toolchains.json) are not fleet qualification.

The restricted repository's current source and complete ADR-DEV10 family could not be revalidated in the assessment. Availability of exact historical archives, AWS recovery infrastructure and signing evidence was not established. No inference of compromise, fleet-wide failure or completed recovery is made.

This ADR supplements ADR-SHARED-041, ADR-SHARED-043 and EA-DEV. It amends single-provider assumptions, not canonical runtime/domain authority, protected environment approval, DEV-10/14/15 security obligations or historical evidence. Existing controls remain operative until reviewed replacement implementations satisfy their applicable requirements. Accepted means the architecture decision is authorised, not that implementation, provider qualification, deployment or production acceptance has occurred. This document becomes canonical upon governed merge; it does not change branch protection or authorise bypasses.

## 2. Normative decision

Standardise the contracts, not necessarily the implementations. Shared SHALL own the normative development-environment requirements and trust policy; approved providers SHALL implement and attest fulfilment. baobab-dev remains the preferred development workspace/image implementation, not a mandatory live dependency for unrelated consumer engineering.

The availability of an environment provider SHALL NOT determine the availability of the engineering contract. Unavailability of trustworthy evidence SHALL block the corresponding qualification. Independently satisfied engineering activities may proceed only under their applicable existing or reviewed replacement gates.

Immutable provider evidence MAY be distributed through independently controlled authorised locations if original artifact identity, provenance, trust policy and security dispositions remain verifiable. Substitution SHALL NOT reduce security, alter evidence meaning or confer operational acceptance.

## 3. Authority and responsibility

| Responsibility | Accountable component |
| --- | --- |
| Normative toolchain requirements, capability identifiers, profiles, approved version policy, trust/verification policy | Shared |
| Actual development image implementation, exact package inventory, build and provenance | baobab-dev for its own artifacts; each other provider for its own implementation |
| Signed provider evidence and distribution | Governed release process |
| Native provisioning | Consumer repositories using approved reusable workflows |
| Consumer dependency locks and application correctness | Individual repository owners |
| Independent custody, backup and recovery | Infrastructure |
| Risk dispositions, independent protected approvals and engineering acceptance | Existing security and EA-DEV governance; not the provider or consumer acting alone |

Shared determines what is permitted; a provider proves what it supplies. Shared stores verified distribution copies of historical provider evidence, not reconstructed provider truth. Observational matrices cannot approve themselves. No new competing environment authority, identity provider, Control Plane, runtime engine or custom registry is introduced.

## 4. P0 source-matrix continuity

Recover exact approved bytes from an authorised historical archive. An illustrative layout is:

```text
contracts/development-environment/provider-evidence/
  <approved-source-sha>/
    capabilities.yaml
    versions.lock
    manifest.json
    verification-bundle.json
```

The manifest must identify provider, immutable source commit, file paths/digests, evidence class, policy version, provenance and applicable approval references. Retain original signatures/attestations where required; do not manufacture historical provenance. Trust anchors and expected digests MUST originate from separately protected, previously approved policy, not the PR's own replacement bytes or adjacent manifest. Changes to trust policy require independently authorised governance; consumers cannot self-authorise. Recovered exact hashes establish byte equivalence, not by themselves builder authenticity or runtime qualification.

Verification SHALL (1) select evidence using protected policy, (2) verify approved source identity and exact file digests, (3) verify required provenance/signatures and freshness/revocation, (4) compare catalogue/profile capabilities against the provider evidence, (5) run all applicable existing source-matrix checks/tests, including consumer source and version consistency, and (6) record SOURCE_ONLY with evidence identity. A snapshot and live source must have equivalent substantive checks. Provider evidence missing, wrong, or untrusted must block affected verification. Simply removing --provider-root, skipping its checks or fabricating files to match expectations is prohibited.

Historical provider source remains authoritative for what it contained. Ordinary CI should not require its live checkout once equivalent authorised evidence is available. Do not circumvent repository enforcement, retrieve restricted material through unauthorised mirrors, or republish restricted content; recovery and prospective distribution require lawful authorisation and compliance with provider terms.

## 5. Qualification layers and routing

| Layer | Scope | Dependency |
| --- | --- | --- |
| L1 — Contract conformance | Schema, capabilities, source policy and compatibility | Protected versioned contract and applicable source evidence; no mandatory live provider checkout |
| L2 — Repository engineering | Build, type checks, tests, dependency/security and applicable runtime tests | Qualified native or container environment and exact consumer locks |
| L3 — Provider qualification | Exact image or provider inventory, provenance, security and applicable host compatibility | Provider-specific evidence |
| L4 — Programme acceptance | Genuine hosted Codespaces, fleet migration, rollback, applicable DEV-10/14/15 and protected operational evidence | Complete applicable qualification |

Applicability is decided from the actual diff, affected dependencies, security boundaries and existing programme criteria, not PR labels or author preference. Ordinary application changes may satisfy L1/L2 independently without requalifying an unchanged provider where no applicable L3/L4 gate requires it. Changes to toolchain requirements, workflow routing, qualification mechanism, trust anchors, scanner or environment security require relevant higher-layer verification and independently authorised review. Existing mandatory checks remain mandatory until governed replacement; no blanket outage waiver, permissive path-filter loophole, fabricated status or automatic success on missing evidence. Ambiguous applicability fails closed. Record exact source/head, policy version, execution mode, applicable cases, results, evidence and reasons for exclusions; distinguish blocked from failed and not applicable. A required check may only succeed on demonstrated satisfaction of all applicable obligations.

Maintain SOURCE_ONLY, QUALIFIED_NATIVE_CI, QUALIFIED_BAOBAB_IMAGE and BLOCKED_UNTRUSTED_ENVIRONMENT as explicit evidence classifications (names may be formalised by the contract implementation). A qualification is scoped to exact provider/profile/version/platform, repository and relevant job. Native CI cannot establish hosted Codespaces, actual host controls, fleet migration, rollback, or production acceptance. Merge readiness, native implementation, connected integration, workstream acceptance and production readiness remain separate decisions.

ADR-SHARED-043 continues to permit isolated synthetic development with real control enforcement and ordinary reviewed source/CI, not independent human acceptance for every disposable run. This ADR does not impose production signing/custody ceremonies on every synthetic test receipt; provider release trust and protected acceptance are distinct from routine development receipts. No relaxation of identity, tenant, lease, teardown or protected operation boundaries is authorised.

## 6. Qualified native execution and version governance

Provision only the tools necessary for a job. Approve explicit repository-specific profiles, exact versions and platform compatibility. Illustrative candidates, to be verified against actual locks and native engine requirements before adoption:

| Repository family | Candidate toolchain |
| --- | --- |
| Shared | Python, Node.js, pnpm, Ruby where required |
| CP | Go, Node.js, approved frontend tooling |
| IAM | Go, Node.js, PostgreSQL integration services |
| Trade | Node.js, npm, PostgreSQL, Redis |
| ERP | Java, Maven, PostgreSQL, engine-specific tooling |
| CMS | Node.js, approved package manager, PostgreSQL |
| Pulse | Python, uv, analytical/integration dependencies |
| Payments | Rust, Cargo, PostgreSQL |
| Subscriptions | Java, Maven, engine-specific tooling |
| Infrastructure | Terraform, AWS CLI, Docker, Go/Python as required |
| Digital estates | Node.js, approved package manager, Playwright where required |

Use immutable action pins, trusted upstream distributions, verified checksums/signatures, digest-pinned service images, frozen dependency locks, isolated runners, least-privilege short-lived credentials and runtime readback of effective versions/capabilities. Record relevant runner/platform identity and evidence. Do not execute untrusted PR code with release credentials. No arbitrary latest installs, unreviewed installation scripts, silent downgrades, package-manager switches for uniformity or reliance on ambient runner tools. Apply the same applicable security tests to native and image execution; distinguish provider-specific evidence and application artifact scanning.

Preferred Node 26.x, pnpm 12.x and Python 3.14.x targets require compatibility qualification before mandatory adoption. Preserve applicable PostgreSQL 17 and Java 21 requirements, approved exact Go/Rust versions and npm-native Trade locks. Preferred targets are not evidence of installed or qualified versions; retain independently verified newer versions where approved. Do not mandate a fleet-wide upgrade or downgrade as an outage workaround.

## 7. Supply-chain trust and failure semantics

Retain immutable source references, digest pinning, signature verification, trusted builder identity, provenance, SBOMs, vulnerability and independent secret scanning, frozen locks, least privilege, exact-inventory CVE decisions, evidence freshness/revocation, protected acceptance and applicable actual host controls. Verify expected issuer, signer/builder/workflow identity, source commit, artifact digest and provenance predicate against protected policy. A valid signature from an untrusted identity is insufficient. Bind SBOM/scan evidence to exact subject digest, architecture and relevant inventory; retain tool/database versions, time, policy and decision scope. Changed inventory invalidates earlier inventory-specific approval; new findings require applicable policy evaluation. Do not treat old v1.4.4 publication as indefinite security approval.

Maintain protected trust roots, verification bundles and approved freshness/revocation policy. Offline verification is permitted only if all required claims and freshness/revocation requirements can be satisfied; inability to obtain required current security information blocks affected use. No fallback on integrity or trust failure.

| Event | Required behaviour |
| --- | --- |
| Provider source unavailable | Select approved historical evidence and verify equivalently, otherwise block |
| Primary registry unavailable | Select authorised same-artifact copy and verify identity/trust |
| Preferred image unavailable | Select separately qualified native profile only where permitted |
| Signature invalid, digest mismatch, untrusted signer | Deny; record integrity incident, no automatic alternate |
| Expired/revoked evidence or missing capability | Deny affected qualification |
| Unapproved vulnerability | Deny or obtain existing governed exact-scope disposition |
| Mandatory runtime test failure | Deny; repair root cause |
| Scanner error, malformed output or secret finding | Fail applicable security check independently of vulnerability exceptions |

Never convert a security failure to an availability exception. No permanent continue-on-error, report-only relaxation, omission of required scanning or transitive risk acceptance. Retain sanitised evidence, protect restricted raw reports and avoid exposing secret values.

The assessment identified Shared #467/#468 as candidates for supersession, not certified superseded. Prioritise independent review of #474 (observed head 10e4091a) and representative downstream qualification of its strict HIGH/CRITICAL, independent secret, scanner-error, SBOM and sanitised evidence handling. Evidence-only outputs do not authorise vulnerability risk. Verify actual current diffs and results before disposition.

## 8. Independent custody and recovery

GHCR remains preferred image distribution; Infrastructure shall establish authorised secondary custody using Amazon ECR for OCI images and S3 for protected immutable evidence archives, subject to applicable infrastructure policy. Shared owns policy and approved artifact references, not a mandatory live retrieval service. Copy GHCR artifacts explicitly into ECR using a verified OCI-aware process; ECR native replication applies within its supported ECR boundaries, not directly from GHCR. Preserve multi-architecture indices/manifests, constituent digests, SBOMs, signatures, attestations, provenance and applicable security dispositions; verify destination identity and verification behaviour. Do not silently substitute rewritten manifests; a changed artifact requires its own qualification.

Secondary storage is optional in normal operation; no mandatory simultaneous contact with both registries. Recovery paths shall avoid shared failure domains where practical, including independent administrative access, credentials, trust-root custody and tested restoration of required policy. Use least privilege, encryption, immutable/versioned retention and controlled deletion in accordance with data classification and existing governance. No unauthorised replication of restricted content or secrets. Retain only authorised material.

Back up Shared itself and other critical repositories: authorised history, release manifests, protected policy references, approved configuration, contract packages and qualification evidence. Use versioned, independently recoverable releases; keep historical receipts immutable. Infrastructure shall inventory remaining correlated dependencies (source hosting/CI, registry/package distribution, signing/OIDC, DNS/network, credentials/KMS, backup administration and account recovery), assign owners and propose measured recovery objectives before operational acceptance. Runtime IAM/CP/data-plane resilience remains under its governing architecture; this ADR does not certify those systems or mandate speculative multi-cloud duplication.

Recovery exercises shall demonstrate actual verified restoration and execution with the primary source and registry deliberately unavailable, including unavailable signing/revocation services and loss of access to Shared where applicable. Record achieved recovery time, recovery point, evidence freshness, residual dependencies, escalation and remediation. Repeat at a documented risk-based cadence and after material changes; untested backup existence is not recovery evidence.

## 9. Risk register

Ratings are adopted prioritisation, not claims that every risk has materialised. ER-01 is observed; other entries represent exposures or risks requiring validation.

| ID | Risk | Severity | Control / owner |
| --- | --- | --- | --- |
| ER-01 | Live provider source required for ordinary CI | Critical | Verified snapshots / Shared |
| ER-02 | Single-provider schema | High | Provider-neutral contract / Shared |
| ER-03 | GHCR concentration | High | Independent artifact custody / Infrastructure |
| ER-04 | Shared availability concentration | High | Versioned contracts and recovery copies / Shared, Infrastructure |
| ER-05 | Unverified toolchain substitution | Critical | Qualified providers and fail-closed verification / Shared, consumers |
| ER-06 | CI security exception becomes permanent | Critical | Explicit applicability and protected gates / Shared, security governance |
| ER-07 | Version drift | High | Central requirements and exact locks / Shared, consumers |
| ER-08 | Stale vulnerability approval reuse | Critical | Exact inventory and approval binding / security governance, providers |
| ER-09 | Development and release acceptance conflated | High | Four qualification layers / EA-DEV governance |
| ER-10 | Untested recovery capability | High | Demonstrated recovery exercises / Infrastructure |

## 10. Implementation increments

Execute independently useful, bounded PRs; apply the platform three-day review/disposition discipline. No single oversized integration PR and no dependency on completing all six increments before merging a correctly qualified increment. Security-sensitive changes require their own acceptance. Priorities are adopted; implementation dates depend on evidence availability and accountable planning.

| Increment | Priority / owner | Deliverable and exit criterion |
| --- | --- | --- |
| RES-01 | P0 / Shared | Recover authorised exact evidence; source-matrix tests pass without live baobab-dev access and without reduced verification. If bytes or trust evidence unavailable, affected gate remains blocked. |
| RES-02 | P0 / Shared | Separate engineering/provider gates; unrelated changes qualify independently while provider-sensitive changes remain fail-closed. Verify protected check routing and negative cases before activation. |
| RES-03 | P0 / Shared | Review #474 or its verified successor; downstream tests prove no ungoverned suppression, independent secret enforcement and strict evidence handling. |
| RES-04 | P1 / Shared and representative consumers | Provider-neutral schema/catalogue, native profiles and runtime verification; approved native/container providers meet same applicable requirements. |
| RES-05 | P1 / consumer owners | Start Shared, CP, IAM, Trade; then Infrastructure, remaining engines and estates. Exact-head CI, negative tests and documented repository-specific qualification. |
| RES-06 | P1 / Infrastructure | Authorised secondary distribution, protected archive and critical repository recovery; demonstrate recovery with primary source and registry unavailable. |

RES-01 and RES-02 are immediate priorities, followed by RES-03; later work may proceed independently where safe. RES-02 cannot activate a route that depends on unimplemented trust controls. Maintain a register of owner, exact scope, dependencies, evidence, next action and disposition; raise unresolved blockers rather than manufacture success.

## 11. Mandatory adversarial qualification

Implement applicable positive and negative tests in the relevant increment; record exact-head results. No case is claimed PASS by this ADR.

| Case | Expected outcome |
| --- | --- |
| Q01: baobab-dev returns 403 | Authorised verified snapshot succeeds; absent snapshot blocks affected gate |
| Q02: snapshot bytes altered | Denied |
| Q03: digest and bytes altered together | Separately protected trust anchor denies |
| Q04: wrong provider source commit | Denied |
| Q05: missing capability | Denied |
| Q06: unsupported tool version | Denied |
| Q07: native CI uses exact approved tools | Applicable engineering checks can qualify |
| Q08: native CI claims hosted Codespaces | Claim denied |
| Q09: primary registry unavailable | Authorised alternative succeeds only with full verification |
| Q10: secondary digest differs | Denied; no fallback on mismatch |
| Q11: untrusted builder signs otherwise valid artifact | Denied |
| Q12: expired/revoked evidence or unavailable required freshness information | Affected qualification denied |
| Q13: new kernel package inventory | Old inventory-specific CVE approval rejected |
| Q14: scanner crash or malformed evidence | Security check fails |
| Q15: secret detected with vulnerability exception active | Security check fails independently |
| Q16: PR changes its own trust policy without authorisation | Protected policy change rejected |
| Q17: unrelated application defect during provider outage | Applicable build/runtime test still fails |
| Q18: provider-sensitive diff disguised as ordinary change | Required higher-layer checks enforced |
| Q19: primary source and registry unavailable during recovery | Verified restore and execution, measured recovery evidence; otherwise blocked |
| Q20: incorrect source-only or manifest-accessibility claim of runtime acceptance | Claim denied |

## 12. Backlog and transition policy

Contract/documentation changes, correctness fixes and dependency updates may proceed through their independently satisfied applicable gates; immutable reusable workflow changes require verification of called workflow and execution. Codespaces v1.4.4 restoration is a bounded compatibility measure only with appropriate evidence. Signed v1.5.1 adoption requires exact provider and consumer evidence. Vulnerability delegation requires full security review. DEV-10 final acceptance remains held until complete applicable evidence.

Assessment-derived actions, subject to reinspection of current heads: #478 resolve source-matrix dependency and reassess; #477 fix MapLibre independently and resolve provider dependency; #474 prioritise independent security and downstream qualification; #469 reconcile Codespaces restoration; #467/#468 hold and assess supersession. Trade #252 demonstrates why failure classification must be case-specific. These are not merge authorisations or assertions of current PR status. No branch protections, workflows or PR dispositions change merely by accepting this ADR.

## 13. Alternatives and consequences

Retaining mandatory live checkout preserves a simple single-provider model but leaves the observed availability failure unresolved. Unrestricted native fallback improves availability superficially while losing trustworthy qualification; rejected. Duplicating baobab-dev creates a competing authority, duplicated maintenance and possible enforcement circumvention; rejected. Requiring both registries for every job adds another availability dependency; rejected. A provider-neutral contract, immutable independently trusted evidence and optional qualified execution/distribution paths preserve the architectural intent with bounded additional verification and recovery work; adopted.

Consequences include additional evidence lifecycle, trust-anchor custody, routing verification, profile compatibility tests and recovery exercises. Prefer existing mechanisms and minimal purpose-specific provisioning over custom orchestration. Independent custody reduces concentration but cannot eliminate all correlated external dependencies; track residual risks explicitly.

## 14. References and traceability

- Baobab Platform — Engineering Dependency Risk and Resilience Audit, 2 December 2026 (Platform Owner supplied assessment; representative evidence and limitations reproduced above).
- [ADR-SHARED-043](ADR-SHARED-043-Development-Provisioning-and-Environment-Approval-Boundaries.md), ADR-SHARED-041 and EA v2.3 / EA-DEV / EA-XB; applicable ADR-DEV10 decisions remain binding.
- [SLSA v1.2 artifact verification](https://slsa.dev/spec/v1.2/verifying-artifacts), [Sigstore container verification](https://docs.sigstore.dev/cosign/verifying/verify/), [Sigstore bundles](https://docs.sigstore.dev/about/bundle/), [OCI distribution specification](https://github.com/opencontainers/distribution-spec).
- [Amazon ECR replication](https://docs.aws.amazon.com/AmazonECR/latest/userguide/replication.html), [S3 Object Lock](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lock.html).

References guide implementation; no SLSA level, certification, backup readiness or operational acceptance is claimed.

**Architectural invariant:** one normative contract, multiple qualified execution providers, independently recoverable evidence, uncompromised security verification.
