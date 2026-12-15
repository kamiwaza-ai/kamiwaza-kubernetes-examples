# Platform observability

> [Export resumed after collector replacement. The revised counter Job passed admission only.](../../VERIFICATION.md#platform-observability)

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
kubectl --context "${EXPECTED_CONTEXT:?}" create -f collector.yaml -o jsonpath='{.kind}{" "}{.metadata.name}{" "}{.metadata.uid}{"\n"}' >"$collector_receipts"
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples rollout status deployment/otel-collector --timeout=5m
```

## 2. Approve the sink

Record both installed release revisions. Use `operator-values.yaml` as a reference. Merge the collector into the complete installed `approvedSinks` list and preserve existing modes. Choose a new `adminPolicy.revision`. Review the effective diff. Stop if any other policy, watch, image or sink changes, or if another revision intervenes.

```bash
helm --kube-context "${EXPECTED_CONTEXT:?}" upgrade kamiwaza-platform-operator "${OPERATOR_CHART:?Set the installed operator chart path}" \
  --namespace kamiwaza-examples-system --reuse-values \
  --values "${SINK_VALUES:?Set the reviewed site overlay}" \
  --rollback-on-failure --timeout=10m
```

## 3. Select the sink

Only change a dedicated test platform with export disabled. Preserve all other release values.

```bash
helm --kube-context "${EXPECTED_CONTEXT:?}" upgrade kamiwaza "${PLATFORM_CHART:?Set the installed platform chart path}" \
  --namespace kamiwaza-examples --reuse-values --values platform-values.yaml \
  --rollback-on-failure --timeout=10m
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples wait --for=condition=Ready \
  kamiwazaplatform/kamiwaza --timeout=30m
```

## 4. Check the telemetry

```bash
set -euo pipefail
collector_id() {
  kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get pods -l app.kubernetes.io/name=otel-collector -o json |
    jq -er 'select(.items | length == 1) | .items[0] | select(.status.containerStatuses[0].ready) |
      [.metadata.uid, .status.containerStatuses[0].restartCount] | @tsv'
}
before=$(collector_id)
probe_uid=$(kubectl --context "${EXPECTED_CONTEXT:?}" create -f telemetry-check.yaml -o jsonpath='{.metadata.uid}')
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples logs -f job/telemetry-check --pod-running-timeout=2m
```

When `baseline captured` appears, list deployments through the signed-in platform in another window. Use a dedicated sink with no other senders. The increase proves fresh traffic, not attribution to a specific request.

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples wait --for=condition=complete job/telemetry-check --timeout=10m
test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kamiwaza-examples get job telemetry-check -o jsonpath='{.metadata.uid}')" = "${probe_uid:?}"
after=$(collector_id)
test "$before" = "$after"
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples logs deployment/otel-collector --tail=50
jq -n --arg uid "${probe_uid:?}" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
  kubectl --context "${EXPECTED_CONTEXT:?}" delete --raw /apis/batch/v1/namespaces/kamiwaza-examples/jobs/telemetry-check -f - >/dev/null
```

## Verification

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get kamiwazaplatform kamiwaza \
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
kubectl --context "${EXPECTED_CONTEXT:?}" create --dry-run=client -f dashboard.yaml -o json |
  jq --arg ns "${DASHBOARD_NS:?Set the watched namespace}" '.metadata.namespace=$ns' |
  kubectl --context "${EXPECTED_CONTEXT:?}" create -f - -o jsonpath='{.metadata.namespace}{" "}{.metadata.uid}{"\n"}' >"$dashboard_receipt"
```

## Sink outage

Before disruption, copy the approved context, Deployment UID from the creation receipt, original replica count and original Pod UID to the standby operator through the protected record. The fixture requires one available replica. Do not infer identity from a name after the interruption.

```bash
COLLECTOR_UID=$(awk '$1=="Deployment" && $2=="otel-collector" {print $3}' "$collector_receipts")
COLLECTOR_REPLICAS=$(kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get deployment otel-collector -o json |
  jq -er --arg uid "${COLLECTOR_UID:?}" 'select(.metadata.uid==$uid and .spec.replicas==1 and .status.availableReplicas==1) | .spec.replicas')
original=$(collector_id)
ORIGINAL_POD_UID=${original%%$'\t'*}
printf '%s\n' "$EXPECTED_CONTEXT" "$COLLECTOR_UID" "$COLLECTOR_REPLICAS" "$ORIGINAL_POD_UID" >"$collector_receipts.recovery"
```

Load this block in **both** shells before scaling. Set `RECOVERY` to that private `.recovery` file. The standby operator needs no functions from the first shell. Run `collector_scale "$COLLECTOR_REPLICAS"` on any interruption.

```bash
set -euo pipefail
mapfile -t saved <"${RECOVERY:?}"
EXPECTED_CONTEXT=${saved[0]:?}
COLLECTOR_UID=${saved[1]:?}
COLLECTOR_REPLICAS=${saved[2]:?}
ORIGINAL_POD_UID=${saved[3]:?}
test "$COLLECTOR_REPLICAS" = 1
collector_scale() {
  local patch
  test "$(kubectl config current-context)" = "$EXPECTED_CONTEXT"
  patch=$(jq -cn --arg uid "$COLLECTOR_UID" --argjson replicas "$1" '
    [{op:"test",path:"/metadata/uid",value:$uid},{op:"replace",path:"/spec/replicas",value:$replicas}]')
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples patch deployment otel-collector --type=json -p "$patch"
  kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples rollout status deployment/otel-collector --timeout=5m
  test "$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get deployment otel-collector -o jsonpath='{.metadata.uid}')" = "$COLLECTOR_UID"
}
```

In the primary shell only:

```bash
collector_scale 0
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get endpointslices -l kubernetes.io/service-name=otel-collector -o json |
  jq -e '[.items[].endpoints[]?] | length == 0'
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=30s
```

While there are no endpoints, require an authenticated deployment list to succeed. Readiness alone does not measure export. Restore the collector even on failure:

```bash
collector_scale "$COLLECTOR_REPLICAS"
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get pods -l app.kubernetes.io/name=otel-collector -o json |
  jq -e --arg old "$ORIGINAL_POD_UID" 'select(.items|length==1) | .items[0] |
    .metadata.uid!=$old and .metadata.deletionTimestamp==null and .status.containerStatuses[0].ready==true'
```

Repeat both blocks in step 4 on the replacement, including the `collector_id` definition and a fresh Job creation. Require a new counter increase, not a previous Job's status.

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
    kubectl --context "${EXPECTED_CONTEXT:?}" delete --raw "/$resource/$name" -f - >/dev/null
done <"${collector_receipts:?}"
```

Only if you created the optional dashboard, use its original receipt separately:

```bash
read -r DASHBOARD_NS DASHBOARD_UID <"${dashboard_receipt:?}"
jq -n --arg uid "${DASHBOARD_UID:?Set the original dashboard UID}" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
  kubectl --context "${EXPECTED_CONTEXT:?}" delete --raw "/api/v1/namespaces/${DASHBOARD_NS:?}/configmaps/kamiwaza-platform-dashboard" -f - >/dev/null
```

Remove the temporary sink approval from the latest administrator policy only if no other consumer uses it.

## Known operator gaps

- An older operator chart types `approvedSinks` items as strings and refuses
  this overlay with this error:
  `at '/adminPolicy/observability/approvedSinks/0': got object, want string`.
  Upgrade the chart. Do not pass `--skip-schema-validation`.
- The operator reports `ExternalTelemetryReady` from policy alone. It does not
  check that the sink accepts data.
