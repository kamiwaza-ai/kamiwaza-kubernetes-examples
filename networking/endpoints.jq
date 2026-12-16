def approved_service($uid; $selector):
  .metadata.uid==$uid and .metadata.deletionTimestamp==null and
  .spec.type=="ClusterIP" and .spec.externalName==null and
  (.spec.clusterIP | strings | length>0) and .spec.clusterIP!="None" and
  .spec.publishNotReadyAddresses!=true and ($selector|length)>0 and .spec.selector==$selector;

# Resolve a named or numeric target against the same Ready Pod as the slice.
def serves_tcp($target; $port):
  any(.status.conditions[]?; .type=="Ready" and .status=="True") and
  any(.spec.containers[].ports[]?; (.protocol // "TCP")=="TCP" and .containerPort==$port and
    (if ($target|type)=="number" then $port==$target else .name==$target end));

# Validate the whole selected Service, not just one matching endpoint.
def ready_targets($service; $ns; $name; $port):
  [.items[] |
    if (.metadata.deletionTimestamp != null or
        (any(.metadata.ownerReferences[]; .kind=="Service" and .uid==$service) | not) or
        ([.ports[] | select(.name==$name and .protocol=="TCP") | .port] != [$port]))
    then error("unexpected Service or resolved port") else . end |
    .addressType as $family | .endpoints[] | select(.conditions.ready!=false) |
    if .conditions.ready==true and .conditions.terminating!=true and .targetRef.kind=="Pod" and
      .targetRef.namespace==$ns and .targetRef.uid and .targetRef.name and (.addresses|length)>0
    then .targetRef as $ref | .addresses[] |
      {name:$ref.name, uid:$ref.uid, family:$family, ip:., port:$port}
    else error("unverified serving endpoint") end] | unique |
  if length==0 then error("no ready endpoints") else . end;

def matches_pod($pod):
  . as $target |
  .name==$pod.metadata.name and .uid==$pod.metadata.uid and $pod.metadata.deletionTimestamp==null and
  .family==(if (.ip|contains(":")) then "IPv6" else "IPv4" end) and
  any($pod.status.podIPs[]; .ip==$target.ip);
