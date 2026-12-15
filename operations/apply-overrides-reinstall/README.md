# Apply configuration changes, reinstall, and uninstall

> See [Configuration and reinstall verification](../../VERIFICATION.md#configuration-and-reinstall) for observed results and unverified steps.

Change the configuration of a running platform, reinstall it, or uninstall it.
Helm is the complete install interface (ADR-0066). Every change goes through
one of the three quickstart releases.

**Tags:** #operations #helm #day2 #install #uninstall

## Where each setting lives

| Release | Chart                        | Namespace                  | Change here                                              |
| ------- | ---------------------------- | -------------------------- | -------------------------------------------------------- |
| 1       | `kamiwaza-platform-operator` | `kamiwaza-examples-system` | Manager, RBAC, CRDs, and the immutable admin policy      |
| 2       | `kamiwaza-platform`          | `kamiwaza-examples`        | The `KamiwazaPlatform` spec: domain, components, scaling |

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
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples \
  --values ../../operator/quickstart/platform-values.local.yaml \
  --values platform-overrides.yaml \
  --show-only templates/kamiwazaplatform.yaml |
  kubectl diff --server-side -f -
```

Helm validates the values against the platform chart schema. The schema
comes from the served CRD, so Helm refuses a field the operator does not
serve.

## 2. Apply a platform change

```bash
helm upgrade kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" \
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

## 3. Apply an administrator policy change

The admin policy is immutable inside one manager revision. A change rolls the
manager. Bump `adminPolicy.revision` with every policy change.

```bash
helm upgrade kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" \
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

Follow [deletion and retention](../../operator/deletion/) instead of uninstalling from the quickstart defaults. Before removing the platform, confirm the live UID, cluster ID, release revisions and `RetainData` policy against your installation record. Stop on any mismatch. Capture the retained resources, database identities and a tested [backup](../backup-restore/).

For recovery, use the recorded chart version and **all** the effective platform values, including the step 2 overlay. Store those inputs securely outside the checkout. The platform remains unavailable until the current-generation Helm test passes. Compare the retained identities and check sign-in before accepting recovery.

## 5. Uninstall

For permanent removal, use the same [guarded procedure](../../operator/deletion/) through the retention checks. Stop before reinstalling. Leave the manager running until every finalizer completes. Remove it only if no other installation depends on it. Do not remove the namespace, retained claims or Secrets as part of this procedure.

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
