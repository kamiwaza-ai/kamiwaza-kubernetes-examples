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

```bash
set -euo pipefail
NS=kamiwaza-examples
proof=$(mktemp -d)
kubectl -n "${NS}" get kamiwazaplatform kamiwaza \
  -o custom-columns=GENERATION:.metadata.generation,OBSERVED:.status.observedGeneration,CURRENT:.status.currentVersion,READY:'.status.conditions[?(@.type=="Ready")].status'
kubectl -n "${NS}" get deployments \
  -l app.kubernetes.io/managed-by=kamiwaza-platform-operator,platform.kamiwaza.ai/controller-domain=platform \
  -L app.kubernetes.io/component
kubectl -n "${NS}" get jobs \
  -l app.kubernetes.io/managed-by=kamiwaza-platform-operator \
  -o custom-columns=NAME:.metadata.name,UID:.metadata.uid,COMPLETIONS:.status.succeeded \
  > "$proof"/drift-jobs-before.txt
kubectl -n "${NS}" get secrets \
  -l platform.kamiwaza.ai/cluster-id \
  -o custom-columns=NAME:.metadata.name,UID:.metadata.uid,VERSION:.metadata.resourceVersion \
  > "$proof"/drift-secrets-before.txt
kubectl get kamiwazaextensions.extensions.kamiwaza.io,extensions.extensions.kamiwaza.io,modeldeployments.serving.kamiwaza.io \
  -n "${NS}" -o custom-columns=KIND:.kind,NAME:.metadata.name,UID:.metadata.uid,GENERATION:.metadata.generation \
  > "$proof"/drift-roots-before.txt
```

The Secret command prints names and metadata only.

## 2. Delete one replaceable Deployment

Choose a stateless Deployment from the list. `frontend` is a good choice: it holds no data and serves only the web interface.

```bash
TARGET_DEPLOYMENT=frontend
OLD_UID="$(kubectl -n "${NS}" get deployment "${TARGET_DEPLOYMENT}" -o jsonpath='{.metadata.uid}')"
jq -n --arg uid "${OLD_UID:?}" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
  kubectl delete --raw "/apis/apps/v1/namespaces/$NS/deployments/$TARGET_DEPLOYMENT" -f - >/dev/null
```

## 3. Observe recovery

The operator watches its owned Deployments. It recreates the missing object in the next reconcile.

```bash
kubectl -n "${NS}" wait --for=create "deployment/${TARGET_DEPLOYMENT}" --timeout=5m
kubectl -n "${NS}" rollout status "deployment/${TARGET_DEPLOYMENT}" --timeout=10m
kubectl -n "${NS}" wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=10m
NEW_UID="$(kubectl -n "${NS}" get deployment "${TARGET_DEPLOYMENT}" -o jsonpath='{.metadata.uid}')"
test "${OLD_UID}" != "${NEW_UID}"
```

After rollout, verify a real request to the recovered workload through Envoy.

## 4. Verify invariants

Run the baseline commands again into `*-after.txt` files, then compare:

```bash
kubectl -n "${NS}" get jobs -l app.kubernetes.io/managed-by=kamiwaza-platform-operator \
  -o custom-columns=NAME:.metadata.name,UID:.metadata.uid,COMPLETIONS:.status.succeeded \
  > "$proof"/drift-jobs-after.txt
kubectl -n "${NS}" get secrets -l platform.kamiwaza.ai/cluster-id \
  -o custom-columns=NAME:.metadata.name,UID:.metadata.uid,VERSION:.metadata.resourceVersion \
  > "$proof"/drift-secrets-after.txt
kubectl get kamiwazaextensions.extensions.kamiwaza.io,extensions.extensions.kamiwaza.io,modeldeployments.serving.kamiwaza.io \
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
kubectl -n kamiwaza-examples-system rollout restart deployment/kamiwaza-platform-operator
kubectl -n kamiwaza-examples-system rollout status deployment/kamiwaza-platform-operator --timeout=5m
kubectl -n "${NS}" wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=10m
```

Repeat step 4. The diffs must stay empty.

## Cleanup

None. The operator restored the only object the test deleted.
