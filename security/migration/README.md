# Migration: from an installation with no transport policy to a hardened one

> [All three stages ran in order on a live Kind platform under continuous traffic. No stage transition failed a request.](../../VERIFICATION.md#transport-migration)

**Scenario:** adopt the transport contract on a cluster that is already running, in three stages, without a flag day. Each stage is a values file for the operator release. Render it before you apply it, and go back to the previous values to reverse it.

**Tags:** #security #transport #migration #dual-topology #profiles

## The first thing to know: not adopting it changes nothing

An installation with no `adminPolicy.transport` section in the operator values reports no hop plane, emits no transport floor, and raises no platform transport identity. The absence of the section is the signal, and its absence means today's behaviour.

That is the property to preserve while you migrate. Every stage below is additive, and the way back is the previous operator values.

## Prerequisites

- The shared operator installation from the [quickstart](../../operator/quickstart/), with the platform in `kamiwaza-examples` and the domain `kamiwaza-examples.example.com`. Replace both in the stage files with your values.
- The installed operator chart package, complete current values and a recorded deployed revision for each stage.

## The three stages

| Stage                                                          | What it adds                                                             | Full profile | Regulated rule set |
| -------------------------------------------------------------- | ------------------------------------------------------------------------ | ------------ | ------------------ |
| [stage-1-encrypt-only.yaml](stage-1-encrypt-only.yaml)         | platform-issued authorities and the hops each Core workload needs        | accepted     | accepted           |
| [stage-2-named-exceptions.yaml](stage-2-named-exceptions.yaml) | renewal policy, etcd mutual TLS, and one justified plaintext exception   | accepted     | refused            |
| [stage-3-regulated.yaml](stage-3-regulated.yaml)               | the plaintext exception fixed, key replacement, stated identity lifetime | accepted     | accepted           |

`spec.profile` on the `KamiwazaPlatform` admits `Full` only in this release, so the operator enforces the Full column. The regulated column is what the operator's regulated rule set says about the same document. It is the target, not a selectable profile.

### Why stage 1 is more than one field

The relationship store serves its protected listener with a platform-issued workload identity. Without `transport.issuance.platformIssued.workloadIdentity`, the operator refuses the store, and every component that depends on it:

```text
relationship store protected listener has no workload identity to serve TLS
```

Every stage therefore declares the workload identity source.

The operator raises a platform identity for every Core workload it terminates. It refuses a workload with `HopUnprotected` when no hop that workload carries names an accepted peer identity:

```text
no hop carried by core-api names an accepted workload identity: declare
verification.x509URISAN.accepted under transport.internal.hops
```

`transport.issuance.mode: PlatformIssued` with only a workload identity source loads, but the Core component then blocks on that refusal. Stage 1 therefore declares accepted identities on `CoreToDistributedCompute` and `CoreToRetrievalStreamer`, which covers every Core workload.

None of the stages declares the Ray internal hop, `DistributedComputeInternal`, so none needs a service mesh. The Ray head still runs; the worker group renders with zero replicas, raises no identity and carries no traffic. This is the Envoy-only installation: the operator edge and the operator's own workload identities protect every hop the platform terminates.

Envoy-only means no Ray worker replicas. The workers use many internal ports that no single listener can terminate, so the operator protects them only with the mesh-delegated posture. If a worker is rendered with `replicas` above zero and the policy declares no `MeshDelegated` hop with `evidenceSource: AdminAttested` on `DistributedComputeInternal`, the operator refuses it with `HopUnprotected`:

```text
core-raycluster-worker carries Ray's multi-port internal transport, which only
the declared MeshDelegated posture can protect
```

None of the stages declares the metadata catalog hops either. With `defaultTransport: PlatformTLS`, an enabled metadata catalog is refused, because the catalog provider exposes only a plaintext listener:

```text
Core to catalog requests native PlatformTLS, but this provider exposes only a
plaintext listener; select ProxyTerminated or replace the provider
```

Disable the catalog for the migration, or declare `CoreToCatalog` and `CatalogInternal` with a transport the provider supports. The live run disabled it.

PostgreSQL authenticates its clients with SCRAM. The operator refuses a client-certificate authentication type on `CoreToApplicationDatabase` and `InitializationJobToDatastore`, and it requires the same transport on both, because both reach `core-postgres:5432`.

### Stage 2 is where a real migration lives for a while

Stage 2 exists because `Plaintext` exists. A policy that could only express protected hops would push the unprotected ones out of the policy and out of status, where nobody counts them.

A `Plaintext` hop requires an `exemption` with a justification of at least eight characters. The justification appears in status for as long as the exception is active. Give it an `expires` date so it cannot quietly become permanent.

The regulated rule set refuses the stage 2 document:

```text
regulated profiles refuse plaintext and private-address exceptions:
transport.internal.hops[5].transport: a regulated profile refuses plaintext
transport, and hop CoreToObjectStorage declares it (PlaintextDenied)
```

### Stage 3 fixes what the current operator lets you fix

The diff from stage 2: the plaintext exception is gone, renewal replaces the key, and the identity lifetime and bundle limit are stated.

No exception stays, so the regulated rule set accepts stage 3. Declaring `PlatformTLS` on `CoreToObjectStorage` does not make the operator terminate it. The operator does not serve TLS for the pinned object store, so the live platform reports `HopUnprotected` for that hop in stage 3, as it did in stage 1. Treat that advisory as open until the object store terminates TLS itself. A site that adds Ray workers must also add the `MeshDelegated` hop, and the regulated rule set refuses that hop because a mesh is attested, not observed.

Every removed exception was removed because the thing it excused was fixed. Deleting the exceptions without fixing them yields a policy that loads and an installation that does not work.

## Rotation is part of migration, once

Stage 3 selects `expirationPolicy: ReplaceKey`, which is the three-phase protocol: trust the new anchor, issue under it, then drop the retired anchor only once every consumer is proven to be on the new generation. Phase 3 is never run on a timer. See [../rotation-drain/](../rotation-drain/) for the mechanics and the drain arithmetic.

Rotation is not revocation. An identity issued under the retiring authority stays valid until that anchor is dropped.

## Steps

Run these steps once per stage, in order. Keep the previous stage's values file until the next stage is Ready.

1. Prepare a private overlay for the selected stage against the complete current operator release. The stage files are examples, not replacement lists. Preserve unrelated namespaces, authorities, hops, pins and pull Secrets. Choose a new `adminPolicy.revision` and explicitly remove only approved obsolete exceptions.
2. Set `TARGET=operator`. Follow [preview the change](../../operations/apply-overrides-reinstall/#1-preview-the-change) and [apply an administrator policy change](../../operations/apply-overrides-reinstall/#3-apply-an-administrator-policy-change). Use the exact installed chart, inspect the entire release diff and stop on revision drift. Repeat from current values for **each** stage.

```bash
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

Expect `PlaintextExceptionActive` for `CoreToObjectStorage` in stage 2. In every stage, expect `HopUnprotected` advisories for the hops the operator does not terminate: `EdgeToBackend`, `CoreToRetrievalStreamer`, `CoreToExtension`, `ExtensionToCore` and `ExtensionToSandbox`, plus `CoreToObjectStorage` outside stage 2. `DistributedComputeInternal`, `CoreToCatalog`, `CatalogInternal` and `CoreToServedModel` report source `Exempt` with `TransportReady`. These are advisories, not failures: they are how the unprotected hops and exceptions stay counted.

`CoreToKeyValueStore` names `clientIdentityRef: core-client` in stages 2 and 3. The operator validates that reference when it loads the policy, but etcd always uses the platform-issued `core-etcd-client-tls` certificate, and nothing issues `kamiwaza-core-client`. The field has no runtime effect on this hop.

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
    -o jsonpath='{.metadata.annotations.transport\.kamiwaza\.ai/policy-revision}{"\n"}'
  ```

## Rollback and cleanup

Reconcile the previous transport settings with current values, preserving all other changes. Omitting a stage file does not remove an installed policy. Review the reversal through steps 1 and 2 with a new policy revision.

## The namespace axis

The namespace-scope axis is separate and is in [../../operator/transport-scopes/](../../operator/transport-scopes/).

## Files

| File                                                           | Purpose                                                              |
| -------------------------------------------------------------- | -------------------------------------------------------------------- |
| [stage-1-encrypt-only.yaml](stage-1-encrypt-only.yaml)         | the smallest policy the operator raises: identities on the Core hops |
| [stage-2-named-exceptions.yaml](stage-2-named-exceptions.yaml) | every used hop named, with one justified exemption and one attested  |
| [stage-3-regulated.yaml](stage-3-regulated.yaml)               | the plaintext exemption fixed rather than deleted                    |

## How this example was validated

### Live transition

The three stages were applied in order to one running platform on Kind, each as a private overlay of the complete current operator values with a new policy revision. A client in the cluster sent authenticated requests through the Envoy edge for the whole run.

| Stage | Result                                                                                                                                                                                                                                                                                                                                                            |
| ----- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1     | Ready. Without the workload identity source, the relationship store and everything depending on it were refused with `HopUnprotected`, and an enabled catalog was refused with `HopUnprotected`.                                                                                                                                                                  |
| 2     | First attempt: probes 7,455 of 7,455 succeeded, but the Core task worker restarted repeatedly and the platform never became Ready. It connected to the Ray head by the short Service name, which the head certificate does not name. With the corrected manager, stage 2 became Ready with every Deployment and StatefulSet available and no task worker restart. |
| 3     | Ready about 2.5 minutes after apply. Probes 792 of 792 succeeded. `helm test` passed. `core-api` reported reload class `Rollout`, and the trust bundle named the stage 3 policy revision.                                                                                                                                                                         |

The manager roll that carried the task worker correction briefly reapplied pre-migration values, through an error in the lab script. The resulting Keycloak restart caused the only failed probes of the run, 171 of 1,322, before stage 2 was reapplied. No stage transition caused a failed request.

### Offline load

Each stage was rendered with `helm template` of the operator chart, on top of the quickstart `operator-values.yaml`. The rendered policy document was then loaded with the operator's own loader, `adminpolicy.LoadPolicy`, which applies the Full rules. The regulated column comes from `Policy.ValidateCrossReferences` with the regulated profile. The runtime column comes from the Core and data reconcilers' own checks (`identityRequest` per Core workload, and `validateNativeTransport`), called with the loaded policy.

| File                            | Full load | Regulated rules                                     | Core and data runtime checks |
| ------------------------------- | --------- | --------------------------------------------------- | ---------------------------- |
| `stage-1-encrypt-only.yaml`     | accepted  | accepted                                            | no refusal                   |
| `stage-2-named-exceptions.yaml` | accepted  | refused, `PlaintextDenied` on `CoreToObjectStorage` | no refusal                   |
| `stage-3-regulated.yaml`        | accepted  | accepted                                            | no refusal                   |

The same runtime checks refuse `transport.issuance.mode: PlatformIssued` alone with `HopUnprotected` on `core-api`, `core-raycluster-head`, `core-raycluster-worker`, and `core-retrieval-streamer`. That result is why stage 1 declares hops.
