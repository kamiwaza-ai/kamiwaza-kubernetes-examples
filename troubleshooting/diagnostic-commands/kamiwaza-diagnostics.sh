#!/usr/bin/env bash
# Kamiwaza platform diagnostic report.
#
# Read-only. Reads operator status first, then workloads, edge endpoints, and Events.
# The only exec calls run etcdctl and pg_isready inside their own Pods.
#
# Usage:
#   ./kamiwaza-diagnostics.sh
#   ./kamiwaza-diagnostics.sh | tee "diagnostics-$(date +%Y%m%d-%H%M).txt"
#
# Inputs:
#   KAMIWAZA_NAMESPACE   namespace of the KamiwazaPlatform (default: kamiwaza-examples)
#   KAMIWAZA_PLATFORM    name of the KamiwazaPlatform (default: the only one)
#   OPERATOR_NAMESPACE   namespace of the operator release (default: kamiwaza-examples-system)
set -euo pipefail

NAMESPACE="${KAMIWAZA_NAMESPACE:-kamiwaza-examples}"
OPERATOR_NAMESPACE="${OPERATOR_NAMESPACE:-kamiwaza-examples-system}"
PLATFORM="${KAMIWAZA_PLATFORM:-}"
if [[ -z $PLATFORM ]]; then
  PLATFORM=$(kubectl --request-timeout=15s -n "$NAMESPACE" get kamiwazaplatforms.platform.kamiwaza.ai \
    -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}')
  if [[ -z $PLATFORM || $PLATFORM == *$'\n'* ]]; then
    echo "Set KAMIWAZA_PLATFORM: expected exactly one platform in $NAMESPACE" >&2
    exit 1
  fi
fi

if [ -t 1 ]; then
  GREEN='\033[0;32m'
  RED='\033[0;31m'
  YELLOW='\033[0;33m'
  NC='\033[0m'
  BOLD='\033[1m'
else
  GREEN=''
  RED=''
  YELLOW=''
  NC=''
  BOLD=''
fi

ERRORS=0
WARNINGS=0
pass() { echo -e "  ${GREEN}[OK]${NC} $1"; }
warn() {
  echo -e "  ${YELLOW}[WARN]${NC} $1"
  WARNINGS=$((WARNINGS + 1))
}
fail() {
  echo -e "  ${RED}[FAIL]${NC} $1"
  ERRORS=$((ERRORS + 1))
}
section() { echo -e "\n${BOLD}=== $1 ===${NC}"; }
indent() { sed 's/^/    /'; }

# ---------------------------------------------------------------
section "Operator"
# ---------------------------------------------------------------
if manager=$(kubectl --request-timeout=15s -n "$OPERATOR_NAMESPACE" get deployment kamiwaza-platform-operator -o json); then
  if jq -e '.spec.replicas > 0 and .metadata.generation != null and
    .status.observedGeneration == .metadata.generation and
    .status.readyReplicas == .spec.replicas and .status.availableReplicas == .spec.replicas' <<<"$manager" >/dev/null; then
    pass "kamiwaza-platform-operator current and available"
  else
    fail "kamiwaza-platform-operator capacity is missing, stale or unavailable"
  fi
  if ERRS=$(kubectl --request-timeout=15s -n "$OPERATOR_NAMESPACE" logs deployment/kamiwaza-platform-operator -c manager --tail=200 2>/dev/null |
    awk '/"level":"error"/ {n++} END {print n+0}'); then
    [ "$ERRS" -eq 0 ] || warn "$ERRS error line(s) in the last 200 manager log lines"
  else
    fail "cannot read manager logs in $OPERATOR_NAMESPACE"
  fi
else
  fail "cannot read deployment kamiwaza-platform-operator in $OPERATOR_NAMESPACE"
fi

