# HTTP webhook connector

Deploy a native `Extension` with a signed receiver path. The operator verifies the bundle digest and publishes `/hooks` through the platform Envoy edge. Envoy requires platform authorization before the connector validates the webhook signature. A caller that can send only a signature cannot call this protected route.

**Verification:** The protected route rejected missing authorization and invalid signatures. A queued event survived connector replacement while the receiver was down. The [live check](../../VERIFICATION.md) used a loopback client instead of the check Job.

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
  extensions.kamiwaza.ai/bound-package-digest=sha256:7c0dc9e0ee7fa8cedb06df3325f52830a4a963c76d8cbec3de7b40ae96f60b44
kubectl -n kw-webhook create secret generic webhook-check-credential \
  --from-file=token="${WEBHOOK_TOKEN_FILE:?Set the authorized lab token file}"
kubectl -n kw-webhook create configmap edge-ca \
  --from-file=ca.crt="${EDGE_CA_FILE:?Set the approved internal edge CA file}"
```

## 2. Install the policy and extension

Copy [operator-values.yaml](operator-values.yaml). Retain the existing watch namespaces, allowed extension namespaces, trust destinations, image prefixes, and domain settings. Add the entries in the fragment and use a new admin policy revision. Use the same reviewed chart and image pins. If the platform hostname differs from the quickstart default, update `PLATFORM_DOMAIN` in the probe Job. If the namespace differs, update `EDGE_ADDRESS` too.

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
  kubectl -n kw-webhook wait --for=condition=Complete "$job" --timeout=5m
  kubectl -n kw-webhook logs "$job"
}
kubectl -n kw-webhook rollout status deployment/webhook-receiver --timeout=5m
check_delivery normal "$(openssl rand -hex 16)"
```

The Job must refuse an unsigned platform request, refuse a bad signature on an authorized request, and record one delivery after two valid submissions with the same idempotency key. No token or signature belongs in the logs.

Use a fresh key for the outage. First prove that it is absent. Run the submit phase only after the receiver stops. It does not query the offline receiver.

```bash
key=$(openssl rand -hex 16)
check_delivery before "$key"
kubectl -n kw-webhook scale deployment/webhook-receiver --replicas=0
kubectl -n kw-webhook rollout status deployment/webhook-receiver --timeout=2m
kubectl -n kw-webhook get pod -l app.kubernetes.io/name=webhook-receiver
# Stop if any receiver Pod is still present.
check_delivery submit "$key"
```

Select the connector Pod by `kamiwaza.ai/extension=webhook-connector,kamiwaza.ai/component=connector`. Check `/hooks/healthz` on port 8080 inside that Pod. Require one queued entry before and after an approved replacement of that test Pod. Confirm the Pod UID changed and the state claim UID did not. Restore the receiver even if a check fails.

```bash
kubectl -n kw-webhook scale deployment/webhook-receiver --replicas=1
kubectl -n kw-webhook rollout status deployment/webhook-receiver --timeout=5m
check_delivery after "$key"
```

Require one stored record and an empty connector queue. The receiver deduplicates by key. One stored record does not prove a single network attempt.

## Cleanup

The check Jobs expire after ten minutes. Remove their test credentials once no Job uses them. Delete the Extension and test receiver. Keep the namespace and PVCs if you need evidence or preserved data. Remove only this example's policy entries after no workload uses them. Deleting the namespace also deletes its PVCs and Secrets.
