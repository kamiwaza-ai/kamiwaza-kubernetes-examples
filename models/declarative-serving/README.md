# Declarative model serving

> [A member received a CPU completion. Anonymous access failed. Stop withdrew the route and endpoints.](../../VERIFICATION.md#declarative-serving)

Observe how a served model is deployed in this release, and prove that the serving controller restores its own desired state after a child object is deleted.

**Tags:** #operator #models #serving #drift-repair

## Contract

`ModelDeployment` in `serving.kamiwaza.io/v1alpha1` is the only surface that deploys a served model. The `KamiwazaPlatform` CRD declares no model intent, so a platform never deploys a model by default.

- One object is one deployment. `spec.deploymentId` is a UUID and is immutable. `spec.modelId` names the model.
- A served model sets `spec.engineName` and `spec.carriedPodTemplate`. A hosted model sets `spec.external` instead.
- `spec.state` is `running`, `paused`, or `stopped`. The API server rejects any other value.
- `spec.servicePort` defaults to `8080`. Port `8443` is reserved for the platform's model proxy.
- The serving controller owns one Deployment, Service, ServiceAccount, and NetworkPolicy per `ModelDeployment`, each with the same name. The NetworkPolicy admits only `core-api`.
- `status.phase` is `Pending`, `Ready`, `Failed`, or `NoFit`. The `Ready` condition is the source of truth. The phase is a compatibility projection for the application.

The platform applies serving **policy** to each requested deployment and creates none:

| The platform does                                                                       | Where it lands                               |
| --------------------------------------------------------------------------------------- | -------------------------------------------- |
| Removes Secret environment references from every container                              | `spec.carriedPodTemplate.spec`               |
| Applies platform Pod hardening                                                          | `spec.carriedPodTemplate.spec`               |
| Projects the published trust distribution                                               | `spec.carriedPodTemplate`                    |
| Attaches approved registry pull Secrets                                                 | the controller-owned ServiceAccount          |
| Refuses a template that tried to supply its own trust path, with `VerificationRejected` | the request's outcome, before any credential |

Two properties follow, and both are observable:

- **It is write-free when converged.** The policy pass compares the template before and after, and patches only when something changed.
- **Requesters cannot carry credentials.** A template cannot mount a PersistentVolumeClaim, a Secret, or a ConfigMap, or read one as environment. Pull credentials belong to the controller-owned ServiceAccount.

The platform reports this work as component `modelServing` with reason `ModelServingDeclarative`. The message is `model serving follows requested ModelDeployment resources;` followed by one of these:

- `served model runtimes have no approved external path`, when administrator policy approves no enforcing proxy for model destinations. This is a statement about outbound reachability, not a failure.
- `served model runtime external paths use the approved enforcing proxy`.

## Prerequisites

- The [quickstart](../../quickstart/platform/) platform is Ready in `kamiwaza-examples`.
- At least one `ModelDeployment` exists in the platform namespace. The application creates one when a user deploys a model. To author one directly, use the [local model-serving matrix](../local-serving/) or the [first chat quickstart](../../quickstart/first-chat/).

## Observe what is requested and what is serving

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get modeldeployments.serving.kamiwaza.io \
  -o custom-columns=NAME:.metadata.name,UID:.metadata.uid,DEPLOYMENT_ID:.spec.deploymentId,MODEL:.spec.modelId,ENGINE:.spec.engineName,STATE:.spec.state,PHASE:.status.phase,READY:.status.readyReplicas

kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get kamiwazaplatform kamiwaza \
  -o jsonpath='{range .status.components[?(@.name=="modelServing")]}{.name}{"\t"}{.state}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'
```

An empty list is a complete answer. It means nothing requested a served model. It does not mean serving is broken.

Wait for a running deployment you own to report Ready. Do not wait for a
stopped or paused deployment:

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples wait --for=condition=Ready \
  "modeldeployment/${MODEL_DEPLOYMENT:?Set the lab model name}" --timeout=30m
```

## Read the policy the platform applied

The platform applies hardening to the request itself, not to a copy:

```bash
: "${MODEL_DEPLOYMENT:?Set the model name from the preceding list}"

# Hardened Pod security context on the engine-authored template.
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get modeldeployments.serving.kamiwaza.io "${MODEL_DEPLOYMENT}" \
  -o jsonpath='{.spec.carriedPodTemplate.spec.securityContext}{"\n"}'

# Pull Secrets on the controller-owned ServiceAccount. Only names appear.
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get serviceaccount "${MODEL_DEPLOYMENT}" \
  -o jsonpath='{.imagePullSecrets}{"\n"}'
```

## Verify desired-state recovery

Use only the disposable [first chat fixture](../../quickstart/first-chat/) that you created. In a new shell set `receipt` to the saved First chat file, `EXPECTED_CONTEXT` to the approved context and `INSTALLATION_RECORD` to the original quickstart `installation.json`. Run the first block for any lifecycle action. Skip the deletion block unless deliberately testing recovery. Stop any earlier forward. Verify the parent and the controlling owner of the exact child before deletion:

```bash
set -euo pipefail
NS=kamiwaza-examples
MODEL_DEPLOYMENT=smollm2
client=(kubectl --context "${EXPECTED_CONTEXT:?}" -n "$NS")
model_target() {
  local ns_uid platform_uid
  test "$(kubectl config current-context)" = "$EXPECTED_CONTEXT"
  ns_uid=$("${client[@]}" --request-timeout=15s get namespace "$NS" -o jsonpath='{.metadata.uid}')
  platform_uid=$("${client[@]}" --request-timeout=15s get kamiwazaplatform kamiwaza -o jsonpath='{.metadata.uid}')
  jq -e --arg c "$EXPECTED_CONTEXT" --arg n "$NS" --arg uid "${ns_uid:?}" --arg p "${platform_uid:?}" '
    .context==$c and .namespace==$n and .namespaceUID==$uid and .platformUID==$p' "${INSTALLATION_RECORD:?}" >/dev/null
}
model_target
created=$(<"${receipt:?}")
MODEL_UID=$(jq -er --arg ns "$NS" 'select(.metadata.namespace==$ns and .metadata.name=="smollm2") | .metadata.uid' <<<"$created")
MODEL_ID=$(jq -er .spec.deploymentId <<<"$created")
check_model() {
  "${client[@]}" --request-timeout=15s get modeldeployment "$MODEL_DEPLOYMENT" -o json |
    jq -e --arg uid "${MODEL_UID:?}" --arg id "${MODEL_ID:?}" '
      .metadata.uid == $uid and .spec.deploymentId == $id and
      .spec.modelId == "smollm2-135m-instruct" and (.spec.servicePort // 8080) == 8080'
}
child_uid() {
  "${client[@]}" --request-timeout=15s get deployment "$MODEL_DEPLOYMENT" -o json |
    jq -er --arg uid "$MODEL_UID" 'select(any(.metadata.ownerReferences[]; .controller and .uid == $uid)) | .metadata.uid'
}
check_model
```

For the disruption exercise only, remove the recorded model's child and verify replacement:

```bash
model_target
check_model
OLD_UID=$(child_uid)
jq -n --arg uid "${OLD_UID:?}" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s delete --raw "/apis/apps/v1/namespaces/$NS/deployments/$MODEL_DEPLOYMENT" -f - >/dev/null
# Wait for the old UID to disappear, not for a gap before recreation.
deadline=$((SECONDS + 120))
live=$OLD_UID
while ((SECONDS < deadline)); do
  remaining=$((deadline - SECONDS))
  ((remaining > 0)) || break
  if ! observed=$(timeout "${remaining}s" "${client[@]}" --request-timeout=10s get deployment "$MODEL_DEPLOYMENT" \
    --ignore-not-found -o jsonpath='{.metadata.uid}'); then break; fi
  live=$observed
  if [[ -n $live && $live != "$OLD_UID" ]]; then break; fi
  ((SECONDS + 2 < deadline)) || break
  sleep 2
done
if [[ -z $live || $live == "$OLD_UID" ]]; then
  printf 'Replacement not confirmed: model=%s id=%s original=%s last=%s\n' "$MODEL_UID" "$MODEL_ID" "$OLD_UID" "${live:-absent}" >&2
  exit 1
fi
"${client[@]}" rollout status "deployment/$MODEL_DEPLOYMENT" --timeout=10m
NEW_UID=$(child_uid)
test "$NEW_UID" != "$OLD_UID"
check_model
"${client[@]}" wait --for=condition=Ready "modeldeployment/$MODEL_DEPLOYMENT" --timeout=10m
```

Require the original `ModelDeployment` UID and deployment ID. Repeat the
[first chat request](../../quickstart/first-chat/#3-send-one-request). A `Ready` condition by
itself can predate the deletion.

## Stop a deployment without destroying it

`spec.state` is what the owner wants the deployment to do. `stopped` is not deletion. The Service and the identity stay.

Use the [receipt check](#verify-desired-state-recovery) above to load `created`, `MODEL_UID` and `MODEL_ID`. Never reconstruct these from a live name. Stop if the receipt is missing. Set `EXPECTED_PHASE=Ready`. Use the `check_model` and `wait_running` functions from [local serving setup](../local-serving/#steps) and the `transition` function from [Lifecycle](../local-serving/#lifecycle). Do not repeat creation or run the pause example. The lifecycle `check_model` replaces the simpler recovery check above.

```bash
set -euo pipefail
NS=kamiwaza-examples
EXPECTED_PHASE=Ready
jq -e --arg uid "${MODEL_UID:?}" --arg id "${MODEL_ID:?}" '
  .metadata.uid==$uid and .spec.deploymentId==$id' <<<"${created:?Use the original creation receipt}"
transition stopped running Ready
```

Require the same UID, current `Ready=False` with reason `Stopped` and a current owned Deployment with zero desired and observed replicas. Check the retained Service and its EndpointSlices before you resume:

```bash
check_endpoints() {
  local expected=$1 service_uid
  service_uid=$("${client[@]}" --request-timeout=15s get service "$MODEL_DEPLOYMENT" -o json |
    jq -er --arg uid "$MODEL_UID" 'select(any(.metadata.ownerReferences[]; .controller and .uid == $uid)) | .metadata.uid') || return 1
  "${client[@]}" --request-timeout=15s get endpointslices.discovery.k8s.io \
    -l "kubernetes.io/service-name=$MODEL_DEPLOYMENT" -o json |
    jq -e --arg uid "${service_uid:?}" --arg expected "$expected" '
      all(.items[]; any(.metadata.ownerReferences[]; .controller and .uid == $uid)) and
      (if $expected == "stopped" then
         all(.items[]; (.endpoints | length) == 0)
       else
         any(.items[].endpoints[]?; .conditions.ready == true and .conditions.terminating != true)
       end)'
}
model_target
check_model
check_endpoints stopped
```

Endpoint withdrawal can lag the Deployment. If any endpoint remains, wait for removal and repeat the check. A terminating endpoint is not proof of withdrawal. Only then resume:

```bash
transition running stopped inactive
check_endpoints running
```

Require current `Ready=True` and repeat the [first chat request](../../quickstart/first-chat/#3-send-one-request). A port-forward tests the engine, not route authorization.

Deleting the `ModelDeployment` removes the deployment. That is a separate decision from stopping it. Where the application created the object, the application makes that decision.

## Limits

Core versions differ. Current Core source can project eligible declarations into
inventory. An authorized inference route also depends on the routing provider.
On the exact running build, match `spec.deploymentId` in the authenticated
`/api/serving/deployments` response. Use the approved HTTPS origin for
`POST /runtime/models/{deploymentId}/v1/chat/completions`. Send the same
request as an authorized member and without credentials.

Require a nonempty completion for the member and an explicit denial for the anonymous request. After stop, wait for the authenticated route to return `404`. A timeout or `503` does not prove withdrawal. After resume, require a fresh completion.
