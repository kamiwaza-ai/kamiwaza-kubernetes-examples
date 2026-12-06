# Metadata Catalog opt-in

## Purpose

Enable the provider-neutral Metadata Catalog capability, ingest one deterministic entity and relationship through the application API, disable workloads without deleting state, then re-enable and query the same result.

## Grounded design

Optional subsystems remain explicit in desired state. `components.metadataCatalog.enabled` selects the capability; administrator policy chooses its reviewed implementation and keeps provider products and lifecycle jobs internal.

The only provider in this release is DataHub (`adminPolicy.metadataCatalog.provider: DataHub`). The operator runs its metadata service, web interface, stream, search, database, and lifecycle Jobs from the reviewed image pins in `base/platform.yaml`. Tenant YAML never names a provider workload.

## Prerequisites

- StorageClass `example-rwo` and existing platform credential Secrets named in `base/platform.yaml`.
- Existing `catalog-client` bearer-token Secret for the check Jobs.
- Gateway certificate Secret `kamiwaza-gateway-tls`.
- Administrator-owned Gateway `kamiwaza-gateway` in `kw-metadata-catalog` with listener `https`, and DNS for `catalog.example.invalid`.
- Pull Secret `registry-pull` and every Secret under `spec.secrets.existing` in `base/platform.yaml`.
- Shared manager installed through the [operator quickstart](../quickstart/) with this scenario's `operator-values.yaml`. The values set `adminPolicy.extensions.platformNamespace` and `runtimeNamespace` to `kw-metadata-catalog`, because the chart requires the extension sandbox namespace to be a watched namespace.

Replace `catalog.example.invalid` and all environment-specific names. Runtime entities, lineage, identities, and grants are application data. Do not model them as Kubernetes custom resources.

## Enable and ingest

```bash
kubectl apply --server-side --field-manager=platform-operator-user -k base
kubectl -n kw-metadata-catalog wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=30m
kubectl -n kw-metadata-catalog wait --for=condition=complete job/catalog-ingest --timeout=10m
kubectl -n kw-metadata-catalog wait --for=condition=complete job/catalog-query --timeout=10m
kubectl -n kw-metadata-catalog logs job/catalog-query
```

The checks use the application API's public `/api/catalog` dataset and container contract through the Gateway. They never call the internal catalog provider Service or leak its schema into the example.

## Disable, retain, and re-enable

```bash
kubectl apply --server-side --field-manager=platform-operator-user -k disabled
kubectl -n kw-metadata-catalog get kamiwazaplatform kamiwaza \
  -o jsonpath='{.status.components[?(@.name=="metadataCatalog")].reason}{"\n"}'
kubectl -n kw-metadata-catalog get pods,pvc
kubectl apply --server-side --field-manager=platform-operator-user -k base
kubectl -n kw-metadata-catalog wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=30m
kubectl -n kw-metadata-catalog delete job/catalog-query --ignore-not-found
kubectl -n kw-metadata-catalog apply -f base/catalog-checks.yaml
kubectl -n kw-metadata-catalog logs job/catalog-query
```

Disabled state reports `MetadataCatalogWithdrawn`. It removes catalog workloads, routes, and configuration, but retains catalog PVCs and credential Secrets. Re-enable must return the same entity and relationship. It must not bootstrap a second logical catalog.

During a catalog-only dependency outage, Metadata Catalog reports a component-specific transient wait. Application API, identity, object storage, web, and model serving continue. Recovery reuses retained state and completed lifecycle Jobs.

## Cleanup

```bash
kubectl delete -k disabled
kubectl -n kw-metadata-catalog get pvc
```

`RetainData` keeps platform and catalog state. Delete retained catalog data only through an approved application lifecycle.
