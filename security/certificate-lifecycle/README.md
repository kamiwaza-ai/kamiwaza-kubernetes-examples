# Certificate ownership and rotation

## Purpose

Validate the three transport authorities without moving ownership between them: platform-issued, external-controller-issued, and administrator-supplied. Exercise renewal and key replacement through annotation requests on the `KamiwazaPlatform`.

## Grounded design

External certificate controllers remain optional for the transport authority. One administrator policy selects one authority. Tenant intent cannot choose an issuer, subject, SAN, key algorithm, or Secret name.

Two policy blocks name certificates, and they are separate:

- `adminPolicy.trust` governs the component certificates: etcd, the Core client, and the session store. Every variant keeps the quickstart setting, cert-manager with the ClusterIssuer `example-ca`.
- `adminPolicy.transport.issuance` selects the transport authority. This scenario tests that block.

## Ownership matrix

| Mode                    | Request                            | Issue and renew              | Key storage                                     | Trust publication                | Delete                   |
| ----------------------- | ---------------------------------- | ---------------------------- | ----------------------------------------------- | -------------------------------- | ------------------------ |
| `PlatformIssued`        | operator                           | operator                     | operator namespace                              | operator                         | operator                 |
| `ControllerIssued`      | operator creates namespaced intent | approved external controller | controller-owned Secret                         | operator observes and publishes  | controller/issuer policy |
| `AdministratorSupplied` | administrator                      | administrator PKI            | administrator Secrets in the operator namespace | operator validates and publishes | administrator only       |

## Prerequisites

