# Persistent multi-service extension

> See [Persistent extension verification](../../VERIFICATION.md#persistent-extension) for observed results and unverified steps.

## Purpose

Run a two-component extension. The `api` component depends on the `worker` component. The worker writes idempotent results to a retained state volume. A bounded Job submits one workflow, evicts one worker Pod, and verifies the same durable result after replacement.

## Contract

- `Extension` is `extensions.kamiwaza.io/v1alpha1`. It names the package digest, the state, one existing Secret, and pass-through configuration. It names no image, route, or Service.
- The component graph is in a content-addressed artifact: ConfigMap `extension-bundle-<first 12 hex of the digest>`, key `bundle.yaml`, format `extensions.kamiwaza.ai/bundle-v1alpha1`. The operator verifies the SHA-256 of `bundle.yaml` against `spec.package.digest` before it renders anything.
- The operator renders one Deployment, Service, ServiceAccount, and NetworkPolicy per component. Object names are `<extension>-<component>-<10 hex>`. A component finds a sibling through the environment variable `KAMIWAZA_COMPONENT_HOST_<COMPONENT>`.
- A `state` volume becomes a PVC with no owner reference. The PVC stays after the Extension is deleted.
- The operator uses the Secret only when it carries both binding annotations: `extensions.kamiwaza.ai/bound-extension: <extension>` and `extensions.kamiwaza.ai/bound-package-digest: <digest>`.
- Pod labels are `kamiwaza.ai/extension` and `kamiwaza.ai/component`. The component NetworkPolicy admits only Pods of the same extension.

`extension.yaml` carries ConfigMap `extension-bundle-2a990e5260c7`. Its `bundle.yaml` bytes hash to `sha256:2a990e5260c71569d75d4f318e88201117a89511cf669eaafbccefdc823b0913`. If you change one byte, compute the new digest and change the ConfigMap name and `spec.package.digest`.

## Prerequisites

- The [shared operator quickstart](../../operator/quickstart/) is installed.
- The first entry of `adminPolicy.storage.allowedClassNames` is a StorageClass that provisions durable `ReadWriteOnce` volumes. The Extension does not name a class, so the operator uses that entry.
- Nodes can pull `docker.io/library/python` by digest.

## Steps

1. Record the current operator release revision. You use it to revert.

   ```bash
   helm -n kamiwaza-examples-system history kamiwaza-platform-operator --max 1
   ```

2. Create the namespace and the bound Secret. The operator release writes a Role into the namespace, so the namespace must exist first.

   ```bash
   kubectl apply --server-side -f namespace.yaml
   kubectl -n kw-persistent-extension create secret generic workflow-signing \
     --from-literal=WORKFLOW_SIGNING_KEY="$(openssl rand -hex 32)"
   kubectl -n kw-persistent-extension annotate secret workflow-signing \
     extensions.kamiwaza.ai/bound-extension=persistent-workflow \
     extensions.kamiwaza.ai/bound-package-digest=sha256:2a990e5260c71569d75d4f318e88201117a89511cf669eaafbccefdc823b0913
   ```

3. Merge the fragment into the operator release. This step changes the shared install.

   Helm replaces lists. In the fragment, make each list the union of the entries the release already has and the scenario entries:

   | Value                                          | Scenario entry            |
   | ---------------------------------------------- | ------------------------- |
   | `manager.watchNamespaces`                      | `kw-persistent-extension` |
   | `adminPolicy.extensions.allowedNamespaces`     | `kw-persistent-extension` |
   | `adminPolicy.transport.trust.targetNamespaces` | `kw-persistent-extension` |
   | `adminPolicy.images.allowedRepositoryPrefixes` | `docker.io/library/`      |

   Keep `kamiwaza-examples` and every other existing entry.

   The fragment also sets `adminPolicy.images.runAsUserByImage` for the python digest to UID `65532`. The python image runs as root. The operator renders `runAsNonRoot: true`, so without this entry the Pods fail with `CreateContainerConfigError: container has runAsNonRoot and image will run as root`. Helm merges maps, so this entry keeps the other entries of the map.

   ```bash
   helm upgrade kamiwaza-platform-operator <operator-chart> -n kamiwaza-examples-system \
     --reuse-values -f operator-values.yaml
   ```

4. Apply the scenario.

   ```bash
   kubectl diff --server-side --field-manager=extension-owner -k .
   kubectl apply --server-side --field-manager=extension-owner -k .
   kubectl -n kw-persistent-extension wait --for=condition=Ready extension/persistent-workflow --timeout=15m
   ```

5. Run the check Job after the Extension is Ready.

   ```bash
   kubectl apply --server-side --field-manager=extension-owner -f workflow-check.yaml
   kubectl -n kw-persistent-extension wait --for=condition=Complete job/workflow-check --timeout=5m
   ```

## Verification

```bash
kubectl -n kw-persistent-extension logs job/workflow-check
kubectl -n kw-persistent-extension get deploy,svc,pvc,networkpolicy
kubectl diff --server-side --field-manager=extension-owner -k .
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

```bash
kubectl delete -f workflow-check.yaml
kubectl -n kw-persistent-extension delete extension/persistent-workflow --wait=true
kubectl -n kw-persistent-extension delete configmap/extension-bundle-2a990e5260c7
helm rollback kamiwaza-platform-operator <revision-from-step-1> -n kamiwaza-examples-system
```

The state PVC has no Extension owner reference, so deleting the Extension keeps it. `kubectl delete -k .` also deletes the namespace, which removes the PVC and the Secret. To keep the data, delete only the Extension, the ConfigMap, and the check objects. Remove retained PVCs only through an approved application-data procedure.
