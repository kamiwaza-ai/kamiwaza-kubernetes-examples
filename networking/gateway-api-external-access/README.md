# Gateway API external access

Publish the platform through one administrator-owned Gateway. The operator
creates only standard Gateway API `HTTPRoute` and `BackendTLSPolicy` objects.

**Tags:** #networking #gateway-api #tls #routing

## How it works

The administrator owns the `Gateway`, its listener certificate, DNS, and the
Gateway API implementation. The admin policy names the Gateway and its
listener in `adminPolicy.routing.gateway`. The operator attaches these routes
to that listener, on the host in `KamiwazaPlatform.spec.domain`:

| HTTPRoute         | Paths                                                        | Backend              |
| ----------------- | ------------------------------------------------------------ | -------------------- |
| `frontend`        | `/`                                                          | `frontend:3001`      |
| `core`            | `/api`                                                       | `core-api-edge:7779` |
| `keycloak`        | `/.well-known/openid-configuration`, `/realms`, `/resources` | `keycloak:443`       |
| `object-download` | `/kamiwaza-workrooms`                                        | `seaweedfs:8334`     |

Every backend serves TLS. The operator publishes one `BackendTLSPolicy` for
each backend, so the Gateway verifies the backend certificate. The Gateway API
implementation must serve `BackendTLSPolicy`. The administrator states this in
`adminPolicy.dependencies.gatewayAPI.attestedFeatures`.

No `Ingress`, vendor CRD, vendor annotation, or controller installation
appears here.

## Prerequisites

- The [fresh platform quickstart](../../operator/quickstart/) inputs. This
  scenario adds one overlay to release 2.
- A conformant Gateway API implementation and its `GatewayClass`. The
  implementation must serve `BackendTLSPolicy` (Gateway API `v1.4` or later).
- A DNS record for `kamiwaza-examples.example.com` that points to the address
  the Gateway publishes.
- A TLS Secret `kamiwaza-gateway-tls` in `kamiwaza-examples`, with `tls.crt`,
  `tls.key`, and the issuing CA in `ca.crt`. The access check reads `ca.crt`.

## Files

| File                                         | Owner         | Purpose                                              |
| -------------------------------------------- | ------------- | ---------------------------------------------------- |
| [operator-values.yaml](operator-values.yaml) | Administrator | Release 2 overlay: attest `BackendTLSPolicy`         |
| [gateway.yaml](gateway.yaml)                 | Administrator | The Gateway with one HTTPS listener named `https`    |
| [access-checks.yaml](access-checks.yaml)     | Tester        | Job that requests the public paths with verified TLS |

## 1. Install the operator with the attestation

Install release 2 as the quickstart shows, with this overlay after the
quickstart values:

```bash
helm upgrade --install kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  --version "${CHART_VERSION}" \
  --namespace kamiwaza-examples-system \
  --values ../../operator/quickstart/operator-values.local.yaml \
  --values operator-values.yaml \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]' \
  --rollback-on-failure \
  --timeout=10m
```

## 2. Create the Gateway

Replace `replace-with-conformant-class` with your `GatewayClass`. Then apply:

```bash
kubectl get gatewayclass
kubectl -n kamiwaza-examples get secret kamiwaza-gateway-tls
kubectl apply --server-side --field-manager=platform-administrator -f gateway.yaml
kubectl -n kamiwaza-examples wait --for=condition=Programmed \
  gateway/kamiwaza-gateway --timeout=10m
```

The Gateway must report `Accepted=True` and `Programmed=True` at its current
generation.

## 3. Install the platform

Install release 3 as the quickstart shows. Then check the routes:

```bash
kubectl -n kamiwaza-examples wait --for=condition=Ready \
  kamiwazaplatform/kamiwaza --timeout=30m
kubectl -n kamiwaza-examples get httproute,backendtlspolicy
kubectl -n kamiwaza-examples get httproute -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{range .status.parents[*].conditions[*]}{.type}={.status} {end}{"\n"}{end}'
```

Each `HTTPRoute` must report `Accepted=True` and `ResolvedRefs=True`.

## 4. Check access

```bash
kubectl -n kamiwaza-examples delete job/gateway-access-checks --ignore-not-found
kubectl apply --server-side --field-manager=platform-operator-user -f access-checks.yaml
kubectl -n kamiwaza-examples wait --for=condition=complete \
  job/gateway-access-checks --timeout=10m
kubectl -n kamiwaza-examples logs job/gateway-access-checks
```

From a workstation that resolves the domain:

```bash
curl --cacert ca.crt -s -o /dev/null -w '%{http_code}\n' \
  https://kamiwaza-examples.example.com/.well-known/openid-configuration
```

## Verification

- `/` and `/.well-known/openid-configuration` return `200`.
- `/api/` returns an application status, not `502` or `503`. A `502` means
  the Gateway cannot complete the backend TLS handshake. Check the
  `BackendTLSPolicy` status and the attestation.
- The Gateway serves the certificate from `kamiwaza-gateway-tls`.

## Failure

If the Gateway or its listener does not exist, the routes do not report
`Accepted=True`, and the platform does not report `Ready=True`. The operator
never creates or adopts the Gateway. Repair the Gateway, then wait for the next
reconcile.

## Cleanup

```bash
kubectl -n kamiwaza-examples delete job/gateway-access-checks --ignore-not-found
```

Delete the Gateway and its Secret only through the administrator workflow that
created them. The platform routes then stop serving.

## Known operator gaps

- The admin policy accepts `transport.edge.httpsRedirect` and the
  `HTTPRouteSchemeRedirect` attestation, but no route renders an
  HTTP-to-HTTPS redirect. This scenario therefore declares no HTTP listener.
