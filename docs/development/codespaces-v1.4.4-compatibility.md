# Shared Codespaces v1.4.4 frontend compatibility baseline

**Status:** temporary developer-continuity baseline; not hosted-Codespaces,
fleet or production qualification.

**Exact image:**

`ghcr.io/baobab-platform/baobab-dev:1.4.4-frontend@sha256:1b3165067912eacbca96b576efb67e0428850b1ff1a953aa9013127a01635371`

## Why this is a bounded rollback

Shared's current project contract is Node `24.21.0` (`.node-version`),
Node engine `>=24`, pnpm `11.24.0` (`packageManager`), and Turbo
`2.11.10`. The Shared `frontend` profile requires Node, pnpm, GitHub CLI
and Turbo; the profile catalogue's minimum provider release is `1.4.4`.
The v1.4.4 frontend digest is the previously published image recorded in the
Shared row of the DEV-10 toolchain read-model snapshot (observed 2026-11-02);
that historical record is not fresh runtime evidence. ADR-SHARED-047 permits
restoration to v1.4.4 only
as a bounded continuity measure with appropriate evidence; it does not treat
an old publication as indefinite security approval. The v1.5.1 candidate is
not promoted here because its exact provider and consumer evidence has not
been independently re-established while the provider source repository
remains inaccessible.

The version change is intentionally limited to the Shared frontend profile.
It does not change the normative profile catalogue, Node/pnpm project pins,
other repository profiles, or any DEV-10/14/15 qualification gate.

## Compatibility matrix and exact-image assertions

| Requirement | Shared declaration/source | Exact-image CI assertion |
| --- | --- | --- |
| Image identity | v1.4.4 frontend tag plus immutable digest above | Pull exact digest; inspect manifest and run container |
| Node | `.node-version = 24.21.0`; `engines.node >=24` | `node --version == v24.21.0`; bootstrap enforces the repository pin |
| Corepack/pnpm | `packageManager = pnpm@11.24.0` | `corepack pnpm --version` and `pnpm --version` both equal `11.24.0` |
| GitHub CLI | Profile capability `development.github_cli` | `gh` must exist and `gh --version` is recorded; Shared does not declare a separate exact gh version |
| Turbo | Profile capability `frontend_tooling.turbo`; root devDependency `2.11.10` | Image `turbo` command must exist; after frozen bootstrap, `pnpm exec turbo --version` must equal `2.11.10` |
| Prebuild | `updateContentCommand` runs the Codespaces Node tests | The same test suite runs inside the exact image without credentials |
| Post-create | `baobab-verify --contract` | Exact image must execute the contract check against the mounted repository |
| Dependency bootstrap | `scripts/codespaces/bootstrap.mjs` uses exact Node/pnpm and frozen lock | CI runs it without a token; workspace-local private packages must resolve locally |
| Private package auth | User-level post-start npmrc uses an environment reference | No registry token is passed to the image-validation container or stored in repository/image config |

The CI workflow is the compatibility evidence for the exact image contents.
A registry manifest inspection alone proves only that the digest is
retrievable. The compatibility job must fail if any required command is
missing, any exact Node/pnpm version differs, the contract check fails, the
frozen install fails, or the project Turbo version differs. It records the
GitHub CLI and image Turbo versions without inventing a version constraint
that Shared has not declared.

The CI container test does not establish a Codespaces service image pull,
host integration, the user's private package entitlement, forwarded services,
or the complete user-session lifecycle.

## Startup and credential boundary

- Prebuild runs credential-free source tests only.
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

This pin is not an open-ended downgrade. Revisit it at the next independently
reviewed baobab-dev frontend release and before adopting any new Node/pnpm
major/minor. A newer baseline may replace it only when all of the following
are available:

1. Exact provider source, capabilities and lock inventory for the image;
2. Immutable image digest, trusted provenance/signature and applicable
   vulnerability/secret-scan evidence;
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
