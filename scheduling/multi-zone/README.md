# Multi-zone scheduling and disruption

> [The earlier Job passed admission. The redirect-refusing Job has only offline checks. Placement and recovery require three real zones.](../../VERIFICATION.md#multi-zone)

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
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s get nodes -L topology.kubernetes.io/zone
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s get storageclass "${KAMIWAZA_STORAGE_CLASS}" -o jsonpath='{.volumeBindingMode}{"\n"}'
```

## Files

| File                                                           | Purpose                                                  |
| -------------------------------------------------------------- | -------------------------------------------------------- |
| [platform-values.yaml](platform-values.yaml)                   | Release 2 overlay: failure domain, placement, disruption |
| [service-continuity-check.yaml](service-continuity-check.yaml) | Job that polls `core-api:7777/healthz` for 300 samples   |

## 1. Claim the failure domain

Use a dedicated platform under an exclusive change window. Follow the [installed release preview](../../operations/apply-overrides-reinstall/) with `TARGET=platform`, the recorded revision, the exact installed chart and `OVERLAY=platform-values.yaml`. Keep the private `current.yaml` as the baseline. Helm replaces whole lists. Reconcile the overlay with every existing scheduling entry first. Review the full diff, failure-domain key, spread constraints and replica floors. Reject any unrelated change. Apply only the reviewed arguments from that guide. Set `EXERCISE_REVISION` from the successful upgrade result. Do not refresh it from live state.

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples wait --for=condition=Ready \
  kamiwazaplatform/kamiwaza --timeout=30m
```

## 2. Check placement

Use a dedicated platform namespace. Confirm that the selectors identify only the intended workload replicas. Exclude terminating and unready Pods before counting distinct zones:

```bash
set -euo pipefail
placement=$(mktemp -d)
printf 'Placement evidence: %s\n' "$placement"
for name in core-api core-etcd spicedb; do
  selector="app.kubernetes.io/name=$name"
  minimum=3
  if [[ $name == core-api ]]; then
    minimum=2
    selector=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get platformscaletarget kamiwaza-application-api -o jsonpath='{.status.selector}')
  fi
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get pods -l "${selector:?}" -o json |
    jq -r '.items[] | select(.metadata.deletionTimestamp == null and
      any(.status.conditions[]?; .type=="Ready" and .status=="True")) |
      [.metadata.name,.metadata.uid,.spec.nodeName] | @tsv' |
    while read -r pod uid node; do
      zone=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s get node "${node:?}" -o json | jq -er '.metadata.labels["topology.kubernetes.io/zone"] | strings | select(length>0)')
      printf '%s\t%s\t%s\t%s\n' "$pod" "$uid" "$node" "${zone:?}"
    done >"$placement/$name"
  cat "$placement/$name"
  test "$(cut -f4 "$placement/$name" | sort -u | wc -l)" -ge "$minimum"
done
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get pdb
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get platformscaletarget
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get kamiwazaplatform kamiwaza \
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

Start a fresh probe on a disposable installation. Stop on a name collision. Open a second terminal for the logs and wait for `healthy 1` before continuing. A timed-out stream, failed sample read or probe that finishes before recovery invalidates the continuity result.

```bash
set -euo pipefail
NS=kamiwaza-examples
job_uid=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s create -f service-continuity-check.yaml -o jsonpath='{.metadata.uid}')
# Second terminal:
timeout -k 5s 10m kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples logs -f job/service-continuity-check --pod-running-timeout=2m
```

In the first terminal, work from `scheduling/multi-zone` and supply `API_SELECTOR` (approved Service selector as JSON), `API_SERVICE_UID`, `API_DEPLOYMENT_UID` and `PLATFORM_UID` from the reviewed installation inventory. Record all original Pod UIDs. Verify that the selected Pod is a Ready Core API replica owned by this installation. Confirm the disruption budget permits one eviction.

```bash
api=(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$NS")
selector=$("${api[@]}" get platformscaletarget kamiwaza-application-api -o jsonpath='{.status.selector}')
api_pods() {
  local replicas pods port_name
  "${api[@]}" get deployment core-api -o json |
    jq -e --arg uid "${API_DEPLOYMENT_UID:?}" --arg platform "${PLATFORM_UID:?}" '
      .metadata.uid==$uid and .metadata.deletionTimestamp==null and
      any(.metadata.ownerReferences[]; .controller and .kind=="KamiwazaPlatform" and .uid==$platform)' >/dev/null || return 1
  replicas=$("${api[@]}" get replicasets -l "${selector:?}" -o json |
    jq -ec --arg uid "$API_DEPLOYMENT_UID" '[.items[] | select(.metadata.deletionTimestamp==null and
      any(.metadata.ownerReferences[]; .controller and .kind=="Deployment" and .uid==$uid)) | .metadata.uid]') || return 1
  pods=$("${api[@]}" get pods -l "$selector" -o json |
    jq -e --argjson allowed "$replicas" '[.items[] | select(.metadata.deletionTimestamp == null and
      any(.status.conditions[]?; .type=="Ready" and .status=="True")) |
      if any(.metadata.ownerReferences[]?; .controller and .kind=="ReplicaSet" and
        (.uid as $id | ($allowed|index($id))!=null)) then
        {metadata:{name:.metadata.name,uid:.metadata.uid},status:{podIPs:.status.podIPs},node:.spec.nodeName}
      else error("unapproved Core replica") end]') || return 1
  port_name=$("${api[@]}" get service core-api -o json |
    jq -L ../../networking -er --arg uid "${API_SERVICE_UID:?}" --argjson selector "${API_SELECTOR:?}" '
      include "endpoints"; select(approved_service($uid; $selector)) |
      .spec.ports[] | select(.port==7777 and .protocol=="TCP") | .name // ""') || return 1
  "${api[@]}" get endpointslices -l kubernetes.io/service-name=core-api -o json |
    jq -L ../../networking -e --arg service "$API_SERVICE_UID" --arg name "$port_name" --arg ns "$NS" --argjson pods "$pods" '
      include "endpoints"; ready_targets($service; $ns; $name; 7777) as $targets |
      select(all($targets[]; . as $t | any($pods[]; . as $pod | $t | matches_pod($pod)))) |
      select(([$targets[].uid]|unique)==([$pods[].metadata.uid]|unique)) |
      $pods | map({name:.metadata.name,uid:.metadata.uid,node})'
}
original=$(api_pods)
jq -e 'select(length >= 2)' <<<"$original"
```

After the first successful sample, evict the first listed replica only:

```bash
pod=$(jq -er '.[0].name' <<<"$original")
uid=$(jq -er '.[0].uid' <<<"$original")
sample() {
  "${api[@]}" logs job/service-continuity-check | tail -1 | awk '/^healthy [0-9]+ [0-9]+$/ {print $2, $3}'
}
api_pods | jq -e --arg uid "$uid" 'any(.[]; .uid==$uid)' >/dev/null
start=$(sample)
read -r first first_ns <<<"$start"
test "${first:?Wait for the first success}" -lt 300
printf '%s\n' "$start" >"$placement/start"
jq -n --arg name "$pod" --arg ns "$NS" --arg uid "$uid" \
  '{apiVersion:"policy/v1",kind:"Eviction",metadata:{name:$name,namespace:$ns},deleteOptions:{preconditions:{uid:$uid}}}' |
  "${api[@]}" create --raw "/api/v1/namespaces/$NS/pods/$pod/eviction" -f -
