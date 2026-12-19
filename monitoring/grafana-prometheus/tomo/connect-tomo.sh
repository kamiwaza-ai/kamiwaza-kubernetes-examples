#!/usr/bin/env bash
# Connect every installed Tomo extension to the monitoring stack, or disconnect it.
#
# Tomo publishes its live operational metrics on two ports, and records which
# model served each call and each turn only in its own PostgreSQL database.
# By default only step 1 runs. Steps 2 and 3 require --database and --extension:
#
#   1. A PodMonitor for the API (port 8000) and the two workers (port 9100),
#      and a NetworkPolicy admitting only the Prometheus pods to those ports.
#   2. A PostgreSQL role, `grafana_reader`, in that install's database. It has
#      no privilege on any Tomo table: it can only call the reporting functions
#      in reporting.sql, which return rows without message text, prompts, or
#      identities, and name a member only by a keyed hash. The role is
#      read-only, with a six-connection limit. The 15-second statement
#      timeout is a login default, not a hard limit.
#   3. A Service with a stable name in front of that database, a NetworkPolicy
#      admitting only the Grafana pods to it, and a Grafana datasource named
#      "Tomo · <namespace>/<install>" that the datasource sidecar provisions.
#
# Every install is independent: one that is still starting, or has failed,
# gets its scrape and is reported, and the rest are connected regardless.
# Reconnection preserves the existing database credential. Only explicit
# removal withdraws a connection. Database objects stay with the DBA.
#
# Usage: export EXPECTED_CONTEXT, TOMO_STATE (private directory) and
# TOMO_INGRESS_REVIEWED (the reviewed namespace) first. --database also needs
# DB_CONTROLLER_UID and DB_SYSTEM_ID; see README.md.
#   connect-tomo.sh [--database --extension NAME] [--namespace NS] [--monitoring-namespace NS]
#   connect-tomo.sh --remove --extension NAME ...
set -euo pipefail

NAMESPACE=kamiwaza
MONITORING_NAMESPACE=monitoring
ONLY=""
REMOVE=false
DATABASE=false
READER=grafana_reader
REPORTING_SQL="$(dirname "$0")/reporting.sql"
ENDPOINTS_DIR="$(dirname "${BASH_SOURCE[0]}")/../../../networking"
# Marks every object this script creates, and names the install it serves.
INSTALL_LABEL=monitoring.kamiwaza.ai/extension
SOURCE_LABEL=monitoring.kamiwaza.ai/source

while [ $# -gt 0 ]; do
  case "$1" in
  --extension)
    ONLY="$2"
    shift 2
    ;;
  --namespace)
    NAMESPACE="$2"
    shift 2
    ;;
  --monitoring-namespace)
    MONITORING_NAMESPACE="$2"
    shift 2
    ;;
  --database)
    DATABASE=true
    shift
    ;;
  --remove)
    REMOVE=true
    shift
    ;;
  -h | --help)
    sed -n '2,27p' "$0"
    exit 0
    ;;
  *)
    echo "unknown argument: $1" >&2
    exit 2
    ;;
  esac
done

installed() {
  local resources kind
  resources=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s api-resources --api-group=extensions.kamiwaza.io -o name) || return 1
  grep -Eq '^(kamiwaza)?extensions\.extensions\.kamiwaza\.io$' <<<"$resources" || return 1
  for kind in extensions kamiwazaextensions; do
    grep -Fxq "$kind.extensions.kamiwaza.io" <<<"$resources" || continue
    kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NAMESPACE" get "$kind.extensions.kamiwaza.io" -l extensions.kamiwaza.io/name=kaizen \
      -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}' |
      awk -v kind="$kind" 'NF {print $1,kind}' || return 1
  done
}

connection_key() {
  printf '%s/%s' "$NAMESPACE" "$1" | sha256sum | cut -c1-24
}

