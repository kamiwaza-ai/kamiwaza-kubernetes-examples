# Condition-driven failure diagnosis

> [Image, placement and route repairs passed. The identity case requires a dedicated manager.](../../VERIFICATION.md#failure-diagnosis)

Before using these manifests, [prepare release images](../../README.md#prepare-release-images) in a private copy. For image-pull failure only, confirm the all-zero fault digest is missing in the approved repository and the signed repair image is available. Stop if any image or allowed prefix still uses `registry.example.invalid/`.

## Purpose

Introduce one declarative fault at a time on an installed platform. Diagnose it from API validation, `KamiwazaPlatform` conditions and components, `ModelDeployment` conditions and phase, owned children, and then Kubernetes Events and workload logs. Repair the desired state, then confirm that the fault clears.

**Tags:** #operator #troubleshooting #conditions #model-serving

## Grounded design

Start with the resource that reports the fault. Look for `ErrImagePull` or `Unschedulable` on the model and `NoMatchingListenerHostname` on the administrator's `TLSRoute`. Platform readiness does not establish route acceptance.

- `KamiwazaPlatform` (`platform.kamiwaza.ai/v1alpha1`) reports the `Ready`, `Progressing`, `Blocked`, `PrerequisitesReady`, and `UpgradePreflightReady` conditions, one `status.components[]` entry for each component with `state` and `reason`, and `status.capabilities[]`.
- `ModelDeployment` (`serving.kamiwaza.io/v1alpha1`) reports a `Ready` condition and a derived `status.phase`: `Ready`, `Pending`, `Failed`, or `NoFit`. The `Ready` condition is the source of truth. The phase exists for Core, which waits on it (ADR-0064).
- Neither resource has a `retryClass` status field. A condition reason and its observed recovery tell you whether a fault is transient or terminal.

## Prerequisites

- A platform installed through Helm, as in the [operator quickstart](../quickstart/), with `KamiwazaPlatform` reporting `Ready=True`.
- Access to create, get, watch, patch and delete your model fixtures, inspect their Pods and read Events. Only the missing-Secret repair needs permission to create, get and delete its credential Secret.
- For the platform cases: Helm access to the platform and operator releases. Use a disposable installation or obtain explicit approval before changing platform readiness. The route case needs a separate test Gateway and permission to manage its test `TLSRoute`.
- No GPU, external identity provider, or provider account is necessary. The cases use deliberately absent resources.

Set the inputs once:

```bash
export NS=kamiwaza-examples             # disposable quickstart namespace
set -euo pipefail
test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
```

Confirm the approved namespace. The platform cases separately require release identities. Stop on any difference. Run each case from this directory. Repair and clean up each case before you start the next one. Use a disposable namespace with no concurrent writers. Record the UID printed at creation. If creation fails, stop: never repair or delete an existing object. Before any change or cleanup, compare the live UID (`kubectl -n "${NS}" get KIND/NAME -o jsonpath='{.metadata.uid}'`) with the recorded UID. Stop on a mismatch.

## Observation order

Run only the section for your case. For model-only work, use the model list, authorized model Pods and Events. Do not request platform, release or route access.

```bash
# Only after the platform case setup: platform conditions and components.
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get kamiwazaplatform "${PLATFORM}" \
  -o jsonpath='{range .status.conditions[*]}{.type}{"\t"}{.status}{"\t"}{.reason}{"\t"}{.observedGeneration}{"\n"}{end}'
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get kamiwazaplatform "${PLATFORM}" \
  -o jsonpath='{range .status.components[*]}{.name}{"\t"}{.state}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'

```

```bash
# Model deployments only, with the Ready reason and the derived phase.
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get modeldeployments.serving.kamiwaza.io \
  -o custom-columns='NAME:.metadata.name,READY:.status.conditions[?(@.type=="Ready")].status,REASON:.status.conditions[?(@.type=="Ready")].reason,PHASE:.status.phase,GEN:.metadata.generation,OBSERVED:.status.observedGeneration'

kubectl --context "${EXPECTED_CONTEXT:?}" -n "$NS" get pods
kubectl --context "${EXPECTED_CONTEXT:?}" -n "$NS" events --types=Warning
```

```bash
# Platform cases: owned children and routes.
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get deployment,statefulset,job,pod,pvc
# For the Gateway case only:
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get gateway,tlsroute

# Warning Events.
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" events --types=Warning
```

Read logs only for a child that a status message or Event names. Never begin with logs.

## Model cases

These cases create and delete only their own `ModelDeployment` and `Secret` objects. They do not change the platform. Each served-model fixture runs the reviewed `model-fetch` image with `sleep`, so it needs no model download and no egress path. It is a diagnosis fixture, not a model server.

| Case                          | Fault                                          | Expected evidence                                                                                                                                  | Classification                                                                       |
| ----------------------------- | ---------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| `admission-rejection`         | `spec.state: Running`                          | The API server rejects the object: `spec.state: Unsupported value: "Running": supported values: "running", "paused", "stopped"`. No object exists. | Terminal input. Only a changed manifest is accepted.                                 |
| `missing-secret`              | Hosted model names an absent credential Secret | `Ready=False`, reason `ProviderCredentialPending`, phase `Pending`. The message names the Secret, never its content.                               | Transient. Creating the Secret repairs it without a change to the `ModelDeployment`. |
| `image-pull-failure`          | Image digest that does not exist               | `Ready=False`, reason `ErrImagePull`, then `ImagePullBackOff`, phase `Pending`. The Pod shows the same reason.                                     | Terminal for a digest that does not exist. Transient for a registry that is down.    |
| `unsatisfied-model-placement` | `gpuCount: 99` with `requiredVendor: nvidia`   | `Ready=False`, reason `Unschedulable`, phase `NoFit`, `status.noFit.reason: insufficient_capacity`, `status.noFit.requestedGPUCount: 99`.          | Capacity wait. The operator does not pick a Node, bind a Pod, or fall back to CPU.   |

### admission-rejection

```bash
if refusal=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n "${NS}" apply --server-side --field-manager=failure-diagnosis --dry-run=server \
  -f cases/admission-rejection/failure.yaml 2>&1); then
  echo 'Unexpected admission of invalid model state' >&2
  exit 1
fi
[[ $refusal == *'spec.state: Unsupported value: "Running"'* ]] || { echo 'Unexpected admission error' >&2; exit 1; }
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n "${NS}" apply --server-side --field-manager=failure-diagnosis --dry-run=server \
  -f cases/admission-rejection/repair.yaml    # expect "serverside-applied (server dry run)"
```

Both commands use server dry run, so the case leaves nothing behind.

### missing-secret

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n "${NS}" create -f cases/missing-secret/failure.yaml -o jsonpath='{.metadata.uid}{"\n"}'
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" wait modeldeployments.serving.kamiwaza.io/failure-missing-secret \
  --for=jsonpath='{.status.conditions[?(@.type=="Ready")].reason}'=ProviderCredentialPending --timeout=2m
```

For an approved repair, create the Secret from a protected credential file outside the repository. Otherwise stop at `ProviderCredentialPending` and remove only the model. The controller checks the key, not whether the provider accepts its value.

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n "${NS}" create secret generic failure-provider-credential \
  --from-file=credential="${CREDENTIAL_FILE:?set the approved credential path}" -o jsonpath='{.metadata.uid}{"\n"}'
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" wait modeldeployments.serving.kamiwaza.io/failure-missing-secret \
  --for=jsonpath='{.status.conditions[?(@.type=="Ready")].reason}'=HostedByProvider --timeout=2m
```

Require current `Ready=True` with reason `HostedByProvider` and no in-cluster `status.endpoint`. After checking UIDs, delete `modeldeployment/failure-missing-secret`. Delete `secret/failure-provider-credential` only if you created it in this case.

### image-pull-failure

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n "${NS}" create -f cases/image-pull-failure/failure.yaml -o jsonpath='{.metadata.uid}{"\n"}'
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" wait modeldeployments.serving.kamiwaza.io/failure-image-pull \
  --for=jsonpath='{.status.conditions[?(@.type=="Ready")].reason}'=ImagePullBackOff --timeout=5m
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" describe pod -l serving.kamiwaza.ai/deployment-name=failure-image-pull | tail -20
```

Repair only the `server` image on your test `ModelDeployment`. The operator can add containers to the same list. Do not force ownership of that list or edit the child Deployment. Check the current resource version and container name before you replace the failed digest:

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" edit modeldeployment/failure-image-pull
# Set only the server image to the value in cases/image-pull-failure/repair.yaml.
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" wait modeldeployments.serving.kamiwaza.io/failure-image-pull \
  --for=condition=Ready --timeout=5m
```

After checking its UID, delete only `modeldeployment/failure-image-pull`.

### unsatisfied-model-placement

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n "${NS}" create -f cases/unsatisfied-model-placement/failure.yaml -o jsonpath='{.metadata.uid}{"\n"}'
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" wait modeldeployments.serving.kamiwaza.io/failure-placement \
  --for=jsonpath='{.status.phase}'=NoFit --timeout=5m
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get modeldeployments.serving.kamiwaza.io failure-placement -o jsonpath='{.status.noFit}{"\n"}'
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get pod -l serving.kamiwaza.ai/deployment-name=failure-placement \
  -o jsonpath='{range .items[*]}{.status.conditions[?(@.type=="PodScheduled")].message}{"\n"}{end}'
```

The `PodScheduled` message contains `Insufficient nvidia.com/gpu`. If a Pod is held back by another cause, such as a taint, the reason is still `Unschedulable` but the phase stays `Pending`.

On Kubernetes 1.36.1 the scheduler can append `no new claims to deallocate, preemption:` after the shortage. An operator that does not recognize that suffix can stay `Pending` even when capacity is the only blocker. Record the full scheduling reason and the operator build. Do not count `Unschedulable` alone as `NoFit`.

Remove only `spec.gpuCount` and `spec.requiredVendor` from your test object. The fixture runs `sleep`, so readiness proves placement, not inference.

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n "${NS}" patch modeldeployment/failure-placement --type=json \
  -p='[{"op":"test","path":"/spec/gpuCount","value":99},{"op":"test","path":"/spec/requiredVendor","value":"nvidia"},{"op":"remove","path":"/spec/gpuCount"},{"op":"remove","path":"/spec/requiredVendor"}]'
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" wait modeldeployments.serving.kamiwaza.io/failure-placement \
  --for=condition=Ready --timeout=5m
```

After checking its UID, delete only `modeldeployment/failure-placement`. For both served fixtures the operator removes the Deployment, Service, ServiceAccount and NetworkPolicy with the `ModelDeployment`.

## Platform cases

The storage and identity cases change the platform. Use a disposable installation or obtain approval. Change the platform through its Helm release, which owns the `KamiwazaPlatform` (ADR-0066), and repair with `helm rollback`. Use a fresh exclusive window per case. From the independent record set `EXPECTED_CONTEXT`, `OLD_UID`, `PLATFORM_NS_UID`, `MANAGER_NS_UID`, `PLATFORM_SOURCE` and `OPERATOR_SOURCE` to the approved context, platform UID, platform namespace UID, manager namespace UID and healthy release revisions. Never substitute live revisions on drift. Use the installed chart references and versions:

```bash
set -euo pipefail
export PLATFORM=kamiwaza                # metadata.name of the KamiwazaPlatform
export PLATFORM_RELEASE=kamiwaza        # Helm release of the kamiwaza-platform chart
export OPERATOR_NS=kamiwaza-examples-system
export OPERATOR_RELEASE=kamiwaza-platform-operator
umask 077
fault=$(mktemp -d)
printf 'Private recovery receipts: %s\n' "$fault"
release_guard() {
  local live_uid
  test "$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s get namespace "$NS" -o jsonpath='{.metadata.uid}')" = "${PLATFORM_NS_UID:?}" || return 1
  live_uid=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$OPERATOR_NS" get deployment kamiwaza-platform-operator -o jsonpath='{.metadata.uid}') || return 1
  jq -e --arg c "${EXPECTED_CONTEXT:?}" --arg ns "$OPERATOR_NS" --arg n "${MANAGER_NS_UID:?}" --arg uid "${live_uid:?}" '
    .context==$c and .namespace==$ns and .namespaceUID==$n and .release=="kamiwaza-platform-operator" and .deploymentUID==$uid' \
    "${MANAGER_RECORD:?Select the approved original manager.json}" >/dev/null || return 1
  test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
  test "$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$NS" get kamiwazaplatform "$PLATFORM" -o jsonpath='{.metadata.uid}')" = "${OLD_UID:?}"
  test "$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s get namespace "$OPERATOR_NS" -o jsonpath='{.metadata.uid}')" = "${MANAGER_NS_UID:?}"
  helm --kube-context "${EXPECTED_CONTEXT:?}" -n "$1" status "$2" -o json |
    jq -e --arg ns "$1" --arg release "$2" --arg rev "${3:?}" '
      .info.status=="deployed" and .namespace==$ns and .name==$release and (.version|tostring)==$rev'
}
printf '%s\n' "${PLATFORM_SOURCE:?}" >"$fault/platform.before"
printf '%s\n' "${OPERATOR_SOURCE:?}" >"$fault/operator.before"
release_guard "$NS" "$PLATFORM_RELEASE" "$PLATFORM_SOURCE"
release_guard "$OPERATOR_NS" "$OPERATOR_RELEASE" "$OPERATOR_SOURCE"
helm --kube-context "${EXPECTED_CONTEXT:?}" -n "${NS}" get metadata "${PLATFORM_RELEASE}"
export PLATFORM_CHART=oci://registry.example.com/kamiwaza-platform   # or a reviewed local chart path
export PLATFORM_CHART_VERSION=0.1.0                                  # the installed chart version
helm --kube-context "${EXPECTED_CONTEXT:?}" -n "${OPERATOR_NS}" get metadata "${OPERATOR_RELEASE}"
export OPERATOR_CHART=oci://registry.example.com/kamiwaza-platform-operator
export OPERATOR_CHART_VERSION=0.1.0
```

| Case                         | Fault                                                 | Expected evidence                                                                                                            | Classification                                                             |
| ---------------------------- | ----------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------- |
| `storage-class-not-allowed`  | `spec.storage.statefulClassName` outside admin policy | Component `statefulStorage` has state `Blocked` and reason `StorageClassNotAllowed`. Platform `Ready=False`.                 | Terminal input. Only a changed class or a changed admin policy repairs it. |
| `rejected-gateway-route`     | Test route hostname differs from the listener         | Its `TLSRoute` parent reports `Accepted=False`, reason `NoMatchingListenerHostname`.                                         | Correct the route hostname.                                                |
| `identity-dependency-outage` | Brokered OIDC provider with an unreachable issuer     | Capability `identityProvider.enterprise-oidc` reports reason `DependencyUnavailable`. `identityAndAccess` is `Progressing`. | Transient. It clears when the issuer answers, with no spec change.         |

### storage-class-not-allowed

```bash
release_guard "$NS" "$PLATFORM_RELEASE" "$(<"$fault/platform.before")"
helm --kube-context "${EXPECTED_CONTEXT:?}" -n "${NS}" upgrade "${PLATFORM_RELEASE}" "${PLATFORM_CHART}" --version "${PLATFORM_CHART_VERSION}" \
  --reuse-values --set spec.storage.statefulClassName=failure-not-approved -o json |
  jq -er '.version | numbers | select(.>0)' >"$fault/platform.exercise"
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" wait kamiwazaplatform "${PLATFORM}" \
  --for=jsonpath='{.status.components[?(@.name=="statefulStorage")].reason}'=StorageClassNotAllowed --timeout=5m
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get kamiwazaplatform "${PLATFORM}" -o json |
  jq -e --arg uid "$OLD_UID" '
    .metadata.generation as $g |
    .metadata.uid==$uid and .status.observedGeneration==$g and
    .spec.storage.statefulClassName=="failure-not-approved" and
    any(.status.components[]; .name=="statefulStorage" and .state=="Blocked" and .reason=="StorageClassNotAllowed") and
    any(.status.conditions[]; .type=="Ready" and .status=="False" and .observedGeneration==$g)'
```

The message varies by validation stage. Check the reason and generation, not the message text. Run the repair in a separate step even if the check fails.

```bash
release_guard "$NS" "$PLATFORM_RELEASE" "$(<"$fault/platform.exercise")"
helm --kube-context "${EXPECTED_CONTEXT:?}" -n "${NS}" rollback "${PLATFORM_RELEASE}" "$(<"$fault/platform.before")" --timeout=10m
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" wait kamiwazaplatform "${PLATFORM}" --for=condition=Ready --timeout=15m
```

### rejected-gateway-route

Use a disposable, internal Gateway with no other routes. Do not edit a shared listener. Start from [the Gateway example](../../networking/gateway-api-external-access/gateway.yaml). Use the same namespace for the test Gateway, route and Envoy Service. Keep the `platform-tls` listener and a single parent reference.

Create only the Gateway with your approved class, internal Service settings and real platform hostname. Confirm `Programmed=True` and no public exposure. Save just the `TLSRoute` as `route-test.yaml`. Name it `diagnosis-route`, point it at the test Gateway and set its only hostname to `mismatch.example.invalid`.

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n "${NS}" create -f route-test.yaml -o jsonpath='{.metadata.uid}{"\n"}'
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" wait tlsroute/diagnosis-route --timeout=2m \
  --for=jsonpath='{.status.parents[0].conditions[?(@.type=="Accepted")].reason}'=NoMatchingListenerHostname
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get tlsroute/diagnosis-route -o yaml
```

Require exactly one parent, the test Gateway and `platform-tls` section. Its `Accepted` condition must be `False` with reason `NoMatchingListenerHostname` and `observedGeneration` equal to `metadata.generation`. A timeout or stale condition is not a pass.

Repair only the test route. Set `spec.hostnames[0]` to the listener hostname in the editor.

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" edit tlsroute/diagnosis-route
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" wait tlsroute/diagnosis-route --timeout=2m \
  --for=jsonpath='{.status.parents[0].conditions[?(@.type=="Accepted")].status}'=True
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" wait tlsroute/diagnosis-route --timeout=2m \
  --for=jsonpath='{.status.parents[0].conditions[?(@.type=="ResolvedRefs")].status}'=True
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get tlsroute/diagnosis-route -o yaml
```

Require the same parent and a new generation. Both conditions must refer to that generation. Delete only the test route and Gateway you created, even if a check fails. Use the [Gateway traffic check](../../networking/gateway-api-external-access/) separately for end-to-end access.

### identity-dependency-outage

Use only a dedicated manager and disposable platform for this case. The supplied overlay replaces the egress list and selects `PlatformIssued`. Do not use it where other destinations or an existing issuer must survive. Inspect the rendered diff and record the two previous revisions before any change.

On a write timeout, keep the receipts and inspect the original target before retrying. The server may have accepted the request.

The platform overlay declares the OIDC issuer and local client Secret. The operator overlay approves the test destination, enables transport RBAC, and declares the platform-issued transport that a declared transport section requires. The manager needs a new revision only for these infrastructure changes.

First verify the provider reports a missing credential (`EgressTrustPending`) without the Secret. Create the Secret. The operator then reads the issuer's discovery document through the approved destination class. The issuer name does not resolve, so the provider reports `DependencyUnavailable` with the message `waiting for the issuer`. This is transient: `identityAndAccess` is `Progressing`, never `Blocked`, and the generation does not change. The operator retries on its periodic reconcile, so expect the reason within a few minutes of a later outage, not at once. When the issuer answers again, the provider returns to `IdentityProviderConverged` at the same generation. `ProviderIntentUntranslatable` is a different, terminal cause: administrator policy does not admit the provider. This case does not test end-user sign-in through the broker.

```bash
release_guard "$NS" "$PLATFORM_RELEASE" "$(<"$fault/platform.before")"
release_guard "$OPERATOR_NS" "$OPERATOR_RELEASE" "$(<"$fault/operator.before")"
POLICY_REVISION=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$NS" get kamiwazaplatform "$PLATFORM" -o jsonpath='{.status.adminPolicyRevision}')
test -n "$POLICY_REVISION"
helm --kube-context "$EXPECTED_CONTEXT" -n "$OPERATOR_NS" get values "$OPERATOR_RELEASE" --all --revision "$(<"$fault/operator.before")" -o json |
  jq -e --arg revision "$POLICY_REVISION" '.adminPolicy.revision==$revision' >/dev/null
release_guard "$OPERATOR_NS" "$OPERATOR_RELEASE" "$(<"$fault/operator.before")"
helm --kube-context "${EXPECTED_CONTEXT:?}" -n "${OPERATOR_NS}" upgrade "${OPERATOR_RELEASE}" "${OPERATOR_CHART}" --version "${OPERATOR_CHART_VERSION}" \
  --reuse-values -f cases/identity-dependency-outage/operator-values.yaml \
  --set adminPolicy.revision="${POLICY_REVISION}-oidc-outage" --set rbac.transportManager.enabled=true -o json |
  jq -er '.version | numbers | select(.>0)' >"$fault/operator.exercise"
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${OPERATOR_NS}" rollout status deployment/"${OPERATOR_RELEASE}" --timeout=5m
release_guard "$NS" "$PLATFORM_RELEASE" "$(<"$fault/platform.before")"
helm --kube-context "${EXPECTED_CONTEXT:?}" -n "${NS}" upgrade "${PLATFORM_RELEASE}" "${PLATFORM_CHART}" --version "${PLATFORM_CHART_VERSION}" \
  --reuse-values -f cases/identity-dependency-outage/platform-values.yaml -o json |
  jq -er '.version | numbers | select(.>0)' >"$fault/platform.exercise"
provider='{.status.capabilities[?(@.name=="identityProvider.enterprise-oidc")].reason}'
kubectl --context "$EXPECTED_CONTEXT" -n "$NS" wait "kamiwazaplatform/$PLATFORM" --timeout=10m --for="jsonpath=$provider=EgressTrustPending"
generation=$(kubectl --context "$EXPECTED_CONTEXT" -n "$NS" --request-timeout=15s get kamiwazaplatform "$PLATFORM" -o jsonpath='{.metadata.generation}')
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n "${NS}" create secret generic enterprise-oidc-client \
  --from-file=client-secret="${OIDC_FILE:?set the approved client secret path}" -o jsonpath='{.metadata.uid}' >"$fault/secret.uid"
kubectl --context "$EXPECTED_CONTEXT" -n "$NS" wait "kamiwazaplatform/$PLATFORM" --timeout=10m --for="jsonpath=$provider=DependencyUnavailable"
test "$generation" = "$(kubectl --context "$EXPECTED_CONTEXT" -n "$NS" --request-timeout=15s get kamiwazaplatform "$PLATFORM" -o jsonpath='{.metadata.generation}')"
test Progressing = "$(kubectl --context "$EXPECTED_CONTEXT" -n "$NS" --request-timeout=15s get kamiwazaplatform "$PLATFORM" \
  -o jsonpath='{.status.components[?(@.name=="identityAndAccess")].state}')"
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get kamiwazaplatform "${PLATFORM}" \
  -o jsonpath='{range .status.capabilities[?(@.name=="identityProvider.enterprise-oidc")]}{.allowed}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'
```

Recover from the private receipts even if the manager rollout timed out. A missing platform result is not proof that nothing changed. Verify the original deployed revision before manager-only recovery. If the platform revision advanced without a receipt, the operation is pending, or the manager result is unknown, stop. Reconcile the release history, rendered change and actual platform with the administrator before approving any rollback. Never infer the exercise revision from the current release.

```bash
set -euo pipefail
if [[ -s $fault/platform.exercise ]]; then
  release_guard "$NS" "$PLATFORM_RELEASE" "$(<"$fault/platform.exercise")"
  helm --kube-context "$EXPECTED_CONTEXT" -n "$NS" rollback "$PLATFORM_RELEASE" "$(<"$fault/platform.before")" --timeout=10m
else
  release_guard "$NS" "$PLATFORM_RELEASE" "$(<"$fault/platform.before")"
fi
release_guard "$OPERATOR_NS" "$OPERATOR_RELEASE" "$(<"$fault/operator.exercise")"
helm --kube-context "${EXPECTED_CONTEXT:?}" -n "${OPERATOR_NS}" rollback "${OPERATOR_RELEASE}" "$(<"$fault/operator.before")" --timeout=10m
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${OPERATOR_NS}" rollout status deployment/"${OPERATOR_RELEASE}" --timeout=5m
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" wait kamiwazaplatform "${PLATFORM}" --for=condition=Ready --timeout=15m
```

After both releases are restored, verify no workload references the test Secret. Remove only the recorded UID:

```bash
uid=$(<"$fault/secret.uid")
jq -n --arg uid "${uid:?}" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=30s delete --raw "/api/v1/namespaces/$NS/secrets/enterprise-oidc-client" -f - >/dev/null
```

## Repair rules

- Require `status.observedGeneration == metadata.generation` before you trust a condition.
- A transient case must recover when the dependency returns, without a change to the object that reports it.
- A terminal case stays stopped until the desired input changes.
- Never edit status, remove finalizers, delete operator-owned Pods as a workaround, force field ownership, or use fixed sleeps.

## Removed case

The former `malformed-provider-response` case is removed. The operator does not contact hosted model providers: for a hosted `ModelDeployment` it checks only that the credential Secret key exists. Core validates provider responses.
