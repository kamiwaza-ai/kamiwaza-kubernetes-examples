# Upgrade the operator Helm release

> See [Chart upgrades verification](../../VERIFICATION.md#chart-upgrades) for observed results and unverified steps.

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

```bash
helm status kamiwaza-platform-operator -n kamiwaza-examples-system
helm history kamiwaza-platform-operator -n kamiwaza-examples-system
helm get values kamiwaza-platform-operator -n kamiwaza-examples-system -o yaml \
  >operator-values.before.yaml
kubectl -n kamiwaza-examples-system get deployment kamiwaza-platform-operator \
  -o custom-columns=IMAGE:.spec.template.spec.containers[0].image,AVAILABLE:.status.availableReplicas
kubectl get crd \
  kamiwazaplatforms.platform.kamiwaza.ai \
  platformscaletargets.platform.kamiwaza.ai \
  extensions.extensions.kamiwaza.io \
  extensionscaletargets.extensions.kamiwaza.io \
  sandboxpools.extensions.kamiwaza.io \
  kamiwazaextensions.extensions.kamiwaza.io \
  modeldeployments.serving.kamiwaza.io \
  -o custom-columns=NAME:.metadata.name,STORED_VERSIONS:.status.storedVersions
kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o custom-columns=DESIRED:.status.desiredVersion,CURRENT:.status.currentVersion,OPERATOR:.status.operatorVersion,POLICY:.status.adminPolicyRevision
```

The last two CRDs exist only when `manager.adoptWithheldKinds` is `true`, as in
the quickstart. Keep this evidence outside Git if it contains cluster-specific
values.

## 2. Review and render the target

```bash
export CHART_REPOSITORY=oci://registry.example.com/kamiwaza
export CHART_VERSION=0.1.0 # Replace with the target release version.
read -rp "Operator image digest (sha256:...): " OPERATOR_IMAGE_DIGEST

helm show chart "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  --version "${CHART_VERSION}"
helm show values "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  --version "${CHART_VERSION}" >operator-values.defaults.yaml
helm template kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  --version "${CHART_VERSION}" \
  --namespace kamiwaza-examples-system \
  --values ../quickstart/operator-values.local.yaml \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]' \
  >operator-rendered.yaml
helm diff --help >/dev/null 2>&1 && helm diff upgrade kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  --version "${CHART_VERSION}" \
  --namespace kamiwaza-examples-system \
  --values ../quickstart/operator-values.local.yaml \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]'
```

`helm diff` is an optional plugin. Without it, compare `operator-rendered.yaml`
with `helm get manifest kamiwaza-platform-operator -n kamiwaza-examples-system`.

Review the rendered CRDs, ServiceAccount, manager Deployment, admin policy
ConfigMap, Roles, RoleBindings, and optional overlays. Verify that the manager
image uses the release-published digest. Do not use `--reuse-values` in place
of reconciling the target chart schema with the complete values file. The
chart's `values.schema.json` refuses unknown keys.

The admin policy ConfigMap is immutable. Its name includes the policy
revision. A changed policy needs a new `adminPolicy.revision`.

## 3. Upgrade the operator release

```bash
helm upgrade kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  --version "${CHART_VERSION}" \
  --namespace kamiwaza-examples-system \
  --values ../quickstart/operator-values.local.yaml \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]' \
  --rollback-on-failure \
  --timeout=10m
```

`--rollback-on-failure` waits, and rolls back the release objects when the
upgrade fails. It never reverses an application migration. When the target
release changes a served schema, read its migration notes first.

`scripts/upgrade-crds.sh` in the operator release is only for a cluster whose
administrator installed the chart with `crds.create=false` and owns the schemas
out of band. That is not a supported customer path.

## 4. Upgrade the platform release

Upgrade the platform release after the operator release, so Helm validates
the platform values against the schema the new manager serves. Prove
readiness with `helm test`:

```bash
helm upgrade kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  --version "${CHART_VERSION}" \
  --namespace kamiwaza-examples \
  --values ../quickstart/platform-values.local.yaml \
  --timeout=5m
helm test kamiwaza --namespace kamiwaza-examples --timeout 35m
```

A new platform chart can change `spec.version` and the reviewed pins. A change
of `spec.version` is a platform upgrade. Follow the
[controlled platform upgrade](../upgrades/) workflow for it.

## 5. Verify

```bash
helm status kamiwaza-platform-operator -n kamiwaza-examples-system
kubectl -n kamiwaza-examples-system rollout status \
  deployment/kamiwaza-platform-operator \
  --timeout=5m
kubectl -n kamiwaza-examples-system logs \
  deployment/kamiwaza-platform-operator \
  --since=10m
kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai \
  -o 'custom-columns=NAME:.metadata.name,OPERATOR:.status.operatorVersion,POLICY:.status.adminPolicyRevision,READY:.status.conditions[?(@.type=="Ready")].status'
kubectl -n kamiwaza-examples get extensions.extensions.kamiwaza.io,kamiwazaextensions.extensions.kamiwaza.io
kubectl -n kamiwaza-examples get modeldeployments.serving.kamiwaza.io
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