running_db_pod() {
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NAMESPACE" get pods -l "$install_label=$1,$component_label=postgres" \
    -o json | jq -er --arg owner "${DB_CONTROLLER_UID:?}" '
      .items | select(length==1) | .[0] |
      select(.metadata.deletionTimestamp==null and .status.phase=="Running" and
        any(.status.conditions[]; .type=="Ready" and .status=="True") and
        any(.metadata.ownerReferences[]; .controller and .uid==$owner)) |
      [.metadata.name,.metadata.uid] | @tsv'
}

check_reporting_target() {
  local target service pod
  target=$(running_db_pod "$ext") || return 1
  [[ $target == "$db_record" ]] || return 1
  read -r _ _ _ service <"$receipt_dir/database-service" || return 1
  [[ $(<"$receipt_dir/database-service") == "Service $NAMESPACE $ext-reporting-db ${service:?}" ]] || return 1
  local client=(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NAMESPACE")
  "${client[@]}" get service "$ext-reporting-db" -o json |
    jq -e --arg uid "$service" --arg install "$install_label" --arg component "$component_label" --arg ext "$ext" '
      .metadata.uid==$uid and .metadata.deletionTimestamp==null and .spec.type=="ClusterIP" and
      .spec.externalName==null and (.spec.clusterIP | strings | length>0) and .spec.clusterIP!="None" and
      .spec.selector=={($install):$ext,($component):"postgres"} and
      any(.spec.ports[]; .name=="postgres" and .port==5432 and .targetPort==5432 and .protocol=="TCP")' >/dev/null || return 1
  pod=$("${client[@]}" get pod "$db" -o json | jq -ec --arg uid "$db_uid" 'select(.metadata.uid==$uid)') || return 1
  "${client[@]}" get endpointslices.discovery.k8s.io -l "kubernetes.io/service-name=$ext-reporting-db" -o json |
    jq -L "$ENDPOINTS_DIR" -e --arg service "$service" --arg ns "$NAMESPACE" --argjson pod "$pod" '
      include "endpoints"; ready_targets($service; $ns; "postgres"; 5432) | all(.[]; matches_pod($pod))' >/dev/null
}

psql_superuser() {
  # SQL arrives on stdin so a password never appears in a process argument.
  timeout -k 5s 45s kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NAMESPACE" exec -i "$1" -- sh -c \
    'exec psql -X -q -At -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
}

split_receipt() {
  local file=$1 first=$2 second=$3 a b uid
  [[ -f $receipt_dir/$file ]] || return 0
  [[ $(wc -l <"$receipt_dir/$file") == 2 ]] || return 1
  { read -r a && read -r b; } <"$receipt_dir/$file" || return 1
  uid=${a##* }
  [[ $uid =~ ^[[:alnum:]-]+$ && $a == "$4 $uid" ]] || return 1
  uid=${b##* }
  [[ $uid =~ ^[[:alnum:]-]+$ && $b == "$5 $uid" ]] || return 1
  if [[ ! -e $receipt_dir/$first ]]; then
    (
      set -C
      printf '%s\n' "$a" >"$receipt_dir/$first"
    ) || return 1
  fi
  if [[ ! -e $receipt_dir/$second ]]; then
    (
      set -C
      printf '%s\n' "$b" >"$receipt_dir/$second"
    ) || return 1
  fi
  [[ $(<"$receipt_dir/$first") == "$a" && $(<"$receipt_dir/$second") == "$b" ]]
}

select_receipt() {
  local identity source_uid monitoring_uid
  receipt_dir=$TOMO_STATE/$1
  source_uid=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace "$NAMESPACE" -o jsonpath='{.metadata.uid}') || return 1
  monitoring_uid=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace "$MONITORING_NAMESPACE" -o jsonpath='{.metadata.uid}') || return 1
  identity=$(printf '%s\n' "$EXPECTED_CONTEXT" "$NAMESPACE" "${source_uid:?}" "$MONITORING_NAMESPACE" "${monitoring_uid:?}" "$2")
  if [[ $REMOVE == false && ! -e $receipt_dir ]]; then
    mkdir "$receipt_dir" || return 1
    printf '%s\n' "$identity" >"$receipt_dir/identity" || return 1
  fi
  [[ -s $receipt_dir/identity && $(<"$receipt_dir/identity") == "$identity" ]] || {
    echo 'Missing receipt or changed connection target' >&2
    return 1
  }
  [[ ! -e $receipt_dir/scrape.new && ! -e $receipt_dir/database.new ]] || return 1
  split_receipt scrape scrape-policy monitor "NetworkPolicy $NAMESPACE $2-allow-prometheus" "PodMonitor $MONITORING_NAMESPACE tomo-$1" || return 1
  split_receipt database database-policy database-service "NetworkPolicy $NAMESPACE $2-allow-grafana-db" "Service $NAMESPACE $2-reporting-db"
}

save_object() {
  local file=$receipt_dir/$1 kind=$2 ns=$3 name=$4 uid live
  if [[ -e $file ]]; then
    read -r _ _ _ uid <"$file" || return 1
    [[ $(<"$file") == "$kind $ns $name ${uid:?}" ]] || return 1
    live=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$ns" get "$kind" "$name" --show-managed-fields -o json) || return 1
    # The diff covers only the recorded manifest's fields. Another writer's spec fields,
    # such as an extra selector label, must also be absent.
    jq -e --arg uid "$uid" '.metadata.uid == $uid and all(.metadata.managedFields[];
      .manager == "kubectl-create" or (.subresource // "") != "" or (.fieldsV1 | has("f:spec") | not))' \
      <<<"$live" >/dev/null || {
      echo "$kind/$name was replaced or changed by another writer; stop for review" >&2
      return 1
    }
    kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s diff --server-side --field-manager=kubectl-create -f - >/dev/null || {
      echo "$kind/$name differs or cannot be verified; stop for review" >&2
      return 1
    }
    return 0
  fi
  # The create-only request cannot adopt an unrecorded object after an interrupted response.
  uid=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s create -f - -o jsonpath='{.metadata.uid}') || return 1
  [[ $uid =~ ^[[:alnum:]-]+$ ]] || return 1
  (
    set -C
    printf '%s %s %s %s\n' "$kind" "$ns" "$name" "$uid" >"$file"
  )
}

check_peer() {
  local file=$receipt_dir/$1 kind=$2 ns=$3 name=$4 current
  if [[ -e $file ]]; then
    [[ $kind == secret || $(<"$file") == "$kind $ns $name "* ]] || return 1
    return 0
  fi
  if ! current=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$ns" get "$kind" "$name" --ignore-not-found -o name) || [[ -n $current ]]; then
    echo "Cannot confirm absence of unrecorded $ns/$kind/$name; reconcile before withdrawal" >&2
    return 1
  fi
}

disconnect() {
  local ext="$1" key="$2" file kind ns name uid current path secret version
  local live i paths=() guards=()
  select_receipt "$key" "$ext"
  check_peer scrape-policy NetworkPolicy "$NAMESPACE" "$ext-allow-prometheus" || return 1
  check_peer monitor PodMonitor "$MONITORING_NAMESPACE" "tomo-$key" || return 1
  check_peer database-policy NetworkPolicy "$NAMESPACE" "$ext-allow-grafana-db" || return 1
  check_peer database-service Service "$NAMESPACE" "$ext-reporting-db" || return 1
  check_peer secret secret "$MONITORING_NAMESPACE" "tomo-datasource-$key" || return 1
  for file in "$receipt_dir"/{database-service,database-policy,monitor,scrape-policy}; do
    [[ -e $file ]] || continue
    [[ $(wc -l <"$file") == 1 ]] || return 1
    while read -r kind ns name uid; do
      case "$kind" in
      Service) path="/api/v1/namespaces/$ns/services" ;;
      NetworkPolicy) path="/apis/networking.k8s.io/v1/namespaces/$ns/networkpolicies" ;;
      PodMonitor) path="/apis/monitoring.coreos.com/v1/namespaces/$ns/podmonitors" ;;
      *) return 1 ;;
      esac
      current=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$ns" get "$kind" "$name" --ignore-not-found -o jsonpath='{.metadata.uid}{" "}{.metadata.resourceVersion}')
      [[ -n $current ]] || continue
      read -r live version <<<"$current"
      [[ $live == "${uid:?}" && -n $version ]] || return 1
      paths+=("$path/$name")
      guards+=("$(jq -cn --arg uid "$uid" --arg rv "$version" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid,resourceVersion:$rv}}')")
    done <"$file"
  done
  if [[ -e $receipt_dir/secret ]]; then
    uid=$(<"$receipt_dir/secret")
    secret=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$MONITORING_NAMESPACE" get secret "tomo-datasource-$key" --ignore-not-found -o json)
  fi
  # A resumed withdrawal may find the retired Secret already deleted after Grafana review.
  if [[ -z ${secret:-} && -e $receipt_dir/secret && ! -e $receipt_dir/withdrawn ]]; then
    echo "Recorded datasource Secret $MONITORING_NAMESPACE/tomo-datasource-$key is missing; reconcile before withdrawal" >&2
    return 1
  fi
  if [[ -n ${secret:-} ]]; then
    version=$(jq -er --arg uid "${uid:?}" 'select(.metadata.uid==$uid) | .metadata.resourceVersion' <<<"$secret")
    kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$MONITORING_NAMESPACE" replace -f - >/dev/null <<YAML
