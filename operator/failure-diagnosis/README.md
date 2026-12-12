# Condition-driven failure diagnosis

> See [verification status](../../VERIFICATION.md) for observed results and unverified steps.

## Purpose

Introduce one declarative fault at a time on an installed platform. Diagnose it from API validation, `KamiwazaPlatform` conditions and components, `ModelDeployment` conditions and phase, owned children, and then Kubernetes Events and workload logs. Repair the desired state, then confirm that the fault clears.

**Tags:** #operator #troubleshooting #conditions #model-serving

## Grounded design

Diagnosis starts with custom-resource status, not with logs. The operator copies the reason Kubernetes or the Gateway implementation published, so you see `ErrImagePull`, `Unschedulable`, or `NoMatchingListenerHostname` in operator status without a translation.

- `KamiwazaPlatform` (`platform.kamiwaza.ai/v1alpha1`) reports the `Ready`, `Progressing`, `Blocked`, `PrerequisitesReady`, and `UpgradePreflightReady` conditions, one `status.components[]` entry for each component with `state` and `reason`, and `status.capabilities[]`.
- `ModelDeployment` (`serving.kamiwaza.io/v1alpha1`) reports a `Ready` condition and a derived `status.phase`: `Ready`, `Pending`, `Failed`, or `NoFit`. The `Ready` condition is the source of truth. The phase exists for Core, which waits on it (ADR-0064).
- Neither resource has a `retryClass` status field. A condition reason and its observed recovery tell you whether a fault is transient or terminal.

## Prerequisites

- A platform installed through Helm, as in the [operator quickstart](../quickstart/), with `KamiwazaPlatform` reporting `Ready=True`.
- `kubectl` access to the platform namespace with create and delete on `modeldeployments.serving.kamiwaza.io` and `secrets`.
- For the platform cases only: Helm access to the platform release and the operator release, and write access to the administrator Gateway. Run the platform cases only on a disposable installation or with explicit approval. They make the shared platform not Ready until you repair them.
- No GPU, external identity provider, or provider account is necessary. The cases use deliberately absent resources.

Set the inputs once:

```bash
export NS=kamiwaza                      # namespace of the KamiwazaPlatform
export PLATFORM=kamiwaza                # metadata.name of the KamiwazaPlatform
export PLATFORM_RELEASE=kamiwaza        # Helm release of the kamiwaza-platform chart
export OPERATOR_NS=kamiwaza-system      # namespace of the operator release
export OPERATOR_RELEASE=kamiwaza-platform-operator
export GATEWAY=kamiwaza-gateway         # Gateway named by adminPolicy.routing.gatewayRef
kubectl -n "${NS}" get kamiwazaplatform "${PLATFORM}"
```

Run each case from this directory. Repair and clean up each case before you start the next one.

## Observation order

Run these commands for every case, in this order:

```bash
# 1. Platform conditions and components.
kubectl -n "${NS}" get kamiwazaplatform "${PLATFORM}" \
  -o jsonpath='{range .status.conditions[*]}{.type}{"\t"}{.status}{"\t"}{.reason}{"\t"}{.observedGeneration}{"\n"}{end}'
kubectl -n "${NS}" get kamiwazaplatform "${PLATFORM}" \
  -o jsonpath='{range .status.components[*]}{.name}{"\t"}{.state}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'

# 2. Model deployments, with the Ready reason and the derived phase.
kubectl -n "${NS}" get modeldeployments.serving.kamiwaza.io \
  -o custom-columns='NAME:.metadata.name,READY:.status.conditions[?(@.type=="Ready")].status,REASON:.status.conditions[?(@.type=="Ready")].reason,PHASE:.status.phase,GEN:.metadata.generation,OBSERVED:.status.observedGeneration'

# 3. Owned children and routes.
kubectl -n "${NS}" get deployment,statefulset,job,pod,pvc,httproute

# 4. Warning Events.
kubectl -n "${NS}" events --types=Warning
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
kubectl -n "${NS}" apply --server-side --field-manager=failure-diagnosis --dry-run=server \
  -f cases/admission-rejection/failure.yaml   # expect the Unsupported value error
kubectl -n "${NS}" apply --server-side --field-manager=failure-diagnosis --dry-run=server \
  -f cases/admission-rejection/repair.yaml    # expect "serverside-applied (server dry run)"
```

Both commands use server dry run, so the case leaves nothing behind.

### missing-secret

```bash
kubectl -n "${NS}" apply --server-side --field-manager=failure-diagnosis -f cases/missing-secret/failure.yaml
kubectl -n "${NS}" wait modeldeployments.serving.kamiwaza.io/failure-missing-secret \
  --for=jsonpath='{.status.conditions[?(@.type=="Ready")].reason}'=ProviderCredentialPending --timeout=2m
```

Repair: create the Secret from a file. The controller checks that the key exists. It does not read or validate the value, so use a placeholder file unless you also test the provider through Core.

```bash
kubectl -n "${NS}" create secret generic failure-provider-credential \
  --from-file=credential=./provider-credential.txt
kubectl -n "${NS}" wait modeldeployments.serving.kamiwaza.io/failure-missing-secret \
  --for=jsonpath='{.status.phase}'=Ready --timeout=2m
```

