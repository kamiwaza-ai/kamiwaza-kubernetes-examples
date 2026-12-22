# Backup and restore verification

The operator does not take backups or restore database rows. A `RetainData` reinstall reuses volumes. It does not replay a backup and does not prove recovery from volume loss.

**Verification:** A Kind lab closed a writer gate, restored archived volumes in a separate namespace and recovered both databases in place from the logical archives with the expected application behavior. See [backup and restore](../../VERIFICATION.md#backup-and-restore). The native check read both logical archives without restoring them.

## 1. Capture logical backups

Use a Ready platform. From the independently approved backup plan set `EXPECTED_CONTEXT`, `SOURCE_PLATFORM_UID`, `CORE_SYSTEM_ID`, `IDENTITY_SYSTEM_ID` and `RECOVERY_POINT`. Record the approved application and identity quiescence boundary. Do not derive approval from the following checks. Store the output in approved, encrypted backup storage outside the cluster. These archives contain private data. For a consistent application recovery point, coordinate the database exports and storage snapshots with the application and identity owners. The two commands below do not create one cross-service snapshot.

```bash
set -euo pipefail
umask 077
NS=kamiwaza-examples
[[ ${DUMP_DEADLINE:?Set a positive site-sized limit in seconds per dump} =~ ^[1-9][0-9]*$ ]]
backup_dir=$(mktemp -d "${BACKUP_ROOT:?Set an approved backup directory}/kamiwaza.XXXXXXXX")
check_source() {
  test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$NS" get kamiwazaplatform kamiwaza -o json |
    jq -e --arg uid "${SOURCE_PLATFORM_UID:?}" '.metadata.generation as $g | .metadata.uid==$uid and
      any(.status.conditions[]; .type=="Ready" and .status=="True" and .observedGeneration==$g)' >/dev/null
  for user in core keycloak; do
    expected=${CORE_SYSTEM_ID:?}
    if [[ $user == keycloak ]]; then expected=${IDENTITY_SYSTEM_ID:?}; fi
    id=$(timeout -k 5s 30s kubectl --context "${EXPECTED_CONTEXT:?}" -n "$NS" exec "${user}-postgres-0" -c postgres -- \
      psql -X -U "$user" -d postgres -Atc 'select system_identifier from pg_control_system()')
    test "$id" = "$expected"
  done
}
check_source
timeout -k 10s "$DUMP_DEADLINE" kubectl --context "${EXPECTED_CONTEXT:?}" -n "$NS" exec core-postgres-0 -c postgres -- \
  pg_dump -U core -d kamiwaza --format=custom >"$backup_dir/core.partial"
check_source
timeout -k 10s "$DUMP_DEADLINE" kubectl --context "${EXPECTED_CONTEXT:?}" -n "$NS" exec keycloak-postgres-0 -c postgres -- \
  pg_dump -U keycloak -d keycloak --format=custom >"$backup_dir/keycloak.partial"
for db in core keycloak; do
  pg_restore --file=/dev/null "$backup_dir/$db.partial"
done
check_source
printf '%s\n' "$EXPECTED_CONTEXT" "$NS" "$SOURCE_PLATFORM_UID" "$CORE_SYSTEM_ID" "$IDENTITY_SYSTEM_ID" \
  "${RECOVERY_POINT:?}" "$(date -u +%FT%TZ)" >"$backup_dir/source.txt"
for db in core keycloak; do mv "$backup_dir/$db.partial" "$backup_dir/$db.dump"; done
(cd "$backup_dir" && sha256sum source.txt core.dump keycloak.dump >checksums.partial && mv checksums.partial SHA256SUMS)
```

Use GNU timeout. Exit 124 or 137 indicates a timeout. On any failure, treat the entire set as incomplete. Accept only a complete pair with its protected `SHA256SUMS` record. Verify `sha256sum -c SHA256SUMS` in the private directory before restoring. Never restore a partial archive. Record source version, time, and checksums with the backup. Unlike `--list`, `--file=/dev/null` reads the archive payloads without sending SQL to a database. Use a compatible PostgreSQL client. The native test piped each dump directly into this check with `pipefail`; it did not test backup storage or restoration.

## 2. Restore both databases on an independent target

Provision a disposable PostgreSQL server outside the source platform. Match the versions and required extensions of the source databases, including `vector` where used. Create two empty databases on that server. Use a dedicated PostgreSQL service file with entries `core-restore-check` and `keycloak-restore-check` that resolve **only** to that server. Configure TLS and credentials in the approved client configuration. Do not reuse a live platform endpoint, database, or service file.

Confirm the target identity and database names before you restore. Connect as an account that can create the restored objects. The commands do not drop existing objects:

```bash
export PGSERVICEFILE="${RESTORE_SERVICE_FILE:?Set the disposable target service file}"
psql 'service=core-restore-check' -X -Atc 'SELECT current_database(), inet_server_addr()'
psql 'service=keycloak-restore-check' -X -Atc 'SELECT current_database(), inet_server_addr()'
```

**Stop here.** Compare both database names and server addresses with the independent provisioning record. Require the intended empty databases on the disposable target. Stop on any error, missing address, mismatch or uncertainty. Do not change the service file or connection environment between checks and restore.

Only after confirming both targets, restore the archives:

```bash
set -euo pipefail
pg_restore --dbname='service=core-restore-check' \
  --exit-on-error --single-transaction --no-owner --no-privileges "$backup_dir/core.dump"
pg_restore --dbname='service=keycloak-restore-check' \
  --exit-on-error --single-transaction --no-owner --no-privileges "$backup_dir/keycloak.dump"
```

Verify representative application rows and realm metadata against the backup record. Do not print user records, hashes, or credentials. Use a separate disposable platform to verify application reads and test-user sign-in before you mark recovery as passed.

## 3. Plan recovery of non-database state

Use a supported storage-vendor workflow for object storage and durable model artifacts. Protect the required external Secrets and identity material separately. Verify a snapshot by restoring it to another volume and checking application data, not only PVC binding.

An etcd snapshot saved with the matching etcd tooling is diagnostic evidence until you test restoration on an independent cluster. The operator supplies no etcd restore input. Never replace a running member's data directory.

## Production recovery boundary

Do not replay these archives into a running platform. A production recovery plan must enforce a writer gate for API, background jobs, and identity before restore. Keep that gate until the authorized operators verify both databases, other retained state, and application behavior. Use the release-specific recovery procedure for the writer gate, storage handoff, and rollback decisions.

The lab learned two things about a writer gate:

- A Deployment reports zero replicas while its Pods still terminate and hold database sessions. Wait until the Pods are gone, then require no other client sessions in `pg_stat_activity` on both servers.
- The operator must stop before the writers, or it restores their replicas. While it is stopped, platform status keeps its last `Ready=True` at the current generation. `check_source` then proves identity only, not readiness.
