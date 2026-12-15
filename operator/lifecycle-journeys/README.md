# Adoption rehearsal with a source fixture

> [A lab fixture transferred a claim. It did not prove a service handoff.](../../VERIFICATION.md#adoption-rehearsal)

## Purpose

Rehearse the revision-bound adoption contract without a real `1.1.0` installation. A small fixture imitates the supported source boundary. The operator previews it, refuses changes made after the preview, and then transfers only the allowlisted resources.

**Tags:** #operator #adoption #rehearsal #lifecycle

This rehearsal proves the ownership contract only. It is not release certification. To migrate a real installation, use [adoption](../adoption/). To change `spec.version` on a running platform, use [controlled platform upgrades](../upgrades/). To upgrade the operator release, use [chart upgrades](../chart-upgrades/).

## Grounded design

The fixture in [adoption/](adoption/) carries the source provenance annotations `platform.kamiwaza.ai/source-version: 1.1.0` and `platform.kamiwaza.ai/source-revision: 0bd9c641fbf990e347dc7b875db7b5425aa51ec7`. The operator compatibility artifact supports only this source, with a forward-only migration to `1.3.0`. Source `1.2.0` stays blocked as `KubeRayMigrationUnpublished`.

| File                                                             | Content                                                                            |
| ---------------------------------------------------------------- | ---------------------------------------------------------------------------------- |
| [adoption/fixture.yaml](adoption/fixture.yaml)                   | Source Deployment, `core-api` Service, `legacy-core-data` PVC, one unlisted object |
| [adoption/pre-change-check.yaml](adoption/pre-change-check.yaml) | Job that proves the source Service answers                                         |
| [adoption/adoption-values.yaml](adoption/adoption-values.yaml)   | Platform overlay that requests Preview of the Service and the PVC                  |

The operator release needs adoption authority. The [adoption overlay](../adoption/operator-values.yaml) sets `operations.adoptionAllowed: true`. The platform release carries the forward-only confirmation.

## Prerequisites

- A disposable cluster with only the operator release from the [quickstart](../quickstart/). The namespace `kamiwaza-examples` must not hold a `KamiwazaPlatform`.
- The chart inputs and local values files from the quickstart.
- The StorageClass `example-rwo`, or edit the fixture PVC to use your class.

```bash
NS=kamiwaza-examples
QUICKSTART=../quickstart
```

## 1. Create the source fixture

Apply the fixture with the source field manager. Then prove that the source serves before any platform intent exists.

```bash
set -euo pipefail
umask 077
record=$(mktemp -d)
kubectl apply --server-side --field-manager=legacy-helmfile -k adoption
job=$(kubectl create -f adoption/pre-change-check.yaml -o json)
name=$(jq -er .metadata.name <<<"$job")
uid=$(jq -er .metadata.uid <<<"$job")
printf 'Source check Job: %s UID %s\n' "$name" "$uid"
if ! kubectl -n "$NS" wait --for=condition=complete "job/$name" --timeout=5m; then
  printf 'Stop. Inspect Job %s only after matching UID %s.\n' "$name" "$uid" >&2
  exit 1
fi
test "$uid" = "$(kubectl -n "$NS" get job "$name" -o jsonpath='{.metadata.uid}')"
kubectl -n "${NS}" wait --for=jsonpath='{.status.phase}'=Bound pvc/legacy-core-data --timeout=5m
kubectl -n "${NS}" get service/core-api pvc/legacy-core-data configmap/not-in-adoption-allowlist \
  -o custom-columns=KIND:.kind,NAME:.metadata.name,UID:.metadata.uid \
  > "$record/adoption-fixture-before.txt"
kubectl -n "${NS}" get service/core-api pvc/legacy-core-data -o json --show-managed-fields \
  | jq -r '.items[] | .kind + "\t" + ([.metadata.managedFields[].manager] | unique | join(","))'
```

The last command lists the field managers of each allowlisted resource. Every manager must be in `allowFieldManagers` in [adoption/adoption-values.yaml](adoption/adoption-values.yaml). The PersistentVolume binder adds a manager to the PVC, for example `kube-controller-manager`. Edit the file if your cluster shows another name.

## 2. Grant adoption authority

```bash
helm upgrade kamiwaza-platform-operator "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" --namespace kamiwaza-examples-system \
  --values "${QUICKSTART}/operator-values.local.yaml" \
  --values ../adoption/operator-values.yaml \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]'
kubectl -n kamiwaza-examples-system rollout status deployment/kamiwaza-platform-operator --timeout=5m
```

## 3. Create platform intent in Preview mode

```bash
helm install kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" --namespace "${NS}" \
  --values "${QUICKSTART}/platform-values.local.yaml" \
  --values adoption/adoption-values.yaml
```

Do not run `helm test`. The platform stays blocked during Preview.

## 4. Review the preview

```bash
kubectl -n "${NS}" get kamiwazaplatform kamiwaza -o jsonpath='{.status.adoption}{"\n"}' | jq .
kubectl -n "${NS}" get kamiwazaplatform kamiwaza \
  -o jsonpath='{range .status.conditions[*]}{.type}{"\t"}{.status}{"\t"}{.reason}{"\t"}{.observedGeneration}{"\n"}{end}'
REVISION="$(kubectl -n "${NS}" get kamiwazaplatform kamiwaza -o jsonpath='{.status.adoption.inventoryRevision}')"
echo "${#REVISION}"
```

Require all of these:

- `Blocked=True` with reason `AdoptionPreviewReady`.
- A 64-character inventory revision.
- `status.adoption.resources` holds exactly the Service and the PVC.
- `sourceVersion` is `1.1.0` and `sourceRevision` is `0bd9c641fbf990e347dc7b875db7b5425aa51ec7`.
- `conflictingResources` is zero or absent.

Run `helm upgrade` with the same values again. The inventory revision must not change.

## 5. Prove that a stale preview blocks transfer

Change an allowlisted resource after the preview. Then request transfer with the old revision.

```bash
kubectl -n "${NS}" annotate service core-api example.invalid/drift=after-preview
helm upgrade kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" --namespace "${NS}" \
  --values "${QUICKSTART}/platform-values.local.yaml" \
  --values adoption/adoption-values.yaml \
  --set spec.adoption.mode=Explicit \
  --set-string spec.upgradeConfirmation=1.3.0 \
  --set-string spec.adoption.inventoryRevision="${REVISION}"
kubectl -n "${NS}" get kamiwazaplatform kamiwaza \
  -o jsonpath='{range .status.conditions[?(@.type=="Blocked")]}{.status}{"\t"}{.reason}{"\n"}{end}'
kubectl -n "${NS}" get service core-api -o jsonpath='{.metadata.ownerReferences}{"\n"}'
```

Require `Blocked=True` with reason `AdoptionInventoryChanged`, and no owner reference on the Service. The operator never transfers a resource that changed after its preview.

Return to Preview, remove the drift with the source manager, and read the new revision:

```bash
kubectl -n "${NS}" annotate service core-api example.invalid/drift-
helm upgrade kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" --namespace "${NS}" \
  --values "${QUICKSTART}/platform-values.local.yaml" \
  --values adoption/adoption-values.yaml
kubectl -n "${NS}" get kamiwazaplatform kamiwaza \
  -o jsonpath='{range .status.conditions[?(@.type=="Blocked")]}{.reason}{"\n"}{end}'
REVISION="$(kubectl -n "${NS}" get kamiwazaplatform kamiwaza -o jsonpath='{.status.adoption.inventoryRevision}')"
```

Require `AdoptionPreviewReady` before you continue. The revision represents normalized inventory contents. It can match the first revision when the contents match. If Preview reports a field-manager conflict, verify the source manager before you approve it.

## 6. Transfer explicitly

```bash
helm upgrade kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" --namespace "${NS}" \
  --values "${QUICKSTART}/platform-values.local.yaml" \
  --values adoption/adoption-values.yaml \
  --set spec.adoption.mode=Explicit \
  --set-string spec.upgradeConfirmation=1.3.0 \
  --set-string spec.adoption.inventoryRevision="${REVISION}"
kubectl -n "${NS}" get kamiwazaplatform kamiwaza \
  -o jsonpath='{.status.adoption.transferStarted}{"\t"}{.status.adoption.transferAuthorized}{"\n"}'
```

Restart the manager once after `transferStarted` is `true`. Reconciliation must continue from the observed ownership.

```bash
kubectl -n kamiwaza-examples-system rollout restart deployment/kamiwaza-platform-operator
kubectl -n kamiwaza-examples-system rollout status deployment/kamiwaza-platform-operator --timeout=5m
helm -n "${NS}" test kamiwaza --timeout 45m
```

The expected proof is transfer of the allowed objects with their original UIDs.
If the synthetic source cannot run the migration or pass `helm test`, record
that separately. It does not qualify a real platform upgrade.

## 7. Verify

```bash
UID_NOW="$(kubectl -n "${NS}" get kamiwazaplatform kamiwaza -o jsonpath='{.metadata.uid}')"
kubectl -n "${NS}" get service/core-api pvc/legacy-core-data configmap/not-in-adoption-allowlist \
  -o custom-columns=KIND:.kind,NAME:.metadata.name,UID:.metadata.uid \
  | diff "$record/adoption-fixture-before.txt" -
kubectl -n "${NS}" get pvc legacy-core-data \
  -o jsonpath='{.metadata.labels.platform\.kamiwaza\.ai/uid}{"\t"}{.metadata.annotations.platform\.kamiwaza\.ai/adoption-revision}{"\n"}'
kubectl -n "${NS}" get service core-api -o jsonpath='{.metadata.ownerReferences[0].uid}{"\n"}'
kubectl -n "${NS}" get configmap not-in-adoption-allowlist -o jsonpath='{.metadata.ownerReferences}{.metadata.labels}{"\n"}'
```

Pass criteria:

- The diff is empty. The Service, the PVC, and the unlisted ConfigMap keep their UIDs.
- The PVC carries the label `platform.kamiwaza.ai/uid=${UID_NOW}` and the annotation with the transferred revision. It has no owner reference.
- The Service is controlled by the platform with UID `${UID_NOW}`.
- The unlisted ConfigMap has no owner reference and no platform label.

## Cleanup

Remove the fixture objects that the platform does not use. Then return the platform release to the quickstart values.

```bash
kubectl -n "${NS}" delete deployment legacy-core-head
kubectl -n "${NS}" delete configmap not-in-adoption-allowlist
# The generated check expires automatically.
helm upgrade kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" --namespace "${NS}" \
  --values "${QUICKSTART}/platform-values.local.yaml"
helm upgrade kamiwaza-platform-operator "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" --namespace kamiwaza-examples-system \
  --values "${QUICKSTART}/operator-values.local.yaml" \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]'
```

The PVC `legacy-core-data` is retained data that the platform owns. Delete it only when you delete the platform with `DeleteAll`, or by hand after `helm uninstall`.
