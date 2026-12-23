# Administrator-owned development registry

> [HTTPS push, pull and certificate replacement passed on loopback. Kubernetes staging remains unverified.](../../VERIFICATION.md#registry)

Before using these manifests, [prepare release images](../../README.md#prepare-release-images) in a private copy. Stop if any image or allowed prefix still uses `registry.example.invalid/`.

Deploy a small authenticated HTTPS OCI registry for isolated development clusters.

**Tags:** #operator #registry #development #storage

This registry is external substrate. It has no `KamiwazaPlatform` owner reference, is not installed by the operator chart, and is not a production default. The cluster administrator owns its credentials, PVC, upgrades, backup, and deletion. The scenario uses the dedicated `kamiwaza-examples` namespace.

## Prerequisites

- The [quickstart](../../quickstart/platform/) installation, with its namespace and the
  `kamiwaza-image-pull` Secret.
- A dynamic RWO StorageClass and at least `100Gi` of capacity.
- Access to the approved registry image. In `v1.3.0` its reference is in
  `dist/examples/registry.yaml` in the signed operator archive, not in
  `compatibility.json` under `reviewedImages`. Verify the archive, image
  digest and registry trust policy separately.
- A namespace-local TLS Secret named `registry-tls` with keys `tls.crt` and `tls.key`. The server chain must cover `registry.kamiwaza-examples.svc.cluster.local`. Provide the issuing CA through the approved platform trust bundle. Set `REGISTRY_CA` to the local CA file. Do not use a signing key as the server key.
- `htpasswd` for the lab credential procedure below.

This path creates a new registry only. For any existing resource, stop before creating credentials. Use a separately approved integration with the existing registry instead. Set `REGISTRY_NS_UID` from the approved installation record. Set `REGISTRY_IMAGE` to the independently approved full reference at the mirror. In the private copy, confirm the image substitution and replace `example-rwo` with the approved StorageClass:

```bash
set -euo pipefail
umask 077
test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
registry_target() {
  test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace kamiwaza-examples -o jsonpath='{.metadata.uid}')" = "${REGISTRY_NS_UID:?}"
}
registry_target
[[ ${REGISTRY_IMAGE:?Set the complete verified registry image reference} =~ ^[^@[:space:]]+@sha256:[a-f0-9]{64}$ ]]
[[ $REGISTRY_IMAGE != registry.example.invalid/* ]]
test "$(awk '$1=="image:" {print $2}' registry.yaml)" = "$REGISTRY_IMAGE"
cp registry.yaml registry.local.yaml
sed -i "s/example-rwo/${KAMIWAZA_STORAGE_CLASS:?Set KAMIWAZA_STORAGE_CLASS}/g" \
  registry.local.yaml
```

## Create credentials without committing them

For production, project credentials from the approved secret authority. For an isolated lab, create temporary mode-`0600` files and let `kubectl` encode them:

```bash
set -euo pipefail
umask 077
registry_target
existing=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kamiwaza-examples get -f registry.local.yaml --ignore-not-found -o name)
test -z "$existing"
for secret in registry-htpasswd kamiwaza-registry-credentials; do
  existing=$(kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get secret "$secret" --ignore-not-found -o name)
  if [[ -n $existing ]]; then echo 'Existing registry credentials: stop for review' >&2; exit 1; fi
done
secret_receipts=$(mktemp)
printf 'Secret creation receipts: %s\n' "$secret_receipts"
export REGISTRY_USERNAME=kamiwaza
CREDENTIAL_DIR="$(mktemp -d)"
chmod 0700 "${CREDENTIAL_DIR}"
trap 'rm -rf "${CREDENTIAL_DIR}"; unset REGISTRY_PASSWORD' EXIT

read -rsp 'Registry password: ' REGISTRY_PASSWORD
echo
printf '%s' "${REGISTRY_USERNAME}" >"${CREDENTIAL_DIR}/username"
printf '%s' "${REGISTRY_PASSWORD}" >"${CREDENTIAL_DIR}/password"
printf '%s\n' "${REGISTRY_PASSWORD}" | \
  htpasswd -cBi "${CREDENTIAL_DIR}/htpasswd" "${REGISTRY_USERNAME}"

kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples create secret generic registry-htpasswd \
  --from-file=htpasswd="${CREDENTIAL_DIR}/htpasswd" \
  -o jsonpath='{.metadata.name}{" "}{.metadata.uid}{"\n"}' >>"$secret_receipts"

kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples create secret generic kamiwaza-registry-credentials \
  --from-file=username="${CREDENTIAL_DIR}/username" \
  --from-file=password="${CREDENTIAL_DIR}/password" \
  -o jsonpath='{.metadata.name}{" "}{.metadata.uid}{"\n"}' >>"$secret_receipts"

rm -rf "${CREDENTIAL_DIR}"
unset REGISTRY_PASSWORD
trap - EXIT
```

On any failure stop. Preserve successful receipts. Review only the recorded UIDs with the administrator before retrying. Do not rotate or replace existing credentials.

The first Secret configures the registry. The second is the local publisher credential named in platform YAML. The operator references it but never owns or mutates its data.

## Preview and create

```bash
registry_target
registry_receipts=$(mktemp -d)
printf 'Registry receipts: %s\n' "$registry_receipts"
cp registry.local.yaml "$registry_receipts/approved.yaml"
kubectl --context "$EXPECTED_CONTEXT" --request-timeout=30s -n kamiwaza-examples create --dry-run=server -f "$registry_receipts/approved.yaml" -o name
sha256sum "$registry_receipts/approved.yaml"
```

Review the complete file and record its SHA-256 separately. Require exactly the five expected resources, approved image and StorageClass. On any conflict or unknown result, stop and reconcile the recorded creations. Do not rerun creation against existing resources.

```bash
registry_target
test "$(sha256sum "$registry_receipts/approved.yaml" | cut -d' ' -f1)" = "${APPROVED_REGISTRY_SHA:?}"
kubectl --context "$EXPECTED_CONTEXT" --request-timeout=30s -n kamiwaza-examples create \
  --field-manager=kamiwaza-registry-admin -f "$registry_receipts/approved.yaml" \
  -o jsonpath='{.kind}{" "}{.metadata.name}{" "}{.metadata.uid}{"\n"}' >"$registry_receipts/created"
test "$(wc -l <"$registry_receipts/created")" = 5
```

## Verify

In the original Bash shell on a trusted workstation, bind a fresh loopback port directly to the verified Pod. Do not use an existing proxy, forward or client session. Compare the Service and bound claim with the original receipt. The same checks apply after replacement.

```bash
set -euo pipefail
shopt -s inherit_errexit
registry_uid() {
  awk -v k="$1" -v name="$2" '$1==k && $2==name && NF==3 {print $3;n++} END {exit n!=1}' "${registry_receipts:?}/created"
}
registry_pod() {
  local rs pod deployment service claim
  registry_target
  deployment=$(registry_uid Deployment registry)
  service=$(registry_uid Service registry)
  claim=$(registry_uid PersistentVolumeClaim registry-data)
  local k=(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kamiwaza-examples)
  test "$("${k[@]}" get deployment registry -o jsonpath='{.metadata.uid}')" = "$deployment"
  "${k[@]}" get service registry -o json | jq -e --arg uid "$service" '
    .metadata.uid==$uid and .spec.selector["app.kubernetes.io/name"]=="registry" and
    any(.spec.ports[]; .port==5000 and .targetPort=="registry")' >/dev/null
  "${k[@]}" get pvc registry-data -o json | jq -e --arg uid "$claim" '
    .metadata.uid==$uid and .status.phase=="Bound"' >/dev/null
  pod=$("${k[@]}" get pods -l app.kubernetes.io/name=registry -o json | jq -ec '
    select(.items|length==1) | .items[0] | select(.metadata.deletionTimestamp==null and
    any(.status.conditions[]; .type=="Ready" and .status=="True") and
    any(.spec.volumes[]; .persistentVolumeClaim.claimName=="registry-data") and
    any(.spec.containers[]; .name=="registry" and any(.ports[]; .name=="registry" and .containerPort==5000)))')
  rs=$(jq -ec '.metadata.ownerReferences[] | select(.controller and .kind=="ReplicaSet")' <<<"$pod")
  "${k[@]}" get replicaset "$(jq -er .name <<<"$rs")" -o json |
    jq -e --argjson rs "$rs" --arg uid "$deployment" '
      .metadata.uid==$rs.uid and any(.metadata.ownerReferences[]; .controller and .kind=="Deployment" and .uid==$uid)' >/dev/null
  jq -er '[.metadata.name,.metadata.uid]|@tsv' <<<"$pod"
}
stop_registry() {
  kill "$forward" 2>/dev/null || :
  wait "$forward" || :
  trap - EXIT
  unset REGISTRY_ADDRESS
}
verify_forward() {
  local current code
  current=$(registry_pod)
  test "$current" = "$backend"
  kill -0 "$forward"
  code=$(curl -q --noproxy '*' --connect-timeout 5 --max-time 15 -sS -o /dev/null -w '%{http_code}' --cacert "${REGISTRY_CA:?}" --tlsv1.3 --connect-to "$REGISTRY_ADDRESS:127.0.0.1:$port" "https://$REGISTRY_ADDRESS/v2/")
  test "$code" = 401
  kill -0 "$forward"
}
start_registry() {
  backend=$(registry_pod)
  read -r REGISTRY_POD REGISTRY_POD_UID <<<"$backend"
  log=$(mktemp "$registry_receipts/forward.XXXXXXXX")
  kubectl --context "$EXPECTED_CONTEXT" -n kamiwaza-examples port-forward --address 127.0.0.1 "pod/$REGISTRY_POD" :5000 >"$log" 2>&1 &
  forward=$!
  trap stop_registry EXIT
  for n in {1..50}; do
    kill -0 "$forward"
    port=$(sed -nE 's/^Forwarding from 127\.0\.0\.1:([0-9]+) -> 5000$/\1/p' "$log")
    if [[ $port =~ ^[0-9]+$ ]]; then break; fi
    sleep 0.2
  done
  [[ $port =~ ^[0-9]+$ ]]
  REGISTRY_ADDRESS=registry.kamiwaza-examples.svc.cluster.local:5000
  verify_forward
}
start_registry
```

Run `verify_forward` immediately before each operation in this shell. Use the exact `"$REGISTRY_ADDRESS"` with an approved OCI client, a dedicated credential store and a password prompt. For ORAS, use `--resolve "$REGISTRY_ADDRESS:127.0.0.1:$port" --ca-file "$REGISTRY_CA"` for login and every transfer. Do not substitute the loopback IP for the certificate name or disable verification. Never pass the password in an argument. Stop on failure. A 401 proves refusal, not a successful login.

### Persistence on a disposable registry

1. Confirm this is the dedicated test Deployment and there is exactly one ready registry Pod. Record the Deployment, Pod and `registry-data` claim UIDs. Confirm the Pod's ReplicaSet belongs to the recorded Deployment and the Pod mounts that claim.
2. Push a small disposable artifact to a unique repository and tag. Save the raw manifest and blob locally. Record their SHA-256 digests and compare them with the client's published manifest digest and layer descriptor. Pull by digest and compare the bytes before disrupting anything.
3. Run `stop_registry`. Recheck the Pod UID and owner. Submit only a UID-guarded eviction for the named test Pod. Stop on denial. Do not delete the Deployment or claim.

```bash
set -euo pipefail
ns=kamiwaza-examples
kubectl --context "${EXPECTED_CONTEXT:?}" -n "$ns" get deployment/registry pvc/registry-data -o custom-columns=NAME:.metadata.name,UID:.metadata.uid
kubectl --context "${EXPECTED_CONTEXT:?}" -n "$ns" get pods -l app.kubernetes.io/name=registry -o custom-columns=NAME:.metadata.name,UID:.metadata.uid
```

After comparing with the recorded identities:

```bash
current=$(registry_pod)
test "$current" = "$backend"
jq -n --arg name "${REGISTRY_POD:?Set the test Pod name}" --arg uid "${REGISTRY_POD_UID:?Set the recorded Pod UID}" \
  '{apiVersion:"policy/v1",kind:"Eviction",metadata:{name:$name,namespace:"kamiwaza-examples"},deleteOptions:{preconditions:{uid:$uid}}}' |
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s create --raw "/api/v1/namespaces/kamiwaza-examples/pods/$REGISTRY_POD/eviction" -f -
kubectl --context "${EXPECTED_CONTEXT:?}" -n "$ns" wait --for=delete "pod/$REGISTRY_POD" --timeout=2m
kubectl --context "${EXPECTED_CONTEXT:?}" -n "$ns" rollout status deployment/registry --timeout=5m
```

Repeat the inventory. Require a different Ready Pod UID and unchanged Deployment and bound claim UIDs. Run `start_registry` again. Require the new `REGISTRY_POD_UID` and run `verify_forward` before using the new `"$REGISTRY_ADDRESS"`. Repeat the authenticated fetch by digest into an empty client cache. Compare the raw manifest and blob to the originals with `sha256sum` and `cmp`. Fail on any mismatch. Run `stop_registry` when done. This verifies persistence, not a trusted node pull or model integration.

## Authorize the registry destination

[operator-values.yaml](operator-values.yaml) grants the exact HTTPS authority. It does not select a registry or credential. Skip the manager upgrade if the installed policy already permits this authority.

The admin policy is immutable. A changed policy needs a new `revision`.
Record the installed revision and verify its chart and namespace. Build a private overlay with only the approved `adminPolicy.allowedModelRegistries` settings and a new revision. Review the rendered change against the installed values, including image pins, pull Secrets and watch lists. Stop if another revision intervenes or an existing artifact store would be displaced.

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
helm --kube-context "$EXPECTED_CONTEXT" upgrade kamiwaza-platform-operator "${OPERATOR_CHART:?Use the exact installed chart}" \
  --namespace kamiwaza-examples-system --reuse-values \
  --values "${REGISTRY_VALUES:?Set the reviewed registry overlay path}" \
  --rollback-on-failure --timeout=10m
```

## Select the registry on the platform

Use [platform-values.yaml](platform-values.yaml) with the matching quickstart platform chart. Supply a separate pull-only Docker configuration Secret named `model-registry-reader` in the platform namespace. Its `.dockerconfigjson` must cover the exact registry authority. The lab's htpasswd backend authenticates users but does not enforce read-only permissions. Use a registry with repository authorization for model staging. Never reuse publisher credentials for that purpose.

Verify the platform identity against the quickstart receipt. Review both overlays privately. Stop on any intervening release change. Do not replace an existing registry.

```bash
set -euo pipefail
registry_target
ns=kamiwaza-examples
release=kamiwaza
site=(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$ns")
recorded=$(jq -ec --arg c "$EXPECTED_CONTEXT" --arg ns "$ns" --arg uid "$REGISTRY_NS_UID" '
  select(.context==$c and .namespace==$ns and .namespaceUID==$uid and .release=="kamiwaza")' "${INSTALLATION_RECORD:?}")
"${site[@]}" get kamiwazaplatform "$release" -o json | jq -e --argjson r "$recorded" '
  .metadata.uid==$r.platformUID and .spec.clusterID==$r.clusterID and .metadata.deletionTimestamp==null and
  .metadata.annotations["meta.helm.sh/release-name"]==$r.release and .spec.modelRegistry==null' >/dev/null
helm --kube-context "$EXPECTED_CONTEXT" -n "$ns" history "$release" --max 1 -o json |
  jq -e --argjson r "$recorded" 'length==1 and .[0].status=="deployed" and (.[0].revision|tostring)==($r.revision|tostring)' >/dev/null
helm --kube-context "$EXPECTED_CONTEXT" -n "$ns" upgrade "$release" "${PLATFORM_CHART:?Use the exact installed platform chart}" \
  --reuse-values --values platform-values.yaml --rollback-on-failure --timeout=10m
"${site[@]}" wait --for=condition=Ready kamiwazaplatform/"$release" --timeout=10m
```

The `modelArtifacts` platform component reports the store. The operator
continuity probe needs a reviewed artifact, which this allowlist entry does not pin, so
the component reports `DisabledByPlan` with reason `ModelArtifactReviewUnset`.
That is the expected result for this lab:

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{range .status.components[?(@.name=="modelArtifacts")]}{.state}{"\t"}{.reason}{"\n"}{end}'
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get configmap core-config \
  -o jsonpath='{.data.KAMIWAZA_MODEL_REGISTRY}{"\n"}'
```

On a write timeout keep the original UID receipt. Inspect the result before retrying; the API may already have accepted the change.

## Cleanup

Review the latest release values. Remove this run’s `spec.modelRegistry` from the platform first. After consumer withdrawal, remove only this run’s authority grant from the manager policy with a new revision. Omitting an overlay under `--reuse-values` does not remove existing settings. Verify no consumer uses the registry before removing its owned
Deployment, Service, ConfigMap, and ServiceAccount. PVC and Secret deletion are
separate administrator decisions:

```bash
registry_target
registry_delete() {
  local uid
  uid=$(awk -v kind="$1" -v name="$2" '$1==kind && $2==name && NF==3 {print $3; n++} END {exit n!=1}' "${registry_receipts:?}/created")
  jq -n --arg uid "${uid:?}" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
    kubectl --context "$EXPECTED_CONTEXT" --request-timeout=30s delete --raw "$3/$2" -f - >/dev/null
}
registry_delete Deployment registry /apis/apps/v1/namespaces/kamiwaza-examples/deployments
registry_delete Service registry /api/v1/namespaces/kamiwaza-examples/services
registry_delete ConfigMap registry-config /api/v1/namespaces/kamiwaza-examples/configmaps
registry_delete ServiceAccount registry /api/v1/namespaces/kamiwaza-examples/serviceaccounts
```

Review `registry-data`, `registry-htpasswd`, `kamiwaza-registry-credentials`, `registry-tls` and `model-registry-reader` separately. Delete only resources that belong to this installation and only under the approved retention procedure.
