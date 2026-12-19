# Preview and adopt an existing installation

> [Blocked: the signed 1.3.0 chart and CRD lack the required migration confirmation.](../../VERIFICATION.md#adoption)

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

## Target release gate

**Stop with the published `v1.3.0` artifacts.** The metadata lists the source
edge, but the platform chart rejects `spec.upgradeConfirmation` and the
operator chart's CRD does not serve it. Preview alone renders. Do not grant
authority on that basis. Require a signed chart pair that accepts and serves
the confirmation for the approved edge. Never skip schema validation.

Use only the signed operator and platform chart archives and matching image inventory for the approved `1.1.0` to `1.3.0` edge. The quickstart’s `1.5.0` release is **not compatible**. Reuse its setup procedure only. Stop before installing a manager or granting adoption if the signed edge, matching pins or recovery plan is unavailable. Never override the version of another chart to pass this check.

Use absolute paths so changing directories cannot select different inputs. Set `PLATFORM_CHART` and `OPERATOR_CHART` to those verified local archives. Verify the operator digest and transport pins against the same signed artifact. Set `APPROVED_IMAGES` to the JSON from the [reviewed inventory](../reviewed-image-inventory/) for the selected capabilities. Set `PLATFORM_VALUES` and `PREVIEW_OVERLAY` to the exact private values and Preview overlay used below. Use Mike Farah yq v4 and jq. Run this before granting authority and repeat it after any input change.

```bash
set -euo pipefail
umask 077
edge=$(mktemp -d)
helm template kamiwaza "${PLATFORM_CHART:?}" -n kamiwaza-examples \
  -f "${PLATFORM_VALUES:?}" -f "${PREVIEW_OVERLAY:?}" \
  --set-string spec.upgradeConfirmation=1.3.0 >"$edge/proposed.yaml"
yq -o=json 'select(.kind=="KamiwazaPlatform" and .metadata.name=="kamiwaza")' "$edge/proposed.yaml" |
  jq -es --slurpfile approved "${APPROVED_IMAGES:?}" '
    length==1 and ($approved|length)==1 and $approved[0].spec.version=="1.3.0" and
    .[0].spec.version=="1.3.0" and .[0].spec.upgradeConfirmation==.[0].spec.version and
    (.[0].spec.images.pinned|length)>0 and
    (.[0].spec.images.pinned|sort_by(.capability,.role))==($approved[0].spec.images.pinned|sort_by(.capability,.role))'
sha256sum "$PLATFORM_CHART" "${OPERATOR_CHART:?}" "$PLATFORM_VALUES" "$PREVIEW_OVERLAY" "$APPROVED_IMAGES" >"$edge/inputs"
```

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
set -euo pipefail
test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
kubectl --context "$EXPECTED_CONTEXT" -n kamiwaza-examples get configmap,secret,service,pvc,deployment,statefulset,job \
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

```bash
sha256sum -c "${edge:?}/inputs" --status
```

For the synthetic rehearsal follow the [recorded manager grant and withdrawal](../lifecycle-journeys/#2-grant-adoption-authority). For a real source, separately freeze the installed manager revision, complete values, image digest and reviewed policy overlay before granting authority. The platform checksum alone does not approve the manager change.

The overlay [operator-values.yaml](operator-values.yaml) sets a new policy
revision and grants adoption. Use the [installed manager preview](../../operations/apply-overrides-reinstall/) with `TARGET=operator` and this overlay. Preserve the installed controller ownership, pull configuration and image pins. Stop if the complete diff changes anything outside the approved policy and withheld-kind handoff. Set `manager.adoptWithheldKinds=false` in the reviewed overlay for the preview phase. Check the approved context and pin both clients before starting that procedure.

## 3. Create platform intent in Preview mode

The overlay [adoption-values.yaml](adoption-values.yaml) sets
`spec.adoption`. Replace its `ConfigMap/core` entry with the complete resource
identity allowlist. The operator does not discover identities. An incomplete
or incorrect identity must block safely.

Use a dedicated installation, a reviewed local chart archive and an exclusive change window. This procedure creates a **new** platform. If a platform already exists, stop. Taking over a pre-existing platform needs separate approval, an ownership handoff and a tested recovery procedure. Never uninstall it to clear a Preview.

```bash
set -euo pipefail
umask 077
receipt=$(mktemp -d)
printf 'Private adoption receipt: %s\n' "$receipt"
test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
existing=$(kubectl --context "$EXPECTED_CONTEXT" -n kamiwaza-examples get kamiwazaplatform kamiwaza --ignore-not-found -o name)
test -z "$existing"
sha256sum -c "$edge/inputs" --status
cp "${PLATFORM_CHART:?Set the signed local chart archive}" "$receipt/platform.tgz"
release=(kamiwaza "$receipt/platform.tgz" --namespace kamiwaza-examples)
helm --kube-context "$EXPECTED_CONTEXT" install "${release[@]}" \
  --values "$PLATFORM_VALUES" --values "$PREVIEW_OVERLAY" --timeout=5m -o json |
  jq -er '.version' >"$receipt/revision"
kubectl --context "$EXPECTED_CONTEXT" -n kamiwaza-examples get kamiwazaplatform kamiwaza -o json |
  jq -er 'select(.metadata.annotations["meta.helm.sh/release-name"]=="kamiwaza" and .spec.adoption.mode=="Preview") | .metadata.uid' >"$receipt/created-uid"
```

Do not run `helm test` during Preview. A failed installation or missing receipt requires manual review, not automatic cleanup.

## 4. Review the preview

Set `COMPARE` to the absolute path of [compare-release.py](../../operations/apply-overrides-reinstall/compare-release.py). Use standard-library Python 3 and one exclusive change window. Record the installed release revision from step 3 and compare it with the deployed revision. Save the exact reviewed identities, source provenance and fingerprints with the approval, outside the checkout:

```bash
PREVIEW_RELEASE_REVISION=$(<"$receipt/revision")
preview() {
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kamiwaza-examples get kamiwazaplatform kamiwaza -o json |
    jq -eS 'select(.spec.adoption.mode=="Preview" and (.status.adoption.inventoryRevision|test("^[0-9a-f]{64}$"))) |
      {uid:.metadata.uid,cluster:.spec.clusterID,source:.status.adoption,requested:.spec.adoption}'
}
preview >"$receipt/reviewed.json"
test "$(jq -er .uid "$receipt/reviewed.json")" = "$(<"$receipt/created-uid")"
helm --kube-context "$EXPECTED_CONTEXT" -n kamiwaza-examples get values kamiwaza --revision "${PREVIEW_RELEASE_REVISION:?}" -o yaml >"$receipt/installed.yaml"
helm --kube-context "$EXPECTED_CONTEXT" -n kamiwaza-examples get manifest kamiwaza --revision "$PREVIEW_RELEASE_REVISION" >"$receipt/live.yaml"
transfer_args() {
  local revision
  revision=$(jq -er '.source.inventoryRevision' "$receipt/reviewed.json")
  transfer=("${release[@]}" --values "$receipt/installed.yaml" --set spec.adoption.mode=Explicit
    --set-string "spec.adoption.inventoryRevision=$revision" --set-string spec.upgradeConfirmation=1.3.0)
}
transfer_args
helm --kube-context "$EXPECTED_CONTEXT" -n kamiwaza-examples get hooks kamiwaza --revision "$PREVIEW_RELEASE_REVISION" >"$receipt/hooks.yaml"
helm template "${transfer[@]}" --is-upgrade --no-hooks >"$receipt/ordinary.yaml"
helm template "${transfer[@]}" --is-upgrade >"$receipt/next.yaml"
python3 "${COMPARE:?}" "$receipt"
test ! -s "$receipt/hooks.diff"
approval() {
  (cd "$receipt" && sha256sum reviewed.json platform.tgz installed.yaml revision created-uid live.yaml hooks.yaml next.yaml ordinary.yaml live.diff hooks.diff) |
    sha256sum | cut -d' ' -f1
}
approval
```

Compare the saved document with the supported source installation and every approved source identity. Stop if the hooks differ. Review the private `live.diff` for ordinary manifests. Only `adoption.mode`, `adoption.inventoryRevision` and `upgradeConfirmation` may change. Record the approved aggregate checksum separately.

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
test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
test "$(approval)" = "${APPROVED_PREVIEW_SHA256:?}"
preview | cmp "$receipt/reviewed.json" -
helm --kube-context "$EXPECTED_CONTEXT" -n kamiwaza-examples status kamiwaza -o json |
  jq -e --arg rev "$(<"$receipt/revision")" '.info.status=="deployed" and (.version|tostring)==$rev'
transfer_args
helm template "${transfer[@]}" --is-upgrade | cmp "$receipt/next.yaml" -
helm --kube-context "$EXPECTED_CONTEXT" upgrade "${transfer[@]}" --timeout=5m
```

If any source object changed after preview, the operator stays Blocked and
requires a new Preview.

## 6. Verify the handoff

```bash
helm --kube-context "$EXPECTED_CONTEXT" test kamiwaza --namespace kamiwaza-examples --timeout 35m
kubectl --context "$EXPECTED_CONTEXT" -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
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

After transfer, use the [complete release preview](../../operations/apply-overrides-reinstall/) to disable adoption and separately withdraw administrator approval. Preserve all unrelated settings. Never discard a transferred or previously owned platform.

Only for a disposable rehearsal that created its own platform and **never left Preview**, obtain approval to remove that platform. Preserve the source inventory. Verify the original receipt and release before uninstalling:

```bash
test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
test "$(approval)" = "${APPROVED_PREVIEW_SHA256:?}"
preview | cmp "$receipt/reviewed.json" -
test "$(jq -er .uid "$receipt/reviewed.json")" = "$(<"$receipt/created-uid")"
helm --kube-context "$EXPECTED_CONTEXT" -n kamiwaza-examples status kamiwaza -o json |
  jq -e --arg rev "$(<"$receipt/revision")" '.info.status=="deployed" and (.version|tostring)==$rev'
helm --kube-context "$EXPECTED_CONTEXT" uninstall kamiwaza --namespace kamiwaza-examples
```
