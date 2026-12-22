# Local model-serving matrix

> [The CPU engine served verified local weights. Both GPU requests hit capacity limits.](../../VERIFICATION.md#local-serving)

## Purpose

Serve one pinned SmolLM2 artifact through one `ModelDeployment` on CPU, NVIDIA, or AMD hardware. The tenant declares the model identity, the engine-authored Pod template, and the accelerator demand. Administrator policy owns outbound access. Kube-scheduler and the administrator-installed device plugins own placement and allocation.

## Contract

- `ModelDeployment` is `serving.kamiwaza.io/v1alpha1`. A served model sets `spec.engineName` and `spec.carriedPodTemplate`, and never `spec.external`.
- `spec.deploymentId` is a UUID. It is immutable.
- `spec.state` is `running`, `paused`, or `stopped`.
- `spec.gpuCount` and `spec.requiredVendor` (`nvidia` or `amd`) make the operator add the device request (`nvidia.com/gpu` or `amd.com/gpu`) to the first container.
- The operator owns the Deployment, Service, ServiceAccount, and NetworkPolicy. It hardens the Pod and refuses a template with host access, added capabilities, Secret or ConfigMap environment, pull Secrets, or any volume other than `emptyDir` and `downwardAPI`.
- The operator does not download artifacts. The template fetches the artifact into an `emptyDir` and verifies its SHA-256.
- The model lives in the platform namespace `kamiwaza-examples`. Only there does the platform project the authenticated model proxy and the trust bundle.
- `status.phase` is `Pending`, `Ready`, `Failed`, or `NoFit`. The `Ready` condition is the source of truth.

## Prerequisites

- A Ready `KamiwazaPlatform` in namespace `kamiwaza-examples`, installed by the [shared operator quickstart](../../operator/quickstart/).
- An administrator-owned HTTPS egress proxy that enforces destination policy. The fragment names it `https://model-egress-proxy.egress-proxy.svc.cluster.local:3128`. Change the URL to your proxy. The proxy must admit `huggingface.co` and the CDN host that the download redirects to. Add that host to `hosts` in the fragment if it is not in the list.
- ConfigMap `model-egress-proxy-ca` (key `ca.crt`) in the operator namespace. It holds the CA that signs the proxy certificate.
- ConfigMap `model-egress-proxy-evidence` (key `conformance.json`) in the operator namespace. It holds the proof that the proxy enforces destination policy.
- For the `nvidia` lane: the NVIDIA device plugin and a free `nvidia.com/gpu`.
- For the `amd` lane: the AMD device plugin and a free `amd.com/gpu`. The Pod runs as UID 65532, so the device plugin must give non-root access to the devices.

Served-model Pods in `kamiwaza-examples` have no direct external egress. Without the proxy, the `pull-model` init container fails.

## Files

| Path                   | Purpose                                                             |
| ---------------------- | ------------------------------------------------------------------- |
| `operator-values.yaml` | Operator chart additions: one authority, one destination, one proxy |
| `base/`                | The CPU `ModelDeployment`                                           |
| `cpu/`                 | CPU lane                                                            |
| `nvidia/`              | NVIDIA lane: CUDA image, `gpuCount: 1`, full GPU offload            |
| `amd/`                 | AMD lane: ROCm image, `gpuCount: 1`, full GPU offload               |
| `lifecycle/paused`     | Same model with `state: paused`                                     |
| `lifecycle/stopped`    | Same model with `state: stopped`                                    |

## Steps

1. Use the [first chat policy procedure](../../operator/first-chat/#1-approve-model-artifact-access-cluster-administrator) in the selected environment. Preserve the installed issuer and lists. Record the previous revision and the deployed revision for this run. Return to `models/local-serving`.
2. Select `cpu`, `nvidia` or `amd`. Use a fresh shell. Set `EXPECTED_CONTEXT` and `INSTALLATION_RECORD` to the approved context and original quickstart `installation.json`. Stop on missing identities. All three lanes and First chat share the same name and deployment ID. If creation fails, stop. Never adopt, change or delete an existing model.

```bash
lane=cpu
EXPECTED_PHASE=Ready  # Use NoFit instead only for an intentional GPU capacity refusal.
set -euo pipefail
umask 077
receipt=$(mktemp)
printf 'Private creation receipt: %s\n' "$receipt"
NS=kamiwaza-examples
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
"${client[@]}" --request-timeout=30s create --field-manager=model-owner -k "$lane" -o json >"$receipt"
created=$(<"$receipt")
MODEL_UID=$(jq -er '.metadata.uid | select(length > 0)' <<<"$created")
MODEL_ID=$(jq -er '.spec.deploymentId' <<<"$created")
printf 'Created UID %s, deployment ID %s\n' "$MODEL_UID" "$MODEL_ID"
check_model() {
  "${client[@]}" --request-timeout=10s get modeldeployment smollm2 -o json |
    jq -e --argjson original "$created" --arg state "$1" --arg phase "$2" '
      def lane: [.metadata.uid, .spec.deploymentId, .spec.modelId, .spec.gpuCount, .spec.requiredVendor,
        [.spec.carriedPodTemplate.spec.containers[] | select(.name=="server").image]];
      select(lane == ($original | lane) and .spec.state == $state and
        .status.observedGeneration == .metadata.generation and
        (if $phase == "NoFit" then .status.phase == "NoFit" and .status.noFit.reason == "insufficient_capacity"
         elif $phase == "Ready" then .metadata.generation as $g | .status.phase == "Ready" and
           any(.status.conditions[]; .type=="Ready" and .status=="True" and .observedGeneration==$g)
         else .metadata.generation as $generation | any(.status.conditions[];
             .type=="Ready" and .status=="False" and .observedGeneration==$generation and
             .reason==(if $state=="paused" then "Paused" else "Stopped" end)) end))'
}
wait_running() {
  local deadline=$((SECONDS + 1200))
  until check_model running "${EXPECTED_PHASE:?}" >/dev/null; do
    (( SECONDS < deadline )) || return 1
    sleep 5
  done
}
wait_running
```

For `NoFit`, skip inference and proceed to Lifecycle. If a wait fails, inspect placement. Recover `MODEL_UID` for cleanup with `MODEL_UID=$(jq -er .metadata.uid "$receipt")` using the printed private receipt path, not the live name. Do not run inference without a current Ready condition.

## Verification

```bash
printf 'Checking serving state. Keep %s on failure.\n' "${receipt:?}"
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get modeldeployment smollm2 \
  -o jsonpath='{.status.phase}{"\t"}{.status.conditions[?(@.type=="Ready")].reason}{"\t"}{.status.endpoint}{"\n"}'
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get deploy,svc,networkpolicy smollm2
timeout -k 5s 30s kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples logs deploy/smollm2 -c pull-model || {
  echo "Model log incomplete. Preserve $receipt" >&2; exit 1
}
```

Expected: `Ready`, reason `KubernetesWorkloadReady`, and an endpoint on the Service. The init log ends with `OK`.

Stay in the original shell. Resolve the recorded model's owned Ready Pod and open an ephemeral loopback forward to that Pod. Require a complete stream and the same owned backend after the request. A changed backend or lane invalidates the result.

```bash
(
  set -euo pipefail
  umask 077
  shopt -s inherit_errexit
  client=(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$NS")
  model_target
  check_model running Ready >/dev/null
  model_backend() {
    local service deployment target name uid rs
    "${client[@]}" get modeldeployment smollm2 -o json |
      jq -e --arg uid "${MODEL_UID:?}" --arg id "${MODEL_ID:?}" '
        .metadata.generation as $g | .metadata.uid==$uid and .spec.deploymentId==$id and
        .metadata.deletionTimestamp==null and any(.status.conditions[]; .type=="Ready" and .status=="True" and .observedGeneration==$g)' >/dev/null
    service=$("${client[@]}" get service smollm2 -o json |
      jq -ec --arg uid "$MODEL_UID" 'select(any(.metadata.ownerReferences[]; .controller and .uid==$uid)) |
        {uid:.metadata.uid,port:(.spec.ports[] | select(.port==8080) | .name)}')
    deployment=$("${client[@]}" get deployment smollm2 -o json |
      jq -er --arg uid "$MODEL_UID" 'select(any(.metadata.ownerReferences[]; .controller and .uid==$uid)) | .metadata.uid')
    target=$("${client[@]}" get endpointslices -l kubernetes.io/service-name=smollm2 -o json |
      jq -L ../../networking -ec --arg ns "$NS" --argjson svc "$service" --argjson receipt "$created" '
        include "endpoints"; select($receipt.spec.servicePort==8080 and
          any($receipt.spec.carriedPodTemplate.spec.containers[]; .name=="server" and
            any(.ports[]; .containerPort==8080 and (.protocol // "TCP")=="TCP"))) |
        ready_targets($svc.uid; $ns; $svc.port; 8080) | select((map(.uid)|unique|length)==1)')
    read -r name uid port < <(jq -er '.[0] | [.name,.uid,.port] | @tsv' <<<"$target")
    rs=$("${client[@]}" get pod "${name:?}" -o json | jq -L ../../networking -ec --argjson targets "$target" --arg uid "${uid:?}" --argjson receipt "$created" '
      include "endpoints";
      def server: [.containers[] | select(.name=="server")] | select(length==1) | .[0];
      def devices: (. // {}) | with_entries(select(.key=="amd.com/gpu" or .key=="nvidia.com/gpu")) | map_values(tostring);
      ($receipt.spec.carriedPodTemplate.spec | server) as $expected |
      ($receipt.spec.gpuCount // 0) as $count |
      (if $count==0 then {} elif ($receipt.spec.requiredVendor | IN("amd","nvidia")) then
        {($receipt.spec.requiredVendor+".com/gpu"):($count|tostring)} else error("unknown GPU lane") end) as $devices |
      (.spec | server) as $server |
      . as $pod | select(all($targets[]; matches_pod($pod)) and
        any(.spec.containers[]; .name=="server" and any(.ports[]; .containerPort==8080 and (.protocol // "TCP")=="TCP"))) |
      select(.metadata.uid==$uid and .metadata.deletionTimestamp==null and $server.image==$expected.image and
        any(.status.conditions[]?; .type=="Ready" and .status=="True") and
        ($server.resources.limits|devices)==$devices and ($server.resources.requests|devices)==$devices) |
      .metadata.ownerReferences[] | select(.controller and .kind=="ReplicaSet")')
    "${client[@]}" get replicaset "$(jq -er .name <<<"$rs")" -o json |
      jq -e --argjson rs "$rs" --arg owner "$deployment" '.metadata.uid==$rs.uid and any(.metadata.ownerReferences[]; .controller and .uid==$owner)' >/dev/null
    printf '%s\t%s\t%s\t%s\t%s\n' "$name" "$uid" "${port:?}" "$deployment" "$service"
  }
  backend=$(model_backend)
  read -r pod uid port rest <<<"$backend"
  log=$(mktemp)
  command kubectl --context "$EXPECTED_CONTEXT" -n "$NS" port-forward --address 127.0.0.1 "pod/$pod" ":$port" >"$log" 2>&1 &
  forward=$!
  trap 'kill "$forward" 2>/dev/null || :; wait "$forward" || :; rm -f "$log"' EXIT
  for attempt in {1..50}; do
    kill -0 "$forward"
    local_port=$(sed -nE 's/^Forwarding from 127\.0\.0\.1:([0-9]+) -> .*/\1/p' "$log")
    if [[ $local_port =~ ^[0-9]+$ ]]; then break; fi
    sleep 0.2
  done
  [[ $local_port =~ ^[0-9]+$ ]]
  current=$(model_backend)
  test "$current" = "$backend"
  curl -q --noproxy '*' --fail --silent --show-error --connect-timeout 5 --max-time 90 \
    "http://127.0.0.1:$local_port/v1/chat/completions" -H 'Content-Type: application/json' \
    -d '{"model":"smollm2-135m-instruct","messages":[{"role":"user","content":"Reply with exactly one word: ready."}],"temperature":0,"max_tokens":128,"stream":true}' |
    jq -Rse 'split("\n") | map(sub("\r$"; "") | select(startswith("data: ")) | .[6:]) |
      .[-1] == "[DONE]" and (.[0:-1] | map(fromjson) |
        all(.[]; .model == "smollm2-135m-instruct") and
        any(.[]; .choices[0].delta.content | strings | test("\\S")) and
        .[-1].choices[0].finish_reason == "stop")'

  kill -0 "$forward"
  current=$(model_backend)
  test "$current" = "$backend"
  check_model running Ready >/dev/null
)
```

The check compares the named `server` container on the receiving Pod with the creation receipt before and after streaming. It verifies image and GPU requests and limits, not device utilization. Measure utilization with the site’s device telemetry.

If no device is free, `status.phase` is `NoFit` and `status.noFit.reason` is `insufficient_capacity`. The operator does not fall back to CPU.

## Lifecycle

Change only the state of the model created above. Verify the lane and server image against the receipt. Use the reconciled resource version for each patch so controller-added trust settings are preserved. On conflict, inspect the change before retrying.

```bash
transition() {
  local state=$1 generation current patch
  model_target
  current=$(check_model "$2" "$3")
  patch=$(jq -cn --arg uid "${MODEL_UID:?}" --arg next "$state" \
    --arg rv "$(jq -er .metadata.resourceVersion <<<"$current")" '
      [{op:"test",path:"/metadata/uid",value:$uid},
       {op:"test",path:"/metadata/resourceVersion",value:$rv},
       {op:"replace",path:"/spec/state",value:$next}]')
  generation=$("${client[@]}" --request-timeout=15s patch modeldeployment smollm2 --type=json -p "$patch" -o jsonpath='{.metadata.generation}')
  "${client[@]}" wait modeldeployment/smollm2 --timeout=5m \
    --for="jsonpath={.status.observedGeneration}=$generation"
  if [[ $state == running ]]; then
    wait_running
  else
    local deadline=$((SECONDS + 300)) child
    while :; do
      child=$("${client[@]}" get deployment/smollm2 --request-timeout=10s -o json)
      jq -e --arg uid "$MODEL_UID" 'any(.metadata.ownerReferences[]; .controller and .uid==$uid)' <<<"$child" >/dev/null
      if jq -e '.status.observedGeneration==.metadata.generation and .spec.replicas==0 and
        (.status.replicas // 0)==0 and (.status.readyReplicas // 0)==0' <<<"$child" >/dev/null; then
        break
      fi
      if ((SECONDS >= deadline)); then echo 'Scale-down timed out' >&2; return 1; fi
      sleep 2
    done
    check_model "$state" inactive >/dev/null
  fi
}
transition paused running "$EXPECTED_PHASE"
transition running paused inactive
```

For `Ready`, repeat inference before continuing. For `NoFit`, check the capacity reason. Then stop the model separately:

```bash
transition stopped running "$EXPECTED_PHASE"
```

The Service remains while stopped. The `lifecycle/` overlays are CPU render examples, not patches for a live GPU lane.

## Cleanup

Use the creation UID, never a UID read from a replacement. A conflict means stop.

```bash
model_target
jq -n --arg uid "${MODEL_UID:?Use only the recorded creation UID}" \
  '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s delete --raw '/apis/serving.kamiwaza.io/v1alpha1/namespaces/kamiwaza-examples/modeldeployments/smollm2' -f - >/dev/null
```

Follow [first chat cleanup](../../operator/first-chat/#cleanup) for the operator policy only. If the run's revision is no longer current, have the administrator remove only unused example entries from the current values. Never roll back another change.

The operator deletes its children with the `ModelDeployment`. The artifact is in an `emptyDir`, so no data remains.

## Limits

- Core projection depends on the running build. Verify [inventory, authorized routing, denial and withdrawal](../../operator/model-serving/#limits) separately.
- A served model outside the platform namespace does not become Ready when the platform protects the Core-to-model hop.
