# DEV-10 routing authority proposal

ADR-SHARED-047 RES-02. Proposed for independent review. Enforcement remains inactive. The current source-matrix and repository engineering checks continue to run.

## Publication and custody

The release approver reviews an immutable evaluator commit and policy digest together. Record the Shared repository ID, target branch, evaluator source and artifact digest, policy digest, approved GitHub App ID and installation, check context, approval reference, effective time, expiry and revocation source. Keep this record under independent change control outside the PR and the evaluator's own write authority. Unknown, expired, revoked or unverifiable authority blocks publication of a successful verdict. A file in Shared main is insufficient where main can be changed without independent control.

## Execution

Use a dedicated check issuer whose credentials are unavailable to consumer jobs. The issuer fetches the target repository ID, PR base and head from GitHub. It verifies the approved evaluator and policy before interpreting the diff. Treat PR objects as data. Never run PR scripts in the issuer. The issuer App is installed only for this repository. The short-lived installation token is restricted to Actions read, Checks write, Contents read, Metadata read and Pull Requests read. The App grant may retain the pre-provisioned Statuses write permission, but the issuer never requests or uses it. No Issues write, Workflows write, Administration write or Contents write permission is required; the issuer publishes Check Runs only and never modifies repository contents or workflows.

Generate the current immutable evaluator and digest map with `python3 -B scripts/dev10_qualification_issuer.py --print-approval-bundle`; this emits no credentials and must be run on the exact evaluator commit that the release approver reviews. The authority record's `approval_reference` must use the exact review URL form `https://github.com/baobab-platform/shared/pull/<PR>#pullrequestreview-<REVIEW_ID>`. The App private key is read from the repository Actions secret `DEV10_QUALIFICATION_APP_PRIVATE_KEY`; the issuer job does not attach that approval-registry Environment as a deployment environment, so qualification runs do not require a fresh human approval each time. App ID, installation ID and the authority JSON are repository Actions variables. The `dev10-qualification` GitHub Environment is the registry of authorised release approvers, not a per-PR deployment gate. It must list the independent release approver as a required reviewer. The evaluator separately rejects approval by the evaluator PR author. The authority record's `approver` must match that configured reviewer. Its `approval_reference` identifies the exact review on a merged Shared PR. Before issuing any result, the evaluator verifies that review through GitHub: the reviewer must be the configured user, must not be the evaluator PR author, must have approved the exact evaluator commit, and the review body must contain `RES-02-EVALUATOR-APPROVAL`, the exact `evaluator_commit`, and the exact `policy_sha256`. The review timestamp must fall within the authority's effective period. The merged PR and merge commit must be reachable from current protected `main`, and the current evaluator/workflow/test files must still match the approved digest bundle. A populated approver string or approval-reference field alone is not evidence of approval.

The approval review body must contain these exact lines (with the approved values):

```text
RES-02-EVALUATOR-APPROVAL
evaluator_commit: <40-character commit SHA>
policy_sha256: <64-character SHA-256>
```

The issuer does not require a new human approval for each PR qualification run. It is triggered automatically after the required Foundation, Canonical CI, DEV-10 and (where applicable) Experience workflows complete; a manual exact-PR dispatch remains available for controlled re-evaluation. The issuer re-reads the newest exact-base/head run for every required workflow and blocks if a newer run is pending, if the PR base moved, or if the PR head changed. An hourly protected sweep re-evaluates every open same-repository PR and reconciles its current base/head check. It changes an existing exact-head check to `BLOCKED` if the base is stale, required workflow evidence is missing, the authority expires, the approval is dismissed/superseded, or the approved bundle no longer matches. The dedicated App private key is held as a repository Actions secret and is only exposed to this workflow on protected `main`; the workflow does not use the approver registry as a deployment gate.

