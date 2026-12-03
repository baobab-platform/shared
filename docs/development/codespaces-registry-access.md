# Baobab Shared Contracts: secure Codespaces environment

Shared temporarily restores the previously published
[baobab-dev v1.4.4 release](https://github.com/baobab-platform/baobab-dev/releases/tag/v1.4.4)
using the exact **frontend** profile image:

`ghcr.io/baobab-platform/baobab-dev:1.4.4-frontend@sha256:1b3165067912eacbca96b576efb67e0428850b1ff1a953aa9013127a01635371`

This is a bounded developer-continuity baseline, not provider release
qualification, a fresh hosted-Codespaces acceptance, fleet migration or
production security approval. The compatibility evidence and exit conditions
are recorded in
[Codespaces v1.4.4 compatibility](codespaces-v1.4.4-compatibility.md).

## Package access and lifecycle

Before creating a Codespace, an organisation package owner must add
`baobab-platform/shared` to **Manage Codespaces access** for the GHCR
`baobab-dev` package (or verify inherited access). **Manage Actions access**
is separate and is required for this repository's workflow to authenticate
to GHCR. The Dev Container does not ask for access to the disabled
`baobab-dev` source repository. Grant image pull access to Shared in the
package settings, following [GitHub's private registry guidance](https://docs.github.com/en/codespaces/reference/allowing-your-codespace-to-access-a-private-registry).

The Dev Container lifecycle is deliberately separated:

1. **Prebuild:** `updateContentCommand` runs the credential-free Node
   contract tests. It does not install packages or configure registry auth.
2. **Post-create:** `baobab-verify --contract` performs local, non-secret
   environment-contract validation. It does not install dependencies.
3. **Post-start:** `scripts/codespaces/private-npm.mjs` configures only a
   literal environment-variable reference in the user's npmrc. It never
   writes the token value to the repository, image, command line or logs.
4. **Dependency bootstrap:** run `node scripts/codespaces/bootstrap.mjs`
   when package installation is required. It verifies exact Node/pnpm
   versions, checks exact private package versions where present, and runs
   `pnpm install --frozen-lockfile`. External private packages require a
   repository-approved `GITHUB_TOKEN` or restricted Codespaces secret
   `BAOBAB_PACKAGES_READ_TOKEN` with `read:packages` and required
   organisation SSO authorisation.

Shared is the canonical local publisher. Internal `workspace:^`
dependencies must resolve from local `packages/*`; registry probes must not
replace local workspace resolution. Publisher release credentials must never
be injected into interactive Codespaces, and no publication occurs on
startup.

## Verification boundary

The Codespaces Registry workflow pulls and inspects the exact immutable
digest and runs source-level contract tests on the hosted runner. It does not
execute the image: current publisher identity, source/provenance, SBOM and
inventory-specific vulnerability/secret-scan evidence have not been
independently verified under ADR-SHARED-047. Therefore the actual image's
Node/Corepack/pnpm, GitHub CLI, Turbo and lifecycle compatibility remain
blocked; do not infer them from the digest or project manifest. A trusted
image-runtime test is required before hosted use.

A fresh hosted Codespaces creation, private package access under the user's
entitlement, backing-service interaction and teardown/rollback remain
separate operational evidence. Do not claim those from an Actions image pull.
Never make packages public, enable TLS bypass, or weaken pinned
lockfile/version checks to make the image load.
