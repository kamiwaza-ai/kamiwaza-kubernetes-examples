# Controlled platform upgrade

> [Blocked: the signed 1.3.0 target rejects the required confirmation.](../../VERIFICATION.md#controlled-upgrade)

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

- Both releases with their complete local values. Use the [quickstart](../../quickstart/platform/)
  for setup only. Its `1.5.0` inputs do not match this edge.
- **Stop with the published `v1.3.0` artifacts.** The platform chart rejects
  `spec.upgradeConfirmation` and the operator chart's CRD lacks the field.
  Require a signed target pair that accepts and serves the confirmation
  before upgrading either release. Do not remove the confirmation or change
  a chart's version to proceed.
- [Adoption](../adoption/) of the supported source is complete, or the source
  installation already satisfies the published ownership contract.
- A current backup exists outside the cluster, including recovery credentials.
- The maintenance window covers the forward-only migration boundary.

An available image tag is not upgrade evidence. Use only the source and target
edge and the migration digest in the installed release compatibility artifact.

## 1. Review compatibility and live state

```bash
cat "${OPERATOR_RELEASE_DIR}/dist/compatibility.json"
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o custom-columns=DESIRED:.spec.version,CURRENT:.status.currentVersion,TRANSITION:.status.activeTransition.type
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get deployment extension-operator kuberay-operator \
  --ignore-not-found
```

The exact source revision, the legacy extension-controller handoff, and the
KubeRay tombstone state must match the published edge.

## 2. Preview the migration and upgrade the operator

Use steps 1 and 2 of the [chart upgrade](../operator-upgrade/) to capture **both** installed releases and reconcile the complete `.target.yaml` files. Preserve all authority, identity, pull Secrets and site settings. For this approved migration only, replace the normal unchanged-version requirement with the published target version and matching pins. Before rendering, include `spec.upgradeConfirmation: "1.3.0"` in `platform-values.target.yaml`. Do not add flags after review.

Check the rendered target with Mike Farah yq v4:

```bash
yq eval-all -e '[select(.kind == "KamiwazaPlatform" and .metadata.name == "kamiwaza")] |
  [(length == 1), (.[0].spec.version == "1.3.0"), (.[0].spec.upgradeConfirmation == .[0].spec.version)] |
  all' "$work/platform/next.yaml"
```

Require one matching platform, the approved source edge and migration digest, and a diff limited to the approved change. Stop if the target operator cannot serve both versions. After approval, execute only step 3 of the chart upgrade. Wait for the manager rollout and verify the new schema before proceeding.

## 3. Request the upgrade

Obtain explicit data-owner approval for the forward-only migration. Recheck both deployed revisions against the change record and confirm the platform preview has not changed. Run step 4 of the chart upgrade with that same `platform_args` array, including the reviewed confirmation. Stop on any drift.

Do not patch the `KamiwazaPlatform` with `kubectl`. The platform release owns
it, and the next Helm upgrade would revert the patch.

The controller checks the API compatibility contract, immutable policy,
target confirmation, source-controller state, migration digest, and
prerequisites before it changes any platform child.

## 4. Observe without bypassing blockers

```bash
migration_snapshot() {
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
    -o jsonpath='{.status.activeTransition}{"\n"}'
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get jobs \
    -l app.kubernetes.io/managed-by=kamiwaza-platform-operator
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
    -o jsonpath='{range .status.conditions[*]}{.type}{"\t"}{.status}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'
}
migration_snapshot
```

Optional five-minute observation window. A timeout ends only the watch, not the migration. Capture the final transition, Jobs and conditions on either exit. A disconnected watch is not proof of readiness.

```bash
status=0
timeout -k 5s 300s kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza -w || status=$?
migration_snapshot
if [[ $status != 0 ]]; then printf 'Watch ended with status %s. Review the snapshot before proceeding.\n' "$status" >&2; exit "$status"; fi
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
helm --kube-context "${EXPECTED_CONTEXT:?}" test kamiwaza --namespace kamiwaza-examples --timeout 35m
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o custom-columns=DESIRED:.status.desiredVersion,CURRENT:.status.currentVersion,GENERATION:.metadata.generation,OBSERVED:.status.observedGeneration
```

Success requires these results:

- `helm test` passes.
- The desired and current versions are both `1.3.0`.
- The observed generation equals the generation.
- No `status.activeTransition` remains.
- The pre-upgrade PVC, Secret, and endpoint identities are preserved.

## Rollback boundary

A rollback is allowed only if the release-specific recovery procedure establishes that the Core database migration Job has not started and cannot start during rollback. A missing Job alone is not evidence. Confirm the recorded context, platform UID, namespace, release name, deployed revision and exact source history entry during the exclusive recovery window.

```bash
set -euo pipefail
test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
test "$(kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get kamiwazaplatform kamiwaza -o jsonpath='{.metadata.uid}')" = "${OLD_UID:?}"
helm --kube-context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples status kamiwaza -o json |
  jq -e --arg rev "${EXPECTED_REVISION:?}" '.info.status=="deployed" and .name=="kamiwaza" and .namespace=="kamiwaza-examples" and (.version | tostring)==$rev'
[[ ${SOURCE_REVISION:?Set the approved pre-upgrade revision} =~ ^[1-9][0-9]*$ ]]
(( SOURCE_REVISION < EXPECTED_REVISION ))
helm --kube-context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples rollback kamiwaza "$SOURCE_REVISION" --timeout=10m
```

Follow the source release recovery checks. If migration started (`ForwardOnlyDatastoreMigration`) or its status is uncertain, **do not run rollback**. Use the administrator's pre-upgrade backup and the edge-specific migration procedure. No automated downgrade is published.

## Cleanup

After verifying convergence, remove `spec.upgradeConfirmation` from the
platform release values on the next planned update. Do not change the operator
policy to authorize or withdraw a platform version confirmation.
