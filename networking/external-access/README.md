# Platform access and diagnostics

Use the operator-owned `kamiwaza-envoy` Service for platform HTTPS. Its `https` port (`443`) is the internal entry point. Its `ingress` port (`9443`) serves approved external front doors. Backend Services are not public entry points.

**Verification:** The [loopback check](../../VERIFICATION.md#service-access) verified TLS, the frontend, OIDC discovery, API and browser sign-in, and protected requests. It did not test public DNS or an external listener.

## Verify the edge locally

Use a Ready [quickstart platform](../../operator/quickstart/) and a kube context you have reviewed. Use an authorized administrator account with port-forward permission. Bind the forward to loopback only:

```bash
NS=kamiwaza-examples
kubectl -n "$NS" port-forward --address 127.0.0.1 svc/kamiwaza-envoy 8443:443
```

In another terminal, set `PLATFORM_DOMAIN` from `spec.domain`. Point curl at the forward without changing the TLS hostname or HTTP authority. Use the server CA that signs the platform listener:

```bash
host=${PLATFORM_DOMAIN:?Set the platform domain}
ca=${PLATFORM_CA_FILE:?Set the approved server CA file}
curl --connect-timeout 5 --max-time 20 --fail --silent --show-error --cacert "$ca" \
  --connect-to "$host:443:127.0.0.1:8443" "https://$host/" >/dev/null
curl --connect-timeout 5 --max-time 20 --fail --silent --show-error --cacert "$ca" \
  --connect-to "$host:443:127.0.0.1:8443" "https://$host/.well-known/openid-configuration" |
  jq -e --arg origin "https://$host" '.issuer | startswith($origin + "/")'
```

Stop the port-forward after the check. This verifies the edge without changing DNS. Do not use a loopback URL as the issuer or a browser login address.

## Verify public access

Configure an administrator-owned front door, such as a load balancer, ingress or Gateway, that passes TLS through to `kamiwaza-envoy:9443`. These examples do not prescribe one. Repeat the two requests against public DNS without `--connect-to`. Confirm authenticated access and anonymous denial on a restricted route.

## Backend diagnostics

Use [diagnostic commands](../../troubleshooting/diagnostic-commands/) to inspect internal Services and workloads. Do not expose database services, Keycloak management, or a delegated compute dashboard. Use approved credential access procedures; do not print credential Secrets in a diagnostic record.
