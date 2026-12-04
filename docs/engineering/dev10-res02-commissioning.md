# RES-02 operational commissioning and enforcement

Status: implementation open; no live qualification or activation claimed.
Authority: ADR-SHARED-047, routing-authority specification, #494 and #475.

## C1 — Live credential custody
- [ ] Designate independent release approver and credential custodian; record service-owner acceptance of per-run environment approval latency.
- [ ] Harden metadata-only custody auditor and negative tests: verify repository/environment identity, exact main-only deployment policy (including custom branch/tag rules), authorised reviewer set, self-review prevention, disabled admin bypass, complete secret-name pagination and no same-name repository/organisation secret. Missing metadata is UNVERIFIED.
- [ ] Collect fresh non-secret witness using authorised administrative read access on exact reviewed revision. Never expose key or token; no relocation, rotation or permission expansion merely to pass audit.
- [ ] Verify live App 6035611 / installation 188482955 and repository scope; independently verify identifiers and least privilege before use.

## C2 — Authoritative App-issued check
- [ ] Review complete transitive evaluator/test/workflow dependency closure and approval bundle; verify live API permissions for release approval reads without broadening write access.
- [ ] Restore executable issuer in a separately reviewed manual-dispatch-only increment, restricted to protected main and dev10-qualification environment; no PR execution or automatic triggers.
- [ ] Obtain independent exact evaluator commit and policy digest approval under existing routing-authority protocol; retain authority outside evaluator write control.
- [ ] Witness actual protected deployment approval, exact run identity, short-lived scoped token, check publication and token revocation. Record App/check IDs, source/base/tested SHA, run/attempt IDs, policy digest and receipt. Do not publish secrets.
- [ ] Demonstrate wrong issuer, missing evidence, failed engineering job, modified protected input and provider-sensitive outage cannot produce success.

## C3 — Stale results and revocation
- [ ] Analyse GitHub check persistence and merge-time semantics, including same-head reruns, base movement, force push, policy expiry/revocation, dismissed review, issuer outage and queued environment approvals.
- [ ] Implement and test bounded reconciliation and invalidation. An hourly sweep alone is not proof of fail-closed merge-time freshness; if a prior green can remain usable during outage/revocation, hold mandatory activation and resolve the architecture.
- [ ] Witness actual merge refusal on a protected test target for stale/forged/conflicting/missing checks and revoked authority. Verify queue semantics if applicable. No untrusted PR scripts or credentials in consumer jobs.
- [ ] Only enable automatic triggers after independent qualification and explicit service-owner acceptance.

## C4 — Mandatory qualification enforcement
- [ ] Capture effective ruleset 28619121 and bypass actors; preserve strict update requirement and existing five checks.
- [ ] Demonstrate non-mandatory live observation and positive/negative protected-target cases; record evidence links and exact revisions.
- [ ] Obtain independent operational approval and separate Platform Owner activation decision. Add DEV-10 / Qualification Result bound to verified App integration ID, never the diagnostic candidate or ordinary Actions issuer.
- [ ] Read back effective rules, witness actual allowed/refused merges, verify rollback to previous five-check configuration; record deferred provider obligations in #475.
- [ ] Do not claim historical provider qualification while original source is inaccessible.

## Delivery boundary
Keep increments small. This draft starts with the commissioning acceptance register; it is not an executable issuer or proof of live custody. No repository settings, secrets, App grants or required checks are changed by this document. Split follow-up implementation if necessary; no blanket exception or premature activation. Record evidence and blockers per increment, with three-day disposition review.

## EA-DEV implementation register
- [x] Record initial source/governance checkpoint in the JSON register and synchronized generated Markdown view.
- [ ] Update DEV-10 and applicable DEV-14/15 dependencies at each independently verified C1–C4 milestone; preserve historical runtime dates, cases and receipts.
- [ ] Run `python3 scripts/ea_dev_register.py --check` and register regression tests on final head; no acceptance promotion without evidence.
