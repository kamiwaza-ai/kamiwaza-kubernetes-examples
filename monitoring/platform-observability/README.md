# Platform observability

> [Counter Jobs measured new telemetry before the outage and after replacement. The signed-in deployment API returned 200 during the outage in Kind.](../../VERIFICATION.md#platform-observability)

Send platform OTLP telemetry to one administrator-approved sink. Chart the
operator's own Prometheus metrics. The included collector is bounded test
infrastructure, not a production backend.

**Tags:** #monitoring #opentelemetry #otlp #prometheus

## How it works

- The administrator approves the sink `scenario-collector` in
  `adminPolicy.observability.approvedSinks`. The sink entry holds the endpoint
  and the protocol.
- The platform selects the sink by name: `spec.observability.mode: External`
  and `spec.observability.sinkRef.name: scenario-collector`.
- The operator writes `OTEL_EXPORTER_OTLP_ENDPOINT`,
  `OTEL_EXPORTER_OTLP_PROTOCOL`, and `OTEL_SDK_DISABLED=false` into the Core
  configuration. The observability component reports
  `ExternalTelemetryReady`.
- The operator never installs, upgrades, or deletes a collector, a dashboard
  service, or a credential for them.

## Prerequisites

- The [fresh platform quickstart](../../operator/quickstart/) inputs. This
  scenario adds one overlay to release 1 and one overlay to release 2.

## Files

| File                                         | Owner         | Purpose                                                   |
| -------------------------------------------- | ------------- | --------------------------------------------------------- |
| [operator-values.yaml](operator-values.yaml) | Administrator | Release 1 overlay: allow `External`, approve the sink     |
| [platform-values.yaml](platform-values.yaml) | Operator user | Release 2 overlay: select the sink                        |
| [collector.yaml](collector.yaml)             | Tester        | Bounded OpenTelemetry Collector with a debug exporter     |
| [telemetry-check.yaml](telemetry-check.yaml) | Tester        | Job that waits for accepted OTLP signals at the collector |
| [dashboard.yaml](dashboard.yaml)             | Administrator | Grafana dashboard for the operator metrics                |
| [kustomization.yaml](kustomization.yaml)     | Tester        | Applies the collector and dashboard, not the timed check  |

## 1. Start the collector

```bash
set -euo pipefail
umask 077
collector_receipts=$(mktemp)
printf 'Collector receipts: %s\n' "$collector_receipts"
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s create -f collector.yaml -o jsonpath='{.kind}{" "}{.metadata.name}{" "}{.metadata.uid}{"\n"}' >"$collector_receipts"
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples rollout status deployment/otel-collector --timeout=5m
```

## 2. Approve the sink

Record both installed release revisions. Use `operator-values.yaml` as a reference. Merge the collector into the complete installed `approvedSinks` list and preserve existing modes. Choose a new `adminPolicy.revision`. Review the effective diff. Stop if any other policy, watch, image or sink changes, or if another revision intervenes.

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
sink_revision=$(helm --kube-context "$EXPECTED_CONTEXT" upgrade kamiwaza-platform-operator "${OPERATOR_CHART:?Set the installed operator chart path}" \
  --namespace kamiwaza-examples-system --reuse-values \
  --values "${SINK_VALUES:?Set the reviewed site overlay}" \
  --rollback-on-failure --timeout=10m -o json | jq -er 'select(.info.status=="deployed") | .version')
```

## 3. Select the sink

Run from `monitoring/platform-observability` in both shells so jq can load [the endpoint checks](../../networking/endpoints.jq). A write timeout leaves the result unknown. Keep creation receipts and reconcile before retrying. Only change a dedicated test platform with export disabled. Preserve all other release values.

```bash
COLLECTOR_UID=$(awk '$1=="Deployment" && $2=="otel-collector" {print $3}' "${collector_receipts:?}")
SERVICE_UID=$(awk '$1=="Service" && $2=="otel-collector" {print $3}' "$collector_receipts")
collector_client=(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples)
collector_id() {
  local pod rs rs_uid uid targets
  pod=$("${collector_client[@]}" get pods -l app.kubernetes.io/name=otel-collector -o json |
    jq -ec 'select(.items|length==1) | .items[0] | select(.metadata.deletionTimestamp==null and
      any(.status.conditions[]?; .type=="Ready" and .status=="True") and
      any(.status.containerStatuses[]?; .name=="collector" and .ready==true))') || return 1
  uid=$(jq -er .metadata.uid <<<"$pod") || return 1
  rs=$(jq -ec '.metadata.ownerReferences[] | select(.controller and .kind=="ReplicaSet")' <<<"$pod") || return 1
  rs_uid=$(jq -er .uid <<<"$rs") || return 1
  "${collector_client[@]}" get replicaset "$(jq -er .name <<<"$rs")" -o json |
    jq -e --arg rs "$rs_uid" --arg owner "${COLLECTOR_UID:?}" '
      .metadata.uid==$rs and any(.metadata.ownerReferences[]; .controller and .kind=="Deployment" and .uid==$owner)' >/dev/null || return 1
  test "$("${collector_client[@]}" get deployment otel-collector -o jsonpath='{.metadata.uid}')" = "$COLLECTOR_UID" || return 1
  "${collector_client[@]}" get service otel-collector -o json |
    jq -L ../../networking -e --arg uid "${SERVICE_UID:?}" '
      include "endpoints"; approved_service($uid; {"app.kubernetes.io/name":"otel-collector"}) and
      any(.spec.ports[]; .name=="otlp-http" and .port==4318 and (.targetPort // .port)==4318 and .protocol=="TCP") and
      any(.spec.ports[]; .name=="metrics" and .port==8888 and (.targetPort // .port)==8888 and .protocol=="TCP")' >/dev/null || return 1
  targets=$("${collector_client[@]}" get endpointslices -l kubernetes.io/service-name=otel-collector -o json |
    jq -L ../../networking -ec --arg service "$SERVICE_UID" --argjson pod "$pod" '
      include "endpoints"; (ready_targets($service; "kamiwaza-examples"; "otlp-http"; 4318) +
        ready_targets($service; "kamiwaza-examples"; "metrics"; 8888)) |
      select(all(.[]; matches_pod($pod)))') || return 1
  jq -er --argjson targets "$targets" '[.metadata.uid,(.status.containerStatuses[] | select(.name=="collector") | .restartCount),($targets|tojson)] | @tsv' <<<"$pod"
}
shopt -s inherit_errexit
NS=kamiwaza-examples
client=(kubectl --context "${EXPECTED_CONTEXT:?}" -n "$NS")
platform_target() {
  local ns_uid platform_uid
  test "$(kubectl config current-context)" = "$EXPECTED_CONTEXT"
  ns_uid=$("${client[@]}" --request-timeout=15s get namespace "$NS" -o jsonpath='{.metadata.uid}')
  platform_uid=$("${client[@]}" --request-timeout=15s get kamiwazaplatform kamiwaza -o jsonpath='{.metadata.uid}')
  jq -e --arg c "$EXPECTED_CONTEXT" --arg n "$NS" --arg uid "${ns_uid:?}" --arg p "${platform_uid:?}" '
    .context==$c and .namespace==$n and .namespaceUID==$uid and .platformUID==$p' "${INSTALLATION_RECORD:?}" >/dev/null
}
platform_target
helm --kube-context "$EXPECTED_CONTEXT" -n "$NS" history kamiwaza --max 1 -o json |
  jq -e --arg v "${EXPECTED_REVISION:?Use the independently approved platform revision}" 'length==1 and .[0].status=="deployed" and (.[0].revision|tostring)==$v'
original_uid=$(jq -er .platformUID "$INSTALLATION_RECORD")
"${client[@]}" --request-timeout=15s get kamiwazaplatform kamiwaza -o json |
  jq -e --arg uid "$original_uid" '.metadata.uid==$uid and .metadata.deletionTimestamp==null and
    .status.observedGeneration==.metadata.generation and .spec.observability.mode=="Disabled" and
    .spec.observability.sinkRef==null and any(.status.components[]?; .reason=="TelemetryDisabled")'
manager_now=$("${admin[@]}" get deployment "$operator" -o jsonpath='{.metadata.uid}')
test "$manager_now" = "$(jq -er .deploymentUID "$MANAGER_RECORD")"
test "$("${admin[@]}" get namespace "$ns" -o jsonpath='{.metadata.uid}')" = "$(jq -er .namespaceUID "$MANAGER_RECORD")"
helm --kube-context "$EXPECTED_CONTEXT" -n "$ns" history "$operator" --max 1 -o json |
  jq -e --arg rev "${sink_revision:?}" 'length==1 and .[0].status=="deployed" and (.[0].revision|tostring)==$rev'
helm --kube-context "$EXPECTED_CONTEXT" -n "$ns" get values "$operator" --all --revision "$sink_revision" -o json |
  jq -e '[.adminPolicy.observability.approvedSinks[] | select(.name=="scenario-collector")] |
    length==1 and .[0].protocol=="http/protobuf" and .[0].endpoint=="http://otel-collector.kamiwaza-examples.svc.cluster.local:4318"'
recipient=$(collector_id)
helm --kube-context "${EXPECTED_CONTEXT:?}" upgrade kamiwaza "${PLATFORM_CHART:?Set the installed platform chart path}" \
  --namespace kamiwaza-examples --reuse-values --values platform-values.yaml \
  --rollback-on-failure --timeout=10m
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples wait --for=condition=Ready \
  kamiwazaplatform/kamiwaza --timeout=30m
```

## 4. Check the telemetry

A stream timeout leaves the check incomplete. A deletion timeout leaves cleanup unconfirmed. Preserve the original receipts and reconcile before any retry.

```bash
set -euo pipefail
before=$(collector_id)
test "$before" = "${recipient:?}"
probe_uid=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s create -f telemetry-check.yaml -o jsonpath='{.metadata.uid}')
printf 'Recorded telemetry Job UID: %s\n' "${probe_uid:?}"
timeout -k 5s 10m kubectl --context "$EXPECTED_CONTEXT" -n kamiwaza-examples logs -f job/telemetry-check --pod-running-timeout=2m || {
  echo 'Incomplete telemetry check. Retain the creation UID and inspect the Job.' >&2
  exit 1
}
```

When `baseline captured` appears, list deployments through the signed-in platform in another window. Use a dedicated sink with no other senders. The increase proves fresh traffic, not attribution to a specific request.

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples wait --for=condition=complete job/telemetry-check --timeout=10m
test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kamiwaza-examples get job telemetry-check -o jsonpath='{.metadata.uid}')" = "${probe_uid:?}"
after=$(collector_id)
test "$before" = "$after"
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples logs deployment/otel-collector --tail=50
jq -n --arg uid "${probe_uid:?}" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s delete --raw /apis/batch/v1/namespaces/kamiwaza-examples/jobs/telemetry-check -f - >/dev/null
```

## Verification

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get kamiwazaplatform kamiwaza \
  -o jsonpath='{.status.components[?(@.name=="observability")].reason}{"\n"}'
```

- The command prints `ExternalTelemetryReady`.
- The check log prints `collector accepted new telemetry`.
- The basic exporter reports counts, not resource attributes. A Secret value, a
  token, an endpoint credential, a prompt, or user content in the log is a
  failure.

## Dashboard

`dashboard.yaml` charts the operator metrics on the manager metrics endpoint:
`kamiwaza_operator_reconciliations_total`,
`kamiwaza_operator_reconcile_duration_seconds`,
`kamiwaza_operator_condition_transitions_total`,
`kamiwaza_operator_blocked_platforms`, and
`kamiwaza_operator_unavailable_extensions`. To scrape the endpoint, see
[grafana-prometheus](../grafana-prometheus/). Apply the dashboard in the
namespace that your Grafana sidecar watches. For opt-in only, save the actual namespace and created UID:

```bash
dashboard_receipt=$(mktemp)
printf 'Dashboard receipt: %s\n' "$dashboard_receipt"
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s create --dry-run=client -f dashboard.yaml -o json |
  jq --arg ns "${DASHBOARD_NS:?Set the watched namespace}" '.metadata.namespace=$ns' |
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s create -f - -o jsonpath='{.metadata.namespace}{" "}{.metadata.uid}{"\n"}' >"$dashboard_receipt"
```

## Sink outage

Before disruption, copy the approved context, Deployment UID from the creation receipt, original replica count and original Pod UID to the standby operator through the protected record. The fixture requires one available replica. Do not infer identity from a name after the interruption.

```bash
printf 'Reading outage baseline. Keep %s if incomplete.\n' "${collector_receipts:?}"
COLLECTOR_REPLICAS=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get deployment otel-collector -o json |
  jq -er --arg uid "${COLLECTOR_UID:?}" 'select(.metadata.uid==$uid and .spec.replicas==1 and .status.availableReplicas==1) | .spec.replicas')
original=$(collector_id)
ORIGINAL_POD_UID=${original%%$'\t'*}
printf '%s\n' "$EXPECTED_CONTEXT" "$COLLECTOR_UID" "$COLLECTOR_REPLICAS" "$ORIGINAL_POD_UID" "$SERVICE_UID" >"$collector_receipts.recovery"
```

Use Bash 5. Give the standby the original creation receipt as `collector_receipts` and the same checked-out guide and Job manifest. Load this block in **both** shells before scaling. Set `RECOVERY` to that private `.recovery` file. The standby operator needs no functions from the first shell. Run `collector_scale "$COLLECTOR_REPLICAS"` on any interruption.

```bash
set -euo pipefail
mapfile -t saved <"${RECOVERY:?}"
saved_context=${saved[0]:?}
test "$saved_context" = "${EXPECTED_CONTEXT:?Set the approved context in each shell}"
COLLECTOR_UID=${saved[1]:?}
COLLECTOR_REPLICAS=${saved[2]:?}
ORIGINAL_POD_UID=${saved[3]:?}
SERVICE_UID=${saved[4]:?}
test "$COLLECTOR_REPLICAS" = 1
collector_scale() {
  local patch
  test "$(kubectl config current-context)" = "$EXPECTED_CONTEXT"
  patch=$(jq -cn --arg uid "$COLLECTOR_UID" --argjson replicas "$1" '
    [{op:"test",path:"/metadata/uid",value:$uid},{op:"replace",path:"/spec/replicas",value:$replicas}]')
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=10s -n kamiwaza-examples patch deployment otel-collector --type=json -p "$patch"
  kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples rollout status deployment/otel-collector --timeout=90s
  test "$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=10s -n kamiwaza-examples get deployment otel-collector -o jsonpath='{.metadata.uid}')" = "$COLLECTOR_UID"
}
```

In the primary shell only, run the following subshell. The standby operator starts a three-minute timer **before** scale-down and restores immediately on loss of the primary shell or expiry. A timeout, incomplete check or manual recovery invalidates the measurement. Never wait for a hung client before restoring from standby.

```bash
(
  set -euo pipefail
  trap 'collector_scale "$COLLECTOR_REPLICAS"' EXIT
  collector_scale 0
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=10s -n kamiwaza-examples get service otel-collector -o json |
    jq -e --arg uid "$SERVICE_UID" '.metadata.uid==$uid'
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=10s -n kamiwaza-examples get endpointslices -l kubernetes.io/service-name=otel-collector -o json |
    jq -e --arg uid "$SERVICE_UID" '(.items|length)>0 and all(.items[];
      any(.metadata.ownerReferences[]; .kind=="Service" and .uid==$uid) and (.endpoints|length)==0)'
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=10s -n kamiwaza-examples wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=10s
  read -r -t 20 -p 'List deployments in the signed-in application now. Type listed only on success: ' result
  test "$result" = listed
)
```

If restoration fails, run `collector_scale "$COLLECTOR_REPLICAS"` in the standby shell immediately. Confirm the original Deployment and Service. In either shell reload the definition and receipt variables at the start of step 3 through `shopt`, but do not create the Job until this check passes:

```bash
deadline=$((SECONDS + 180))
while :; do
  if replacement=$(collector_id) && [[ -n $replacement && ${replacement%%$'\t'*} != "${ORIGINAL_POD_UID:?}" ]]; then break; fi
  if ((SECONDS >= deadline)); then echo 'Replacement not verified' >&2; exit 1; fi
  sleep 3
done
recipient=$replacement
```

Repeat both blocks in step 4. Require a new counter increase from the replacement, not an old Job status. Confirm the same replacement UID before and after the check.

## Disable export

Restore the complete recorded platform values if the test upgrade is still current. Otherwise merge only the previous observability settings into the latest values. Do not rely on omitting an overlay with `--reuse-values`. The quickstart sets
`observability.mode: Disabled`. The component reports `TelemetryDisabled`, and
Core gets `OTEL_SDK_DISABLED=true`.

## Cleanup

Disable export first and confirm the disabled state. Review the creation receipts. Remove only the recorded collector objects:

```bash
while read -r kind name uid; do
  case "$kind" in
    Deployment) resource=apis/apps/v1/namespaces/kamiwaza-examples/deployments ;;
    ConfigMap) resource=api/v1/namespaces/kamiwaza-examples/configmaps ;;
    Service) resource=api/v1/namespaces/kamiwaza-examples/services ;;
    *) exit 1 ;;
  esac
  jq -n --arg uid "${uid:?}" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
    kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s delete --raw "/$resource/$name" -f - >/dev/null
done <"${collector_receipts:?}"
```

Only if you created the optional dashboard, use its original receipt separately:

```bash
read -r DASHBOARD_NS DASHBOARD_UID <"${dashboard_receipt:?}"
jq -n --arg uid "${DASHBOARD_UID:?Set the original dashboard UID}" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s delete --raw "/api/v1/namespaces/${DASHBOARD_NS:?}/configmaps/kamiwaza-platform-dashboard" -f - >/dev/null
```

Remove the temporary sink approval from the latest administrator policy only if no other consumer uses it.

## Known operator gaps

- An older operator chart types `approvedSinks` items as strings and refuses
  this overlay with this error:
  `at '/adminPolicy/observability/approvedSinks/0': got object, want string`.
  Upgrade the chart. Do not pass `--skip-schema-validation`.
- The operator reports `ExternalTelemetryReady` from policy alone. It does not
  check that the sink accepts data.
