# Controlled platform upgrade

Request the exact supported forward upgrade and observe preflight, versioned
Jobs, and staged convergence.

**Tags:** #operator #upgrade #migration #day2

The current operator release converges to `1.3.0`. It supports a `1.1.0`
source only at revision `0bd9c641fbf990e347dc7b875db7b5425aa51ec7` and the
source-controller state published in `dist/compatibility.json`. A `1.2.0`
source with active KubeRay `1.6.2` is blocked. No pair has a reviewed reverse
migration, so no rollback of `spec.version` across a datastore migration is
supported.

The commands use `kamiwaza-examples` for an isolated rehearsal. Replace it only
after selecting and recording the reviewed production namespace.

## Prerequisites

- The three Helm releases from the [quickstart](../quickstart/), with the
  values files copied to `operator-values.local.yaml` and
  `platform-values.local.yaml`.
- [Adoption](../adoption/) of the supported source is complete, or the source
  installation already satisfies the published ownership contract.
- A current backup exists outside the cluster, including recovery credentials.
- The maintenance window covers the forward-only migration boundary.

An available image tag is not upgrade evidence. Use only the source and target
edge and the migration digest in the installed release compatibility artifact.

## 1. Review compatibility and live state

```bash
cat "${OPERATOR_RELEASE_DIR}/dist/compatibility.json"
kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o custom-columns=DESIRED:.spec.version,CURRENT:.status.currentVersion,TRANSITION:.status.activeTransition.type
kubectl -n kamiwaza-examples get deployment extension-operator kuberay-operator \
  --ignore-not-found
```

The exact source revision, the legacy extension-controller handoff, and the
KubeRay tombstone state must match the published edge.

## 2. Upgrade the operator release

The operator release carries the CRDs. Upgrade it first, so Helm validates the
platform values against the schema the new manager serves. The overlay
[operator-values.yaml](operator-values.yaml) sets a new policy revision and
approves the forward-only target `1.3.0`. Pass it after the complete quickstart
operator values:

```bash
helm upgrade kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  --version "${CHART_VERSION}" \
  --namespace kamiwaza-examples-system \
  --values ../quickstart/operator-values.local.yaml \
  --values operator-values.yaml \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]' \
  --rollback-on-failure \
  --timeout=10m
```

The [chart upgrade](../chart-upgrades/) workflow describes the review steps
for this release. Do not use a tenant resource to widen this policy.

## 3. Request the upgrade

Request the version through the platform release. The `1.3.0` platform chart
sets `spec.version: 1.3.0` and the reviewed image pins of that release:

```bash
helm upgrade kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  --version "${CHART_VERSION}" \
  --namespace kamiwaza-examples \
  --values ../quickstart/platform-values.local.yaml \
  --timeout=5m
```

Do not patch the `KamiwazaPlatform` with `kubectl`. The platform release owns
it, and the next Helm upgrade would revert the patch.

The controller checks, in order: the API compatibility contract, the immutable
policy, the approved forward-only targets, the source-controller state, the
migration digest, and the prerequisites. It does this before it changes any
platform child.

## 4. Observe without bypassing blockers

```bash
kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza -w
kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{.status.activeTransition}{"\n"}'
kubectl -n kamiwaza-examples get jobs \
  -l app.kubernetes.io/managed-by=kamiwaza-platform-operator
kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{range .status.conditions[*]}{.type}{"\t"}{.status}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'
```

A preflight failure sets the platform to Blocked with a reason such as
`UpgradeAPIUnsupported`, `UpgradeTargetNotApproved`, `UpgradeUnsupported`,
`SourceVersionUnknown`, `SourceRevisionMismatch`, `SourceStateMismatch`, or
`KubeRayMigrationUnpublished`. A preflight blocker leaves existing workloads
and endpoints unchanged. Correct the named source state, prerequisite, or
immutable policy. Never edit status, delete lifecycle Jobs, or substitute an
unpublished source edge.

Failed lifecycle Jobs remain as evidence. Reconciliation observes or retries
the same deterministic Job and does not advance dependent components.

## 5. Verify completion

```bash
helm test kamiwaza --namespace kamiwaza-examples --timeout 35m
kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o custom-columns=DESIRED:.status.desiredVersion,CURRENT:.status.currentVersion,GENERATION:.metadata.generation,OBSERVED:.status.observedGeneration
```

Success requires these results:

- `helm test` passes.
- The desired and current versions are both `1.3.0`.
- The observed generation equals the generation.
- No `status.activeTransition` remains.
- The pre-upgrade PVC, Secret, and endpoint identities are preserved.

## Rollback boundary

Before the Core database migration Job starts, recovery is possible. Roll back
the platform release with `helm rollback kamiwaza` to restore the previous
`spec.version`, then follow the source release procedure. After that Job
starts, the controller refuses the version rollback
(`ForwardOnlyDatastoreMigration`). Recovery then requires the administrator's
pre-upgrade database backup and the edge-specific migration procedure. This
release publishes no automated downgrade.

## Cleanup

After the upgrade completes, upgrade the operator release without
[operator-values.yaml](operator-values.yaml) and with a new
`adminPolicy.revision`. This withdraws the forward-only approval.
