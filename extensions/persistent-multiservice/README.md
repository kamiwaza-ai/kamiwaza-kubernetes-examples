# Persistent multi-service extension

> [A worker recovered its result. The previous check Job passed admission. The owner checks are offline only.](../../VERIFICATION.md#persistent-extension)

## Purpose

Run a two-component extension. The `api` component depends on the `worker` component. The worker writes idempotent results to a retained state volume. A bounded Job submits one workflow, evicts one worker Pod, and verifies the same durable result after replacement.

## Contract

- `Extension` is `extensions.kamiwaza.io/v1alpha1`. It names the package digest, the state, one existing Secret, and pass-through configuration. It names no image, route, or Service.
- The component graph is in a content-addressed artifact: ConfigMap `extension-bundle-<first 12 hex of the digest>`, key `bundle.yaml`, format `extensions.kamiwaza.ai/bundle-v1alpha1`. The operator verifies the SHA-256 of `bundle.yaml` against `spec.package.digest` before it renders anything.
- The operator renders one Deployment, Service, ServiceAccount, and NetworkPolicy per component. Object names are `<extension>-<component>-<10 hex>`. A component finds a sibling through the environment variable `KAMIWAZA_COMPONENT_HOST_<COMPONENT>`.
- A `state` volume becomes a PVC with no owner reference. The PVC stays after the Extension is deleted.
- The operator uses the Secret only when it carries both binding annotations: `extensions.kamiwaza.ai/bound-extension: <extension>` and `extensions.kamiwaza.ai/bound-package-digest: <digest>`.
- Pod labels are `kamiwaza.ai/extension` and `kamiwaza.ai/component`. The component NetworkPolicy admits only Pods of the same extension.

`extension.yaml` carries ConfigMap `extension-bundle-2e5795d05fb8`. Its `bundle.yaml` bytes hash to `sha256:2e5795d05fb8a45aa3181ba08292e0244bf1694f77274386e54a42014dfaeb47`. If you change one byte, compute the new digest and change the ConfigMap name and `spec.package.digest`.

## Prerequisites

- The [shared operator quickstart](../../operator/quickstart/) is installed.
- The first entry of `adminPolicy.storage.allowedClassNames` is a StorageClass that provisions durable `ReadWriteOnce` volumes. The Extension does not name a class, so the operator uses that entry.
- Nodes can pull `docker.io/library/python` by digest.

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

2. Create the namespace and the bound Secret. The operator release writes a Role into the namespace, so the namespace must exist first.

   ```bash
   set -euo pipefail
   umask 077
   check_dir=$(mktemp -d)
   printf 'Private receipts: %s\n' "$check_dir"
   test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
   ns_uid=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s create -f namespace.yaml -o jsonpath='{.metadata.uid}')
   printf '%s\n' "$EXPECTED_CONTEXT" kw-persistent-extension "${ns_uid:?}" "$BUNDLE_DIGEST" >"$check_dir/application.target"
   check_target() {
     test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace kw-persistent-extension -o jsonpath='{.metadata.uid}')" = "$ns_uid"
   }
   (
     umask 077
     keyfile=$(mktemp)
     trap 'rm -f "$keyfile"' EXIT
     openssl rand -hex 32 | tr -d '\n' > "$keyfile"
     kubectl --context "$EXPECTED_CONTEXT" -n kw-persistent-extension create secret generic workflow-signing \
       --from-file=WORKFLOW_SIGNING_KEY="$keyfile"
   )
   kubectl --context "$EXPECTED_CONTEXT" -n kw-persistent-extension annotate secret workflow-signing \
     extensions.kamiwaza.ai/bound-extension=persistent-workflow \
     extensions.kamiwaza.ai/bound-package-digest="$BUNDLE_DIGEST"
   ```

3. Merge the fragment into the operator release. This step changes the shared install.

   Helm replaces lists. In the fragment, make each list the union of the entries the release already has and the scenario entries:

   | Value                                          | Scenario entry            |
   | ---------------------------------------------- | ------------------------- |
   | `manager.watchNamespaces`                      | `kw-persistent-extension` |
   | `adminPolicy.extensions.allowedNamespaces`     | `kw-persistent-extension` |
   | `adminPolicy.transport.trust.targetNamespaces` | `kw-persistent-extension` |
   | `adminPolicy.images.allowedRepositoryPrefixes` | `docker.io/library/`      |

   Keep `kamiwaza-examples` and every other existing entry. Use the installed administrator policy as your starting point. Merge only the required changes into a private site file outside the checkout. Preserve issuance, trust and unrelated policy. The sample `PlatformIssued` mode is for a new policy only. Review the rendered difference and record the deployed revision after upgrading.

   The fragment also sets `adminPolicy.images.runAsUserByImage` for the python digest to UID `65532`. The python image runs as root. The operator renders `runAsNonRoot: true`, so without this entry the Pods fail with `CreateContainerConfigError: container has runAsNonRoot and image will run as root`. Helm merges maps, so this entry keeps the other entries of the map.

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
   kubectl --context "$EXPECTED_CONTEXT" -n kw-persistent-extension wait --for=condition=Ready extension/persistent-workflow --timeout=15m
   ```

5. The check needs namespaced `get` on ReplicaSets and Deployments to verify the worker controller chain. Require the recorded Extension UID and one worker Deployment owned by it. Keep the application stable through the exercise. Create the check resources only after the Extension is Ready. On failure, keep the file and compare each successful UID before removing that resource. Do not run whole-file cleanup after partial creation. For a repeat, verify ownership against the creation record and remove only the previous run’s resources in `workflow-check.yaml` first. Require a different Job UID.

   ```bash
   set -euo pipefail
   umask 077
   check_target
   receipt=$(mktemp "$check_dir/check.XXXXXXXX")
   cp "$check_dir/application.target" "$receipt.target"
   printf 'Creation receipts: %s\n' "$receipt"
   export EXTENSION_UID WORKER_UID
   EXTENSION_UID=$(awk '$1=="Extension" && $2=="persistent-workflow" {print $3;n++} END {exit n!=1}' "$check_dir/application")
   WORKER_UID=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kw-persistent-extension get deployments \
     -l kamiwaza.ai/extension=persistent-workflow,kamiwaza.ai/component=worker -o json |
     jq -er --arg uid "${EXTENSION_UID:?}" '.items | select(length==1) | .[0] |
       select(any(.metadata.ownerReferences[]; .controller and .kind=="Extension" and .uid==$uid)) | .metadata.uid')
   printf '%s\n' "$EXTENSION_UID" "${WORKER_UID:?}" >"$receipt.owners"
   yq '(select(.kind=="Job").spec.template.spec.containers[0].env) = [{"name":"EXTENSION_UID","value":strenv(EXTENSION_UID)},{"name":"WORKER_UID","value":strenv(WORKER_UID)}]' workflow-check.yaml |
     kubectl --context "$EXPECTED_CONTEXT" --request-timeout=30s create -f - -o jsonpath='{.kind}{" "}{.metadata.name}{" "}{.metadata.uid}{"\n"}' >"$receipt"
   cat "$receipt"
   job_uid=$(awk '$1=="Job" && $2=="workflow-check" {print $3}' "$receipt")
   test -n "$job_uid"
   deadline=$((SECONDS + 300))
   while :; do
     status=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kw-persistent-extension get job/workflow-check -o json |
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
kubectl --context "$EXPECTED_CONTEXT" -n kw-persistent-extension logs job/workflow-check
kubectl --context "$EXPECTED_CONTEXT" -n kw-persistent-extension get deploy,svc,pvc,networkpolicy
kubectl --context "$EXPECTED_CONTEXT" diff --server-side --field-manager=extension-owner -k .
```

Expected:

- The Job log ends with `one idempotent workflow survived worker replacement`.
- The operator starts `worker` first, then `api`.
- One PVC exists for the worker state volume.
- The final `kubectl diff` reports no change.

The Job checks that a fresh workflow ID is absent, then requires creation (201), replay (200) and the identical stored result after replacement. The Job uses the Eviction API for one bounded disruption. It does not delete a controller, finalizer, PVC, or Extension.

## Failure and recovery

Use a disposable cluster for these checks.

- Remove the binding annotation from the Secret. Expect `Ready=False` with a message that the Secret is not administrator-bound. Restore the annotation. The Extension becomes Ready again without new PVCs.
- Make the StorageClass unable to provision. Expect the worker to wait for its PVC. Restore the StorageClass. The same PVC and workflow ID resume without duplicate processing.
- Restart the operator. It must not recreate or adopt the PVC under a new identity.

## Cleanup

If application creation failed before the check stage, set `check_dir` to the original private directory. Export the approved `EXPECTED_CONTEXT` and run only `bash ../remove-check.sh kw-persistent-extension "$check_dir/application"` for the recorded successes. If the record is empty or the outcome is unknown, reconcile with the administrator before retrying. Do not infer ownership from live names.

Check `helm --kube-context "$EXPECTED_CONTEXT" history` against both recorded revisions. Use `manager_check "$APPROVED_UPGRADE_REVISION"` again before rollback. Run `"${manager[@]}" rollback kamiwaza-platform-operator "$MANAGER_REVISION" --wait --timeout=10m` only with administrator approval while this run's revision is still the latest deployed revision with no later revision. Otherwise review the current policy and remove only unused test entries. Never overwrite a later change. Remove the test resources below before narrowing the watch scope. Check the original Extension and bundle identities first. An expired Job needs no removal. A changed identity stops cleanup. Never proceed after a failed receipt check.

```bash
set -euo pipefail
export EXPECTED_CONTEXT
bash ../remove-check.sh kw-persistent-extension "${receipt:?Set the original check receipt}"
bash ../remove-check.sh kw-persistent-extension "${check_dir:?Set the original directory}/application"
```

The state PVC has no Extension owner reference, so deleting the Extension keeps it. Deleting the entire Kustomization also deletes the namespace, which removes the PVC and the Secret. To keep the data, delete only the Extension, the ConfigMap, and the check objects. Remove retained PVCs only through an approved application-data procedure.
