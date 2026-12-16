# Gateway API access to the platform edge

Publish the platform through an administrator-owned Gateway. The Gateway forwards TLS to the operator's Envoy edge. Envoy serves the platform certificate, routes requests, and enforces platform authorization.

**Verification:** An internal Gateway passed TLS through to Envoy. Authenticated requests succeeded and anonymous requests failed. A [separate test](../../VERIFICATION.md#gateway-access) verified automatic withdrawal with a patched manager. Neither test used public DNS or a public listener.

## Prerequisites

- A Ready [quickstart platform](../../operator/quickstart/) and the matching chart inputs in the current Bash shell.
- A Gateway API 1.5 or later installation that serves `gateway.networking.k8s.io/v1` `TLSRoute` and supports TLS passthrough.
- An approved namespace for the Gateway **data plane** Pods and a CNI that enforces NetworkPolicy.
- Control of the DNS record for `KamiwazaPlatform.spec.domain`. Leave it unpublished until the final checks pass. The Envoy listener certificate must cover that hostname. Obtain its CA from the issuer.

## 1. Admit the Gateway data plane

Use [operator-values.yaml](operator-values.yaml) as a reference, not an upgrade overlay. In a private copy of the installed values add the Gateway data-plane namespace to `adminPolicy.transport.edge.exposure.allowedSources.namespaces`. Keep the existing sources, issuance mode, authority settings and proxy trust. Use the sample issuance mode only for a new policy. Set a new policy revision. Check the rendered difference before applying it.

Upgrade the operator release without changing its chart or image pins:

```bash
set -euo pipefail
# Use the original quickstart manager.json and independently approved current revision.
ns=kamiwaza-examples-system
operator=kamiwaza-platform-operator
admin=(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$ns")
ns_uid=$("${admin[@]}" get namespace "$ns" -o jsonpath='{.metadata.uid}')
uid=$("${admin[@]}" get deployment "$operator" -o jsonpath='{.metadata.uid}')
jq -e --arg c "$EXPECTED_CONTEXT" --arg n "$ns" --arg r "$operator" --arg ns "${ns_uid:?}" --arg uid "${uid:?}" '
  .context==$c and .namespace==$n and .release==$r and .namespaceUID==$ns and .deploymentUID==$uid' "${MANAGER_RECORD:?}"
helm --kube-context "$EXPECTED_CONTEXT" -n "$ns" history "$operator" --max 1 -o json |
  jq -e --arg v "${MANAGER_REVISION:?}" 'length==1 and .[0].status=="deployed" and (.[0].revision|tostring)==$v'
helm --kube-context "$EXPECTED_CONTEXT" upgrade kamiwaza-platform-operator "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples-system \
  --reuse-values --values "${GATEWAY_VALUES:?Set the reviewed site values path}" \
  --rollback-on-failure --timeout=10m
```

## 2. Publish port 9443

From the approved installation record supply `ENVOY_SERVICE_UID`, `ENVOY_DEPLOYMENT`, `ENVOY_DEPLOYMENT_UID`, `ENVOY_SELECTOR` (JSON), `ENVOY_TARGET` (Service targetPort) and `ENVOY_PORT` (resolved number). Set `PLATFORM_DOMAIN` and the approved `GATEWAY_CONTROLLER` from the administrator inventory. Set `DNS_TARGET_TYPE` (`IPAddress` or `Hostname`) and `DNS_TARGET` from the independent address allocation approved by the Gateway owner. For a fresh dynamic allocation, reserve the address first or obtain approval before continuing from the saved receipts. This example requires a single published Gateway status address. Stop if the controller only reports an external record. Stop on any change during publication.

Copy [gateway.yaml](gateway.yaml) to `gateway.local.yaml`. Set the GatewayClass, namespace, and hostname. The sample places both resources in the platform namespace, so a cross-namespace backend grant is not needed.

```bash
set -euo pipefail
umask 077
# For an existing Gateway first set GATEWAY_NAME and GATEWAY_UID from its owner’s approved record.
NS=${PLATFORM_NAMESPACE:?Set the platform namespace}
route_client=(kubectl --context "${EXPECTED_CONTEXT:?}" -n "$NS")
# Require INSTALLATION_RECORD and ENVOY_SERVICE_UID from the approved installation.
exposure_target() {
  local ns_uid platform_uid
  ns_uid=$("${route_client[@]}" --request-timeout=15s get namespace "$NS" -o jsonpath='{.metadata.uid}') || return 1
  platform_uid=$("${route_client[@]}" --request-timeout=15s get kamiwazaplatform kamiwaza -o jsonpath='{.metadata.uid}') || return 1
  jq -e --arg c "$EXPECTED_CONTEXT" --arg ns "$NS" --arg n "${ns_uid:?}" --arg p "${platform_uid:?}" '
    .context==$c and .namespace==$ns and .namespaceUID==$n and .platformUID==$p' "${INSTALLATION_RECORD:?}" >/dev/null || return 1
  "${route_client[@]}" --request-timeout=15s get service kamiwaza-envoy -o json |
    jq -e --arg uid "${ENVOY_SERVICE_UID:?}" --arg p "$platform_uid" '
      .metadata.uid==$uid and .metadata.deletionTimestamp==null and
      any(.metadata.ownerReferences[]; .controller and .kind=="KamiwazaPlatform" and .uid==$p) and
      any(.spec.ports[]; .name=="ingress" and .protocol=="TCP" and .port==9443)' >/dev/null
}
envoy_backends() {
  local svc slices rows pod row rs target_port
  local k=("${route_client[@]}" --request-timeout=15s)
  svc=$("${k[@]}" get service kamiwaza-envoy -o json)
  jq -L ../../networking -e --arg uid "$ENVOY_SERVICE_UID" --argjson selector "${ENVOY_SELECTOR:?Approved JSON selector}" \
    --arg target "${ENVOY_TARGET:?Approved targetPort}" '
    include "endpoints"; approved_service($uid; $selector) and
    any(.spec.ports[]; .name=="ingress" and .protocol=="TCP" and .port==9443 and (.targetPort|tostring)==$target)' <<<"$svc" >/dev/null
  "${k[@]}" get deployment "${ENVOY_DEPLOYMENT:?}" -o json |
    jq -e --arg uid "${ENVOY_DEPLOYMENT_UID:?}" --arg p "$(jq -er .platformUID "$INSTALLATION_RECORD")" '
      .metadata.uid==$uid and .metadata.deletionTimestamp==null and
      any(.metadata.ownerReferences[]; .controller and .kind=="KamiwazaPlatform" and .uid==$p)' >/dev/null
  target_port=$(jq -ec '.spec.ports[] | select(.name=="ingress") | .targetPort' <<<"$svc")
  slices=$("${k[@]}" get endpointslices -l kubernetes.io/service-name=kamiwaza-envoy -o json)
  rows=$(jq -L ../../networking -er --arg uid "$ENVOY_SERVICE_UID" --arg ns "$NS" --argjson port "${ENVOY_PORT:?Resolved ingress port}" '
    include "endpoints"; ready_targets($uid; $ns; "ingress"; $port)[] | @json' <<<"$slices")
  while IFS= read -r row; do
    pod=$(jq -er .name <<<"$row")
    rs=$("${k[@]}" get pod "$pod" -o json | jq -L ../../networking -ec --argjson target "$row" --argjson declared "$target_port" '
      include "endpoints"; . as $pod | select(($target | matches_pod($pod)) and
        serves_tcp($declared; $target.port)) |
      .metadata.ownerReferences[] | select(.controller and .kind=="ReplicaSet")')
    "${k[@]}" get replicaset "$(jq -er .name <<<"$rs")" -o json |
      jq -e --argjson rs "$rs" --arg uid "$ENVOY_DEPLOYMENT_UID" '.metadata.uid==$rs.uid and
        any(.metadata.ownerReferences[]; .controller and .kind=="Deployment" and .uid==$uid)' >/dev/null
  done <<<"$rows"
  printf '%s\n' "$rows"
}
shopt -s inherit_errexit
exposure_target
route_receipt=$(mktemp -d)
envoy_backends >"$route_receipt/backends"
printf 'Private routing receipts: %s\n' "$route_receipt"
resources=(Gateway TLSRoute)
case "${GATEWAY_MODE:?Choose fresh or existing}" in
  fresh) ;;
  existing)
    resources=(TLSRoute)
    test "$("${route_client[@]}" --request-timeout=15s get gateway "$GATEWAY_NAME" -o jsonpath='{.metadata.uid}')" = "${GATEWAY_UID:?}" ;;
  *) exit 1 ;;
esac
yq -o=json 'select(.kind=="Gateway")' gateway.local.yaml |
  jq -se 'select(length==1) | [.[0].spec.listeners[] | select(.name=="platform-tls")] |
    select(length==1) | .[0] | select((.allowedRoutes.namespaces.from // "Same")=="Same")' >"$route_receipt/listener.json"
for kind in "${resources[@]}"; do
  yq -o=json "select(.kind==\"$kind\")" gateway.local.yaml |
    jq -se --arg n "$NS" 'select(length==1) | .[0] | select(.metadata.namespace==$n)' >"$route_receipt/$kind.json"
  "${route_client[@]}" --request-timeout=30s create --dry-run=server --validate=strict -f "$route_receipt/$kind.json" -o name
done
```

Use Mike Farah yq v4. For `fresh`, review both new resources. For `existing`, set `GATEWAY_NAME` and `GATEWAY_UID` from the owner's record before preview. For either mode, have the Gateway administrator approve `listener.json` from the local manifest, including TLS settings, `Same` namespace attachment and allowed route kinds. For an existing Gateway, match its approved listener in that file without submitting a Gateway. Review the new TLSRoute, including its parent name, namespace and hostname. Never patch or delete that Gateway. Stop on conflict. After approval in the same shell:

```bash
approved_route() {
  jq -e --slurpfile approved "$route_receipt/TLSRoute.json" --arg ns "$NS" '
    def effective:
      .spec | .parentRefs |= map(.group |= (. // "gateway.networking.k8s.io") | .kind |= (. // "Gateway") | .namespace |= (. // $ns)) |
      .rules |= map(.backendRefs |= map(.group |= (. // "") | .kind |= (. // "Service") | .namespace |= (. // $ns) | .weight |= (. // 1)));
    .metadata.deletionTimestamp==null and effective==($approved[0]|effective)' >/dev/null
}
route_accepted() {
  jq -e --arg name "$GATEWAY_NAME" --arg ns "$NS" --arg controller "${GATEWAY_CONTROLLER:?}" '
    .metadata.generation as $g | any(.status.parents[]?;
      .controllerName==$controller and .parentRef.name==$name and (.parentRef.namespace // $ns)==$ns and
      .parentRef.sectionName=="platform-tls" and (.parentRef.kind // "Gateway")=="Gateway" and
      (.parentRef.group // "gateway.networking.k8s.io")=="gateway.networking.k8s.io" and
      (.parentRef.port // 443)==443 and
      any(.conditions[]?; .type=="Accepted" and .status=="True" and .observedGeneration==$g) and
      any(.conditions[]?; .type=="ResolvedRefs" and .status=="True" and .observedGeneration==$g))' <<<"$current" >/dev/null
}
check_listener() {
  "${route_client[@]}" --request-timeout=15s get gateway "$GATEWAY_NAME" -o json |
    jq -er --arg uid "${GATEWAY_UID:?}" --arg host "${PLATFORM_DOMAIN:?}" --arg phase "$1" \
      --arg type "${DNS_TARGET_TYPE:?}" --arg address "${DNS_TARGET:?}" --slurpfile approved "$route_receipt/listener.json" '
      def effective:
        .allowedRoutes.namespaces.from //= "Same" |
        .allowedRoutes.kinds |= ((. // []) | map(.group //= "gateway.networking.k8s.io") | sort_by(.group,.kind));
      .metadata.generation as $g |
      def programmed: any(.conditions[]?; .type=="Programmed" and .status=="True" and .observedGeneration==$g);
      select($phase=="preview" or (($g|type)=="number" and (.status|programmed) and
        ($type=="IPAddress" or $type=="Hostname") and (.status.addresses|length)==1 and
        (.status.addresses[0].type // "IPAddress")==$type and .status.addresses[0].value==$address and
        any(.status.listeners[]?; .name=="platform-tls" and programmed))) |
      select(.metadata.uid==$uid and .metadata.deletionTimestamp==null and any(.spec.listeners[];
        .name=="platform-tls" and .protocol=="TLS" and .port==443 and .tls.mode=="Passthrough" and .hostname==$host and
        (.allowedRoutes.namespaces.from // "Same")=="Same" and effective==($approved[0]|effective))) |
      if $phase=="preview" then "Listener matched" else [.status.addresses[0] | (.type // "IPAddress"),.value] | @tsv end'
}
for kind in "${resources[@]}"; do
  exposure_target
  if [[ $kind == TLSRoute ]]; then
    if [[ $GATEWAY_MODE == fresh ]]; then read -r GATEWAY_NAME GATEWAY_UID <"$route_receipt/Gateway.uid"; fi
    check_listener preview
    jq -e --arg name "$GATEWAY_NAME" --arg ns "$NS" --arg host "$PLATFORM_DOMAIN" '
      .spec.hostnames==[$host] and (.spec.parentRefs | length==1 and .[0].name==$name and
        (.[0].namespace // $ns)==$ns and (.[0].kind // "Gateway")=="Gateway" and
        (.[0].group // "gateway.networking.k8s.io")=="gateway.networking.k8s.io" and
        .[0].sectionName=="platform-tls" and (.[0].port // 443)==443)' "$route_receipt/TLSRoute.json"
    envoy_backends | cmp - "$route_receipt/backends"
    jq -e '.spec.rules | length>0 and all(.[]; (.backendRefs|length)>0 and all(.backendRefs[];
      .name=="kamiwaza-envoy" and (.kind // "Service")=="Service" and (.group // "")=="" and
      .namespace==null and .port==9443))' "$route_receipt/$kind.json"
  fi
  "${route_client[@]}" --request-timeout=30s create --field-manager=platform-administrator -f "$route_receipt/$kind.json" -o json |
    tee "$route_receipt/$kind.created" | jq -er '[.metadata.name,.metadata.uid] | @tsv' >"$route_receipt/$kind.uid"
  if [[ $kind == TLSRoute ]]; then approved_route <"$route_receipt/$kind.created"; fi
done
"${route_client[@]}" wait --for=condition=Programmed "gateway/$GATEWAY_NAME" --timeout=10m
check_listener programmed
read -r route route_uid <"$route_receipt/TLSRoute.uid"
printf 'Route receipts: %s\n' "$route_receipt"
deadline=$((SECONDS + 180))
while :; do
  current=$("${route_client[@]}" --request-timeout=15s get tlsroute "$route" -o json)
  approved_route <<<"$current"
  jq -e --arg uid "$route_uid" '.metadata.uid==$uid and .metadata.deletionTimestamp==null' <<<"$current" >/dev/null
  if route_accepted; then break; fi
  if ((SECONDS >= deadline)); then
    jq '.status.parents' <<<"$current" >&2
    echo "Route not accepted. Inspect or withdraw using $route_receipt; do not recreate." >&2
    exit 1
  fi
  sleep 3
done
dns_target=$(check_listener programmed)
envoy_backends | cmp - "$route_receipt/backends"
accepted_generation=$(jq -er .metadata.generation <<<"$current")
current=$("${route_client[@]}" --request-timeout=15s get tlsroute "$route" -o json)
jq -e --arg uid "$route_uid" --argjson g "$accepted_generation" '.metadata.uid==$uid and .metadata.generation==$g' <<<"$current" >/dev/null
approved_route <<<"$current"
route_accepted
printf 'Verified DNS target: %s\n' "$dns_target"
```

Require `Accepted=True` and `ResolvedRefs=True` for the route at its current generation. Publish only the printed `Verified DNS target`. If the check stops, keep the receipts and do not change DNS. The backend is the `ingress` port (`9443`) on `kamiwaza-envoy`. Do not route to Core or Keycloak directly. This path does not use `HTTPRoute`, `BackendTLSPolicy`, or a Gateway TLS Secret.

## 3. Verify the public path

Set `PLATFORM_DOMAIN` to the platform hostname. Verify HTTPS and confirm discovery advertises that authority:

```bash
base="https://${PLATFORM_DOMAIN:?Set the platform domain}"
curl --connect-timeout 5 --max-time 20 --fail --silent --show-error --cacert "${PLATFORM_CA_FILE:?Set the server CA file}" "$base/" >/dev/null
curl --connect-timeout 5 --max-time 20 --fail --silent --show-error --cacert "$PLATFORM_CA_FILE" "$base/.well-known/openid-configuration" |
  jq -e --arg base "$base" '.issuer | startswith($base + "/")'
```

Sign in through the public hostname and open an authorized application page. In another browser profile, confirm an unauthenticated request cannot read an admin resource. A successful TLS handshake alone is not authorization proof.

After withdrawing the test DNS record, remove only successfully created objects. Keep partial receipts; reconcile any unknown create outcome before cleanup. On a UID conflict stop for owner review:

```bash
for pair in TLSRoute:tlsroutes Gateway:gateways; do
  file="${route_receipt:?}/${pair%:*}.uid"
  if [[ ! -s $file ]]; then continue; fi
  read -r name uid <"$file"
  jq -n --arg uid "${uid:?}" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
    "${route_client[@]}" --request-timeout=30s delete --raw "/apis/gateway.networking.k8s.io/v1/namespaces/$NS/${pair#*:}/$name" -f - >/dev/null
done
```

Remove the source from the operator policy only if no other ingress uses it. Use a new policy revision.

Verify the effective `NetworkPolicy` on `kamiwaza-envoy` after withdrawal. Compare all sources for TCP port 9443 with the approved list. Check other policies that select the same Pods for overlapping grants. A successful Helm rollback and `Ready=True` do not prove withdrawal. If the temporary source still has access, stop and notify the platform administrator.
