# Managed workload drift repair

> [An earlier lab recovered the frontend. Native replacement is untested.](../../VERIFICATION.md#drift-repair)

Prove that the operator restores a replaceable platform Deployment after deletion. Retained Secrets must not rotate. Completed lifecycle Jobs must not run again.

**Tags:** #operator #day2 #drift-repair #reconciliation

This scenario intentionally deletes a Deployment. Use it only on a disposable installation or during an approved resilience exercise. Do not select PostgreSQL, etcd, or another stateful workload.

Deleting a Deployment is a test action, not an operating procedure. Normal configuration changes go through the Helm releases (ADR-0066).

## Prerequisites

- A disposable [quickstart platform](../quickstart/) in `kamiwaza-examples` with `Ready=True`. The check interrupts one application workload.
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
kubectl --context "${EXPECTED_CONTEXT:?}" get kamiwazaextensions.extensions.kamiwaza.io,extensions.extensions.kamiwaza.io,modeldeployments.serving.kamiwaza.io \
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
  kubectl --context "${EXPECTED_CONTEXT:?}" delete --raw "/apis/apps/v1/namespaces/$NS/deployments/$TARGET_DEPLOYMENT" -f - >/dev/null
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
kubectl --context "${EXPECTED_CONTEXT:?}" get kamiwazaextensions.extensions.kamiwaza.io,extensions.extensions.kamiwaza.io,modeldeployments.serving.kamiwaza.io \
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

Restart the manager. Reconciliation must derive the next action from Kubernetes state, not from memory in the process.

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples-system rollout restart deployment/kamiwaza-platform-operator
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples-system rollout status deployment/kamiwaza-platform-operator --timeout=5m
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=10m
```

Repeat step 4. The diffs must stay empty.

## Cleanup

None. The operator restored the only object the test deleted.
