# Retention, deletion, and recovery

> [RetainAll selection and rollback passed. Stateful recovery and destructive cleanup remain untested.](../../VERIFICATION.md#retention-and-recovery)

## Purpose

Exercise the `RetainAll` and guarded `DeleteAll` deletion policies on the quickstart platform. The [deletion](../deletion/) scenario covers the default `RetainData` policy and recovery onto retained data. This is lifecycle validation, not a backup procedure.

**Tags:** #operator #deletion #retention #destructive

> **Warning:** Part 2 permanently deletes the platform's databases, volumes, and credentials. Run this scenario only on a disposable installation. Never run it on an installation with data you need.

## Grounded design

The operator separates three things: Kubernetes garbage collection, retained data, and explicitly authorized destructive cleanup. Uninstall removes the selected `KamiwazaPlatform` root. The independent `Extension`, `KamiwazaExtension` and `ModelDeployment` roots survive every platform deletion policy. The policy controls the fate of platform children, PVCs and generated Secrets.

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

Before either session starts, set `MANAGER_RECORD` to the approved quickstart `manager.json` in both sessions. Share the original manager Deployment UID and the following approved inputs: context (`EXPECTED_CONTEXT`), namespace `kamiwaza-examples-system` and its UID (`MANAGER_NS_UID`), release `kamiwaza-platform-operator` and deployed revision (`OP_REV`). Use GNU timeout. In the standby session load the same functions, fixed arguments and protected records without re-running installation. Share each approved manager revision with it. On a timeout or mismatch invoke the independently targeted disarm procedure immediately. If release state cannot be verified, stop all writes and escalate for cluster administrator withdrawal. Never substitute the ambient cluster.

- The [quickstart](../../quickstart/platform/) is installed: operator release `kamiwaza-platform-operator` in `kamiwaza-examples-system` and platform release `kamiwaza` in `kamiwaza-examples`. The platform reports `Ready=True`.
- A dedicated manager and exclusive change window for both namespaces through restoration. No other platforms, users, releases or automation may change this installation. Reserve a second administrator session for disarming cleanup even if the first session is lost.
- The [installation receipt](../../quickstart/platform/#7-verify), both exact local chart packages (`PLATFORM_CHART`, `OPERATOR_CHART`), and independently approved operator revision `OP_REV`. Start with destructive policy and RBAC disabled. Verify the manager cannot perform destructive cleanup.
- From that receipt's `installation.json`, set `OLD_UID` to `platformUID`, `EXPECTED_CLUSTER_ID` to `clusterID` and `EXPECTED_REVISION` to `revision` in both sessions.

```bash
set -euo pipefail
umask 077
NS=kamiwaza-examples
OPERATOR_NS=kamiwaza-examples-system
proof=$(mktemp -d)
printf 'Private recovery record: %s\n' "$proof"
revision() {
  timeout -k 5s 30s helm --kube-context "${EXPECTED_CONTEXT:?}" -n "$1" status "$2" -o json | jq -er 'select(.info.status=="deployed") | .version'
}
manager_identity() {
  test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}" || return 1
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace "$OPERATOR_NS" -o json |
    jq -e --arg id "${MANAGER_NS_UID:?}" '.metadata.uid==$id' >/dev/null || return 1
  local live_uid
  live_uid=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$OPERATOR_NS" get deployment kamiwaza-platform-operator -o jsonpath='{.metadata.uid}') || return 1
  jq -e --arg c "$EXPECTED_CONTEXT" --arg ns "$OPERATOR_NS" --arg n "${MANAGER_NS_UID:?}" --arg uid "${live_uid:?}" '
    .context==$c and .namespace==$ns and .namespaceUID==$n and .release=="kamiwaza-platform-operator" and .deploymentUID==$uid' \
    "${MANAGER_RECORD:?Select the approved original manager.json}" >/dev/null || return 1
  timeout -k 5s 30s helm --kube-context "$EXPECTED_CONTEXT" -n "$OPERATOR_NS" status kamiwaza-platform-operator -o json |
    jq -e --arg ns "$OPERATOR_NS" --arg rev "${OP_REV:?}" '
      .namespace==$ns and .name=="kamiwaza-platform-operator" and .info.status=="deployed" and (.version|tostring)==$rev' >/dev/null
}
approved_platform() {
  test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}" || return 1
  test "$(revision "$NS" kamiwaza)" = "${EXPECTED_REVISION:?}" || return 1
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NS" get kamiwazaplatform kamiwaza -o json |
    jq -e --arg uid "${1:?}" --arg cluster "${EXPECTED_CLUSTER_ID:?}" '
      select(.metadata.uid == $uid and .spec.clusterID == $cluster and .metadata.deletionTimestamp == null)'
}
approved_platform "${OLD_UID:?}" | jq -e '.spec.deletionPolicy == "RetainData" and (.spec.destructiveConfirmation // "") == ""'
manager_identity
helm --kube-context "$EXPECTED_CONTEXT" -n "$NS" get values kamiwaza --revision "$EXPECTED_REVISION" -o yaml >"$proof/platform.yaml"
helm --kube-context "$EXPECTED_CONTEXT" -n "$OPERATOR_NS" get values kamiwaza-platform-operator --revision "$OP_REV" -o yaml >"$proof/operator.yaml"
platform=(kamiwaza "${PLATFORM_CHART:?}" --kube-context "$EXPECTED_CONTEXT" -n "$NS" -f "$proof/platform.yaml")
manager=(kamiwaza-platform-operator "${OPERATOR_CHART:?}" --kube-context "$EXPECTED_CONTEXT" -n "$OPERATOR_NS" -f "$proof/operator.yaml")
```

Before each upgrade, preview the exact arguments with `helm template --is-upgrade` and compare privately with the recorded release manifest. Require only the reviewed changes. Preserve the original values and receipt in both administrator sessions. After each upgrade record the revision returned by Helm. Update `EXPECTED_REVISION` for platform changes or `OP_REV` for operator changes only from that result. Never refresh approval from a live lookup. Stop on drift.

## Part 1: `RetainAll`

### 1. Select the policy

Use the complete, independently approved `RETAINED_INVENTORY` (`retained.tsv` from the installation record). Stop for administrator reconciliation on any unlisted object, missing credential or old ownership label. Never reconstruct approval from the current label selector.

```bash
cp "${RETAINED_INVENTORY:?}" "$proof/retained"
grep -q '^PersistentVolumeClaim[[:space:]]' "$proof/retained"
grep -q '^Secret[[:space:]]' "$proof/retained"
check_retained() {
  local owner=${1:?} kind name uid
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NS" get pvc,secret -l "platform.kamiwaza.ai/uid=$owner" -o json |
    jq -er '.items[] | [.kind,.metadata.name,.metadata.uid] | @tsv' | LC_ALL=C sort | cmp "$proof/retained" -
  while read -r kind name uid; do
    [[ $kind == PersistentVolumeClaim || $kind == Secret ]]
    kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NS" get "$kind" "$name" -o json |
      jq -e --arg uid "${uid:?}" --arg owner "$owner" '.metadata.uid==$uid and .metadata.deletionTimestamp==null and .metadata.labels["platform.kamiwaza.ai/uid"]==$owner' >/dev/null
  done <"$proof/retained"
}
check_retained "$OLD_UID"
approved_platform "$OLD_UID" >/dev/null
helm upgrade "${platform[@]}" --set spec.deletionPolicy=RetainAll
```

The operator adds the Kubernetes `orphan` finalizer. Wait for it before continuing. Record the new revision.

### 2. Capture the baseline

```bash
kubectl --context "$EXPECTED_CONTEXT" -n "${NS}" get deployments,statefulsets,services,pvc,secrets \
  -l "platform.kamiwaza.ai/uid=${OLD_UID}" \
  -o custom-columns=KIND:.kind,NAME:.metadata.name,UID:.metadata.uid \
  > "$proof/retainall-before.txt"
test -s "$proof/retainall-before.txt"
check_retained "$OLD_UID"
fixture="recovery-$(openssl rand -hex 16)"
printf 'Create a disposable workroom with this exact name: %s\n' "$fixture"
printf '%s\n' "$fixture" >"$proof/expected-workroom"
```

Through the approved application UI, create the named workroom as a test member. Sign out and back in, open that workroom and record its stable ID privately. Verify the name matches the saved value. If the application is unavailable or the fixture cannot be verified, stop before uninstall.

### 3. Uninstall with orphan propagation

**Stop before uninstall** unless the release administrator has approved a recovery path for every stateful child. Check the StatefulSets in `retainall-before.txt` and their controller owners. With adoption disabled, the replacement cannot claim an orphaned database StatefulSet. Step 5 discards a StatefulSet object only when its `persistentVolumeClaimRetentionPolicy.whenDeleted` is `Retain`, so its claims stay for the replacement. Do not delete a PVC or edit owner references to force recovery.

If the recovery plan is missing, verify the original UID, revision and retained inventory. Restore the saved platform values with `helm upgrade "${platform[@]}"` after previewing the change. Record the returned revision. Require current-generation `Ready=True`, `RetainData`, no `orphan` or destructive finalizer, and the original retained identities. End the exercise here.

```bash
approved_platform "$OLD_UID" | jq -e '.spec.deletionPolicy=="RetainAll" and (.metadata.finalizers | index("orphan") != null)'
check_retained "$OLD_UID"
helm --kube-context "$EXPECTED_CONTEXT" -n "${NS}" uninstall kamiwaza --cascade orphan
kubectl --context "$EXPECTED_CONTEXT" -n "${NS}" wait --for=delete kamiwazaplatform/kamiwaza --timeout=10m
```

Use `--cascade orphan`. The Helm default, `background`, sends an explicit background propagation policy. The API server then removes the `orphan` finalizer from the object, and the platform children are deleted as with `RetainData`.

### 4. Verify orphaning

```bash
kubectl --context "$EXPECTED_CONTEXT" -n "${NS}" get deployments,statefulsets,services,pvc,secrets \
  -l "platform.kamiwaza.ai/uid=${OLD_UID}" \
  -o custom-columns=KIND:.kind,NAME:.metadata.name,UID:.metadata.uid \
  > "$proof/retainall-after.txt"
diff "$proof/retainall-before.txt" "$proof/retainall-after.txt"
kubectl --context "$EXPECTED_CONTEXT" -n "${NS}" get deployments,statefulsets \
  -l "platform.kamiwaza.ai/uid=${OLD_UID}" \
  -o custom-columns=NAME:.metadata.name,OWNERS:.metadata.ownerReferences
kubectl --context "$EXPECTED_CONTEXT" -n "${NS}" get pods
```

Check the retained local inventory and owner references. Inspect workload
health separately. Do not infer traffic continuity or cross-namespace trust
retention from an empty inventory diff.

### 5. Recover

A replacement platform refuses to take over an existing child that has no controller owner. It reports `exists without the expected controller owner`. The legacy adoption example does not apply to operator-created orphans. This procedure discards only approved objects that hold no data.

Inventory candidates without deleting them. Keep the UID and resource version of each object. Never discard a PVC, Secret, independent root or object with a new controller. Discard a StatefulSet only after you confirm that it retains its claims on deletion. If ownership or data retention is uncertain, stop and preserve the objects until the release administrator confirms a supported recovery path.

```bash
set -euo pipefail
umask 077
orphan_dir=$(mktemp -d)
kubectl --context "$EXPECTED_CONTEXT" api-resources --namespaced --verbs=list,delete -o name > "$orphan_dir/types"
while read -r resource; do
  case "$resource" in persistentvolumeclaims|secrets|events|events.events.k8s.io) continue;; esac
  kubectl --context "$EXPECTED_CONTEXT" -n "$NS" get "$resource" -l "platform.kamiwaza.ai/uid=${OLD_UID:?}" \
    -o custom-columns=NAME:.metadata.name,UID:.metadata.uid,VERSION:.metadata.resourceVersion --no-headers |
    awk -v r="$resource" '{print r, $0}'
done < "$orphan_dir/types" > "$orphan_dir/candidates"
cat "$orphan_dir/candidates"
kubectl --context "$EXPECTED_CONTEXT" -n "$NS" get statefulsets -l "platform.kamiwaza.ai/uid=${OLD_UID:?}" \
  -o custom-columns=NAME:.metadata.name,WHEN_DELETED:.spec.persistentVolumeClaimRetentionPolicy.whenDeleted
kubectl --context "$EXPECTED_CONTEXT" -n "$NS" get jobs \
  -o custom-columns=NAME:.metadata.name,UID:.metadata.uid,VERSION:.metadata.resourceVersion,OWNERS:.metadata.ownerReferences
```

Some operator releases create the `core-etcd-client-check` Job without the owner UID label, so the label inventory misses it. Review the Job list for objects with no owner and add them to the candidates by name.

The edge route store, ConfigMap `kamiwaza-envoy-routes`, is guarded by an admission policy. With the current operator release, a cluster administrator may delete it once it has no controller owner. An older release refuses the deletion with `the edge route store is deleted only with its platform`; upgrade the operator release first. The replacement creates a new store, and Core republishes the routes of the deployed models.

**Review before deletion.** For each approved orphan, confirm its exact API path with Kubernetes discovery. Use `/api/v1/namespaces/NS/RESOURCE/NAME` for core resources and `/apis/GROUP/VERSION/namespaces/NS/RESOURCE/NAME` for named groups. Set `OBJECT_PATH`, `OBJECT_UID` and `OBJECT_VERSION` from that reviewed object. Stop and repeat review on conflict. Do not reselect by label.

```bash
jq -n --arg uid "${OBJECT_UID:?}" --arg rv "${OBJECT_VERSION:?}" \
  '{apiVersion:"v1",kind:"DeleteOptions",propagationPolicy:"Background",preconditions:{uid:$uid,resourceVersion:$rv}}' |
  kubectl --context "$EXPECTED_CONTEXT" delete --raw "${OBJECT_PATH:?Set the reviewed namespaced API path}" -f - >/dev/null
```

Keep `propagationPolicy: Background`. Without it, a raw Job deletion orphans the Job's Pods. A Deployment or StatefulSet deletion removes its Pods; the claims of a retaining StatefulSet stay.

Verify the approved objects are gone and retained data identities match the baseline. Then reinstall:

```bash
helm install "${platform[@]}"
helm --kube-context "$EXPECTED_CONTEXT" -n "${NS}" test kamiwaza --timeout 35m
NEW_UID="$(kubectl --context "$EXPECTED_CONTEXT" -n "${NS}" get kamiwazaplatform kamiwaza -o jsonpath='{.metadata.uid}')"
test -n "$NEW_UID" && test "$NEW_UID" != "$OLD_UID" || exit 1
kubectl --context "$EXPECTED_CONTEXT" -n "${NS}" get pvc,secret -l "platform.kamiwaza.ai/uid=${NEW_UID}" \
  -o custom-columns=KIND:.kind,NAME:.metadata.name,UID:.metadata.uid
```

Require the Helm test to pass. Check **every** original retained identity by name, even when it no longer matches a label query:

```bash
check_retained "$NEW_UID"
```

Stop on any mismatch or missing object. A Secret that the replacement no longer reconciles keeps the old UID label. Examples are `kamiwaza-svc-credentials` and the retired edge serving Secret `core-api-edge-serving-tls`. Record each one as an old-label Secret excluded from `DeleteAll`. Preserve it and obtain administrator resolution before proceeding. Do not relabel it to pass this check. Require every recorded identity in the reviewed destruction inventory below.

Before continuing, sign in through the recovered application in a fresh session as the same test member. Open the recorded workroom by ID. Enter the name **from that view**, not from the baseline. Missing or changed data stops the exercise. Preserve the claims for investigation.

```bash
read -r -p 'Recovered workroom name: ' recovered
printf '%s\n' "${recovered:?}" >"$proof/recovered-workroom"
cmp "$proof/expected-workroom" "$proof/recovered-workroom"
```

## Part 2: guarded `DeleteAll`

### 6. Record the replacement and prove denial

After recovery record the new installation receipt. Compare `NEW_UID` with that receipt, verify the same cluster ID and set `EXPECTED_REVISION` from the completed install. Keep `NEW_UID` fixed. Obtain independent approval of this specific disposable replacement. Review the protected inventory **before** changing either policy. Set `PROTECTED_SECRETS` to the space-separated administrator Secret names from the installation record, including all pull Secrets and a license only if installed.

```bash
cmp "$proof/expected-workroom" "$proof/recovered-workroom"
approved_platform "${NEW_UID:?}" | jq -e '.spec.deletionPolicy=="RetainData"'
read -ra protected <<<"${PROTECTED_SECRETS:?}"
identities() {
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NS" get "$@" -o custom-columns=KIND:.kind,NAME:.metadata.name,UID:.metadata.uid --no-headers |
    awk '{print $1 "\t" $2 "\t" $3}' | LC_ALL=C sort
}
owned() { identities pvc,secret -l "platform.kamiwaza.ai/uid=${NEW_UID:?}"; }
protected_ids() {
  for name in "${protected[@]}"; do identities secret "$name" || return 1; done | sort
}
check_retained "$NEW_UID"
cp "$proof/retained" "$proof/owned"
owned | cmp "$proof/owned" -
protected_ids >"$proof/protected"
test -s "$proof/owned"
test -s "$proof/protected"
comm -12 "$proof/owned" "$proof/protected" >"$proof/overlap"
test ! -s "$proof/overlap"
roots=kamiwazaextensions.extensions.kamiwaza.ai,extensions.extensions.kamiwaza.ai,modeldeployments.serving.kamiwaza.ai
identities "$roots" >"$proof/roots"
```

Compare every identity with the approved installation record. Stop on missing, overlapping or unexpected entries. Review this abort procedure with the second administrator before continuing:

**Abort before uninstall:** Freeze changes on any failure, lost session or unexpected state. Confirm the approved UID, cluster ID and last successful revision before restoring the original platform values with `helm upgrade "${platform[@]}"` (no destructive overlay). Require `RetainData`, no confirmation and no destructive finalizer. Independently withdraw manager authority using Cleanup, even if the platform restore fails. On drift or unknown release state, do not overwrite another installation. Have the cluster administrator revoke destructive authority immediately and reconcile the failed release. Never leave the window unattended. Once deletion starts, do not retry uninstall or remove finalizers. Keep the administrator present through completion or release-specific incident recovery.

```bash
approved_platform "$NEW_UID" >/dev/null
helm upgrade "${platform[@]}" --set spec.deletionPolicy=DeleteAll
```

Record the new revision. Require current-generation `Blocked=True` with reason `OperationNotAllowed` before granting authority. Never delete in this state.

### 7. Approve destructive cleanup in the operator release

Use a reviewed copy of `operator-values.yaml` with a fresh policy revision. Require the diff to preserve unrelated operations and all other installed settings.

```bash
approved_platform "$NEW_UID" | jq -e '.metadata.generation as $g | any(.status.conditions[];
  .type=="Blocked" and .status=="True" and .reason=="OperationNotAllowed" and .observedGeneration==$g)'
manager_identity
test ! -e "$proof/armed-revision"
timeout -k 10s 6m helm upgrade "${manager[@]}" -f "${APPROVED_OVERLAY:?}" -o json |
  jq -er 'select(.name=="kamiwaza-platform-operator" and .info.status=="deployed") | .version' >"$proof/arming.tmp"
mv "$proof/arming.tmp" "$proof/armed-revision"
OP_REV=$(<"$proof/armed-revision")
```

Both administrator sessions must share this private directory. **Before rollout or Role checks**, the standby operator must load `OP_REV=$(<"$proof/armed-revision")` and run `manager_identity` in the independently pinned session. Wait for acknowledgment. If the receipt is missing, ambiguous or cannot be verified, escalate immediately rather than guessing the revision.

```bash
kubectl --context "$EXPECTED_CONTEXT" -n "$OPERATOR_NS" rollout status deployment/kamiwaza-platform-operator --timeout=5m
kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NS" get role kamiwaza-platform-operator-delete-data
```

On rollout or Role failure, disarm immediately using the saved revision. Otherwise wait for current `DestructiveConfirmationRequired` on the same platform. Abort on timeout.

### 8. Confirm in one isolated update

```bash
GENERATION=$(approved_platform "$NEW_UID" | jq -er '.metadata.generation as $g |
  select(.spec.deletionPolicy=="DeleteAll" and any(.status.conditions[];
    .type=="Blocked" and .status=="True" and .reason=="DestructiveConfirmationRequired" and .observedGeneration==$g)) | $g')
CONFIRMATION="delete:${NEW_UID}:$((GENERATION + 1))"
helm upgrade "${platform[@]}" --set spec.deletionPolicy=DeleteAll --set-string spec.destructiveConfirmation="$CONFIRMATION"
```

Record the new platform revision and wait for current reconciliation. Never recompute approval on drift. Abort if the next checks fail.

### 9. Recheck and delete

**Irreversible:** obtain explicit approval to destroy exactly the recorded owned inventory. Recheck all identities before uninstall.

```bash
owned | diff "$proof/owned" -
protected_ids | diff "$proof/protected" -
identities "$roots" | diff "$proof/roots" -
manager_identity
approved_platform "$NEW_UID" | jq -e --arg token "${CONFIRMATION:?}" --argjson gen "$((GENERATION + 1))" '
  .metadata.generation==$gen and .spec.deletionPolicy=="DeleteAll" and .spec.destructiveConfirmation==$token and
  (.metadata.finalizers | index("platform.kamiwaza.ai/delete-retained-data") != null) and
  any(.status.conditions[]; .type=="Blocked" and .status=="False" and .observedGeneration==$gen)'
helm --kube-context "$EXPECTED_CONTEXT" -n "$NS" uninstall kamiwaza
kubectl --context "$EXPECTED_CONTEXT" -n "$NS" wait --for=delete kamiwazaplatform/kamiwaza --timeout=15m
```

Withdraw destructive manager authority immediately using Cleanup, before running the inventory checks.

### 10. Verify

```bash
while IFS=$'\t' read -r kind name uid; do
  found=$(kubectl --context "$EXPECTED_CONTEXT" -n "$NS" get "$kind" "$name" --ignore-not-found -o jsonpath='{.metadata.uid}')
  if [[ -n $found ]]; then
    printf 'Unexpected %s/%s: recorded %s, current %s\n' "$kind" "$name" "$uid" "$found" >&2
    exit 1
  fi
done < "$proof/owned"
protected_ids | diff "$proof/protected" -
identities "$roots" | diff "$proof/roots" -
```

Require all originally owned names to be absent, even if the labels changed. A reused name needs separate investigation. Independent roots and each protected Secret must retain their original UIDs. These checks do not prove underlying storage erasure.

## Cleanup

Compare the deployed manager revision with the exercise record. Use the saved complete manager values, with a fresh policy revision, not the example overlay. Review the full diff for the original operations and RBAC before applying it.

```bash
manager_identity
restore=$(timeout -k 10s 6m helm upgrade "${manager[@]}" --set-string adminPolicy.revision="${RESTORE_REVISION:?}" -o json |
  jq -er 'select(.info.status=="deployed") | .version')
OP_REV=${restore:?}
manager_identity
kubectl --context "$EXPECTED_CONTEXT" -n "$OPERATOR_NS" rollout status deployment/kamiwaza-platform-operator --timeout=5m
timeout -k 5s 30s helm --kube-context "$EXPECTED_CONTEXT" -n "$OPERATOR_NS" get values kamiwaza-platform-operator --all -o json |
  jq -e '.adminPolicy.operations.deleteAllAllowed==false and .rbac.destructiveCleanup.enabled==false'
remaining=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NS" get role kamiwaza-platform-operator-delete-data --ignore-not-found -o name)
test -z "$remaining"
manager_identity
```

Verify the effective manager policy revision and absence of destructive grants against the baseline. Escalate any failure to the cluster administrator before releasing the change window. Reinstallation is a separate decision.
