# Shared Codespaces v1.4.4 frontend compatibility baseline

**Status:** proposed temporary compatibility fallback. Exact image runtime and
supply-chain qualification remain blocked; this is not a hosted-Codespaces,
fleet or production baseline acceptance.

**Exact image:**

`ghcr.io/baobab-platform/baobab-dev:1.4.4-frontend@sha256:1b3165067912eacbca96b576efb67e0428850b1ff1a953aa9013127a01635371`

## Why this is a bounded rollback

Shared's current project contract is Node `24.21.0` (`.node-version`),
Node engine `>=24` and pnpm `11.24.0` (`packageManager`). The repository's
`package.json` is authoritative for the exact Turbo dependency, currently
`2.11.13`. The Shared `frontend` profile requires Node, pnpm, GitHub CLI
and Turbo; the profile catalogue's minimum provider release is `1.4.4`.
The v1.4.4 frontend digest is recorded in the Shared row of the
DEV-10 toolchain read-model snapshot at source commit
`ef683c9f77d149c28f4ff3bcc59ca9aa2a514d7a` (observed 2026-11-02), which
records Node 24.21.0 and pnpm 11.24.0 as effective consumer pins. That is a
historical source snapshot, not fresh image-runtime or hosted-Codespaces
evidence. ADR-SHARED-047 permits restoration to v1.4.4 only as a bounded
continuity measure with appropriate evidence; it explicitly rejects treating
an old publication as indefinite security approval.

The v1.5.1 GA publication has historical provider release evidence, but the
associated DEV-10 development-risk disposition expired on 2026-11-26. The
provider repository is now blocked by GitHub HTTP 403, so current source,
security inventory and revocation evidence cannot be refreshed. This PR does
not renew that risk disposition or certify v1.4.4 as safer. The v1.4.4 image's
current trusted publisher identity, source/provenance, SBOM and
vulnerability/secret-scan evidence have not been established in this PR.

The version change is intentionally limited to the Shared frontend profile.
It does not change the normative profile catalogue, Node/pnpm project pins,
other repository profiles, or any DEV-10/14/15 qualification gate.

## Compatibility matrix and evidence status

| Requirement | Shared declaration/source | Evidence in this PR |
| --- | --- | --- |
| Image identity | v1.4.4 frontend tag plus immutable digest above | Registry manifest inspection and digest pull only; no image code is executed |
| Node | `.node-version = 24.21.0`; `engines.node >=24` | Consumer requirement and historical source snapshot only; exact image Node binary is not verified |
| Corepack/pnpm | `packageManager = pnpm@11.24.0` | Consumer requirement and historical source snapshot only; exact image Corepack/pnpm is not verified |
| GitHub CLI | Profile capability `development.github_cli` | Required by the manifest; actual image command/version is not verified |
| Turbo | Profile capability `frontend_tooling.turbo`; exact root devDependency in `package.json` | Project dependency is pinned; actual image command/version is not verified |
| Prebuild | `updateContentCommand` runs the Codespaces Node tests | Source tests run on the pinned GitHub-hosted Node 24.21.0 runner, not inside the image |
| Post-create | `baobab-verify --contract` | Lifecycle declaration is source-tested; command presence/execution inside the image is not verified |
| Dependency bootstrap | `scripts/codespaces/bootstrap.mjs` uses exact Node/pnpm and frozen lock | Source-level negative tests only; bootstrap has not been run inside this image |
| Private package auth | User-level post-start npmrc uses an environment reference | Static configuration contains no token; user entitlement remains unqualified |

The registry workflow pulls and inspects the exact immutable image reference.
It does **not** execute the image. The exact Node/Corepack/pnpm/GitHub CLI/Turbo
and lifecycle checks requested by review remain blocked until the image's
publisher identity, source commit, workflow identity, provenance, SBOM and
current vulnerability/secret-scan evidence can be independently verified
under ADR-SHARED-047. Do not run an image with unverified trust evidence merely
to obtain compatibility output.

A digest match proves content identity relative to the pin; it does not prove
the publisher, source, builder, capabilities or security status. The source
Node tests prove the consumer declaration and lifecycle configuration, not
the image contents. This PR must not claim exact-image runtime compatibility
until the trusted-image gate is satisfied and the actual tools/lifecycle are
tested in a secret-free, isolated runner.

## Startup and credential boundary

- Prebuild runs credential-free source tests only.
- Grant Shared Codespaces access to the GHCR package. Image pull access is
  separate from permission to read the disabled provider source repository.
- Post-create runs local environment-contract validation only; it does not
  install dependencies or contact a private registry.
- Post-start configures a user-level npmrc reference to an approved environment
  variable. The token value is never written to the repository, container
  configuration, image or logs.
- The user runs `node scripts/codespaces/bootstrap.mjs` when dependencies
  are needed. It checks exact Node/pnpm versions, verifies exact private
  package releases when present, and installs the committed lockfile.
- Shared's `workspace:^` dependencies resolve from local `packages/*`;
  registry reads must not be fabricated to replace local workspace packages.

## Known limitations and evidence classification

- The `baobab-dev` source-matrix checkout remains `BLOCKED_EXTERNAL` while
  GitHub returns HTTP 403 for the staff-disabled provider repository. The
  validator is not executed. This is neither provider qualification nor a
  successful source-matrix result.
- No fresh interactive Codespaces creation has been independently observed
  for this PR. User image pull, user-scoped private package entitlement,
  backing-service interaction, teardown and rollback remain unqualified.
- The historical toolchain matrix is a read model, not provider authority or
  fresh runtime evidence.
- Node 26/pnpm 12 remain preferred future targets, not adopted requirements
  for this Shared profile. ADR-SHARED-047 requires compatibility qualification
  before mandatory adoption.

## Exit and upgrade conditions

This proposed fallback is not an open-ended downgrade and is not approved
for hosted use until the v1.4.4 image itself has current trusted provenance and
security evidence. Revisit it at the next independently reviewed baobab-dev
frontend release and before adopting any new Node/pnpm major/minor. A newer
baseline may replace it only when all of the following are available:

1. Exact provider source, capabilities and lock inventory for the image;
2. Trusted publisher identity, expected workflow/builder identity, immutable
   provenance, SBOM and current inventory-specific vulnerability/secret-scan
   evidence with valid freshness/revocation status;
3. The same exact-image Node/Corepack/pnpm/GitHub CLI/Turbo and contract
   lifecycle checks passing;
4. Consumer lockfile/runtime compatibility evidence;
5. A fresh hosted Codespaces smoke test covering image pull, startup, private
   package entitlement, lifecycle and teardown/rollback; and
6. Independent owner approval of the new image/profile and its effective
   minimum version.

Update the environment declaration, Dev Container pin, registry verification,
compatibility record and consumer references together. Do not silently change
the tag, digest, minimum version or toolchain. If a newer candidate is not
qualified, retain this explicit temporary baseline only after a fresh owner
review; do not infer qualification from provider availability or an old
successful publication.