apiVersion: v1
kind: Secret
metadata:
  name: tomo-datasource-$key
  uid: "$uid"
  resourceVersion: "${version:?}"
  labels:
    grafana_datasource: "1"
    app.kubernetes.io/name: tomo-connection-retired
    $SOURCE_LABEL: "$NAMESPACE"
    $INSTALL_LABEL: "$ext"
stringData:
  tomo-datasource-$key.yaml: |
    apiVersion: 1
    deleteDatasources:
      - name: Tomo · $NAMESPACE/$ext
        orgId: 1
YAML
  fi
  : >"$receipt_dir/withdrawn"
  for i in "${!paths[@]}"; do
    kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s delete --raw "${paths[i]}" -f - <<<"${guards[i]}" >/dev/null
  done
  echo "$NAMESPACE/$ext: monitoring withdrawal requested. Verify Grafana and review reader access with the DBA."
}

labels() {
  printf '    app.kubernetes.io/name: tomo-connection\n'
  printf '    app.kubernetes.io/part-of: kamiwaza\n'
  printf '    app.kubernetes.io/component: monitoring\n'
  printf '    %s: "%s"\n' "$INSTALL_LABEL" "$1"
  printf '    %s: "%s"\n' "$SOURCE_LABEL" "$NAMESPACE"
}