- A **dedicated test cluster** with the quickstart prerequisites: cert-manager, the ClusterIssuer `example-ca`, Gateway API, the StorageClass `example-rwo`, and the operator image digest. Each variant's `operator-values.yaml` replaces the operator values of the shared manager release and moves its watch scope. Do not run it against an installation other people use.
- An administrator-owned control that protects pod-to-pod traffic in the platform namespace, such as a service mesh. Each variant declares the Ray internal hop as `MeshDelegated` and `AdminAttested`; see [../migration/](../migration/#why-stage-1-is-more-than-one-field).
- A Gateway `kamiwaza-gateway` in the variant namespace with an `https` listener for the variant domain. Its listener certificate must chain to an authority in the published trust bundle, or the certificate check fails.
- `ControllerIssued` only: the ClusterIssuer that `transport.issuance.controllerIssued.issuerRef` names (`example-ca` here).
- `AdministratorSupplied` only: the Secrets `supplied-server-authority` and `supplied-client-authority` (key `ca.crt`) in the operator namespace, issued by your PKI.

Replace `example-rwo`, `example-ca`, and the `*.example.invalid` domains. Never commit private keys, certificate payloads, passwords, private endpoints, generated Secrets, or exported Kubernetes objects containing `data`.

## Apply and verify

Run one variant at a time. Follow the [quickstart](../../operator/quickstart/) for release 1 and for the pull and license Secrets, with the variant namespace in place of `kamiwaza-examples`.

```bash
export CHART_REPOSITORY=oci://registry.example.com/kamiwaza   # as in the quickstart
export MODE=platform-issued   # or external-controller, administrator-supplied
export NS=kw-cert-platform    # or kw-cert-controller, kw-cert-supplied
cd security/certificate-lifecycle

kubectl apply -f variants/${MODE}/namespace.yaml

# Release 2: the shared manager with this variant's policy.
helm upgrade --install kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  --namespace kamiwaza-examples-system \
  --values variants/${MODE}/operator-values.yaml \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]' \
  --rollback-on-failure --timeout=10m
kubectl -n kamiwaza-examples-system rollout status deployment/kamiwaza-platform-operator --timeout=5m

# Release 3: the platform.
helm upgrade --install kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  --namespace "${NS}" \
  --values variants/${MODE}/platform-values.yaml \
  --timeout=5m
kubectl -n "${NS}" wait --for=condition=Ready \
  kamiwazaplatforms.platform.kamiwaza.ai/kamiwaza --timeout=30m

# The handshake check.
kubectl apply -f variants/${MODE}/certificate-checks.yaml
kubectl -n "${NS}" wait --for=condition=complete job/certificate-check --timeout=5m
kubectl -n "${NS}" logs job/certificate-check
```

The check completes one TLS handshake to the platform domain with only the published `kamiwaza-trust-bundle`, and prints the bundle's SHA-256 digest.

Read the transport state:

```bash
kubectl -n "${NS}" get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{range .status.components[?(@.name=="trust")]}{.state}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'
kubectl -n "${NS}" get configmap kamiwaza-trust-bundle \
  -o jsonpath='{.metadata.labels.transport\.kamiwaza\.ai/bundle-digest}{"\t"}{.metadata.labels.transport\.kamiwaza\.ai/policy-revision}{"\n"}'
kubectl -n kamiwaza-examples-system get configmap \
  "kamiwaza-${NS}-kamiwaza-authority-generations" -o jsonpath='{.data}' | jq -r 'keys[]'
```

Expect the `trust` component `Ready` with reason `TransportReady`. Status, Events, logs, and metrics never show a certificate or key body.

Mode-specific outcomes:

- `PlatformIssued`: the transport authority needs no certificate controller. The component certificates still follow `adminPolicy.trust`.
- `ControllerIssued`: the operator creates only namespaced certificate intent. While the issuer does not fulfil it, the `trust` component reports `IssuerIntentUnfulfilled`.
- `AdministratorSupplied`: the operator creates no certificate intent and never changes the source Secrets. A missing or malformed authority reports `SuppliedMaterialInvalid` with the Secret namespace, name, and key in the message. Material inside `expiryWarningBefore` reports `SuppliedMaterialExpiring`.

## Manual rotation

Apply one request with a field manager that Helm does not use:

```bash
sed "s/namespace: kw-cert-platform/namespace: ${NS}/" rotation/renew-certificate.yaml |
  kubectl apply --server-side --field-manager=platform-operator-user -f -
kubectl -n "${NS}" get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{range .status.components[?(@.name=="trust")]}{.state}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'
```

While a rotation runs, the `trust` component reports `AuthorityRotationPhase`. While the retired anchor is held for consumers not yet on the new generation, it reports `AuthorityAnchorRetentionRequired` and names them. Outside `maintenanceWindows`, the request is deferred and reported as deferred.

Reapplying the unchanged request does not start another operation. To repeat a completed request, apply `rotation/clear-request.yaml` with the same field manager, then apply the request again.

For key replacement:

```bash
sed "s/namespace: kw-cert-platform/namespace: ${NS}/" rotation/replace-key.yaml |
  kubectl apply --server-side --field-manager=platform-operator-user -f -
kubectl -n "${NS}" get configmap kamiwaza-trust-bundle \
  -o jsonpath='{.metadata.labels.transport\.kamiwaza\.ai/bundle-digest}{"\n"}'
kubectl -n "${NS}" delete job certificate-check --ignore-not-found
kubectl apply -f variants/${MODE}/certificate-checks.yaml
kubectl -n "${NS}" wait --for=condition=complete job/certificate-check --timeout=5m
```

The phases are ordered: publish the replacement and retiring anchors, issue leaves under the replacement, prove every consumer generation, then retire the old anchor. Keep the handshake green throughout. Rotation does not revoke credentials already issued. Revoke through the issuing authority's incident procedure.

When another party holds the key (`ControllerIssued`, `AdministratorSupplied`), the same request reports that party's action. Replace the declared material or fulfil the certificate intent. The operator does not seize or synthesize the key.

## Restart, failure, and cleanup

Restart the manager once during replacement:

```bash
kubectl -n kamiwaza-examples-system rollout restart deployment/kamiwaza-platform-operator
```

Reconciliation resumes the observed phase from the ledger ConfigMap, without duplicate key generation or early anchor retirement. Malformed input, trust mismatch, and issuer timeout keep the last valid identity and report a cause-specific reason.

```bash
kubectl -n "${NS}" delete job certificate-check --ignore-not-found
helm uninstall kamiwaza --namespace "${NS}"
kubectl -n "${NS}" get pvc
```

`RetainData` keeps the platform PVCs. Administrator-supplied and controller-owned Secrets stay untouched. Delete the namespace only when the PVCs are no longer needed.

## Operator gaps in this release

- The operator computes the rotation projection (phase, consumer counts, blocking consumers) but does not publish it in `KamiwazaPlatform` status. Read the `trust` component reason and message, and the ledger ConfigMap.
- The operator builds the `AdministratorSupplied` Secret contract but does not publish it in status. The `trust` component message names a missing Secret.

## How this example was validated

| File                                 | Validated with                                                                                                                                                                                                                                              |
| ------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `variants/*/operator-values.yaml`    | `helm template` of the operator chart, which checks `values.schema.json`. The rendered policy loads through the operator's loader `adminpolicy.LoadPolicy` (Full rules), and the Core and data reconcilers' own checks on the loaded policy refuse nothing. |
| `variants/*/platform-values.yaml`    | `helm template` of the platform chart. The rendered `KamiwazaPlatform` passes `kubectl create --dry-run=server --validate=strict` against the served CRD, with the namespace substituted for one that exists.                                               |
| `variants/*/certificate-checks.yaml` | `kubectl create --dry-run=server --validate=strict`, with the namespace substituted.                                                                                                                                                                        |
| `variants/*/namespace.yaml`          | `kubectl create --dry-run=server --validate=strict`.                                                                                                                                                                                                        |
| `rotation/*.yaml`                    | `kubectl apply --server-side --field-manager=platform-operator-user --dry-run=server --validate=strict` against a live platform object — accepted.                                                                                                          |
