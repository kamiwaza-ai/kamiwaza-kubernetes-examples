# Production-secure platform

> [The example does not qualify production security.](../../VERIFICATION.md#production-secure)

Before using these manifests, [prepare release images](../../README.md#prepare-release-images) in a private copy. Stop if any image or allowed prefix still uses `registry.example.invalid/`.

## Purpose

Declare a production-shaped platform with immutable images, existing Secret references, fail-closed authentication, platform-issued workload identity, zone-aware placement, bounded disruption, and retained data.

## Grounded design

This security contract contains no credential or certificate value. The operator issues or references short-lived identities and never exposes key material.

Platform-issued workload identity is fail-closed. `operator-values.yaml` lists every internal hop with the exact SPIFFE identities that hop accepts, plus the key-value store client certificate. If you remove a hop or change the trust domain, the platform reports `HopUnprotected` on `durableData` and does not start the application. Use the trust domain of your `domain`, and keep the namespace and ServiceAccount segments as shown.

Administrator policy lives in `operator-values.yaml`. Platform intent lives in
`platform.yaml`. Use only the reviewed image pins for the selected build.
The sample development pins do not match the signed `1.3.0` image set.
Replacing a registry prefix is not enough. Regenerate the complete pin list
with the [reviewed inventory](../image-inventory/), including
`sessionStore/application` for the default bundled store. Match
`spec.version`, every role, repository and digest before creating resources.

This example keeps telemetry export off.

Use the installation commands only for fresh creation. For an existing platform skip installation, creation, the check Job and cleanup. Use only the read-only observations under Verification with the approved `EXPECTED_CONTEXT`. Never claim a fresh check result for that path.

## Prerequisites

- Use the Kubernetes version, certificates, and release inputs from the [quickstart](../../quickstart/platform/).
- For external access, an administrator-owned front door that passes TLS through to the owned Envoy edge on `kamiwaza-envoy:9443`.
- The Prometheus Operator CRDs, because `platform.yaml` requests `spec.observability.metricsDiscovery: Enabled` and `adminPolicy.observability.monitoring.allowed` is `true`.
- Nodes that carry the label `topology.kubernetes.io/zone`.
- A StorageClass. Replace `example-rwo` in both files.
- Access to provision every exact-name Secret in `platform.yaml` under `spec.secrets.existing`, plus `registry-pull`, `kamiwaza-registry-credentials` and a pull-only `model-registry-reader` Docker config. Trust the selected HTTPS registry through the approved CA bundle.
- The signed license file in Secret `kamiwaza-license`, key `license.lic`, when the application build enforces a license. Without it, Core stops at startup with `license_file_missing`. If the build does not enforce a license, remove `spec.licenseRef`.
- Do not supply the platform service client Secret. The `1.3.0` identity initializer writes it only under its generated name. The operator creates and scopes that Secret.
- For source charts, add all three matching `platformTransport` pins from the quickstart. Stop if one is missing, all zero, or not pullable.

Replace all `example.invalid` values. Keep administrator values in a separately protected source. Tenant users receive only namespaced custom-resource permissions.

## Install the operator

Set the reviewed quickstart chart inputs first. Keep the same shell. On a dedicated test cluster, create both fresh namespaces. If either exists, stop for review. Keep the partial receipt on failure.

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
secure_record=$(mktemp -d)
printf 'Creation receipts: %s\n' "$secure_record"
kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s create -f namespace.yaml -o jsonpath='{.metadata.uid}' >"$secure_record/namespace"
printf '%s\n' "$EXPECTED_CONTEXT" >"$secure_record/context"
kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s create namespace kamiwaza-examples-system \
  -o jsonpath='{.metadata.uid}' >"$secure_record/manager-namespace"
```

Pause here. Provision the tenant Secrets listed above in `kw-production-secure` and the manager's `kamiwaza-image-pull` Secret in `kamiwaza-examples-system`. Confirm their names and access with the secret administrator before proceeding. Verify the original namespace UIDs:

```bash
for pair in kw-production-secure:namespace kamiwaza-examples-system:manager-namespace; do
  uid=$(<"$secure_record/${pair#*:}")
  test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace "${pair%:*}" -o jsonpath='{.metadata.uid}')" = "${uid:?}"
done
manager_args=(kamiwaza-platform-operator "${CHART_REPOSITORY}/kamiwaza-platform-operator"
  "${chart_version_args[@]}" --namespace kamiwaza-examples-system --values operator-values.yaml
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST:?}" --set-json 'image.pullSecrets=["kamiwaza-image-pull"]')
helm --kube-context "$EXPECTED_CONTEXT" template "${manager_args[@]}" >"$secure_record/manager.yaml"
yq -o=json 'select(.kind=="Deployment" and .metadata.name=="kamiwaza-platform-operator")' "$secure_record/manager.yaml" |
  jq -se 'select(length==1) | .[0].spec.template.spec | select(any(.imagePullSecrets[]; .name=="kamiwaza-image-pull")) | {imagePullSecrets,images:[.containers[].image]}'
```

Inspect the rendered Pod spec against the approved manager digest and pull Secret. With the same immutable chart and values, install after approval:

```bash
helm --kube-context "$EXPECTED_CONTEXT" install "${manager_args[@]}" --wait --timeout=10m
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples-system rollout status deployment/kamiwaza-platform-operator --timeout=5m
```

The values set `rbac.transportManager.enabled: true`. The chart refuses `adminPolicy.transport` without it.

## Apply and observe

The policy Job has a 25-minute deadline. If the wait fails, inspect `job/$name`, its Pods and events against the saved Job UID `uid`. Let the 600-second TTL remove the finished Job, or delete it with the original UID precondition. Never remove another attempt by name.

```bash
secure_target() {
  test "$(<"${secure_record:?}/context")" = "${EXPECTED_CONTEXT:?}"
  ns_uid=$(<"$secure_record/namespace")
  test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace kw-production-secure -o jsonpath='{.metadata.uid}')" = "${ns_uid:?}"
}
secure_target
kubectl --context "$EXPECTED_CONTEXT" --request-timeout=30s create --dry-run=server -f platform.yaml -o name
```

Review the platform manifest. Stop on conflicts. After approval, apply it and wait for `Ready`. If the wait fails, read the conditions and component reasons before you continue. `HopUnprotected` means the hop list does not match the workload identities. Continue to the policy check only after the platform reports `Ready`.

```bash
secure_target
kubectl --context "$EXPECTED_CONTEXT" --request-timeout=30s create --field-manager=platform-operator-user \
  -f platform.yaml -o jsonpath='{.metadata.uid}' >"$secure_record/platform"
