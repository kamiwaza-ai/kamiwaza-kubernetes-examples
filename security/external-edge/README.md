# External edge TLS and client certificates

The operator owns the Envoy edge and its listener policy. The administrator owns any external Gateway, ingress, or load balancer. It forwards TLS to `kamiwaza-envoy:9443`. See the [TLS passthrough example](../../networking/gateway-api-external-access/).

**Verification:** [Client-certificate acceptance, rejection and policy restoration passed on the Envoy ingress listener.](../../VERIFICATION.md#external-edge-mtls) Verify your external TLS passthrough path separately.

## Require a client certificate at Envoy

Use a disposable platform with a working TLS passthrough path for `spec.domain`. Do not terminate TLS before Envoy when Envoy must authenticate the client certificate. A service or backend certificate presented by an ingress is not the original client's certificate. The internal `https` port is not the public test path.

Create a dedicated ConfigMap with the client CA **in the platform namespace**. Do not add client CA certificates to the server trust bundle:

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n kamiwaza-examples create configmap edge-client-ca \
  --from-file=ca.crt="${CLIENT_CA_FILE:?Set the client CA file}"
```

Prepare a site-specific values file outside the checkout. From [the example](transport-policy-fragment.yaml), copy only `adminPolicy.transport.edge.clientCertificate` into the installed policy. Keep the existing issuance mode, authority references, ingress sources and unrelated settings. Use a new `adminPolicy.revision`. For a new transport policy only, select the approved issuance mode and enable the required transport RBAC. Review the rendered policy before upgrading with the same chart and pins:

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
  --namespace kamiwaza-examples-system --reuse-values \
  --values "${EDGE_VALUES:?Set the reviewed site values path}" \
  --rollback-on-failure --timeout=10m
```

## Check the public listener

Use a valid client certificate and key from the approved client CA. Use the separate server CA for hostname verification:

```bash
url="https://${PLATFORM_DOMAIN:?Set the public platform domain}/.well-known/openid-configuration"
curl --connect-timeout 5 --max-time 20 --fail --silent --show-error --cacert "${PLATFORM_CA_FILE:?Set the server CA file}" \
  --cert "${CLIENT_CERT_FILE:?Set the client certificate}" --key "${CLIENT_KEY_FILE:?Set the client key}" \
  "$url"
```

Repeat without a client certificate and with a certificate from an untrusted CA. Require a TLS rejection in both cases, not a timeout, HTTP error or DNS failure. Compare with the successful request to the same hostname. TLS client acceptance does not grant application permissions or sign in a user.

The operator policy loader must reject [the collision fixture](edge-client-authority-collision-refused.yaml): the public edge client CA cannot use the server trust bundle's ConfigMap name. Use offline policy validation for the fixture. Do not install it.

To clean up, restore the previous policy only if no intervening policy change exists. Remove the client CA ConfigMap after the public listener no longer references it.
