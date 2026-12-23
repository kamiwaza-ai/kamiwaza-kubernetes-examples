# Grafana + Prometheus monitoring for Kamiwaza

> [The overview rendered live metrics. Host memory pressure interrupted the stability run.](../../VERIFICATION.md#grafana-and-prometheus)

**Scenario:** deploy a Prometheus + Grafana + Loki + Alloy monitoring stack for a platform reconciled by the Kamiwaza platform operator, with scrape configuration, exporters, and 10 pre-built dashboards. Each component is independently usable.

**Tags:** #monitoring #prometheus #grafana #loki #dashboards

## What you get

| Component                | Path                                                                         | Purpose                                                                                                                                                                                                                                                                      |
| ------------------------ | ---------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Dashboards**           | `dashboards/`                                                                | 10 Grafana dashboards: kam-01 through kam-08 cover platform capabilities, inference and compute, the application API, data infrastructure, extensions and the operator, auth, events, and logs; kam-09 covers the Tomo extension's operations, and kam-10 how members use it |
| **Tomo connection**      | `tomo/`                                                                      | Metrics scrape and an optional TLS-verified reporting datasource for kam-09 and kam-10                                                                                                                                                                                       |
| **Scrape configuration** | `servicemonitors/`                                                           | ServiceMonitors and PodMonitors for etcd, delegated compute, the metadata catalog, the authorization decision service, and cert-manager, plus the NetworkPolicies that admit Prometheus to those metrics ports                                                               |
| **Operator metrics**     | `operator-metrics/`                                                          | Serving certificate and Helm values that turn on the operator's authenticated metrics endpoint, ServiceMonitor, and alert rules                                                                                                                                              |
| **Postgres exporter**    | `exporters/`                                                                 | Helm values for `prometheus-postgres-exporter` against `core-postgres`                                                                                                                                                                                                       |
| **Full stack values**    | `kube-prometheus-stack-values.yaml`, `loki-values.yaml`, `alloy-values.yaml` | Helm values to deploy Prometheus, Grafana, Loki, and Alloy from scratch                                                                                                                                                                                                      |

## How the stack reads the platform

The operator reports each outcome on its custom resources: every platform capability, served model, extension, and sandbox pool carries standard conditions with stable reasons. kube-state-metrics turns those into `kamiwaza_*` series through custom resource state, so the dashboards show what the operator decided rather than inferring it from pods.

Workload metrics come from the platform's own metrics ports. The operator installs a default-deny ingress floor for every platform pod, so `servicemonitors/scrape-networkpolicies.yaml` admits the Prometheus pods, and only them, to each metrics port. No API port is opened.

The operator's controller metrics come from the operator chart itself once `operator-metrics/` is applied. Every scrape is authenticated with the Prometheus ServiceAccount token and authorized for `GET /metrics`.

Monitoring stays external: the operator never installs, upgrades, or owns any part of this stack.

## Prerequisites

- A platform reconciled by the Kamiwaza platform operator in namespace `kamiwaza`, with cert-manager installed.
- Check the cert-manager controller Service port name. The example selects `http-metrics` (cert-manager v1.21.3). If your Service uses another name, set `spec.endpoints[0].port` in `servicemonitors/cert-manager-servicemonitor.yaml` to that name. A mismatch silently drops the target. Omit this monitor if the cert-manager chart already supplies one.
- `EXPECTED_CONTEXT` from the approved cluster record. Use a fresh shell, `set -euo pipefail`, and an exclusive window for installation and cleanup.
- `helm` 4.2 or later. The operator metrics step uses `--rollback-on-failure`.

The scrape configuration and dashboards target the resource names and labels the operator renders. For a platform in another namespace, change each `namespaceSelector`, the NetworkPolicy namespace, and the exporter namespace before applying them. The dashboards find the namespace themselves.

## Quick start (metrics)

Use a dedicated cluster with approved scrape targets. For an existing release, monitoring namespace, monitoring CRDs or matching scrape policy, stop here and use [existing stack integration](#already-have-prometheus--grafana). Never apply these defaults over an existing stack. The example discovers monitors across namespaces. Review target access and restrict Grafana readers first. Logs are a separate opt-in below. Skip log panels and Warning event annotations on the dashboards until Loki is approved and provisioned.

```bash
set -euo pipefail
test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
existing=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace monitoring --ignore-not-found -o name)
test -z "$existing"
kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get crd -o json |
  jq -e '.items | arrays | all(.[]; (.spec.group | endswith("monitoring.coreos.com")) | not)' >/dev/null
existing=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get -f monitoring/grafana-prometheus/servicemonitors/scrape-networkpolicies.yaml --ignore-not-found -o name)
test -z "$existing"
helm --kube-context "$EXPECTED_CONTEXT" list -n monitoring --filter '^kube-prometheus-stack$' -o json | jq -e 'length==0'
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo add grafana https://grafana.github.io/helm-charts
helm repo update

# Prometheus + Grafana + Alertmanager, and the Prometheus Operator CRDs
helm --kube-context "${EXPECTED_CONTEXT:?}" install kube-prometheus-stack \
  prometheus-community/kube-prometheus-stack \
  -n monitoring --create-namespace \
  --version 91.5.2 \
  -f monitoring/grafana-prometheus/kube-prometheus-stack-values.yaml \
  --wait

# Platform scrape configuration and its NetworkPolicies
kubectl --context "${EXPECTED_CONTEXT:?}" create -k monitoring/grafana-prometheus/servicemonitors/

# Kamiwaza dashboards (auto-loaded by Grafana sidecar)
kubectl --context "${EXPECTED_CONTEXT:?}" create -k monitoring/grafana-prometheus/dashboards/

```

### Optional cluster-wide logs on a dedicated cluster

A default `ReadWriteOnce` StorageClass with at least 10 GiB for Loki. If the cluster has no default, add `--set singleBinary.persistence.storageClass=<storage-class>` to the Loki install command.

Do not use these values on a shared cluster. Alloy discovers Pods on every node and collects Kubernetes events. Obtain approval for **all namespaces**, including system workloads, the named reader group, and 744 hours of retention before installing either chart. Loki here uses HTTP with no authentication or gateway. Require an isolated private network with enforced ingress restricted to the approved Alloy writers and Grafana readers, and approved Grafana access controls. Verify denial from an unrelated client first. If that boundary, plaintext transport or retention is not approved, skip both charts. Do not expose Loki directly.

```bash
set -euo pipefail
test "${APPROVED_LOG_CONTEXT:?Set the dedicated cluster after review}" = "$(kubectl config current-context)"
helm --kube-context "$APPROVED_LOG_CONTEXT" install loki grafana/loki -n monitoring \
  --version 7.3.0 -f monitoring/grafana-prometheus/loki-values.yaml
helm --kube-context "$APPROVED_LOG_CONTEXT" install alloy grafana/alloy -n monitoring \
  --version 1.12.1 -f monitoring/grafana-prometheus/alloy-values.yaml
kubectl --context "$APPROVED_LOG_CONTEXT" get pods -n monitoring -l app.kubernetes.io/name=alloy -o wide
```

Only after checking log ingestion and access controls, have the Grafana administrator add a server-side Loki datasource named `Loki` in the restricted organization. Use `http://loki.monitoring.svc.cluster.local:3100`, a 5000-line limit and **Save & test**. Do not make it the default. Remove the datasource when withdrawing logging.

**Optional PostgreSQL exporter.** Use an exclusive install and retirement window and the Helm Secret storage driver. An administrator must be able to read the specific revision Secret's metadata. Keep the release UID private. If an older receipt lacks the original revision UID, stop for administrator reconciliation; never reconstruct it from a later lookup. The commands install into the platform namespace `kamiwaza`. Require restricted Pod labels there, and no existing exporter or matching access rule. Skip it unless the DBA has provisioned `platform_metrics` with only the required monitoring privileges and a dedicated `postgres-exporter-login` Secret. Never use the Core owner account. Require a verified TLS connection, a matching Service DNS name and the site CA mounted for the exporter. Review the target chart’s rendered connection settings before installing. If the server cannot meet these requirements, leave the exporter disabled and mark its panels unverified.

```bash
set -euo pipefail
umask 077
test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
receipt=$(mktemp -d)
export HELM_DRIVER=secret
printf 'Private exporter receipts: %s\n' "$receipt"
printf '%s\n' "$EXPECTED_CONTEXT" >"$receipt/context"
kubectl --context "${EXPECTED_CONTEXT:?}" get namespace kamiwaza -o jsonpath='{.metadata.uid}' >"$receipt/namespace"
test "$(<"$receipt/namespace")" = "${APPROVED_NAMESPACE_UID:?}"
helm --kube-context "${EXPECTED_CONTEXT:?}" install postgres-exporter \
  prometheus-community/prometheus-postgres-exporter \
  --version 8.2.0 -n kamiwaza \
  -f monitoring/grafana-prometheus/exporters/postgres-exporter-values.yaml \
  -f "${EXPORTER_TLS_VALUES:?Set the reviewed site TLS configuration}" -o json |
  jq -er 'select(.info.status=="deployed") | .version' >"$receipt/revision"
release_secret="sh.helm.release.v1.postgres-exporter.v$(<"$receipt/revision")"
kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kamiwaza get secret "$release_secret" \
  -o jsonpath='{.metadata.uid}' >"$receipt/release-uid"
test -s "$receipt/release-uid"
kubectl --context "${EXPECTED_CONTEXT:?}" create -f monitoring/grafana-prometheus/exporters/postgres-exporter-networkpolicy.yaml \
  -o jsonpath='{.metadata.uid}' >"$receipt/policy"
```

If policy creation fails, reconcile the outcome first. A denied read, unknown write outcome or same-name replacement requires administrator review. Only an authoritative NotFound with no outstanding write permits skipping policy removal. If uninstall fails, retry only while the original revision remains deployed; ask the administrator to reconcile a partially removed release. For retirement, confirm the recorded Helm release and revision, then withdraw only the original policy and uninstall only that exporter:

```bash
set -euo pipefail
test "$(<"${receipt:?}/context")" = "${EXPECTED_CONTEXT:?}"
test "$(kubectl config current-context)" = "$EXPECTED_CONTEXT"
ns_uid=$(<"$receipt/namespace")
test "$(kubectl --context "${EXPECTED_CONTEXT:?}" get namespace kamiwaza -o jsonpath='{.metadata.uid}')" = "${ns_uid:?}"
export HELM_DRIVER=secret
release_uid=$(<"$receipt/release-uid")
release_secret="sh.helm.release.v1.postgres-exporter.v$(<"$receipt/revision")"
check_exporter() {
  test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace kamiwaza -o jsonpath='{.metadata.uid}')" = "${ns_uid:?}"
  test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kamiwaza get secret "$release_secret" -o jsonpath='{.metadata.uid}')" = "${release_uid:?}"
  helm --kube-context "$EXPECTED_CONTEXT" -n kamiwaza status postgres-exporter -o json |
    jq -e --arg rev "$(<"$receipt/revision")" '.name=="postgres-exporter" and .namespace=="kamiwaza" and
      .info.status=="deployed" and (.version|tostring)==$rev'
}
check_exporter
policy=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kamiwaza get networkpolicy allow-postgres-exporter-durable-data --ignore-not-found -o json)
if [[ -n $policy ]]; then
  uid=$(<"$receipt/policy")
  jq -e --arg uid "${uid:?}" '.metadata.uid==$uid' <<<"$policy"
  jq -n --arg uid "$uid" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
    kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s delete --raw /apis/networking.k8s.io/v1/namespaces/kamiwaza/networkpolicies/allow-postgres-exporter-durable-data -f - >/dev/null
fi
check_exporter
helm --kube-context "${EXPECTED_CONTEXT:?}" uninstall postgres-exporter -n kamiwaza
```

### Optional operator metrics

Use Helm 4.2 or later for this operator chart change. Resolve the existing operator release from your installation record. Its namespace can differ from the platform namespace. Verify the chart and release in that namespace. Stop on any mismatch. The quickstart uses `kamiwaza-platform-operator` in `kamiwaza-examples-system`.

```bash
set -euo pipefail
manager=${MANAGER_RELEASE:?Set the installed operator release name}
manager_ns=${MANAGER_NAMESPACE:?Set its namespace}
check_manager() {
  local deployment_uid
  deployment_uid=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$manager_ns" get deployment "$manager" -o jsonpath='{.metadata.uid}')
  jq -e --arg c "$EXPECTED_CONTEXT" --arg n "$manager_ns" --arg r "$manager" \
    --arg ns "${MANAGER_NS_UID:?}" --arg uid "${deployment_uid:?}" '
    .context==$c and .namespace==$n and .release==$r and .namespaceUID==$ns and .deploymentUID==$uid' \
    "${MANAGER_RECORD:?Original manager.json required}" >/dev/null
  test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
  test "$(kubectl --context "${EXPECTED_CONTEXT:?}" get namespace "$manager_ns" -o jsonpath='{.metadata.uid}')" = "${MANAGER_NS_UID:?}"
  helm --kube-context "${EXPECTED_CONTEXT:?}" -n "$manager_ns" status "$manager" -o json |
    jq -e --arg ns "$manager_ns" --arg release "$manager" --arg rev "${MANAGER_REVISION:?}" '
      .info.status=="deployed" and .name==$release and .namespace==$ns and (.version|tostring)==$rev'
}
check_manager
```

In a private copy of `operator-metrics/certificate.yaml`, put both objects in that namespace. Set the certificate common name and DNS SAN to the chart's actual metrics Service DNS name, normally `<release>-metrics.<namespace>.svc`. Use the same certificate name and Secret reference as the supplied example. Check for conflicting names before creation. Review the metrics RBAC and scraper identity first. Use the installed chart version, not a second installation.

```bash
check_manager
kubectl --context "${EXPECTED_CONTEXT:?}" -n "$manager_ns" create -f "${METRICS_CERTIFICATE:?Set the reviewed certificate file}"
kubectl --context "${EXPECTED_CONTEXT:?}" -n "$manager_ns" wait --for=condition=Ready \
  certificate/kamiwaza-platform-operator-metrics --timeout=2m
check_manager
helm --kube-context "${EXPECTED_CONTEXT:?}" upgrade "$manager" "${OPERATOR_CHART:?Set the installed chart path}" \
  --namespace "$manager_ns" --reuse-values \
  --values monitoring/grafana-prometheus/operator-metrics/values.yaml \
  --rollback-on-failure --timeout=10m
kubectl --context "$EXPECTED_CONTEXT" -n "$manager_ns" get servicemonitor "$manager"
```

The operator chart creates its own ServiceMonitor and PrometheusRule in the operator namespace. It requires the Prometheus Operator CRDs, so install kube-prometheus-stack first.

First complete the [Tomo ingress and caller checks](tomo/#connect). The Tomo command below installs metrics scraping only. Database-backed panels require a separate per-install opt-in and verified TLS. Disconnect each install explicitly before removal. See [tomo/README.md](tomo/README.md) for what it grants:

```bash
export TOMO_STATE="${TOMO_STATE:?Set a dedicated private receipt directory (mode 0700)}"
TOMO_INGRESS_REVIEWED=kamiwaza monitoring/grafana-prometheus/tomo/connect-tomo.sh
```

## Already have Prometheus + Grafana?

Do not apply the entire scrape or dashboard Kustomization to an existing stack. Before any write, compare your operator selectors, source and destination namespaces, labels, ServiceAccount, policy owners and current connectivity with the proposed changes. Review `scrape-networkpolicies.yaml` first. Change both selectors to match the approved Prometheus Pods and namespace. Use the existing owner's deployment process for managed objects. An unexplained collision or extra access stops this path.

Render privately with Mike Farah yq v4. Select one fully qualified, approved new object at a time. Adapt the private copy before preview. Do not include unrelated policies. Use manual Grafana import for selected dashboards after checking their names and ownership.

```bash
set -euo pipefail
umask 077
selection=$(mktemp -d)
export KIND="${KIND:?}" NAME="${NAME:?}" DESTINATION="${DESTINATION:?}"
kubectl kustomize monitoring/grafana-prometheus/servicemonitors/ |
  yq -o=json 'select(.kind==strenv(KIND) and .metadata.name==strenv(NAME) and .metadata.namespace==strenv(DESTINATION))' |
  jq -se 'select(length==1) | .[0]' >"$selection/new.json"
```

Review the edited selectors and destination with the namespace owner. Confirm the destination namespace UID against the installation record. Review only this object's diff:

```bash
k=(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n "$DESTINATION")
preview_target() {
  test "$("${k[@]}" get namespace "$DESTINATION" -o jsonpath='{.metadata.uid}')" = "${DESTINATION_UID:?}"
  jq -e '.kind==env.KIND and .metadata.name==env.NAME and .metadata.namespace==env.DESTINATION' "$selection/new.json" >/dev/null
  existing=$("${k[@]}" get -f "$selection/new.json" --ignore-not-found -o name)
  test -z "$existing"
}
preview_target
sha256sum "$selection/new.json"
rc=0
"${k[@]}" diff --server-side -f "$selection/new.json" || rc=$?
test "$rc" = 1
```

Only after approval, create the reviewed object. Save its original UID for retirement. Never replace an existing policy.

```bash
preview_target
test "$(sha256sum "$selection/new.json" | cut -d' ' -f1)" = "${APPROVED_SHA:?}"
"${k[@]}" create -f "$selection/new.json" -o jsonpath='{.metadata.uid}' >"$selection/uid"
```

Three settings from `kube-prometheus-stack-values.yaml` must also exist in your installation, or the matching panels stay empty:

- the kube-state-metrics `customResourceState` block and its `rbac.extraRules`, which produce every `kamiwaza_*` condition series. They deliberately omit catalog `KamiwazaExtension` resources, which carry generated credentials in their spec. A recording rule derives `kamiwaza_extension_info` for those installs from pod labels, and no condition series exist for them;
- the kube-state-metrics `metricLabelsAllowlist`, which groups resource usage by workload, model, extension, and extension component;
- ServiceMonitor and PodMonitor selection across namespaces (`*SelectorNilUsesHelmValues: false`).

`scrape-networkpolicies.yaml` admits pods labelled `app.kubernetes.io/name: prometheus` in namespace `monitoring`. Change both selectors to match your Prometheus. Set `monitoring.scraperServiceAccount` in `operator-metrics/values.yaml` to the ServiceAccount your Prometheus runs as.

## Upgrading from the Helm-deployed platform

The earlier stack targeted a different platform. The `keycloak` and `core-raycluster` ServiceMonitors and the `keycloak-allow-prometheus-scrape` policy may still serve another installation. The operator-managed identity provider serves no metrics endpoint and no operator-managed Service carries the old Ray metrics port. Confirm no consumers remain. Retire legacy objects only through their original owner's release procedure with the recorded context, namespace UID and UID-preconditioned deletion of each verified object. Without these records, stop for administrator reconciliation.

## Verification

Use the **final** scrape address for each expected instance. For the authorization PodMonitor, select the Pod through `grpc` but use its IPv4 address and port `9090`. The relabeling rule replaces the declared gRPC port.

Use Bash, jq and curl. Set `PLATFORM_NS` and `PLATFORM_NAME` from the approved installation. Prepare `EXPECTED_TARGETS` independently from the approved scrape plan and Pod inventory: one tab-separated namespace, job and instance per target, including every expected replica. Do not generate it from Prometheus. Set `STACK_MODE=fresh` for the full stack. For an existing stack set `STACK_MODE=existing`, `PROMETHEUS_NS`, `PROMETHEUS_SERVICE` and `PROMETHEUS_PORT` from the approved scrape plan. Set `DASHBOARD_SELECTION` to the path of a reviewed file with one dashboard name per line (for example `kam-01`), or explicitly to `none` for metrics only. When checking dashboards, set `GRAFANA_URL` to this stack's approved HTTPS origin and `GRAFANA_NETRC` to a protected, host-specific read-only credential file. If either API is unavailable, leave verification incomplete.

```bash
(
  set -euo pipefail
  umask 077
  test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
  [[ ${PLATFORM_NS:?} =~ ^[a-z0-9-]+$ && ${PLATFORM_NAME:?} =~ ^[a-z0-9.-]+$ ]]
  test -s "${EXPECTED_TARGETS:?}"
  dashboards=()
  case "${STACK_MODE:?}" in
    fresh)
      PROMETHEUS_NS=monitoring
      PROMETHEUS_SERVICE=kube-prometheus-stack-prometheus
      PROMETHEUS_PORT=9090
      dashboards=(monitoring/grafana-prometheus/dashboards/*.json)
      test "${#dashboards[@]}" = 10 ;;
    existing)
      if [[ ${DASHBOARD_SELECTION:?} != none ]]; then
        mapfile -t selected <"$DASHBOARD_SELECTION"
        ((${#selected[@]} > 0))
        for name in "${selected[@]}"; do
          [[ $name =~ ^kam-[0-9]{2}$ ]]
          matches=(monitoring/grafana-prometheus/dashboards/"$name"-*.json)
          test "${#matches[@]}" = 1 && test -f "${matches[0]}" || exit 1
          test "$(jq -er .metadata.name "${matches[0]}")" = "$name"
          dashboards+=("${matches[0]}")
        done
      fi ;;
    *) exit 1 ;;
  esac
  if ((${#dashboards[@]})); then [[ ${GRAFANA_URL:?} == https://* ]]; fi
  [[ ${PROMETHEUS_NS:?} =~ ^[a-z0-9-]+$ && ${PROMETHEUS_SERVICE:?} =~ ^[a-z0-9-]+$ && ${PROMETHEUS_PORT:?} =~ ^[0-9]+$ ]]
  work=$(mktemp -d)
  kubectl --context "$EXPECTED_CONTEXT" -n "$PROMETHEUS_NS" port-forward --address 127.0.0.1 "svc/$PROMETHEUS_SERVICE" ":$PROMETHEUS_PORT" >"$work/forward" 2>&1 &
  forward=$!
  trap 'kill "$forward" 2>/dev/null || :; wait "$forward" || :; rm -f "$work/forward" "$work/dashboard"; rmdir "$work"' EXIT
  for attempt in {1..50}; do
    kill -0 "$forward"
    port=$(sed -nE 's/^Forwarding from 127\.0\.0\.1:([0-9]+) -> .*/\1/p' "$work/forward")
    if [[ $port =~ ^[0-9]+$ ]]; then break; fi
    sleep 0.2
  done
  [[ $port =~ ^[0-9]+$ ]]
  prom_query() {
    kill -0 "$forward"
    curl -q -fsS --noproxy '*' --connect-timeout 3 --max-time 15 -G --data-urlencode "query=$1" \
      "http://127.0.0.1:$port/api/v1/query" |
      jq -ec 'select(.status=="success" and .data.resultType=="vector" and (.data.result|length)>0) | .data.result'
  }
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$PLATFORM_NS" get kamiwazaplatform "$PLATFORM_NAME" -o json |
    jq -e --arg uid "${PLATFORM_UID:?Original platform UID required}" '.metadata.generation as $g |
      .metadata.uid==$uid and .metadata.deletionTimestamp==null and ($g|type)=="number" and
      .status.observedGeneration==$g and any(.status.conditions[]; .type=="Ready" and .status=="True" and .observedGeneration==$g)' >/dev/null
  ready="kamiwaza_platform_condition{namespace=\"$PLATFORM_NS\",name=\"$PLATFORM_NAME\",type=\"Ready\"}"
  prom_query "($ready == 1) and (time() - timestamp($ready) < 120)" | jq -e 'length==1' >/dev/null
  prom_query '(up == 1) and (time() - timestamp(up) < 120)' |
    jq -e --rawfile plan "$EXPECTED_TARGETS" --arg ns "$PLATFORM_NS" '
      [.[] | [.metric.namespace,.metric.job,.metric.instance] | @tsv] as $healthy |
      ($plan | split("\n") | map(select(length>0))) as $expected |
      ($expected|length)>0 and any($expected[]; startswith($ns+"\t")) and
      all($expected[]; (split("\t")|length)==3) and (($expected - $healthy)|length)==0' >/dev/null
  for file in "${dashboards[@]}"; do
    name=$(jq -er '.metadata.name | select(test("^kam-[0-9]{2}$"))' "$file")
    code=$(curl -q -fsS --connect-timeout 5 --max-time 30 --netrc-file "${GRAFANA_NETRC:?}" -o "$work/dashboard" -w '%{http_code}' \
      "${GRAFANA_URL%/}/apis/dashboard.grafana.app/v2/namespaces/default/dashboards/$name")
    test "$code" = 200
    jq -e --slurpfile expected "$file" '.kind=="Dashboard" and .metadata.name==$expected[0].metadata.name and .spec==$expected[0].spec' "$work/dashboard" >/dev/null
  done
)
```

This checks the selected Ready series, the reviewed target list and dashboard resources at one point in time. It does not test uptime, panel rendering or optional log delivery.

### Check stability

Use a quiet interval after the last rollout. Set `STACK_NS` to the dedicated monitoring namespace. Run this check before and after the interval. Keep both results in the protected evidence directory.

```bash
set -euo pipefail
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "${STACK_NS:?}" get pods -o json |
  jq -e '
    [.items[] | select(.status.phase != "Succeeded")] |
    select(length > 0 and all(.[];
      .metadata.deletionTimestamp == null and
      any(.status.conditions[]?; .type == "Ready" and .status == "True") and
      (.spec.containers | length) == (.status.containerStatuses | length))) |
    [.[] | .metadata.uid as $uid | .status.containerStatuses[] |
      {uid: $uid, container: .name, restarts: .restartCount, ready: .ready}] |
    select(all(.[]; .ready == true)) | sort_by(.uid, .container)'
```

Repeat the target and Ready queries throughout the interval. Record the duration, sample count and any request failures. Compare Pod UIDs and restart counts. A replacement Pod can report zero restarts after an outage.

Open **kam-01** in Grafana. Select the platform and namespace. Compare the rendered Ready, Blocked and Progressing values with the current platform conditions.

If a container restarts, compare its termination time with Pod events and the node and host journals. In Kind, check the Docker host too. A host memory guard can send `SIGTERM` without a Kubernetes `OOMKilled` event.

If the host lacks headroom, use a larger or less busy host. Do not disable memory protection. Start a new observation interval after recovery and report the interruption separately.

The chart stores the generated Grafana admin password in `Secret/monitoring/kube-prometheus-stack-grafana`. Read it only into a protected local credential flow; do not print it into terminal logs or automation output.

## Dashboards

The dashboards are Grafana v2 dashboard resources and need Grafana 13 or later. Select the platform namespace and platform name on **kam-01 Platform Overview**. Platform conditions, capabilities and version follow both selections. Workload and infrastructure counts remain namespace-wide; its tiles link to the dashboard for each component.

| Dashboard                                  | Question it answers                                                               |
| ------------------------------------------ | --------------------------------------------------------------------------------- |
| **kam-01 Platform Overview**               | Is the platform healthy, and where should I look if it is not?                    |
| **kam-02 Inference & Delegated Compute**   | Are served models and delegated compute healthy and within their limits?          |
| **kam-03 Application API & Web Interface** | Are the application workloads up, erroring, or short of resources?                |
| **kam-04 Data Infrastructure**             | Are the stores that hold platform state healthy and far from their limits?        |
| **kam-05 Extensions & Platform Operator**  | Are extensions healthy, and is the operator reconciling without errors?           |
| **kam-06 Auth & Identity**                 | Can users sign in, are decisions fast and correct, are certificates valid?        |
| **kam-07 Kubernetes Events & Stability**   | Which pods are failing or short of resources?                                     |
| **kam-08 Log Explorer**                    | What are the workloads saying?                                                    |
| **kam-09 Tomo operations**                 | Is Tomo answering members, and how are its models and tools doing?                |
| **kam-10 Tomo product insight**            | How do members use Tomo, where do they struggle, which features earn their place? |

See [dashboards/README.md](dashboards/README.md) for the design rules they follow, how to install them without the sidecar, and which panels hide themselves when their data cannot exist.

## Files

| File                                          | Purpose                                                                                                                        |
| --------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| `kube-prometheus-stack-values.yaml`           | Helm values for Prometheus + Grafana + Alertmanager, and kube-state-metrics custom resource state for the operator's resources |
| `loki-values.yaml`                            | Helm values for Loki (single-binary, filesystem storage)                                                                       |
| `alloy-values.yaml`                           | Helm values for Alloy DaemonSet log collector, labelling logs by workload, extension, and served model                         |
| `dashboards/*.json`                           | 10 Grafana v2 dashboard resources, loaded by the sidecar or created through the Grafana API                                    |
| `dashboards/kustomization.yaml`               | Wraps JSON files as ConfigMaps for sidecar auto-loading                                                                        |
| `servicemonitors/*monitor.yaml`               | ServiceMonitors and PodMonitors for etcd, delegated compute, metadata catalog, authorization, and cert-manager                 |
| `servicemonitors/scrape-networkpolicies.yaml` | NetworkPolicies admitting Prometheus to the platform's metrics ports only                                                      |
| `operator-metrics/certificate.yaml`           | Self-signed serving certificate for the operator's metrics endpoint                                                            |
| `operator-metrics/values.yaml`                | Operator Helm values enabling authenticated metrics, ServiceMonitor, and PrometheusRule                                        |
| `exporters/postgres-exporter-values.yaml`     | Helm values for postgres-exporter against `core-postgres`                                                                      |
| `tomo/connect-tomo.sh`                        | Connects Tomo metrics, with an optional read-only database role and a datasource per install                                   |
