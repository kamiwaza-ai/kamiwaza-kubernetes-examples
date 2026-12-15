# HTTP webhook connector

Deploy a native `Extension` with a signed receiver path. The operator verifies the bundle digest and publishes `/hooks` through the platform Envoy edge. Envoy requires platform authorization before the connector validates the webhook signature. A caller that can send only a signature cannot call this protected route.

**Verification:** The [native delivery check](../../VERIFICATION.md#webhook-connector) used a separate client before the queue staging change. The revised queue recovered locally. Admission used the earlier text-log receiver. The SQLite receiver has offline tests only. It still needs admission and a cluster test with the revised bundle and check Job.

## Prerequisites

- A Ready [quickstart platform](../../operator/quickstart/), a working Envoy edge, and RWO storage.
- A short-lived platform credential authorized for this lab route. Supply it from an approved local file. Do not grant an anonymous route or bypass platform authorization.
- The CA that verifies the internal `kamiwaza-envoy` Service certificate. This credential and CA belong to this test only.
- The reviewed Python image in this fixture is pullable by digest.

## 1. Create the test inputs

```bash
set -euo pipefail
kubectl create -f namespace.yaml
(
  umask 077
  keyfile=$(mktemp)
  trap 'rm -f "$keyfile"' EXIT
  openssl rand -hex 32 | tr -d '\n' > "$keyfile"
  kubectl -n kw-webhook create secret generic webhook-signing \
    --from-file=WEBHOOK_SECRET="$keyfile"
)
kubectl -n kw-webhook annotate secret webhook-signing \
  extensions.kamiwaza.ai/bound-extension=webhook-connector \
  extensions.kamiwaza.ai/bound-package-digest=sha256:6c0cd7812c6615c780448827a0c9569dd5bdcc2bbbf87a3da97f816404c01bc1
kubectl -n kw-webhook create secret generic webhook-check-credential \
  --from-file=token="${WEBHOOK_TOKEN_FILE:?Set the authorized lab token file}"
kubectl -n kw-webhook create configmap edge-ca \
  --from-file=ca.crt="${EDGE_CA_FILE:?Set the approved internal edge CA file}"
```

## 2. Install the policy and extension

Copy [operator-values.yaml](operator-values.yaml). Retain the existing watch namespaces, allowed extension namespaces, trust destinations, image prefixes, and domain settings. Merge the `runAsUserByImage` entry for the exact Python digest (UID 65532). Preserve the installed issuer settings, merge lists rather than replacing them and use a new policy revision. Use the same reviewed chart and image pins. If the platform hostname differs from the quickstart default, update `PLATFORM_DOMAIN` in the probe Job. If the namespace differs, update `EDGE_ADDRESS` too.

```bash
helm upgrade kamiwaza-platform-operator "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" -n kamiwaza-examples-system \
  --reuse-values -f operator-values.local.yaml --rollback-on-failure --timeout=10m
kubectl apply --server-side --field-manager=extension-owner -k .
kubectl -n kw-webhook wait --for=condition=Ready extension/webhook-connector --timeout=15m
kubectl -n kw-webhook get extension webhook-connector -o jsonpath='{.status.routes}{"\n"}'
```

Check the `/hooks` route and backend in the Extension status. This is not an `HTTPRoute`. The hostname in the Extension declaration is checked by policy; Envoy matches the native extension route by path on the platform edge.

## 3. Verify delivery and recovery

```bash
set -euo pipefail
check_delivery() {
  job=$(kubectl create --dry-run=client -f webhook-check.yaml -o json |
    jq --arg phase "$1" --arg key "$2" \
      '.spec.template.spec.containers[0].env += [{name:"CHECK_PHASE",value:$phase},{name:"EVENT_KEY",value:$key}]' |
    kubectl create -f - -o name)
  printf 'Check Job: %s\n' "$job"
  if ! kubectl -n kw-webhook wait --for=condition=Complete "$job" --timeout=5m; then
    kubectl -n kw-webhook get "$job" -o jsonpath='{.status.conditions}{"\n"}' || true
    kubectl -n kw-webhook logs "$job" --tail=30 || true
    return 1
  fi
  kubectl -n kw-webhook logs "$job"
}
kubectl -n kw-webhook rollout status deployment/webhook-receiver --timeout=5m
check_delivery normal "$(openssl rand -hex 16)"
```

The receiver now uses a SQLite primary key on a fresh retained volume with local filesystem locking. Preserve any earlier text log separately. The concurrent retry check is offline only.

The Job must refuse an unsigned platform request, refuse a bad signature on an authorized request, and record one delivery after two valid submissions with the same idempotency key. No token or signature belongs in the logs.

Use a fresh key for the outage. First prove that it is absent. If any step fails after scaling down, run `kubectl -n kw-webhook scale deployment/webhook-receiver --replicas=1` from a second terminal and wait for rollout. Do not count a failed check as delivery evidence.

```bash
key=$(openssl rand -hex 16)
check_delivery before "$key"
kubectl -n kw-webhook scale deployment/webhook-receiver --replicas=0
kubectl -n kw-webhook rollout status deployment/webhook-receiver --timeout=2m
kubectl -n kw-webhook get pods -l app.kubernetes.io/name=webhook-receiver -o json |
  jq -e '.items | length == 0'
check_delivery submit "$key"
```

Select the connector Pod by `kamiwaza.ai/extension=webhook-connector,kamiwaza.ai/component=connector`. Check `/hooks/healthz` on port 8080 inside that Pod. Require one queued entry before and after an approved replacement of that test Pod. Confirm the Pod UID changed and the state claim UID did not. Restore the receiver even if a check fails.

```bash
kubectl -n kw-webhook scale deployment/webhook-receiver --replicas=1
kubectl -n kw-webhook rollout status deployment/webhook-receiver --timeout=5m
check_delivery after "$key"
```

Wait for an empty connector queue, then run `check_delivery after "$key"` again. With no other senders and the same SQLite receiver volume, require the final `receiver records` total to exceed the `before` total by exactly one. The new key must account for that record. This rules out additional stored keys, not repeated network attempts.

## Cleanup

The check Jobs expire after ten minutes. Remove their test credentials once no Job uses them. Delete the Extension and test receiver. Keep the namespace and PVCs if you need evidence or preserved data. Remove only this example's policy entries after no workload uses them. Deleting the namespace also deletes its PVCs and Secrets.
