# Manager placement and namespace scope

> See [Namespace scopes verification](../../VERIFICATION.md#namespace-scopes) for observed results and unverified steps.

Choose where the shared manager runs and which namespaces it can watch. Placement, watch scope, and target mutation authority are separate administrator decisions.

**Tags:** #operator #rbac #namespaces #multi-tenant

## Choose one scope

| File                         | Cache scope             | Target authorization                                                       | Use                                                                     |
| ---------------------------- | ----------------------- | -------------------------------------------------------------------------- | ----------------------------------------------------------------------- |
| `same-namespace-values.yaml` | One namespace           | One target RoleBinding                                                     | Manager and platform share `kamiwaza-examples`                          |
| `bounded-values.yaml`        | Explicit namespace list | One target RoleBinding per listed namespace                                | Recommended for a separately managed example control namespace          |
| `all-namespaces-values.yaml` | Cluster-wide            | Non-sensitive ClusterRole plus sensitive namespaced Roles in the allowlist | Central platform team testing a reviewed cluster-wide watch requirement |

`manager.watchAnyNamespace: false` requires a non-empty `watchNamespaces` list. `manager.watchAnyNamespace: true` requires that list to be empty and still requires explicit `adminPolicy.allowedTargetNamespaces` entries.

Each values file also sets `adminPolicy.extensions.platformNamespace` and `adminPolicy.extensions.runtimeNamespace`. The chart defaults both to `kamiwaza`. The chart refuses a platform namespace that is not a target namespace, and a runtime namespace that is not an approved extension namespace. The default extension sandbox (`sandbox: Namespaced`, provider `ExtensionManaged`) runs in the runtime namespace, so that namespace must also be watched.

Watch scope is only half of the decision. Where the trust distribution is published, and which workload identities are accepted, is transport policy, and it has to agree with the scope chosen here: a namespace the manager can see but the policy does not name gets no distribution, and a `BackendTLSPolicy` authority reference is namespace-local so it cannot borrow another namespace's copy. The paired transport policy for each scope is in [transport-scopes](../transport-scopes/).

Use the [canonical operator installation](../quickstart/)
with exactly one values file below. On an existing release, apply the selected
scope through the [chart upgrade workflow](../chart-upgrades/) and wait for the
manager rollout. Never install a second manager to change watch scope.

## Same-namespace manager

Select `same-namespace-values.yaml` during the canonical installation or a
reviewed chart upgrade.

Platform namespace users who can modify Deployments, ServiceAccounts, Roles, RoleBindings, ConfigMaps, or Leases may also be able to alter manager authority. Use separate placement when tenant users must not administer the operator.

## Separate manager with bounded targets

The cluster administrator creates every target namespace first:

```bash
kubectl create namespace kamiwaza-examples --dry-run=client -o yaml | kubectl apply -f -
kubectl create namespace kamiwaza-examples-tenant --dry-run=client -o yaml | kubectl apply -f -
```

Update the shared release with `bounded-values.yaml` through the chart upgrade
workflow.

The chart creates one RoleBinding in each watched namespace. The manager has no wildcard or cluster-scoped target permissions in this mode.

## All-namespace watch

Use only after reviewing the expanded read authority:

Update the shared release with `all-namespaces-values.yaml` through the chart
upgrade workflow.

This mode uses a cluster-wide cache and a non-sensitive ClusterRole. Secret mutation remains namespaced and limited to approved targets. It is not a fallback for a missing RoleBinding in bounded mode.

## Verify the selected boundary

```bash
kubectl -n kamiwaza-examples-system get deployment,serviceaccount,role,rolebinding
kubectl -n kamiwaza-examples get role,rolebinding
kubectl auth can-i --as=system:serviceaccount:kamiwaza-examples-system:kamiwaza-platform-operator \
  get kamiwazaplatforms.platform.kamiwaza.ai -n kamiwaza-examples
kubectl auth can-i --as=system:serviceaccount:kamiwaza-examples-system:kamiwaza-platform-operator \
  get nodes
kubectl auth can-i --as=system:serviceaccount:kamiwaza-examples-system:kamiwaza-platform-operator \
  create pods/exec -n kamiwaza-examples
```

For a separately placed bounded manager, the first authorization check must return `yes`; the Node and `pods/exec` checks must return `no`. Adjust the ServiceAccount namespace in these checks for same-namespace placement.

## Invariants

- One manager Deployment and one ServiceAccount run every controller: platform, extensions, and model serving.
- Tenant resources cannot widen the watch set, immutable policy, or RBAC overlays.
- The manager does not create Namespaces.
- Destructive cleanup, host discovery, cross-namespace resources, and transport authority stay off until the administrator enables them in chart values (`rbac.destructiveCleanup`, `adminPolicy.extensions.hostDiscovery`, `adminPolicy.extensions.allowCrossNamespaceResources`, `rbac.transportManager`). Namespaced sandbox capacity and namespaced dynamic RBAC are on by default and stay inside the watched namespaces.