# ---------------------------------------------------------------
section "KamiwazaPlatform"
# ---------------------------------------------------------------
if ! snapshot=$(kubectl --request-timeout=15s -n "$NAMESPACE" get kamiwazaplatform "$PLATFORM" -o json |
  jq -ec 'select(type=="object" and (.metadata.generation | type)=="number")'); then
  fail "cannot read current platform status for $PLATFORM"
  snapshot='{}'
else
  if jq -e '.metadata.generation as $g | .status.observedGeneration==$g and
    any(.status.conditions[]?; .type=="Ready" and .status=="True" and .observedGeneration==$g)' <<<"$snapshot" >/dev/null; then
    pass "$PLATFORM Ready at current generation"
  else
    fail "$PLATFORM Ready condition missing, stale or false"
  fi
  echo '  Conditions:'
  jq -r '.status.conditions[]? | [.type,.status,.reason] | @tsv' <<<"$snapshot" | indent
  if missing=$(jq -er '
    def healthy: .state=="Ready" or .state=="ExternalReady";
    [.status.components[]?] as $parts |
    [(.spec.components // {} | to_entries[]) | select(.value.enabled==true) | .key] as $enabled |
    ((["applicationAPI","durableData","identityAndAccess"] - [$parts[].name]) +
      ($enabled - [$parts[] | select(healthy) | .name]) +
      [$parts[] | select((healthy|not) and .state!="DisabledByPlan") | .name]) | unique | join(", ")' <<<"$snapshot") && [[ -z $missing ]]; then
    pass 'all reported components Ready, ExternalReady or disabled by plan'
  else
    fail "component status missing or not Ready: ${missing:-invalid component data}"
    jq -r '.status.components[]? | [.name,.state,.reason,.message] | @tsv' <<<"$snapshot" | indent
  fi
  jq -r '.status.advisories[]? | [.capability,.reason,.message] | @tsv' <<<"$snapshot" | indent
fi

# ---------------------------------------------------------------
section "Pods"
# ---------------------------------------------------------------
# A terminating Pod can still report Running and Ready, so it never counts as healthy.
if ! PODS=$(kubectl --request-timeout=15s -n "$NAMESPACE" get pods -o json | jq -r '.items[] | [.metadata.name, .status.phase,
  (first(.status.conditions[]? | select(.type=="Ready") | .status) // "-"),
  (if .metadata.deletionTimestamp then "Terminating" else "-" end)] | join(" ")'); then
  fail "cannot list Pods"
elif [[ -z $PODS ]]; then
  fail "no platform Pods found"
elif BAD=$(awk '$4 == "Terminating" || ($2 != "Succeeded" && ($2 != "Running" || $3 != "True"))' <<<"$PODS") && [[ -n $BAD ]]; then
  fail "Pods not Ready or Succeeded:"
  echo "$BAD" | indent
else
  pass "all Pods Ready or Succeeded"
fi
if ! RESTARTS=$(kubectl --request-timeout=15s -n "$NAMESPACE" get pods \
  -o jsonpath='{range .items[*]}{.metadata.name}{" "}{range .status.containerStatuses[*]}{.restartCount}{" "}{end}{"\n"}{end}' |
  awk '{t=0; for(i=2;i<=NF;i++) t+=$i; if(t>0) print $1" ("t" restarts)"}'); then
  fail "cannot read Pod restarts"
elif [[ -n $RESTARTS ]]; then
  warn "Pods with restarts:"
  echo "$RESTARTS" | indent
fi

# ---------------------------------------------------------------
section "Stateful services"
# ---------------------------------------------------------------
probe() {
  local rc=0
  timeout -k 5s 20s kubectl --request-timeout=15s -n "$NAMESPACE" exec "$@" >/dev/null 2>&1 || rc=$?
  if [[ $rc == 124 || $rc == 137 ]]; then echo "  $1: database probe timed out"; fi
  return "$rc"
}
if probe core-etcd-0 -c etcd -- etcdctl endpoint health; then
  pass "core-etcd-0 endpoint healthy"
else
  fail "core-etcd-0 endpoint health check failed"
fi
for db in core-postgres-0:core:kamiwaza keycloak-postgres-0::; do
  IFS=: read -r pod user name <<<"$db"
  component=durableData
  if [[ $pod == keycloak-* ]]; then component=identityAndAccess; fi
  state=$(jq -r --arg name "$component" '.status.components[]? | select(.name==$name).state' <<<"$snapshot")
  if [[ $state == DisabledByPlan ]]; then
    echo "  $component disabled by plan; skipping $pod"
    continue
  fi
  if ! kubectl --request-timeout=15s -n "$NAMESPACE" get pod "$pod" >/dev/null 2>&1; then
    fail "missing or unreadable database Pod: $pod"
    continue
  fi
  if probe "$pod" -c postgres -- pg_isready ${user:+-U "$user"} ${name:+-d "$name"}; then
    pass "$pod accepts connections"
  else
    fail "$pod pg_isready failed"
  fi
done

# ---------------------------------------------------------------
section "Model deployments"
# ---------------------------------------------------------------
if ! MODELS=$(kubectl --request-timeout=15s -n "$NAMESPACE" get modeldeployments.serving.kamiwaza.io -o json |
  jq -ec '.items | arrays'); then
  fail "cannot list ModelDeployments"
elif [[ $MODELS == '[]' ]]; then
  pass "no ModelDeployments"
else
  if ! unhealthy=$(jq -r '.[] | .metadata.generation as $g |
    select((($g|type)=="number" and .status.observedGeneration==$g and
      (if .spec.state=="paused" or .spec.state=="stopped" then
        .spec.state as $state | any(.status.conditions[]?; .type=="Ready" and .observedGeneration==$g and
          .status=="False" and .reason==(if $state=="paused" then "Paused" else "Stopped" end))
      else .status.phase=="Ready" and any(.status.conditions[]?; .type=="Ready" and .status=="True" and .observedGeneration==$g) end)) | not) |
    .metadata.name // "unnamed model"' <<<"$MODELS"); then
    fail "invalid ModelDeployment status"
  elif [[ -n $unhealthy ]]; then
    fail "stale or missing ModelDeployment readiness: $unhealthy"
  else
    pass "all ModelDeployments match their requested state at the current generation"
  fi
fi

# ---------------------------------------------------------------
section "Platform edge"
# ---------------------------------------------------------------
if ! kubectl --request-timeout=15s -n "$NAMESPACE" get service kamiwaza-envoy >/dev/null 2>&1; then
  fail "cannot read Service kamiwaza-envoy in $NAMESPACE"
elif ! ENDPOINTS=$(kubectl --request-timeout=15s -n "$NAMESPACE" get endpointslices.discovery.k8s.io \
  -l kubernetes.io/service-name=kamiwaza-envoy \
  -o jsonpath='{range .items[*].endpoints[?(@.conditions.ready==true)]}{.addresses[0]}{"\n"}{end}'); then
  fail "cannot read EndpointSlices for kamiwaza-envoy"
elif [ -z "$ENDPOINTS" ]; then
  fail "kamiwaza-envoy has no ready endpoints"
else
  pass "kamiwaza-envoy has ready endpoints"
fi

# ---------------------------------------------------------------
section "Warning Events (last 20)"
# ---------------------------------------------------------------
kubectl --request-timeout=15s -n "$NAMESPACE" get events --field-selector type=Warning --sort-by=.lastTimestamp 2>/dev/null |
  tail -20 | indent || fail "cannot read Warning Events in $NAMESPACE"

# ---------------------------------------------------------------
section "Summary"
# ---------------------------------------------------------------
if [ "$ERRORS" -eq 0 ] && [ "$WARNINGS" -eq 0 ]; then
  pass "no problems found"
else
  echo "  Errors: $ERRORS, warnings: $WARNINGS"
fi
exit "$ERRORS"
