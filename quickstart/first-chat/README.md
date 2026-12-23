# First chat quickstart

> [The CPU engine answered with verified local weights. The in-cluster proxy download remains untested.](../../VERIFICATION.md#first-chat)

Run one chat completion on a small CPU model. Use the existing platform and
one `ModelDeployment`. Do not install a second platform.

## Prerequisites

- A Ready [quickstart platform](../platform/) in `kamiwaza-examples`.
- A cluster administrator to approve artifact access and update the operator
  release in `kamiwaza-examples-system`.
- Permission to create a `ModelDeployment` and open a port-forward.
- The enforcing proxy, CA, and evidence from the
  [local model-serving example](../../models/local-serving/#prerequisites).
- `curl` and `jq`. No GPU or public ingress is required.

Use the quickstart's Kamiwaza `1.5.0` image inventory for a release install.
Use matching build images when you test `develop`. The CPU model fixture
keeps its own image pinned by digest.

## 1. Approve model artifact access (cluster administrator)

In the shell you used for the platform quickstart, check the latest operator
revision. Stop if its status is not `deployed`. Record that deployed revision
as `OPERATOR_REVISION` for cleanup. Set `MANAGER_RECORD` to the approved `manager.json`. Use an exclusive change window.

```bash
set -euo pipefail
manager_record=${MANAGER_RECORD:?Select manager.json from the original quickstart receipt directory}
jq -e --arg context "${EXPECTED_CONTEXT:?}" 'select(.context==$context and .namespace=="kamiwaza-examples-system" and .release=="kamiwaza-platform-operator")' "$manager_record" >/dev/null
MANAGER_NS_UID=$(jq -er .namespaceUID "$manager_record")
MANAGER_UID=$(jq -er '.deploymentUID | strings | select(length>0)' "$manager_record")
MANAGER_REVISION=$(jq -er .revision "$manager_record")
manager=(helm --kube-context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples-system)
manager_check() {
  test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace kamiwaza-examples-system -o jsonpath='{.metadata.uid}')" = "${MANAGER_NS_UID:?}"
  test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kamiwaza-examples-system get deployment kamiwaza-platform-operator -o jsonpath='{.metadata.uid}')" = "${MANAGER_UID:?}"
  "${manager[@]}" history kamiwaza-platform-operator --max 1 -o json |
    jq -e --arg rev "${1:?}" 'length==1 and (.[0].revision|tostring)==$rev and .[0].status=="deployed"' >/dev/null
}
manager_check "$MANAGER_REVISION"
OPERATOR_REVISION=$MANAGER_REVISION
# In a fresh shell set private_examples to the absolute path printed during preparation.
[[ ${private_examples:?Set the private extraction root} == /* ]] || exit 1
cd "$private_examples/quickstart/first-chat" || exit 1
```

Use the installed administrator policy as your starting point. Merge only the required changes into a private site file outside the checkout. Preserve issuance, trust and unrelated policy. The sample `PlatformIssued` mode is for a new policy only. Review the rendered difference and record the deployed revision after upgrading as `EGRESS_REVISION`; the cleanup step requires it. Use [the sample](../../models/local-serving/operator-values.yaml) to add the approved proxy, trust authority and enforcement evidence. Merge lists instead of replacing them. Set a new policy revision.

Apply the overlay to the existing release. This keeps the quickstart's chart
selection and installed image pins.

```bash
manager_check "$OPERATOR_REVISION"
"${manager[@]}" upgrade kamiwaza-platform-operator "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples-system \
  --reuse-values \
  --values "${MODEL_EGRESS_VALUES:?Set the reviewed site file}" \
  --rollback-on-failure \
  --timeout=10m
```

Record the new deployed revision from `helm history` before handing off to
the model owner. Use it to check for intervening changes during cleanup.

## 2. Deploy the CPU model

Proceed after the cluster administrator completes step 1 successfully.
Run the commands from `quickstart/first-chat`. Set `INSTALLATION_RECORD` to the original quickstart `installation.json` and `EXPECTED_CONTEXT` to its approved context.

```bash
lane=.
set -euo pipefail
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
umask 077
receipt=$(mktemp)
printf 'Private creation receipt: %s\n' "$receipt"
"${client[@]}" --request-timeout=15s create --field-manager=model-owner -k "$lane" -o json >"$receipt"
created=$(<"$receipt")
MODEL_UID=$(jq -er '.metadata.uid | select(length > 0)' <<<"$created")
MODEL_ID=$(jq -er '.spec.deploymentId' <<<"$created")
printf 'Created UID %s, deployment ID %s\n' "$MODEL_UID" "$MODEL_ID"
kubectl --context "$EXPECTED_CONTEXT" -n "$NS" wait --for=condition=Ready modeldeployment/smollm2 --timeout=20m
```

Save the private file even if the wait fails. In a new shell, set `receipt` to the printed path and use the [receipt check](../../models/declarative-serving/#verify-desired-state-recovery) before resuming. Do not repeat creation.

If the object already exists, stop. Do not update or delete it for this run.

The init container verifies the artifact digest before the model starts.

## 3. Send one request

Stay in the model creation shell. Do not reuse another terminal's forward. This checks a single ready backend of the recorded Service and Deployment. Stop if the model, selected Pod or its controller chain changes.

```bash
(
  set -euo pipefail
  umask 077
  shopt -s inherit_errexit
  client=(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$NS")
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
  answer=$(curl -q --noproxy '*' --fail --silent --show-error --max-time 60 \
    "http://127.0.0.1:$local_port/v1/chat/completions" -H 'Content-Type: application/json' \
    -d '{"model":"smollm2-135m-instruct","messages":[{"role":"user","content":"Reply with exactly one word: ready."}],"temperature":0,"max_tokens":128}' |
    jq -er 'select(.model=="smollm2-135m-instruct" and .choices[0].finish_reason=="stop") | .choices[0].message.content | select(type=="string" and test("\\S"))')
  kill -0 "$forward"
  current=$(model_backend)
  test "$current" = "$backend"
  printf '%s\n' "$answer"
)
```

This checks a verified Service backend directly, not Core routing or authentication.

## Cleanup

The subshell closes its forward. Delete the model only if you created it for this run.

```bash
jq -n --arg uid "${MODEL_UID:?Use only the recorded creation UID}" \
  '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s delete --raw '/apis/serving.kamiwaza.io/v1alpha1/namespaces/kamiwaza-examples/modeldeployments/smollm2' -f - >/dev/null
```

If the cluster administrator changed the egress policy for this run, ask that
administrator to restore `OPERATOR_REVISION` from step 1. Check `helm history`
first. Proceed only if this run's egress revision is still the latest deployed
revision and no newer revision exists.

```bash
manager_check "${EGRESS_REVISION:?Use the deployed revision recorded after this exercise upgrade}"
"${manager[@]}" rollback kamiwaza-platform-operator \
  "${OPERATOR_REVISION:?Set the operator revision from step 1}" --wait
```
