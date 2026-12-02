# Hosted model providers

## Purpose

Declare a model that Bedrock, Azure AI, Google Vertex, OpenRouter, or an OpenAI-compatible endpoint serves. One `ModelDeployment` contract covers every provider. The cluster runs no Pod, PVC, or accelerator request for a hosted model.

## Contract

- `ModelDeployment` is `serving.kamiwaza.io/v1alpha1`. A hosted model sets `spec.external` and never `spec.engineName` or `spec.carriedPodTemplate`.
- `spec.deploymentId` is a UUID. It is immutable.
- `spec.external.provider` is one of `bedrock`, `azure_ai`, `google_vertex`, `openrouter`, `openai_compatible`.
- The API server enforces the provider addressing:

  | Provider            | Required fields                          |
  | ------------------- | ---------------------------------------- |
  | `bedrock`           | `region`                                 |
  | `azure_ai`          | `endpointURL` (`https://`), `deployment` |
  | `google_vertex`     | `project`, `location`                    |
  | `openrouter`        | none                                     |
  | `openai_compatible` | `endpointURL` (`https://`)               |

- `spec.external.credentialSecretRef` names a Secret in the same namespace. The key defaults to `credential`.
- The operator checks only that the Secret key exists. It does not call the provider. Then it reports `Ready=True`, reason `HostedByProvider`, and `status.phase: Ready`.
- `spec.state: paused` or `stopped` reports the model as not offered. Nothing is scaled, because nothing runs.

## Provider lanes

| Directory                     | `provider`          | Secret                                        |
| ----------------------------- | ------------------- | --------------------------------------------- |
| `providers/bedrock`           | `bedrock`           | `model-provider-bedrock/credential`           |
| `providers/azure-ai`          | `azure_ai`          | `model-provider-azure/credential`             |
| `providers/google-vertex`     | `google_vertex`     | `model-provider-vertex/credential`            |
| `providers/openrouter`        | `openrouter`        | `model-provider-openrouter/credential`        |
| `providers/openai-compatible` | `openai_compatible` | `model-provider-openai-compatible/credential` |

Replace the placeholder model, project, deployment, and endpoint values before you apply a lane.

## Prerequisites

- The [shared operator quickstart](../../operator/quickstart/) is installed.
- The provider credential. Create the Secret outside Git. Do not commit it.

## Steps

1. Record the current operator release revision. You use it to revert.

   ```bash
   helm -n kamiwaza-examples-system history kamiwaza-platform-operator --max 1
   ```

2. Create the namespace. The operator release writes its Role into it, so it must exist first.

   ```bash
   kubectl create namespace kw-hosted-models
   kubectl label namespace kw-hosted-models pod-security.kubernetes.io/enforce=restricted
   ```

3. Merge the fragment into the operator release. This step changes the shared install.

   Helm replaces lists. Set `manager.watchNamespaces` and `adminPolicy.allowedTargetNamespaces` to the union of the values the release already has (at least `kamiwaza-examples`) and `kw-hosted-models`. When you merge several scenario fragments, union these two lists across all of them.

   ```bash
   helm upgrade kamiwaza-platform-operator <operator-chart> -n kamiwaza-examples-system \
     --reuse-values -f operator-values.yaml
   ```

4. Apply one lane without its Secret, and see that the operator waits.

   ```bash
   kubectl diff --server-side --field-manager=model-owner -k providers/openrouter
   kubectl apply --server-side --field-manager=model-owner -k providers/openrouter
   kubectl -n kw-hosted-models get modeldeployment hosted-model \
     -o jsonpath='{.status.conditions[?(@.type=="Ready")].reason}{"\n"}'
   ```

   Expected: `ProviderCredentialPending`.

5. Create the Secret, then wait for Ready.

   ```bash
   kubectl -n kw-hosted-models create secret generic model-provider-openrouter \
     --from-file=credential=/path/to/openrouter-key
   kubectl -n kw-hosted-models wait --for=condition=Ready modeldeployment/hosted-model --timeout=2m
   ```

## Verification

```bash
kubectl -n kw-hosted-models get modeldeployment hosted-model \
  -o jsonpath='{.status.phase}{"\t"}{.status.conditions[?(@.type=="Ready")].reason}{"\t"}{.status.conditions[?(@.type=="Ready")].message}{"\n"}'
kubectl -n kw-hosted-models get deploy,svc,pvc,pod
```

Expected: `Ready`, `HostedByProvider`, and `model <modelId> is served by <provider>`. The second command returns no resources.

Negative checks. The API server must refuse each one:

```bash
kubectl kustomize providers/bedrock | sed '/region:/d' \
  | kubectl apply --dry-run=server -f -   # bedrock requires external.region
kubectl kustomize providers/openrouter \
  | sed 's/deploymentId: .*/deploymentId: hosted-model/' \
  | kubectl apply --dry-run=server -f -   # deploymentId must be a UUID
```

## Cleanup

```bash
kubectl -n kw-hosted-models delete modeldeployment hosted-model
kubectl -n kw-hosted-models delete secret model-provider-openrouter
helm rollback kamiwaza-platform-operator <revision-from-step-1> -n kamiwaza-examples-system
kubectl delete namespace kw-hosted-models
```

Deletion removes only cluster state. The provider account and its remote deployments stay.

## Limits

- `Ready` proves that the credential Secret key exists. It does not prove that the provider accepts the credential or serves the model.
- A declaratively applied `ModelDeployment` does not appear in the Kamiwaza model inventory or the inference API. Only models that Core creates appear there. No end-to-end inference check is possible from this scenario.
