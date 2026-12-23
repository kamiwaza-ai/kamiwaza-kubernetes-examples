# Controlled outbound access

> [Policy checks passed. Live enforcement needs an approved proxy.](../../VERIFICATION.md#controlled-egress)

Before using these manifests, [prepare release images](../../README.md#prepare-release-images) in a private copy. Stop if any image or allowed prefix still uses `registry.example.invalid/`.

Let one extension reach one administrator-approved destination class through
an external enforcing proxy. Direct, unlisted, IP-literal, and link-local
requests stay denied.

**Tags:** #networking #egress #extensions #enforcing-proxy

## How it works

- The administrator declares the destination class `reviewed-echo` and the
  proxy `egress-proxy` in `adminPolicy.transport.egress`.
- The `Extension` selects the class by name in
  `spec.networking.destinationClassRefs`. It names no host, port, proxy, or
  credential.
- The operator sets `HTTPS_PROXY` and `NO_PROXY` on the extension containers.
  It projects the trust bundle and denies direct external egress with the
  platform-owned NetworkPolicy `kamiwaza-egress-boundary-extension`.
- The operator projects the proxy only while the protected proxy evidence is
  current. Without it, the extension reports `EgressEnforcementUnavailable`
  and stays closed.
- The proxy URL is `https://`, so the client must speak TLS to the proxy and
  then TLS to the destination inside the tunnel. Python's `urllib` cannot: it
  sends `CONNECT` in plaintext and the proxy closes the connection. The
  example therefore opens both TLS sessions itself with the standard `ssl`
  module. curl needs `--proxy-cacert`, because `CURL_CA_BUNDLE` covers only
  the destination.

The operator never installs or configures a proxy, mesh, CNI, or DNS policy.
For the full destination-class vocabulary, see
[security/transport-egress](../../security/transport-egress/).

## Prerequisites

- The [fresh platform quickstart](../../quickstart/platform/) inputs. This
  scenario adds one overlay to release 1.
- A CNI that enforces Kubernetes NetworkPolicy.
- A runtime that supports Pod user namespaces. If the runtime refuses the
  `sysfs` mount, stop. Do not disable `hostUsers: false`.
- An administrator-owned TLS forward proxy. It listens at
  `egress-proxy.egress-system.svc.cluster.local:3128`. It allows only the
  hosts and ports of `reviewed-echo`, and it verifies names, resolved
  addresses, redirects, and DNS rebinding.
- A reviewed HTTPS echo service that returns the query arguments as JSON (for
  example, `/get?marker=kamiwaza-egress`). Replace `echo.example.invalid` in
  `operator-values.yaml` with its host.

## Files

| File                                         | Owner         | Purpose                                                      |
| -------------------------------------------- | ------------- | ------------------------------------------------------------ |
| [operator-values.yaml](operator-values.yaml) | Administrator | Release 1 overlay: transport egress class and proxy          |
| [extension.yaml](extension.yaml)             | Tenant        | Package ConfigMap and the `Extension` that selects the class |
| [egress-checks.yaml](egress-checks.yaml)     | Tester        | Ingress for the check, and the check Job                     |

## 1. Create the administrator objects

Complete [quickstart steps 1–3](../../quickstart/platform/) first. Use one shell and an exclusive change window. Supply `EXPECTED_CONTEXT` and the manager namespace UID `MANAGER_NS_UID` from fresh namespace creation. Create these objects in the manager namespace. Do not commit them.

```bash
set -euo pipefail
umask 077
test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
admin=(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=30s -n kamiwaza-examples-system)
manager_target() {
  test "$("${admin[@]}" get namespace kamiwaza-examples-system -o jsonpath='{.metadata.uid}')" = "${MANAGER_NS_UID:?}"
}
manager_target
"${admin[@]}" create configmap egress-proxy-trust \
  --from-file=ca.crt="${EGRESS_PROXY_CA_FILE:?Set the proxy CA file}"
```

Obtain the protected result of the proxy owner's conformance test. It must
cover `reviewed-echo` on the approved proxy and match the applied admin policy
revision. The manager refuses expired results. Do not create or refresh the
timestamp yourself. Stop if you do not have a passing result.

```bash
manager_target
"${admin[@]}" create configmap proxy-conformance \
  --from-file=result.json="${PROXY_CONFORMANCE_FILE:?Set the verified conformance result}"
```

## 2. Install the operator with the egress policy

Use a fresh dedicated installation only. In the same installation shell, set `EGRESS_OVERLAY` to the absolute path of this scenario's reviewed `operator-values.yaml`. Return to the quickstart directory. Use its **one** manager preview and install in step 4, with the overlay enabled. This captures `manager_revision` and `manager_uid`. Continue through platform installation and verification in steps 5–7. Do not install either release twice.

Return to this directory. Set `INSTALLATION_RECORD` to the resulting private `installation.json`. Use Mike Farah yq v4 and jq. Stop on a failed create, preserve all partial receipts and reconcile unknown results before continuing.

## 3. Create the extension Secret

The extension reads the destination URL from an existing Secret. The Secret
must carry two binding annotations, so `Extension` write access cannot read an
unrelated Secret.

```bash
set -euo pipefail
umask 077
NS=kamiwaza-examples
client=(kubectl --context "${EXPECTED_CONTEXT:?}" -n "$NS")
application_target() {
  local ns_uid platform_uid
  test "$(kubectl config current-context)" = "$EXPECTED_CONTEXT"
  ns_uid=$("${client[@]}" --request-timeout=15s get namespace "$NS" -o jsonpath='{.metadata.uid}')
  platform_uid=$("${client[@]}" --request-timeout=15s get kamiwazaplatform kamiwaza -o jsonpath='{.metadata.uid}')
  jq -e --arg c "$EXPECTED_CONTEXT" --arg n "$NS" --arg uid "${ns_uid:?}" --arg p "${platform_uid:?}" '
    .context==$c and .namespace==$n and .namespaceUID==$uid and .platformUID==$p' "${INSTALLATION_RECORD:?}" >/dev/null
}
application_target
app_record=$(mktemp -d)
printf 'Private application receipts: %s\n' "$app_record"
DIGEST=$(awk '/digest: sha256:/ {print $2; exit}' extension.yaml)
"${client[@]}" --request-timeout=15s create secret generic extension-egress \
  --from-literal=DESTINATION_URL="https://${ECHO_HOST:?Set the echo host}/get?marker=kamiwaza-egress" \
  --dry-run=client -o yaml |
  "${client[@]}" annotate --local -f - -o yaml \
    extensions.kamiwaza.ai/bound-extension=outbound-client \
    extensions.kamiwaza.ai/bound-package-digest="${DIGEST}" |
  "${client[@]}" --request-timeout=30s create -f - -o jsonpath='{.metadata.uid}' >"$app_record/secret"
test -s "$app_record/secret"
```

## 4. Apply the extension and run the check

```bash
application_target
for kind in ConfigMap Extension; do
  yq -o=json "select(.kind==\"$kind\")" extension.yaml |
    "${client[@]}" --request-timeout=30s create --field-manager=platform-operator-user -f - -o json |
    jq -er '[.metadata.name,.metadata.uid] | @tsv' >"$app_record/$kind"
done
"${client[@]}" wait --for=condition=Ready \
  extension.extensions.kamiwaza.io/outbound-client --timeout=10m
set -euo pipefail
umask 077
application_target
checks=$(mktemp)
printf 'Private check receipts: %s\n' "$checks"
"${client[@]}" --request-timeout=30s create -f egress-checks.yaml -o json |
  jq -cs '[.[] | if .kind=="List" then .items[] else . end | {kind,name:.metadata.name,uid:.metadata.uid}]' >"$checks"
job_uid=$(jq -er '.[] | select(.kind=="Job") | .uid' "$checks")
"${client[@]}" wait --for=condition=complete job/egress-check --timeout=5m
"${client[@]}" logs job/egress-check
test "$("${client[@]}" --request-timeout=15s get job egress-check -o jsonpath='{.metadata.uid}')" = "${job_uid:?}"
```

The Job has a 240-second deadline. On failure inspect the original `job/egress-check`, its Pods and events against the receipt before the 600-second cleanup TTL. Stop on an ambiguous creation result. The Job checks only the approved echo marker. Require a matching proxy allow record. For the four negative cases, use the administrator’s isolated conformance fixtures and time-correlated policy records: CNI refusal for direct egress and proxy or CNI refusal for unlisted, IP-literal and link-local destinations. Never contact real metadata endpoints. A timeout, TLS failure or HTTP error alone is inconclusive. Without a specific deny record for each fixture, enforcement remains unverified.

## Verification

```bash
"${client[@]}" --request-timeout=15s get extension.extensions.kamiwaza.io outbound-client \
  -o jsonpath='{range .status.conditions[*]}{.type}={.status} {.reason}{"\n"}{end}'
"${client[@]}" --request-timeout=15s get networkpolicy kamiwaza-egress-boundary-extension
read -r extension_name extension_uid <"$app_record/Extension"
test "$extension_name" = outbound-client
"${client[@]}" --request-timeout=15s get deployment -l kamiwaza.ai/extension=outbound-client -o json |
  jq -e --arg uid "${extension_uid:?}" '
    [.items[] | select(.metadata.deletionTimestamp==null and any(.metadata.ownerReferences[]?;
      .controller and .kind=="Extension" and .uid==$uid)) | .spec.template.spec.containers[] | select(.name=="component")] |
    length==1 and (.[0].env | map(.name) | contains(["HTTPS_PROXY","NO_PROXY"]))'
```

- The extension reports `Ready=True`.
- The container has `HTTPS_PROXY` and `NO_PROXY` from the operator.
- The Job reports the marker. Review all five control records independently.

Verify the Extension container runs with the mapped numeric UID. Require at least one live matching container.

```bash
"${client[@]}" --request-timeout=15s get pods -l kamiwaza.ai/extension=outbound-client -o json |
  jq -e --arg image "docker.io/library/python@sha256:e5fa639e49b85986c4481e28faa2564b45aa8021413f31026c3856e5911618b1" '
    [.items[] | select(.metadata.deletionTimestamp == null) | .spec as $pod | $pod.containers[] |
      select(.image == $image) | (.securityContext.runAsUser // $pod.securityContext.runAsUser)] |
    length > 0 and all(.[]; . == 65532)'
```

## Failure modes

- Delete the `proxy-conformance` ConfigMap, or let it become older than 24
  hours. The extension reports `EgressEnforcementUnavailable`, and the
  operator withholds new workload writes. A running workload keeps its
  proxy path. To stop its traffic immediately, revoke its access in the
  proxy or the network boundary. Restore current evidence to recover.
- Change `destinationClassRefs` to a class that policy does not declare. The
  extension reports `DestinationUndeclared` until the intent changes. A
  running workload is not rewritten in the meantime.

## Cleanup

```bash
# The finished Job expires automatically. Wait for its removal before withdrawing ingress.
"${client[@]}" wait --for=delete job/egress-check --timeout=12m
policy_uid=$(jq -er '.[] | select(.kind=="NetworkPolicy" and .name=="egress-check-to-client") | .uid' "$checks")
jq -n --arg uid "${policy_uid:?}" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
  "${client[@]}" --request-timeout=15s delete --raw /apis/networking.k8s.io/v1/namespaces/kamiwaza-examples/networkpolicies/egress-check-to-client -f - >/dev/null
```

For a partial application install, skip the check cleanup if it never started. Reconcile any ambiguous creation or deletion with the administrator first. Run the following block only for recorded objects. A conflict stops cleanup; never fetch another UID by name.

```bash
application_target
remove_created() {
  jq -n --arg uid "${2:?}" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
    "${client[@]}" --request-timeout=30s delete --raw "$1" -f - >/dev/null
}
if [[ -s $app_record/Extension ]]; then
  read -r name uid <"$app_record/Extension"
  test "$name" = outbound-client
  remove_created "/apis/extensions.kamiwaza.io/v1alpha1/namespaces/$NS/extensions/$name" "$uid"
  "${client[@]}" wait --for=delete "extension.extensions.kamiwaza.io/$name" --timeout=5m
fi
if [[ -s $app_record/ConfigMap ]]; then
  read -r name uid <"$app_record/ConfigMap"
  remove_created "/api/v1/namespaces/$NS/configmaps/$name" "$uid"
fi
if [[ -s $app_record/secret ]]; then
  remove_created "/api/v1/namespaces/$NS/secrets/extension-egress" "$(<"$app_record/secret")"
fi
```

Do not delete the proxy, its trust ConfigMap, or its evidence while another
workload selects the class.