submitted=$(sample)
printf '%s\n' "$submitted" >"$placement/submitted"
kubectl --context "${EXPECTED_CONTEXT:?}" -n "$NS" wait --for=delete "pod/$pod" --timeout=2m
kubectl --context "${EXPECTED_CONTEXT:?}" -n "$NS" rollout status deployment/core-api --timeout=3m
recovered=$(sample)
printf '%s\n' "$recovered" >"$placement/recovered"
read -r at_submit submit_ns <<<"$submitted"
read -r last last_ns <<<"$recovered"
if ! ((first <= at_submit && at_submit < last && last < 300 && first_ns <= submit_ns && submit_ns < last_ns)); then
  echo "No measured progress during eviction. Keep $placement; recovery may have been too fast." >&2
  exit 1
fi
api_pods | jq -e --argjson old "$original" '
  select(length >= ($old | length)) | map(select(.uid as $id | all($old[]; .uid != $id))) | select(length == 1)'
kubectl --context "${EXPECTED_CONTEXT:?}" -n "$NS" wait --for=condition=complete job/service-continuity-check --timeout=10m
printf 'Checking final Job identity. Keep %s if incomplete.\n' "$placement"
test "${job_uid:?}" = "$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$NS" get job/service-continuity-check -o jsonpath='{.metadata.uid}')"
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$NS" logs job/service-continuity-check | tail -2
```

Each `healthy` line includes the sample number and monotonic completion time in nanoseconds. Compare times only within the same Job. A read error or no sample progress between the accepted eviction and observed rollout makes the measurement incomplete. Require `healthy 300` and the completion message from that same Job. Confirm the new UID and the node's zone against the placement inventory. A denied eviction or a probe that finishes too soon does not prove continuity. Reject any foreign target. The checks sample backend membership before eviction and after recovery. They cannot exclude shorter interruptions or temporary routing changes between reads. A write timeout leaves the result unknown. Retain original receipts and reconcile before retrying.

## Insufficient zones

With two eligible zones, three replicas can split 2/1 and still meet `maxSkew: 1`. The supplied constraints do not set `minDomains`. They do not guarantee a Pending Pod or a readiness refusal. Record the observed placement, events and availability conditions. Two zones cannot establish the three-zone claim.

## Cleanup

The continuity Job expires automatically. Never delete a different Job by name. If removal is needed before expiry, use the recorded UID:

```bash
jq -n --arg uid "${job_uid:?}" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s delete --raw /apis/batch/v1/namespaces/kamiwaza-examples/jobs/service-continuity-check -f - >/dev/null
```

In the original preview shell, restore only if the exercise revision is still current. Use the saved complete values, not the quickstart file. Review the restoration diff before applying:

```bash
test "$(revision)" = "${EXERCISE_REVISION:?}"
restore=(kamiwaza "$CHART" -n kamiwaza-examples -f "$work/current.yaml")
restore_dir=$(mktemp -d "$work/restore.XXXXXXXX")
helm --kube-context "$EXPECTED_CONTEXT" get manifest kamiwaza -n kamiwaza-examples --revision "$EXERCISE_REVISION" >"$restore_dir/live.yaml"
helm --kube-context "$EXPECTED_CONTEXT" get hooks kamiwaza -n kamiwaza-examples --revision "$EXERCISE_REVISION" >"$restore_dir/hooks.yaml"
helm --kube-context "$EXPECTED_CONTEXT" template "${restore[@]}" --is-upgrade --no-hooks >"$restore_dir/ordinary.yaml"
helm --kube-context "$EXPECTED_CONTEXT" template "${restore[@]}" --is-upgrade >"$restore_dir/next.yaml"
python3 "${COMPARE:?}" "$restore_dir"
```

Inspect both private diffs for ordinary manifests and hooks. Stop on drift. After approval:

```bash
test "$(revision)" = "$EXERCISE_REVISION"
helm --kube-context "${EXPECTED_CONTEXT:?}" upgrade "${restore[@]}" --timeout=10m
helm --kube-context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples test kamiwaza --timeout=35m
```

`RetainData` keeps every PVC. Volumes stay in the zone where they were
provisioned.
