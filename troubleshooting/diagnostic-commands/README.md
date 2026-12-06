# Diagnostic commands

**Scenario:** read-only diagnostic commands for a Kamiwaza platform that the Kamiwaza Platform Operator manages. Run `kamiwaza-diagnostics.sh` for a full report, or use single commands from this reference.

**Tags:** #troubleshooting #diagnostics #health-check

## Prerequisites

- A platform installed through Helm, as in the [operator quickstart](../../operator/quickstart/).
- `kubectl` read access to the platform namespace and the operator namespace. The etcd and PostgreSQL checks also need `pods/exec` in the platform namespace.

```bash
export NS=kamiwaza                 # namespace of the KamiwazaPlatform
export OPERATOR_NS=kamiwaza-system # namespace of the operator release
export PLATFORM="$(kubectl -n "${NS}" get kamiwazaplatforms.platform.kamiwaza.ai -o jsonpath='{.items[0].metadata.name}')"
```

## Quick start

```bash
chmod +x troubleshooting/diagnostic-commands/kamiwaza-diagnostics.sh
KAMIWAZA_NAMESPACE="${NS}" OPERATOR_NAMESPACE="${OPERATOR_NS}" \
  ./troubleshooting/diagnostic-commands/kamiwaza-diagnostics.sh
```

The script exits with the number of failed checks. `0` means no failures.

## Order of diagnosis

Start with operator status. The operator copies the reason that Kubernetes or the Gateway implementation published, so status usually names the failed child. Read Events next. Read logs only for a child that status or an Event names.

### Platform status

```bash
# Summary: Ready status and reason.
kubectl -n "${NS}" get kamiwazaplatform "${PLATFORM}"

# Conditions: Ready, Progressing, Blocked, PrerequisitesReady, UpgradePreflightReady.
kubectl -n "${NS}" get kamiwazaplatform "${PLATFORM}" \
  -o jsonpath='{range .status.conditions[*]}{.type}{"\t"}{.status}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'

# Status is current only when observedGeneration equals generation.
kubectl -n "${NS}" get kamiwazaplatform "${PLATFORM}" \
  -o jsonpath='generation={.metadata.generation} observed={.status.observedGeneration}{"\n"}'

# One entry per component. A component with state DisabledByPlan is off by design.
kubectl -n "${NS}" get kamiwazaplatform "${PLATFORM}" \
  -o jsonpath='{range .status.components[*]}{.name}{"\t"}{.state}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'

# Advisories and capabilities: information that does not block Ready.
kubectl -n "${NS}" get kamiwazaplatform "${PLATFORM}" \
  -o jsonpath='{range .status.advisories[*]}{.capability}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'
kubectl -n "${NS}" get kamiwazaplatform "${PLATFORM}" \
  -o jsonpath='{range .status.capabilities[*]}{.name}{"\t"}{.allowed}{"\t"}{.reason}{"\n"}{end}'
```

### Operator

```bash
kubectl -n "${OPERATOR_NS}" get deployment kamiwaza-platform-operator
kubectl -n "${OPERATOR_NS}" logs deployment/kamiwaza-platform-operator -c manager --tail=200 \
  | grep '"level":"error"'
```

### Workloads

```bash
# All Pods and their status.
kubectl -n "${NS}" get pods -o wide

# Pods that are not Running or Succeeded.
kubectl -n "${NS}" get pods --field-selector='status.phase!=Running,status.phase!=Succeeded'

# Restart counts, highest first.
kubectl -n "${NS}" get pods \
  -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{range .status.containerStatuses[*]}{.restartCount}{" "}{end}{"\n"}{end}' \
  | sort -t$'\t' -k2 -rn | head -10

# Warning Events, newest last.
kubectl -n "${NS}" get events --field-selector type=Warning --sort-by=.lastTimestamp
```

Most platform Pods carry sidecars: `kamiwaza-identity-agent` and `kamiwaza-transport-proxy` (Envoy). A readiness failure on port `15000` or the message `identity-agent: load workload identity readiness material` comes from a sidecar, not from the application container. Name the container with `-c` when you read logs.

### Core

Core runs as two Deployments: `core-api` (container `core`, port `7777`) and `core-tasks` (container `scheduler`).

```bash
kubectl -n "${NS}" get pods -l 'app.kubernetes.io/name in (core-api,core-tasks)'
kubectl -n "${NS}" logs deployment/core-api -c core --tail=100 | grep -iE 'error|exception|traceback'
kubectl -n "${NS}" logs deployment/core-tasks -c scheduler --tail=100 | grep -iE 'error|exception|traceback'
```

The `core-api` readiness probe calls `/healthz` on port `7777`. Its result is in the Pod conditions and Events.

### Ray cluster

The operator renders Ray as Deployments `core-raycluster-head` and `core-raycluster-worker`. The worker Deployment can be at zero replicas; that is not a failure.

