# Organization deployment profiles

> [Development and restricted passed Helm tests. Production placement remains unverified.](../../VERIFICATION.md#deployment-profiles)

## Purpose

Compare three postures for one organization: development, production, and restricted. Each posture is a reviewed Helm values overlay on the [quickstart](../../quickstart/platform/) releases. The directory names are organization postures, not API values. `KamiwazaPlatform.spec.profile` admits only `Full`, so every overlay sets `Full`.

**Tags:** #operator #profiles #helm #availability

## Grounded design

Helm is the complete install interface (ADR-0066). The platform owner selects the platform shape in the platform release values. The administrator sets the ceiling in the operator release values. The operator refuses a platform that asks for more than administrator policy allows.

| File                                                                 | Release  | Content                                                  |
| -------------------------------------------------------------------- | -------- | -------------------------------------------------------- |
| [development/platform-values.yaml](development/platform-values.yaml) | platform | Small posture without the catalog or application workers |
| [production/platform-values.yaml](production/platform-values.yaml)   | platform | Catalog, three application workers, three-zone spread    |
| [restricted/platform-values.yaml](restricted/platform-values.yaml)   | platform | Same platform shape as development                       |
| [restricted/operator-values.yaml](restricted/operator-values.yaml)   | operator | Narrower policy: extension sandboxes off, no telemetry   |

## Comparison

| Control                     | Development                | Production                       | Restricted                 |
| --------------------------- | -------------------------- | -------------------------------- | -------------------------- |
| Metadata catalog            | disabled                   | enabled                          | disabled                   |
| Application compute workers | 0                          | 3                                | 0                          |
| Failure domains             | cluster defaults           | `topology.kubernetes.io/zone`    | cluster defaults           |
| Zone spread and disruption  | none                       | three zones, `maxUnavailable: 1` | none                       |
| External observability      | disabled                   | disabled in this example         | disabled by policy         |
| Extension sandboxes         | quickstart policy          | quickstart policy                | disabled by policy         |
| Deletion policy             | `RetainData`               | `RetainData`                     | `RetainData`               |
| Adoption and `DeleteAll`    | not permitted              | not permitted                    | not permitted              |
| Images                      | digest-pinned by the chart | digest-pinned by the chart       | digest-pinned by the chart |

`Restricted` shows fewer enabled capabilities and no external destination. It does not claim regulatory certification.

## Prerequisites

Use a disposable cluster with a dedicated manager watching only this exercise. Administrator policy affects **every watched namespace**. Do not use a shared manager. Reserve an exclusive change window through restoration. Start from the [quickstart](../../quickstart/platform/) with both releases Ready. Record each deployed revision, chart, complete values and platform UID outside the checkout.

Production needs three schedulable zones labelled `topology.kubernetes.io/zone` and capacity for the catalog and three workers. Verify the chosen policy permits only the changes in the comparison. If narrowing policy would strand existing workloads, stop.

## 1. Preview both releases

Set `NS=kamiwaza-examples`. Use the [installed release preview](../../lifecycle/configuration-changes/) in separate private shells for operator and platform. Keep both original `current.yaml` files for restoration. Set each `EXPECTED_REVISION` from its installation record and use its exact installed chart. Do not apply either change yet.

- For `TARGET=operator`, use `restricted/operator-values.yaml` only for restricted. Give changed policy a fresh `adminPolicy.revision` and record it. For development or production, use an empty overlay (`{}`) to verify the existing policy and skip the manager upgrade.
  Check the rendered policy, not just the Helm exit code. A disabled sandbox cannot retain `extensions.managedSandboxPackageDigests`. Stop if disabling it would strand a workload. The provider name alone does not enable a sandbox.
- For `TARGET=platform`, use the selected directory's `platform-values.yaml`. Review the resulting full values and manifest, including any retained settings. Reject unrelated changes or a mismatch with the comparison table.

## 2. Apply the reviewed changes

After approval, run the corresponding apply blocks from the preview guide in their original shells. Apply any administrator change first. Wait for its rollout and the recorded policy revision in platform status. Apply the platform change only if the reviewed intent differs. Development and restricted have identical platform overlays. Run the Helm test even when only the manager changed. Stop and repeat both previews on drift or failure. Keep the new revision numbers.

## 3. Verify

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS:?}" get kamiwazaplatform kamiwaza \
  -o custom-columns=PROFILE:.spec.profile,CATALOG:.spec.components.metadataCatalog.enabled,WORKERS:.spec.components.applicationAPI.compute.replicas,ZONES:.spec.availability.failureDomainKey,TELEMETRY:.spec.observability.mode,DELETION:.spec.deletionPolicy,POLICY:.status.adminPolicyRevision
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS:?}" get kamiwazaplatform kamiwaza \
  -o jsonpath='{range .status.conditions[*]}{.type}{"\t"}{.status}{"\t"}{.reason}{"\n"}{end}'
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS:?}" get deployments,statefulsets,poddisruptionbudgets \
  -l app.kubernetes.io/managed-by=kamiwaza-platform-operator
