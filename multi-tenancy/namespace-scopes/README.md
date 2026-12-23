# Manager placement and namespace scope

> [The same manager switched to all-namespace watch and back. Authorization checks passed in each mode.](../../VERIFICATION.md#namespace-scopes)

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

Watch scope is only half of the decision. Where the trust distribution is published, and which workload identities are accepted, is transport policy, and it has to agree with the scope chosen here: a namespace the manager can see but the policy does not name gets no distribution, and a `BackendTLSPolicy` authority reference is namespace-local so it cannot borrow another namespace's copy. The paired transport policy for each scope is in [transport-scopes](../../security/transport-scopes/).

Use the [canonical operator installation](../../quickstart/platform/)
with exactly one values file below. On an existing release, apply the selected
scope through the [chart upgrade workflow](../../lifecycle/operator-upgrade/) and wait for the
manager rollout. Never install a second manager to change watch scope.

## Same-namespace manager

Install the manager in `kamiwaza-examples` with `same-namespace-values.yaml`.
A values change cannot move an existing Helm release to another namespace.
Use a fresh installation to test a different placement.

Platform namespace users who can modify Deployments, ServiceAccounts, Roles, RoleBindings, ConfigMaps, or Leases may also be able to alter manager authority. Use separate placement when tenant users must not administer the operator.

## Separate manager with bounded targets

The cluster administrator creates each missing target namespace first. For an existing namespace, verify its UID against the installation record. Do not adopt an unfamiliar namespace.

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" create namespace kamiwaza-examples
kubectl --context "$EXPECTED_CONTEXT" create namespace kamiwaza-examples-tenant
```

Update the shared release with `bounded-values.yaml` through the chart upgrade
workflow.

The chart creates a target RoleBinding in each watched namespace. The bounded manager has no cluster-wide target permissions.

## All-namespace watch

Review the expanded read authority first. The cluster-wide cache can read Pod specifications, ConfigMaps and other workload metadata outside the target list. Do not store credentials in those objects.

Create both target namespaces first. Update the shared release with `all-namespaces-values.yaml` through the chart upgrade workflow.

Keep Secret access and workload changes inside the approved namespaces. Do not widen the watch to repair a missing RoleBinding.

## Verify the selected boundary

Set `MANAGER_NS` to the release namespace. Set `OUTSIDE_NS` to an existing test namespace outside both the manager namespace and the target list. Use an administrator account that can impersonate the manager.

```bash
set -euo pipefail
k=(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s)
operator=kamiwaza-platform-operator
ns=kamiwaza-examples
"${k[@]}" -n "${MANAGER_NS:?}" rollout status "deployment/$operator" --timeout=5m
sa=$("${k[@]}" -n "$MANAGER_NS" get deployment "$operator" -o jsonpath='{.spec.template.spec.serviceAccountName}')
as_manager="system:serviceaccount:$MANAGER_NS:${sa:?}"
"${k[@]}" -n "$ns" get kamiwazaplatform kamiwaza \
  -o jsonpath='{.status.controllerNamespace}{"\t"}{.status.watchAnyNamespace}{"\t"}{.status.adminPolicyRevision}{"\n"}'
check() {
  local expected=$1 result status=0
  shift
  result=$("${k[@]}" auth can-i --as="$as_manager" "$@") || status=$?
  printf '%s: %s\n' "$*" "$result"
  if [[ $expected == yes ]]; then
    [[ $status == 0 && $result == yes ]]
  else
    [[ $status == 1 && $result == no ]]
  fi
}
check yes get kamiwazaplatforms.platform.kamiwaza.ai -n "$ns"
check no get nodes
check no create pods/exec -n "$ns"
check no get secrets -n "${OUTSIDE_NS:?}"
check no list secrets -n "$OUTSIDE_NS"
check no create secrets -n "$OUTSIDE_NS"
check no patch deployments.apps -n "$OUTSIDE_NS"
```

Compare the reported namespace, watch mode and policy revision with the approved values. Require a current `Ready=True` condition. An API error does not prove denial.

Run `check yes watch modeldeployments.serving.kamiwaza.io -n "$OUTSIDE_NS"` only for all-namespace watch. For either bounded mode, run the same check with `no`. Repeat the checks after you restore the original scope.

## Invariants

- One manager Deployment and one ServiceAccount run every controller: platform, extensions, and model serving.
- Tenant resources cannot widen the watch set, immutable policy, or RBAC overlays.
- The manager does not create Namespaces.
- Destructive cleanup, host discovery, cross-namespace resources, and transport authority stay off until the administrator enables them in chart values (`rbac.destructiveCleanup`, `adminPolicy.extensions.hostDiscovery`, `adminPolicy.extensions.allowCrossNamespaceResources`, `rbac.transportManager`). Namespaced sandbox capacity and namespaced dynamic RBAC are on by default and stay inside the watched namespaces.
