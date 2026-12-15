# Isolated tool sandbox

> [The contract was reviewed offline. Tool execution needs an isolated extension-managed sandbox.](../../VERIFICATION.md#tool-sandbox)

## Purpose

Send one tool request to an extension. The extension's `sandbox-controller` component starts a separate worker Pod, calls the worker, returns the result, and deletes the worker. The operator admits the sandbox capacity and grants the controller its sandbox permissions. It does not own each sandbox.

## Contract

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

The bundle in `extension.yaml` is `extension-bundle-249445067415`. Its bytes hash to `sha256:24944506741553611b27c7668f8a0d8b1f93ded93ad56c333a7fb77482dd1030`. The same digest is in `operator-values.yaml`. If you change one byte, update the ConfigMap name, `spec.package.digest`, and the approved digest.

The example controller sets the isolation of each worker itself:

- Non-root user and the RuntimeDefault seccomp profile.
- No privilege escalation, no capabilities, and a read-only root.
- No token.
- `activeDeadlineSeconds: 120`.

The controller deletes the worker 15 seconds after the call.

## Prerequisites

- A [quickstart](../../operator/quickstart/) installation is dedicated to this test. Never change the sandbox provider on a shared manager.
- No other extension in the install uses the `ExtensionManaged` provider. `sandboxNamespace` is one namespace for the whole install.
- Nodes can pull `docker.io/library/python` by digest.

## Steps

1. Record the current operator release revision. You use it to revert.

   ```bash
   helm -n kamiwaza-examples-system history kamiwaza-platform-operator --max 1
   ```

2. Create the namespace. The chart writes the sandbox Role and ServiceAccount into it.

   ```bash
   kubectl create -f namespace.yaml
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
   helm upgrade kamiwaza-platform-operator "${OPERATOR_CHART:?Set the installed chart path}" -n kamiwaza-examples-system \
     --reuse-values -f "${SITE_VALUES:?Set the reviewed site file}" --timeout=10m
   helm -n kamiwaza-examples-system history kamiwaza-platform-operator --max 1
   ```

4. Apply the scenario.

   ```bash
   rc=0
   kubectl diff --server-side --field-manager=extension-owner -k . || rc=$?
   if ((rc > 1)); then echo 'Preview failed' >&2; exit "$rc"; fi
   ```

   Review differences (exit 1) or confirm no change (exit 0). Stop on errors. Apply separately after approval.

   ```bash
   kubectl apply --server-side --field-manager=extension-owner -k .
   kubectl -n kw-tool-sandbox wait --for=condition=Available sandboxpool/kamiwaza-sandbox --timeout=5m
   kubectl -n kw-tool-sandbox wait --for=condition=Ready extension/isolated-tool --timeout=10m
   ```

5. Create the check resources. Stop on a collision. Before repeating, remove only the previous check resources after matching their creation receipts.

   ```bash
   set -euo pipefail
   receipt=$(kubectl create -f tool-check.yaml -o jsonpath='{.kind}{" "}{.metadata.name}{" "}{.metadata.uid}{"\n"}')
   printf '%s\n' "$receipt"
   job_uid=$(awk '$1=="Job" && $2=="tool-check" {print $3}' <<<"$receipt")
   test -n "$job_uid"
   kubectl -n kw-tool-sandbox wait --for=condition=Complete job/tool-check --timeout=5m
   test "${job_uid:?}" = "$(kubectl -n kw-tool-sandbox get job/tool-check -o jsonpath='{.metadata.uid}')"
   ```

## Verification

```bash
kubectl -n kw-tool-sandbox get sandboxpool kamiwaza-sandbox -o jsonpath='{.status.conditions}'
kubectl -n kw-tool-sandbox logs job/tool-check
kubectl -n kw-tool-sandbox get pods -l kamiwaza.io/sandbox=true
```

Expected:

- The pool condition `Available` is `True` with reason `CapacityDelegated`.
- The Job log ends with `sandbox request, isolation metadata, and teardown verified`.
- After the check, no Pod has the label `kamiwaza.io/sandbox=true`.

The check calls the tool and reads the worker Pod. It verifies the labels, the `sandbox-runner` account, the disabled token, the 120-second deadline, and the absence of host namespaces and privilege. Then it waits for the worker to be deleted.

## Negative checks

Use a disposable cluster.

- Remove the digest from `managedSandboxPackageDigests` and upgrade. The controller loses its sandbox account, and the tool request fails. Restore the digest. The extension converges without recreation.
- Set `spec.sandbox.poolRef` on the Extension to a name other than `sandboxPoolRef`. Expect `Ready=False` with a message that the pool is outside administrator policy.
- From a worker Pod, connect to the Kubernetes API, another namespace, and `169.254.169.254`. NetworkPolicy must deny each connection.

## Operator gaps

- `SandboxPool` has no RuntimeClass field. The operator cannot require a stronger runtime, such as gVisor, for workers.
- `SandboxPool` has no lifetime field. The controller sets each worker deadline itself, and the operator does not enforce one.
- With `sandboxProvider: PlatformManaged`, the operator has no native extension sandbox capacity. The pool reports `SandboxProviderUnsupported`.

## Cleanup

Check `helm history` against both recorded revisions. Roll back only with administrator approval while this run's revision is still the latest deployed revision with no later revision. Otherwise review the current policy and remove only unused test entries. Never overwrite a later change. Remove the test resources below before narrowing the watch scope.

```bash
kubectl delete -f tool-check.yaml --ignore-not-found
kubectl -n kw-tool-sandbox delete extension isolated-tool
kubectl -n kw-tool-sandbox delete sandboxpool/kamiwaza-sandbox configmap/extension-bundle-249445067415 --wait=true --timeout=5m

```

The rollback removes the chart-owned sandbox Role and ServiceAccount. Keep the namespace. Delete only a pool created for this isolated test, never a shared pool.
