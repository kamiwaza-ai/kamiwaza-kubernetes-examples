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
NS=${PLATFORM_NAMESPACE:?Set the platform namespace}
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n "$NS" apply --server-side --dry-run=server --validate=strict -f gateway.local.yaml
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n "$NS" apply --server-side --field-manager=platform-administrator -f gateway.local.yaml
kubectl --context "${EXPECTED_CONTEXT:?}" -n "$NS" wait --for=condition=Programmed gateway/kamiwaza-gateway --timeout=10m
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n "$NS" describe tlsroute kamiwaza-platform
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

Remove only the Gateway and route created for this run during cleanup. Remove the source from the operator policy only if no other ingress uses it. Use a new policy revision.
