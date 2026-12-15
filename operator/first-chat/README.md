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
created=$(kubectl -n "$NS" create --field-manager=model-owner -k "$lane" -o json)
MODEL_UID=$(jq -er '.metadata.uid | select(length > 0)' <<<"$created")
MODEL_ID=$(jq -er '.spec.deploymentId' <<<"$created")
printf 'Created UID %s, deployment ID %s\n' "$MODEL_UID" "$MODEL_ID"
kubectl -n "$NS" wait --for=condition=Ready modeldeployment/smollm2 --timeout=20m
```

If the object already exists, stop. Do not update or delete it for this run.

The init container verifies the artifact digest before the model starts.

## 3. Send one request

Run this command in its own terminal. Wait until it prints `Forwarding from`.

```bash
kubectl -n kamiwaza-examples port-forward svc/smollm2 18080:8080
```

In a second terminal, check for a non-empty answer:

```bash
curl --fail --silent --show-error --max-time 60 \
  http://127.0.0.1:18080/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"smollm2-135m-instruct","messages":[{"role":"user","content":"Reply with ready"}],"max_tokens":32}' |
  jq -er '.choices[0].message.content | select(type == "string" and test("\\S"))'
```

This checks the model Service directly. It does not test Core routing or
authentication.

## Cleanup

Stop the port-forward. Delete the model only if you created it for this run.

```bash
jq -n --arg uid "${MODEL_UID:?Use only the recorded creation UID}" \
  '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
  kubectl delete --raw '/apis/serving.kamiwaza.io/v1alpha1/namespaces/kamiwaza-examples/modeldeployments/smollm2' -f - >/dev/null
```

If the cluster administrator changed the egress policy for this run, ask that
administrator to restore `OPERATOR_REVISION` from step 1. Check `helm history`
first. Proceed only if this run's egress revision is still the latest deployed
revision and no newer revision exists.

```bash
helm -n kamiwaza-examples-system rollback kamiwaza-platform-operator \
  "${OPERATOR_REVISION:?Set the operator revision from step 1}" --wait
```