connect_scrape() {
  local ext="$1" key="$2"
  save_object scrape-policy NetworkPolicy "$NAMESPACE" "$ext-allow-prometheus" <<YAML || return 1
# Admit the Prometheus pods, and nothing else, to Tomo's metrics ports. Port
# 8000 also serves Tomo's member API, which still authenticates every request.
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: $ext-allow-prometheus
  namespace: "$NAMESPACE"
  labels:
$(labels "$ext")
spec:
  podSelector:
    matchLabels:
      $install_label: "$ext"
    matchExpressions:
      - key: $component_label
        operator: In
        values: [api-backend, background-worker, document-worker]
  policyTypes: [Ingress]
  ingress:
    - from:
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: "$MONITORING_NAMESPACE"
          podSelector:
            matchLabels:
              app.kubernetes.io/name: prometheus
      ports:
        - port: 8000
          protocol: TCP
        - port: 9100
          protocol: TCP
YAML
  save_object monitor PodMonitor "$MONITORING_NAMESPACE" "tomo-$key" <<YAML || return 1
# Every install's targets share job="tomo" and differ by the extension label.
apiVersion: monitoring.coreos.com/v1
kind: PodMonitor
metadata:
  name: tomo-$key
  namespace: "$MONITORING_NAMESPACE"
  labels:
$(labels "$ext")
spec:
  namespaceSelector:
    matchNames: ["$NAMESPACE"]
  selector:
    matchLabels:
      $install_label: "$ext"
    matchExpressions:
      - key: $component_label
        operator: In
        values: [api-backend, background-worker, document-worker]
  podMetricsEndpoints:
    - portNumber: 8000
      path: /metrics
      interval: 30s
      scrapeTimeout: 10s
      relabelings:
        - targetLabel: job
          replacement: tomo
        - sourceLabels: [__meta_kubernetes_pod_label_$component_meta]
          targetLabel: component
        - sourceLabels: [__meta_kubernetes_pod_label_$install_meta]
          targetLabel: extension
    - portNumber: 9100
      path: /metrics
      interval: 30s
      scrapeTimeout: 10s
      relabelings:
        - targetLabel: job
          replacement: tomo
        - sourceLabels: [__meta_kubernetes_pod_label_$component_meta]
          targetLabel: component
        - sourceLabels: [__meta_kubernetes_pod_label_$install_meta]
          targetLabel: extension
YAML
}

