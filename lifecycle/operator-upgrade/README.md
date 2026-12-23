# Upgrade the operator Helm release

> [Signed target previews ran. The development upgrades did not change CRD storage versions.](../../VERIFICATION.md#chart-upgrades)

Upgrade the shared manager chart without confusing operator lifecycle with
`KamiwazaPlatform.spec.version`.

**Tags:** #operator #helm #chart-upgrade #crd

The operator release owns the manager, its ServiceAccount, immutable admin
policy, scope-specific RBAC, and the CRDs. The platform release owns the
`KamiwazaPlatform`. A chart upgrade does not authorize a platform version
change. Upgrade the operator release first.

The operator chart ships its CRDs as kept release templates. `helm upgrade`
applies a schema change together with the manager that needs it. The manager
refuses to reconcile against a served schema older than itself.

## Prerequisites

- A signed target chart and exact chart version from the Kamiwaza release.
- The manager image digest published with the same release.
- The complete reviewed values used for the current installation, stored
  without Secrets. For the quickstart, that is
  `../quickstart/operator-values.local.yaml` plus any scenario overlay.
- Helm `4.2` or later, and a current cluster context.
- The target release notes. They name every release that changes a served
  schema.
- Platform status is stable, unless the release procedure explicitly permits a
  manager upgrade during a transition.

The commands use `kamiwaza-examples-system` and `kamiwaza-examples` for an
isolated rehearsal. Replace both only after selecting the reviewed release.

## 1. Capture current state

Use a private directory outside the checkout. Match both release identities and record their deployed revisions before continuing.

```bash
set -euo pipefail
umask 077
: "${COMPARE:?Absolute path of lifecycle/configuration-changes/compare-release.py (standard-library Python 3)}"
# Set MANAGER_RECORD to the original manager.json, OP_REV to the approved pre-upgrade revision,
# and OLD_UID to the KamiwazaPlatform UID from the approved installation record.
set -euo pipefail
manager_record=${MANAGER_RECORD:?Select manager.json from the original quickstart receipt directory}
jq -e --arg context "${EXPECTED_CONTEXT:?}" 'select(.context==$context and .namespace=="kamiwaza-examples-system" and .release=="kamiwaza-platform-operator")' "$manager_record" >/dev/null
MANAGER_NS_UID=$(jq -er .namespaceUID "$manager_record")
MANAGER_UID=$(jq -er '.deploymentUID | strings | select(length>0)' "$manager_record")
manager=(helm --kube-context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples-system)
manager_check() {
  test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace kamiwaza-examples-system -o jsonpath='{.metadata.uid}')" = "${MANAGER_NS_UID:?}"
  test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kamiwaza-examples-system get deployment kamiwaza-platform-operator -o jsonpath='{.metadata.uid}')" = "${MANAGER_UID:?}"
  "${manager[@]}" history kamiwaza-platform-operator --max 1 -o json |
    jq -e --arg rev "${1:?}" 'length==1 and (.[0].revision|tostring)==$rev and .[0].status=="deployed"' >/dev/null
}

check_release() {
  test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
  if [[ $1 == kamiwaza-platform-operator ]]; then manager_check "$3"; fi
  test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace kamiwaza-examples-system -o jsonpath='{.metadata.uid}')" = "${MANAGER_NS_UID:?}"
  test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kamiwaza-examples get kamiwazaplatform kamiwaza -o jsonpath='{.metadata.uid}')" = "${OLD_UID:?}"
  helm --kube-context "$EXPECTED_CONTEXT" status "$1" -n "$2" -o json |
    jq -e --arg rev "${3:?}" '.info.status=="deployed" and (.version|tostring)==$rev'
}
check_release kamiwaza-platform-operator kamiwaza-examples-system "${OP_REV:?}"
check_release kamiwaza kamiwaza-examples "${EXPECTED_REVISION:?}"
umask 077
work=$(mktemp -d)
helm --kube-context "${EXPECTED_CONTEXT:?}" history kamiwaza -n kamiwaza-examples
helm --kube-context "${EXPECTED_CONTEXT:?}" get values kamiwaza -n kamiwaza-examples -o yaml >"$work/platform-values.before.yaml"
helm --kube-context "${EXPECTED_CONTEXT:?}" status kamiwaza-platform-operator -n kamiwaza-examples-system
helm --kube-context "${EXPECTED_CONTEXT:?}" history kamiwaza-platform-operator -n kamiwaza-examples-system
helm --kube-context "${EXPECTED_CONTEXT:?}" get values kamiwaza-platform-operator -n kamiwaza-examples-system -o yaml \
  >"$work/operator-values.before.yaml"
cp "$work/operator-values.before.yaml" "$work/operator-values.target.yaml"
cp "$work/platform-values.before.yaml" "$work/platform-values.target.yaml"
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples-system get deployment kamiwaza-platform-operator \
  -o custom-columns=IMAGE:.spec.template.spec.containers[0].image,AVAILABLE:.status.availableReplicas
kubectl --context "${EXPECTED_CONTEXT:?}" get crd \
  kamiwazaplatforms.platform.kamiwaza.ai \
  platformscaletargets.platform.kamiwaza.ai \
  extensions.extensions.kamiwaza.io \
  extensionscaletargets.extensions.kamiwaza.io \
  sandboxpools.extensions.kamiwaza.io \
  kamiwazaextensions.extensions.kamiwaza.io \
  modeldeployments.serving.kamiwaza.io \
  -o custom-columns=NAME:.metadata.name,STORED_VERSIONS:.status.storedVersions
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o custom-columns=DESIRED:.status.desiredVersion,CURRENT:.status.currentVersion,OPERATOR:.status.operatorVersion,POLICY:.status.adminPolicyRevision
```

The last two CRDs are optional. The list assumes `manager.adoptWithheldKinds`
is `true`, as in the quickstart. Omit only those two names if the reviewed
installation excludes them. Keep cluster-specific evidence outside Git.

## 2. Review and render the target

```bash
: "${CHART_REPOSITORY:?Set the signed target repository}" "${CHART_VERSION:?Set the exact target chart version}"
for chart in kamiwaza-platform-operator kamiwaza-platform; do
  helm --kube-context "${EXPECTED_CONTEXT:?}" show chart "$CHART_REPOSITORY/$chart" --version "$CHART_VERSION"
  helm --kube-context "${EXPECTED_CONTEXT:?}" show values "$CHART_REPOSITORY/$chart" --version "$CHART_VERSION" >"$work/$chart.defaults.yaml"
done
```

Reconcile each `.target.yaml` file with the target schema and defaults. Set the release-published manager digest in that file. Preserve all pull Secrets, watches, administrator policies, overlays, platform identity, data and application version. Review any proposed migration separately.

```bash
operator_args=(kamiwaza-platform-operator "$CHART_REPOSITORY/kamiwaza-platform-operator" --version "$CHART_VERSION" --namespace kamiwaza-examples-system --values "$work/operator-values.target.yaml")
platform_args=(kamiwaza "$CHART_REPOSITORY/kamiwaza-platform" --version "$CHART_VERSION" --namespace kamiwaza-examples --values "$work/platform-values.target.yaml")
mkdir "$work/operator" "$work/platform"
helm --kube-context "$EXPECTED_CONTEXT" template "${operator_args[@]}" --is-upgrade --no-hooks >"$work/operator/ordinary.yaml"
helm --kube-context "$EXPECTED_CONTEXT" template "${operator_args[@]}" --is-upgrade >"$work/operator/next.yaml"
helm --kube-context "$EXPECTED_CONTEXT" template "${platform_args[@]}" --is-upgrade --no-hooks >"$work/platform/ordinary.yaml"
helm --kube-context "$EXPECTED_CONTEXT" template "${platform_args[@]}" --is-upgrade >"$work/platform/next.yaml"
review_release() {
  helm --kube-context "$EXPECTED_CONTEXT" get manifest "$1" -n "$2" --revision "$3" >"$4/live.yaml"
  helm --kube-context "$EXPECTED_CONTEXT" get hooks "$1" -n "$2" --revision "$3" >"$4/hooks.yaml"
  python3 "$COMPARE" "$4"
}
review_release kamiwaza-platform-operator kamiwaza-examples-system "$OP_REV" "$work/operator"
review_release kamiwaza kamiwaza-examples "$EXPECTED_REVISION" "$work/platform"
```

Review both private diffs for each release without printing them in logs. Stop on render errors or any unexpected difference. Confirm each original revision is still current immediately before its upgrade. Repeat review if any input changed.

Review the rendered CRDs, ServiceAccount, manager Deployment, admin policy
ConfigMap, Roles, RoleBindings, and optional overlays. Verify that the manager
image uses the release-published digest. Do not use `--reuse-values` in place
of reconciling the target chart schema with the complete values file. The
chart's `values.schema.json` refuses unknown keys.

An unchanged storage version does not establish schema compatibility. Compare
the served fields and validation rules before either write. For example, the
signed `1.3.0` platform chart and CRD lack `spec.upgradeConfirmation`. Stop
if the installed API or the approved migration requires that field.

The admin policy ConfigMap is immutable. Its name includes the policy
revision. A changed policy needs a new `adminPolicy.revision`.

## 3. Upgrade the operator release

Before any write, classify this exact edge against the signed release’s CRD and storage compatibility record. This command never requests automatic rollback. For a schema transition, require a tested release-specific failure and forward-recovery plan, a recoverable backup, and administrator approval **before** upgrading. If the plan is absent, stop. On failure freeze platform changes and use that plan, not a generic downgrade.

```bash
check_release kamiwaza-platform-operator kamiwaza-examples-system "$OP_REV"
helm --kube-context "${EXPECTED_CONTEXT:?}" upgrade "${operator_args[@]}" \
  --wait --timeout=10m
```

Automatic rollback is eligible only on a separately approved reversible edge with unchanged served schemas and no forward-only migration.

`scripts/upgrade-crds.sh` in the operator release is only for a cluster whose
administrator installed the chart with `crds.create=false` and owns the schemas
out of band. That is not a supported customer path.

## 4. Upgrade the platform release

Upgrade the platform release after the operator release, so Helm validates
the platform values against the schema the new manager serves. Prove
readiness with `helm test`:

```bash
check_release kamiwaza kamiwaza-examples "$EXPECTED_REVISION"
helm --kube-context "${EXPECTED_CONTEXT:?}" upgrade "${platform_args[@]}" --timeout=5m
helm --kube-context "${EXPECTED_CONTEXT:?}" test kamiwaza --namespace kamiwaza-examples --timeout 35m
```

A new platform chart can change `spec.version` and the reviewed pins. A change
of `spec.version` is a platform upgrade. Follow the
[controlled platform upgrade](../platform-upgrade/) workflow for it.

## 5. Verify

```bash
helm --kube-context "${EXPECTED_CONTEXT:?}" status kamiwaza-platform-operator -n kamiwaza-examples-system
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples-system rollout status \
  deployment/kamiwaza-platform-operator \
  --timeout=5m
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples-system logs \
  deployment/kamiwaza-platform-operator \
  --since=10m
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai \
  -o 'custom-columns=NAME:.metadata.name,OPERATOR:.status.operatorVersion,POLICY:.status.adminPolicyRevision,READY:.status.conditions[?(@.type=="Ready")].status'
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get extensions.extensions.kamiwaza.io,kamiwazaextensions.extensions.kamiwaza.io
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get modeldeployments.serving.kamiwaza.io
```

Require one manager Deployment, the expected digest-pinned image, healthy
manager probes, the new admin policy revision on the platform status, unchanged
watch authority, and no unrelated platform, extension, or model rollout.

## Rollback

Use `helm history` and the target release's rollback procedure. Roll back the
operator release only to a release that serves the same CRD schemas. Do not
run `helm rollback` until you verify that no forward-only platform migration
crossed its rollback boundary. A Helm release rollback cannot restore that
state.

Rolling back the platform release is supported. The platform controller still
refuses a `spec.version` rollback across a datastore migration.