```bash
kubectl -n "${NS}" get pods -l ray.io/cluster=core-raycluster -L ray.io/node-type
kubectl -n "${NS}" logs deployment/core-raycluster-head -c ray-head --tail=50

# Ray dashboard (local port-forward).
kubectl -n "${NS}" port-forward svc/core-raycluster-head-svc 8265:8265
```

### PostgreSQL

The Core database is StatefulSet `core-postgres`, user `core`, database `kamiwaza`. Keycloak has its own StatefulSet, `keycloak-postgres`.

```bash
kubectl -n "${NS}" get pods -l 'app.kubernetes.io/name in (core-postgres,keycloak-postgres)'
kubectl -n "${NS}" exec core-postgres-0 -c postgres -- pg_isready -U core -d kamiwaza

# Long-running queries.
kubectl -n "${NS}" exec core-postgres-0 -c postgres -- psql -U core -d kamiwaza -c \
  "SELECT pid, now() - query_start AS duration, left(query, 80) FROM pg_stat_activity WHERE state = 'active' AND query NOT LIKE '%pg_stat%' ORDER BY duration DESC LIMIT 5;"
```

### etcd

etcd uses mutual TLS. The container sets `ETCDCTL_ENDPOINTS`, `ETCDCTL_CACERT`, `ETCDCTL_CERT`, and `ETCDCTL_KEY`, so `etcdctl` works without flags.

```bash
kubectl -n "${NS}" exec core-etcd-0 -c etcd -- etcdctl endpoint health
kubectl -n "${NS}" exec core-etcd-0 -c etcd -- etcdctl endpoint status --cluster --write-out=table
kubectl -n "${NS}" exec core-etcd-0 -c etcd -- etcdctl member list --write-out=table
```

### Keycloak

Keycloak serves HTTPS on Service port `443` and its management endpoints on port `9000`. The readiness probe calls `/health/ready` on the management port.

```bash
kubectl -n "${NS}" get pods -l app.kubernetes.io/name=keycloak
kubectl -n "${NS}" get kamiwazaplatform "${PLATFORM}" \
  -o jsonpath='{range .status.components[?(@.name=="identityAndAccess")]}{.state}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'
kubectl -n "${NS}" logs deployment/keycloak -c keycloak --tail=100 | grep -iE 'error|warn|fail'
```

### Frontend

```bash
kubectl -n "${NS}" get pods -l app.kubernetes.io/name=frontend
kubectl -n "${NS}" logs deployment/frontend -c frontend --tail=50
```

### Routes and network policy

The platform publishes Gateway API `HTTPRoute` objects that attach to the administrator Gateway named in the operator policy. The Gateway implementation writes the route status. The operator copies a rejected route reason, such as `NoMatchingListenerHostname`, into component status without a change.

```bash
kubectl -n "${NS}" get gateways.gateway.networking.k8s.io
kubectl -n "${NS}" get httproutes.gateway.networking.k8s.io \
  -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{range .status.parents[*]}{.conditions[?(@.type=="Accepted")].status}{"/"}{.conditions[?(@.type=="Accepted")].reason}{" "}{end}{"\n"}{end}'

# The operator installs a default-deny ingress floor and one policy for each component.
kubectl -n "${NS}" get networkpolicies
```

### Model deployments

```bash
kubectl -n "${NS}" get modeldeployments.serving.kamiwaza.io \
  -o custom-columns='NAME:.metadata.name,READY:.status.conditions[?(@.type=="Ready")].status,REASON:.status.conditions[?(@.type=="Ready")].reason,PHASE:.status.phase'
kubectl -n "${NS}" get pods -l serving.kamiwaza.ai/deployment-name=<name>
```

[`operator/failure-diagnosis`](../../operator/failure-diagnosis/) lists each `ModelDeployment` reason and its repair.

### Extensions

Extension workloads run in the namespace that the operator chart value `adminPolicy.extensions.runtimeNamespace` names. The chart default is `kamiwaza`. Set `EXT_NS` to that namespace before you run these commands.

```bash
kubectl -n "${EXT_NS}" get extensions.extensions.kamiwaza.io \
  -o custom-columns='NAME:.metadata.name,READY:.status.conditions[?(@.type=="Ready")].status,REASON:.status.conditions[?(@.type=="Ready")].reason'
# Legacy kind; the API server prints a deprecation warning.
kubectl -n "${EXT_NS}" get kamiwazaextensions.extensions.kamiwaza.io
```

### Storage

```bash
kubectl -n "${NS}" get pvc
kubectl -n "${NS}" get kamiwazaplatform "${PLATFORM}" \
  -o jsonpath='{range .status.components[?(@.name=="statefulStorage")]}{.state}{"\t"}{.reason}{"\n"}{end}'
```

## Verification

Run the script on a healthy platform. Expect `[OK] <platform> Ready=True/AllComponentsReady`, `[OK] all enabled components Ready`, and exit code `0`.

## Notes

- Every command is read-only. The script does not change the cluster.
- A component that reports `DisabledByPlan` is off by design, not failed.
- On a platform without Keycloak, the Keycloak commands return no Pods. That is expected.
