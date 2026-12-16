#!/usr/bin/env bash
# Source in either scheduling scenario after setting the approved inventory.
NS=kamiwaza-examples
api=(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$NS")
selector=$("${api[@]}" get platformscaletarget kamiwaza-application-api -o jsonpath='{.status.selector}')
owned_ready() {
  local replicas
  "${api[@]}" get deployment core-api -o json |
    jq -e --arg uid "${API_DEPLOYMENT_UID:?}" --arg platform "${PLATFORM_UID:?}" '
      .metadata.uid==$uid and .metadata.deletionTimestamp==null and
      any(.metadata.ownerReferences[]; .controller and .kind=="KamiwazaPlatform" and .uid==$platform)' >/dev/null || return 1
  replicas=$("${api[@]}" get replicasets -l "${selector:?}" -o json |
    jq -ec --arg uid "$API_DEPLOYMENT_UID" '[.items[] | select(.metadata.deletionTimestamp==null and
      any(.metadata.ownerReferences[]; .controller and .kind=="Deployment" and .uid==$uid)) | .metadata.uid]') || return 1
  "${api[@]}" get pods -l "$selector" -o json |
    jq -e --argjson allowed "$replicas" '[.items[] | select(.metadata.deletionTimestamp == null and
      any(.status.conditions[]?; .type=="Ready" and .status=="True")) |
      if any(.metadata.ownerReferences[]?; .controller and .kind=="ReplicaSet" and
        (.uid as $id | ($allowed|index($id))!=null)) then
        {metadata:{name:.metadata.name,uid:.metadata.uid},status:{podIPs:.status.podIPs,conditions:.status.conditions},spec:{containers:[.spec.containers[] | {ports}]},node:.spec.nodeName}
      else error("unapproved Core replica") end]'
}

api_pods() {
  local pods listener
  pods=$(owned_ready) || return 1
  listener=$("${api[@]}" get service core-api -o json |
    jq -L ../../networking -ec --arg target "${API_TARGET:?Approved targetPort}" --arg uid "${API_SERVICE_UID:?}" --argjson selector "${API_SELECTOR:?}" '
      include "endpoints"; select(approved_service($uid; $selector)) |
      .spec.ports[] | select(.port==7777 and .protocol=="TCP" and (.targetPort|tostring)==$target) |
      {name:(.name // ""),targetPort}') || return 1
  "${api[@]}" get endpointslices -l kubernetes.io/service-name=core-api -o json |
    jq -L ../../networking -e --arg service "$API_SERVICE_UID" --argjson listener "$listener" --arg ns "$NS" --argjson pods "$pods" '
      include "endpoints"; ready_targets($service; $ns; $listener.name; 7777) as $targets |
      select(all($targets[]; . as $t | any($pods[]; serves_tcp($listener.targetPort; $t.port) and (. as $pod | $t | matches_pod($pod))))) |
      select(([$targets[].uid]|unique)==([$pods[].metadata.uid]|unique)) |
      $pods | map({name:.metadata.name,uid:.metadata.uid,node})'
}
