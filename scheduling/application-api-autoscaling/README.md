# Application API autoscaling

> [The API scaled up and down. The same HPA recovered after a Metrics Server outage.](../../VERIFICATION.md#api-autoscaling)

Give the replica count of the application API to a Kubernetes
`HorizontalPodAutoscaler`. The HPA scales the operator-owned
`PlatformScaleTarget` through the standard scale subresource.

**Tags:** #scheduling #autoscaling #hpa #scale-subresource

## How it works

The operator creates one `PlatformScaleTarget` for each scale-safe platform
component. The target name is `<platform>-<component>`:

| Target                         | Component            | Workload                 | Bounds   |
| ------------------------------ | -------------------- | ------------------------ | -------- |
| `kamiwaza-application-api`     | `applicationAPI`     | `core-api`               | 1 to 64  |
| `kamiwaza-application-compute` | `applicationCompute` | `core-raycluster-worker` | 0 to 256 |
| `kamiwaza-relationship-store`  | `relationshipStore`  | `spicedb`                | 1 to 9   |

Each target serves the scale subresource: `spec.replicas`, `status.replicas`,
and `status.selector`. `spec.authority` tells who writes `spec.replicas`:

- `Fixed` (the default): the `KamiwazaPlatform` declaration owns the count. The
  operator resets a manual change.
- `External`: an HPA, KEDA, `kubectl scale`, or another scaler owns the count.
  The operator keeps the count inside `spec.minReplicas` and
  `spec.maxReplicas`.

You select the authority in `KamiwazaPlatform.spec.scaling.components`. Do not
create, edit, or delete a `PlatformScaleTarget` yourself. The operator owns it.

When you set `spec.availability.failureDomainKey`, the application API minimum
increases from `1` to `2`, and the relationship store minimum increases from
`1` to `3`.

## Prerequisites

- The [fresh platform quickstart](../../operator/quickstart/) is installed and
  `Ready` in `kamiwaza-examples`.
- Resource metrics through `metrics.k8s.io`. The operator does not install
  Metrics Server.
- Every container in the `core-api` Pod declares a CPU request. The operator
  renders these requests, so HPA has a denominator.

Check the prerequisites:

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s get --raw /apis/metrics.k8s.io/v1beta1 >/dev/null && echo "metrics served"
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get platformscaletarget kamiwaza-application-api
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples top pod -l app.kubernetes.io/name=core-api
```

## Files

| File                                         | Purpose                                                   |
| -------------------------------------------- | --------------------------------------------------------- |
| [platform-values.yaml](platform-values.yaml) | Release 2 overlay: `applicationAPI` authority `External`  |
| [autoscaling.yaml](autoscaling.yaml)         | HPA on `kamiwaza-application-api`, and a bounded load Job |

## 1. Give the authority to the scale subresource

Confirm `Fixed` authority and that no KEDA object, HPA or other controller already scales this target. Get the site administrator’s inventory of controllers with scale authority and their targets, including site-specific resources and GitOps writers. Stop on unknown ownership or incomplete discovery. Use Mike Farah yq v4 and jq. Run this check before changing authority and again before creating the HPA:

```bash
set -euo pipefail
umask 077
scale_record=$(mktemp -d)
printf 'Private scaling receipts: %s\n' "$scale_record"
no_scaler() {
  local resources
  resources=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s api-resources --api-group=keda.sh -o name) || return 1
  if grep -Fxq scaledobjects.keda.sh <<<"$resources"; then
    kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get scaledobjects.keda.sh -o json |
      jq -e 'all(.items[]; .spec.scaleTargetRef.name!="kamiwaza-application-api")' || return 1
  fi
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get hpa -o json |
    jq -e 'all(.items[]; .metadata.name!="application-api" and .spec.scaleTargetRef.name!="kamiwaza-application-api")'
}
no_scaler
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get platformscaletarget kamiwaza-application-api -o json |
  jq -e '.spec.authority=="Fixed"'
```

Use a dedicated platform under an exclusive change window. Follow the [installed release preview](../../operations/apply-overrides-reinstall/) with `TARGET=platform`, the recorded revision, the exact installed chart and `OVERLAY=platform-values.yaml`. Keep the private `current.yaml` as the baseline. Helm replaces whole lists. Reconcile the overlay with every existing scheduling entry first. Review the full diff, failure-domain key, spread constraints and replica floors. Reject any unrelated change. Apply only the reviewed arguments from that guide. Set `EXERCISE_REVISION` from the successful upgrade result. Do not refresh it from live state.

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples wait --for=condition=Ready \
  kamiwazaplatform/kamiwaza --timeout=15m
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples wait \
  --for=jsonpath='{.spec.authority}'=External \
  platformscaletarget/kamiwaza-application-api --timeout=5m
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get platformscaletarget kamiwaza-application-api \
  -o jsonpath='{.spec.minReplicas}{" min, "}{.spec.maxReplicas}{" max, "}{.spec.replicas}{" desired, "}{.status.replicas}{" observed\n"}{.status.selector}{"\n"}'
```

