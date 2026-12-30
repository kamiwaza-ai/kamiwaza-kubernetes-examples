#!/usr/bin/env bash
set -euo pipefail

namespace="${KAMIWAZA_NAMESPACE:-kamiwaza-examples}"
manager_namespace="${KAMIWAZA_MANAGER_NAMESPACE:-kamiwaza-examples-system}"
platform="${KAMIWAZA_PLATFORM_NAME:-kamiwaza}"
resource="kamiwazaplatforms.platform.kamiwaza.ai"

echo "Checking the shared manager"
kubectl -n "${manager_namespace}" rollout status \
  deployment/kamiwaza-platform-operator \
  --timeout=5m

kubectl --request-timeout=15s -n "$manager_namespace" get deployment kamiwaza-platform-operator -o json |
  jq -e '.spec.replicas > 0 and .metadata.generation != null and
    .status.observedGeneration == .metadata.generation and
    .status.availableReplicas == .spec.replicas' >/dev/null || {
  echo "Manager capacity is missing, stale or unavailable" >&2
  exit 1
}

echo "Waiting for platform reconciliation"
kubectl -n "${namespace}" wait \
  --for=condition=Ready \
  "${resource}/${platform}" \
  --timeout=45m

state="$(kubectl --request-timeout=15s -n "${namespace}" get "${resource}" "${platform}" \
  -o jsonpath='{.spec.version}{"|"}{.status.currentVersion}{"|"}{.metadata.generation}{"|"}{range .status.conditions[?(@.type=="Ready")]}{.status}{"|"}{.observedGeneration}{end}')"
IFS='|' read -r requested_version current_version generation ready observed_generation <<<"${state}"

if [[ -z ${requested_version} || ${current_version} != "${requested_version}" ]]; then
  echo "Expected currentVersion '${requested_version}', got '${current_version}'" >&2
  exit 1
fi
if [[ ${ready} != True || -z ${generation} || ${observed_generation} != "${generation}" ]]; then
  echo "Expected Ready=True at generation '${generation}', got '${ready}' at '${observed_generation}'" >&2
  exit 1
fi

echo "Platform components"
kubectl --request-timeout=15s -n "${namespace}" get "${resource}" "${platform}" \
  -o jsonpath='{range .status.components[*]}{.name}{"\t"}{.state}{"\t"}{.reason}{"\n"}{end}'

echo "Model deployments"
kubectl --request-timeout=15s -n "${namespace}" get modeldeployments.serving.kamiwaza.ai
