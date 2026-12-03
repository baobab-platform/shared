# Prospective development provider baseline decisions

Use this procedure under ADR-SHARED-047 when the approved provider identity, source or inventory changes. Shared owns the normative profile. The provider supplies its release evidence. Security governance decides residual risk on an exact inventory. Infrastructure provides the independent custody reference. An accepted decision is scoped to its consumer, workload, platform and qualification layer.

## Intake and comparison

Open a new decision against the proposed immutable subject. Record the predecessor decision and the historical obligation separately. Identify the normative profile digest, provider repository and exact source commit, original configuration paths and SHA-256 values, released artifact index, platform manifest digests, authoritative capabilities and inventory for each platform. Retain exact release workflow, builder identity and attestation verification material. For native execution record the provisioner, upstream distributions and exact hashes in place of the OCI subject.

Compare the new baseline with the previously approved requirements. Explain each tool, capability, platform, source and inventory difference. Bind each current security result to its subject, inventory, scanner/database version and time. Carry forward a risk disposition only if its governing exact scope and expiry still apply. A replacement kernel package needs a new applicability assessment. Verify consumer locks and runtime readback for each claimed execution layer.

## Approval, publication and withdrawal

1. The provider proposes the record. Independent reviewers check observed content, current revocation information, evidence freshness, consumer compatibility and custody. Record reviewer identities and decision on the exact decision bytes or immutable reviewed commit.
2. The accountable approval identifies allowed subjects, consumer/workload/platform, permitted evidence class, effective period, revocation source, protected policy version and recovery custodian. Sign or anchor those bytes under existing protected decision authority. An attached checksum produced by the submitting branch is insufficient.
3. Publish the approved selection separately from the evidence package. An execution verifier must retrieve that protected selection, verify its signature or independent digest, check current applicability and revocation, then compare actual provider identity and evidence. Until that verifier and its custody are qualified, consumers retain their existing selections.
4. On expiry, revocation, unavailable required freshness information, custody failure or identity mismatch, block affected use. Reversion requires a still-valid independently authorised prior selection and fresh applicable security evidence. Retain both historical decisions and all receipts.

## First candidate

The signed v1.5.1 GA index is `sha256:faf9022ef06288767651a0ec1071d5199bc2b645f2cf7ada50477774dd297eed`. The provider source is `13493b24d6af1a9e7bddf7df9be555d1c06a635d`; the attested publication reference is `refs/tags/v1.5.1-rc.2`. Verification is recorded in [Shared #486](https://github.com/baobab-platform/shared/pull/486). Its lock digest differs from the historical one and its inspected filesystems lacked the authoritative capabilities file. The candidate therefore remains unselected. Obtain the original authoritative capability declaration, protected scoped approval, archive reference and fresh security evidence before proposing activation. Historical `eb9fb92f` remains a separate obligation in [#475](https://github.com/baobab-platform/shared/issues/475).