grant_reader() {
  local db="$1" password="$2" owner="$3"
  # Both markers must match the provisioning Secret. Never adopt a partial pair.
  {
    cat <<SQL
BEGIN;
SELECT (system_identifier::text='$DB_SYSTEM_ID' AND NOT pg_is_in_recovery()
        AND current_setting('transaction_read_only')='off') AS writable FROM pg_control_system() \gset
\if :writable
\else
DO \$\$ BEGIN RAISE EXCEPTION 'Unexpected reporting database'; END \$\$;
\endif
\set owner '$owner'
SELECT NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$READER')
   AND to_regnamespace('tomo_reporting') IS NULL AS fresh \gset
\if :fresh
\set pw '$password'
CREATE ROLE $READER LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS
  CONNECTION LIMIT 6 PASSWORD :'pw';
CREATE SCHEMA tomo_reporting;
COMMENT ON ROLE $READER IS :'owner';
COMMENT ON SCHEMA tomo_reporting IS :'owner';
ALTER ROLE $READER SET default_transaction_read_only = on;
ALTER ROLE $READER SET statement_timeout = '15s';
ALTER ROLE $READER SET idle_in_transaction_session_timeout = '30s';
ALTER ROLE $READER SET search_path = tomo_reporting;
SELECT format('GRANT CONNECT ON DATABASE %I TO %I', current_database(), '$READER') \gexec
-- The role reads nothing directly; it only calls the functions in reporting.sql.
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM $READER;
REVOKE ALL ON SCHEMA public FROM $READER;
\else
SELECT (coalesce(shobj_description(to_regrole('$READER'), 'pg_authid'), '') = :'owner'
    AND coalesce(obj_description(to_regnamespace('tomo_reporting'), 'pg_namespace'), '') = :'owner') AS owned \gset
\if :owned
\else
DO \$\$ BEGIN RAISE EXCEPTION 'Unowned reporting role or schema'; END \$\$;
\endif
\endif
SQL
    cat "$REPORTING_SQL" || return 1
    echo 'COMMIT;'
  } | psql_superuser "$db"
}

