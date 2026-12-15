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

- A dedicated cluster that meets the [quickstart prerequisites](../../operator/quickstart/). Each variant sets its own watch scope. Do not replace the policy on a shared installation.
- An administrator-owned control that protects pod-to-pod traffic in the platform namespace, such as a service mesh. Each variant declares the Ray internal hop as `MeshDelegated` and `AdminAttested`; see [../migration/](../migration/#why-stage-1-is-more-than-one-field).
- A TLS path to the Envoy edge for the variant's domain. Use an administrator-owned front door if needed. Its client connection must verify with the published bundle.
- `ControllerIssued` only: the ClusterIssuer that `transport.issuance.controllerIssued.issuerRef` names (`example-ca` here).
- `AdministratorSupplied` only: the Secrets `supplied-server-authority` and `supplied-client-authority` (key `ca.crt`) in the operator namespace, issued by your PKI.

Replace `example-rwo`, `example-ca`, and the `*.example.invalid` domains. Never commit private keys, certificate payloads, passwords, private endpoints, generated Secrets, or exported Kubernetes objects containing `data`.

## Apply and verify

Run one variant at a time. Reuse the quickstart chart inputs, pull and license Secrets, and matching transport pins for a source chart. Use the variant namespace in place of `kamiwaza-examples`.

```bash
export MODE=platform-issued   # or external-controller, administrator-supplied
export NS=kw-cert-platform    # or kw-cert-controller, kw-cert-supplied
cd security/certificate-lifecycle

kubectl apply -f variants/${MODE}/namespace.yaml

# Operator release: the manager and the variant policy.
helm upgrade --install kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples-system \
  --values variants/${MODE}/operator-values.yaml \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]' \
  --rollback-on-failure --timeout=10m
kubectl -n kamiwaza-examples-system rollout status deployment/kamiwaza-platform-operator --timeout=5m

# Platform release: the KamiwazaPlatform.
helm upgrade --install kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" \
  --namespace "${NS}" \
  --values variants/${MODE}/platform-values.yaml \
  --timeout=5m
kubectl -n "${NS}" wait --for=condition=Ready \
  kamiwazaplatforms.platform.kamiwaza.ai/kamiwaza --timeout=30m

# The handshake check.
set -euo pipefail
handshake() {
  local job name uid
  job=$(kubectl -n "$NS" create -f "variants/$MODE/certificate-checks.yaml" -o json) || return 1
  name=$(jq -er .metadata.name <<<"$job") || return 1
  uid=$(jq -er .metadata.uid <<<"$job") || return 1
  kubectl -n "$NS" wait --for=condition=complete "job/$name" --timeout=5m >&2 || return 1
  kubectl -n "$NS" logs "job/$name" || return 1
  test "$uid" = "$(kubectl -n "$NS" get job "$name" -o jsonpath='{.metadata.uid}')"
}
handshake
```

The check completes one TLS handshake to the platform domain with only the published `kamiwaza-trust-bundle`, and prints the SHA-256 digests of the served leaf and trust bundle.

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

Reapplying an unchanged request does not start another operation. Before repeating a completed request, clear it on the same platform with the same field manager:

```bash
sed "s/namespace: kw-cert-platform/namespace: ${NS:?select the same namespace}/" rotation/clear-request.yaml |
  kubectl apply --server-side --field-manager=platform-operator-user -f -
kubectl -n "${NS}" get kamiwazaplatform kamiwaza -o json |
  jq -e '(.metadata.annotations // {}) | has("transport.kamiwaza.ai/rotate-authority") or has("transport.kamiwaza.ai/rotate-operation") | not'
```

Stop if either annotation remains. Otherwise submit the new request.

For key replacement, select a listener whose leaf is issued by the **Server** authority being replaced. An independent front-door certificate cannot prove that rotation. Clear any previous completed request first. Record the active Server generation and issuer fingerprint from the administrator’s authority record. Record the baseline listener and bundle before requesting replacement:

```bash
before=$(handshake)
printf '%s\n' "$before"
sed "s/namespace: kw-cert-platform/namespace: ${NS}/" rotation/replace-key.yaml |
  kubectl apply --server-side --field-manager=platform-operator-user -f -
```

Wait for the approved window. Watch the authority ledger and trust component, not just platform Ready. Stop at the approved window's deadline and report incomplete if deferred or if evidence is missing. Record the replacement Server generation, the overlap with the retiring anchor, consumer adoption and final retirement. Require a different generation for this request, a new issuer fingerprint and `TransportReady` after retirement. Compare each with the issuer's records. Do not count an unrelated ledger update.

Run `handshake` during overlap and after each observed phase. Record timestamps and failures. These are discrete samples. Only a separate continuous traffic record can support an uninterrupted-service claim. After retirement, set `EXPECTED_LEAF_SHA256` to the lowercase DER digest from the new generation’s issuance record, not from the observed connection:

```bash
after=$(handshake)
printf '%s\n' "$after"
[[ ${EXPECTED_LEAF_SHA256:?} =~ ^[0-9a-f]{64}$ ]]
[[ $before != *" leaf_sha256=$EXPECTED_LEAF_SHA256 "* ]]
[[ $after == *" leaf_sha256=$EXPECTED_LEAF_SHA256 "* ]]
```

Rotation does not revoke issued credentials. Use the issuing authority's incident procedure for revocation.

When another party holds the key (`ControllerIssued`, `AdministratorSupplied`), the same request reports that party's action. Replace the declared material or fulfil the certificate intent. The operator does not seize or synthesize the key.

## Restart, failure, and cleanup

Restart the manager once during replacement:

```bash
kubectl -n kamiwaza-examples-system rollout restart deployment/kamiwaza-platform-operator
```

Reconciliation resumes the observed phase from the ledger ConfigMap, without duplicate key generation or early anchor retirement. Malformed input, trust mismatch, and issuer timeout keep the last valid identity and report a cause-specific reason.

```bash
# Handshake Jobs expire automatically. Confirm the original dedicated release and retention policy.
kubectl -n "$NS" get kamiwazaplatform kamiwaza -o json | jq -e '.spec.deletionPolicy == "RetainData"'
helm uninstall kamiwaza --namespace "${NS}"
kubectl -n "${NS}" get pvc
```

`RetainData` keeps the platform PVCs. Administrator-supplied and controller-owned Secrets stay untouched. Delete the namespace only when the PVCs are no longer needed.

## Operator gaps in this release

- The operator computes the rotation projection (phase, consumer counts, blocking consumers) but does not publish it in `KamiwazaPlatform` status. Read the `trust` component reason and message, and the ledger ConfigMap.
- The operator builds the `AdministratorSupplied` Secret contract but does not publish it in status. The `trust` component message names a missing Secret.

## Verification boundary

Offline tests and a prior cert-manager lab do not prove every issuance mode.
See [scenario status](../../VERIFICATION.md#certificate-lifecycle). Qualify the handshake, renewal,
and consumer transition separately for each mode.
