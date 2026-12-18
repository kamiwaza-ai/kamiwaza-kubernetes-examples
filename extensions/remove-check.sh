#!/usr/bin/env bash
# Remove only check resources recorded by the matching example's create command.
set -euo pipefail
namespace=${1:?Supply the example namespace}
receipt=${2:?Supply the private creation receipt}
case "$namespace" in
kw-tool-sandbox) check=tool-check ;;
kw-persistent-extension) check=workflow-check ;;
*)
  echo 'Unknown check namespace' >&2
  exit 1
  ;;
esac
[[ -s $receipt ]] || exit 1
# Bash 3.2 has no mapfile; read the four receipt lines directly.
target=()
while IFS= read -r line; do target+=("$line"); done <"${receipt}.target"
[[ ${target[0]:?} == "${EXPECTED_CONTEXT:?}" && ${target[1]:?} == "$namespace" ]] || exit 1
digest=${target[3]:?Missing original package digest}
[[ $digest =~ ^sha256:[a-f0-9]{64}$ ]] || exit 1
client=(kubectl --context "$EXPECTED_CONTEXT")
current_ns=$("${client[@]}" --request-timeout=15s get namespace "$namespace" -o jsonpath='{.metadata.uid}')
[[ $current_ns == "${target[2]:?}" ]] || exit 1
# The receipt lists the Job last. Remove it first, so no check Pod loses its access while running.
# Read the whole receipt before any delete; a read error stops here.
records=$(awk '$1 == "Job"' "$receipt" && awk '$1 != "Job"' "$receipt")
# A check receipt without its Job record is from a partial creation whose Job may still run.
# Application receipts list only the Extension, its bundle ConfigMap and a SandboxPool.
[[ $records == "Job $check "* ]] || ! grep -qvE '^(Extension|ConfigMap|SandboxPool) ' <<<"$records" || {
  echo "Receipt has no $check Job record; reconcile the partial creation by hand" >&2
  exit 1
}
while read -r kind name uid extra; do
  [[ -n $uid && -z $extra ]] || exit 1
  case "$kind" in
  Extension | ConfigMap | SandboxPool)
    case "$namespace/$kind/$name" in
    kw-tool-sandbox/Extension/isolated-tool | kw-persistent-extension/Extension/persistent-workflow)
      group=apis/extensions.kamiwaza.io/v1alpha1
      resource=extensions
      ;;
    kw-tool-sandbox/SandboxPool/kamiwaza-sandbox)
      group=apis/extensions.kamiwaza.io/v1alpha1
      resource=sandboxpools
      ;;
    "$namespace/ConfigMap/extension-bundle-${digest:7:12}")
      group=api/v1
      resource=configmaps
      ;;
    *) exit 1 ;;
    esac
    ;;
  Job)
    group=apis/batch/v1
    resource=jobs
    ;;
  ServiceAccount)
    group=api/v1
    resource=serviceaccounts
    ;;
  Role)
    group=apis/rbac.authorization.k8s.io/v1
    resource=roles
    ;;
  RoleBinding)
    group=apis/rbac.authorization.k8s.io/v1
    resource=rolebindings
    ;;
  NetworkPolicy)
    group=apis/networking.k8s.io/v1
    resource=networkpolicies
    ;;
  *)
    echo 'Unknown check resource' >&2
    exit 1
    ;;
  esac
  if [[ $kind == NetworkPolicy ]]; then
    [[ $name == "${check}-to-api" || $name == "${check}-to-controller" ]] || exit 1
  elif [[ $kind != Extension && $kind != SandboxPool && $kind != ConfigMap ]]; then
    [[ $name == "$check" ]] || exit 1
  fi
  trap 'echo "Pending cleanup: $kind/$name. Keep the receipt and reconcile before retrying." >&2' ERR
  current=$("${client[@]}" --request-timeout=15s -n "$namespace" get "$resource" "$name" --ignore-not-found -o jsonpath='{.metadata.uid}')
  [[ -n $current ]] || continue
  if [[ $current != "$uid" ]]; then
    echo "$kind/$name changed identity; stop cleanup" >&2
    exit 1
  fi
  if [[ $kind == ConfigMap || $kind == SandboxPool ]]; then
    "${client[@]}" --request-timeout=15s -n "$namespace" get extensions.extensions.kamiwaza.io -o json |
      jq -e '.items | arrays | length==0' >/dev/null
  fi
  # Foreground keeps a Job until its Pods are gone, so no check Pod outlives its policies.
  jq -n --arg uid "$uid" --arg kind "$kind" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}} +
    if $kind=="Job" then {propagationPolicy:"Foreground"} else {} end' |
    "${client[@]}" --request-timeout=30s delete --raw "/$group/namespaces/$namespace/$resource/$name" -f - >/dev/null
  if [[ $kind == Extension || $kind == Job ]]; then
    "${client[@]}" -n "$namespace" wait --for=delete "$resource/$name" --timeout=5m
  fi
  trap - ERR
done <<<"$records"
