# Metadata Catalog opt-in

> [A live installation refused the default transport before ingestion. Check both catalog hops before enabling it.](../../VERIFICATION.md#metadata-catalog)

Before using these manifests, [prepare release images](../../README.md#prepare-release-images) in a private copy. Stop if any image or allowed prefix still uses `registry.example.invalid/`.

## Purpose

Enable the provider-neutral Metadata Catalog capability, ingest one fresh entity and relationship through the application API, disable workloads without deleting state, then re-enable and query the same result.

## Grounded design

Optional subsystems remain explicit in desired state. `components.metadataCatalog.enabled` selects the capability; administrator policy chooses its reviewed implementation and keeps provider products and lifecycle jobs internal.

The only provider in this release is DataHub (`adminPolicy.metadataCatalog.provider: DataHub`). The operator runs its metadata service, web interface, stream, search, database, and lifecycle Jobs from the reviewed image pins in `base/platform.yaml`. Tenant YAML never names a provider workload.

## Prerequisites

Use the exact approved HTTPS catalog path. Both Jobs reject redirects and use the supplied trust bundle. Reads require HTTP 200. Creation requires HTTP 200 or 201 and a valid URN.

- StorageClass `example-rwo` and existing platform credential Secrets named in `base/platform.yaml`.
- Existing `catalog-client` bearer-token Secret for the check Jobs.
- A verified DNS and TLS path to the operator-owned edge for the catalog platform domain. Use the [Gateway passthrough example](../../networking/gateway-api-external-access/) if it matches your infrastructure.
- Apply `base/namespace.yaml` before installing the dedicated manager. Use the matching `platformTransport` pins for a source chart.
- Pull Secret `registry-pull`, the [registry credential](../registry/) `kamiwaza-registry-credentials` (keys `username`, `password`) and a pull-only `model-registry-reader` Docker config in the target namespace. Trust the registry CA and supply every Secret under `spec.secrets.existing` in `base/platform.yaml`.
- A dedicated disposable manager installed through the [operator quickstart](../quickstart/) with this scenario's `operator-values.yaml`. The values set `adminPolicy.extensions.platformNamespace` and `runtimeNamespace` to `kw-metadata-catalog`, because the chart requires the extension sandbox namespace to be a watched namespace.

Replace `catalog.example.invalid` and all environment-specific names. Runtime entities, lineage, identities, and grants are application data. Do not model them as Kubernetes custom resources.

### Check transport before enabling the catalog

When the manager declares transport, `PlatformTLS` is not a usable default for the current provider. The metadata service has no native TLS listener. Review `CoreToCatalog` with the administrator. The protected option is `ProxyTerminated` with platform-issued workload identity.

The current provider cannot protect every `CatalogInternal` connection. It requires a separately approved Full-profile plaintext exemption for that hop. Do not infer approval from this example, claim mesh protection or turn off transport checks. If the site requires encryption on every hop, leave the catalog disabled. `HopUnprotected` can block the application API, identity and web interface as well as the catalog.

## Enable and ingest

Confirm the dedicated manager release and namespace against the installation record before using these replacement lists. Never apply them to a shared release. Wait for the dedicated manager rollout. Apply `base` on this disposable installation only.

```bash
set -euo pipefail
umask 077
test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
records=$(mktemp -d)
printf 'Private platform receipt: %s\n' "$records"
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s create --field-manager=platform-operator-user -f base/platform.yaml -o json |
  jq -e --arg context "$EXPECTED_CONTEXT" 'select(.metadata.namespace=="kw-metadata-catalog" and
    .metadata.name=="kamiwaza" and (.metadata.uid|length)>0 and (.spec.clusterID|length)>0) |
    {context:$context,namespace:.metadata.namespace,uid:.metadata.uid,clusterID:.spec.clusterID}' >"$records/platform.json"
catalog_target() {
  test "$(kubectl config current-context)" = "$EXPECTED_CONTEXT" || return 1
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kw-metadata-catalog get kamiwazaplatform kamiwaza -o json |
    jq -er --arg context "$EXPECTED_CONTEXT" --slurpfile saved "$records/platform.json" '
      select($saved[0].context==$context and .metadata.namespace==$saved[0].namespace and
        .metadata.uid==$saved[0].uid and .spec.clusterID==$saved[0].clusterID and
        .metadata.deletionTimestamp==null and .spec.deletionPolicy=="RetainData") |
      {uid:.metadata.uid,resourceVersion:.metadata.resourceVersion}'
}
catalog_enabled() {
  local current
  current=$(catalog_target) || return 1
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n kw-metadata-catalog patch kamiwazaplatform kamiwaza --type=json \
    -p "$(jq -c --argjson enabled "$1" '[{op:"test",path:"/metadata/uid",value:.uid},
      {op:"test",path:"/metadata/resourceVersion",value:.resourceVersion},
      {op:"replace",path:"/spec/components/metadataCatalog/enabled",value:$enabled}]' <<<"$current")"
}
kubectl --context "${EXPECTED_CONTEXT:?}" -n kw-metadata-catalog wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=30m
```

Use Bash and `jq`. Run ingestion once and keep its receipt. Each query creates a new Job using that same pair of URNs. Logs contain the fixture identifiers. Keep the receipt private. The Jobs expire automatically.

```bash
set -euo pipefail
umask 077
catalog_receipt=$(mktemp)
run_id=$(python3 -c 'import uuid; print(uuid.uuid4().hex)')
printf '%s\n' "$run_id" >"$catalog_receipt.run"
printf 'Catalog receipt: %s\n' "$catalog_receipt"
run_job() {
  local check=$1 input=$2 job name uid rc=0
  job=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s create --dry-run=client -f base/catalog-checks.yaml -o json |
    jq -es --arg check "$check" --arg input "$input" '
      .[] | (if .kind == "List" then .items[] else . end) |
      select(.metadata.generateName == ("catalog-"+$check+"-")) |
      if $check == "query" then .spec.template.spec.containers[0].env += [{name:"RECEIPT",value:$input}] else .spec.template.spec.containers[0].env += [{name:"RUN_ID",value:$input}] end' |
    kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s create -f - -o json)
  name=$(jq -er .metadata.name <<<"$job")
  uid=$(jq -er .metadata.uid <<<"$job")
  printf '%s\t%s\n' "$name" "$uid" >>"$catalog_receipt.jobs"
  local k=(kubectl --context "$EXPECTED_CONTEXT" -n kw-metadata-catalog)
  local deadline=$((SECONDS + 600)) state
  while :; do
    state=$("${k[@]}" --request-timeout=15s get job "$name" -o json |
      jq -er --arg uid "$uid" 'select(.metadata.uid==$uid) |
        [.status.conditions[]? | select(.status=="True" and (.type=="Complete" or .type=="Failed")) | .type][0] // "Running"') || return 1
    if [[ $state == Complete ]]; then break; fi
    if [[ $state == Failed || $SECONDS -ge $deadline ]]; then rc=1; break; fi
    sleep 3
  done
  test "$uid" = "$("${k[@]}" --request-timeout=15s get job "$name" -o jsonpath='{.metadata.uid}')" || return 1
  "${k[@]}" --request-timeout=30s logs "job/$name" >"$catalog_receipt.$name.log" || rc=$?
  if [[ $check == ingest ]]; then
    jq -Rces --arg id "$input" '
      def urn: type=="string" and startswith("urn:") and length>4;
      split("\n") | map(fromjson? | objects | select(.run==$id and
        ((keys==["run"]) or (keys==["container","run"] and (.container|urn)) or
         (keys==["container","dataset","run"] and (.container|urn) and (.dataset|urn))))) |
      last // empty' "$catalog_receipt.$name.log" >"$catalog_receipt.partial" || return 1
    mv "$catalog_receipt.partial" "$catalog_receipt"
  else
    cat "$catalog_receipt.$name.log"
  fi
  return "$rc"
}
run_job ingest "$run_id"
jq -e '.dataset and .container and .run' "$catalog_receipt" >/dev/null
run_job query "$(<"$catalog_receipt")"
```

If ingestion fails, do not start another run. Preserve the `.run`, `.jobs`, Job logs and last receipt beside the printed path. The Job may expire before logs are available. Reconcile `catalog-example-<run>` and `catalog-sample-<run>` and any recorded URNs with the catalog owner before retrying. A timeout does not establish that a write failed. Keep the receipt and inspect the original object before retrying a cluster change.

The check Jobs use `/api/catalog` through Envoy, never the internal provider Service. They trust the published platform CA bundle. Their catalog token must be authorized for the test resources.

## Disable, retain, and re-enable

Use the installation inventory to set `CATALOG_RETAINED` to a private file with one expected `pvc/name` or `secret/name` per line. Include every retained catalog claim and credential, not transient configuration. Confirm the list with the administrator before continuing.

```bash
catalog_ids() {
  grep -q '^pvc/' "${CATALOG_RETAINED:?}" || return 1
  grep -q '^secret/' "$CATALOG_RETAINED" || return 1
  while IFS= read -r resource || [[ -n $resource ]]; do
    [[ $resource =~ ^(pvc|secret)/[a-z0-9.-]+$ ]] || return 1
    kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kw-metadata-catalog get "$resource" -o jsonpath='{.kind}{" "}{.metadata.name}{" "}{.metadata.uid}{"\n"}' || {
      printf 'Retention read failed for %s. Keep %s and %s\n' "$resource" "$records" "$catalog_receipt" >&2
      return 1
    }
  done <"$CATALOG_RETAINED"
}
catalog_ids >"$records/enabled"
catalog_enabled false
kubectl --context "${EXPECTED_CONTEXT:?}" -n kw-metadata-catalog wait --timeout=15m \
  --for=jsonpath='{.status.components[?(@.name=="metadataCatalog")].reason}'=MetadataCatalogWithdrawn \
  kamiwazaplatform/kamiwaza
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kw-metadata-catalog get kamiwazaplatform kamiwaza \
  -o jsonpath='{.status.components[?(@.name=="metadataCatalog")].reason}{"\n"}'
catalog_ids >"$records/withdrawn"
diff -u "$records/enabled" "$records/withdrawn"
catalog_enabled true
kubectl --context "${EXPECTED_CONTEXT:?}" -n kw-metadata-catalog wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=30m
catalog_ids >"$records/restored"
diff -u "$records/enabled" "$records/restored"
run_job query "$(<"$catalog_receipt")"
```

Do not rerun ingestion before the second query. It would not prove retention.

Disabled state reports `MetadataCatalogWithdrawn`. It removes catalog workloads, routes, and configuration, but retains catalog PVCs and credential Secrets. Re-enable must return the same entity and relationship. It must not bootstrap a second logical catalog.

During a catalog-only dependency outage, Metadata Catalog reports a component-specific transient wait. Application API, identity, object storage, web, and model serving continue. Recovery reuses retained state and completed lifecycle Jobs.

## Cleanup

```bash
catalog_ids >"$records/before-delete"
diff -u "$records/enabled" "$records/before-delete"
current=$(catalog_target)
jq '{apiVersion:"v1",kind:"DeleteOptions",preconditions:.}' <<<"$current" |
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s delete --raw /apis/platform.kamiwaza.ai/v1alpha1/namespaces/kw-metadata-catalog/kamiwazaplatforms/kamiwaza -f - >/dev/null
kubectl --context "${EXPECTED_CONTEXT:?}" -n kw-metadata-catalog wait --for=delete kamiwazaplatform/kamiwaza --timeout=30m
catalog_ids >"$records/retained"
diff -u "$records/before-delete" "$records/retained"
```

Keep the namespace. Deleting the Kustomization would delete it and defeat `RetainData`. Compare the retained identities to the pre-deletion inventory. Delete retained catalog data only through an approved application lifecycle.
