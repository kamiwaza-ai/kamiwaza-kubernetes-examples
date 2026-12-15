# Retention, deletion, and recovery

> [Offline retention checks passed. Recovery still needs an isolated platform.](../../VERIFICATION.md#retention-and-recovery)

## Purpose

Exercise the `RetainAll` and guarded `DeleteAll` deletion policies on the quickstart platform. The [deletion](../deletion/) scenario covers the default `RetainData` policy and recovery onto retained data. This is lifecycle validation, not a backup procedure.

**Tags:** #operator #deletion #retention #destructive

> **Warning:** Part 2 permanently deletes the platform's databases, volumes, and credentials. Run this scenario only on a disposable installation. Never run it on an installation with data you need.

## Grounded design

The operator separates three things: Kubernetes garbage collection, retained data, and explicitly authorized destructive cleanup. `KamiwazaPlatform`, `Extension`, and `KamiwazaExtension` are independent roots. `ModelDeployment` is serving intent that Core writes. No deletion policy deletes any of them.

| Policy       | Children                          | PVCs and Secrets labeled with the platform UID |
| ------------ | --------------------------------- | ---------------------------------------------- |
| `RetainData` | Stateless children are deleted    | Kept                                           |
| `RetainAll`  | Kubernetes orphans owned children | Kept                                           |
| `DeleteAll`  | Stateless children are deleted    | Deleted                                        |

The platform finalizer still removes cross-namespace trust and network
resources that it owns. Orphaned workloads can lose reachability or renewal.
`RetainAll` is not a promise that the platform continues serving.

`DeleteAll` needs three independent controls:

1. The operator release sets `adminPolicy.operations.deleteAllAllowed: true` and `rbac.destructiveCleanup.enabled: true`. The chart refuses the first without the second.
2. The platform sets `spec.deletionPolicy: DeleteAll`.
3. The platform sets `spec.destructiveConfirmation` to `delete:<platform UID>:<generation>`, in the same update that produces that generation.

## Prerequisites

- The [quickstart](../quickstart/) is installed: operator release `kamiwaza-platform-operator` in `kamiwaza-examples-system` and platform release `kamiwaza` in `kamiwaza-examples`. The platform reports `Ready=True`.
- Your local quickstart values files `operator-values.local.yaml` and `platform-values.local.yaml`, and the quickstart variables `CHART_REPOSITORY` and `CHART_VERSION`.
- This directory's `operator-values.yaml` overlay.

```bash
NS=kamiwaza-examples
OPERATOR_NS=kamiwaza-examples-system
QUICKSTART=../quickstart
```

## Part 1: `RetainAll`

### 1. Select the policy

```bash
helm upgrade kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" --namespace "${NS}" \
  --values "${QUICKSTART}/platform-values.local.yaml" \
  --set spec.deletionPolicy=RetainAll
timeout 300 sh -c 'until kubectl -n "$0" get kamiwazaplatform kamiwaza -o jsonpath="{.metadata.finalizers}" | grep -q "\"orphan\""; do sleep 5; done' "${NS}"
OLD_UID="$(kubectl -n "${NS}" get kamiwazaplatform kamiwaza -o jsonpath='{.metadata.uid}')"
```

The operator adds the Kubernetes `orphan` finalizer for `RetainAll`. The loop ends when the `orphan` finalizer is present. Do not continue if it times out.

### 2. Capture the baseline

```bash
kubectl -n "${NS}" get deployments,statefulsets,services,pvc,secrets \
  -l "platform.kamiwaza.ai/uid=${OLD_UID}" \
  -o custom-columns=KIND:.kind,NAME:.metadata.name,UID:.metadata.uid \
  > /tmp/retainall-before.txt
```

### 3. Uninstall with orphan propagation

```bash
helm -n "${NS}" uninstall kamiwaza --cascade orphan
kubectl -n "${NS}" wait --for=delete kamiwazaplatform/kamiwaza --timeout=10m
```

Use `--cascade orphan`. The Helm default, `background`, sends an explicit background propagation policy. The API server then removes the `orphan` finalizer from the object, and the platform children are deleted as with `RetainData`.

### 4. Verify orphaning

```bash
kubectl -n "${NS}" get deployments,statefulsets,services,pvc,secrets \
  -l "platform.kamiwaza.ai/uid=${OLD_UID}" \
  -o custom-columns=KIND:.kind,NAME:.metadata.name,UID:.metadata.uid \
  > /tmp/retainall-after.txt
diff /tmp/retainall-before.txt /tmp/retainall-after.txt
kubectl -n "${NS}" get deployments,statefulsets \
  -l "platform.kamiwaza.ai/uid=${OLD_UID}" \
  -o custom-columns=NAME:.metadata.name,OWNERS:.metadata.ownerReferences
kubectl -n "${NS}" get pods
```

Check the retained local inventory and owner references. Inspect workload
health separately. Do not infer traffic continuity or cross-namespace trust
retention from an empty inventory diff.

### 5. Recover

A replacement platform refuses to take over an existing child that has no controller owner. It reports `exists without the expected controller owner`. Two recovery paths exist:

- Transfer the orphaned objects with revision-bound adoption. The [adoption journey](../lifecycle-journeys/) shows the Preview and Explicit steps.
- Discard the orphaned stateless objects and keep the data. This scenario uses this path.

Inventory candidates without deleting them. Keep the UID and resource version of each object. Never discard a PVC, Secret, database, independent root or object with a new controller. If ownership or data retention is uncertain, use adoption instead.

```bash
set -euo pipefail
umask 077
orphan_dir=$(mktemp -d)
kubectl api-resources --namespaced --verbs=list,delete -o name > "$orphan_dir/types"
while read -r resource; do
  case "$resource" in persistentvolumeclaims|secrets|events|events.events.k8s.io) continue;; esac
  kubectl -n "$NS" get "$resource" -l "platform.kamiwaza.ai/uid=${OLD_UID:?}" \
    -o custom-columns=NAME:.metadata.name,UID:.metadata.uid,VERSION:.metadata.resourceVersion --no-headers |
    awk -v r="$resource" '{print r, $0}'
done < "$orphan_dir/types" > "$orphan_dir/candidates"
cat "$orphan_dir/candidates"
```

**Review before deletion.** For each approved stateless orphan, confirm its exact API path with Kubernetes discovery. Use `/api/v1/namespaces/NS/RESOURCE/NAME` for core resources and `/apis/GROUP/VERSION/namespaces/NS/RESOURCE/NAME` for named groups. Set `OBJECT_PATH`, `OBJECT_UID` and `OBJECT_VERSION` from that reviewed object. Stop and repeat review on conflict. Do not reselect by label.

```bash
jq -n --arg uid "${OBJECT_UID:?}" --arg rv "${OBJECT_VERSION:?}" \
  '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid,resourceVersion:$rv}}' |
  kubectl delete --raw "${OBJECT_PATH:?Set the reviewed namespaced API path}" -f - >/dev/null
```

Verify the approved objects are gone and retained data identities match the baseline. Then reinstall:

```bash
helm upgrade --install kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" --namespace "${NS}" \
  --values "${QUICKSTART}/platform-values.local.yaml"
helm -n "${NS}" test kamiwaza --timeout 35m
NEW_UID="$(kubectl -n "${NS}" get kamiwazaplatform kamiwaza -o jsonpath='{.metadata.uid}')"
kubectl -n "${NS}" get pvc,secret -l "platform.kamiwaza.ai/uid=${NEW_UID}" \
  -o custom-columns=KIND:.kind,NAME:.metadata.name,UID:.metadata.uid
```

Pass criteria: `helm test` passes, and the PVC and Secret UIDs equal the ones in `/tmp/retainall-before.txt`. The same `spec.clusterID` lets the operator relabel the retained PVCs and Secrets with the new platform UID.

## Part 2: guarded `DeleteAll`

### 6. Prove the policy denial

With the quickstart operator values, administrator policy denies `DeleteAll`:

```bash
helm upgrade kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" --namespace "${NS}" \
  --values "${QUICKSTART}/platform-values.local.yaml" \
  --set spec.deletionPolicy=DeleteAll
kubectl -n "${NS}" get kamiwazaplatform kamiwaza \
  -o jsonpath='{range .status.conditions[?(@.type=="Blocked")]}{.status}{"\t"}{.reason}{"\t"}{.observedGeneration}{"\n"}{end}'
```

Require `True	OperationNotAllowed` for the current generation. Do not delete the platform in this state.

### 7. Approve destructive cleanup in the operator release

```bash
helm upgrade kamiwaza-platform-operator "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" --namespace "${OPERATOR_NS}" \
  --values "${QUICKSTART}/operator-values.local.yaml" \
  --values operator-values.yaml \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]'
kubectl -n "${OPERATOR_NS}" rollout status deployment/kamiwaza-platform-operator --timeout=5m
kubectl -n "${NS}" get role kamiwaza-platform-operator-delete-data
kubectl -n "${NS}" get kamiwazaplatform kamiwaza \
  -o jsonpath='{range .status.conditions[?(@.type=="Blocked")]}{.status}{"\t"}{.reason}{"\n"}{end}'
```

Repeat the exact install flags of your quickstart operator release. Require reason `DestructiveConfirmationRequired`: policy now permits `DeleteAll`, but no confirmation exists.

### 8. Confirm in one isolated update

The token binds the live UID and the generation that the next spec update produces. One `helm upgrade` sends one update, so the generation advances by one.

```bash
UID_NOW="$(kubectl -n "${NS}" get kamiwazaplatform kamiwaza -o jsonpath='{.metadata.uid}')"
GENERATION="$(kubectl -n "${NS}" get kamiwazaplatform kamiwaza -o jsonpath='{.metadata.generation}')"
CONFIRMATION="delete:${UID_NOW}:$((GENERATION + 1))"
helm upgrade kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" --namespace "${NS}" \
  --values "${QUICKSTART}/platform-values.local.yaml" \
  --set spec.deletionPolicy=DeleteAll \
  --set-string spec.destructiveConfirmation="${CONFIRMATION}"
kubectl -n "${NS}" get kamiwazaplatform kamiwaza \
  -o jsonpath='{.metadata.uid}{"\t"}{.metadata.generation}{"\t"}{.spec.destructiveConfirmation}{"\t"}{.metadata.finalizers}{"\n"}'
kubectl -n "${NS}" get kamiwazaplatform kamiwaza \
  -o jsonpath='{range .status.conditions[?(@.type=="Blocked")]}{.status}{"\t"}{.reason}{"\n"}{end}'
```

Require all of these before you continue:

- The UID equals `UID_NOW`.
- The generation equals `GENERATION + 1`.
- The confirmation equals `CONFIRMATION`.
- The finalizers include `platform.kamiwaza.ai/delete-retained-data`.
- `Blocked` is not `True` for the current generation. Wait for current
  reconciliation before checking this condition.

If the generation is different, a second update happened. Compute a new token and repeat this step. Never put the token in a checked-in file.

### 9. Capture inventory and delete

Use a protected working directory. Capture identities only, not Secret data. Include every administrator-owned Secret in the protected list. Stop if either list is incomplete or overlaps the other.

```bash
set -euo pipefail
umask 077
proof=$(mktemp -d)
identities() {
  kubectl -n "$NS" get "$@" -o jsonpath='{range .items[*]}{.kind}{"\t"}{.metadata.name}{"\t"}{.metadata.uid}{"\n"}{end}' | sort
}
identities pvc,secret -l "platform.kamiwaza.ai/uid=${UID_NOW:?}" > "$proof/owned"
identities secret kamiwaza-license kamiwaza-image-pull > "$proof/protected"
test -s "$proof/owned"
test -s "$proof/protected"
cat "$proof/owned" "$proof/protected"
kubectl -n "$NS" get kamiwazaextensions.extensions.kamiwaza.io,extensions.extensions.kamiwaza.io,modeldeployments.serving.kamiwaza.io \
  -o custom-columns=KIND:.kind,NAME:.metadata.name,UID:.metadata.uid > "$proof/roots"
```

**Destructive step.** Review both inventories and repeat the UID, generation and confirmation checks in step 8. Stop on drift. Proceed only with explicit approval to destroy the owned data.

```bash
helm -n "$NS" uninstall kamiwaza
kubectl -n "$NS" wait --for=delete kamiwazaplatform/kamiwaza --timeout=15m
```

Never remove a finalizer by hand. If deletion stops, read the `Blocked` condition and fix the named cause.

### 10. Verify

```bash
while IFS=$'\t' read -r kind name uid; do
  found=$(kubectl -n "$NS" get "$kind" "$name" --ignore-not-found -o jsonpath='{.metadata.uid}')
  if [[ -n $found ]]; then
    printf 'Unexpected %s/%s: recorded %s, current %s\n' "$kind" "$name" "$uid" "$found" >&2
    exit 1
  fi
done < "$proof/owned"
identities secret kamiwaza-license kamiwaza-image-pull | diff "$proof/protected" -
kubectl -n "$NS" get kamiwazaextensions.extensions.kamiwaza.io,extensions.extensions.kamiwaza.io,modeldeployments.serving.kamiwaza.io \
  -o custom-columns=KIND:.kind,NAME:.metadata.name,UID:.metadata.uid | diff "$proof/roots" -
```

Require all originally owned names to be absent, even if the labels changed. A reused name needs separate investigation. Independent roots and each protected Secret must retain their original UIDs. These checks do not prove underlying storage erasure.

## Cleanup

Restore the operator release with the quickstart values only. This turns `DeleteAll` approval off again:

```bash
helm upgrade kamiwaza-platform-operator "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" --namespace "${OPERATOR_NS}" \
  --values "${QUICKSTART}/operator-values.local.yaml" \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]'
```

Install the platform release again from the quickstart to get a fresh, empty platform.

## Limits

The operator performs no backup, snapshot, point-in-time restore, or data export. Recovery works only because retained volumes and create-once credentials stay compatible with the same `spec.clusterID`. Use storage-native and application-native backup systems for disaster recovery.
