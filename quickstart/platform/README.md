# Fresh platform quickstart

> [The upgraded platform and a fresh non-FIPS development installation passed the verifier and Helm test.](../../VERIFICATION.md#quickstart)

Install one Kamiwaza platform with two Helm releases. The manager runs in
`kamiwaza-examples-system` and watches only the dedicated
`kamiwaza-examples` namespace.

The release image examples use Kamiwaza `1.5.0`. To test `develop`, use charts
and image digests from the same reviewed development build.

**Tags:** #operator #quickstart #fresh-install #namespaced #helm

The operator is under release verification. Run this workflow on a disposable
or explicitly approved cluster. It does not adopt an existing installation.

Helm is the complete install interface. Each lifecycle step is a Helm release
operation:

| Order | Chart                        | Installed by          | Owns                                                         |
| ----- | ---------------------------- | --------------------- | ------------------------------------------------------------ |
| 1     | `kamiwaza-platform-operator` | Cluster administrator | The manager, every CRD it serves, RBAC, and the admin policy |
| 2     | `kamiwaza-platform`          | Platform installer    | One `KamiwazaPlatform` and its `helm test`                   |

The `KamiwazaPlatform` is always in a different release from its CRD. Upgrade
release 1 before release 2.

## Prerequisites

- All [operator prerequisites](../README.md#common-prerequisites).
- Kubernetes `1.34` to `1.37`. The chart `kubeVersion` refuses other versions.
- Helm `4.2` or later, and `kubectl`.
- Both charts from the same verified release, or both from one pinned operator
  checkout for development testing.
- The matching manager image digest. For a source checkout, also obtain the
  three reviewed transport image digests.
- No other controller that ships the `ModelDeployment` or
  `KamiwazaExtension` CRDs. Release 1 owns those CRDs, and Helm refuses to
  install a CRD that another release or a manual apply owns.
- Registry access for the operator and platform images.
- The signed license file, if your application build enforces a license.

## 1. Set installation inputs

Set the site inputs before you select a chart source:

```bash
# In a fresh shell set private_examples to the absolute path printed during preparation.
[[ ${private_examples:?Set the private extraction root} == /* ]] || exit 1
cd "$private_examples/quickstart/platform" || exit 1
export KAMIWAZA_STORAGE_CLASS=gp3-csi
export KAMIWAZA_DOMAIN=kamiwaza-examples.example.com
export KAMIWAZA_CLUSTER_ISSUER=example-ca
```

### Release images: Kamiwaza `1.5.0`

Use both charts and the image inventory from the same signed `1.5.0` release.
This is the Kamiwaza inventory version, not a tag for each component image.

- Manager: use the image digest from the `1.5.0` operator release.
- Platform: use the `1.5.0` digest pins for Core, the frontend, identity,
  the databases, and the other platform services.
- Transport: use the `1.5.0` digest pins for the certificate signer, workload
  identity agent, and Envoy transport proxy.

Verify the release artifact as described in the
[reviewed image inventory workflow](../../production/image-inventory/).
Set `RELEASE_METADATA` to its `dist/compatibility.json`. Use `jq` to inspect
the exact platform and transport references. Do not copy this output into
the development values. The command rejects other versions:

```bash
jq -er '
  if .platformVersion == "1.5.0" then
    .reviewedImages[] | [.capability, .role, .reference] | @tsv
  else
    error("Expected the Kamiwaza 1.5.0 image inventory")
  end
' "${RELEASE_METADATA:?Set the path to the verified release metadata}"
```

Do not install images by tag alone.

```bash
export CHART_REPOSITORY=oci://registry.example.com/kamiwaza
read -rp "Helm chart version from the 1.5.0 release: " CHART_VERSION
export CHART_VERSION
chart_version_args=(--version "${CHART_VERSION:?Set the published Helm chart version}")
read -rp "1.5.0 operator image digest (sha256:...): " OPERATOR_IMAGE_DIGEST
export OPERATOR_IMAGE_DIGEST
```

### Development images: current `develop`

Record the exact `develop` commit you test. Use the charts from that checkout
and the manager image digest from its matching build. Do not use the `1.5.0`
image inventory for this test.

```bash
export CHART_REPOSITORY=/absolute/path/to/pinned/operator/charts
chart_version_args=()
read -rp "Develop operator image digest (sha256:...): " OPERATOR_IMAGE_DIGEST
export OPERATOR_IMAGE_DIGEST
```

For both paths, inspect the selected chart metadata:

```bash
helm show chart "${CHART_REPOSITORY}/kamiwaza-platform-operator" "${chart_version_args[@]}"
helm show chart "${CHART_REPOSITORY}/kamiwaza-platform" "${chart_version_args[@]}"
```

For the release path, check that the platform chart has `appVersion: 1.5.0`.

Copy the two checked-in values files, then replace their lab values together:

```bash
set -euo pipefail
umask 077
if [[ -e operator-values.local.yaml || -e platform-values.local.yaml ]]; then echo "Local values exist; stop" >&2; exit 1; fi
cp -n operator-values.yaml operator-values.local.yaml
cp -n platform-values.yaml platform-values.local.yaml
sed -i "s/example-rwo/${KAMIWAZA_STORAGE_CLASS}/g" \
  operator-values.local.yaml platform-values.local.yaml
sed -i "s/kamiwaza-examples.example.com/${KAMIWAZA_DOMAIN}/g" \
  operator-values.local.yaml platform-values.local.yaml
sed -i "s/name: example-ca/name: ${KAMIWAZA_CLUSTER_ISSUER}/" \
  operator-values.local.yaml
```

For a source chart, obtain the transport inventory from the reviewed build
for the exact `develop` commit you recorded. Confirm it matches the chart
source commit before copying any references. Add `adminPolicy.images.pinned`
to `operator-values.local.yaml` with one `platformTransport` entry for each
role: `certificateSigner`, `workloadIdentityAgent`, and `pinnedTransportProxy`.
Each entry has `capability`, `role`, and a pullable digest-pinned `reference`.
Stop if any pin is missing, all zero, or from a different build.

In `operator-values.local.yaml`, replace the example
`adminPolicy.images.allowedRepositoryPrefixes` entry with the approved registry
and repository prefixes for the selected image inventory. Include the prefixes
for the platform and transport images. Keep `requireDigests: true`.

Review the resulting files. The platform StorageClass and domain must be
allowed by the admin policy in `operator-values.local.yaml`.

## 2. Verify administrator-owned prerequisites

This is an install-only procedure on an empty, dedicated cluster. Use the [chart upgrade procedure](../../lifecycle/operator-upgrade/) for existing releases. In one Bash session, compare the approved context **before any writes**. Keep the context and kubeconfig fixed. The functions below bind both clients, including `verify.sh`, for the duration of this dedicated shell. Close the shell after verification.

```bash
set -euo pipefail
: "${EXPECTED_CONTEXT:?Set the independently approved context}"
test "$(command kubectl config current-context)" = "$EXPECTED_CONTEXT"
export EXPECTED_CONTEXT
readonly EXPECTED_CONTEXT
kubectl() { command kubectl --context "$EXPECTED_CONTEXT" --request-timeout=30s "$@"; }
helm() { command helm --kube-context "$EXPECTED_CONTEXT" "$@"; }
export -f kubectl helm
```

The operator observes these prerequisites. It does not install them.

```bash
kubectl version
kubectl get storageclass "${KAMIWAZA_STORAGE_CLASS}"
kubectl get crd certificates.cert-manager.io
kubectl get clusterissuer "${KAMIWAZA_CLUSTER_ISSUER}"
kubectl get crd modeldeployments.serving.kamiwaza.io \
  kamiwazaextensions.extensions.kamiwaza.io --ignore-not-found
```

The last command must print nothing on a fresh cluster.

The admin policy selects the `CertManager` trust policy. The operator requests
platform certificates from the named ClusterIssuer. The platform composes its
own trust bundle, so trust-manager is not a prerequisite.

The operator exposes the platform through a `ClusterIP` Service. The quickstart
does not require a Gateway, Ingress, or public DNS route.

## 3. Create namespaces and Secrets

The cluster administrator creates both namespaces before release 1, because
the manager receives Roles in the namespace it watches. The Secrets stay local
to their namespaces.

```bash
manager_ns_uid=$(kubectl create namespace kamiwaza-examples-system -o jsonpath='{.metadata.uid}')
platform_ns_uid=$(kubectl create namespace kamiwaza-examples -o jsonpath='{.metadata.uid}')

```

Use site-managed `kamiwaza-image-pull` Secrets where available. Otherwise run the following only in namespaces missing that Secret. Use a dedicated pull-only Docker configuration containing only approved registry entries for these images. Never copy your workstation configuration or a credential-helper reference.

```bash
set -euo pipefail
for namespace in kamiwaza-examples-system kamiwaza-examples; do
  existing=$(kubectl --request-timeout=15s -n "$namespace" get secret kamiwaza-image-pull --ignore-not-found -o name)
  if [[ -n $existing ]]; then continue; fi
  kubectl -n "$namespace" create secret generic kamiwaza-image-pull \
    --from-file=.dockerconfigjson="${PULL_CONFIG:?Set the dedicated pull configuration path}" \
    --type=kubernetes.io/dockerconfigjson
done

kubectl -n kamiwaza-examples create secret generic kamiwaza-license \
  --from-file=license.lic="${KAMIWAZA_LICENSE_FILE:?Set the license file path}"
```

Do not commit the generated Secrets or the Docker configuration. If your
application build does not enforce a license, skip the license Secret and
remove `spec.licenseRef` from `platform-values.local.yaml`. Each platform
references a Secret in its own namespace. Changing the reference does not
require an operator upgrade.

Set `spec.images.pullSecrets` in `platform-values.local.yaml` to the references
for this installation. The Helm test uses the same list. The manager and its
signer use credentials provisioned separately in the manager namespace.

The `kamiwaza-platform` chart can create the license and pull Secrets from
values (`secrets.license.create`, `secrets.imagePull.create`). Helm then also
stores the values in the release Secret, so this quickstart references
pre-created Secrets instead.

## 4. Install the shared manager

Release 1 installs the manager, every CRD it serves, its RBAC, and the
immutable admin policy. The Helm release namespace places the manager.
`manager.watchNamespaces` grants bounded watch authority. The quickstart uses
`ExtensionManaged` capacity and does not install an Agent Sandbox controller.
Preview the rendered release, then install it. For the [controlled outbound scenario](../../networking/outbound-access/) only, set `EGRESS_OVERLAY` to its reviewed absolute values path before preview. Leave it unset for the standard installation:

```bash
umask 077
record=$(mktemp -d)
printf 'Private installation record: %s\n' "$record"
operator_overlay=()
if [[ -n ${EGRESS_OVERLAY:-} ]]; then operator_overlay=(--values "$EGRESS_OVERLAY"); fi
helm template kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples-system \
  --values operator-values.local.yaml "${operator_overlay[@]}" \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]' \
  >"$record/operator.yaml"
```

Before installing, compare the rendered manager digest and all three
transport pins with the verified inventory for the selected release or
development build. Stop if a reference differs.

```bash
manager_revision=$(helm install kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples-system \
  --values operator-values.local.yaml "${operator_overlay[@]}" \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]' \
  --timeout=10m -o json | jq -er 'select(.info.status=="deployed") | .version')

kubectl -n kamiwaza-examples-system rollout status \
  deployment/kamiwaza-platform-operator \
  --timeout=5m
manager_uid=$(kubectl --request-timeout=15s -n kamiwaza-examples-system get deployment kamiwaza-platform-operator -o jsonpath='{.metadata.uid}')
```

If this install fails or times out, Helm keeps a failed release under the same
name and the command cannot be rerun. Read `helm status` and the manager events,
fix the cause, then run `helm uninstall kamiwaza-platform-operator -n
kamiwaza-examples-system` before retrying. Do this only for a first install
that recorded no deployed revision.

Release 1 ships its CRDs as kept release templates. `helm upgrade` applies a
schema change together with the manager that needs it, and `helm uninstall`
keeps the CRDs and every custom resource. Do not install a second extension or
model manager.

## 5. Install the platform

Release 2 renders exactly one `KamiwazaPlatform`. The chart's
`values.schema.json` comes from the served CRD schema, so Helm refuses a field
the operator does not serve. The chart provides `spec.version` and the
matching `spec.images.pinned` defaults. Do not override either one for this
quickstart. The prepared release chart sets the transport pins in operator
policy. A source install uses the transport pins you supplied in step 1.

```bash
helm template kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples \
  --values platform-values.local.yaml \
  >"$record/platform.yaml"
```

Before installing, check `spec.version` and `spec.images.pinned` in the
rendered `KamiwazaPlatform` against the selected inventory. For a release
install, `spec.version` must be `1.5.0`. For development, use the version and
pins from the same reviewed build as the charts.

```bash
# Use the independently reviewed spec.clusterID in the rendered platform.
: "${EXPECTED_CLUSTER_ID:?Set the approved cluster ID}"
INSTALL_REVISION=$(helm install kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples \
  --values platform-values.local.yaml \
  --timeout=5m -o json | jq -er 'select(.name=="kamiwaza" and .namespace=="kamiwaza-examples" and .info.status=="deployed") | .version')
platform_uid=$(kubectl --request-timeout=15s -n kamiwaza-examples get kamiwazaplatform kamiwaza -o json |
  jq -er --arg cluster "$EXPECTED_CLUSTER_ID" '
    select(.spec.clusterID==$cluster and .metadata.deletionTimestamp==null and
      .metadata.annotations["meta.helm.sh/release-name"]=="kamiwaza" and
      .metadata.annotations["meta.helm.sh/release-namespace"]=="kamiwaza-examples") |
    .metadata.uid | strings | select(length>0)')
```

Keep this installation shell and maintain exclusive access through verification. Helm does not return the created CR UID. This immediate read establishes the baseline. If another writer could have intervened, stop and reconcile against the creation audit record. Do not recover these values from a later lookup.

A finished `helm install` does not mean the platform is Ready. The operator
reconciles the platform asynchronously.

This platform declares no model. `ModelDeployment` in `serving.kamiwaza.io` is
the only served-model surface, and Core writes it when a user deploys a model.
The [model serving](../../models/declarative-serving/) scenario covers that lifecycle.

## 6. Observe convergence

```bash
kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai
kubectl -n kamiwaza-examples describe kamiwazaplatforms.platform.kamiwaza.ai kamiwaza
kubectl -n kamiwaza-examples get jobs,pods
```

A blocked platform is a result, not a signal to bypass policy. Read the stable
condition reasons and the component states:

```bash
kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{range .status.conditions[*]}{.type}{"\t"}{.status}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'
kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{range .status.components[*]}{.name}{"\t"}{.state}{"\t"}{.reason}{"\n"}{end}'
```

Correct the administrator-owned prerequisite, the admin policy, or the platform
values that the condition names.

## 7. Verify

Prove readiness with the platform release's own test. The test Pod waits for
`Ready=True` at the current `observedGeneration`:

```bash
set -euo pipefail
umask 077
context=$(kubectl config current-context)
test "$context" = "${EXPECTED_CONTEXT:?Set the independently approved context}"
helm test kamiwaza --namespace kamiwaza-examples --timeout 35m
KAMIWAZA_NAMESPACE=kamiwaza-examples KAMIWAZA_MANAGER_NAMESPACE=kamiwaza-examples-system KAMIWAZA_PLATFORM_NAME=kamiwaza ./verify.sh
test -d "${record:?Use the original private preview directory}"
test "$(kubectl --request-timeout=15s get namespace kamiwaza-examples-system -o jsonpath='{.metadata.uid}')" = "${manager_ns_uid:?}"
test "$(kubectl --request-timeout=15s -n kamiwaza-examples-system get deployment kamiwaza-platform-operator -o jsonpath='{.metadata.uid}')" = "${manager_uid:?}"
test "$(kubectl --request-timeout=15s get namespace kamiwaza-examples -o jsonpath='{.metadata.uid}')" = "${platform_ns_uid:?}"
helm -n kamiwaza-examples-system status kamiwaza-platform-operator -o json |
  jq -e --arg context "$context" --arg uid "$manager_ns_uid" --arg deployment "$manager_uid" --arg rev "${manager_revision:?}" '
    select(.name=="kamiwaza-platform-operator" and .namespace=="kamiwaza-examples-system" and
      .info.status=="deployed" and (.version|tostring)==$rev) |
    {context:$context, namespace:.namespace, namespaceUID:$uid, deploymentUID:$deployment, release:.name, revision:$rev}' >"$record/manager.json"
revision=$(helm -n kamiwaza-examples status kamiwaza -o json | jq -er 'select(.name=="kamiwaza" and .namespace=="kamiwaza-examples" and .info.status=="deployed") | .version')
test "$revision" = "${INSTALL_REVISION:?Set the revision returned by installation}"
kubectl --request-timeout=15s -n kamiwaza-examples get kamiwazaplatform kamiwaza -o json |
  jq -e --arg context "$context" --arg namespaceUID "$platform_ns_uid" --arg revision "$revision" \
    --arg uid "${platform_uid:?}" --arg cluster "${EXPECTED_CLUSTER_ID:?}" '
    select(.metadata.uid==$uid and .spec.clusterID==$cluster and .metadata.deletionTimestamp==null and
      .metadata.annotations["meta.helm.sh/release-name"]=="kamiwaza" and
      .metadata.annotations["meta.helm.sh/release-namespace"]=="kamiwaza-examples") |
    {context:$context, namespace:.metadata.namespace, namespaceUID:$namespaceUID, release:"kamiwaza", revision:$revision,
     platformUID:.metadata.uid, clusterID:.spec.clusterID}' >"$record/installation.json"
test "$(kubectl config current-context)" = "$context"
kubectl --request-timeout=15s -n kamiwaza-examples get pvc,secret -o json |
  jq -er --arg uid "$(jq -er .platformUID "$record/installation.json")" '
    .items[] | select(.metadata.labels["platform.kamiwaza.ai/uid"]==$uid) |
    [.kind,.metadata.name,.metadata.uid] | @tsv' | LC_ALL=C sort >"$record/retained.tsv"
printf 'Private installation receipt and retention inventory: %s\n' "$record"
```

`verify.sh` checks that the manager is available and the platform is Ready
at the current generation. It also checks that `status.currentVersion`
matches `spec.version`. A fresh quickstart has no `ModelDeployment` objects.

## Cleanup

Compare `retained.tsv` (kind, name, UID) against the complete provisioned claim and generated credential inventory, including any credentials with earlier ownership labels. Resolve omissions and document exceptions independently. Preserve the private receipt in the approved installation record before leaving the change window. After approved changes, update the revision from the change result and retain the previous receipt. Existing installations need an equivalent independently maintained record. Never recreate approval from the live object. Set `EXPECTED_CONTEXT`, `EXPECTED_REVISION`, `OLD_UID` and `EXPECTED_CLUSTER_ID` from that record.

Start with [Confirm the policy and capture the baseline](../../lifecycle/deletion/#1-confirm-the-policy-and-capture-the-baseline). Verify the recorded release, cluster ID, platform UID and live `RetainData` policy before uninstall. Stop if any differ. Keep the manager running until the platform finalizer completes.

## Validate changes to the inputs

Render both charts with `helm template`. This checks the chart values against
their schemas. On a disposable cluster, use server-side dry-run to check the
rendered `KamiwazaPlatform` against the served CRD. Dry-run does not test
reconciliation.

To change the platform image set, follow the
[reviewed image inventory workflow](../../production/image-inventory/).
Keep all image roles on the same reviewed set.
