# Hosted model providers

Declare one hosted `ModelDeployment` on a disposable platform. The model and its credential Secret belong in the namespace of the `KamiwazaPlatform` that serves it. Extra watch scope alone does not provide that authority.

**Verification:** All five variants reported `ProviderCredentialPending` with no serving workload when the Secret was absent. An earlier lab observed `HostedByProvider` for OpenRouter with a test value. Neither [check](../../VERIFICATION.md#hosted-providers) called a provider.

## Choose one variant

| Directory                     | Required provider input       | Secret name                        |
| ----------------------------- | ----------------------------- | ---------------------------------- |
| `providers/bedrock`           | Region                        | `model-provider-bedrock`           |
| `providers/azure-ai`          | HTTPS endpoint and deployment | `model-provider-azure`             |
| `providers/google-vertex`     | Project and location          | `model-provider-vertex`            |
| `providers/openrouter`        | Model ID                      | `model-provider-openrouter`        |
| `providers/openai-compatible` | HTTPS endpoint and model ID   | `model-provider-openai-compatible` |

Keep each credential outside Git. Replace provider placeholders before you apply a lane. Use only one lane because each declares the same model name and deployment ID.

## Prove credential gating

From this directory, choose the lane and set its Secret name. These commands use OpenRouter with a [quickstart platform](../../operator/quickstart/) in `kamiwaza-examples`. If the platform uses a different namespace, edit the base `ModelDeployment` and use that namespace consistently. Do not create another Namespace or upgrade the operator.

```bash
NS=kamiwaza-examples
LANE=providers/openrouter
CREDENTIAL_SECRET=model-provider-openrouter
kubectl -n "$NS" wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=5m
```

Stop if `hosted-model` or the credential Secret already exists. The first check requires an absent credential. Do not change an existing model to reproduce it.

```bash
kubectl create --field-manager=model-owner -k "$LANE" &&
  kubectl -n "$NS" wait --timeout=2m \
    --for=jsonpath='{.status.conditions[?(@.type=="Ready")].reason}'=ProviderCredentialPending \
    modeldeployment/hosted-model
```

Then create the Secret and wait:

```bash
kubectl -n "$NS" create secret generic "$CREDENTIAL_SECRET" \
  --from-file=credential="${PROVIDER_CREDENTIAL_FILE:?Set the approved credential file}"
kubectl -n "$NS" wait --for=condition=Ready modeldeployment/hosted-model --timeout=2m
kubectl -n "$NS" get modeldeployment hosted-model \
  -o jsonpath='{.status.conditions[?(@.type=="Ready")].reason}{"\n"}'
```

Require `HostedByProvider`. The controller checks the Secret key, not the provider. It creates no model-serving Pod or Service for a hosted model. Do not expect an empty workload list in a platform namespace.

Current Core source can project eligible declarative deployments. Check the selected Core build and serving configuration before expecting inventory or inference. To qualify runtime behavior, verify one authorized completion, authorization denial, and withdrawal through that build. This example does not call a hosted provider.

Delete only the `ModelDeployment` and Secret created for this run. Do not delete the platform namespace or remote provider deployment.