After repair the reason is `HostedByProvider`. A hosted model has no in-cluster endpoint, so `status.endpoint` stays empty.

### image-pull-failure

```bash
kubectl -n "${NS}" apply --server-side --field-manager=failure-diagnosis -f cases/image-pull-failure/failure.yaml
kubectl -n "${NS}" wait modeldeployments.serving.kamiwaza.io/failure-image-pull \
  --for=jsonpath='{.status.conditions[?(@.type=="Ready")].reason}'=ImagePullBackOff --timeout=5m
kubectl -n "${NS}" describe pod -l serving.kamiwaza.ai/deployment-name=failure-image-pull | tail -20
```

Repair with the reviewed digest. The operator projects its identity agent and transport proxy into the carried Pod template under its own field manager, and the container list there is atomic. Server-side apply therefore reports a conflict on `.spec.carriedPodTemplate.spec.containers`. Take the list back with `--force-conflicts`; the operator projects its containers again on its next pass:

```bash
kubectl -n "${NS}" apply --server-side --force-conflicts --field-manager=failure-diagnosis -f cases/image-pull-failure/repair.yaml
kubectl -n "${NS}" wait modeldeployments.serving.kamiwaza.io/failure-image-pull \
  --for=jsonpath='{.status.phase}'=Ready --timeout=5m
```

### unsatisfied-model-placement

```bash
kubectl -n "${NS}" apply --server-side --field-manager=failure-diagnosis -f cases/unsatisfied-model-placement/failure.yaml
kubectl -n "${NS}" wait modeldeployments.serving.kamiwaza.io/failure-placement \
  --for=jsonpath='{.status.phase}'=NoFit --timeout=5m
kubectl -n "${NS}" get modeldeployments.serving.kamiwaza.io failure-placement -o jsonpath='{.status.noFit}{"\n"}'
kubectl -n "${NS}" get pod -l serving.kamiwaza.ai/deployment-name=failure-placement \
  -o jsonpath='{range .items[*]}{.status.conditions[?(@.type=="PodScheduled")].message}{"\n"}{end}'
```

The `PodScheduled` message contains `Insufficient nvidia.com/gpu`. If a Pod is held back by another cause, such as a taint, the reason is still `Unschedulable` but the phase stays `Pending`.

Repair by removing the device request. As above, take the container list back with `--force-conflicts`:

```bash
kubectl -n "${NS}" apply --server-side --force-conflicts --field-manager=failure-diagnosis -f cases/unsatisfied-model-placement/repair.yaml
kubectl -n "${NS}" wait modeldeployments.serving.kamiwaza.io/failure-placement \
  --for=jsonpath='{.status.phase}'=Ready --timeout=5m
```

### Model case cleanup

```bash
kubectl -n "${NS}" delete modeldeployments.serving.kamiwaza.io \
  failure-missing-secret failure-image-pull failure-placement --ignore-not-found
kubectl -n "${NS}" delete secret failure-provider-credential --ignore-not-found
```

The operator owns the Deployment, Service, ServiceAccount, and NetworkPolicy of each served fixture and removes them with the `ModelDeployment`.

## Platform cases

These cases change the shared platform. Run them only on a disposable installation or with approval. Change the platform through its Helm release, which owns the `KamiwazaPlatform` (ADR-0066), and repair with `helm rollback`. Use the chart reference and version of the installed release:

```bash
helm -n "${NS}" get metadata "${PLATFORM_RELEASE}"
export PLATFORM_CHART=oci://registry.example.com/kamiwaza-platform   # or a reviewed local chart path
export PLATFORM_CHART_VERSION=0.1.0                                  # the installed chart version
helm -n "${OPERATOR_NS}" get metadata "${OPERATOR_RELEASE}"
export OPERATOR_CHART=oci://registry.example.com/kamiwaza-platform-operator
export OPERATOR_CHART_VERSION=0.1.0
```

| Case                         | Fault                                                      | Expected evidence                                                                                                                                                      | Classification                                                             |
| ---------------------------- | ---------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------- |
| `storage-class-not-allowed`  | `spec.storage.statefulClassName` outside admin policy      | Component `statefulStorage` has state `Blocked`, reason `StorageClassNotAllowed`, message `stateful StorageClass is outside immutable policy`. Platform `Ready=False`. | Terminal input. Only a changed class or a changed admin policy repairs it. |
| `rejected-gateway-route`     | Gateway listener hostname differs from the platform domain | Each platform `HTTPRoute` reports parent condition `Accepted=False`, reason `NoMatchingListenerHostname`. The components that publish routes copy that reason.         | Terminal until the listener hostname or the platform domain changes.       |
| `identity-dependency-outage` | Brokered OIDC profile with an unreachable issuer           | Today: component `identityAndAccess` has state `Blocked`, reason `ProviderIntentUntranslatable`. See the operator gap below.                                           | Blocked by an operator gap.                                                |

### storage-class-not-allowed

