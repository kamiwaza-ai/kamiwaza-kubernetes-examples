# Adoption rehearsal with a source fixture

> [A lab fixture transferred a claim. It did not prove a service handoff.](../../VERIFICATION.md#adoption-rehearsal)

## Purpose

Rehearse the revision-bound adoption contract without a real `1.1.0` installation. A small fixture imitates the supported source boundary. The operator previews it, refuses changes made after the preview, and then transfers only the allowlisted resources.

**Tags:** #operator #adoption #rehearsal #lifecycle

This rehearsal proves the ownership contract only. It is not release certification. To migrate a real installation, use [adoption](../adoption/). To change `spec.version` on a running platform, use [controlled platform upgrades](../platform-upgrade/). To upgrade the operator release, use [chart upgrades](../operator-upgrade/).

## Grounded design

The fixture in [adoption/](adoption/) carries the source provenance annotations `platform.kamiwaza.ai/source-version: 1.1.0` and `platform.kamiwaza.ai/source-revision: 0bd9c641fbf990e347dc7b875db7b5425aa51ec7`. The operator compatibility artifact supports only this source, with a forward-only migration to `1.3.0`. Source `1.2.0` stays blocked as `KubeRayMigrationUnpublished`.

| File                                                             | Content                                                                            |
| ---------------------------------------------------------------- | ---------------------------------------------------------------------------------- |
| [adoption/fixture.yaml](adoption/fixture.yaml)                   | Source Deployment, `core-api` Service, `legacy-core-data` PVC, one unlisted object |
| [adoption/pre-change-check.yaml](adoption/pre-change-check.yaml) | Job that proves the source Service answers                                         |
| [adoption/adoption-values.yaml](adoption/adoption-values.yaml)   | Platform overlay that requests Preview of the Service and the PVC                  |

The operator release needs adoption authority. The [adoption overlay](../adoption/operator-values.yaml) sets `operations.adoptionAllowed: true`. The platform release carries the forward-only confirmation.

## Prerequisites

- A disposable cluster with only the operator release from the [quickstart](../../quickstart/platform/). The namespace `kamiwaza-examples` must not hold a `KamiwazaPlatform`.
- Only the verified `1.3.0` operator, platform chart and image inventory matching this edge. Do not use the `1.5.0` quickstart release. Set `PLATFORM_VALUES` and `PREVIEW_OVERLAY` to the absolute paths of `../quickstart/platform-values.local.yaml` and `adoption/adoption-values.yaml`, respectively. Run the [target release gate](../adoption/#target-release-gate) before installing the manager or creating the fixture. Keep that shell and its protected inputs.
- The StorageClass `example-rwo`, or edit the fixture PVC to use your class.

```bash
NS=kamiwaza-examples
test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
```

## 1. Create the source fixture

Apply the fixture with the source field manager. Then prove that the source serves before any platform intent exists.

```bash
set -euo pipefail
umask 077
record=$(mktemp -d)
printf 'Private fixture record: %s\n' "$record"
fixture_client=(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$NS")
free=$("${fixture_client[@]}" get -k adoption --ignore-not-found -o name)
test -z "$free"
"${fixture_client[@]}" create --field-manager=legacy-helmfile -k adoption \
  -o jsonpath='{.kind}{" "}{.metadata.name}{" "}{.metadata.uid}{"\n"}' >"$record/created"
fixture_uid() {
  awk -v kind="$1" -v name="$2" '$1==kind && $2==name && NF==3 {print $3; n++} END {exit n!=1}' "$record/created"
}
fixture_version() {
  local uid
  uid=$(fixture_uid "$1" "$2") || return 1
  "${fixture_client[@]}" get "$1" "$2" -o json |
    jq -er --arg uid "${uid:?}" 'select(.metadata.uid==$uid and .metadata.deletionTimestamp==null) | .metadata.resourceVersion'
}
fixture_version Deployment legacy-core-head >/dev/null
fixture_version ConfigMap not-in-adoption-allowlist >/dev/null
fixture_version Service core-api >/dev/null
fixture_version PersistentVolumeClaim legacy-core-data >/dev/null
job=$(kubectl --context "${EXPECTED_CONTEXT:?}" create -f adoption/pre-change-check.yaml -o json)
name=$(jq -er .metadata.name <<<"$job")
uid=$(jq -er .metadata.uid <<<"$job")
printf 'Source check Job: %s UID %s\n' "$name" "$uid"
if ! kubectl --context "${EXPECTED_CONTEXT:?}" -n "$NS" wait --for=condition=complete "job/$name" --timeout=5m; then
  printf 'Stop. Inspect Job %s only after matching UID %s.\n' "$name" "$uid" >&2
  exit 1
fi
test "$uid" = "$(kubectl --context "${EXPECTED_CONTEXT:?}" -n "$NS" get job "$name" -o jsonpath='{.metadata.uid}')"
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" wait --for=jsonpath='{.status.phase}'=Bound pvc/legacy-core-data --timeout=5m
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get service/core-api pvc/legacy-core-data configmap/not-in-adoption-allowlist \
  -o custom-columns=KIND:.kind,NAME:.metadata.name,UID:.metadata.uid \
  > "$record/adoption-fixture-before.txt"
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get service/core-api pvc/legacy-core-data -o json --show-managed-fields \
  | jq -r '.items[] | .kind + "\t" + ([.metadata.managedFields[].manager] | unique | join(","))'
```

The last command lists the field managers of each allowlisted resource. Every manager must be in `allowFieldManagers` in [adoption/adoption-values.yaml](adoption/adoption-values.yaml). The PersistentVolume binder adds a manager to the PVC, for example `kube-controller-manager`. Edit the file if your cluster shows another name.

## 2. Grant adoption authority

Use a dedicated manager. Set `MANAGER_REVISION`, `MANAGER_NS_UID` and `OPERATOR_IMAGE_DIGEST` from the approved installation record. The installed release values, not another quickstart file, are the baseline. Keep both proposed changes private. Supply a fresh `RESTORE_POLICY_REVISION` approved for withdrawal.

```bash
sha256sum -c "${edge:?}/inputs" --status
manager=(helm --kube-context "$EXPECTED_CONTEXT" -n kamiwaza-examples-system)
manager_target() {
  test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace kamiwaza-examples-system -o jsonpath='{.metadata.uid}')" = "${MANAGER_NS_UID:?}"
  "${manager[@]}" status kamiwaza-platform-operator -o json |
    jq -e --arg rev "${1:?}" '.info.status=="deployed" and (.version|tostring)==$rev' >/dev/null
}
manager_target "${MANAGER_REVISION:?}"
"${manager[@]}" get values kamiwaza-platform-operator --revision "$MANAGER_REVISION" -o json >"$record/baseline.json"
jq -e --arg digest "${OPERATOR_IMAGE_DIGEST:?}" '.image.digest==$digest and (.adminPolicy.operations.adoptionAllowed // false)==false' "$record/baseline.json"
cp ../adoption/operator-values.yaml "$record/grant.yaml"
jq -n --arg revision "${RESTORE_POLICY_REVISION:?}" '{adminPolicy:{revision:$revision,operations:{adoptionAllowed:false}}}' >"$record/withdraw.yaml"
manager_args=(kamiwaza-platform-operator "$OPERATOR_CHART" -f "$record/baseline.json")
"${manager[@]}" get manifest kamiwaza-platform-operator --revision "$MANAGER_REVISION" >"$record/live.yaml"
for action in grant withdraw; do
  "${manager[@]}" template "${manager_args[@]}" --is-upgrade -f "$record/$action.yaml" >"$record/$action.rendered"
  diff -u "$record/live.yaml" "$record/$action.rendered" >"$record/$action.diff" || test "$?" = 1
done
printf '%s\n' "$EXPECTED_CONTEXT" "$MANAGER_NS_UID" "$MANAGER_REVISION" >"$record/manager.target"
sha256sum "$OPERATOR_CHART" "$record"/{manager.target,baseline.json,grant.yaml,withdraw.yaml,live.yaml,grant.rendered,withdraw.rendered} >"$record/manager.inputs"
sha256sum "$record/manager.inputs"
```

Review both diffs and all hooks privately. Require unchanged image, watches, controller ownership and pull configuration. Permit only the approved policy revisions, adoption permission and necessary RBAC. Record the approved hash separately as `MANAGER_INPUTS_SHA`. On interruption restore authority first if the grant revision is still current. Stop for administrator intervention on an unknown outcome or intervening release.

```bash
manager_change() {
  local action=$1 revision=$2
  test "$(sha256sum "$record/manager.inputs" | cut -d' ' -f1)" = "${MANAGER_INPUTS_SHA:?}"
  sha256sum -c "$record/manager.inputs" --status
  printf '%s\n' "$EXPECTED_CONTEXT" "$MANAGER_NS_UID" "$MANAGER_REVISION" | cmp "$record/manager.target" -
  if [[ $action == grant ]]; then
    sha256sum -c "$edge/inputs" --status
    test "$revision" = "$MANAGER_REVISION"
  else
    test "$action" = withdraw
    test "$revision" = "${APPROVED_GRANT_REVISION:?}"
  fi
  manager_target "$revision"
  "${manager[@]}" upgrade "${manager_args[@]}" --reset-values -f "$record/$action.yaml" --timeout=5m -o json |
    jq -er 'select(.info.status=="deployed") | .version' >"$record/$action.revision"
  manager_target "$(<"$record/$action.revision")"
  kubectl --context "$EXPECTED_CONTEXT" -n kamiwaza-examples-system rollout status deployment/kamiwaza-platform-operator --timeout=5m
}
manager_change grant "$MANAGER_REVISION"
cat "$record/grant.revision"
```

Record this returned revision independently as `APPROVED_GRANT_REVISION`. Supply it and the manager input hash to the standby administrator. Withdraw with `manager_change withdraw "$(<"$record/grant.revision")"` even if the platform preview files are gone. The frozen manager chart, target and baseline must remain available.

## 3. Create platform intent in Preview mode

```bash
sha256sum -c "$edge/inputs" --status
helm --kube-context "${EXPECTED_CONTEXT:?}" install kamiwaza "${PLATFORM_CHART:?}" \
  --namespace "${NS}" \
  --values "$PLATFORM_VALUES" \
  --values "$PREVIEW_OVERLAY"
```

Do not run `helm test`. The platform stays blocked during Preview.

## 4. Review the preview

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get kamiwazaplatform kamiwaza -o jsonpath='{.status.adoption}{"\n"}' | jq .
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get kamiwazaplatform kamiwaza \
  -o jsonpath='{range .status.conditions[*]}{.type}{"\t"}{.status}{"\t"}{.reason}{"\t"}{.observedGeneration}{"\n"}{end}'
REVISION="$(kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get kamiwazaplatform kamiwaza -o jsonpath='{.status.adoption.inventoryRevision}')"
echo "${#REVISION}"
```

Require all of these:

- `Blocked=True` with reason `AdoptionPreviewReady`.
- A 64-character inventory revision.
- `status.adoption.resources` holds exactly the Service and the PVC.
- `sourceVersion` is `1.1.0` and `sourceRevision` is `0bd9c641fbf990e347dc7b875db7b5425aa51ec7`.
- `conflictingResources` is zero or absent.

Run `helm upgrade` with the same values again. The inventory revision must not change.

## 5. Prove that a stale preview blocks transfer

Change an allowlisted resource after the preview. Then request transfer with the old revision.

```bash
service_version=$(fixture_version Service core-api)
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" annotate --field-manager=legacy-helmfile --resource-version="${service_version:?}" service core-api example.invalid/drift=after-preview
kubectl --context "$EXPECTED_CONTEXT" -n "$NS" get service core-api --show-managed-fields -o json |
  jq -e 'any(.metadata.managedFields[]; .manager=="legacy-helmfile" and
    (.fieldsV1["f:metadata"]["f:annotations"] | has("f:example.invalid/drift"))) and
    all(.metadata.managedFields[]; .manager=="legacy-helmfile" or .manager=="kube-controller-manager")'
sha256sum -c "${edge:?}/inputs" --status
helm --kube-context "${EXPECTED_CONTEXT:?}" upgrade kamiwaza "${PLATFORM_CHART:?}" \
  --namespace "${NS}" \
  --values "$PLATFORM_VALUES" \
  --values "$PREVIEW_OVERLAY" \
  --set spec.adoption.mode=Explicit \
  --set-string spec.upgradeConfirmation=1.3.0 \
  --set-string spec.adoption.inventoryRevision="${REVISION}"
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get kamiwazaplatform kamiwaza \
  -o jsonpath='{range .status.conditions[?(@.type=="Blocked")]}{.status}{"\t"}{.reason}{"\n"}{end}'
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get service core-api -o jsonpath='{.metadata.ownerReferences}{"\n"}'
```

Require `Blocked=True` with reason `AdoptionInventoryChanged`, and no owner reference on the Service. The operator never transfers a resource that changed after its preview.

Return to Preview, remove the drift with the source manager, and read the new revision:

```bash
sha256sum -c "${edge:?}/inputs" --status
helm --kube-context "${EXPECTED_CONTEXT:?}" upgrade kamiwaza "${PLATFORM_CHART:?}" \
  --namespace "${NS}" \
  --reset-values --values "$PLATFORM_VALUES" \
  --values "$PREVIEW_OVERLAY"
preview_revision() {
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$NS" get kamiwazaplatform kamiwaza -o json |
    jq -er '.metadata.generation as $g | select(.spec.adoption.mode=="Preview" and
      .status.observedGeneration==$g and (.status.adoption.transferStarted!=true) and
      (.status.adoption.transferAuthorized!=true) and any(.status.conditions[];
        .type=="Blocked" and .status=="True" and .reason=="AdoptionPreviewReady" and .observedGeneration==$g)) |
      .status.adoption.inventoryRevision | select(test("^[0-9a-f]{64}$"))'
}
```

Leave the annotation in place until the following read succeeds. If the controller is still reconciling, repeat **only the read** during a five-minute window. On timeout, stop with the annotation intact.

```bash
DRIFT_REVISION=$(preview_revision)
test "$DRIFT_REVISION" != "$REVISION"
kubectl --context "${EXPECTED_CONTEXT:?}" -n "$NS" get service core-api -o json |
  jq -e '.metadata.annotations["example.invalid/drift"]=="after-preview" and ((.metadata.ownerReferences // [])|length)==0'