```

Pass criteria:

- The columns match the comparison table for the selected posture.
- `Ready=True` and `Blocked=False`.
- Production: `core-raycluster-worker` has 3 ready replicas, the catalog workloads exist, and the listed PodDisruptionBudgets carry `maxUnavailable: 1`. Map each Ready Pod's node to its zone using the [placement check](../../scheduling/multi-zone/#2-check-placement). Different node names do not prove different zones.
- Restricted: `status.adminPolicyRevision` matches the recorded policy revision.

## 4. Negative checks

Use a separate disposable platform for each refusal. Never place real data on it. Verify the administrator policy excludes the requested operation before testing. For each case, repeat the full platform preview against its current revision with **one** extra change in the overlay:

- `spec.domain: unapproved.example.invalid`
- `spec.storage.statefulClassName: unapproved-class`
- `spec.deletionPolicy: DeleteAll` (only with administrator denial already in force, never uninstall during this check)
- `spec.observability.mode: External` and `spec.observability.sinkRef.name: unapproved`
- `spec.adoption.mode: Preview`

An admission refusal is distinct from an operator refusal. If admitted, require a current-generation `Blocked=True` with the expected reason and no requested child. In the order above, the reasons are `DomainNotAllowed`, `StorageClassNotAllowed`, `OperationNotAllowed`, `ObservabilityModeNotAllowed` and `AdoptionNotAllowed`. On unexpected acceptance, stop and restore immediately. After each case restore the approved platform configuration as below and require the Helm test to pass.

## Promotion

Promotion means you review the complete destination overlay and repeat steps 1 and 2. Never patch a development object into production. Before you promote to production, review image digests, Secret readiness, storage topology, three-zone capacity, and Gateway attachment.

## Operator gaps

- **External telemetry depends on chart schema.** Older string-only `approvedSinks` schemas cannot express the manager's object entries. Use the [observability procedure](../../monitoring/platform-observability/) with a compatible chart. Restricted explicitly denies export.
- **No per-namespace profile ceiling.** Administrator policy is one global union for every watched namespace, and `spec.profile` admits only `Full`. The operator cannot enforce the restricted posture for one namespace while it permits the production posture in another. Use a separate operator release with its own policy for each posture that must be enforced.

## Cleanup

Restore the saved complete values, not the original quickstart files. Before each change compare both deployed revisions to the exercise record. Stop on drift and reconcile unrelated changes with the owner. For each changed release repeat the installed preview, replacing the `args` values pair with a single `-f` pointing to its saved pre-exercise values. Use a fresh policy revision for any restored administrator policy. Review the complete diff and use the same arguments for upgrade. Restore the administrator ceiling first if needed for the original platform, then restore the platform and require its original UID, current Ready condition and passing Helm test.

A change from production back to development disables the catalog. `RetainData` keeps its PVCs. Remove retained data only through an approved lifecycle procedure.
