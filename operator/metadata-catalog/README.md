# Metadata Catalog opt-in

> [Offline controller checks passed. Live ingest and recovery need an isolated catalog.](../../VERIFICATION.md#metadata-catalog)

## Purpose

Enable the provider-neutral Metadata Catalog capability, ingest one deterministic entity and relationship through the application API, disable workloads without deleting state, then re-enable and query the same result.

## Grounded design

Optional subsystems remain explicit in desired state. `components.metadataCatalog.enabled` selects the capability; administrator policy chooses its reviewed implementation and keeps provider products and lifecycle jobs internal.

The only provider in this release is DataHub (`adminPolicy.metadataCatalog.provider: DataHub`). The operator runs its metadata service, web interface, stream, search, database, and lifecycle Jobs from the reviewed image pins in `base/platform.yaml`. Tenant YAML never names a provider workload.

## Prerequisites

- StorageClass `example-rwo` and existing platform credential Secrets named in `base/platform.yaml`.
- Existing `catalog-client` bearer-token Secret for the check Jobs.
- A verified DNS and TLS path to the operator-owned edge for the catalog platform domain. Use the [Gateway passthrough example](../../networking/gateway-api-external-access/) if it matches your infrastructure.
- Apply `base/namespace.yaml` before installing the dedicated manager. Use the matching `platformTransport` pins for a source chart.
- Pull Secret `registry-pull`, the [registry credential](../registry/) `kamiwaza-registry-credentials` (keys `username`, `password`) in the target namespace, and every Secret under `spec.secrets.existing` in `base/platform.yaml`.
- A dedicated disposable manager installed through the [operator quickstart](../quickstart/) with this scenario's `operator-values.yaml`. The values set `adminPolicy.extensions.platformNamespace` and `runtimeNamespace` to `kw-metadata-catalog`, because the chart requires the extension sandbox namespace to be a watched namespace.

Replace `catalog.example.invalid` and all environment-specific names. Runtime entities, lineage, identities, and grants are application data. Do not model them as Kubernetes custom resources.

## Enable and ingest

Confirm the dedicated manager release and namespace against the installation record before using these replacement lists. Never apply them to a shared release. Wait for the dedicated manager rollout. Apply `base` on this disposable installation only.

```bash
kubectl apply --server-side --field-manager=platform-operator-user -k base
kubectl -n kw-metadata-catalog wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=30m
kubectl apply --server-side --field-manager=catalog-tester -f base/catalog-checks.yaml
kubectl -n kw-metadata-catalog wait --for=condition=complete job/catalog-ingest --timeout=10m
kubectl -n kw-metadata-catalog wait --for=condition=complete job/catalog-query --timeout=10m
kubectl -n kw-metadata-catalog logs job/catalog-query
```

The check Jobs use `/api/catalog` through Envoy, never the internal provider Service. They trust the published platform CA bundle. Their catalog token must be authorized for the test resources.

## Disable, retain, and re-enable

```bash
kubectl apply --server-side --field-manager=platform-operator-user -k disabled
kubectl -n kw-metadata-catalog wait --timeout=15m \
  --for=jsonpath='{.status.components[?(@.name=="metadataCatalog")].reason}'=MetadataCatalogWithdrawn \
  kamiwazaplatform/kamiwaza
kubectl -n kw-metadata-catalog get kamiwazaplatform kamiwaza \
  -o jsonpath='{.status.components[?(@.name=="metadataCatalog")].reason}{"\n"}'
kubectl -n kw-metadata-catalog get pods,pvc
kubectl apply --server-side --field-manager=platform-operator-user -k base
kubectl -n kw-metadata-catalog wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=30m
kubectl -n kw-metadata-catalog delete job/catalog-query --ignore-not-found
kubectl create --dry-run=client -f base/catalog-checks.yaml -o json |
  jq -s 'map(if .kind == "List" then .items[] else . end)
    | map(select(.kind == "Job" and .metadata.name == "catalog-query"))
    | .[0] // error("catalog-query is missing")' |
  kubectl create -f -
kubectl -n kw-metadata-catalog wait --for=condition=Complete job/catalog-query --timeout=10m
kubectl -n kw-metadata-catalog logs job/catalog-query
```

Do not rerun ingestion before the second query. It would not prove retention.

Disabled state reports `MetadataCatalogWithdrawn`. It removes catalog workloads, routes, and configuration, but retains catalog PVCs and credential Secrets. Re-enable must return the same entity and relationship. It must not bootstrap a second logical catalog.

During a catalog-only dependency outage, Metadata Catalog reports a component-specific transient wait. Application API, identity, object storage, web, and model serving continue. Recovery reuses retained state and completed lifecycle Jobs.

## Cleanup

```bash
kubectl -n kw-metadata-catalog delete job catalog-ingest catalog-query --ignore-not-found
kubectl -n kw-metadata-catalog delete kamiwazaplatform/kamiwaza --wait=true --timeout=30m
kubectl -n kw-metadata-catalog get pvc,secret -o custom-columns='KIND:kind,NAME:metadata.name,UID:metadata.uid'
```

Keep the namespace. Deleting the Kustomization would delete it and defeat `RetainData`. Compare the retained identities to the pre-deletion inventory. Delete retained catalog data only through an approved application lifecycle.
