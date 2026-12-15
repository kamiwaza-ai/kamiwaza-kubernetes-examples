# Migration: from an installation with no transport policy to a hardened one

> See [Transport migration verification](../../VERIFICATION.md#transport-migration) for observed results and unverified steps.

**Scenario:** adopt the transport contract on a cluster that is already running, in three stages, without a flag day. Each stage is a values file for the operator release. Render it before you apply it, and go back to the previous values to reverse it.

**Tags:** #security #transport #migration #dual-topology #profiles

## The first thing to know: not adopting it changes nothing

An installation with no `adminPolicy.transport` section in the operator values reports no hop plane, emits no transport floor, and raises no platform transport identity. The absence of the section is the signal, and its absence means today's behaviour.

That is the property to preserve while you migrate. Every stage below is additive, and the way back is the previous operator values.

## Prerequisites

- The shared operator installation from the [quickstart](../../operator/quickstart/), with the platform in `kamiwaza-examples` and the domain `kamiwaza-examples.example.com`. Replace both in the stage files with your values.
- Your operator values file (`operator-values.local.yaml` in the quickstart). Each stage is applied on top of it.
- An administrator-owned control that protects pod-to-pod traffic in the platform namespace, such as a service mesh. Every stage declares the Ray internal hop as `MeshDelegated` and `AdminAttested`; see [Why stage 1 is more than one field](#why-stage-1-is-more-than-one-field).

## The three stages

| Stage                                                          | What it adds                                                             | Full profile | Regulated rule set |
| -------------------------------------------------------------- | ------------------------------------------------------------------------ | ------------ | ------------------ |
| [stage-1-encrypt-only.yaml](stage-1-encrypt-only.yaml)         | platform-issued authorities and the hops each Core workload needs        | accepted     | refused            |
| [stage-2-named-exceptions.yaml](stage-2-named-exceptions.yaml) | renewal policy, etcd mutual TLS, and one justified plaintext exception   | accepted     | refused            |
| [stage-3-regulated.yaml](stage-3-regulated.yaml)               | the plaintext exception fixed, key replacement, stated identity lifetime | accepted     | refused            |

`spec.profile` on the `KamiwazaPlatform` admits `Full` only in this release, so the operator enforces the Full column. The regulated column is what the operator's regulated rule set says about the same document. It is the target, not a selectable profile.

### Why stage 1 is more than one field

The operator raises a platform identity for every Core workload it terminates. It refuses a workload with `HopUnprotected` when no hop that workload carries names an accepted peer identity:

```text
no hop carried by core-api names an accepted workload identity: declare
verification.x509URISAN.accepted under transport.internal.hops
```

`transport.issuance.mode: PlatformIssued` alone loads, but the Core component then blocks on that refusal. Stage 1 therefore declares accepted identities on `CoreToDistributedCompute` and `CoreToRetrievalStreamer`, which covers every Core workload.

The Ray workers are the exception. They use many internal ports that no single listener can terminate, so the operator renders them with the mesh-delegated posture. While a worker is rendered, it accepts only `MeshDelegated` with `evidenceSource: AdminAttested` on `DistributedComputeInternal`:

```text
core-raycluster-worker carries Ray's multi-port internal transport, which only
the declared MeshDelegated posture can protect
```

PostgreSQL authenticates its clients with SCRAM. The operator refuses a client-certificate authentication type on `CoreToApplicationDatabase` and `InitializationJobToDatastore`, and it requires the same transport on both, because both reach `core-postgres:5432`.

### Stage 2 is where a real migration lives for a while

Stage 2 exists because `Plaintext` and `MeshDelegated` exist. A policy that could only express protected hops would push the unprotected ones out of the policy and out of status, where nobody counts them.

- A `Plaintext` hop requires an `exemption` with a justification of at least eight characters. The justification appears in status for as long as the exception is active. Give it an `expires` date so it cannot quietly become permanent.
- A `MeshDelegated` hop requires `evidenceSource: AdminAttested`. The platform reports it as attested, not observed, because no standard object can corroborate a mesh's protection.

The regulated rule set refuses the stage 2 document:

```text
regulated profiles refuse plaintext and private-address exceptions:
transport.internal.hops[6].transport: a regulated profile refuses plaintext
transport, and hop CoreToObjectStorage declares it (PlaintextDenied)
```

### Stage 3 fixes what the current operator lets you fix

The diff from stage 2: the plaintext hop is gone because the pinned object-storage version now terminates TLS, renewal replaces the key, and the identity lifetime and bundle limit are stated.

One exception stays. The Ray internal hop is still administrator-attested, so the regulated rule set refuses stage 3 too:

```text
regulated profiles require live conformance evidence:
transport.internal.hops[6].evidenceSource: a regulated profile requires live
conformance evidence, and hop DistributedComputeInternal is
administrator-attested only (HopUnprotected)
```

Every removed exception was removed because the thing it excused was fixed. Deleting the exceptions without fixing them yields a policy that loads and an installation that does not work.

## Rotation is part of migration, once

Stage 3 selects `expirationPolicy: ReplaceKey`, which is the three-phase protocol: trust the new anchor, issue under it, then drop the retired anchor only once every consumer is proven to be on the new generation. Phase 3 is never run on a timer. See [../rotation-drain/](../rotation-drain/) for the mechanics and the drain arithmetic.

Rotation is not revocation. An identity issued under the retiring authority stays valid until that anchor is dropped.

## Steps

Run these steps once per stage, in order. Keep the previous stage's values file until the next stage is Ready.

```bash
export CHART_REPOSITORY=oci://registry.example.com/kamiwaza   # as in the quickstart
export STAGE=stage-1-encrypt-only.yaml
export REVISION=examples-transport-stage1-r1                  # a new value for every apply

# 1. Render the operator release with the stage on top of your values. The
#    chart refuses a schema error, and the rendered policy ConfigMap name
#    changes with its content.
helm template kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  --namespace kamiwaza-examples-system \
  --values operator-values.local.yaml \
  --values "security/migration/${STAGE}" \
  --set adminPolicy.revision="${REVISION}" \
  --show-only templates/admin-policy.yaml

# 2. Apply it. The manager restarts on the new immutable policy ConfigMap.
helm upgrade kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  --namespace kamiwaza-examples-system \
  --values operator-values.local.yaml \
  --values "security/migration/${STAGE}" \
  --set adminPolicy.revision="${REVISION}" \
  --rollback-on-failure --timeout=10m
kubectl -n kamiwaza-examples-system rollout status deployment/kamiwaza-platform-operator --timeout=5m

# 3. Confirm which policy revision is in force, so what you read is what you
#    applied.
kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{.status.adminPolicyRevision}{"\n"}'

# 4. Watch the components converge.
kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{range .status.components[*]}{.name}{"\t"}{.state}{"\t"}{.reason}{"\n"}{end}'
helm test kamiwaza --namespace kamiwaza-examples --timeout 35m

# 5. Read every hop and every advisory. This is the migration backlog: each
#    attested or exempted line is either a fix or a decision.
kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{range .status.capabilities[*]}{.name}{"\t"}{.allowed}{"\t"}{.source}{"\t"}{.reason}{"\n"}{end}'
kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{range .status.advisories[*]}{.capability}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'
```

Expect `HopAttestedOnly` for `DistributedComputeInternal` in every stage, and `PlaintextExceptionActive` for `CoreToObjectStorage` in stage 2. They are advisories, not failures: they are how the exceptions stay counted.

## Verification

- Step 3 prints the revision you set.
- Step 4 shows the `trust` and `core` components `Ready`, and `helm test` passes.
- The workloads carry the transport reload annotation:

  ```bash
  kubectl -n kamiwaza-examples get deployment core-api \
    -o jsonpath='{.spec.template.metadata.annotations.transport\.kamiwaza\.ai/reload-class}{"\n"}'
  ```

  Expect `Rollout`.

- The trust bundle names the policy revision:

  ```bash
  kubectl -n kamiwaza-examples get configmap kamiwaza-trust-bundle \
    -o jsonpath='{.metadata.labels.transport\.kamiwaza\.ai/policy-revision}{"\n"}'
  ```

## Rollback and cleanup

Run step 2 again with the previous stage file, or with no stage file to remove the transport section. Set a new `REVISION` each time.

## The namespace axis

The namespace-scope axis is separate and is in [../../operator/transport-scopes/](../../operator/transport-scopes/).

## Files

| File                                                           | Purpose                                                              |
| -------------------------------------------------------------- | -------------------------------------------------------------------- |
| [stage-1-encrypt-only.yaml](stage-1-encrypt-only.yaml)         | the smallest policy the operator raises: identities on the Core hops |
| [stage-2-named-exceptions.yaml](stage-2-named-exceptions.yaml) | every used hop named, with one justified exemption and one attested  |
| [stage-3-regulated.yaml](stage-3-regulated.yaml)               | the plaintext exemption fixed rather than deleted                    |

## How this example was validated

Each stage was rendered with `helm template` of the operator chart, on top of the quickstart `operator-values.yaml`. The rendered policy document was then loaded with the operator's own loader, `adminpolicy.LoadPolicy`, which applies the Full rules. The regulated column comes from `Policy.ValidateCrossReferences` with the regulated profile. The runtime column comes from the Core and data reconcilers' own checks (`identityRequest` per Core workload, and `validateNativeTransport`), called with the loaded policy.

| File                            | Full load | Regulated rules                                           | Core and data runtime checks |
| ------------------------------- | --------- | --------------------------------------------------------- | ---------------------------- |
| `stage-1-encrypt-only.yaml`     | accepted  | refused, `HopUnprotected` on `DistributedComputeInternal` | no refusal                   |
| `stage-2-named-exceptions.yaml` | accepted  | refused, `PlaintextDenied` on `CoreToObjectStorage`       | no refusal                   |
| `stage-3-regulated.yaml`        | accepted  | refused, `HopUnprotected` on `DistributedComputeInternal` | no refusal                   |

The same runtime checks refuse `transport.issuance.mode: PlatformIssued` alone with `HopUnprotected` on `core-api`, `core-raycluster-head`, `core-raycluster-worker`, and `core-retrieval-streamer`. That result is why stage 1 declares hops.
