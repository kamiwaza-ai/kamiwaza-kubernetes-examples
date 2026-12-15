# First chat quickstart

> [The CPU manifest passed admission. The first completion is untested.](../../VERIFICATION.md#first-chat)

Run one chat completion on a small CPU model. Use the existing platform and
one `ModelDeployment`. Do not install a second platform.

## Prerequisites

- A Ready [quickstart platform](../quickstart/) in `kamiwaza-examples`.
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
as `OPERATOR_REVISION` for cleanup.

```bash
helm -n kamiwaza-examples-system history kamiwaza-platform-operator --max 1
cd "$(git rev-parse --show-toplevel)/operator/first-chat"
```

Use the installed administrator policy as your starting point. Merge only the required changes into a private site file outside the checkout. Preserve issuance, trust and unrelated policy. The sample `PlatformIssued` mode is for a new policy only. Review the rendered difference and record the deployed revision after upgrading. Use [the sample](../../models/local-serving/operator-values.yaml) to add the approved proxy, trust authority and enforcement evidence. Merge lists instead of replacing them. Set a new policy revision.

Apply the overlay to the existing release. This keeps the quickstart's chart
selection and installed image pins.

```bash
helm upgrade kamiwaza-platform-operator "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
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
Run the commands from `operator/first-chat`.

```bash
lane=.
set -euo pipefail
NS=kamiwaza-examples
created=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$NS" create --field-manager=model-owner -k "$lane" -o json)
MODEL_UID=$(jq -er '.metadata.uid | select(length > 0)' <<<"$created")
MODEL_ID=$(jq -er '.spec.deploymentId' <<<"$created")
printf 'Created UID %s, deployment ID %s\n' "$MODEL_UID" "$MODEL_ID"
kubectl --context "$EXPECTED_CONTEXT" -n "$NS" wait --for=condition=Ready modeldeployment/smollm2 --timeout=20m
```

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
      jq -er --argjson svc "$service" '[.items[] | select(any(.metadata.ownerReferences[]; .kind=="Service" and .uid==$svc.uid)) |
        (.ports[] | select(.name==$svc.port) | .port) as $port | .endpoints[] |
        select(.conditions.ready==true and .targetRef.kind=="Pod") | [.targetRef.name,.targetRef.uid,$port]] |
        unique | select(length==1) | .[0] | @tsv')
    read -r name uid port <<<"$target"
    rs=$("${client[@]}" get pod "${name:?}" -o json | jq -ec --arg uid "${uid:?}" '
      select(.metadata.uid==$uid and .metadata.deletionTimestamp==null) | .metadata.ownerReferences[] | select(.controller and .kind=="ReplicaSet")')
    "${client[@]}" get replicaset "$(jq -er .name <<<"$rs")" -o json |
      jq -e --argjson rs "$rs" --arg owner "$deployment" '.metadata.uid==$rs.uid and any(.metadata.ownerReferences[]; .controller and .uid==$owner)' >/dev/null
    printf '%s\t%s\t%s\t%s\t%s\n' "$name" "$uid" "${port:?}" "$deployment" "$service"
  }
  backend=$(model_backend)
  read -r pod uid port rest <<<"$backend"
  log=$(mktemp)
  kubectl --context "$EXPECTED_CONTEXT" -n "$NS" port-forward --address 127.0.0.1 "pod/$pod" ":$port" >"$log" 2>&1 &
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
    -d '{"model":"smollm2-135m-instruct","messages":[{"role":"user","content":"Reply with ready"}],"max_tokens":32}' |
    jq -er 'select(.model=="smollm2-135m-instruct") | .choices[0].message.content | select(type=="string" and test("\\S"))')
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
helm -n kamiwaza-examples-system rollback kamiwaza-platform-operator \
  "${OPERATOR_REVISION:?Set the operator revision from step 1}" --wait
```
