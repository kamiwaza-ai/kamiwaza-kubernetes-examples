# Apply configuration changes, reinstall, and uninstall

> [Settings matched after rollback. A separate development installation passed the retained-data reinstall and sign-in checks.](../../VERIFICATION.md#configuration-and-reinstall)

Change the configuration of a running platform, reinstall it, or uninstall it.
Helm is the complete install interface (ADR-0066). Every change goes through
one of the two quickstart releases.

**Tags:** #operations #helm #day2 #install #uninstall

## Where each setting lives

| Release | Chart                        | Namespace                  | Change here                                              |
| ------- | ---------------------------- | -------------------------- | -------------------------------------------------------- |
| 1       | `kamiwaza-platform-operator` | `kamiwaza-examples-system` | Manager, RBAC, CRDs, and the immutable admin policy      |
| 2       | `kamiwaza-platform`          | `kamiwaza-examples`        | The `KamiwazaPlatform` spec: domain, components, scaling |

Use the exact installed chart and current values for the selected release.
Helm merges maps and replaces lists, so an overlay list must restate every
entry it keeps.

Do not edit an object that the operator owns, such as a Deployment, a
Service, or a ConfigMap of the platform. The operator restores it on the next
reconcile. See [drift repair](../../operator/drift-repair/).

## Prerequisites

- The [fresh platform quickstart](../../operator/quickstart/) installation
  and its local values files.
- Your change as an overlay file, for example `platform-overrides.yaml` or
  `operator-overrides.yaml`.

## 1. Preview the change

Set `COMPARE` to the absolute path of [compare-release.py](compare-release.py). Use standard-library Python 3, Bash, `jq` and the exact installed chart package. Work in an exclusive change window. Confirm release name, namespace, chart version and deployed revision against the installation record. Choose **one** target per review. From the independent record set `EXPECTED_CONTEXT`, `EXPECTED_REVISION`, and `OLD_UID` for the platform or `MANAGER_NS_UID` and `MANAGER_RECORD` (original `manager.json`) for the operator namespace. Use a private directory outside the checkout because the render and diff may contain sensitive values.

```bash
set -euo pipefail
umask 077
work=$(mktemp -d)
case "${TARGET:?Set operator or platform}" in
  operator) release=kamiwaza-platform-operator; ns=kamiwaza-examples-system ;;
  platform) release=kamiwaza; ns=kamiwaza-examples ;;
  *) exit 1 ;;
esac
revision() {
  test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}" || return 1
  if [[ $release == kamiwaza ]]; then
    test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$ns" get kamiwazaplatform kamiwaza -o jsonpath='{.metadata.uid}')" = "${OLD_UID:?}" || return 1
  else
    local live_uid
    live_uid=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$ns" get deployment kamiwaza-platform-operator -o jsonpath='{.metadata.uid}') || return 1
    jq -e --arg c "$EXPECTED_CONTEXT" --arg ns "$ns" --arg n "${MANAGER_NS_UID:?}" --arg uid "${live_uid:?}" '
      .context==$c and .namespace==$ns and .namespaceUID==$n and .release=="kamiwaza-platform-operator" and .deploymentUID==$uid' \
      "${MANAGER_RECORD:?Select the approved original manager.json}" >/dev/null || return 1
    test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace "$ns" -o jsonpath='{.metadata.uid}')" = "${MANAGER_NS_UID:?}" || return 1
  fi
  helm --kube-context "${EXPECTED_CONTEXT:?}" status "$release" -n "$ns" -o json |
    jq -er 'select(.info.status=="deployed") | .version'
}
before=$(revision)
test "$before" = "${EXPECTED_REVISION:?Set the recorded release revision}"
helm --kube-context "${EXPECTED_CONTEXT:?}" get values "$release" -n "$ns" --revision "$before" -o yaml >"$work/current.yaml"
helm --kube-context "${EXPECTED_CONTEXT:?}" get manifest "$release" -n "$ns" --revision "$before" >"$work/live.yaml"
cp "${OVERLAY:?Set the reviewed overlay path}" "$work/change.yaml"
args=("$release" "${CHART:?Set the exact installed chart path}" -n "$ns" -f "$work/current.yaml" -f "$work/change.yaml")
helm --kube-context "${EXPECTED_CONTEXT:?}" template "${args[@]}" --is-upgrade --no-hooks >"$work/ordinary.yaml"
helm --kube-context "${EXPECTED_CONTEXT:?}" template "${args[@]}" --is-upgrade >"$work/next.yaml"
helm --kube-context "$EXPECTED_CONTEXT" get hooks "$release" -n "$ns" --revision "$before" >"$work/hooks.yaml"
python3 "${COMPARE:?}" "$work"
```

Inspect both `live.diff` and `hooks.diff` privately. Never copy them to a terminal log. Review the **entire** release diff. Stop on unrelated changes to policy, scope, issuer, pins, pull Secrets, workloads or storage. Any changed policy needs a new `adminPolicy.revision`. Do not change the reviewed inputs between preview and upgrade. Repeat this procedure if another revision intervenes.

## 2. Apply a platform change

```bash
test "$release" = kamiwaza
test "$(revision)" = "${before:?}"
helm --kube-context "${EXPECTED_CONTEXT:?}" upgrade "${args[@]}" --timeout=5m
kubectl --context "${EXPECTED_CONTEXT:?}" -n "$ns" wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=30m
helm --kube-context "${EXPECTED_CONTEXT:?}" test kamiwaza --namespace "$ns" --timeout 35m
```

## 3. Apply an administrator policy change

Use the operator preview from step 1, not the platform preview.

```bash
test "$release" = kamiwaza-platform-operator
test "$(revision)" = "${before:?}"
helm --kube-context "${EXPECTED_CONTEXT:?}" upgrade "${args[@]}" --rollback-on-failure --timeout=10m
kubectl --context "${EXPECTED_CONTEXT:?}" -n "$ns" rollout status deployment/kamiwaza-platform-operator --timeout=5m
```

A chart version change follows [chart upgrades](../../operator/chart-upgrades/).

## 4. Reinstall the platform

Follow [deletion and retention](../../operator/deletion/) instead of uninstalling from the quickstart defaults. Before removing the platform, confirm the live UID, cluster ID, release revisions and `RetainData` policy against your installation record. Stop on any mismatch. Capture the retained resources, database identities and a tested [backup](../backup-restore/).

For recovery, use the recorded chart version and **all** the effective platform values, including the step 2 overlay. Store those inputs securely outside the checkout. The platform remains unavailable until the current-generation Helm test passes. Compare the retained identities and check sign-in before accepting recovery.

## 5. Uninstall

For permanent removal, use the same [guarded procedure](../../operator/deletion/) through the retention checks. Stop before reinstalling. Leave the manager running until every finalizer completes. Remove it only if no other installation depends on it. Do not remove the namespace, retained claims or Secrets as part of this procedure.

## Extensions

Extensions have their own lifecycle. An `Extension`
(`extensions.kamiwaza.io/v1alpha1`) is a tenant object, not part of a Helm
release. Change the `Extension` and its package ConfigMap. The operator
renders the workloads again. See
[independent extension lifecycle](../../operator/extensions/).

## Verification

```bash
helm --kube-context "${EXPECTED_CONTEXT:?}" list -n kamiwaza-examples
helm --kube-context "${EXPECTED_CONTEXT:?}" list -n kamiwaza-examples-system
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get kamiwazaplatform kamiwaza \
  -o jsonpath='{range .status.conditions[*]}{.type}={.status} {.reason}{"\n"}{end}'
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get deploy,sts
```

- The release shows a new revision.
- The platform reports `Ready=True` at the current generation.
- `helm test kamiwaza` passes.
- The workloads include `core-api`, `core-tasks`, `frontend`, `keycloak`, and
  the StatefulSets `core-postgres`, `core-etcd`, and `keycloak-postgres`.

## Related

- [Backup and restore](../backup-restore/)
- [Failure diagnosis](../../operator/failure-diagnosis/)
