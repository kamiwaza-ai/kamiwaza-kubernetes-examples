# Production-secure platform

## Purpose

Declare a production-shaped platform with immutable images, existing Secret references, fail-closed authentication, platform-issued workload identity, zone-aware placement, bounded disruption, and retained data.

## Grounded design

This security contract contains no credential or certificate value. Platform owners select only administrator-approved profiles. The operator issues or references short-lived identities and never exposes key material.

Administrator policy lives in the operator chart values (`operator-values.yaml`). Tenant intent lives in `platform.yaml`. The platform pins every application image by digest with the reviewed values of the `kamiwaza-platform` chart.

Telemetry export is off in this release of the example. See [Known operator gaps](#known-operator-gaps).

## Prerequisites

- Kubernetes 1.34 or later, the operator CRDs, and cert-manager and trust-manager at the versions in `operator-values.yaml`.
- A conformant Gateway API implementation and the administrator-owned Gateway `kamiwaza-gateway` in `kw-production-secure`, with listener `https`.
- The Prometheus Operator CRDs, because `adminPolicy.observability.monitoring.enabled` is `true`.
- Nodes that carry the label `topology.kubernetes.io/zone`.
- A StorageClass. Replace `example-rwo` in both files.
- Every exact-name Secret in `platform.yaml` under `spec.secrets.existing`, plus `registry-pull` and `kamiwaza-registry-credentials`, from your secret-management system.
- Published images for the transport certificate signer and the workload identity agent. The release data carries placeholder digests for these two images. Pin the images you built or received under `adminPolicy.images.pinned`, with `capability: platformTransport` and roles `certificateSigner` and `workloadIdentityAgent`. Add their repository prefix to `adminPolicy.images.allowedRepositoryPrefixes`.

Replace all `example.invalid` values. Keep administrator values in a separately protected source. Tenant users receive only namespaced custom-resource permissions.

## Install the operator

Use the [shared operator installation](../quickstart/) with this scenario's values:

```bash
helm upgrade --install kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  --version "${CHART_VERSION}" \
  --namespace kamiwaza-examples-system \
  --values operator-values.yaml \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --rollback-on-failure \
  --timeout=10m
kubectl -n kamiwaza-examples-system rollout status deployment/kamiwaza-platform-operator --timeout=5m
```

The values set `rbac.transportManager.enabled: true`. The chart refuses `adminPolicy.transport` without it.

## Apply and observe

```bash
kubectl diff --server-side --field-manager=platform-operator-user -k .
kubectl apply --server-side --field-manager=platform-operator-user -k .
kubectl -n kw-production-secure wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=45m
kubectl -n kw-production-secure wait --for=condition=complete job/platform-policy-check --timeout=30m
kubectl -n kw-production-secure logs job/platform-policy-check
kubectl -n kw-production-secure get kamiwazaplatform kamiwaza \
  -o jsonpath='{range .status.components[*]}{.name}{"\t"}{.state}{"\t"}{.reason}{"\n"}{end}'
```

## Verification

- `Ready=True` at the current generation. The check Job prints only the condition reason and the generation. It never reads Secrets.
- Every component reports `Ready` or `DisabledByPlan`. `metadataCatalog` and `observability` report `DisabledByPlan`.
- The transport signer runs in the operator namespace, and the trust bundle exists:

```bash
kubectl -n kamiwaza-examples-system get deployment -l app.kubernetes.io/name=transport-signer
kubectl -n kw-production-secure get configmap kamiwaza-trust-bundle --show-labels
```

## Failure behavior

Storage, Gateway, and identity failures name their dependency. Transient outages stay in a waiting state and preserve data. Terminal policy errors stop until desired state changes. One dependency outage must not stop independent component convergence. Do not delete pods, remove finalizers, or patch status as recovery.

## Cleanup

```bash
kubectl -n kw-production-secure delete job/platform-policy-check kamiwazaplatform/kamiwaza
kubectl -n kw-production-secure get pvc,secret
```

`RetainData` preserves data and identity material. External Gateway, certificate, registry, and secret-management systems stay untouched.

## Known operator gaps

- External telemetry export cannot be configured through the chart. The chart schema accepts `adminPolicy.observability.approvedSinks` only as a list of names. The operator policy loader reads each entry as an object with `name`, `endpoint`, and `protocol`, and refuses a name. Until these agree, keep `observability.mode: Disabled`.
- The release data pins the certificate signer and the workload identity agent with placeholder digests. An administrator must pin real images, as the prerequisites say.
