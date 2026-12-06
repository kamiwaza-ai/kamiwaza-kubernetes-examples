# HTTP webhook connector

## Purpose

Receive a signed webhook through the Gateway, queue it durably, deliver it to a bounded receiver, and prove that duplicate requests create one accepted result.

## Contract

- `Extension` is `extensions.kamiwaza.io/v1alpha1` with `type: connector`. It names the package digest, the public domain, the state, one existing Secret, and pass-through configuration.
- The component graph is in ConfigMap `extension-bundle-33df55e26c2f`, key `bundle.yaml`, format `extensions.kamiwaza.ai/bundle-v1alpha1`. Its bytes hash to `sha256:33df55e26c2fe7d64a181eae282f68ab949a7a4bee0439c91ac91e48f62ce308`. If you change one byte, compute the new digest and change the ConfigMap name and `spec.package.digest`.
- The `connector` component declares `route: {path: /hooks, port: 8080}`. The operator publishes an HTTPRoute for `spec.domain` on the administrator-approved Gateway. It also adds a NetworkPolicy rule that admits the Gateway namespace to port 8080.
- `spec.domain` must be in `adminPolicy.domains`. A route with no domain, or no approved Gateway, is refused.
- The connector state volume becomes a PVC with no owner reference.
- The operator uses the Secret only when it carries the binding annotations `extensions.kamiwaza.ai/bound-extension` and `extensions.kamiwaza.ai/bound-package-digest`.
- Pod labels are `kamiwaza.ai/extension` and `kamiwaza.ai/component`.

## Prerequisites

- The [shared operator quickstart](../../operator/quickstart/) is installed.
- An administrator Gateway listener for `webhook.kamiwaza.example.test` on port 443. Its `allowedRoutes` must admit namespace `kw-webhook`. Its certificate must cover that name. This example does not change the Gateway.
- The CA certificate that signs the listener certificate.
- The in-cluster Service name of the Gateway data plane. Put it in `GATEWAY_ADDRESS` in `webhook-check.yaml`.
- A default StorageClass for the receiver PVC. The connector PVC uses the first entry of `adminPolicy.storage.allowedClassNames`.
- Nodes can pull `docker.io/library/python` by digest.

Replace `webhook.kamiwaza.example.test` in `extension.yaml`, `operator-values.yaml`, and `webhook-check.yaml` if you use a different name.

## Steps

1. Record the current operator release revision. You use it to revert.

   ```bash
   helm -n kamiwaza-examples-system history kamiwaza-platform-operator --max 1
   ```

2. Create the namespace, the bound Secret, and the Gateway CA ConfigMap.

   ```bash
   kubectl apply --server-side -f namespace.yaml
   kubectl -n kw-webhook create secret generic webhook-signing \
     --from-literal=WEBHOOK_SECRET="$(openssl rand -hex 32)"
   kubectl -n kw-webhook annotate secret webhook-signing \
     extensions.kamiwaza.ai/bound-extension=webhook-connector \
     extensions.kamiwaza.ai/bound-package-digest=sha256:33df55e26c2fe7d64a181eae282f68ab949a7a4bee0439c91ac91e48f62ce308
   kubectl -n kw-webhook create configmap gateway-ca --from-file=ca.crt=/path/to/gateway-ca.crt
   ```

3. Merge the fragment into the operator release. This step changes the shared install.

   Helm replaces lists. In the fragment, make each list the union of the entries the release already has and the scenario entries:

   | Value                                          | Scenario entry                  |
   | ---------------------------------------------- | ------------------------------- |
   | `manager.watchNamespaces`                      | `kw-webhook`                    |
   | `adminPolicy.extensions.allowedNamespaces`     | `kw-webhook`                    |
   | `adminPolicy.transport.trust.targetNamespaces` | `kw-webhook`                    |
   | `adminPolicy.images.allowedRepositoryPrefixes` | `docker.io/library/`            |
   | `adminPolicy.domains.allowedDomains`           | `webhook.kamiwaza.example.test` |

   Keep `kamiwaza-examples`, the platform domain, and every other existing entry.

   ```bash
   helm upgrade kamiwaza-platform-operator <operator-chart> -n kamiwaza-examples-system \
     --reuse-values -f operator-values.yaml
   ```

4. Apply the scenario and wait for Ready.

   ```bash
   kubectl diff --server-side --field-manager=extension-owner -k .
   kubectl apply --server-side --field-manager=extension-owner -k .
   kubectl -n kw-webhook wait --for=condition=Ready extension/webhook-connector --timeout=15m
   ```

5. Run the check Job.

   ```bash
   kubectl apply --server-side --field-manager=extension-owner -f webhook-check.yaml
   kubectl -n kw-webhook wait --for=condition=Complete job/webhook-check --timeout=5m
   ```

## Verification

```bash
kubectl -n kw-webhook logs job/webhook-check
kubectl -n kw-webhook get httproute,networkpolicy,pvc
```

Expected: the log is `{"idempotencyKey": "example-event-001", "accepted": 1}` after two signed submissions. One HTTPRoute exists for the connector.

To prove outage recovery:

1. Apply `receiver-unavailable.yaml`. The receiver scales to 0.
2. Delete the completed Job, change the key `example-event-001` in `webhook-check.yaml` to a new value, and apply the Job again. The Job waits for delivery.
3. In a second shell, query the queue: `kubectl -n kw-webhook exec deploy/webhook-connector-connector-62b557d2c4 -- python -c "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8080/hooks/healthz').read().decode())"`. Expect `{"queued": 1}`.
4. Apply `receiver.yaml`. Delivery completes, and the Job reports `"accepted": 1`.

The connector stores accepted work before delivery. It retries with bounded jitter. It never logs the body or the signature.

## Cleanup

```bash
kubectl delete -f webhook-check.yaml
kubectl delete -k .
helm rollback kamiwaza-platform-operator <revision-from-step-1> -n kamiwaza-examples-system
```

`kubectl delete -k .` deletes the namespace, which removes both PVCs, the Secret, and the CA ConfigMap. To keep the data, delete only the Extension, the ConfigMap, and the check Job. The Gateway listener stays.
