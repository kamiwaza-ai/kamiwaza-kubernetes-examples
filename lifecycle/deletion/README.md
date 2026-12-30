# Delete a platform and retain data

> [An isolated reinstall preserved 26 retained objects, both databases, sign-in and workroom access decisions.](../../VERIFICATION.md#deletion)

Uninstall the platform release with the default `RetainData` policy. Verify that PVCs, generated Secrets, database contents, and independent extension and model roots stay. Then install the release again and verify that the new platform uses the retained data.

**Tags:** #operator #deletion #retention #recovery

This workflow deletes the `KamiwazaPlatform` and its stateless children. The platform is unavailable until the reinstall is Ready. Run it only on a disposable installation or with current backups and an approved recovery plan. For `RetainAll` and `DeleteAll`, use [retention and recovery](../retention-recovery/).

## How deletion works

Helm is the complete install interface (ADR-0066). `helm uninstall` of the platform release deletes the `KamiwazaPlatform`. The operator finalizer then applies `spec.deletionPolicy`:

| Policy       | Result                                                                                                                                       |
| ------------ | -------------------------------------------------------------------------------------------------------------------------------------------- |
| `RetainData` | Default. Deletes stateless owned children. Keeps PVCs, generated and referenced Secrets, database contents, and extension and model roots.   |
| `RetainAll`  | Orphans every platform child for inspection or later transfer.                                                                               |
| `DeleteAll`  | Also deletes retained PVCs and Secrets labeled with the exact platform UID. Needs administrator policy, an RBAC overlay, and a confirmation. |

Uninstall removes the selected `KamiwazaPlatform` root. The independent `Extension`, `KamiwazaExtension` and `ModelDeployment` roots survive every platform deletion policy. The policy controls the fate of platform children, PVCs and generated Secrets.

A reinstall with the same `spec.clusterID` binds retained data to the new platform. The operator relabels retained PVCs and Secrets that carry the same `platform.kamiwaza.ai/cluster-id` with the new platform UID. It reuses each existing generated Secret by name and never rewrites its data.

## Prerequisites

- The [quickstart](../../quickstart/platform/) platform release `kamiwaza` is installed in namespace `kamiwaza-examples`, reports `Ready=True`, and its values declare `spec.clusterID`.
- Keep the complete installed platform values, including all overlays, in a private `platform-values.local.yaml` outside the checkout. Keep an exclusive change window through deletion. Set `EXPECTED_CONTEXT`, `OLD_UID`, `EXPECTED_REVISION` and `EXPECTED_CLUSTER_ID` from the approved installation record, never from a fresh lookup.
- GNU timeout and a positive site-sized `DB_DEADLINE` in seconds for each database command. Exit 124 or 137 is a timeout, not a valid reading. Stop on any failed or empty query.
- Set `RETAINED_INVENTORY` to the approved, complete `retained.tsv` from installation. Reconcile legitimate additions against the approved installation changes. Never derive the expected list from a deletion-time selector. An old-label credential requires administrator reconciliation before uninstall.
- Permission to `exec` into the database pods, to read the PostgreSQL system identifier.

## 1. Confirm the policy and capture the baseline

```bash
set -euo pipefail
umask 077
[[ ${DB_DEADLINE:?} =~ ^[1-9][0-9]*$ ]]
baseline=$(mktemp -d)
printf 'Private retention baseline: %s\n' "$baseline"
NS=kamiwaza-examples
check_install() {
  test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
  helm --kube-context "$EXPECTED_CONTEXT" -n "$NS" status kamiwaza -o json |
    jq -e --arg revision "${EXPECTED_REVISION:?}" '
      .info.status == "deployed" and (.version | tostring) == $revision' >/dev/null
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NS" get kamiwazaplatform kamiwaza -o json |
    jq -e --arg uid "${OLD_UID:?}" --arg cluster "${EXPECTED_CLUSTER_ID:?}" '
      .metadata.uid == $uid and .spec.clusterID == $cluster and .spec.deletionPolicy == "RetainData"' >/dev/null
}
retained() {
  local kind name uid owner=${1:?}
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NS" get pvc,secret -l "platform.kamiwaza.ai/uid=$owner" -o json |
    jq -er '.items[] | [.kind,.metadata.name,.metadata.uid] | @tsv' | LC_ALL=C sort >"$baseline/actual.tsv" || return 1
  cmp "$baseline/expected.tsv" "$baseline/actual.tsv" || return 1
  while IFS=$'\t' read -r kind name uid; do
    [[ $kind == PersistentVolumeClaim || $kind == Secret ]] || return 1
    kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NS" get "$kind" "${name:?}" -o json |
      jq -er --arg owner "$owner" --arg uid "${uid:?}" '
        select(.metadata.uid==$uid and .metadata.deletionTimestamp==null and .metadata.labels["platform.kamiwaza.ai/uid"]==$owner) |
        [.kind,.metadata.name,.metadata.uid] | @tsv' || return 1
  done <"$baseline/expected.tsv"
}
check_install
LC_ALL=C sort "${RETAINED_INVENTORY:?}" >"$baseline/expected.tsv"
grep -q '^PersistentVolumeClaim[[:space:]]' "$baseline/expected.tsv"
grep -q '^Secret[[:space:]]' "$baseline/expected.tsv"
retained "$OLD_UID" >"$baseline/deletion-retained-before.txt"
cmp "$baseline/expected.tsv" "$baseline/deletion-retained-before.txt"
timeout -k 5s "${DB_DEADLINE:?}" kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "${NS}" exec core-postgres-0 -- \
  psql -U core -d postgres -tAc 'select system_identifier from pg_control_system()' \
  > "$baseline"/deletion-core-db-before.txt
timeout -k 5s "${DB_DEADLINE:?}" kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "${NS}" exec keycloak-postgres-0 -- \
  psql -U keycloak -d postgres -tAc 'select system_identifier from pg_control_system()' \
  > "$baseline"/deletion-identity-db-before.txt
test -s "$baseline"/deletion-core-db-before.txt
test -s "$baseline"/deletion-identity-db-before.txt
kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "${NS}" get kamiwazaextensions.extensions.kamiwaza.ai,extensions.extensions.kamiwaza.ai,modeldeployments.serving.kamiwaza.ai \
  -o custom-columns=KIND:.kind,NAME:.metadata.name,UID:.metadata.uid \
  > "$baseline"/deletion-roots-before.txt
```

Require `POLICY` to be `RetainData`. The PostgreSQL system identifier is created once by `initdb`. The same value after recovery proves that the database was not initialized again.

## 2. Uninstall the platform release

Do not uninstall the operator release first. The manager must run the platform finalizer.

```bash
check_install
retained "$OLD_UID" | cmp "$baseline/expected.tsv" -
helm --kube-context "$EXPECTED_CONTEXT" -n "${NS}" uninstall kamiwaza
kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "${NS}" get kamiwazaplatform kamiwaza --ignore-not-found \
  -o jsonpath='{range .status.retainedResources[*]}{.identity.kind}{"\t"}{.identity.name}{"\t"}{.reason}{"\n"}{end}'
kubectl --context "$EXPECTED_CONTEXT" -n "${NS}" wait --for=delete kamiwazaplatform/kamiwaza --timeout=10m
```

The optional inventory read prints nothing if deletion has completed. Other API errors stop the procedure. Never remove the finalizer by hand.

## 3. Verify retention and isolation

```bash
retained "$OLD_UID" >"$baseline/deletion-retained-after.txt"
diff "$baseline"/deletion-retained-before.txt "$baseline"/deletion-retained-after.txt
kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "${NS}" get kamiwazaextensions.extensions.kamiwaza.ai,extensions.extensions.kamiwaza.ai,modeldeployments.serving.kamiwaza.ai \
  -o custom-columns=KIND:.kind,NAME:.metadata.name,UID:.metadata.uid \
  > "$baseline"/deletion-roots-after.txt
diff "$baseline"/deletion-roots-before.txt "$baseline"/deletion-roots-after.txt
kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "${NS}" get deployments -l app.kubernetes.io/managed-by=kamiwaza-platform-operator
```

Both diffs must be empty. The API can remove the platform before garbage collection finishes. Wait for the old platform workloads and Pods to disappear before reusing the retained volumes. Check owner UIDs, not names alone. Leave independent extension and model children in place. Do not force deletion to shorten the edge drain.

## 4. Recover

Install the platform release again with the same chart package and values. Set `PLATFORM_CHART` to the installed chart package recorded at installation, and `RECOVERY_VALUES` to the private `platform-values.local.yaml`.

```bash
helm --kube-context "$EXPECTED_CONTEXT" install kamiwaza "${PLATFORM_CHART:?Set the recorded installed chart path}" \
  --namespace "${NS}" \
  --values "${RECOVERY_VALUES:?Set the private complete platform values path}"
helm --kube-context "$EXPECTED_CONTEXT" -n "${NS}" test kamiwaza --timeout 35m
NEW_UID="$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "${NS}" get kamiwazaplatform kamiwaza -o jsonpath='{.metadata.uid}')"
test "${NEW_UID:?}" != "${OLD_UID}"
retained "$NEW_UID" | cmp "$baseline/expected.tsv" -
```

`helm test` passes only when the platform reports `Ready=True` for its current generation.

## 5. Verify recovery

```bash
kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "${NS}" get pvc,secret -l "platform.kamiwaza.ai/uid=${NEW_UID}" \
  -o custom-columns=KIND:.kind,NAME:.metadata.name,UID:.metadata.uid
kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "${NS}" get pvc,secret -l "platform.kamiwaza.ai/uid=${OLD_UID}" -o name
timeout -k 5s "${DB_DEADLINE:?}" kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "${NS}" exec core-postgres-0 -- \
  psql -U core -d postgres -tAc 'select system_identifier from pg_control_system()' \
  | diff "$baseline"/deletion-core-db-before.txt -
timeout -k 5s "${DB_DEADLINE:?}" kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "${NS}" exec keycloak-postgres-0 -- \
  psql -U keycloak -d postgres -tAc 'select system_identifier from pg_control_system()' \
  | diff "$baseline"/deletion-identity-db-before.txt -
```

Pass criteria:

- Every PVC and Secret UID from `"$baseline"/deletion-retained-before.txt` now carries the new platform UID label.
- No PVC or Secret still carries the old platform UID label. Include the generated `kamiwaza-svc-credentials` Secret in this check. Stop and report any old label. Do not relabel the object or authorize destructive cleanup. A later `DeleteAll` does not select objects labeled with the old UID.
- Both database system identifiers are unchanged.
- You can sign in with the same administrator credential as before.

## Cleanup

None. The platform runs again on the retained data.
