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
while read -r kind name uid extra; do
  [[ -n $uid && -z $extra ]] || exit 1
  case "$kind" in
  Job)
    group=apis/batch/v1
    resource=jobs
    ;;
  ServiceAccount)
    group=api/v1
    resource=serviceaccounts
    ;;
  Role | RoleBinding)
    group=apis/rbac.authorization.k8s.io/v1
    resource=${kind,,}s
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
  else
    [[ $name == "$check" ]] || exit 1
  fi
  current=$(kubectl -n "$namespace" get "$resource" "$name" --ignore-not-found -o jsonpath='{.metadata.uid}')
  [[ -n $current ]] || continue
  if [[ $current != "$uid" ]]; then
    echo "$kind/$name changed identity; stop cleanup" >&2
    exit 1
  fi
  jq -n --arg uid "$uid" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
    kubectl delete --raw "/$group/namespaces/$namespace/$resource/$name" -f - >/dev/null
done <"$receipt"