The desired count does not change when the authority changes. The selector
must select the `core-api` Pods.

## 2. Install the autoscaler and send load

In both shells, work from `scheduling/application-api-autoscaling`. Supply `API_SELECTOR` (Service selector as JSON), `API_TARGET` (approved numeric or named targetPort resolving to TCP 7777), `API_SERVICE_UID`, `API_DEPLOYMENT_UID` and `PLATFORM_UID` from the approved installation inventory. The [shared Core check](../core-target.sh) verifies the replica owners and every ready Service target before load and before accepting the count. A mismatch makes the result incomplete. These snapshots cannot exclude transient changes between reads.

`bounded-request-load` sends HTTP requests to `core-api:7777/healthz` for 180
seconds. Use it to check API reachability and CPU sampling. It might not
raise CPU utilization above the HPA target. Do not count that as scale-up proof.

```bash
source ../core-target.sh
api_pods >"${scale_record:?}/before-hpa"
no_scaler
printf 'Checking scale floor. Preserve receipts: %s\n' "${scale_record:?}"
floor=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get platformscaletarget kamiwaza-application-api -o jsonpath='{.spec.minReplicas}')
[[ $floor == 1 || $floor == 2 ]]
export floor
run_id=$(openssl rand -hex 16)
printf '%s\n' "${run_id:?}" >"$scale_record/run"
export run_id
yq 'select(.kind=="HorizontalPodAutoscaler") | .spec.minReplicas=env(floor) | .metadata.labels."examples.kamiwaza.ai/run"=strenv(run_id)' autoscaling.yaml |
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s create -f - -o jsonpath='{.metadata.uid}' >"$scale_record/hpa"
api_pods >"$scale_record/before-load"
yq 'select(.kind=="Job") | .metadata.labels."examples.kamiwaza.ai/run"=strenv(run_id)' autoscaling.yaml |
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s create -f - -o jsonpath='{.metadata.uid}' >"$scale_record/job"
scale_snapshot() {
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kamiwaza-examples get \
    hpa/application-api platformscaletarget/kamiwaza-application-api deployment/core-api kamiwazaplatform/kamiwaza
}
scale_snapshot
```

After a create or delete timeout, keep the receipts. Check `hpa,job` in `kamiwaza-examples` for the label `examples.kamiwaza.ai/run` matching the saved `run`. Reconcile names, UIDs and load status with the administrator. Do not retry or remove by name on an unknown outcome.

Immediately after Job creation, open the second terminal. The Job expires 600 seconds after finishing. Do not wait for downscale before saving the count. Set `EXPECTED_CONTEXT` from the original record and set `scale_record` to the printed path. Verify both UIDs before interpreting results:

```bash
set -euo pipefail
for object in job/bounded-request-load hpa/application-api; do
  uid=$(<"${scale_record:?}/${object%/*}")
  test "${uid:?}" = "$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get "$object" -o jsonpath='{.metadata.uid}')"
done
printf 'Reading load results. Preserve receipts: %s\n' "$scale_record"
reader=(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n kamiwaza-examples)
expected=$(<"$scale_record/job")
deadline=$((SECONDS+300))
while :; do
  job=$("${reader[@]}" get job bounded-request-load -o json)
  state=$(jq -er --arg uid "${expected:?}" 'select(.metadata.uid==$uid) |
    [.status.conditions[]? | select(.status=="True" and (.type=="Failed" or .type=="Complete")) | .type][0] // "Running"' <<<"$job")
  if [[ $state != Running || $SECONDS -ge $deadline ]]; then break; fi
  sleep 3
done
jq '{uid:.metadata.uid,completion:.status.completionTime,conditions:.status.conditions}' <<<"$job" >"$scale_record/result.json"
timeout -k 5s 30s "${reader[@]}" logs job/bounded-request-load >"$scale_record/load.log"
test "$("${reader[@]}" get job bounded-request-load -o jsonpath='{.metadata.uid}')" = "$expected"
if [[ $state != Complete ]]; then echo "Load $state; inspect $scale_record. No count accepted." >&2; exit 1; fi
source ../core-target.sh
api_pods >"$scale_record/after-load"
grep -Ex 'completed requests [1-9][0-9]*' "$scale_record/load.log" >"$scale_record/count"
cat "$scale_record/count"
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples describe hpa/application-api
```

While that capture runs, repeat `scale_snapshot` in the original shell during load and for up to 18 minutes after traffic stops. Record target and Ready replicas separately. The 300-second window is not a deadline. On timeout or lost connectivity, mark the result incomplete. Resume Cleanup from the original preview shell and its private records once connectivity returns. Never recreate the HPA to resume observation. If creation fails, stop. Remove only successfully recorded identities using Cleanup. Never adopt a pre-existing name.

