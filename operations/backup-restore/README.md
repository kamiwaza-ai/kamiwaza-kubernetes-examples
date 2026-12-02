# Backup and restore

Take logical backups of the platform databases and an etcd snapshot. Prove
each backup with a restore into a scratch database. Recover a lost platform
from retained volumes.

**Tags:** #operations #backup #restore #postgres #etcd

The operator publishes no backup API and takes no scheduled copy. Relational
rows, object storage, and model artifacts come back only from retained volumes
or from your own backups. The operator rebuilds schema, identity seeds,
certificates, routes, and workloads from declarative state. See the operator
recovery guide, `docs/recovery.md`.

## What to back up

| Data                     | Workload            | PVC                            | Method                  |
| ------------------------ | ------------------- | ------------------------------ | ----------------------- |
| Application rows         | `core-postgres`     | `core-postgres-data`           | `pg_dump` of `kamiwaza` |
| Identity realm and users | `keycloak-postgres` | `keycloak-postgres-data`       | `pg_dump` of `keycloak` |
| Runtime coordination     | `core-etcd`         | `core-etcd-data-core-etcd-<n>` | `etcdctl snapshot save` |
| Object storage           | `seaweedfs`         | `seaweedfs-data`               | Volume snapshot         |
| Model artifacts          | Core                | `core-model-artifacts`         | Volume snapshot         |

For object storage and model artifacts, use `VolumeSnapshot` or the backup
tool of your storage vendor.

## Prerequisites

- A `Ready` platform. The commands use the quickstart namespace.
- `kubectl` with `pods/exec` in the platform namespace.
- Storage for the backup files outside the cluster.

```bash
export NS=kamiwaza-examples
```

## 1. Back up PostgreSQL

The database containers set `PGHOST=/tmp`. Local socket connections inside
the Pod use `trust`, so no password is necessary.

```bash
kubectl -n "${NS}" exec core-postgres-0 -c postgres -- \
  pg_dump -U core -d kamiwaza --clean --if-exists >kamiwaza-postgres.sql
kubectl -n "${NS}" exec keycloak-postgres-0 -c postgres -- \
  pg_dump -U keycloak -d keycloak --clean --if-exists >keycloak-postgres.sql
grep -c '^CREATE TABLE' kamiwaza-postgres.sql keycloak-postgres.sql
```

Each count must be greater than zero.

## 2. Prove the PostgreSQL backup

Restore into a scratch database. This step does not change the live
database.

```bash
kubectl -n "${NS}" exec core-postgres-0 -c postgres -- \
  psql -U core -d postgres -c 'CREATE DATABASE kamiwaza_restore_check OWNER core;'
kubectl -n "${NS}" exec -i core-postgres-0 -c postgres -- \
  psql -U core -d kamiwaza_restore_check -v ON_ERROR_STOP=1 -q <kamiwaza-postgres.sql
kubectl -n "${NS}" exec core-postgres-0 -c postgres -- \
  psql -U core -d kamiwaza_restore_check -tAc \
  "SELECT count(*) FROM pg_tables WHERE schemaname = 'public';"
kubectl -n "${NS}" exec core-postgres-0 -c postgres -- \
  psql -U core -d postgres -c 'DROP DATABASE kamiwaza_restore_check;'
```

The table count must equal the `CREATE TABLE` count of the live schema.

## 3. Snapshot etcd

The etcd container sets `ETCDCTL_ENDPOINTS`, `ETCDCTL_CACERT`, `ETCDCTL_CERT`,
and `ETCDCTL_KEY` for client mTLS. `etcdctl` therefore needs no flags.

```bash
kubectl -n "${NS}" exec core-etcd-0 -- etcdctl endpoint health
kubectl -n "${NS}" exec core-etcd-0 -- etcdctl snapshot save /data/backup-snapshot.db
```

The etcd image has no shell. Read the file through a helper Pod on the same
node:

```bash
NODE=$(kubectl -n "${NS}" get pod core-etcd-0 -o jsonpath='{.spec.nodeName}')
sed "s/NODE_NAME/${NODE}/" etcd-snapshot-reader.yaml | kubectl apply -f -
kubectl -n "${NS}" wait --for=condition=Ready pod/etcd-snapshot-reader --timeout=2m
kubectl -n "${NS}" exec etcd-snapshot-reader -- cat /data/backup-snapshot.db >etcd-snapshot.db
kubectl -n "${NS}" exec etcd-snapshot-reader -- rm /data/backup-snapshot.db
kubectl -n "${NS}" delete pod etcd-snapshot-reader
ls -l etcd-snapshot.db
```

The helper Pod is not in the operator's etcd ingress list. It only reads the
volume and opens no connection to etcd.

## 4. Restore

**Warning:** A restore replaces live data. Users lose every change after the
backup. Run it only during an approved maintenance window.

### PostgreSQL rows

Stop the application writers first. Uninstall release 3 with the default
`deletionPolicy: RetainData`. The operator deletes the stateless workloads and
keeps the database volumes. Then follow
[deletion and retention](../../operator/deletion/) to reinstall, and replay
the dump before users return:

```bash
kubectl -n "${NS}" exec -i core-postgres-0 -c postgres -- \
  psql -U core -d kamiwaza -v ON_ERROR_STOP=1 -q <kamiwaza-postgres.sql
```

`--clean --if-exists` in the dump drops and creates each object, so a replay
is idempotent.

### Lost volumes

To recover a lost platform, restore the volumes first. Then reapply the admin
policy, the operator, and the platform with the same `spec.clusterID`,
`spec.domain`, and `spec.version`. The operator mounts the volumes it finds.
The operator recovery guide, `docs/recovery.md`, has the full procedure.

### etcd

etcd holds runtime coordination state that Core rebuilds. The operator owns
the etcd StatefulSet and has no restore input. Keep the snapshot for
diagnosis. Do not replace a member data directory under a running operator.

## Verification

```bash
kubectl -n "${NS}" get kamiwazaplatform kamiwaza \
  -o jsonpath='{range .status.components[*]}{.name}={.state}{"\n"}{end}'
kubectl -n "${NS}" get pvc \
  -o custom-columns=NAME:.metadata.name,VOLUME:.spec.volumeName,STATUS:.status.phase
```

- Each component is `Ready` or disabled by plan.
- Each PVC is bound to the volume you kept or restored.
- A query of an application table returns the expected rows.

## Cleanup

```bash
kubectl -n "${NS}" delete pod etcd-snapshot-reader --ignore-not-found
```

Keep the backup files in protected storage. They contain user data and
password hashes.
