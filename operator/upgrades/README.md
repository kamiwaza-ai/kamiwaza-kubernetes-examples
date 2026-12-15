# Controlled platform upgrade

> [Only the upgrade gates were reviewed. Use an isolated source with a tested restore.](../../VERIFICATION.md#controlled-upgrade)

Request the exact supported forward upgrade and observe preflight, versioned
Jobs, and staged convergence.

**Tags:** #operator #upgrade #migration #day2

The current operator release converges to `1.3.0`. It supports a `1.1.0`
source only at revision `0bd9c641fbf990e347dc7b875db7b5425aa51ec7` and the
source-controller state published in `dist/compatibility.json`. A `1.2.0`
source with active KubeRay `1.6.2` is blocked. No pair has a reviewed reverse
migration, so no rollback of `spec.version` across a datastore migration is
supported.

**Not verified end to end:** This procedure needs the exact published source,
a tested restore, and a healthy target. Do not run it against a fresh
quickstart or a synthetic source.

The commands use `kamiwaza-examples` for an isolated rehearsal. Replace it only
after selecting and recording the reviewed production namespace.

## Prerequisites

- The operator and platform releases with their complete local values. Use
  the target release inputs from the [quickstart](../quickstart/).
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

The operator release carries the CRDs. Upgrade it first with the complete
reviewed policy, matching image, and target chart. Confirm that the release
supports both the installed source and the intended target:

```bash
helm upgrade kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples-system \
  --values ../quickstart/operator-values.local.yaml \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]' \
  --rollback-on-failure \
  --timeout=10m
```

The [chart upgrade](../chart-upgrades/) workflow describes the review steps
for this release. Do not use a tenant resource to widen this policy.

## 3. Request the upgrade

The target chart supplies `spec.version: 1.3.0` and its matching image pins.
Before this command, the data owner must approve the forward-only migration.
Set `spec.upgradeConfirmation` to the exact target version in the same change:

```bash
helm upgrade kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples \
  --values ../quickstart/platform-values.local.yaml \
  --set-string spec.upgradeConfirmation=1.3.0 \
  --timeout=5m
```

Do not patch the `KamiwazaPlatform` with `kubectl`. The platform release owns
it, and the next Helm upgrade would revert the patch.

The controller checks the API compatibility contract, immutable policy,
target confirmation, source-controller state, migration digest, and
prerequisites before it changes any platform child.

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

After verifying convergence, remove `spec.upgradeConfirmation` from the
platform release values on the next planned update. Do not change the operator
policy to authorize or withdraw a platform version confirmation.
