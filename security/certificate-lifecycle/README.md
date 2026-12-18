# Certificate ownership and rotation

> [Platform-issued Server renewal passed. Key replacement required a manager correction.](../../VERIFICATION.md#certificate-lifecycle)

Before using these manifests, [prepare release images](../../README.md#prepare-release-images) in a private copy. Stop if any image or allowed prefix still uses `registry.example.invalid/`.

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

Run one variant at a time. Reuse the quickstart chart inputs, pull and license Secrets, and matching transport pins for a source chart. Use a fresh dedicated installation and the variant namespace in place of `kamiwaza-examples`. Start without either release. Prepare credentials in the new namespace before installing. Set `EXPECTED_CONTEXT` from the approved installation plan.

```bash
set -euo pipefail
umask 077
test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
case "${CHART_REPOSITORY:?Set the reviewed quickstart chart source}" in
  oci://*) chart_version_args=(--version "${CHART_VERSION:?Set the exact reviewed chart version}") ;;
  /*) chart_version_args=() ;;
  *) echo 'Use the approved OCI source or absolute pinned chart directory.' >&2; exit 1 ;;
esac
: "${OPERATOR_IMAGE_DIGEST:?Set the approved operator image digest}"
helm show chart "${CHART_REPOSITORY}/kamiwaza-platform-operator" "${chart_version_args[@]}" >/dev/null
helm show chart "${CHART_REPOSITORY}/kamiwaza-platform" "${chart_version_args[@]}" >/dev/null
cert_record=$(mktemp -d)
printf 'Private exercise record: %s\n' "$cert_record"
export MODE=platform-issued   # or external-controller, administrator-supplied
export NS=kw-cert-platform    # or kw-cert-controller, kw-cert-supplied
cd security/certificate-lifecycle

declared=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s create --dry-run=client -f "variants/$MODE/namespace.yaml" -o jsonpath='{.metadata.name}')
test "$declared" = "$NS"
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s create -f "variants/$MODE/namespace.yaml" -o jsonpath='{.metadata.uid}' >"$cert_record/tenant"
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s create namespace kamiwaza-examples-system -o jsonpath='{.metadata.uid}' >"$cert_record/manager"
```

In the new tenant, provision the required pull and license Secrets. Provision `kamiwaza-image-pull` separately in the new manager namespace through the approved private procedure. Keep the same shell. Stop if a release already exists.

```bash

for pair in "$NS:tenant" kamiwaza-examples-system:manager; do
  uid=$(<"$cert_record/${pair#*:}")
  test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace "${pair%:*}" -o jsonpath='{.metadata.uid}')" = "${uid:?}"
done
# Operator release: the manager and the variant policy.
helm --kube-context "${EXPECTED_CONTEXT:?}" install kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples-system \
  --values variants/${MODE}/operator-values.yaml \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]' \
  --timeout=10m
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples-system rollout status deployment/kamiwaza-platform-operator --timeout=5m

# Platform release: the KamiwazaPlatform.
helm --kube-context "${EXPECTED_CONTEXT:?}" install kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" \
  --namespace "${NS}" \
  --values variants/${MODE}/platform-values.yaml \
  --timeout=5m -o json | jq -er '.version' >"$cert_record/revision"
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" wait --for=condition=Ready \
  kamiwazaplatforms.platform.kamiwaza.ai/kamiwaza --timeout=30m

kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$NS" get kamiwazaplatform kamiwaza -o json |
  jq -e --arg context "$EXPECTED_CONTEXT" --arg revision "$(<"$cert_record/revision")" '
    select(.spec.deletionPolicy=="RetainData" and (.spec.clusterID|length)>0 and (.metadata.uid|length)>0) |
    {context:$context, namespace:.metadata.namespace, uid:.metadata.uid, cluster:.spec.clusterID, revision:$revision}' >"$cert_record/install.json"
certificate_inventory() {
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$NS" get pvc,secret -l "platform.kamiwaza.ai/uid=$1" -o json |
    jq -eS '[.items[] | select(.metadata.deletionTimestamp==null) | [.kind,.metadata.name,.metadata.uid]] |
      select(any(.[]; .[0]=="PersistentVolumeClaim") and any(.[]; .[0]=="Secret")) | sort'
}
certificate_inventory "$(jq -er .uid "$cert_record/install.json")" >"$cert_record/expected.json"
```

Review and protect both receipts against the expected claims and generated Secrets. Stop on omissions. Keep the functions in this shell. Do not recreate a lost receipt from current state.

```bash
# The handshake check.
set -euo pipefail
handshake() {
  local job name uid result
  job=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n "$NS" create -f "variants/$MODE/certificate-checks.yaml" -o json) || return 1
  name=$(jq -er .metadata.name <<<"$job") || return 1
  uid=$(jq -er .metadata.uid <<<"$job") || return 1
  printf '%s\n' "$uid" >"$cert_record/$name.uid" || return 1
  printf 'Check Job: %s UID %s\n' "$name" "$uid" >&2
  kubectl --context "${EXPECTED_CONTEXT:?}" -n "$NS" wait --for=condition=complete "job/$name" --timeout=5m >&2 || return 1
  result=$(timeout -k 5s 30s kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$NS" logs "job/$name") || {
    echo "Handshake log incomplete. Keep $cert_record/$name.uid" >&2; return 1
  }
  test "$uid" = "$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$NS" get job "$name" -o jsonpath='{.metadata.uid}')" || return 1
  printf '%s\n' "$result"
}
handshake
```

The check completes one TLS handshake to the platform domain with only the published `kamiwaza-trust-bundle`, and prints the SHA-256 digests of the served leaf and trust bundle.

Read the transport state:

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "${NS}" get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{range .status.components[?(@.name=="trust")]}{.state}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "${NS}" get configmap kamiwaza-trust-bundle \
  -o jsonpath='{.metadata.labels.transport\.kamiwaza\.ai/bundle-digest}{"\t"}{.metadata.annotations.transport\.kamiwaza\.ai/policy-revision}{"\n"}'
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples-system get configmap \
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
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s apply --server-side --field-manager=platform-operator-user -f -
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "${NS}" get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{range .status.components[?(@.name=="trust")]}{.state}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'
```

While a rotation runs, the `trust` component reports `AuthorityRotationPhase`. While the retired anchor is held for consumers not yet on the new generation, it reports `AuthorityAnchorRetentionRequired` and names them. Outside the platform's `spec.certificates.maintenanceWindows`, the request is deferred and reported as deferred. The PlatformIssued variant declares one window, Saturday 02:00 UTC, in its platform values.

Reapplying an unchanged request does not start another operation. Before repeating a completed request, clear it on the same platform with the same field manager:

```bash
sed "s/namespace: kw-cert-platform/namespace: ${NS:?select the same namespace}/" rotation/clear-request.yaml |
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s apply --server-side --field-manager=platform-operator-user -f -
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "${NS}" get kamiwazaplatform kamiwaza -o json |
  jq -e '(.metadata.annotations // {}) | has("transport.kamiwaza.ai/rotate-authority") or has("transport.kamiwaza.ai/rotate-operation") | not'
```

Stop if either annotation remains. Otherwise submit the new request.

For key replacement, select a listener whose leaf is issued by the **Server** authority being replaced. An independent front-door certificate cannot prove that rotation. Clear any previous completed request first. Record the active Server generation and issuer fingerprint from the administrator’s authority record. Record the baseline listener and bundle before requesting replacement:

```bash
before=$(handshake)
printf '%s\n' "$before"
sed "s/namespace: kw-cert-platform/namespace: ${NS}/" rotation/replace-key.yaml |
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s apply --server-side --field-manager=platform-operator-user -f -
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
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n kamiwaza-examples-system rollout restart deployment/kamiwaza-platform-operator
```

Reconciliation resumes the observed phase from the ledger ConfigMap, without duplicate key generation or early anchor retirement. Malformed input, trust mismatch, and issuer timeout keep the last valid identity and report a cause-specific reason.

```bash
# Handshake Jobs have a four-minute active deadline, then a ten-minute TTL.
# On timeout inspect only the Job matching the private name.uid receipt.
# Confirm the original dedicated release and retention policy.
set -euo pipefail
test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
original=$(<"${cert_record:?}/install.json")
jq -e --arg context "$EXPECTED_CONTEXT" --arg ns "$NS" '.context==$context and .namespace==$ns' <<<"$original"
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$NS" get kamiwazaplatform kamiwaza -o json |
  jq -e --argjson original "$original" '.metadata.uid==$original.uid and .spec.clusterID==$original.cluster and .spec.deletionPolicy=="RetainData"'
certificate_inventory "$(jq -er .uid <<<"$original")" | cmp "$cert_record/expected.json" -
helm --kube-context "${EXPECTED_CONTEXT:?}" -n "$NS" status kamiwaza -o json |
  jq -e --argjson original "$original" '.info.status=="deployed" and .name=="kamiwaza" and .namespace==$original.namespace and (.version|tostring)==$original.revision'
helm --kube-context "${EXPECTED_CONTEXT:?}" uninstall kamiwaza --namespace "$NS"
remaining=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NS" get kamiwazaplatform kamiwaza --ignore-not-found -o jsonpath='{.metadata.uid}')
if [[ -n $remaining ]]; then
  test "$remaining" = "$(jq -er .uid <<<"$original")"
  kubectl --context "$EXPECTED_CONTEXT" -n "$NS" wait --for=delete kamiwazaplatform/kamiwaza --timeout=15m
fi
absent=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NS" get kamiwazaplatform kamiwaza --ignore-not-found -o name)
test -z "$absent"
certificate_inventory "$(jq -er .uid <<<"$original")" | cmp "$cert_record/expected.json" -
```

`RetainData` keeps the platform PVCs. Administrator-supplied and controller-owned Secrets stay untouched. Delete the namespace only when the PVCs are no longer needed.

## Operator gaps in this release

- The operator computes the rotation projection (phase, consumer counts, blocking consumers) but does not publish it in `KamiwazaPlatform` status. Read the `trust` component reason and message, and the ledger ConfigMap.
- The operator builds the `AdministratorSupplied` Secret contract but does not publish it in status. The `trust` component message names a missing Secret.
