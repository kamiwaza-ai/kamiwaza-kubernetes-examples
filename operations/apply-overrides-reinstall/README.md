# Apply configuration changes, reinstall, and uninstall

Change the configuration of a running platform, reinstall it, or uninstall it.
Helm is the complete install interface (ADR-0066). Every change goes through
one of the three quickstart releases.

**Tags:** #operations #helm #day2 #install #uninstall

## Where each setting lives

| Release | Chart                         | Namespace                  | Change here                                              |
| ------- | ----------------------------- | -------------------------- | -------------------------------------------------------- |
| 1       | `kamiwaza-platform-bootstrap` | `kamiwaza-examples-system` | Cluster prerequisites the cluster team owns              |
| 2       | `kamiwaza-platform-operator`  | `kamiwaza-examples-system` | Manager, RBAC, CRDs, and the immutable admin policy      |
| 3       | `kamiwaza-platform`           | `kamiwaza-examples`        | The `KamiwazaPlatform` spec: domain, components, scaling |

Each release takes the quickstart values file first and your overlay last.
Helm merges maps and replaces lists, so an overlay list must restate every
entry it keeps.

Do not edit an object that the operator owns, such as a Deployment, a
Service, or a ConfigMap of the platform. The operator restores it on the next
reconcile. See [drift repair](../../operator/drift-repair/).

## Prerequisites

- The [fresh platform quickstart](../../operator/quickstart/) installation
  and its local values files.
- Your change as an overlay file, for example `platform-overrides.yaml` or
  `operator-overrides.yaml`.

## 1. Preview the change

```bash
helm template kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  --version "${CHART_VERSION}" \
  --namespace kamiwaza-examples \
  --values ../../operator/quickstart/platform-values.local.yaml \
  --values platform-overrides.yaml \
  --show-only templates/kamiwazaplatform.yaml |
  kubectl diff --server-side -f -
```

Helm validates the values against the chart schema. The schema of release 3
comes from the served CRD, so Helm refuses a field the operator does not
serve.

## 2. Apply a platform change (release 3)

```bash
helm upgrade kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  --version "${CHART_VERSION}" \
  --namespace kamiwaza-examples \
  --values ../../operator/quickstart/platform-values.local.yaml \
  --values platform-overrides.yaml \
  --timeout=5m
kubectl -n kamiwaza-examples wait --for=condition=Ready \
  kamiwazaplatform/kamiwaza --timeout=30m
helm test kamiwaza --namespace kamiwaza-examples --timeout 35m
```

`helm upgrade` returns before the operator converges. `helm test` waits for
`Ready=True` at the current `observedGeneration`.

## 3. Apply an administrator policy change (release 2)

The admin policy is immutable inside one manager revision. A change rolls the
manager. Bump `adminPolicy.revision` with every policy change.

```bash
helm upgrade kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  --version "${CHART_VERSION}" \
  --namespace kamiwaza-examples-system \
  --values ../../operator/quickstart/operator-values.local.yaml \
  --values operator-overrides.yaml \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]' \
  --rollback-on-failure \
  --timeout=10m
kubectl -n kamiwaza-examples-system rollout status \
  deployment/kamiwaza-platform-operator --timeout=5m
```

A chart version change follows [chart upgrades](../../operator/chart-upgrades/).

## 4. Reinstall the platform

Uninstall release 3, wait for the finalizer, then install it again. The
quickstart sets `deletionPolicy: RetainData`, so volumes and generated
credentials stay, and the new platform adopts them.

```bash
helm uninstall kamiwaza --namespace kamiwaza-examples
kubectl -n kamiwaza-examples wait --for=delete \
  kamiwazaplatform/kamiwaza --timeout=15m
kubectl -n kamiwaza-examples get pvc

helm upgrade --install kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  --version "${CHART_VERSION}" \
  --namespace kamiwaza-examples \
  --values ../../operator/quickstart/platform-values.local.yaml \
  --timeout=5m
helm test kamiwaza --namespace kamiwaza-examples --timeout 35m
```

The platform is unavailable from the uninstall until `helm test` passes. For
the full retention checks, see
[deletion and retention](../../operator/deletion/).

## 5. Uninstall

Uninstall in reverse order. Wait for the platform finalizer before you remove
release 2.

```bash
helm uninstall kamiwaza --namespace kamiwaza-examples
kubectl -n kamiwaza-examples wait --for=delete \
  kamiwazaplatform/kamiwaza --timeout=15m
helm uninstall kamiwaza-platform-operator --namespace kamiwaza-examples-system
```

Release 2 keeps its CRDs and every custom resource. Retained PVCs and Secrets
stay until you delete them.

**Warning:** Deleting a retained PVC permanently deletes its data. Take a
[backup](../backup-restore/) first.

## Extensions

Extensions have their own lifecycle. An `Extension`
(`extensions.kamiwaza.io/v1alpha1`) is a tenant object, not part of a Helm
release. Change the `Extension` and its package ConfigMap. The operator
renders the workloads again. See
[independent extension lifecycle](../../operator/extensions/).

## Verification

```bash
helm list -n kamiwaza-examples
helm list -n kamiwaza-examples-system
kubectl -n kamiwaza-examples get kamiwazaplatform kamiwaza \
  -o jsonpath='{range .status.conditions[*]}{.type}={.status} {.reason}{"\n"}{end}'
kubectl -n kamiwaza-examples get deploy,sts
```

- The release shows a new revision.
- The platform reports `Ready=True` at the current generation.
- `helm test kamiwaza` passes.
- The workloads include `core-api`, `core-tasks`, `frontend`, `keycloak`, and
  the StatefulSets `core-postgres`, `core-etcd`, and `keycloak-postgres`.

## Related

- [Backup and restore](../backup-restore/)
- [Failure diagnosis](../../operator/failure-diagnosis/)
