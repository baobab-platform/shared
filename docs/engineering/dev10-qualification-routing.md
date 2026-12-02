# DEV-10 qualification routing

[ADR-SHARED-047](../adr/ADR-SHARED-047-Development-Environment-Provider-Independence-Supply-Chain-Trust-and-Engineering-Continuity.md)
requires separate repository engineering and provider qualification decisions.
This RES-02 increment evaluates proposed applicability without controlling
GitHub checks. It exercises a narrow initial scope backed by the existing
Experience Foundations build, lint and unit tests for `experience-charts`.

Run the classifier from reviewed code against a local Shared repository with
complete Git history and the exact target and candidate commits:

```sh
python3 -B scripts/dev10_gate_routing.py --repository "$SHARED_CLONE" \
  --base "$BASE_SHA" --head "$HEAD_SHA"
```

The output binds the proposed routing to policy version, base, candidate head,
merge base, and each changed path. Only ordinary modifications to either
existing chart implementation or unit-test file can produce
`CANDIDATE_NOT_APPLICABLE` for provider qualification. Mixed changes, provider
changes, unclassified paths, additions, renames, mode changes, empty diffs and
heads behind the exact base keep provider qualification required. An invalid
Git input aborts evaluation. Every case retains the repository engineering
obligation. A candidate classification still requires review of the actual
change and affected dependencies, and evidence that the applicable engineering
checks passed.

The existing source matrix, private-consumer execution, security and required
checks retain their current routing. Before activation, Shared and Security
must review the policy and the check issuer against the effective GitHub
rulesets. The enforced check must use reviewed classifier code and protected
policy, with the exact PR or merge-queue inputs taken from trusted GitHub
metadata. Evidence from the real protected route must show that an ordinary
engineering failure still blocks, a mixed or disguised change needs provider
checks, and unavailable or failed mandatory evidence remains a blocking
outcome. RES-01's production evidence route remains a prerequisite wherever
RES-02 depends on it. DEV-10 programme acceptance remains a separate decision.

The read-only `DEV-10 routing observation` workflow exercises this classifier
against GitHub's exact base and head on same-repository pull requests. Its
artifact is a `SHADOW_ONLY` receipt. This workflow uses the candidate's code
so the receipt is useful for review and testing. It cannot serve as a protected
routing decision. Keep existing required checks in force and use a reviewed
classifier from a trusted ref for any eventual enforced route.
