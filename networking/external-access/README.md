# Service access patterns

Reach platform Services for diagnosis without a public route. For user access,
publish the platform through a Gateway: see
[Gateway API external access](../gateway-api-external-access/).

**Tags:** #networking #port-forward #diagnostics

## Service map

The operator creates these Services in the platform namespace. All are
`ClusterIP`. The operator creates no `NodePort`, `LoadBalancer`, or `Ingress`.

| Service                    | Port    | Protocol | Purpose                                 |
| -------------------------- | ------- | -------- | --------------------------------------- |
| `frontend`                 | `3000`  | HTTP     | Web interface, in-cluster               |
| `frontend`                 | `3001`  | HTTPS    | Web interface, Gateway backend          |
| `core-api`                 | `7777`  | HTTP     | Application API, in-cluster             |
| `core-api-edge`            | `7779`  | HTTPS    | Application API, Gateway backend        |
| `keycloak`                 | `443`   | HTTPS    | Identity provider                       |
| `keycloak`                 | `9000`  | HTTPS    | Identity provider health and management |
| `core-raycluster-head-svc` | `8265`  | HTTP     | Ray dashboard                           |
| `seaweedfs`                | `8333`  | HTTP     | Object storage S3 API                   |
| `spicedb`                  | `50051` | gRPC     | Relationship store                      |
| `core-postgres`            | `5432`  | TLS      | Application database                    |
| `core-etcd`                | `2379`  | mTLS     | Coordination store                      |

Operator-owned NetworkPolicies admit only the platform namespace and the
manager namespace to these Services. `kubectl port-forward` connects inside
the Pod network namespace, so it works for an operator with `pods/portforward`
permission.

## Prerequisites

- A `Ready` platform. The commands use the quickstart namespace
  `kamiwaza-examples`.
- `kubectl` with `get` on Services and Pods, and `create` on
  `pods/portforward`, in that namespace.

## Port-forward

Run each command in its own terminal, or append `&` and stop the jobs later.

```bash
export NS=kamiwaza-examples

# Application API health: http://localhost:7777/healthz
kubectl -n "${NS}" port-forward svc/core-api 7777:7777

# Ray dashboard: http://localhost:8265
kubectl -n "${NS}" port-forward svc/core-raycluster-head-svc 8265:8265

# Identity provider: https://localhost:8443/realms/kamiwaza
kubectl -n "${NS}" port-forward svc/keycloak 8443:443

# Web interface: http://localhost:3000
kubectl -n "${NS}" port-forward svc/frontend 3000:3000
```

The web interface and the identity provider build redirects from
`KamiwazaPlatform.spec.domain`. A browser login through `localhost` therefore
leaves `localhost`. Use the Gateway route for interactive login.

## Verification

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:7777/healthz
curl -sk -o /dev/null -w '%{http_code}\n' \
  https://localhost:8443/realms/kamiwaza/.well-known/openid-configuration
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8265/
```

The first command prints `204`. Core `/healthz` answers with no content. The
other commands print `200`.

## Credentials

The operator generates these Secrets. Read a value only when you need it, and
do not paste it into a ticket or a log.

```bash
# Identity provider administrator, user name "admin"
kubectl -n "${NS}" get secret keycloak-admin -o jsonpath='{.data.password}' | base64 -d; echo

# Kamiwaza "admin" user
kubectl -n "${NS}" get secret kamiwaza-user-admin -o jsonpath='{.data.password}' | base64 -d; echo
```

## Not supported

- The operator does not create `NodePort` or `LoadBalancer` Services. Do not
  patch an operator-owned Service. The operator resets the change.
- The operator does not create `Ingress` objects or vendor route objects. Use
  Gateway API.

## Cleanup

Stop the port-forward processes:

```bash
pkill -f 'kubectl -n kamiwaza-examples port-forward' || true
```
