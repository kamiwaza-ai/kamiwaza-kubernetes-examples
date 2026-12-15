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

The operator never installs or configures a proxy, mesh, CNI, or DNS policy.
For the full destination-class vocabulary, see
[security/egress](../../security/egress/).

## Prerequisites

- The [fresh platform quickstart](../../operator/quickstart/) inputs. This
  scenario adds one overlay to release 1.
- A CNI that enforces Kubernetes NetworkPolicy.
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

Create these objects in the manager namespace. Do not commit them.

```bash
kubectl -n kamiwaza-examples-system create configmap egress-proxy-trust \
  --from-file=ca.crt="${EGRESS_PROXY_CA_FILE:?Set the proxy CA file}"
```

Obtain the protected result of the proxy owner's conformance test. It must
cover `reviewed-echo` on the approved proxy and match the applied admin policy
revision. The manager refuses expired results. Do not create or refresh the
timestamp yourself. Stop if you do not have a passing result.

```bash
kubectl -n kamiwaza-examples-system create configmap proxy-conformance \
  --from-file=result.json="${PROXY_CONFORMANCE_FILE:?Set the verified conformance result}"
```

## 2. Install the operator with the egress policy

Use a fresh dedicated installation only. Stop if the release already exists. Install release 1 with this overlay after the
quickstart values:

```bash
helm install kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples-system \
  --values ../../operator/quickstart/operator-values.local.yaml \
  --values operator-values.yaml \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]' \
  --timeout=10m
```

Then install or keep release 2 from the quickstart, and wait for
`KamiwazaPlatform` `Ready=True`.

## 3. Create the extension Secret

The extension reads the destination URL from an existing Secret. The Secret
must carry two binding annotations, so `Extension` write access cannot read an
unrelated Secret.

```bash
DIGEST=$(awk '/digest: sha256:/ {print $2; exit}' extension.yaml)
kubectl -n kamiwaza-examples create secret generic extension-egress \
  --from-literal=DESTINATION_URL="https://${ECHO_HOST:?Set the echo host}/get?marker=kamiwaza-egress" \
  --dry-run=client -o yaml |
  kubectl annotate --local -f - -o yaml \
    extensions.kamiwaza.ai/bound-extension=outbound-client \
    extensions.kamiwaza.ai/bound-package-digest="${DIGEST}" |
  kubectl create -f -
```

## 4. Apply the extension and run the check

```bash
kubectl apply --server-side --field-manager=platform-operator-user -f extension.yaml
kubectl -n kamiwaza-examples wait --for=condition=Ready \
  extension.extensions.kamiwaza.io/outbound-client --timeout=10m
set -euo pipefail
umask 077
egress=(kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples)
checks=$(mktemp)
printf 'Private check receipts: %s\n' "$checks"
"${egress[@]}" --request-timeout=30s create -f egress-checks.yaml -o json |
  jq -cs '[.[] | if .kind=="List" then .items[] else . end | {kind,name:.metadata.name,uid:.metadata.uid}]' >"$checks"
job_uid=$(jq -er '.[] | select(.kind=="Job") | .uid' "$checks")
"${egress[@]}" wait --for=condition=complete job/egress-check --timeout=5m
"${egress[@]}" logs job/egress-check
test "$("${egress[@]}" --request-timeout=15s get job egress-check -o jsonpath='{.metadata.uid}')" = "${job_uid:?}"
```

The Job has a 240-second deadline. On failure inspect the original `job/egress-check`, its Pods and events against the receipt before the 600-second cleanup TTL. Stop on an ambiguous creation result. The Job checks only the approved echo marker. Require a matching proxy allow record. For the four negative cases, use the administrator’s isolated conformance fixtures and time-correlated policy records: CNI refusal for direct egress and proxy or CNI refusal for unlisted, IP-literal and link-local destinations. Never contact real metadata endpoints. A timeout, TLS failure or HTTP error alone is inconclusive. Without a specific deny record for each fixture, enforcement remains unverified.

## Verification

```bash
kubectl -n kamiwaza-examples get extension.extensions.kamiwaza.io outbound-client \
  -o jsonpath='{range .status.conditions[*]}{.type}={.status} {.reason}{"\n"}{end}'
kubectl -n kamiwaza-examples get networkpolicy kamiwaza-egress-boundary-extension
kubectl -n kamiwaza-examples get deployment -l kamiwaza.ai/extension=outbound-client \
  -o jsonpath='{range .items[*].spec.template.spec.containers[*].env[*]}{.name}{"\n"}{end}' |
  grep -E '^(HTTPS_PROXY|NO_PROXY)$'
```

- The extension reports `Ready=True`.
- The container has `HTTPS_PROXY` and `NO_PROXY` from the operator.
- The Job reports the marker. Review all five control records independently.

Verify the Extension container runs with the mapped numeric UID. Require at least one live matching container.

```bash
kubectl -n kamiwaza-examples get pods -l kamiwaza.ai/extension=outbound-client -o json |
  jq -e --arg image "docker.io/library/python@sha256:e5fa639e49b85986c4481e28faa2564b45aa8021413f31026c3856e5911618b1" '
    [.items[] | select(.metadata.deletionTimestamp == null) | .spec as $pod | $pod.containers[] |
      select(.image == $image) | (.securityContext.runAsUser // $pod.securityContext.runAsUser)] |
    length > 0 and all(.[]; . == 65532)'
```

## Failure modes

- Delete the `proxy-conformance` ConfigMap, or let it become older than 24
  hours. The extension reports `EgressEnforcementUnavailable`. The operator
  removes the proxy projection, and the extension stays closed. Restore
  current evidence to recover.
- Change `destinationClassRefs` to a class that policy does not declare. The
  extension reports `DestinationUndeclared` until the intent changes.

## Cleanup

```bash
# The finished Job expires automatically. Wait for its removal before withdrawing ingress.
"${egress[@]}" wait --for=delete job/egress-check --timeout=12m
policy_uid=$(jq -er '.[] | select(.kind=="NetworkPolicy" and .name=="egress-check-to-client") | .uid' "$checks")
jq -n --arg uid "${policy_uid:?}" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
  "${egress[@]}" --request-timeout=15s delete --raw /apis/networking.k8s.io/v1/namespaces/kamiwaza-examples/networkpolicies/egress-check-to-client -f - >/dev/null
kubectl delete -f extension.yaml
kubectl -n kamiwaza-examples delete secret extension-egress
```

Do not delete the proxy, its trust ConfigMap, or its evidence while another
workload selects the class.
