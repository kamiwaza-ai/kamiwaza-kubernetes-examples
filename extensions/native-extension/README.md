# Independent extension lifecycle

> [The repinned development frontend reached Ready and recovered from a digest mismatch on k3s.](../../VERIFICATION.md#independent-extensions)

Before using these manifests, [prepare release images](../../README.md#prepare-release-images) in a private copy. Stop if any image or allowed prefix still uses `registry.example.invalid/`.

Use a dedicated disposable quickstart namespace and manager under an exclusive change window. Never run this fault on shared resources. Create one native `Extension` through the extension controller in the shared manager.

**Tags:** #operator #extensions #shared-manager #network-policy

## Contract

- `Extension` is `extensions.kamiwaza.io/v1alpha1`. It names a pinned artifact by `spec.package.digest`. It does not declare its components.
- The artifact is a component graph (`bundle.yaml`, format `extensions.kamiwaza.ai/bundle-v1alpha1`). It is delivered in the extension's namespace as ConfigMap `extension-bundle-<first 12 hex characters of the digest>`, key `bundle.yaml`.
- The operator verifies the SHA-256 of the ConfigMap content against the digest before it renders anything. A different content never matches.
- `spec.state` is `running`, `paused`, or `stopped`. `stopped` scales the workloads to zero and keeps every record, credential, and volume.
- A component route needs `spec.domain`. Administrator policy (`adminPolicy.domains`) must approve the domain.

`KamiwazaExtension` is the frozen legacy kind. The application writes it for App Garden installs. Do not author new `KamiwazaExtension` objects.

## Prerequisites

- The [quickstart](../../quickstart/platform/) manager watches `kamiwaza-examples`, and its policy sets `adminPolicy.extensions.platformNamespace: kamiwaza-examples`.
- The quickstart domain is `kamiwaza-examples.example.com`. If you changed it, change `spec.domain` in `extension.yaml`.
- Image policy approves the component image, and the namespace has the pull Secret for it. The bundle uses the reviewed `frontend` image of the release as a stand-in web application.

## Files

| Path                 | Purpose                                                 |
| -------------------- | ------------------------------------------------------- |
| `bundle.yaml`        | The component graph: one `web` component with one route |
| `extension.yaml`     | The `Extension` that pins the digest of `bundle.yaml`   |
| `kustomization.yaml` | Generates the artifact ConfigMap with its exact name    |

## Change the bundle

After any edit, **including mirror preparation**, update both pins in the private copy. From `extensions/native-extension`, use Mike Farah yq v4:

```bash
set -euo pipefail
umask 077
hash=$(sha256sum bundle.yaml | cut -d' ' -f1)
export digest=sha256:$hash CONFIGMAP=extension-bundle-${hash:0:12}
yq -i '.spec.package.digest=strenv(digest)' extension.yaml
yq -i '.configMapGenerator[0].name=strenv(CONFIGMAP)' kustomization.yaml
check_bundle() {
  test "sha256:$(sha256sum bundle.yaml | cut -d' ' -f1)" = "$digest"
  test "$(yq .spec.package.digest extension.yaml)" = "$digest"
  test "$(yq '.configMapGenerator[0].name' kustomization.yaml)" = "$CONFIGMAP"
}
check_bundle
```

## Apply

Use `EXPECTED_CONTEXT` and `EXTENSION_NS_UID` from the installation record. Stop on an existing object or consumer. Keep the original bundle and this shell for recovery.

```bash
ext=(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=20s -n kamiwaza-examples)
check_namespace() {
  test "$("${ext[@]}" get namespace kamiwaza-examples -o jsonpath='{.metadata.uid}')" = "${EXTENSION_NS_UID:?}"
}
consumers() {
  check_namespace
  "${ext[@]}" get extensions.extensions.kamiwaza.io -o json |
    jq -e --arg digest "$digest" --arg uid "$1" '
      [.items[] | select(.spec.package.digest==$digest) | .metadata.uid] == (if $uid=="" then [] else [$uid] end)' >/dev/null
}
consumers ''
"${ext[@]}" create --dry-run=server -k . -o name
```

Review both objects. Run only after approval. On partial creation keep each returned UID and stop for individual reconciliation. Never reapply over a pre-existing object.

```bash
check_bundle
consumers ''
created=$(mktemp)
printf 'Creation record: %s\n' "$created"
"${ext[@]}" create --field-manager=platform-operator-user -k . \
  -o jsonpath='{.kind}{" "}{.metadata.name}{" "}{.metadata.uid}{"\n"}' >"$created"
created_uid() {
  awk -v k="$1" -v name="$2" '$1==k && $2==name && NF==3 {print $3;n++} END {exit n!=1}' "$created"
}
EXT_UID=$(created_uid Extension example-web)
CM_UID=$(created_uid ConfigMap "$CONFIGMAP")
```

The extension is an independent aggregate root. Its controller alone owns extension status and derived workloads. Applying it must not roll platform workloads or change `KamiwazaPlatform` status.

## Observe

```bash
kubectl --context "$EXPECTED_CONTEXT" -n kamiwaza-examples get extensions.extensions.kamiwaza.io example-web \
  -o jsonpath='{.status.resolvedDigest}{"\n"}{range .status.conditions[*]}{.type}{"\t"}{.status}{"\t"}{.reason}{"\n"}{end}'
kubectl --context "$EXPECTED_CONTEXT" -n kamiwaza-examples wait --for=condition=Ready \
  extensions.extensions.kamiwaza.io/example-web --timeout=10m
kubectl --context "$EXPECTED_CONTEXT" -n kamiwaza-examples get deployment,service,networkpolicy \
  -l kamiwaza.ai/extension=example-web
kubectl --context "$EXPECTED_CONTEXT" -n kamiwaza-examples get extension example-web -o jsonpath='{.status.routes}{"\n"}'
```

Expected: `ArtifactVerified` is `True` with reason `DigestVerified`, and `Ready` is `True`.

If policy refuses the image, the namespace, the domain, or another requested capability, a condition names it. Correct the bundle or the administrator policy. Do not add permissions to the shared manager ad hoc.

## Verify artifact pinning

Change only the recorded bundle in the exclusive namespace. The function tests its previous contents and UID in the same patch. If the wait fails, restore the original before stopping. If interrupted, use `replace_bundle fault bundle.yaml` with the original files and identities. Never change a shared bundle.

```bash
replace_bundle() {
  check_bundle
  consumers "${EXT_UID:?}"
  jq -n --arg uid "${CM_UID:?}" --rawfile old "$1" --rawfile new "$2" '
    [{op:"test",path:"/metadata/uid",value:$uid},{op:"test",path:"/data/bundle.yaml",value:$old},
     {op:"replace",path:"/data/bundle.yaml",value:$new}]' |
    "${ext[@]}" patch configmap "$CONFIGMAP" --type=json --patch-file=/dev/stdin
}
printf '%s' invalid-for-the-declared-digest >fault
replace_bundle bundle.yaml fault
rc=0
kubectl --context "$EXPECTED_CONTEXT" -n kamiwaza-examples wait --timeout=5m \
  --for=jsonpath='{.status.conditions[?(@.type=="ArtifactVerified")].reason}'=DigestMismatch \
  extension/example-web || rc=$?
replace_bundle fault bundle.yaml
kubectl --context "$EXPECTED_CONTEXT" -n kamiwaza-examples wait --for=condition=Ready extension/example-web --timeout=10m
test "$rc" = 0
```

## Verify root isolation

Compare the platform UID and generation before and after removing this run's objects. Require the Extension to disappear before checking for remaining consumers. Stop on replacement, an unknown result or another reference.

```bash
remove_created() {
  jq -n --arg uid "${1:?}" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
    "${ext[@]}" delete --raw "$2" -f - >/dev/null
}
consumers "${EXT_UID:?}"
platform_before=$("${ext[@]}" get kamiwazaplatform kamiwaza -o jsonpath='{.metadata.uid}:{.metadata.generation}')
remove_created "$EXT_UID" /apis/extensions.kamiwaza.io/v1alpha1/namespaces/kamiwaza-examples/extensions/example-web
kubectl --context "$EXPECTED_CONTEXT" -n kamiwaza-examples wait --for=delete extension/example-web --timeout=5m
consumers ''
remove_created "$CM_UID" "/api/v1/namespaces/kamiwaza-examples/configmaps/$CONFIGMAP"
test "$("${ext[@]}" get kamiwazaplatform kamiwaza -o jsonpath='{.metadata.uid}:{.metadata.generation}')" = "$platform_before"
"${ext[@]}" get deployment,service -l kamiwaza.ai/extension=example-web
```

Deleting the extension removes only its children. It does not delete the platform or model resources. State volumes, if a bundle declares them, stay after deletion.
