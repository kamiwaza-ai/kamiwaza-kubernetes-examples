# Transport under a strict and a relaxed scope

> [A Kind lab verified bounded and all-namespace scopes, tenant authorization, cross-namespace traffic denial and two-step narrowing.](../../VERIFICATION.md#transport-scopes)

**Scenario:** the same transport contract on two installations that differ only in how much the manager may see — one namespace, or the whole cluster. Namespace scope and transport policy are separate decisions that have to agree, and this directory is where they meet.

**Tags:** #operator #transport #namespaces #rbac #trust-distribution

## Two decisions, not one

[Namespace scopes](../../multi-tenancy/namespace-scopes/) is the chart side: where the manager runs and which namespaces it may watch. This directory is the policy side: where the trust distribution is published and which identities are accepted. Choosing one does not choose the other, and getting them out of step is the failure this example exists to prevent.

| Scope                              | Chart side                                                                                                                                                                           | Transport side                                                                     |
| ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------- |
| strict, single namespace           | [`same-namespace-values.yaml`](../../multi-tenancy/namespace-scopes/same-namespace-values.yaml)                                                                                      | [`strict-single-namespace-transport.yaml`](strict-single-namespace-transport.yaml) |
| relaxed, separately placed manager | [`bounded-values.yaml`](../../multi-tenancy/namespace-scopes/bounded-values.yaml) or [`all-namespaces-values.yaml`](../../multi-tenancy/namespace-scopes/all-namespaces-values.yaml) | [`relaxed-manager-scope-transport.yaml`](relaxed-manager-scope-transport.yaml)     |

## Why the distribution has to be published per namespace

Because a `BackendTLSPolicy` certificate-authority reference is **namespace-local**. It cannot point at a central namespace, so a consumer in a namespace that has no copy of the distribution has no authority to verify its backend against — and the manager being _able_ to see that namespace does not put a copy in it.

`trust.targetNamespaces` is therefore not a convenience list. Every namespace whose workloads perform protected transport has to appear in it, and it has to be within what the chart's `adminPolicy.allowedTargetNamespaces` approves, which in turn has to be within `manager.watchNamespaces` unless the watch is cluster-wide.

A cross-namespace copy cannot carry an owner reference, so it carries the platform UID, the policy revision, and the content digest instead, with deterministic field ownership. The root finalizer prunes it when the namespace or the platform leaves scope — which means **removing a namespace from the approved list is a deletion**, not a no-op.

The operator can delete only what its grant still reaches. Narrow a namespace out in two policy revisions:

1. Remove it from `trust.targetNamespaces` and keep it in `manager.watchNamespaces` and `adminPolicy.allowedTargetNamespaces`. Wait until the platform reports `Ready=True` at the new revision and the namespace no longer holds the copy.
2. Remove it from the watch and approved lists.

If one revision removes all three, the grant leaves before the prune runs. The copy stays, and the platform reports advisory `TrustDistributionRetained` with the namespace and the cleanup steps. Restoring the grant for one revision lets the operator prune it.

## What does not widen with the scope

Three things, and they are the reason a relaxed scope is a defensible choice rather than a loose one:

- **Authority keys.** They exist only in exact-name Secrets in the manager namespace (`kamiwaza-<namespace>-<platform>-client-authority` and `kamiwaza-<namespace>-<platform>-server-authority`), read through the API by the isolated signer. In strict co-location, a namespace administrator can access manager authority. Use only trusted administrators and workloads in that namespace. To isolate tenant administrators, put the manager in a separate namespace and deny tenant access there.
- **Identity verification.** Trust-domain membership is not authorization. A hop that requires a workload identity names the exact identities it accepts, an empty accepted set is invalid rather than permissive, and there is no "anything in this trust domain" value for a wider cache to unlock.
- **Secret mutation.** With `watchAnyNamespace: true` the cache is cluster-wide and non-sensitive target rules become a ClusterRole, but Secret mutation stays in namespaced Roles limited to the approved targets.

All-namespace watch is an explicit relaxed authority boundary. It is not a fallback for a missing RoleBinding in bounded mode.

## Publishing trust does not make a namespace serve models

A namespace in `trust.targetNamespaces` receives the trust distribution, so its workloads can verify protected backends. It does not become a place where the platform serves models. A `ModelDeployment` is served by the `KamiwazaPlatform` in its own namespace: that platform projects the model's transport policy, its Core API is the only caller the model's NetworkPolicy admits, and Core lists models in its own namespace. A model created in a target namespace that has no platform reports `Ready=False` with reason `PlatformNotInNamespace` and gets no workload. Create models in the platform's namespace.

## The signer's name is scope-aware

The signer's objects are qualified by the platform's namespace and name — `kamiwaza-<namespace>-<platform>-transport-signer` — because the manager namespace is shared. Two platforms managed by one manager would otherwise render one signer over the other's, and the loser would be signing with the winner's authority. That is a relaxed-scope hazard specifically: at single-namespace scope there is only ever one.

## Apply a fragment

Each fragment is the `transport` section of the administrator policy. Merge it under `adminPolicy.transport` in the operator chart values, next to the matching scope file. The chart refuses `adminPolicy.transport` unless `rbac.transportManager.enabled: true` is also set:

```text
Error: execution error at (kamiwaza-platform-operator/templates/deployment.yaml:1:4):
adminPolicy.transport requires rbac.transportManager.enabled=true when the chart owns policy and RBAC
```

```yaml
rbac:
  transportManager:
    enabled: true
adminPolicy:
  transport:
    # Contents of the `transport` key from one fragment in this directory.
```

Apply the merged values through the [chart upgrade workflow](../../lifecycle/operator-upgrade/). The admin policy ConfigMap is immutable, and the chart names it from the policy revision. Change `adminPolicy.revision` with every policy change.

## Files

| File                                                                             | Purpose                                                                    |
| -------------------------------------------------------------------------------- | -------------------------------------------------------------------------- |
| [strict-single-namespace-transport.yaml](strict-single-namespace-transport.yaml) | transport policy for one watched namespace, publishing into exactly it     |
| [relaxed-manager-scope-transport.yaml](relaxed-manager-scope-transport.yaml)     | transport policy for a separately placed manager with two approved targets |
| [scope-conflict-refused-values.yaml](scope-conflict-refused-values.yaml)         | refused on purpose, by the chart's own gate: both scopes asked for at once |

## The refusal

```bash
helm template kamiwaza-platform-operator "${OPERATOR_CHART}" \
  --namespace kamiwaza-examples-system \
  --values security/transport-scopes/scope-conflict-refused-values.yaml
```

```text
Error: execution error at (kamiwaza-platform-operator/templates/deployment.yaml:1:4):
manager.watchAnyNamespace=true requires manager.watchNamespaces to be empty
```

The chart refuses rather than picking one, because either choice would be an authority boundary nobody selected. Two neighbouring refusals from the same gate:

- `manager.watchAnyNamespace=true requires explicit adminPolicy.allowedTargetNamespaces` — a cluster-wide cache still needs its mutation targets named. Read authority and write authority are separate.
- `adminPolicy target namespace <name> is outside manager.watchNamespaces` — a bounded manager cannot be given a target it cannot watch, which would install a RoleBinding for a namespace nothing reconciles.

## Verification

Use the recorded layout and manager namespace. Run `kubectl auth whoami -o json` in the tenant administrator's authenticated context. Record the username and all effective groups privately. Do not substitute a default ServiceAccount.

Return to the administrator context authorized to impersonate that principal. Set `TENANT_NS` to the namespace that the principal administers. Verify a known permission there before you count any denials. Repeat for each tenant.

```bash
set -euo pipefail
platform_ns=kamiwaza-examples
targets=("$platform_ns")
case "${LAYOUT:?Select same, bounded or all}" in
  same) manager_ns=$platform_ns ;;
  bounded|all) manager_ns=${MANAGER_NAMESPACE:?}; test "$manager_ns" != "$platform_ns"
    targets+=(kamiwaza-examples-tenant) ;;
  *) exit 1 ;;
esac
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$platform_ns" get kamiwazaplatform kamiwaza -o json |
  jq -e --arg ns "$manager_ns" '.status.controllerNamespace==$ns'
for namespace in "${targets[@]}"; do
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$namespace" get configmap kamiwaza-trust-bundle -o json |
    jq -er '[.metadata.namespace,.metadata.labels["transport.kamiwaza.ai/bundle-digest"],
      .metadata.annotations["transport.kamiwaza.ai/policy-revision"]] | @tsv'
done
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$manager_ns" get deployment,service -l app.kubernetes.io/name=transport-signer
```

Compare every digest and revision with the approved distribution. In `same`, the authority Secrets reside alongside the platform. This layout does **not** isolate namespace administrators. Only for separate placement, set the Bash array `tenant` to `--as=USER` and one `--as-group=GROUP` per effective group, including inherited groups. Require `no` for each check. An error is not denial evidence.

```bash
set -euo pipefail
test "$manager_ns" != "$platform_ns"
: "${tenant[0]:?Set the actual impersonation flags}"
: "${TENANT_NS:?Set the namespace administered by the tenant}"
test "$TENANT_NS" != "$manager_ns"
control=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s auth can-i "${tenant[@]}" create deployments.apps -n "$TENANT_NS")
test "$control" = yes
for access in 'list secrets' 'watch secrets' 'create pods' 'create deployments.apps'   "get secrets/kamiwaza-${platform_ns}-kamiwaza-client-authority"   "get secrets/kamiwaza-${platform_ns}-kamiwaza-server-authority"; do
  read -r verb resource <<<"$access"
  rc=0
  result=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s auth can-i "${tenant[@]}" "$verb" "$resource" -n "$manager_ns") || rc=$?
  test "$rc" -eq 1 && test "$result" = no || exit 1
done
```

Repeat the six checks against the other tenant's namespace. Use that tenant's namespace for `-n`, not for the impersonation flags. Review the full grants in each namespace for indirect workload creation, impersonation and access to manager credentials.

An incomplete rules review or a failed positive control invalidates the result. These checks test Kubernetes authorization, not network traffic or application tenant membership.

## On an installation that has not migrated

Nothing here changes it. The scope decision already exists on every installation — it is how the manager was installed — and the transport side of it only exists once a `transport` section is merged. An installation with no such section publishes no distribution into any namespace, so there is nothing for the two decisions to disagree about.

## How this example was validated

| File                                     | Validated with                                                                                                                                                                                                                                                                                                                                                                                                            |
| ---------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `strict-single-namespace-transport.yaml` | The operator's own loader, `adminpolicy.LoadTransportPolicy` — accepted. Merged under `adminPolicy.transport` with `../../multi-tenancy/namespace-scopes/same-namespace-values.yaml` and `rbac.transportManager.enabled: true`, rendered with `helm template`, and the rendered policy loaded with `adminpolicy.LoadPolicy` — accepted. `Policy.ValidateCrossReferencesForProfile` with the regulated profile — accepted. |
| `relaxed-manager-scope-transport.yaml`   | Same loader — accepted. Same merge and render with `bounded-values.yaml` and with `all-namespaces-values.yaml` — accepted, including the regulated profile.                                                                                                                                                                                                                                                               |
| `scope-conflict-refused-values.yaml`     | `helm template` against the operator chart — **refused on purpose** with the message quoted above. The control, `../../multi-tenancy/namespace-scopes/same-namespace-values.yaml` through the same command, renders completely, so the refusal is this file's and not the chart's mood.                                                                                                                                   |

The two transport fragments are policy fragments rather than Kubernetes objects, so neither was checked with `kubectl`. The hop shapes match a live operator install that reached `Ready=True`: `MutualTLS` with a named client identity on `CoreToKeyValueStore`, an exact `WorkloadIdentityX509` identity on `CoreToRetrievalStreamer`, and `WorkloadIdentityJWT` with `OfflineTokenReview` on `ExtensionToCore`. What a fragment cannot prove on its own is that its `targetNamespaces` match the chart's approved list on your installation — that pairing is yours to keep, and step 1 of the verification above is how you read it back.

The bounded scope was also run live on a three-node cluster, with the manager watching the platform namespace and one tenant namespace, both in `allowedTargetNamespaces` and `trust.targetNamespaces`. The platform reached `Ready=True` at the new policy revision. Both namespaces held `kamiwaza-trust-bundle` with the same digest and policy revision and no owner reference. Neither namespace held an authority Secret, and `kubectl auth can-i get secrets` against the manager namespace printed `no` for both default ServiceAccounts. The signer ran in the manager namespace, and the tenant namespace received only its target and Core runtime Roles. A `ModelDeployment` in the tenant namespace reported `PlatformNotInNamespace`; the same object in the platform namespace received its policy projection and a Pod.