```

Only after that gate, remove drift while still in Preview. Wait for a distinct revision by repeating only the final read and comparison for up to five minutes. Stop on timeout. Review the entire new inventory as in step 4 and save its approved revision separately.

```bash
test "$(preview_revision)" = "${DRIFT_REVISION:?}"
service_version=$(fixture_version Service core-api)
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" annotate --field-manager=legacy-helmfile --resource-version="${service_version:?}" service core-api example.invalid/drift-
REVISION=$(preview_revision)
test "$REVISION" != "$DRIFT_REVISION"
```

Require `AdoptionPreviewReady` before you continue. The revision represents normalized inventory contents. It can match the first revision when the contents match. If Preview reports a field-manager conflict, verify the source manager before you approve it.

## 6. Transfer explicitly

```bash
test "${APPROVED_REVISION:?}" = "${REVISION:?}"
test "$REVISION" != "${DRIFT_REVISION:?}"
test "$(preview_revision)" = "$REVISION"
sha256sum -c "${edge:?}/inputs" --status
helm --kube-context "${EXPECTED_CONTEXT:?}" upgrade kamiwaza "${PLATFORM_CHART:?}" \
  --namespace "${NS}" \
  --values "$PLATFORM_VALUES" \
  --values "$PREVIEW_OVERLAY" \
  --set spec.adoption.mode=Explicit \
  --set-string spec.upgradeConfirmation=1.3.0 \
  --set-string spec.adoption.inventoryRevision="${REVISION}"
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get kamiwazaplatform kamiwaza \
  -o jsonpath='{.status.adoption.transferStarted}{"\t"}{.status.adoption.transferAuthorized}{"\n"}'
