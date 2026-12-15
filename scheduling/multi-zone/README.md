# Multi-zone scheduling and disruption

> [Admission passed. Placement and failure recovery require three real zones.](../../VERIFICATION.md#multi-zone)

Claim high availability across three zones. Keep the application API healthy
through one voluntary Pod eviction.

**Tags:** #scheduling #availability #topology #disruption

## How it works

`spec.availability.failureDomainKey` is the high-availability claim. When you
set it, the operator:

- raises the `core-api` replica floor to `2` and the `spicedb` floor to `3`,
- adds a required node affinity on the key to each workload that takes a
  `placement`, so those Pods never land on a node without a zone label.

Per-capability `placement` and `disruption` take native Kubernetes fields
(`topologySpreadConstraints`, `affinity`, `nodeSelector`, `tolerations`, and
`maxUnavailable`). The operator copies them onto the workloads of that
capability and derives each PodDisruptionBudget from them:

| Capability          | Workloads                                      |
| ------------------- | ---------------------------------------------- |
| `applicationAPI`    | `core-api` and every other Core workload       |
| `identityAndAccess` | `keycloak`, `keycloak-postgres`, and `spicedb` |
| `durableData`       | `core-etcd`                                    |
| `objectStorage`     | `seaweedfs`                                    |
| `webInterface`      | `frontend`                                     |

A capability's placement reaches all of its workloads. The overlay therefore
sets `matchLabelKeys` to `app.kubernetes.io/name` and `pod-template-hash`
where one capability runs several workloads:

- `app.kubernetes.io/name` makes each workload spread only its own members.
- `pod-template-hash` makes a Deployment rollout spread only the new
  revision. Without it, the scheduler counts the old members that the rollout
  is about to remove, and the new members can end up sharing a zone.

Kubernetes rejects a key that is in both `matchLabelKeys` and the
`labelSelector`, so the selector matches on `app.kubernetes.io/instance`. A
single-member workload has no budget unless `maxUnavailable` is `0`.

The operator does not label nodes, move PVCs, or relax a constraint. A
constraint that the cluster cannot satisfy keeps Pods `Pending`.

## Prerequisites

- The [fresh platform quickstart](../../operator/quickstart/) is installed and
  `Ready` in `kamiwaza-examples`.
- Three schedulable zones, labeled `topology.kubernetes.io/zone`, with at least
  one node each.
- A StorageClass with `volumeBindingMode: WaitForFirstConsumer`, so each volume
  is provisioned in the zone of its Pod.

Check the labels without changing them:

```bash
kubectl get nodes -L topology.kubernetes.io/zone
kubectl get storageclass "${KAMIWAZA_STORAGE_CLASS}" -o jsonpath='{.volumeBindingMode}{"\n"}'
```

## Files

| File                                                           | Purpose                                                  |
| -------------------------------------------------------------- | -------------------------------------------------------- |
| [platform-values.yaml](platform-values.yaml)                   | Release 2 overlay: failure domain, placement, disruption |
| [service-continuity-check.yaml](service-continuity-check.yaml) | Job that polls `core-api:7777/healthz` for 300 seconds   |

## 1. Claim the failure domain

```bash
helm upgrade kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples \
  --values ../../operator/quickstart/platform-values.local.yaml \
  --values platform-values.yaml \
  --rollback-on-failure \
  --timeout=10m

kubectl -n kamiwaza-examples wait --for=condition=Ready \
  kamiwazaplatform/kamiwaza --timeout=30m
```

## 2. Check placement

Print the zone of each ready Pod for the replicated workloads:

```bash
for name in core-api core-etcd spicedb; do
  echo "== ${name}"
  kubectl -n kamiwaza-examples get pod -l app.kubernetes.io/name="${name}" \
    -o jsonpath='{range .items[*]}{.spec.nodeName}{"\n"}{end}' |
    xargs -r -I{} kubectl get node {} -L topology.kubernetes.io/zone --no-headers
done
kubectl -n kamiwaza-examples get pdb
kubectl -n kamiwaza-examples get platformscaletarget
kubectl -n kamiwaza-examples get kamiwazaplatform kamiwaza \
  -o jsonpath='{range .status.advisories[*]}{.capability}{"\t"}{.reason}{"\n"}{end}'
```

Expected result:

- `core-etcd` has three members in three zones.
- `spicedb` has three members in three zones.
- `core-api` has at least two members in two zones.
- No advisory has the reason `QuorumMayShareFailureDomain`.
- The `core-api`, `core-etcd`, and `spicedb` PodDisruptionBudgets allow one
  disruption.

## 3. Evict one member

Start the health loop. Then submit one Kubernetes Eviction for one `core-api`
Pod. Do not delete a controller, finalizer, PVC, or node.

```bash
kubectl -n kamiwaza-examples delete job/service-continuity-check --ignore-not-found
kubectl apply --server-side --field-manager=platform-operator-user \
  -f service-continuity-check.yaml
SELECTOR=$(kubectl -n kamiwaza-examples get platformscaletarget \
  kamiwaza-application-api -o jsonpath='{.status.selector}')
POD=$(kubectl -n kamiwaza-examples get pod -l "${SELECTOR}" \
  -o jsonpath='{.items[0].metadata.name}')
kubectl create --raw \
  "/api/v1/namespaces/kamiwaza-examples/pods/${POD}/eviction" -f - <<EOF
{"apiVersion": "policy/v1", "kind": "Eviction",
 "metadata": {"name": "${POD}", "namespace": "kamiwaza-examples"}}
EOF
kubectl -n kamiwaza-examples rollout status deployment/core-api --timeout=10m
kubectl -n kamiwaza-examples wait --for=condition=complete \
  job/service-continuity-check --timeout=10m
kubectl -n kamiwaza-examples logs job/service-continuity-check
```

A denied eviction shows that the budget protected the minimum. An accepted
eviction must keep the health loop green. The replacement Pod must start in a
zone.

## Insufficient zones

On a disposable two-zone cluster, apply the same overlay. The `core-etcd` and
`spicedb` members that cannot keep the hard spread stay `Pending`. Their
scheduling events name the topology constraint. `KamiwazaPlatform` must not
report `Ready=True` for the current generation.

## Cleanup

Remove the overlay to return to the quickstart placement:

```bash
kubectl -n kamiwaza-examples delete job/service-continuity-check --ignore-not-found
helm upgrade kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples \
  --values ../../operator/quickstart/platform-values.local.yaml \
  --rollback-on-failure \
  --timeout=10m
```

`RetainData` keeps every PVC. Volumes stay in the zone where they were
provisioned.
