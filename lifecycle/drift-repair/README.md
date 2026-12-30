# Managed workload drift repair

> [The native installation replaced the frontend in 33.4 seconds. This measures recovery, not downtime.](../../VERIFICATION.md#drift-repair)

Prove that the operator restores a replaceable platform Deployment after deletion. Retained Secrets must not rotate. Completed lifecycle Jobs must not run again.

**Tags:** #operator #day2 #drift-repair #reconciliation

This scenario intentionally deletes a Deployment. Use it only on a disposable installation or during an approved resilience exercise. Do not select PostgreSQL, etcd, or another stateful workload.

Deleting a Deployment is a test action, not an operating procedure. Normal configuration changes go through the Helm releases (ADR-0066).

## Prerequisites

- A disposable [quickstart platform](../../quickstart/platform/) in `kamiwaza-examples` with `Ready=True`. The check interrupts one application workload.
- No install, upgrade, adoption, or deletion is in progress: `Progressing=False` and `status.activeTransition` is empty.
- You can read Secrets metadata in the platform namespace. Do not print Secret data.

## 1. Capture the stable baseline

Set `EXPECTED_CONTEXT`, `APPROVED_NS_UID` and `APPROVED_PLATFORM_UID` from the installation record.

```bash
set -euo pipefail
NS=kamiwaza-examples
proof=$(mktemp -d)
TARGET_DEPLOYMENT=frontend
selected_deployment() {
  local ns platform
  ns=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s get namespace "$NS" -o jsonpath='{.metadata.uid}') || return 1
  test "$ns" = "${APPROVED_NS_UID:?}" || return 1
  platform=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NS" get kamiwazaplatform kamiwaza -o jsonpath='{.metadata.uid}') || return 1
  test "$platform" = "${APPROVED_PLATFORM_UID:?}" || return 1
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NS" get deployment "$TARGET_DEPLOYMENT" -o json |
    jq -er --arg owner "$platform" --arg context "$EXPECTED_CONTEXT" --arg ns "$ns" '
      select(.metadata.deletionTimestamp==null and any(.metadata.ownerReferences[];
        .controller and .kind=="KamiwazaPlatform" and .uid==$owner)) |
      [$context,$ns,$owner,.metadata.name,.metadata.uid]|@tsv'
}
platform_baseline() {
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NS" get kamiwazaplatform kamiwaza -o json |
    jq -er --arg uid "$APPROVED_PLATFORM_UID" '.metadata.generation as $g |
      select(.metadata.uid==$uid and .status.observedGeneration==$g and (.status.currentVersion|length)>0 and
        any(.status.conditions[]; .type=="Ready" and .status=="True" and .observedGeneration==$g)) |
      [$g,.status.currentVersion]|@tsv'
}
selected_deployment >"$proof/selected"
platform_baseline >"$proof/platform"
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get kamiwazaplatform kamiwaza \
  -o custom-columns=GENERATION:.metadata.generation,OBSERVED:.status.observedGeneration,CURRENT:.status.currentVersion,READY:'.status.conditions[?(@.type=="Ready")].status'
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get deployments \
  -l app.kubernetes.io/managed-by=kamiwaza-platform-operator,platform.kamiwaza.ai/controller-domain=platform \
  -L app.kubernetes.io/component
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get jobs \
  -l app.kubernetes.io/managed-by=kamiwaza-platform-operator \
  -o custom-columns=NAME:.metadata.name,UID:.metadata.uid,COMPLETIONS:.status.succeeded \
  > "$proof"/drift-jobs-before.txt
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get secrets \
  -l platform.kamiwaza.ai/cluster-id \
  -o custom-columns=NAME:.metadata.name,UID:.metadata.uid,VERSION:.metadata.resourceVersion \
  > "$proof"/drift-secrets-before.txt
kubectl --context "${EXPECTED_CONTEXT:?}" get kamiwazaextensions.extensions.kamiwaza.ai,extensions.extensions.kamiwaza.ai,modeldeployments.serving.kamiwaza.ai \
  -n "${NS}" -o custom-columns=KIND:.kind,NAME:.metadata.name,UID:.metadata.uid,GENERATION:.metadata.generation \
  > "$proof"/drift-roots-before.txt
```

The Secret command prints names and metadata only.

## 2. Delete one replaceable Deployment

Review the frontend UID in `$proof/selected`. Use only that stateless workload. Stop on any identity change.

```bash
platform_baseline | cmp "$proof/platform" -
selected_deployment | cmp "$proof/selected" -
OLD_UID=$(cut -f5 "$proof/selected")
jq -n --arg uid "${OLD_UID:?}" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s delete --raw "/apis/apps/v1/namespaces/$NS/deployments/$TARGET_DEPLOYMENT" -f - >/dev/null
```

## 3. Observe recovery

The operator watches its owned Deployments. It recreates the missing object in the next reconcile.

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" wait --for=create "deployment/${TARGET_DEPLOYMENT}" --timeout=5m
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" rollout status "deployment/${TARGET_DEPLOYMENT}" --timeout=10m
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=10m
selected_deployment >"$proof/recovered"
cut -f1-4 "$proof/selected" | cmp - <(cut -f1-4 "$proof/recovered")
NEW_UID=$(cut -f5 "$proof/recovered")
test "${OLD_UID:?}" != "${NEW_UID:?}"
platform_baseline | cmp "$proof/platform" -
```

After rollout, verify a real request to the recovered workload through Envoy.

## 4. Verify invariants

Run the baseline commands again into `*-after.txt` files, then compare:

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get jobs -l app.kubernetes.io/managed-by=kamiwaza-platform-operator \
  -o custom-columns=NAME:.metadata.name,UID:.metadata.uid,COMPLETIONS:.status.succeeded \
  > "$proof"/drift-jobs-after.txt
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get secrets -l platform.kamiwaza.ai/cluster-id \
  -o custom-columns=NAME:.metadata.name,UID:.metadata.uid,VERSION:.metadata.resourceVersion \
  > "$proof"/drift-secrets-after.txt
kubectl --context "${EXPECTED_CONTEXT:?}" get kamiwazaextensions.extensions.kamiwaza.ai,extensions.extensions.kamiwaza.ai,modeldeployments.serving.kamiwaza.ai \
  -n "${NS}" -o custom-columns=KIND:.kind,NAME:.metadata.name,UID:.metadata.uid,GENERATION:.metadata.generation \
  > "$proof"/drift-roots-after.txt
diff "$proof"/drift-jobs-before.txt "$proof"/drift-jobs-after.txt
diff "$proof"/drift-secrets-before.txt "$proof"/drift-secrets-after.txt
diff "$proof"/drift-roots-before.txt "$proof"/drift-roots-after.txt
```

Pass criteria:

- The deleted Deployment exists again with a new UID and is available.
- `Ready=True` and `status.observedGeneration` equals the unchanged `metadata.generation`.
- `status.currentVersion` is unchanged.
- All three diffs are empty. Secret UIDs and resource versions did not change. No completed Job ran again. Extension and model roots did not change.

## Optional: manager restart

Use `MANAGER_RECORD` from quickstart and the approved current `RESTART_REVISION`. Restart the manager. Reconciliation must derive the next action from Kubernetes state, not from memory in the process.

```bash
set -euo pipefail
manager_record=${MANAGER_RECORD:?Select manager.json from the original quickstart receipt directory}
jq -e --arg context "${EXPECTED_CONTEXT:?}" 'select(.context==$context and .namespace=="kamiwaza-examples-system" and .release=="kamiwaza-platform-operator")' "$manager_record" >/dev/null
MANAGER_NS_UID=$(jq -er .namespaceUID "$manager_record")
MANAGER_UID=$(jq -er '.deploymentUID | strings | select(length>0)' "$manager_record")
MANAGER_REVISION=$(jq -er .revision "$manager_record")
manager=(helm --kube-context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples-system)
manager_check() {
  test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace kamiwaza-examples-system -o jsonpath='{.metadata.uid}')" = "${MANAGER_NS_UID:?}"
  test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kamiwaza-examples-system get deployment kamiwaza-platform-operator -o jsonpath='{.metadata.uid}')" = "${MANAGER_UID:?}"
  "${manager[@]}" history kamiwaza-platform-operator --max 1 -o json |
    jq -e --arg rev "${1:?}" 'length==1 and (.[0].revision|tostring)==$rev and .[0].status=="deployed"' >/dev/null
}
manager_check "${RESTART_REVISION:?}"
k=(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kamiwaza-examples-system)
restart=$("${k[@]}" get deployment kamiwaza-platform-operator -o json |
  jq -ec --arg uid "$MANAGER_UID" --arg now "$(date -u +%FT%TZ)" '
    select(.metadata.uid==$uid and .metadata.deletionTimestamp==null) |
    [{op:"test",path:"/metadata/uid",value:$uid},
     {op:"test",path:"/metadata/resourceVersion",value:.metadata.resourceVersion},
     {op:"add",path:"/spec/template/metadata/annotations",
      value:((.spec.template.metadata.annotations // {}) + {"kubectl.kubernetes.io/restartedAt":$now})}]')
manager_check "$RESTART_REVISION"
"${k[@]}" patch deployment kamiwaza-platform-operator --type=json -p "$restart"
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples-system rollout status deployment/kamiwaza-platform-operator --timeout=5m
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=10m
```

Repeat step 4. The diffs must stay empty.

On a write timeout keep the original UID receipt. Inspect the result before retrying; the API may already have accepted the change.

## Cleanup

None. The operator restored the only object the test deleted.