```

Restart the manager once after `transferStarted` is `true`. Reconciliation must continue from the observed ownership.

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples-system rollout restart deployment/kamiwaza-platform-operator
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples-system rollout status deployment/kamiwaza-platform-operator --timeout=5m
helm --kube-context "${EXPECTED_CONTEXT:?}" -n "${NS}" test kamiwaza --timeout 45m
```

The expected proof is transfer of the allowed objects with their original UIDs.
If the synthetic source cannot run the migration or pass `helm test`, record
that separately. It does not qualify a real platform upgrade.

## 7. Verify

```bash
UID_NOW="$(kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get kamiwazaplatform kamiwaza -o jsonpath='{.metadata.uid}')"
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get service/core-api pvc/legacy-core-data configmap/not-in-adoption-allowlist \
  -o custom-columns=KIND:.kind,NAME:.metadata.name,UID:.metadata.uid \
  | diff "$record/adoption-fixture-before.txt" -
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get pvc legacy-core-data \
  -o jsonpath='{.metadata.labels.platform\.kamiwaza\.ai/uid}{"\t"}{.metadata.annotations.platform\.kamiwaza\.ai/adoption-revision}{"\n"}'
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get service core-api -o jsonpath='{.metadata.ownerReferences[0].uid}{"\n"}'
kubectl --context "${EXPECTED_CONTEXT:?}" -n "${NS}" get configmap not-in-adoption-allowlist -o jsonpath='{.metadata.ownerReferences}{.metadata.labels}{"\n"}'
```

