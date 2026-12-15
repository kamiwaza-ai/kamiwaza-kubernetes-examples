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

Copy the shared overlay:

```bash
cp ../../models/local-serving/operator-values.yaml model-egress.local.yaml
```

Set the proxy URL, trust authority, and evidence to match your site.
Use a new `adminPolicy.revision` if that revision already exists.
Helm replaces lists. Keep any existing trust authorities, destinations, and
proxies you still need in the respective lists.

Apply the overlay to the existing release. This keeps the quickstart's chart
selection and installed image pins.

```bash
helm upgrade kamiwaza-platform-operator "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples-system \
  --reuse-values \
  --values model-egress.local.yaml \
  --rollback-on-failure \
  --timeout=10m
```

Record the new deployed revision from `helm history` before handing off to
the model owner. Use it to check for intervening changes during cleanup.

## 2. Deploy the CPU model

Proceed after the cluster administrator completes step 1 successfully.
Run the commands from `operator/first-chat`.

```bash
kubectl create --field-manager=model-owner -k . &&
  kubectl -n kamiwaza-examples wait --for=condition=Ready modeldeployment/smollm2 --timeout=20m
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
  jq -er '.choices[0].message.content | select(type == "string" and length > 0)'
```

This checks the model Service directly. It does not test Core routing or
authentication.

## Cleanup

Stop the port-forward. Delete the model only if you created it for this run.

```bash
kubectl -n kamiwaza-examples delete modeldeployment/smollm2
```

If the cluster administrator changed the egress policy for this run, ask that
administrator to restore `OPERATOR_REVISION` from step 1. Check `helm history`
first. Proceed only if this run's egress revision is still the latest deployed
revision and no newer revision exists.

```bash
helm -n kamiwaza-examples-system rollback kamiwaza-platform-operator \
  "${OPERATOR_REVISION:?Set the operator revision from step 1}" --wait
```
