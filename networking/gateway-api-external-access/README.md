# Gateway API access to the platform edge

Publish the platform through an administrator-owned Gateway. The Gateway forwards TLS to the operator's Envoy edge. Envoy serves the platform certificate, routes requests, and enforces platform authorization.

**Verification:** An internal Gateway passed TLS through to Envoy. Authenticated requests succeeded and anonymous requests failed. The [test](../../VERIFICATION.md#gateway-access) used a loopback forward to the Gateway, not public DNS or a public listener.

## Prerequisites

- A Ready [quickstart platform](../../operator/quickstart/) and the matching chart inputs in the current Bash shell.
- A Gateway API 1.5 or later installation that serves `gateway.networking.k8s.io/v1` `TLSRoute` and supports TLS passthrough.
- An approved namespace for the Gateway **data plane** Pods and a CNI that enforces NetworkPolicy.
- DNS for `KamiwazaPlatform.spec.domain` pointing to the Gateway address. The Envoy listener certificate must cover that hostname. Obtain its CA from the issuer.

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
      any(.spec.ports[]; .name=="ingress" and .port==9443)' >/dev/null
}
exposure_target
route_receipt=$(mktemp -d)
printf 'Private routing receipts: %s\n' "$route_receipt"
resources=(Gateway TLSRoute)
case "${GATEWAY_MODE:?Choose fresh or existing}" in
  fresh) ;;
  existing)
    resources=(TLSRoute)
    test "$("${route_client[@]}" --request-timeout=15s get gateway "$GATEWAY_NAME" -o jsonpath='{.metadata.uid}')" = "${GATEWAY_UID:?}" ;;
  *) exit 1 ;;
esac
for kind in "${resources[@]}"; do
  yq -o=json "select(.kind==\"$kind\")" gateway.local.yaml |
    jq -se --arg n "$NS" 'select(length==1) | .[0] | select(.metadata.namespace==$n)' >"$route_receipt/$kind.json"
  "${route_client[@]}" --request-timeout=30s create --dry-run=server --validate=strict -f "$route_receipt/$kind.json" -o name
done
```

Use Mike Farah yq v4. For `fresh`, review both new resources. For `existing`, set `GATEWAY_NAME` and `GATEWAY_UID` from the owner's record before preview. Review **only** the new TLSRoute, including its parent name, allowed namespace, listener and hostname with the Gateway administrator. Never patch or delete that Gateway. Stop on conflict. After approval in the same shell:

```bash
if [[ $GATEWAY_MODE == existing ]]; then
  test "$("${route_client[@]}" --request-timeout=15s get gateway "$GATEWAY_NAME" -o jsonpath='{.metadata.uid}')" = "$GATEWAY_UID"
  jq -e --arg name "$GATEWAY_NAME" --arg ns "$NS" '.spec.parentRefs | length==1 and .[0].name==$name and (.[0].namespace // $ns)==$ns' "$route_receipt/TLSRoute.json"
fi
for kind in "${resources[@]}"; do
  exposure_target
  if [[ $kind == TLSRoute ]]; then
    jq -e '.spec.rules | length>0 and all(.[]; (.backendRefs|length)>0 and all(.backendRefs[];
      .name=="kamiwaza-envoy" and (.kind // "Service")=="Service" and (.group // "")=="" and
      .namespace==null and .port==9443))' "$route_receipt/$kind.json"
  fi
  "${route_client[@]}" --request-timeout=30s create --field-manager=platform-administrator -f "$route_receipt/$kind.json" -o json |
    jq -er '[.metadata.name,.metadata.uid] | @tsv' >"$route_receipt/$kind.uid"
done
if [[ $GATEWAY_MODE == fresh ]]; then GATEWAY_NAME=$(cut -f1 "$route_receipt/Gateway.uid"); fi
"${route_client[@]}" wait --for=condition=Programmed "gateway/$GATEWAY_NAME" --timeout=10m
"${route_client[@]}" --request-timeout=30s describe tlsroute "$(cut -f1 "$route_receipt/TLSRoute.uid")"
```

Require `Accepted=True` and `ResolvedRefs=True` for the route at its current generation. Point DNS to the programmed address. The backend is the `ingress` port (`9443`) on `kamiwaza-envoy`. Do not route to Core or Keycloak directly. This path does not use `HTTPRoute`, `BackendTLSPolicy`, or a Gateway TLS Secret.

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