Pass criteria:

- The diff is empty. The Service, the PVC, and the unlisted ConfigMap keep their UIDs.
- The PVC carries the label `platform.kamiwaza.ai/uid=${UID_NOW}` and the annotation with the transferred revision. It has no owner reference.
- The Service is controlled by the platform with UID `${UID_NOW}`.
- The unlisted ConfigMap has no owner reference and no platform label.

## Cleanup

Withdraw adoption authority before removing the two disposable objects. Require the original UIDs even if the names still match. If the initial creation stopped partway, use only the recorded identities; reconcile unknown results with the administrator. Never delete the Service or PVC as fixture cleanup.

```bash
manager_change withdraw "$(<"$record/grant.revision")"
remove_fixture() {
  local uid
  uid=$(fixture_uid "$1" "$2")
  jq -n --arg uid "${uid:?}" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
    kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s delete --raw "$3/$2" -f - >/dev/null
}
remove_fixture Deployment legacy-core-head "/apis/apps/v1/namespaces/$NS/deployments"
remove_fixture ConfigMap not-in-adoption-allowlist "/api/v1/namespaces/$NS/configmaps"
# The generated check expires automatically.
sha256sum -c "${edge:?}/inputs" --status
helm --kube-context "${EXPECTED_CONTEXT:?}" upgrade kamiwaza "${PLATFORM_CHART:?}" \
  --namespace "${NS}" \
  --values "$PLATFORM_VALUES"
```

The PVC `legacy-core-data` is retained data. Keep its creation record and use the [approved retention procedure](../retention-recovery/) for any later destruction.
