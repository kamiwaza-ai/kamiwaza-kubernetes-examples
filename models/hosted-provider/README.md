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

Use an exclusive change window and the original `installation.json` from quickstart. A missing namespace or platform UID requires administrator reconciliation, not discovery from a new installation.

```bash
set -euo pipefail
umask 077
NS=kamiwaza-examples
LANE=providers/openrouter
CREDENTIAL_SECRET=model-provider-openrouter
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
"${client[@]}" wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=5m
```

Stop if `hosted-model` or the credential Secret already exists. The first check requires an absent credential. Do not change an existing model to reproduce it.

```bash
model_target
present=$("${client[@]}" --request-timeout=15s get secret "$CREDENTIAL_SECRET" --ignore-not-found -o name)
test -z "$present"
receipt=$(mktemp -d)
printf 'Private creation receipts: %s\n' "$receipt"
"${client[@]}" --request-timeout=30s create --field-manager=model-owner -k "$LANE" -o jsonpath='{.metadata.uid}' >"$receipt/model"
"${client[@]}" wait --timeout=2m \
  --for=jsonpath='{.status.conditions[?(@.type=="Ready")].reason}'=ProviderCredentialPending \
  modeldeployment/hosted-model
```

Then create the Secret and wait:

```bash
model_target
model_uid=$(<"$receipt/model")
check_model() {
  "${client[@]}" --request-timeout=15s get modeldeployment hosted-model -o json |
    jq -e --arg uid "${model_uid:?}" --arg name "$CREDENTIAL_SECRET" --arg reason "$1" '
      .metadata.generation as $g | .metadata.uid==$uid and .metadata.deletionTimestamp==null and
      .spec.external.credentialSecretRef=={name:$name,key:"credential"} and
      any(.status.conditions[]; .type=="Ready" and .reason==$reason and .observedGeneration==$g)'
}
check_model ProviderCredentialPending
"${client[@]}" --request-timeout=30s create secret generic "$CREDENTIAL_SECRET" \
  --from-file=credential="${PROVIDER_CREDENTIAL_FILE:?Set the approved credential file}" \
  -o jsonpath='{.metadata.uid}' >"$receipt/secret"
"${client[@]}" wait --for=condition=Ready modeldeployment/hosted-model --timeout=2m
check_model HostedByProvider
```

Require `HostedByProvider`. The controller checks the Secret key, not the provider. It creates no model-serving Pod or Service for a hosted model. Do not expect an empty workload list in a platform namespace.

Current Core source can project eligible declarative deployments. Check the selected Core build and serving configuration before expecting inventory or inference. To qualify runtime behavior, verify one authorized completion, authorization denial, and withdrawal through that build. This example does not call a hosted provider.

Recheck `model_target`. Remove only the `ModelDeployment` and Secret created for this run, using UID delete preconditions from `$receipt/model` and `$receipt/secret` respectively. On an unknown result, stop for reconciliation. Do not delete the platform namespace or remote provider deployment.
