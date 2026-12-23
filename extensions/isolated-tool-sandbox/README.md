# Isolated tool sandbox

> [The native controller ran two isolated workers and removed both. Check API access before invoking the tool.](../../VERIFICATION.md#tool-sandbox)

## Purpose

Send one tool request to an extension. The extension's `sandbox-controller` component starts a separate worker Pod, calls the worker, returns the result, and deletes the worker. The operator admits the sandbox capacity and grants the controller its sandbox permissions. It does not own each sandbox.

## Contract

Require a node runtime that supports Pod user namespaces. `CapacityDelegated` does not prove the controller started. If `FailedCreatePodSandBox` reports a refused `sysfs` mount, stop and use a compatible runtime. Keep `hostUsers: false`.

The install uses the `ExtensionManaged` sandbox provider:

- `adminPolicy.extensions.sandboxProvider: ExtensionManaged` delegates sandbox lifecycle to an approved `sandbox-controller` component.
- The operator approves a controller only when all of these are true:
  - The package digest is in `adminPolicy.extensions.managedSandboxPackageDigests`.
  - The bundle has a component named `sandbox-controller` with env `SANDBOX_BACKEND: kubernetes`.
  - The Extension sets `spec.sandbox.poolRef`.
- The chart creates, in `adminPolicy.extensions.sandboxNamespace`:
  - ServiceAccount `sandbox-runner` with no token.
  - Role `extension-managed-sandbox` for Pods, Services, and PVCs.
  - A default-deny NetworkPolicy and a DNS-only NetworkPolicy for Pods labeled `kamiwaza.io/sandbox: "true"`.
- For an approved controller, the operator does these things:
  - It runs the controller under a dedicated ServiceAccount with a token.
  - It injects `SANDBOX_NAMESPACE` and `SANDBOX_PROVIDER`.
  - It admits egress from the controller to the Kubernetes API.
  - It admits traffic between the extension Pods and worker Pods labeled `kamiwaza.io/sandbox: "true"` and `kamiwaza.io/parent-extension: <deployment id>`. The deployment ID is the Extension name unless an annotation overrides it.
- `SandboxPool` has one field, `workerImage`, which must be pinned by digest. `spec.sandbox.poolRef` on the Extension must equal `adminPolicy.extensions.sandboxPoolRef`. The default is `kamiwaza-sandbox`. Under `ExtensionManaged`, the pool reports `Available=True` with reason `CapacityDelegated`.

The bundle in `extension.yaml` is `extension-bundle-525b75355d7d`. Its bytes hash to `sha256:525b75355d7d9b04d06f2a6782fa1c9a27e88155fa649929c63e36c7ca7b215c`. The same digest is in `operator-values.yaml`. If you change one byte, update the ConfigMap name, `spec.package.digest`, and the approved digest.

The example controller sets the isolation of each worker itself:

- A separate user namespace (`hostUsers: false`), a non-root user and the RuntimeDefault seccomp profile.
- No privilege escalation, no capabilities, and a read-only root.
- No token.
- `activeDeadlineSeconds: 120`.

The controller requests deletion after 15 seconds. On restart and every 15 seconds it also removes terminal workers and workers still Pending after 120 seconds for the same parent by UID. Check that the dedicated sandbox controller can list its worker Pods. The deadline alone does not delete Pod objects.

## Prerequisites

- A [quickstart](../../quickstart/platform/) installation is dedicated to this test. Never change the sandbox provider on a shared manager.
- No other extension in the install uses the `ExtensionManaged` provider. `sandboxNamespace` is one namespace for the whole install.
- Nodes can pull `docker.io/library/python` by digest.
- The controller can reach the Kubernetes API. Check where the CNI applies policy relative to Service address translation. The operator allows the API Service on TCP 443 and `component=kube-apiserver` Pods in `kube-system` on TCP 6443. A host process does not match that Pod selector.

## Steps

1. Use an exclusive manager change window. Set `EXPECTED_CONTEXT`, `MANAGER_NS_UID` and `MANAGER_REVISION` from the approved installation record. Set `BUNDLE_DIGEST` to the independently reviewed full `sha256:` digest. Use Mike Farah yq v4. Keep the original receipt directory until cleanup. Stop for administrator reconciliation if the original manager Deployment UID was not recorded. Never substitute the UID of a new installation.

   ```bash
   set -euo pipefail
   manager_record=${MANAGER_RECORD:?Select manager.json from the original quickstart receipt directory}
   jq -e --arg context "${EXPECTED_CONTEXT:?}" 'select(.context==$context and .namespace=="kamiwaza-examples-system" and .release=="kamiwaza-platform-operator")' "$manager_record" >/dev/null
   MANAGER_NS_UID=$(jq -er .namespaceUID "$manager_record")
   MANAGER_UID=$(jq -er '.deploymentUID | strings | select(length>0)' "$manager_record")
   MANAGER_REVISION=$(jq -er .revision "$manager_record")
   manager=(helm --kube-context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples-system)
   manager_check() {
     test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace kamiwaza-examples-system -o jsonpath='{.metadata.uid}')" = "${MANAGER_NS_UID:?}"
     test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kamiwaza-examples-system get deployment kamiwaza-platform-operator -o jsonpath='{.metadata.uid}')" = "${MANAGER_UID:?}"
     "${manager[@]}" history kamiwaza-platform-operator --max 1 -o json |
       jq -e --arg rev "${1:?}" 'length==1 and (.[0].revision|tostring)==$rev and .[0].status=="deployed"' >/dev/null
   }
   manager_check "${MANAGER_REVISION:?}"
   check_package() {
     [[ ${BUNDLE_DIGEST:?} =~ ^sha256:[0-9a-f]{64}$ ]]
     test "$(yq 'select(.kind=="Extension").spec.package.digest' extension.yaml)" = "$BUNDLE_DIGEST"
     test "$(yq 'select(.kind=="ConfigMap").metadata.name' extension.yaml)" = "extension-bundle-${BUNDLE_DIGEST:7:12}"
     test "sha256:$(yq -o=json 'select(.kind=="ConfigMap")' extension.yaml | jq -ej '.data["bundle.yaml"]' | sha256sum | cut -d' ' -f1)" = "$BUNDLE_DIGEST"
   }
   check_package
   ```

2. Create the namespace. The chart writes the sandbox Role and ServiceAccount into it.

   ```bash
   set -euo pipefail
   umask 077
   check_dir=$(mktemp -d)
   printf 'Private receipts: %s\n' "$check_dir"
   test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
   ns_uid=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s create -f namespace.yaml -o jsonpath='{.metadata.uid}')
   printf '%s\n' "$EXPECTED_CONTEXT" kw-tool-sandbox "${ns_uid:?}" "$BUNDLE_DIGEST" >"$check_dir/application.target"
   check_target() {
     test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace kw-tool-sandbox -o jsonpath='{.metadata.uid}')" = "$ns_uid"
   }
   ```

3. Merge the fragment into the operator release. Use the dedicated test installation only. It changes the sandbox provider for every extension.

   Helm replaces lists. In the fragment, make each list the union of the entries the release already has and the scenario entries:

   | Value                                                 | Scenario entry       |
   | ----------------------------------------------------- | -------------------- |
   | `manager.watchNamespaces`                             | `kw-tool-sandbox`    |
   | `adminPolicy.extensions.allowedNamespaces`            | `kw-tool-sandbox`    |
   | `adminPolicy.transport.trust.targetNamespaces`        | `kw-tool-sandbox`    |
   | `adminPolicy.images.allowedRepositoryPrefixes`        | `docker.io/library/` |
   | `adminPolicy.extensions.managedSandboxPackageDigests` | the package digest   |

   Keep `kamiwaza-examples` and every other existing entry. Use the installed administrator policy as your starting point. Merge only the required changes into a private site file outside the checkout. Preserve issuance, trust and unrelated policy. The sample `PlatformIssued` mode is for a new policy only. Review the rendered difference and record the deployed revision after upgrading.

   ```bash
   check_target
   check_package
   manager_check "$MANAGER_REVISION"
   helm --kube-context "$EXPECTED_CONTEXT" upgrade kamiwaza-platform-operator "${OPERATOR_CHART:?Set the installed chart path}" -n kamiwaza-examples-system \
     --reuse-values -f "${SITE_VALUES:?Set the reviewed site file}" --timeout=10m
   "${manager[@]}" history kamiwaza-platform-operator --max 1
   ```

4. Create the application once in this dedicated namespace. Never adopt an existing installation. Keep the creation record, including partial results. Stop on conflicts or missing UIDs.

   ```bash
   check_target
   kubectl --context "$EXPECTED_CONTEXT" --request-timeout=30s create --dry-run=server -f extension.yaml -o name
   ```

   Review the objects before creation. Keep the namespace exclusive through cleanup.

   ```bash
   check_target
   check_package
   test "$(sed -n '4p' "$check_dir/application.target")" = "$BUNDLE_DIGEST"
   rc=0
   kubectl --context "$EXPECTED_CONTEXT" --request-timeout=30s create --field-manager=extension-owner -f extension.yaml \
     -o jsonpath='{.kind}{" "}{.metadata.name}{" "}{.metadata.uid}{"\n"}' >"$check_dir/created" || rc=$?
   tac "$check_dir/created" >"$check_dir/application"
   if ((rc)); then exit "$rc"; fi
   kubectl --context "$EXPECTED_CONTEXT" -n kw-tool-sandbox wait --for=condition=Available sandboxpool/kamiwaza-sandbox --timeout=5m
   kubectl --context "$EXPECTED_CONTEXT" -n kw-tool-sandbox wait --for=condition=Ready extension/isolated-tool --timeout=10m
   ```

   **Host-based API server only:** If the CNI checks the translated destination, the administrator must approve the exact API backend. The following example supports one IPv4 backend on TCP 6443. Set `APPROVED_API_CIDR` from the administrator's approved API peer list, not from discovery. Stop on a mismatch. Never allow a node subnet or grant this access to workers.

   ```bash
   check_target
   kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n default get endpointslices \
     -l kubernetes.io/service-name=kubernetes -o json |
     jq -e --arg cidr "${APPROVED_API_CIDR:?Set the approved IPv4 /32}" '
       [.items[] | select(.addressType=="IPv4" and any(.ports[]; .port==6443 and .protocol=="TCP"))
         | .endpoints[] | select(.conditions.ready!=false) | .addresses[] + "/32"] | unique == [$cidr]' >/dev/null
   jq -n --arg cidr "$APPROVED_API_CIDR" '{
     apiVersion:"networking.k8s.io/v1",kind:"NetworkPolicy",
     metadata:{name:"sandbox-controller-api-backend",namespace:"kw-tool-sandbox"},
     spec:{podSelector:{matchLabels:{"kamiwaza.ai/extension":"isolated-tool","kamiwaza.ai/component":"sandbox-controller"}},
       policyTypes:["Egress"],egress:[{to:[{ipBlock:{cidr:$cidr}}],ports:[{protocol:"TCP",port:6443}]}]}}' |
     kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kw-tool-sandbox create -f - \
       -o jsonpath='{.metadata.uid}' >"$check_dir/api-policy.uid"
   test -s "$check_dir/api-policy.uid"
   ```

5. Create the check resources. On failure, keep the file and compare each successful UID before removing that resource. Do not run whole-file cleanup after partial creation. Before repeating, remove only the previous check resources after matching their creation receipts.

   ```bash
   set -euo pipefail
   umask 077
   check_target
   receipt=$(mktemp "$check_dir/check.XXXXXXXX")
   cp "$check_dir/application.target" "$receipt.target"
   printf 'Creation receipts: %s\n' "$receipt"
   kubectl --context "$EXPECTED_CONTEXT" --request-timeout=30s create -f tool-check.yaml -o jsonpath='{.kind}{" "}{.metadata.name}{" "}{.metadata.uid}{"\n"}' >"$receipt"
   cat "$receipt"
   job_uid=$(awk '$1=="Job" && $2=="tool-check" {print $3}' "$receipt")
   test -n "$job_uid"
   deadline=$((SECONDS + 300))
   while :; do
     status=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kw-tool-sandbox get job/tool-check -o json |
       jq -ec --arg uid "${job_uid:?}" 'select(.metadata.uid==$uid) | [.status.conditions[]? | select(.status=="True")]')
     if jq -e 'any(.[]; .type=="Failed")' <<<"$status" >/dev/null; then
       jq '.[] | select(.type=="Failed")' <<<"$status" >&2
       exit 1
     fi
     if jq -e 'any(.[]; .type=="Complete")' <<<"$status" >/dev/null; then break; fi
     if ((SECONDS >= deadline)); then echo 'Check did not finish within five minutes' >&2; exit 1; fi
     sleep 3
   done
   ```

## Verification

```bash
kubectl --context "$EXPECTED_CONTEXT" -n kw-tool-sandbox get sandboxpool kamiwaza-sandbox -o jsonpath='{.status.conditions}'
kubectl --context "$EXPECTED_CONTEXT" -n kw-tool-sandbox logs job/tool-check
kubectl --context "$EXPECTED_CONTEXT" -n kw-tool-sandbox get pods -l kamiwaza.io/sandbox=true
```

Expected:

- The pool condition `Available` is `True` with reason `CapacityDelegated`.
- The Job log ends with `sandbox request, isolation metadata, and teardown verified`.
- After the check, no Pod has the label `kamiwaza.io/sandbox=true`.

The check calls the tool and reads the worker Pod. It verifies the labels, the `sandbox-runner` account, the disabled token, the 120-second deadline, and the absence of host namespaces and privilege. Then it waits for the worker to be deleted.

Verify the Extension container runs with the mapped numeric UID. Require at least one live matching container.

```bash
kubectl --context "$EXPECTED_CONTEXT" -n kw-tool-sandbox get pods -l kamiwaza.ai/extension=isolated-tool -o json |
  jq -e --arg image "docker.io/library/python@sha256:e5fa639e49b85986c4481e28faa2564b45aa8021413f31026c3856e5911618b1" '
    [.items[] | select(.metadata.deletionTimestamp == null) | .spec as $pod | $pod.containers[] |
      select(.image == $image) | (.securityContext.runAsUser // $pod.securityContext.runAsUser)] |
    length > 0 and all(.[]; . == 65532)'
```

## Negative checks

Use a disposable cluster. In a separate run, restart the controller after the worker is created but before the 15-second cleanup. Repeat with an unschedulable worker, interrupting the controller before scheduling. In both cases record the original worker UID, wait for the replacement controller, and require the old worker to disappear within five minutes. Inspect controller logs on failure.

The native test used one restart with two Pods: a live tool worker and an administrator-created copy with an unmatched node selector. The replacement controller removed both within five minutes.

- Remove the digest from `managedSandboxPackageDigests` and upgrade. The controller loses its sandbox account, and the tool request fails. Restore the digest. The extension converges without recreation.
- Set `spec.sandbox.poolRef` on the Extension to a name other than `sandboxPoolRef`. Expect `Ready=False` with a message that the pool is outside administrator policy.
- Use only administrator-owned isolated fixtures representing the API, another namespace and link-local traffic. Never contact real infrastructure endpoints. Require a time-correlated CNI deny record for each worker UID and destination. An ordinary connection error or a missing record is inconclusive.

## Operator gaps

- `SandboxPool` has no RuntimeClass field. The operator cannot require a stronger runtime, such as gVisor, for workers.
- `SandboxPool` has no lifetime field. The controller sets each worker deadline itself, and the operator does not enforce one.
- With `sandboxProvider: PlatformManaged`, the operator has no native extension sandbox capacity. The pool reports `SandboxProviderUnsupported`.

## Cleanup

If application creation failed before the check stage, set `check_dir` to the original private directory. Export the approved `EXPECTED_CONTEXT` and run only `bash ../remove-check.sh kw-tool-sandbox "$check_dir/application"` for the recorded successes. If the record is empty or the outcome is unknown, reconcile with the administrator before retrying. Do not infer ownership from live names.

Check `helm --kube-context "$EXPECTED_CONTEXT" history` against both recorded revisions. Use `manager_check "$APPROVED_UPGRADE_REVISION"` again before rollback. Run `"${manager[@]}" rollback kamiwaza-platform-operator "$MANAGER_REVISION" --wait --timeout=10m` only with administrator approval while this run's revision is still the latest deployed revision with no later revision. Otherwise review the current policy and remove only unused test entries. Never overwrite a later change. Remove the test resources below before narrowing the watch scope. Check the original Extension and bundle identities first. An expired Job needs no removal. A changed identity stops cleanup. Never proceed after a failed receipt check.

```bash
set -euo pipefail
export EXPECTED_CONTEXT
bash ../remove-check.sh kw-tool-sandbox "${receipt:?Set the original check receipt}"
bash ../remove-check.sh kw-tool-sandbox "${check_dir:?Set the original directory}/application"
if [[ -f $check_dir/api-policy.uid ]]; then
  check_target
  uid=$(<"$check_dir/api-policy.uid")
  jq -n --arg uid "${uid:?Reconcile the missing policy receipt}" \
    '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
    kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kw-tool-sandbox \
      delete --raw /apis/networking.k8s.io/v1/namespaces/kw-tool-sandbox/networkpolicies/sandbox-controller-api-backend -f - >/dev/null
fi
```

The rollback removes the chart-owned sandbox Role and ServiceAccount. Keep the namespace. Delete only a pool created for this isolated test, never a shared pool.