kubectl --context "${EXPECTED_CONTEXT:?}" -n kw-production-secure wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=45m
# Prepare only the reviewed namespaced check permissions on this dedicated installation.
checks=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s create --dry-run=client -f policy-check.yaml -o json |
  jq -s '[.[] | if .kind == "List" then .items[] else . end]')
for kind in ServiceAccount Role RoleBinding; do
  jq -e --arg kind "$kind" '.[] | select(.kind==$kind)' <<<"$checks" |
    kubectl --context "$EXPECTED_CONTEXT" --request-timeout=30s create --field-manager=policy-check-admin -f - \
      -o jsonpath='{.metadata.uid}' >"$secure_record/$kind"
  test -s "$secure_record/$kind"
done
platform_uid=$(<"$secure_record/platform")
job=$(jq --arg uid "${platform_uid:?}" '.[] | select(.kind == "Job") |
  .spec.template.spec.containers[0].env=[{name:"PLATFORM_UID",value:$uid}]' <<<"$checks" | kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s create -f - -o json)
name=$(jq -er .metadata.name <<<"$job")
uid=$(jq -er .metadata.uid <<<"$job")
printf '%s\t%s\n' "$name" "$uid" >"$secure_record/job"
kubectl --context "${EXPECTED_CONTEXT:?}" -n kw-production-secure wait --for=condition=complete "job/$name" --timeout=30m
result=$(timeout -k 5s 30s kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kw-production-secure logs "job/$name") || {
  echo "Incomplete policy log. Keep $secure_record/job" >&2; exit 1
}
test "$uid" = "$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kw-production-secure get job "$name" -o jsonpath='{.metadata.uid}')"
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kw-production-secure get kamiwazaplatform kamiwaza -o json |
  jq -e --argjson checked "$result" --arg uid "$platform_uid" '
    .metadata.uid==$uid and $checked.platformUID==$uid and .metadata.generation==$checked.observedGeneration and
    .spec.deletionPolicy=="RetainData"'
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kw-production-secure get kamiwazaplatform kamiwaza \
  -o jsonpath='{range .status.components[*]}{.name}{"\t"}{.state}{"\t"}{.reason}{"\n"}{end}'
```

## Verification

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kw-production-secure get kamiwazaplatform kamiwaza -o yaml
```

- `Ready=True` at the current generation. The check Job prints only the platform UID, condition reason and generation. It never reads Secrets.
- Every component reports `Ready` or `DisabledByPlan`. `metadataCatalog` and `observability` report `DisabledByPlan`.
- The transport signer runs in the operator namespace, and the trust bundle exists:

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples-system get deployment -l app.kubernetes.io/name=transport-signer
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kw-production-secure get configmap kamiwaza-trust-bundle --show-labels
```

## Failure behavior

Inspect the named dependency and its reason when a component waits or is
blocked. Do not patch status or remove finalizers to bypass the condition.

## Cleanup

```bash
# Withdraw these grants even after a partial installation. Keep application data.
set -euo pipefail
secure_target
check_client=(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kw-production-secure)
"${check_client[@]}" get jobs -o json |
  jq -e 'all(.items[]; .spec.template.spec.serviceAccountName!="platform-policy-check")'
"${check_client[@]}" get pods -o json |
  jq -e 'all(.items[]; .spec.serviceAccountName!="platform-policy-check")'
for kind in RoleBinding Role ServiceAccount; do
  case $kind in
    RoleBinding) base=apis/rbac.authorization.k8s.io/v1; resource=rolebindings ;;
    Role) base=apis/rbac.authorization.k8s.io/v1; resource=roles ;;
    ServiceAccount) base=api/v1; resource=serviceaccounts ;;
  esac
  live=$("${check_client[@]}" get "$resource" platform-policy-check --ignore-not-found -o json)
  if [[ -z $live ]]; then continue; fi
  uid=$(<"$secure_record/$kind")
  jq -e --arg uid "${uid:?}" '.metadata.uid==$uid' <<<"$live"
  jq -n --arg uid "$uid" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
    "${check_client[@]}" delete --raw "/$base/namespaces/kw-production-secure/$resource/platform-policy-check" -f - >/dev/null
done
```

Wait for the Job TTL and Pod removal before this withdrawal. On an uncertain create, missing receipt for a live grant or identity conflict, stop for administrator reconciliation. After withdrawing access, remove the recorded platform only if this run created it:

```bash
set -euo pipefail
secure_target
platform_uid=$(<"$secure_record/platform")
version=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kw-production-secure get kamiwazaplatform kamiwaza -o json |
  jq -er --arg uid "${platform_uid:?}" 'select(.metadata.uid==$uid and .metadata.deletionTimestamp==null and .spec.deletionPolicy=="RetainData") | .metadata.resourceVersion')
jq -n --arg uid "$platform_uid" --arg rv "${version:?}" \
  '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid,resourceVersion:$rv}}' |
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=30s delete --raw \
    /apis/platform.kamiwaza.ai/v1alpha1/namespaces/kw-production-secure/kamiwazaplatforms/kamiwaza -f - >/dev/null
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kw-production-secure get pvc,secret
```

`RetainData` preserves data and identity material. External Gateway, certificate, registry, and secret-management systems stay untouched.