## Verification

If the health workload does not cross the CPU target, use an approved,
representative workload on the disposable install. Record the observed
utilization and watch the scale subresource through both transitions.

- `hpa/application-api` reports `ScalingActive=True` and a current CPU value.
  If CPU is unknown, inspect the HPA Events, Pod selector, resource requests, and Metrics API.
- `spec.replicas` of the target rises above the starting count and stays at
  or below `4`.
- `kubectl -n kamiwaza-examples get deployment core-api` follows
  `spec.replicas` of the target.
- After the 300-second scale-down window, the count returns to the platform
  minimum: `1`, or `2` when the platform declares a failure-domain
  availability claim (`spec.availability.failureDomainKey`).
- `KamiwazaPlatform` stays `Ready=True` during the exercise.

Do not use `kubectl scale deployment/core-api` or edit the Deployment. The
operator owns the Deployment and resets the change.

## Missing metrics

Only on a dedicated cluster, confirm that no unrelated consumer uses the adapter. Record its original deployment, replicas, configuration and healthy Metrics API response. Prepare the approved restore procedure in a second session before stopping it. Skip the disruption if you cannot restore it independently.

While CPU metrics are absent, check the HPA condition and last replica count. Restore the adapter to the recorded settings even if the check fails. Before removing the HPA, require the Metrics API to return fresh Pod samples, `ScalingActive=True` and a new CPU reading. Use synchronized UTC clocks. Immediately after restoring the adapter, record the restoration time. Check any other approved consumers as well. In the original shell:

```bash
date -u +%s >"${scale_record:?}/restored"
```

Once new metrics arrive, run the following without resetting the restoration time. Require newer PodMetrics for every verified replica and a transition back to active on the same HPA. If the outage did not cause an observable transition, mark recovery inconclusive. The HPA does not expose the exact source samples it used.

```bash
set -euo pipefail
restored=$(<"${scale_record:?}/restored")
hpa_uid=$(<"$scale_record/hpa")
source ../core-target.sh
replicas=$(api_pods)
"${api[@]}" get --raw "/apis/metrics.k8s.io/v1beta1/namespaces/$NS/pods" |
  jq -e --argjson pods "$replicas" --argjson restored "${restored:?}" --arg ns "$NS" '
    .items as $items | [$pods[] | . as $p |
      [$items[] | select(.metadata.name==$p.name and .metadata.namespace==$ns)] |
      if length==1 then .[0] else error("missing or duplicate PodMetrics") end |
      (.timestamp | fromdateiso8601) as $time |
      if ($time>$restored and $time<=now and (.containers|length)>0 and all(.containers[]; .usage.cpu!=null))
      then {name:$p.name,uid:$p.uid,timestamp} else error("missing or stale CPU sample") end] | select(length>0)' |
  tee "$scale_record/metrics.json"
"${api[@]}" get hpa/application-api -o json |
  jq -e --arg uid "${hpa_uid:?}" --argjson restored "$restored" '
    select(.metadata.uid==$uid and .metadata.deletionTimestamp==null and
      any(.status.conditions[]; .type=="ScalingActive" and .status=="True" and
        ((.lastTransitionTime | fromdateiso8601) as $time | $time>$restored and $time<=now))) |
    .status.currentMetrics[] | select(.resource.name=="cpu" and .resource.current.averageUtilization!=null)' |
  tee "$scale_record/cpu.json"
api_pods | jq -e --argjson old "$replicas" 'sort_by(.uid)==($old|sort_by(.uid))'
```

## Cleanup

Remove only objects created by this exercise. Stop on replaced resources or an unrecorded HPA. A load Job can expire before cleanup.

```bash
remove_created() {
  local uid current
  [[ -s $scale_record/$1 ]] || return 0
  uid=$(<"$scale_record/$1")
  current=$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza-examples get "$2" --ignore-not-found -o jsonpath='{.metadata.uid}')
  [[ -n $current ]] || return 0
  test "$current" = "${uid:?}"
  # A raw Job delete orphans its Pods unless the request names a propagation policy.
  jq -n --arg uid "$uid" '{apiVersion:"v1",kind:"DeleteOptions",propagationPolicy:"Background",preconditions:{uid:$uid}}' |
    kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s delete --raw "$3" -f - >/dev/null
  kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples wait --for=delete "$2" --timeout=2m
}
remove_created hpa hpa/application-api /apis/autoscaling/v2/namespaces/kamiwaza-examples/horizontalpodautoscalers/application-api
remove_created job job/bounded-request-load /apis/batch/v1/namespaces/kamiwaza-examples/jobs/bounded-request-load
no_scaler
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
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples wait \
  --for=jsonpath='{.spec.authority}'=Fixed \
  platformscaletarget/kamiwaza-application-api --timeout=5m
```

Under `Fixed` authority, the operator restores the declared count.
