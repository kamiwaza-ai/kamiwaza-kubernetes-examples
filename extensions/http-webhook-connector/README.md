# HTTP webhook connector

Deploy a native `Extension` with a signed receiver path. The operator verifies the bundle digest and publishes `/hooks` through the platform Envoy edge. Envoy requires platform authorization before the connector validates the webhook signature. A caller that can send only a signature cannot call this protected route.

**Verification:** The [native check](../../VERIFICATION.md#webhook-connector) confirmed authorized delivery and recovery after connector replacement. The receiver stored one record per key.

## Prerequisites

- A Ready [quickstart platform](../../operator/quickstart/), a working Envoy edge, and RWO storage.
- A short-lived platform credential authorized for this lab route. Supply it from an approved local file. Do not grant an anonymous route or bypass platform authorization.
- The CA that verifies the internal `kamiwaza-envoy` Service certificate for its Service DNS name. Check the issuer. In the lab, cert-manager issued this certificate independently of the transport Server CA.
- A runtime that supports Pod user namespaces. If the runtime refuses the `sysfs` mount, stop. Do not disable `hostUsers: false`.
- The reviewed Python image in this fixture is pullable by digest.

## 1. Create the test inputs

Set `INSTALLATION_RECORD` and `MANAGER_RECORD` to the original quickstart installation and manager receipts. Use one exclusive change window and the same shell. On a failed or ambiguous write, retain the fixture receipts. Inspect the original objects before any retry.

```bash
set -euo pipefail
umask 077
fixture=$(mktemp -d)
printf 'Private webhook receipts: %s\n' "$fixture"
fixture_client=(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s)
installation_target() {
  local ns uid platform manager manager_ns deployment
  ns=$(jq -er '.namespace | select(length>0)' "${INSTALLATION_RECORD:?}")
  uid=$("${fixture_client[@]}" get namespace "$ns" -o jsonpath='{.metadata.uid}')
  platform=$("${fixture_client[@]}" -n "$ns" get kamiwazaplatform kamiwaza -o jsonpath='{.metadata.uid}')
  jq -e --arg c "$EXPECTED_CONTEXT" --arg n "${uid:?}" --arg p "${platform:?}" '
    .context==$c and .namespaceUID==$n and .platformUID==$p' "$INSTALLATION_RECORD" >/dev/null
  manager=$(jq -er '.namespace | select(length>0)' "${MANAGER_RECORD:?}")
  manager_ns=$("${fixture_client[@]}" get namespace "$manager" -o jsonpath='{.metadata.uid}')
  deployment=$("${fixture_client[@]}" -n "$manager" get deployment kamiwaza-platform-operator -o jsonpath='{.metadata.uid}')
  jq -e --arg c "$EXPECTED_CONTEXT" --arg n "${manager_ns:?}" --arg d "${deployment:?}" '
    .context==$c and .namespaceUID==$n and .deploymentUID==$d' "$MANAGER_RECORD" >/dev/null
}
fixture_target() {
  installation_target
  test "$("${fixture_client[@]}" get namespace kw-webhook -o jsonpath='{.metadata.uid}')" = "${fixture_uid:?}"
}
installation_target
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s create -f namespace.yaml -o jsonpath='{.metadata.uid}' >"$fixture/namespace.uid"
fixture_uid=$(<"$fixture/namespace.uid")
(
  umask 077
  keyfile=$(mktemp)
  trap 'rm -f "$keyfile"' EXIT
  openssl rand -hex 32 | tr -d '\n' > "$keyfile"
  fixture_target
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n kw-webhook create secret generic webhook-signing \
    --from-file=WEBHOOK_SECRET="$keyfile"
)
fixture_target
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n kw-webhook annotate secret webhook-signing \
  extensions.kamiwaza.ai/bound-extension=webhook-connector \
  extensions.kamiwaza.ai/bound-package-digest=sha256:6c0cd7812c6615c780448827a0c9569dd5bdcc2bbbf87a3da97f816404c01bc1
fixture_target
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n kw-webhook create secret generic webhook-check-credential \
  --from-file=token="${WEBHOOK_TOKEN_FILE:?Set the authorized lab token file}"
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n kw-webhook create configmap edge-ca \
  --from-file=ca.crt="${EDGE_CA_FILE:?Set the approved internal edge CA file}"
```

## 2. Install the policy and extension

Copy [operator-values.yaml](operator-values.yaml). Retain the existing watch namespaces, allowed extension namespaces, trust destinations, image prefixes, and domain settings. Merge the `runAsUserByImage` entry for the exact Python digest (UID 65532). Preserve the installed issuer settings, merge lists rather than replacing them and use a new policy revision. Use the same reviewed chart and image pins. If the platform hostname differs from the quickstart default, update `PLATFORM_DOMAIN` in the probe Job. If the namespace differs, update `EDGE_ADDRESS` too.

```bash
set -euo pipefail
# Use the original quickstart manager.json and independently approved current revision.
ns=kamiwaza-examples-system
operator=kamiwaza-platform-operator
admin=(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$ns")
ns_uid=$("${admin[@]}" get namespace "$ns" -o jsonpath='{.metadata.uid}')
uid=$("${admin[@]}" get deployment "$operator" -o jsonpath='{.metadata.uid}')
jq -e --arg c "$EXPECTED_CONTEXT" --arg n "$ns" --arg r "$operator" --arg ns "${ns_uid:?}" --arg uid "${uid:?}" '
  .context==$c and .namespace==$n and .release==$r and .namespaceUID==$ns and .deploymentUID==$uid' "${MANAGER_RECORD:?}"
helm --kube-context "$EXPECTED_CONTEXT" -n "$ns" history "$operator" --max 1 -o json |
  jq -e --arg v "${MANAGER_REVISION:?}" 'length==1 and .[0].status=="deployed" and (.[0].revision|tostring)==$v'
case "${CHART_REPOSITORY:?Set the reviewed quickstart chart source}" in
  oci://*) chart_version_args=(--version "${CHART_VERSION:?Set the exact reviewed chart version}") ;;
  /*) chart_version_args=() ;;
  *) echo 'Use the approved OCI source or absolute pinned chart directory.' >&2; exit 1 ;;
esac
helm --kube-context "$EXPECTED_CONTEXT" upgrade kamiwaza-platform-operator "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" -n kamiwaza-examples-system \
  --reuse-values -f operator-values.local.yaml --rollback-on-failure --timeout=10m
fixture_target
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s apply --server-side --field-manager=extension-owner -k .
kubectl --context "${EXPECTED_CONTEXT:?}" -n kw-webhook wait --for=condition=Ready extension/webhook-connector --timeout=15m
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kw-webhook get extension webhook-connector -o jsonpath='{.status.routes}{"\n"}'
```

Check the `/hooks` route and backend in the Extension status. This is not an `HTTPRoute`. The hostname in the Extension declaration is checked by policy; Envoy matches the native extension route by path on the platform edge.

## 3. Verify delivery and recovery

```bash
set -euo pipefail
umask 077
checks=$(mktemp -d)
printf 'Private Job receipts: %s\n' "$checks"
check_delivery() {
  local job receipt uid run
  run=$(openssl rand -hex 16)
  printf '%s\t%s\n' "${run:?}" "$1" >>"$checks/submissions"
  receipt=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s create --dry-run=client -f webhook-check.yaml -o json |
    jq --arg phase "$1" --arg key "$2" --arg run "$run" \
      '.metadata.labels["examples.kamiwaza.ai/run"]=$run | .spec.template.spec.containers[0].env += [{name:"CHECK_PHASE",value:$phase},{name:"EVENT_KEY",value:$key}]' |
    kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s create -f - -o json | jq -e '{name:.metadata.name,uid:.metadata.uid}')
  job=$(jq -er .name <<<"$receipt")
  uid=$(jq -er .uid <<<"$receipt")
  printf '%s\n' "$receipt" >"$checks/$job.json"
  printf 'Check Job: %s UID %s\n' "$job" "$uid"
  job="job/$job"
  if ! kubectl --context "${EXPECTED_CONTEXT:?}" -n kw-webhook wait --for=condition=Complete "$job" --timeout=5m; then
    printf 'Check failed. Keep the receipt for UID-checked cleanup.\n' >&2
    return 1
  fi
  test "$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kw-webhook get "$job" -o jsonpath='{.metadata.uid}')" = "$uid"
  timeout -k 5s 30s kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kw-webhook logs "$job" || {
    echo "Job log incomplete. Keep $checks" >&2; return 1
  }
}
kubectl --context "${EXPECTED_CONTEXT:?}" -n kw-webhook rollout status deployment/webhook-receiver --timeout=5m
check_delivery normal "$(openssl rand -hex 16)"
```

On a write timeout, keep the receipts. Match each ID in `submissions` to Jobs in `kw-webhook` by the label `examples.kamiwaza.ai/run`. Reconcile the generated name, UID and receiver result with the administrator before retrying. A lost response does not mean delivery failed. Never delete by label.

The receiver now uses a SQLite primary key on a fresh retained volume with local filesystem locking. Preserve any earlier text log separately. The concurrent retry check is offline only.

The Job must refuse an unsigned platform request, refuse a bad signature on an authorized request, and record one delivery after two valid submissions with the same idempotency key. No token or signature belongs in the logs.

Before disruption, record the receiver UID from the approved fixture deployment. Give the standby operator the same approved `EXPECTED_CONTEXT` and `RECEIVER_UID` privately. Load this function in both shells. Stop if either operator cannot verify the original receiver. Use `receiver_replicas 1` immediately in the standby terminal if a failure interrupts recovery. Do not count failed checks as delivery evidence.

```bash
set -euo pipefail
receiver_replicas() {
  local patch
  test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
  patch=$(jq -cn --arg uid "${RECEIVER_UID:?}" --argjson replicas "$1" '
    [{op:"test",path:"/metadata/uid",value:$uid},{op:"replace",path:"/spec/replicas",value:$replicas}]')
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kw-webhook patch deployment webhook-receiver --type=json -p "$patch"
  kubectl --context "$EXPECTED_CONTEXT" -n kw-webhook rollout status deployment/webhook-receiver --timeout=5m
  if [[ $1 == 0 ]]; then
    # A completed scale-down can still have terminating Pods.
    kubectl --context "$EXPECTED_CONTEXT" -n kw-webhook wait --for=delete pods \
      -l app.kubernetes.io/name=webhook-receiver --timeout=2m
  fi
  test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kw-webhook get deployment webhook-receiver -o jsonpath='{.metadata.uid}')" = "$RECEIVER_UID"
}
test "$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kw-webhook get deployment webhook-receiver -o jsonpath='{.metadata.uid}')" = "${RECEIVER_UID:?}"
```

Use a fresh key. First prove it is absent.

```bash
key=$(openssl rand -hex 16)
check_delivery before "$key"
receiver_replicas 0
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kw-webhook get pods -l app.kubernetes.io/name=webhook-receiver -o json |
  jq -e '.items | length == 0'
check_delivery submit "$key"
```

Select the connector Pod by `kamiwaza.ai/extension=webhook-connector,kamiwaza.ai/component=connector`. Check `/hooks/healthz` on port 8080 inside that Pod. Require one queued entry before and after an approved replacement of that test Pod. Confirm the Pod UID changed and the state claim UID did not. Restore the receiver even if a check fails.

```bash
receiver_replicas 1
check_delivery after "$key"
```

Wait for an empty connector queue, then run `check_delivery after "$key"` again. With no other senders and the same SQLite receiver volume, require the final `receiver records` total to exceed the `before` total by exactly one. The new key must account for that record. This rules out additional stored keys, not repeated network attempts.

## Cleanup

Jobs have a four-minute active deadline and expire ten minutes after completion. For each remaining Job, including timeouts, use its saved receipt and the original approved context. Do not remove a replacement. Stop on denied reads or mismatched identities.

```bash
set -euo pipefail
test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
name=$(jq -er .name "${CHECK_RECEIPT:?}")
uid=$(jq -er .uid "$CHECK_RECEIPT")
[[ $name =~ ^webhook-check-[a-z0-9]+$ ]]
printf 'Checking cleanup target. Keep %s on failure.\n' "$CHECK_RECEIPT"
current=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kw-webhook get job "$name" --ignore-not-found -o jsonpath='{.metadata.uid}')
if [[ -n $current ]]; then
  test "$current" = "${uid:?}"
  jq -n --arg uid "$uid" '{apiVersion:"v1",kind:"DeleteOptions",propagationPolicy:"Foreground",preconditions:{uid:$uid}}' |
    kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s delete --raw "/apis/batch/v1/namespaces/kw-webhook/jobs/$name" -f - >/dev/null
  kubectl --context "${EXPECTED_CONTEXT:?}" -n kw-webhook wait --for=delete "job/$name" --timeout=2m
fi
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kw-webhook get pods -l "batch.kubernetes.io/controller-uid=$uid" -o json | jq -e '.items==[]'
```

Remove the test credentials only after every Job and dependent Pod is gone. Delete the Extension and test receiver. Keep the namespace and PVCs if you need evidence or preserved data. Remove only this example's policy entries after no workload uses them. Deleting the namespace also deletes its PVCs and Secrets.
