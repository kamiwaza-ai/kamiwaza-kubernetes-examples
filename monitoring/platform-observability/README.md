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
kubectl apply --server-side --field-manager=platform-operator-user -f collector.yaml
kubectl -n kamiwaza-examples rollout status deployment/otel-collector --timeout=5m
```

## 2. Approve the sink

Install release 1 as the quickstart shows, with this overlay after the
quickstart values.

```bash
helm upgrade --install kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples-system \
  --values ../../operator/quickstart/operator-values.local.yaml \
  --values operator-values.yaml \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]' \
  --rollback-on-failure \
  --timeout=10m
```

## 3. Select the sink

Upgrade release 2 with this overlay after the quickstart values:

```bash
helm upgrade --install kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples \
  --values ../../operator/quickstart/platform-values.local.yaml \
  --values platform-values.yaml \
  --rollback-on-failure \
  --timeout=10m
kubectl -n kamiwaza-examples wait --for=condition=Ready \
  kamiwazaplatform/kamiwaza --timeout=30m
```

## 4. Check the telemetry

```bash
set -euo pipefail
collector_id() {
  kubectl -n kamiwaza-examples get pods -l app.kubernetes.io/name=otel-collector -o json |
    jq -er 'select(.items | length == 1) | .items[0] | select(.status.containerStatuses[0].ready) |
      [.metadata.uid, .status.containerStatuses[0].restartCount] | @tsv'
}
before=$(collector_id)
kubectl create -f telemetry-check.yaml
kubectl -n kamiwaza-examples logs -f job/telemetry-check --pod-running-timeout=2m
```

When `baseline captured` appears, list deployments through the signed-in platform in another window. Use a dedicated sink with no other senders. The increase proves fresh traffic, not attribution to a specific request.

```bash
kubectl -n kamiwaza-examples wait --for=condition=complete job/telemetry-check --timeout=10m
after=$(collector_id)
test "$before" = "$after"
kubectl -n kamiwaza-examples logs deployment/otel-collector --tail=50
kubectl -n kamiwaza-examples delete job/telemetry-check
```

## Verification

```bash
kubectl -n kamiwaza-examples get kamiwazaplatform kamiwaza \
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
namespace that your Grafana sidecar watches.

## Sink outage

Record the original identity. Keep the recovery commands available in a separate terminal even if an outage check fails.

```bash
original=$(collector_id)
kubectl -n kamiwaza-examples scale deployment/otel-collector --replicas=0
kubectl -n kamiwaza-examples rollout status deployment/otel-collector --timeout=2m
kubectl -n kamiwaza-examples get endpointslices -l kubernetes.io/service-name=otel-collector -o json |
  jq -e '[.items[].endpoints[]?] | length == 0'
kubectl -n kamiwaza-examples wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=30s
```

While there are no endpoints, require an authenticated deployment list to succeed. Readiness alone does not measure export. Restore the collector even on failure:

```bash
kubectl -n kamiwaza-examples scale deployment/otel-collector --replicas=1
kubectl -n kamiwaza-examples rollout status deployment/otel-collector --timeout=5m
replacement=$(collector_id)
test "${original%%$'\t'*}" != "${replacement%%$'\t'*}"
```

Repeat step 4 on the replacement. Require a new counter increase, not a previous Job's status.

## Disable export

Upgrade release 2 without `platform-values.yaml`. The quickstart sets
`observability.mode: Disabled`. The component reports `TelemetryDisabled`, and
Core gets `OTEL_SDK_DISABLED=true`.

## Cleanup

```bash
kubectl delete -k .
```

Then upgrade release 2 without `platform-values.yaml`. Keep release 1 as it
is, or upgrade it without `operator-values.yaml`. An unused approved sink is
harmless.

## Known operator gaps

- An older operator chart types `approvedSinks` items as strings and refuses
  this overlay with this error:
  `at '/adminPolicy/observability/approvedSinks/0': got object, want string`.
  Upgrade the chart. Do not pass `--skip-schema-validation`.
- The operator reports `ExternalTelemetryReady` from policy alone. It does not
  check that the sink accepts data.