```bash
helm -n "${NS}" upgrade "${PLATFORM_RELEASE}" "${PLATFORM_CHART}" --version "${PLATFORM_CHART_VERSION}" \
  --reuse-values --set spec.storage.statefulClassName=failure-not-approved
kubectl -n "${NS}" wait kamiwazaplatform "${PLATFORM}" \
  --for=jsonpath='{.status.components[?(@.name=="statefulStorage")].reason}'=StorageClassNotAllowed --timeout=5m
```

Repair and verify:

```bash
helm -n "${NS}" rollback "${PLATFORM_RELEASE}"
kubectl -n "${NS}" wait kamiwazaplatform "${PLATFORM}" --for=condition=Ready --timeout=15m
```

### rejected-gateway-route

The administrator owns the Gateway, so this case patches it directly. Record the current hostname first. The `test` operation stops the patch if listener `0` is not the listener named `https`.

```bash
export ORIGINAL_HOSTNAME="$(kubectl -n "${NS}" get gateway "${GATEWAY}" \
  -o jsonpath='{.spec.listeners[?(@.name=="https")].hostname}')"
kubectl -n "${NS}" patch gateway "${GATEWAY}" --type=json -p '[
  {"op":"test","path":"/spec/listeners/0/name","value":"https"},
  {"op":"replace","path":"/spec/listeners/0/hostname","value":"mismatch.example.invalid"}]'
kubectl -n "${NS}" get httproute \
  -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{range .status.parents[*]}{.conditions[?(@.type=="Accepted")].status}{"/"}{.conditions[?(@.type=="Accepted")].reason}{" "}{end}{"\n"}{end}'
```

Repair and verify:

```bash
kubectl -n "${NS}" patch gateway "${GATEWAY}" --type=json -p "[
  {\"op\":\"test\",\"path\":\"/spec/listeners/0/name\",\"value\":\"https\"},
  {\"op\":\"replace\",\"path\":\"/spec/listeners/0/hostname\",\"value\":\"${ORIGINAL_HOSTNAME}\"}]"
kubectl -n "${NS}" wait kamiwazaplatform "${PLATFORM}" --for=condition=Ready --timeout=15m
```

### identity-dependency-outage

This case selects a brokered OIDC profile whose issuer host does not resolve. It needs a new admin policy revision in the operator release and a profile selection in the platform release. The overlay declares `adminPolicy.transport`, so the operator release must also set `rbac.transportManager.enabled=true`; the chart refuses to render otherwise.

**Operator gap.** The admin policy schema accepts `BrokeredOIDC` methods, but the identity component has no runtime configurator for them. Any enabled method other than `BuiltInKeycloak` makes `identityAndAccess` report `Blocked` with reason `ProviderIntentUntranslatable` and the message `authentication method type "BrokeredOIDC" has no installed runtime configurator`. That happens before any contact with the issuer. The outage evidence, reason `EgressEnforcementUnavailable` with retry class `Transient`, cannot be observed until the operator configures brokered OIDC.

```bash
kubectl -n "${NS}" create secret generic enterprise-oidc-client \
  --from-file=client-secret=./oidc-client-secret.txt
export POLICY_REVISION="$(kubectl -n "${NS}" get kamiwazaplatform "${PLATFORM}" -o jsonpath='{.status.adminPolicyRevision}')"
helm -n "${OPERATOR_NS}" upgrade "${OPERATOR_RELEASE}" "${OPERATOR_CHART}" --version "${OPERATOR_CHART_VERSION}" \
  --reuse-values -f cases/identity-dependency-outage/operator-values.yaml \
  --set adminPolicy.revision="${POLICY_REVISION}-oidc-outage" --set rbac.transportManager.enabled=true
kubectl -n "${OPERATOR_NS}" rollout status deployment/"${OPERATOR_RELEASE}"
helm -n "${NS}" upgrade "${PLATFORM_RELEASE}" "${PLATFORM_CHART}" --version "${PLATFORM_CHART_VERSION}" \
  --reuse-values -f cases/identity-dependency-outage/platform-values.yaml
kubectl -n "${NS}" get kamiwazaplatform "${PLATFORM}" \
  -o jsonpath='{range .status.components[?(@.name=="identityAndAccess")]}{.state}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'
```

Repair: roll back the platform release first, then the operator release.

```bash
helm -n "${NS}" rollback "${PLATFORM_RELEASE}"
helm -n "${OPERATOR_NS}" rollback "${OPERATOR_RELEASE}"
kubectl -n "${OPERATOR_NS}" rollout status deployment/"${OPERATOR_RELEASE}"
kubectl -n "${NS}" wait kamiwazaplatform "${PLATFORM}" --for=condition=Ready --timeout=15m
kubectl -n "${NS}" delete secret enterprise-oidc-client
```

## Repair rules

- Require `status.observedGeneration == metadata.generation` before you trust a condition.
- A transient case must recover when the dependency returns, without a change to the object that reports it.
- A terminal case stays stopped until the desired input changes.
- Never edit status, remove finalizers, delete operator-owned Pods as a workaround, force field ownership, or use fixed sleeps.

## Removed case

The former `malformed-provider-response` case is removed. The operator does not contact hosted model providers: for a hosted `ModelDeployment` it checks only that the credential Secret key exists. Core validates provider responses.