connect_database() {
  local ext="$1" key="$2" db tables database db_record db_uid
  db_record=$(running_db_pod "$ext") || {
    echo "$ext: require one approved Ready database Pod" >&2
    return 1
  }
  read -r db db_uid <<<"$db_record"
  [[ -n $db && -n $db_uid ]] || return 1
  tables=$(
    psql_superuser "$db" <<'SQL'
SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND tablename IN
  ('llm_audit_event', 'conversation_input', 'conversation_actor', 'capability_invocation_receipt', 'audit_event');
SQL
  ) || {
    echo "$ext: database schema lookup failed" >&2
    return 1
  }
  if [ "$tables" != 5 ]; then
    echo "$ext: scraped; tables not created yet, run again once its API is ready"
    return 1
  fi
  database=$(timeout -k 5s 45s kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NAMESPACE" exec "$db" -- printenv POSTGRES_DB) || return 1
  [[ $database =~ ^[A-Za-z0-9_-]+$ ]] || return 1
  save_object database-policy NetworkPolicy "$NAMESPACE" "$ext-allow-grafana-db" <<YAML || return 1
# Admit the Grafana pods, and nothing else, to this install's database.
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: $ext-allow-grafana-db
  namespace: "$NAMESPACE"
  labels:
$(labels "$ext")
spec:
  podSelector:
    matchLabels:
      $install_label: "$ext"
      $component_label: postgres
  policyTypes: [Ingress]
  ingress:
    - from:
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: "$MONITORING_NAMESPACE"
          podSelector:
            matchLabels:
              app.kubernetes.io/name: grafana
      ports:
        - port: 5432
          protocol: TCP
YAML
  save_object database-service Service "$NAMESPACE" "$ext-reporting-db" <<YAML || return 1
# Tomo's own database Service carries a revision hash that changes on upgrade.
# This one selects the same pod by install and component, so it keeps its name.
apiVersion: v1
kind: Service
metadata:
  name: $ext-reporting-db
  namespace: "$NAMESPACE"
  labels:
$(labels "$ext")
spec:
  selector:
    $install_label: "$ext"
    $component_label: postgres
  ports:
    - name: postgres
      port: 5432
      targetPort: 5432
      protocol: TCP
YAML
  check_reporting_target || {
    echo "$ext: reporting endpoints do not match yet" >&2
    return 1
  }
  provision_reader "$ext" "$key" "$db" "$database" || return 1
  echo "$NAMESPACE/$ext: monitoring resources applied; verify the datasource in Grafana"
}

datasource_document() {
  cat <<YAML
apiVersion: 1
datasources:
  - name: Tomo · $NAMESPACE/$ext
    uid: tomo-db-$key
    type: grafana-postgresql-datasource
    access: proxy
    url: $ext-reporting-db.$NAMESPACE.svc.cluster.local:5432
    user: $READER
    editable: false
    jsonData:
      database: "$database"
      sslmode: verify-full
      postgresVersion: 1800
      maxOpenConns: 4
      maxIdleConns: 2
      connMaxLifetime: 14400
    secureJsonData:
      password: $password
YAML
}

absent() {
  local current
  current=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$1" get "$2" "$3" --ignore-not-found -o name) || return 1
  [[ -z $current ]] || {
    echo "$1/$2/$3 still exists; finish the withdrawal before reconnecting" >&2
    return 1
  }
}

# A withdrawn connection reconnects only after every recorded object and the retired
# Secret are gone. Its receipts move aside, with their UIDs, for the database owner review.
release_withdrawn() {
  local file kind ns name archive
  [[ -e $receipt_dir/withdrawn ]] || return 0
  for file in "$receipt_dir"/{scrape-policy,monitor,database-policy,database-service}; do
    [[ -e $file ]] || continue
    read -r kind ns name _ <"$file" || return 1
    absent "$ns" "$kind" "$name" || return 1
  done
  absent "$MONITORING_NAMESPACE" secret "tomo-datasource-$1" || {
    echo "Verify removal in Grafana, then delete the retired Secret before reconnecting" >&2
    return 1
  }
  archive=$(mktemp -d "$receipt_dir/withdrawn.XXXXXX") || return 1
  for file in scrape database scrape-policy monitor database-policy database-service secret withdrawn; do
    [[ ! -e $receipt_dir/$file ]] || mv "$receipt_dir/$file" "$archive/" || return 1
  done
}

provision_reader() {
  local ext="$1" key="$2" db="$3" database="$4" receipt uid password= version
  local secret="tomo-datasource-$key" file="tomo-datasource-$key.yaml"
  receipt=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$MONITORING_NAMESPACE" get secret "$secret" --ignore-not-found -o json) || return 1
  if [[ -z $receipt ]]; then
    [[ ! -e $receipt_dir/secret ]] || return 1
    password=$(openssl rand -hex 32) || return 1
    receipt=$(
      kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$MONITORING_NAMESPACE" create -f - -o json <<YAML
apiVersion: v1
kind: Secret
metadata:
  name: tomo-datasource-$key
  namespace: "$MONITORING_NAMESPACE"
  labels:
$(labels "$ext")
type: Opaque
stringData:
  tomo-datasource-$key.yaml: |
$(datasource_document | sed 's/^/    /')
YAML
    ) || return 1
  fi
  uid=$(jq -er --arg ns "$NAMESPACE" --arg ext "$ext" '
    select(.metadata.labels["app.kubernetes.io/name"] == "tomo-connection" and
           .metadata.labels["monitoring.kamiwaza.ai/source"] == $ns and
           .metadata.labels["monitoring.kamiwaza.ai/extension"] == $ext) | .metadata.uid' <<<"$receipt") || return 1
  [[ $uid =~ ^[a-zA-Z0-9-]+$ ]] || return 1
  if [[ -e $receipt_dir/secret ]]; then
    [[ $(<"$receipt_dir/secret") == "$uid" ]] || return 1
  else
    [[ -n ${password:-} ]] || return 1
    printf '%s\n' "$uid" >"$receipt_dir/secret" || return 1
  fi
  version=$(jq -er '.metadata.resourceVersion' <<<"$receipt") || return 1
  password=$(jq -er --arg file "$file" '
    .data | select(keys==[$file]) | .[$file] | @base64d |
    capture("\n      password: (?<pw>[0-9a-f]{64})\n$").pw' <<<"$receipt") || return 1
  [[ $password =~ ^[a-f0-9]{64}$ ]] || return 1
  # Compare the exact document, including its final newline, without exposing it in arguments or logs.
  datasource_document | cmp -s - <(jq -erj --arg file "$file" '.data[$file] | @base64d' <<<"$receipt") || {
    echo 'Reporting datasource differs from the approved configuration' >&2
    return 1
  }
  check_reporting_target || return 1
  grant_reader "$db" "$password" "tomo:$key:$uid" || return 1
  check_reporting_target || return 1
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$MONITORING_NAMESPACE" label secret "$secret" grafana_datasource=1 --overwrite --resource-version="$version" >/dev/null || return 1
}

for namespace in "$NAMESPACE" "$MONITORING_NAMESPACE"; do
  [[ $namespace =~ ^[a-z0-9]([-a-z0-9]*[a-z0-9])?$ ]] || exit 2
done
umask 077
[[ -d ${TOMO_STATE:?Set a private connection receipt directory} ]]
[[ $(kubectl config current-context) == "${EXPECTED_CONTEXT:?}" ]] || exit 1
if [[ $REMOVE == true ]]; then
  [[ -n $ONLY ]] || {
    echo '--remove requires --extension' >&2
    exit 2
  }
  [[ $ONLY =~ ^[a-z0-9]([-a-z0-9]*[a-z0-9])?$ ]] || exit 2
  disconnect "$ONLY" "$(connection_key "$ONLY")"
  exit 0
fi

if [[ $DATABASE == true && -z $ONLY ]]; then
  echo '--database requires --extension and a verified database listener' >&2
  exit 2
fi
names=$(installed) || {
  echo 'Cannot discover Tomo installations' >&2
  exit 1
}
if [[ -n $ONLY ]]; then
  names=$(awk -v name="$ONLY" '$1 == name' <<<"$names")
  [[ -n $names ]] || {
    echo 'Tomo installation not found' >&2
    exit 1
  }
fi
if [[ -n $(cut -d' ' -f1 <<<"$names" | sort | uniq -d) ]]; then
  echo 'Ambiguous Tomo installation across Extension kinds' >&2
  exit 1
fi
if [[ -z $names ]]; then
  echo "No Tomo install in namespace $NAMESPACE. Existing connections unchanged."
  exit 0
fi
[[ ${TOMO_INGRESS_REVIEWED:-} == "$NAMESPACE" ]] || {
  echo "Verify existing ingress isolation and required callers for $NAMESPACE before connecting" >&2
  exit 2
}
if [[ $DATABASE == true ]]; then
  [[ -n ${DB_CONTROLLER_UID:-} && ${DB_SYSTEM_ID:-} =~ ^[0-9]+$ ]] || {
    echo 'Supply the approved database controller UID and PostgreSQL system identifier' >&2
    exit 2
  }
fi
mapfile -t installs <<<"$names"
pending=0
for install in "${installs[@]}"; do
  read -r ext kind <<<"$install"
  [[ ${#ext} -le 63 && $ext =~ ^[a-z0-9]([-a-z0-9]*[a-z0-9])?$ ]] || exit 2
  if [[ $DATABASE == true && ! $ext =~ ^[a-z]([-a-z0-9]{0,48}[a-z0-9])?$ ]]; then
    echo 'Database integration requires a name starting with a letter and at most 50 characters' >&2
    exit 2
  fi
  if [[ $kind == kamiwazaextensions ]]; then
    install_label=extensions.kamiwaza.io/deployment-id
    component_label=extensions.kamiwaza.io/service
  else
    native=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NAMESPACE" get pods -l 'kamiwaza.ai/extension' -o json |
      jq -er --arg ext "$ext" '[.items[].metadata.labels | select(.["kamiwaza.ai/extension"]==$ext)] | length') || {
      echo "$ext: cannot list Tomo Pods; rerun when the API answers" >&2
      pending=$((pending + 1))
      continue
    }
    if ((native > 0)); then
      install_label=kamiwaza.ai/extension
      component_label=kamiwaza.ai/component
    else
      install_label=kamiwaza.io/extension
      component_label=kamiwaza.io/component
    fi
  fi
  if ! kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$NAMESPACE" get pods -l "$install_label=$ext,$component_label=api-backend" -o json |
    jq -e --arg ext "$ext" --arg label "$install_label" --arg component "$component_label" '
      any(.items[]; .metadata.deletionTimestamp==null and .metadata.labels[$label]==$ext and .metadata.labels[$component]=="api-backend")' >/dev/null; then
    echo "$ext: no matching Tomo API Pod; verify labels and rerun" >&2
    pending=$((pending + 1))
    continue
  fi
  install_meta=${install_label//[.\/-]/_}
  component_meta=${component_label//[.\/-]/_}
  # A verified API scrape does not depend on database provisioning.
  key=$(connection_key "$ext")
  select_receipt "$key" "$ext" && release_withdrawn "$key" || {
    echo "$ext: connection receipt rejected or withdrawn connection not released"
    pending=$((pending + 1))
    continue
  }
  connect_scrape "$ext" "$key" || {
    echo "$ext: applying the scrape failed"
    pending=$((pending + 1))
    continue
  }
  if [[ $DATABASE == true ]]; then
    connect_database "$ext" "$key" || {
      echo "$ext: database connection stage failed; inspect the setup before retrying" >&2
      pending=$((pending + 1))
    }
  fi
done
[ "$pending" -eq 0 ] || exit 3
