# Fresh platform quickstart

Install one Kamiwaza `1.3.0` platform with three Helm releases. The manager
runs in `kamiwaza-examples-system` and watches only the dedicated
`kamiwaza-examples` namespace.

**Tags:** #operator #quickstart #fresh-install #namespaced #helm

The operator is under release verification. Run this workflow on a disposable
or explicitly approved cluster. It does not adopt an existing installation.

Helm is the complete install interface. Each lifecycle step is a Helm release
operation:

| Order | Chart                         | Installed by          | Owns                                                         |
| ----- | ----------------------------- | --------------------- | ------------------------------------------------------------ |
| 1     | `kamiwaza-platform-bootstrap` | Cluster administrator | Gateway API definitions and the agent-sandbox controller     |
| 2     | `kamiwaza-platform-operator`  | Cluster administrator | The manager, every CRD it serves, RBAC, and the admin policy |
| 3     | `kamiwaza-platform`           | Platform installer    | One `KamiwazaPlatform` and its `helm test`                   |

The `KamiwazaPlatform` is always in a different release from its CRD. Upgrade
release 2 before release 3.

## Prerequisites

- All [operator prerequisites](../README.md#common-prerequisites).
- Kubernetes `1.34` to `1.37`. The chart `kubeVersion` refuses other versions.
- Helm `4.2` or later, and `kubectl`.
- The three charts at one reviewed release: a signed, version-pinned OCI
  release, or a reviewed local operator checkout pinned to a commit.
- The manager image digest published with the same release.
- No other controller that ships the `ModelDeployment` or
  `KamiwazaExtension` CRDs. Release 2 owns those CRDs, and Helm refuses to
  install a CRD that another release or a manual apply owns.
- Registry access for the operator and platform images.
- The signed license file, if your application build enforces a license.

## 1. Set installation inputs

For published charts, pin the chart versions and the manager image digest
supplied with your Kamiwaza release:

```bash
export CHART_REPOSITORY=oci://registry.example.com/kamiwaza
export CHART_VERSION=0.1.0
read -rp "Operator image digest (sha256:...): " OPERATOR_IMAGE_DIGEST
export KAMIWAZA_STORAGE_CLASS=gp3-csi
export KAMIWAZA_DOMAIN=kamiwaza-examples.example.com
export KAMIWAZA_CLUSTER_ISSUER=example-ca
helm show chart "${CHART_REPOSITORY}/kamiwaza-platform-operator" --version "${CHART_VERSION}"
```

For a reviewed local checkout, set `CHART_REPOSITORY` to the checkout's
`charts` directory, record the checkout commit, and omit every `--version`
flag below.

Copy the two checked-in values files, then replace their lab values together:

```bash
cp operator-values.yaml operator-values.local.yaml
cp platform-values.yaml platform-values.local.yaml
sed -i "s/example-rwo/${KAMIWAZA_STORAGE_CLASS}/g" \
  operator-values.local.yaml platform-values.local.yaml
sed -i "s/kamiwaza-examples.example.com/${KAMIWAZA_DOMAIN}/g" \
  operator-values.local.yaml platform-values.local.yaml
sed -i "s/name: example-ca/name: ${KAMIWAZA_CLUSTER_ISSUER}/" \
  operator-values.local.yaml
```

Review the resulting files. The platform StorageClass and domain must be
allowed by the admin policy in `operator-values.local.yaml`.

## 2. Verify administrator-owned prerequisites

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

The platform publishes standard Gateway API `HTTPRoute` objects onto one
administrator-owned `Gateway`. The admin policy names it `kamiwaza-gateway`, in
the platform namespace, with an HTTPS listener named `https`. Create that
Gateway and its listener certificate after step 3, with the
[Gateway API external access](../../networking/gateway-api-external-access/)
scenario or your own conformant implementation. The platform names no
implementation.

## 3. Create namespaces and Secrets

The cluster administrator creates both namespaces before release 2, because
the manager receives Roles in the namespace it watches. The Secrets stay local
to their namespaces.

```bash
kubectl create namespace kamiwaza-examples-system --dry-run=client -o yaml | kubectl apply -f -
kubectl create namespace kamiwaza-examples --dry-run=client -o yaml | kubectl apply -f -

for namespace in kamiwaza-examples-system kamiwaza-examples; do
  kubectl -n "${namespace}" create secret generic kamiwaza-image-pull \
    --from-file=.dockerconfigjson="${HOME}/.docker/config.json" \
    --type=kubernetes.io/dockerconfigjson \
    --dry-run=client -o yaml | kubectl apply --server-side -f -
done

kubectl -n kamiwaza-examples create secret generic kamiwaza-license \
  --from-file=license.lic="${KAMIWAZA_LICENSE_FILE:?Set the license file path}" \
  --dry-run=client -o yaml | kubectl apply --server-side -f -
```

Do not commit the generated Secrets or the Docker configuration. If your
application build does not enforce a license, skip the license Secret and
remove the `adminPolicy.license` block from `operator-values.local.yaml`.

The platform resource carries no pull-secret field. The admin policy names the
Secret in `adminPolicy.images.pullSecretNames`, so one place states credential
ownership.

The `kamiwaza-platform` chart can create the license and pull Secrets from
values (`secrets.license.create`, `secrets.imagePull.create`). Helm then also
stores the values in the release Secret, so this quickstart references
pre-created Secrets instead.

## 4. Install the shared manager

Release 1 installs the Gateway API definitions and the shared agent-sandbox
controller. Set `gatewayAPI.manageDefinitions=false` when another
administrator or distribution already owns the Gateway API CRDs.

```bash
helm upgrade --install kamiwaza-platform-bootstrap \
  "${CHART_REPOSITORY}/kamiwaza-platform-bootstrap" \
  --version "${CHART_VERSION}" \
  --namespace kamiwaza-examples-system \
  --set agentSandbox.namespace=kamiwaza-examples-system \
  --set agentSandbox.createNamespace=false \
  --set-json 'agentSandbox.imagePullSecrets=[{"name":"kamiwaza-image-pull"}]' \
  --rollback-on-failure \
  --timeout=10m
```

Release 2 installs the manager, every CRD it serves, its RBAC, and the
immutable admin policy. The Helm release namespace places the manager.
`manager.watchNamespaces` grants the bounded watch authority. Preview the
rendered release, then install it:

```bash
helm template kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  --version "${CHART_VERSION}" \
  --namespace kamiwaza-examples-system \
  --values operator-values.local.yaml \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]' \
  >/tmp/kamiwaza-platform-operator.yaml

helm upgrade --install kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  --version "${CHART_VERSION}" \
  --namespace kamiwaza-examples-system \
  --values operator-values.local.yaml \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]' \
  --rollback-on-failure \
  --timeout=10m

kubectl -n kamiwaza-examples-system rollout status \
  deployment/kamiwaza-platform-operator \
  --timeout=5m
```

Release 2 ships its CRDs as kept release templates. `helm upgrade` applies a
schema change together with the manager that needs it, and `helm uninstall`
keeps the CRDs and every custom resource. Do not install a second extension or
model manager.

## 5. Install the platform

Release 3 renders exactly one `KamiwazaPlatform`. The chart's
`values.schema.json` comes from the served CRD schema, so Helm refuses a field
the operator does not serve. `spec.version` and `spec.images.pinned` keep the
reviewed values the chart ships.

```bash
helm template kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  --version "${CHART_VERSION}" \
  --namespace kamiwaza-examples \
  --values platform-values.local.yaml \
  >/tmp/kamiwaza-platform.yaml

helm upgrade --install kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  --version "${CHART_VERSION}" \
  --namespace kamiwaza-examples \
  --values platform-values.local.yaml \
  --timeout=5m
```

A finished `helm upgrade` does not mean the platform is Ready. The operator
reconciles the platform asynchronously.

This platform declares no model. `ModelDeployment` in `serving.kamiwaza.io` is
the only served-model surface, and Core writes it when a user deploys a model.
The [model serving](../model-serving/) scenario covers that lifecycle.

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
helm test kamiwaza --namespace kamiwaza-examples --timeout 35m
./verify.sh
```

`verify.sh` requires an available manager Deployment, the platform `Ready`
condition, and `status.currentVersion` equal to `1.3.0`. It also lists
`ModelDeployment` objects. A fresh quickstart has none, and an empty list is
the expected result.

## Cleanup

Use the [deletion and retention](../deletion/) workflow. Remove release 3
first:

```bash
helm uninstall kamiwaza --namespace kamiwaza-examples
```

This deletes the `KamiwazaPlatform`. Under `deletionPolicy: RetainData`, its
volumes and credentials stay, and a later install of the same platform adopts
them. Do not uninstall release 2 before the platform finalizer completes.
Uninstalling release 2 keeps the CRDs and every custom resource.

## How these inputs were validated

| File                                         | Validated with                                                                                                                                                                                                                                                                                                          |
| -------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [operator-values.yaml](operator-values.yaml) | `helm template` against the operator chart, which checks `values.schema.json`. The rendered admin policy loads through the manager's policy loader. The rendered namespaced objects pass `kubectl apply --dry-run=server --validate=strict`, with namespaces substituted for ones that exist on the validating cluster. |
| [platform-values.yaml](platform-values.yaml) | `helm template` against the platform chart, which checks the CRD-generated `values.schema.json`. The rendered `KamiwazaPlatform`, test RBAC, and test Pod pass `kubectl apply --dry-run=server --validate=strict` against the served CRD.                                                                               |

Every image digest comes from the operator release's reviewed-image record,
through the platform chart defaults. To pin a different reviewed set, use the
[reviewed image inventory workflow](../reviewed-image-inventory/). Never
substitute tags or hand-edit one digest without the related release roles.
