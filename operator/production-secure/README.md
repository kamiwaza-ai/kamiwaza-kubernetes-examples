# Production-secure platform

> [The example does not qualify production security.](../../VERIFICATION.md#production-secure)

Before using these manifests, [prepare release images](../../README.md#prepare-release-images) in a private copy. Stop if any image or allowed prefix still uses `registry.example.invalid/`.

## Purpose

Declare a production-shaped platform with immutable images, existing Secret references, fail-closed authentication, platform-issued workload identity, zone-aware placement, bounded disruption, and retained data.

## Grounded design

This security contract contains no credential or certificate value. Platform owners select only administrator-approved profiles. The operator issues or references short-lived identities and never exposes key material.

Administrator policy lives in `operator-values.yaml`. Platform intent lives in
`platform.yaml`. Use only the reviewed image pins for the selected build.

This example keeps telemetry export off.

## Prerequisites

- Use the Kubernetes version, certificates, and release inputs from the [quickstart](../quickstart/).
- For external access, use an [administrator-owned front door](../../networking/gateway-api-external-access/) to the owned Envoy edge.
- The Prometheus Operator CRDs, because `adminPolicy.observability.monitoring.enabled` is `true`.
- Nodes that carry the label `topology.kubernetes.io/zone`.
- A StorageClass. Replace `example-rwo` in both files.
- Every exact-name Secret in `platform.yaml` under `spec.secrets.existing`, plus `registry-pull` and `kamiwaza-registry-credentials`, from your secret-management system.
- For source charts, add all three matching `platformTransport` pins from the quickstart. Stop if one is missing, all zero, or not pullable.

Replace all `example.invalid` values. Keep administrator values in a separately protected source. Tenant users receive only namespaced custom-resource permissions.

## Install the operator

On a dedicated test cluster, create `namespace.yaml` before installing the manager.
Add the pull Secrets in their target namespaces. Run the command with the quickstart chart inputs:

```bash
kubectl apply -f namespace.yaml
helm upgrade --install kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" \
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
set -euo pipefail
rc=0
kubectl diff --server-side --field-manager=platform-operator-user -k . || rc=$?
if ((rc > 1)); then echo 'Preview failed' >&2; exit "$rc"; fi
```

Review exit 1 as changes and 0 as no changes. Stop on any other result. Apply only after approval.

```bash
set -euo pipefail
kubectl apply --server-side --field-manager=platform-operator-user -k .
kubectl -n kw-production-secure wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=45m
# Prepare only the reviewed namespaced check permissions on this dedicated installation.
checks=$(kubectl create --dry-run=client -f policy-check.yaml -o json |
  jq -s '[.[] | if .kind == "List" then .items[] else . end]')
jq '{apiVersion:"v1",kind:"List",items:map(select(.kind != "Job"))}' <<<"$checks" |
  kubectl apply --server-side --field-manager=policy-check-admin -f -
job=$(jq '.[] | select(.kind == "Job")' <<<"$checks" | kubectl create -f - -o json)
name=$(jq -er .metadata.name <<<"$job")
uid=$(jq -er .metadata.uid <<<"$job")
kubectl -n kw-production-secure wait --for=condition=complete "job/$name" --timeout=30m
result=$(kubectl -n kw-production-secure logs "job/$name")
test "$uid" = "$(kubectl -n kw-production-secure get job "$name" -o jsonpath='{.metadata.uid}')"
kubectl -n kw-production-secure get kamiwazaplatform kamiwaza -o json |
  jq -e --argjson checked "$result" '.metadata.uid == $checked.platformUID and .metadata.generation == $checked.observedGeneration'
kubectl -n kw-production-secure get kamiwazaplatform kamiwaza \
  -o jsonpath='{range .status.components[*]}{.name}{"\t"}{.state}{"\t"}{.reason}{"\n"}{end}'
```

## Verification

- `Ready=True` at the current generation. The check Job prints only the platform UID, condition reason and generation. It never reads Secrets.
- Every component reports `Ready` or `DisabledByPlan`. `metadataCatalog` and `observability` report `DisabledByPlan`.
- The transport signer runs in the operator namespace, and the trust bundle exists:

```bash
kubectl -n kamiwaza-examples-system get deployment -l app.kubernetes.io/name=transport-signer
kubectl -n kw-production-secure get configmap kamiwaza-trust-bundle --show-labels
```

## Failure behavior

Inspect the named dependency and its reason when a component waits or is
blocked. Do not patch status or remove finalizers to bypass the condition.

## Cleanup

```bash
# The generated check Job expires automatically. Keep approved RBAC until all checks finish.
kubectl -n kw-production-secure delete kamiwazaplatform/kamiwaza
kubectl -n kw-production-secure get pvc,secret
```

`RetainData` preserves data and identity material. External Gateway, certificate, registry, and secret-management systems stay untouched.
