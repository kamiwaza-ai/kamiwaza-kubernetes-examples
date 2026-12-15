# Preview and adopt an existing installation

> [Only the ownership and revision checks were reviewed. Use an isolated source installation.](../../VERIFICATION.md#adoption)

Transfer explicitly selected resources from a supported Helmfile-managed
Kamiwaza installation to the operator without changing retained identities.

**Tags:** #operator #migration #adoption #helmfile

Adoption is not a generic import. The current release supports only the exact
`1.1.0` source at revision `0bd9c641fbf990e347dc7b875db7b5425aa51ec7`, as
published in its compatibility artifact. The `1.2.0` source remains blocked
because its active KubeRay state has no published migration evidence.

The commands use `kamiwaza-examples` so a rehearsal cannot target a default
`kamiwaza` installation accidentally. Replace it only after selecting and
recording the reviewed source namespace.

## Prerequisites

- Install only the operator release from the [quickstart](../quickstart/).
  Keep `manager.adoptWithheldKinds=false` until the approved controller and
  CRD ownership handoff. Do not install the platform release yet.
- The quickstart values copied to `operator-values.local.yaml` and
  `platform-values.local.yaml`. Edit the platform values so storage, domain,
  dependencies, Secrets, and components match the live installation.
- A `1.1.0` source installation with the KubeRay retirement tombstone.
- A database backup and a maintenance window. The `1.1.0` to `1.3.0` edge runs
  a forward-only Core database migration.

## Safety boundary

Preview is read-only. Explicit transfer requires all of these controls:

1. The installed operator's compatibility artifact supports the exact source
   version and revision.
2. The immutable admin policy sets `operations.adoptionAllowed: true`.
   The data owner confirms the forward-only target in `spec.upgradeConfirmation`.
3. `spec.adoption.allowResources` names every resource that may transfer.
4. `spec.adoption.allowFieldManagers` names every existing server-side-apply
   manager that may transfer.
5. Explicit mode carries the latest unchanged preview revision.

Do not stop Helmfile reconciliation until preview is compatible and the
handoff window begins. Do not run the legacy extension controller and the
shared manager against the same extension fields.

## 1. Freeze and inspect the source contract

From the reviewed operator release:

```bash
cat dist/compatibility.json
kubectl -n kamiwaza-examples get configmap,secret,service,pvc,deployment,statefulset,job \
  -o custom-columns=KIND:.kind,NAME:.metadata.name,UID:.metadata.uid,RESOURCE_VERSION:.metadata.resourceVersion
```

Capture PVC UIDs, Secret content hashes through an approved non-printing
procedure, service endpoints, source controller Deployments, and platform smoke
results. Never print Secret data into the migration record.

At least one allowlisted source anchor must carry both the
`platform.kamiwaza.ai/source-version` and the
`platform.kamiwaza.ai/source-revision` annotations. Conflicting or absent
provenance blocks preview.

## 2. Enable adoption authority

The overlay [operator-values.yaml](operator-values.yaml) sets a new policy
revision and grants adoption. Pass it after the complete quickstart operator
values. A partial values file alone resets the rest of the policy:

```bash
helm upgrade kamiwaza-platform-operator \
  "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples-system \
  --values ../quickstart/operator-values.local.yaml \
  --values operator-values.yaml \
  --set manager.adoptWithheldKinds=false \
  --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
  --set-json 'image.pullSecrets=["kamiwaza-image-pull"]' \
  --rollback-on-failure \
  --timeout=10m
```

## 3. Create platform intent in Preview mode

The overlay [adoption-values.yaml](adoption-values.yaml) sets
`spec.adoption`. Replace its `ConfigMap/core` entry with the complete resource
identity allowlist. The operator does not discover identities. An incomplete
or incorrect identity must block safely.

Install the platform release with the adoption block on the first install:

```bash
helm install kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples \
  --values ../quickstart/platform-values.local.yaml \
  --values adoption-values.yaml \
  --timeout=5m
```

Do not run `helm test` yet. The platform is not Ready during Preview.

If a `KamiwazaPlatform` was created earlier with `kubectl`, it has no Helm
ownership metadata. Add `--take-ownership` to the first install, and use values
that reproduce the object's spec.

## 4. Review the preview

Use one exclusive change window. Record the installed release revision from step 3 and compare it with the deployed revision. Save the exact reviewed identities, source provenance and fingerprints with the approval, outside the checkout:

```bash
set -euo pipefail
umask 077
receipt=$(mktemp -d)
preview() {
  kubectl --request-timeout=15s -n kamiwaza-examples get kamiwazaplatform kamiwaza -o json |
    jq -eS 'select(.spec.adoption.mode=="Preview" and (.status.adoption.inventoryRevision|test("^[0-9a-f]{64}$"))) |
      {uid:.metadata.uid,cluster:.spec.clusterID,source:.status.adoption,requested:.spec.adoption}'
}
preview >"$receipt/reviewed.json"
helm -n kamiwaza-examples get values kamiwaza --revision "${PREVIEW_RELEASE_REVISION:?}" -o yaml >"$receipt/installed.yaml"
printf 'Private preview: %s\n' "$receipt"
```

Compare the saved document with the supported source installation and every approved source identity. Record the approved file checksum and its release revision separately.

Require:

- A non-empty 64-character `status.adoption.inventoryRevision`.
- The expected source version and exact source revision.
- Every allowlisted identity classified and fingerprinted.
- No missing, changed, forbidden, unsupported, immutable-field-conflict, or
  unapproved-manager entry.
- No PVC UID, Secret data, endpoint, or serving-state change during repeated
  previews.

## 5. Perform explicit transfer

Before the transfer, complete the source release's controller and CRD ownership
handoff. Stop if the incumbent controllers still reconcile these kinds, or a
different release still owns their CRDs. Do not force-take CRD ownership as
part of this command. Bind Explicit mode to the current preview only after the
handoff and the data owner's confirmation. This cannot qualify a migration
without a real source installation and a tested backup.

```bash
test "$(sha256sum <"$receipt/reviewed.json" | cut -d' ' -f1)" = "${APPROVED_PREVIEW_SHA256:?}"
preview | cmp "$receipt/reviewed.json" -
helm -n kamiwaza-examples status kamiwaza -o json |
  jq -e --arg rev "$PREVIEW_RELEASE_REVISION" '.info.status=="deployed" and (.version|tostring)==$rev'
ADOPTION_REVISION=$(jq -er '.source.inventoryRevision' "$receipt/reviewed.json")
helm upgrade kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples \
  --values "$receipt/installed.yaml" \
  --set spec.adoption.mode=Explicit \
  --set-string spec.adoption.inventoryRevision="${ADOPTION_REVISION}" \
  --set-string spec.upgradeConfirmation=1.3.0 \
  --timeout=5m
```

If any source object changed after preview, the operator stays Blocked and
requires a new Preview.

## 6. Verify the handoff

```bash
helm test kamiwaza --namespace kamiwaza-examples --timeout 35m
kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{.status.currentVersion}{"\n"}'
```

- The platform reaches Ready at `1.3.0` only after the supported migration
  graph completes.
- PVC UIDs, Secret hashes, certificate identity, database contents, and public
  endpoints match the baseline.
- Managed fields transfer only for listed objects and approved field managers.
- Independent `KamiwazaExtension` roots keep their status and finalizers.
- The legacy controller remains stopped after the shared manager is
  authoritative.

A blocked or failed transfer leaves serving resources in place. Correct policy,
scope, or inventory conflicts, return to Preview, and obtain a new revision.
Never edit status or force ownership globally.

## Cleanup

After the handoff, remove the adoption block. Upgrade the platform release
with only the quickstart platform values, which set `spec.adoption.mode:
Disabled`. Withdraw `operations.adoptionAllowed` in a new admin policy
revision. Keep the installed manager's approved controller ownership and the
matching image pins.

A rehearsal that never left Preview is not destructive. To discard it, run
`helm uninstall kamiwaza --namespace kamiwaza-examples`. The default
`RetainData` policy keeps volumes and credentials.