For `workflow_run` dispatch, the PR source head is taken from the event's associated `pull_requests[].head.sha` and rechecked against the live PR API. The workflow run's top-level `head_sha` is retained separately because GitHub may report a synthetic test-merge SHA there. Workflow-run discovery does not filter on that top-level SHA: it pages through pull-request runs and matches the associated PR number, exact base SHA/ref, source head SHA, repository, workflow path, event and attempt. Each job/check run is then bound to its workflow run's top-level SHA. All required workflow runs must share one tested commit SHA; the issuer Check Run is published on that tested SHA, while the receipt separately records the PR source head and base.

The evaluator records each consumed workflow run's ID, attempt, path, event, head SHA and terminal conclusion, plus every selected job/check-run ID and conclusion. Foundation, Canonical CI and applicable Experience workflow runs must conclude `success`. The DEV-10 workflow may conclude `failure` only when the source-matrix job itself failed or was skipped and the candidate aggregate matches the component-job outcomes; independent-regression and private-consumer results remain individually mandatory. This is the only intentional use of selected job results within a failed workflow run.

Provider acquisition is exempted only when the trusted workflow's exact checkout contract identifies `baobab-platform/baobab-dev`, the immutable provider ref and `.dev10-provider`, the checkout step is the failed second checkout, the matrix validator was skipped, and the job log independently contains GitHub's exact “Access to this repository has been disabled by GitHub staff” message with the matching HTTP 403 fatal line. The receipt records the checkout action SHA, provider ref, HTTP status and job-log SHA-256. If logs are unavailable or the failure signature/target/ref differs, the result is `BLOCKED`; if the validator ran and failed, the result is `FAIL`.

The protected workflow must execute from the exact current `main` commit, and its run identity must match the workflow path, repository, event and attempt. It verifies the dedicated App identity, live installation permissions and repository-scoped installation token before evaluating. The approval digest bundle covers the issuer, classifier, provider matrix checker, candidate aggregator and their tests; the DEV-10 R1 regression test; every file under `.github/workflows/`, `.github/actions/`, `.github/foundation-tests/`, `.baobab/` and `scripts/codespaces/`. These are the scripts and test harnesses consumed by the protected Foundation, source-matrix, independent-regression and private-consumer evidence jobs. Before consuming any PR check run, the evaluator compares the PR diff with that protected bundle; a PR that changes any workflow or local-action definition, or a protected evaluator/test input, receives `BLOCKED` and cannot use checks produced by its own modified workflow. Such changes require independent review and a fresh authority approval after merge. A checkout failure, incomplete history, ambiguous ancestry, missing policy or expired/revoked authority cannot remove an obligation.

Bind the receipt to the repository, PR, exact base, exact head, policy digest, evaluator digest and issuer. Re-evaluate whenever either commit or the protected policy changes. Before publishing to the head, re-read both refs and reject an obsolete result. For a merge queue, evaluate the actual merge group and its covered entries or keep the existing unconditional checks. Do not infer a merge-group success from one PR receipt.

## Required-check configuration and witnessed qualification

The effective rule must require the named check from the approved integration ID. Check names alone cannot establish the issuer. Verify effective rules for the target branch, strict update requirements, bypass actors and queue behaviour. Preserve applicable checks for build, tests, dependency and secret scans. Only independently verified provider evidence can discharge an applicable provider gate.

| Witness | Required observation |
| --- | --- |
| Candidate changes policy, classifier or workflow | Trusted evaluator retains higher-layer checks. Candidate output cannot produce the required issuer's verdict. |
| Same check name from a different issuer | Effective rule continues to block the merge. |
| Engineering-only candidate with a failing engineering job | Required outcome blocks. |
| Mixed or disguised change during provider outage | Missing provider evidence blocks. |
| Base movement, force-push, revocation or stale receipt | Prior success is unusable for the new decision. |
| Missing issuer, timeout, conflicting checks or unavailable trust policy | No successful required verdict. |

Capture actual check-run IDs, head/base SHAs, effective rules and merge refusal for these cases in a protected test target. Approval for activation is separate from approval of this proposal. Record the previous configuration and verify restoration of the unconditional gate before enabling enforcement. Do not remove an existing check while replacement behaviour is unverified.

GitHub documents the status check context and integration ID in its [repository rules API](https://docs.github.com/en/rest/repos/rules).
