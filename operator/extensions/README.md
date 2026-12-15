# Independent extension lifecycle

> [The sample served protected requests and recovered after a digest mismatch.](../../VERIFICATION.md#independent-extensions)

Before using these manifests, [prepare release images](../../README.md#prepare-release-images) in a private copy. Stop if any image or allowed prefix still uses `registry.example.invalid/`.

Apply one native `Extension` through the extension controller in the shared manager.

**Tags:** #operator #extensions #shared-manager #network-policy

## Contract

- `Extension` is `extensions.kamiwaza.io/v1alpha1`. It names a pinned artifact by `spec.package.digest`. It does not declare its components.
- The artifact is a component graph (`bundle.yaml`, format `extensions.kamiwaza.ai/bundle-v1alpha1`). It is delivered in the extension's namespace as ConfigMap `extension-bundle-<first 12 hex characters of the digest>`, key `bundle.yaml`.
- The operator verifies the SHA-256 of the ConfigMap content against the digest before it renders anything. A different content never matches.
- `spec.state` is `running`, `paused`, or `stopped`. `stopped` scales the workloads to zero and keeps every record, credential, and volume.
- A component route needs `spec.domain`. Administrator policy (`adminPolicy.domains`) must approve the domain.

`KamiwazaExtension` is the frozen legacy kind. The application writes it for App Garden installs. Do not author new `KamiwazaExtension` objects.

## Prerequisites

- The [quickstart](../quickstart/) manager watches `kamiwaza-examples`, and its policy sets `adminPolicy.extensions.platformNamespace: kamiwaza-examples`.
- The quickstart domain is `kamiwaza-examples.example.com`. If you changed it, change `spec.domain` in `extension.yaml`.
- Image policy approves the component image, and the namespace has the pull Secret for it. The bundle uses the reviewed `frontend` image of the release as a stand-in web application.

## Files

| Path                 | Purpose                                                 |
| -------------------- | ------------------------------------------------------- |
| `bundle.yaml`        | The component graph: one `web` component with one route |
| `extension.yaml`     | The `Extension` that pins the digest of `bundle.yaml`   |
| `kustomization.yaml` | Generates the artifact ConfigMap with its exact name    |

## Change the bundle

Edit `bundle.yaml`, then compute the new digest:

```bash
sha256sum bundle.yaml
```

Put `sha256:<hex>` in `extension.yaml` under `spec.package.digest`. Put `extension-bundle-<first 12 hex characters>` in `kustomization.yaml` as the ConfigMap name.

## Apply

```bash
set -euo pipefail
rc=0
kubectl diff --server-side --field-manager=platform-operator-user -k . || rc=$?
if ((rc > 1)); then echo 'Preview failed' >&2; exit "$rc"; fi
```

Review exit 1 as changes and 0 as no changes. Stop on any other result. Apply only after approval.

```bash
kubectl apply --server-side --field-manager=platform-operator-user -k .
```

The extension is an independent aggregate root. Its controller alone owns extension status and derived workloads. Applying it must not roll platform workloads or change `KamiwazaPlatform` status.

## Observe

```bash
kubectl -n kamiwaza-examples get extensions.extensions.kamiwaza.io example-web \
  -o jsonpath='{.status.resolvedDigest}{"\n"}{range .status.conditions[*]}{.type}{"\t"}{.status}{"\t"}{.reason}{"\n"}{end}'
kubectl -n kamiwaza-examples wait --for=condition=Ready \
  extensions.extensions.kamiwaza.io/example-web --timeout=10m
kubectl -n kamiwaza-examples get deployment,service,networkpolicy \
  -l kamiwaza.ai/extension=example-web
kubectl -n kamiwaza-examples get extension example-web -o jsonpath='{.status.routes}{"\n"}'
```

Expected: `ArtifactVerified` is `True` with reason `DigestVerified`, and `Ready` is `True`.

If policy refuses the image, the namespace, the domain, or another requested capability, a condition names it. Correct the bundle or the administrator policy. Do not add permissions to the shared manager ad hoc.

## Verify artifact pinning

On a disposable extension, change one byte without changing the declared
digest. Put the altered bundle on the ConfigMap under the same field manager.

```bash
CONFIGMAP=$(kubectl kustomize . | awk '/^  name: extension-bundle-/{print $2}')
kubectl -n kamiwaza-examples create configmap "${CONFIGMAP}" \
  --from-literal=bundle.yaml='invalid-for-the-declared-digest' --dry-run=client -o yaml |
  kubectl apply --server-side --field-manager=platform-operator-user -f -
kubectl -n kamiwaza-examples wait --timeout=5m \
  --for=jsonpath='{.status.conditions[?(@.type=="ArtifactVerified")].reason}'=DigestMismatch \
  extension/example-web
kubectl apply --server-side --field-manager=platform-operator-user -k .
kubectl -n kamiwaza-examples wait --for=condition=Ready extension/example-web --timeout=10m
```

Expected: reason `DigestMismatch`. The last command restores the artifact, and the extension returns to Ready.

## Verify root isolation

Record the platform generation, delete the extension, and verify the platform root is unchanged:

```bash
kubectl -n kamiwaza-examples get kamiwazaplatform kamiwaza \
  -o custom-columns=NAME:.metadata.name,GENERATION:.metadata.generation
kubectl delete -k .
kubectl -n kamiwaza-examples get kamiwazaplatform kamiwaza \
  -o custom-columns=NAME:.metadata.name,GENERATION:.metadata.generation
kubectl -n kamiwaza-examples get deployment,service -l kamiwaza.ai/extension=example-web
```

Deleting the extension removes only its children. It does not delete the platform or model resources. State volumes, if a bundle declares them, stay after deletion.
