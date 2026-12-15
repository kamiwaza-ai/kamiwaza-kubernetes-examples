# Organization deployment profiles

> [The three profiles passed admission. Placement and runtime behavior remain untested.](../../VERIFICATION.md#deployment-profiles)

## Purpose

Compare three postures for one organization: development, production, and restricted. Each posture is a reviewed Helm values overlay on the [quickstart](../quickstart/) releases. The directory names are organization postures, not API values. `KamiwazaPlatform.spec.profile` admits only `Full`, so every overlay sets `Full`.

**Tags:** #operator #profiles #helm #availability

## Grounded design

Helm is the complete install interface (ADR-0066). The platform owner selects the platform shape in the platform release values. The administrator sets the ceiling in the operator release values. The operator refuses a platform that asks for more than administrator policy allows.

| File                                                                 | Release  | Content                                                  |
| -------------------------------------------------------------------- | -------- | -------------------------------------------------------- |
| [development/platform-values.yaml](development/platform-values.yaml) | platform | Small posture without the catalog or application workers |
| [production/platform-values.yaml](production/platform-values.yaml)   | platform | Catalog, three application workers, three-zone spread    |
| [restricted/platform-values.yaml](restricted/platform-values.yaml)   | platform | Same platform shape as development                       |
| [restricted/operator-values.yaml](restricted/operator-values.yaml)   | operator | Narrower policy: extension sandboxes off, no telemetry   |

## Comparison

| Control                     | Development                | Production                       | Restricted                 |
| --------------------------- | -------------------------- | -------------------------------- | -------------------------- |
| Metadata catalog            | disabled                   | enabled                          | disabled                   |
| Application compute workers | 0                          | 3                                | 0                          |
| Failure domains             | cluster defaults           | `topology.kubernetes.io/zone`    | cluster defaults           |
| Zone spread and disruption  | none                       | three zones, `maxUnavailable: 1` | none                       |
| External observability      | disabled                   | disabled, see operator gaps      | disabled by policy         |
| Extension sandboxes         | quickstart policy          | quickstart policy                | disabled by policy         |
| Deletion policy             | `RetainData`               | `RetainData`                     | `RetainData`               |
| Adoption and `DeleteAll`    | not permitted              | not permitted                    | not permitted              |
| Images                      | digest-pinned by the chart | digest-pinned by the chart       | digest-pinned by the chart |

`Restricted` shows fewer enabled capabilities and no external destination. It does not claim regulatory certification.

## Prerequisites

- Releases 1 and 2 of the [quickstart](../quickstart/), and your local quickstart values files.
- The quickstart variables `CHART_REPOSITORY`, `CHART_VERSION`, and `OPERATOR_IMAGE_DIGEST`.
- For production: schedulable nodes in at least three zones, with the label `topology.kubernetes.io/zone`, and capacity for the catalog and three workers.

```bash
NS=kamiwaza-examples
QUICKSTART=../quickstart
```

## 1. Select the administrator policy

Development and production use the quickstart operator values. Restricted adds its overlay:

```bash
PROFILE=restricted
OPERATOR_OVERLAY=()
test "${PROFILE}" = restricted && OPERATOR_OVERLAY=(--values restricted/operator-values.yaml)
helm upgrade kamiwaza-platform-operator "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" --namespace kamiwaza-examples-system \
  --values "${QUICKSTART}/operator-values.local.yaml" \
  "${OPERATOR_OVERLAY[@]}" \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]'
kubectl -n kamiwaza-examples-system rollout status deployment/kamiwaza-platform-operator --timeout=5m
```

## 2. Preview and apply the posture

```bash
set -euo pipefail
preview=$(helm template kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" --namespace "${NS}" \
  --values "${QUICKSTART}/platform-values.local.yaml" \
  --values "${PROFILE}/platform-values.yaml")
test -n "$preview"
rc=0
kubectl diff --server-side -f - <<<"$preview" || rc=$?
unset preview
case $rc in
  0) echo 'No differences' ;;
  1) echo 'Review the proposed differences' ;;
  *) echo 'Preview failed; do not upgrade' >&2; exit "$rc" ;;
esac
```

Stop on any render or preview failure. Proceed only after reviewing the successful preview and confirming the intended target.

```bash
helm upgrade --install kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" --namespace "${NS}" \
  --values "${QUICKSTART}/platform-values.local.yaml" \
  --values "${PROFILE}/platform-values.yaml"
helm -n "${NS}" test kamiwaza --timeout 35m
```

Review the diff before the upgrade. `helm test` passes only when the platform is `Ready=True` for its current generation.

## 3. Verify

```bash
kubectl -n "${NS}" get kamiwazaplatform kamiwaza \
  -o custom-columns=PROFILE:.spec.profile,CATALOG:.spec.components.metadataCatalog.enabled,WORKERS:.spec.components.applicationAPI.compute.replicas,ZONES:.spec.availability.failureDomainKey,TELEMETRY:.spec.observability.mode,DELETION:.spec.deletionPolicy,POLICY:.status.adminPolicyRevision
kubectl -n "${NS}" get kamiwazaplatform kamiwaza \
  -o jsonpath='{range .status.conditions[*]}{.type}{"\t"}{.status}{"\t"}{.reason}{"\n"}{end}'
kubectl -n "${NS}" get deployments,statefulsets,poddisruptionbudgets \
  -l app.kubernetes.io/managed-by=kamiwaza-platform-operator
```

Pass criteria:

- The columns match the comparison table for the selected posture.
- `Ready=True` and `Blocked=False`.
- Production: `core-raycluster-worker` has 3 ready replicas, the catalog workloads exist, and the listed PodDisruptionBudgets carry `maxUnavailable: 1`. Run `kubectl -n "${NS}" get pods -o wide` and confirm that replicas run in different zones.
- Restricted: `status.adminPolicyRevision` is `examples-restricted-r1`.

## 4. Negative checks

Each request must fail. The operator must report it in a current-generation condition and must not create the requested child object.

```bash
helm upgrade kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" --namespace "${NS}" \
  --values "${QUICKSTART}/platform-values.local.yaml" \
  --values "${PROFILE}/platform-values.yaml" \
  --set spec.domain=unapproved.example.invalid
kubectl -n "${NS}" get kamiwazaplatform kamiwaza \
  -o jsonpath='{range .status.conditions[?(@.type=="Blocked")]}{.status}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'
```

Repeat with each of these flags, one at a time:

- `--set spec.storage.statefulClassName=unapproved-class`
- `--set spec.deletionPolicy=DeleteAll`
- `--set spec.observability.mode=External --set spec.observability.sinkRef.name=unapproved`
- `--set spec.adoption.mode=Preview`

After each check, run the step 2 `helm upgrade` again and wait for `helm test` to pass. Do not leave the platform in a refused state.

## Promotion

Promotion means you review the complete destination overlay and run step 2 with it. Never patch a development object into production. Before you promote to production, review image digests, Secret readiness, storage topology, three-zone capacity, and Gateway attachment.

## Operator gaps

- **External telemetry cannot be approved through Helm.** The operator chart schema declares `adminPolicy.observability.approvedSinks` as a list of strings. The manager policy loader decodes each entry as an object with `name`, `endpoint`, and `protocol`. An object fails the chart schema, and a string fails the loader. No Helm value can approve a sink, so `observability.mode: External` cannot become Ready.
- **No per-namespace profile ceiling.** Administrator policy is one global union for every watched namespace, and `spec.profile` admits only `Full`. The operator cannot enforce the restricted posture for one namespace while it permits the production posture in another. Use a separate operator release with its own policy for each posture that must be enforced.

## Cleanup

Return to the quickstart posture:

```bash
helm upgrade kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" --namespace "${NS}" \
  --values "${QUICKSTART}/platform-values.local.yaml"
helm upgrade kamiwaza-platform-operator "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" --namespace kamiwaza-examples-system \
  --values "${QUICKSTART}/operator-values.local.yaml" \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]'
```

A change from production back to development disables the catalog. `RetainData` keeps its PVCs. Remove retained data only through an approved lifecycle procedure.
