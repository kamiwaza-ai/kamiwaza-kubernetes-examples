# Declarative model serving

> See [Declarative serving verification](../../VERIFICATION.md#declarative-serving) for observed results and unverified steps.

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

- The [quickstart](../quickstart/) platform is Ready in `kamiwaza-examples`.
- At least one `ModelDeployment` exists in the platform namespace. The application creates one when a user deploys a model. To author one directly, use the [local model-serving matrix](../../models/local-serving/) or the [first chat quickstart](../first-chat/).

## Observe what is requested and what is serving

```bash
kubectl -n kamiwaza-examples get modeldeployments.serving.kamiwaza.io \
  -o custom-columns=NAME:.metadata.name,UID:.metadata.uid,DEPLOYMENT_ID:.spec.deploymentId,MODEL:.spec.modelId,ENGINE:.spec.engineName,STATE:.spec.state,PHASE:.status.phase,READY:.status.readyReplicas

kubectl -n kamiwaza-examples get kamiwazaplatform kamiwaza \
  -o jsonpath='{range .status.components[?(@.name=="modelServing")]}{.name}{"\t"}{.state}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'
```

An empty list is a complete answer. It means nothing requested a served model. It does not mean serving is broken.

Wait for a running deployment you own to report Ready. Do not wait for a
stopped or paused deployment:

```bash
kubectl -n kamiwaza-examples wait --for=condition=Ready \
  "modeldeployment/${MODEL_DEPLOYMENT:?Set the lab model name}" --timeout=30m
```

## Read the policy the platform applied

The platform applies hardening to the request itself, not to a copy:

```bash
MODEL_DEPLOYMENT=<name-from-the-previous-command>

# Hardened Pod security context on the engine-authored template.
kubectl -n kamiwaza-examples get modeldeployments.serving.kamiwaza.io "${MODEL_DEPLOYMENT}" \
  -o jsonpath='{.spec.carriedPodTemplate.spec.securityContext}{"\n"}'

# Pull Secrets on the controller-owned ServiceAccount. Only names appear.
kubectl -n kamiwaza-examples get serviceaccount "${MODEL_DEPLOYMENT}" \
  -o jsonpath='{.imagePullSecrets}{"\n"}'
```

## Verify desired-state recovery

Run this check only on a disposable, locally served model that you own.
Record its `ModelDeployment` UID and deployment ID. Compare the child
Deployment's UID before and after removal:

```bash
NS=kamiwaza-examples
OLD_UID=$(kubectl -n "$NS" get deployment "${MODEL_DEPLOYMENT:?Set the lab model name}" -o jsonpath='{.metadata.uid}')
kubectl -n "$NS" delete deployment "$MODEL_DEPLOYMENT" --wait=true --timeout=5m
kubectl -n "$NS" wait --for=create "deployment/$MODEL_DEPLOYMENT" --timeout=5m
kubectl -n "$NS" rollout status "deployment/$MODEL_DEPLOYMENT" --timeout=10m
NEW_UID=$(kubectl -n "$NS" get deployment "$MODEL_DEPLOYMENT" -o jsonpath='{.metadata.uid}')
test -n "$NEW_UID" && test "$NEW_UID" != "$OLD_UID"
kubectl -n "$NS" wait --for=condition=Ready "modeldeployment/$MODEL_DEPLOYMENT" --timeout=10m
```

Require the original `ModelDeployment` UID and deployment ID. Repeat the
[first chat request](../first-chat/#3-send-one-request). A `Ready` condition by
itself can predate the deletion.

## Stop a deployment without destroying it

`spec.state` is what the owner wants the deployment to do. `stopped` is not deletion. The Service and the identity stay.

```bash
kubectl -n kamiwaza-examples patch modeldeployments.serving.kamiwaza.io "${MODEL_DEPLOYMENT}" \
  --type=merge --patch '{"spec":{"state":"stopped"}}'
kubectl -n kamiwaza-examples get deployment "${MODEL_DEPLOYMENT}" -o jsonpath='{.spec.replicas}{"\n"}'
kubectl -n kamiwaza-examples patch modeldeployments.serving.kamiwaza.io "${MODEL_DEPLOYMENT}" \
  --type=merge --patch '{"spec":{"state":"running"}}'
```

Expected: `0` replicas while stopped. The deployment returns to Ready after the second patch.

Deleting the `ModelDeployment` removes the deployment. That is a separate decision from stopping it. Where the application created the object, the application makes that decision.

## Limits

Core versions differ. Current Core source can project eligible declarations into
inventory. An authorized inference route also depends on the routing provider.
On the exact running build, verify inventory, an allowed request, a denied
request, and withdrawal. A `ModelDeployment` or Service response is not proof.
