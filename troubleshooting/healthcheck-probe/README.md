# Healthcheck probe kills a healthy container

> [The wrong path triggered a restart. The corrected probe returned 200.](../../VERIFICATION.md#health-probes)

**Scenario:** a pod logs that it started successfully (e.g. `✓ Ready`) but Kubernetes
keeps restarting it into `CrashLoopBackOff`. The container's last state is
**Exit Code 0 / Reason: Completed**. Check the Events before blaming a startup or
liveness probe. A failed readiness probe removes the Pod from ready endpoints but
does not restart the container. The usual culprit is a probe that
checks the wrong path, port, or scheme, or one tuned too aggressively for the app's
cold-start time.

This is the "probe kill" branch of crashloop triage — start from
[`../diagnostic-commands/`](../diagnostic-commands/) if you have not narrowed it down yet.

**Tags:** #troubleshooting #probes #healthcheck #crashloop #extensions

---

## Fingerprint — is this actually a probe kill?

```bash
kubectl -n <ns> describe pod <pod>
```

You are in this playbook if you see **all** of:

- `Last State: Terminated`, **`Exit Code: 0`**, `Reason: Completed`
- Events for the same container: `Startup probe failed` or `Liveness probe failed`, then `Killing` with that probe as the cause
- The container's own logs show it came up fine (`kubectl logs <pod>` → server "ready/listening")

A nonzero exit code can also follow a probe kill. Without a matching event, continue with [diagnostics](../diagnostic-commands/).

---

## Step 1 — read the exact probe definition

```bash
kubectl -n <ns> get pod <pod> -o jsonpath='{range .spec.containers[*]}{.name}:
  startup={.startupProbe}
  liveness={.livenessProbe}
  readiness={.readinessProbe}
{"\n"}{end}'
```

Note the **command/path/port** and the **timing fields**:
`initialDelaySeconds`, `periodSeconds`, `timeoutSeconds`, `failureThreshold`.
A `failureThreshold: 1` startup probe with a short delay kills the container on the
**first** miss — no retries, no grace for a slow cold start.

---

## Step 2 — reproduce the probe by hand (the decisive step)

Wait for the next running window. An `exec` probe runs inside the container. Run the exact command and read its exit code:

```bash
kubectl -n <ns> exec <pod> -c <container> -- <the exact probe command>
echo "exit=$?"     # non-zero = why the kubelet kills it
```

**`httpGet` probe** — the kubelet normally connects to the Pod IP, not container loopback. Check `httpGet.host`, scheme, port, path, headers and timeout. From an approved diagnostic location, test the same address and route. For example, for HTTP on port 8080 with no host override:

```bash
pod_ip=$(kubectl -n <ns> get pod <pod> -o jsonpath='{.status.podIP}')
curl --max-time 2 -sS -o /dev/null -w '%{http_code}\n' "http://${pod_ip}:8080/health"
```

This example needs IPv4 Pod network access. A 404 means the server answered on that path. A connection failure can also mean the diagnostic host cannot reach the Pod.

---

## Step 3 — find what the app _does_ serve

Use loopback only to discover candidate paths. A local `2xx` does not prove the kubelet can reach the listener. Repeat step 2 for the candidate path.

```bash
for p in /health /healthz /ready / /<basePath>/health; do
  code=$(kubectl -n <ns> exec <pod> -c <container> -- \
    node -e "fetch('http://127.0.0.1:<port>$p').then(r=>{console.log(r.status);process.exit(0)}).catch(()=>{console.log('ERR');process.exit(0)})")
  echo "$p -> $code"
done
```

> **Most common root cause: a basePath mismatch.** An app served under a path prefix
> (Next.js `basePath`, a sub-route ingress, etc.) serves `/<prefix>/health`, not
> `/health`. The probe baked into the image assumes `/health` and gets a `404`.

---

## The two failure classes and their fixes

| Class                               | Tell                                                                                             | Fix surface                                                          |
| ----------------------------------- | ------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------- |
| **Wrong target** (path/port/scheme) | hand-run probe returns 404/refused; a different path returns 200                                 | point the probe at the correct path/port                             |
| **Too aggressive** (cold start)     | hand-run probe returns 200 when run late, but the app needs > the probe's grace to first respond | raise `failureThreshold` / `initialDelaySeconds` / add `startPeriod` |

---

## Fixing it — pick the surface that owns the probe

A probe is rendered from somewhere. Patch the **owner**, not the live Deployment, or
your change is reverted on the next reconcile.

Before a rollout, set `WORKLOAD_NS`, `DEPLOYMENT`, `SELECTOR` and `EXPECTED_CONTEXT` from the approved workload. For an extension also set `EXT_KIND` (`extension` or `kamiwazaextension`), `EXT_NS`, `EXT_NAME` and the recorded `EXT_UID`. For native same-namespace workloads require an `Extension` controller reference. For a legacy or cross-namespace workload set `WORKLOAD_RECORD` to the operator administrator's original installation inventory in JSON with `context`, `extensionNamespace`, `extensionUID`, `workloadNamespace`, `deployment` and `deploymentUID`. Stop if that mapping is unavailable. Never generate it from the Deployment under test. Use one shell in an exclusive change window. Capture the original Deployment and Pods before changing the owner:

```bash
set -euo pipefail
umask 077
client=(kubectl --context "${EXPECTED_CONTEXT:?}" -n "${WORKLOAD_NS:?}")
probe_record=$(mktemp -d)
check_controller() {
  if [[ -z ${EXT_KIND:-} ]]; then return; fi
  if [[ $EXT_KIND == extension && $WORKLOAD_NS == "${EXT_NS:?}" ]]; then
    jq -e --arg uid "${EXT_UID:?}" --arg name "${EXT_NAME:?}" '
      any(.metadata.ownerReferences[]?; .controller and .kind=="Extension" and .uid==$uid and .name==$name)' "$1" >/dev/null
  else
    jq -e --arg c "$EXPECTED_CONTEXT" --arg ns "$WORKLOAD_NS" --arg deployment "$DEPLOYMENT" \
      --arg ext "${EXT_NS:?}" --arg uid "${EXT_UID:?}" --slurpfile live "$1" '
      .context==$c and .extensionNamespace==$ext and .extensionUID==$uid and .workloadNamespace==$ns and
      .deployment==$deployment and (.deploymentUID|length)>0 and .deploymentUID==$live[0].metadata.uid' \
      "${WORKLOAD_RECORD:?Original workload inventory required}" >/dev/null
  fi
}
"${client[@]}" --request-timeout=15s get deployment "${DEPLOYMENT:?}" -o json >"$probe_record/before"
check_controller "$probe_record/before"
jq -e '.metadata | {uid,generation,ownerReferences}' "$probe_record/before" >"$probe_record/deployment"
"${client[@]}" --request-timeout=15s get pods -l "${SELECTOR:?}" -o json |
  jq -e '[.items[].metadata.uid] | select(length>0)' >"$probe_record/pods"
```

### A. Kamiwaza extension (operator-owned)

The Kamiwaza Platform Operator (`kamiwaza-platform-operator`, in `kamiwaza-system` by default) renders extension Deployments. It re-renders a Deployment that you edit directly, so change the owner instead. Extension workloads run in the namespace named by the administrator policy value `extensions.runtimeNamespace`.

**Native `Extension` (`extensions.kamiwaza.ai/v1alpha1`).** The probe comes from the pinned extension artifact, not from the custom resource. Each component in the artifact declares `health` with either `path` and `port` (HTTP) or `exec.command`, plus `initialDelaySeconds`, `periodSeconds`, `timeoutSeconds`, `failureThreshold`, and `startPeriod`. The operator renders one `health` block as the startup, liveness, and readiness probes. To fix the probe:

1. Correct the component `health` in the extension artifact source.
2. Follow [Change the bundle](../../extensions/native-extension/#change-the-bundle) to compute both pins in a private copy. Before any write, inventory the existing Secret bindings, sandbox pool and administrator digest approvals. Ask their owners to review the old and new digests and the rollback plan. This direct repair is **only** for packages with no bound Secret, sandbox or digest-specific administrator dependency. Stop for a coordinated change if one applies or policy is unknown. In particular, do not use this patch alone for `persistent-workflow` or `isolated-tool`. Their owners must plan the corresponding binding or approval change and its reversal before rollout.

Set `PACKAGE_APPROVAL` to the new full digest from the independent policy review. Verify the original installed identity before creating the new ConfigMap:

```bash
set -euo pipefail
k=(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=20s -n "${EXT_NS:?}")
test "$("${k[@]}" get namespace "$EXT_NS" -o jsonpath='{.metadata.uid}')" = "${EXT_NS_UID:?}"
digest=$(sha256sum bundle.yaml | cut -d' ' -f1)
test "sha256:$digest" = "${PACKAGE_APPROVAL:?}"
"${k[@]}" get extensions.extensions.kamiwaza.ai "${EXT_NAME:?}" -o json |
  jq -e --arg uid "${EXT_UID:?}" --arg old "${OLD_DIGEST:?}" '
    select(.metadata.uid==$uid and .spec.package.digest==$old and .metadata.deletionTimestamp==null) |
    {secrets:.spec.secrets,sandbox:.spec.sandbox} | select(.secrets==null and .sandbox==null)'
map=extension-bundle-${digest:0:12}
map_uid=$("${k[@]}" create configmap "$map" --from-file=bundle.yaml -o jsonpath='{.metadata.uid}')
printf 'New ConfigMap UID: %s\n' "${map_uid:?}"
actual=$("${k[@]}" get configmap "$map" -o json | jq -ej '.data["bundle.yaml"]' | sha256sum | cut -d' ' -f1)
test "$actual" = "$digest"
```

3. Update `spec.package.digest` in the source manifest. Use `EXT_UID`, `OLD_DIGEST` and `EXT_NAME` from the approved original installation. Keep the previous bundle for rollback. Preview a conditional patch on the existing Extension, not the fresh-create operation:

```bash
rv=$("${k[@]}" get extension "$EXT_NAME" -o json | jq -er 'select(.spec.secrets==null and .spec.sandbox==null) | .metadata.resourceVersion')
change=$(jq -cn --arg rv "${rv:?}" --arg uid "${EXT_UID:?}" --arg old "${OLD_DIGEST:?}" --arg new "sha256:$digest" '
  [{op:"test",path:"/metadata/uid",value:$uid},{op:"test",path:"/metadata/resourceVersion",value:$rv},
   {op:"test",path:"/spec/package/digest",value:$old},
   {op:"replace",path:"/spec/package/digest",value:$new}]')
patch_extension=(patch extensions.extensions.kamiwaza.ai "${EXT_NAME:?}" --type=json -p "$change")
"${k[@]}" "${patch_extension[@]}" --dry-run=server -o yaml
```

After approval, submit the same patch. On conflict, stop. Check the returned generation and the new package before declaring recovery:

```bash
generation=$("${k[@]}" "${patch_extension[@]}" -o jsonpath='{.metadata.generation}')
snapshot='{}'
deadline=$((SECONDS + 600))
while :; do
  remaining=$((deadline - SECONDS))
  if ((remaining <= 0)); then
    jq '.status.conditions' <<<"$snapshot" >&2
    exit 1
  fi
  if ! current=$(timeout "${remaining}s" "${k[@]}" get extension "$EXT_NAME" -o json); then
    jq '.status.conditions' <<<"$snapshot" >&2
    exit 1
  fi
  snapshot=$current
  jq -e --arg uid "$EXT_UID" --arg digest "sha256:$digest" --argjson g "$generation" '
    .metadata.uid==$uid and .metadata.deletionTimestamp==null and .metadata.generation==$g and
    .spec.package.digest==$digest' <<<"$snapshot" >/dev/null
  if jq -e --argjson g "$generation" 'any(.status.conditions[]?;
    .type=="Ready" and .status=="True" and .observedGeneration==$g)' <<<"$snapshot" >/dev/null; then break; fi
  sleep 2
done
```

The operator verifies the digest before it renders. An artifact that does not hash to the declared digest is refused.

**Legacy `KamiwazaExtension` (`extensions.kamiwaza.ai/v1alpha1`).** This kind is deprecated and frozen (ADR-0020), and the API server prints a deprecation warning. The operator still reconciles it. Its probes come from `spec.services[].healthCheck`. Patch the custom resource:

```bash
set -euo pipefail
legacy=(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=20s -n "${EXT_NS:?}")
test "$("${legacy[@]}" get namespace "$EXT_NS" -o jsonpath='{.metadata.uid}')" = "${EXT_NS_UID:?}"
resource="kamiwazaextensions.extensions.kamiwaza.ai/${EXT_NAME:?}"
installed=$("${legacy[@]}" get "$resource" -o json)
jq -e --arg uid "${EXT_UID:?}" 'select(.metadata.uid==$uid) | .spec.services | to_entries[] | {index:.key,name:.value.name}' <<<"$installed"
```

Choose the exact service index and name from this inventory. Set `PROBE_TYPE=exec` to repair the Node command or `PROBE_TYPE=httpGet` to replace it with HTTP. Set `HEALTH_PATH` to the approved absolute health path including the base path, and `HEALTH_PORT` to the numeric port. Both variants require an existing exec probe. The patch tests the original UID, version and service name:

```bash
[[ ${HEALTH_PATH:?} =~ ^/[a-zA-Z0-9_./-]+$ ]]
change=$(jq -ec --arg uid "$EXT_UID" --argjson i "${SERVICE_INDEX:?}" --arg service "${SERVICE_NAME:?}" \
  --arg type "${PROBE_TYPE:?}" --arg path "$HEALTH_PATH" --argjson port "${HEALTH_PORT:?}" '
  select(.metadata.uid==$uid and .metadata.deletionTimestamp==null and $i>=0 and $i==($i|floor) and
    $port>0 and $port<=65535 and $port==($port|floor) and .spec.services[$i].name==$service and
    .spec.services[$i].healthCheck.exec.command!=null) |
  "/spec/services/\($i)" as $base | ($base+"/healthCheck") as $health |
  [{op:"test",path:"/metadata/uid",value:$uid},
   {op:"test",path:"/metadata/resourceVersion",value:.metadata.resourceVersion},
   {op:"test",path:($base+"/name"),value:$service}] +
  (if $type=="exec" then [{op:"replace",path:($health+"/exec/command"),value:["node","-e",
    "fetch(\"http://127.0.0.1:\($port)\($path)\").then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"]}]
   elif $type=="httpGet" then [{op:"remove",path:($health+"/exec")},
    {op:"add",path:($health+"/httpGet"),value:{path:$path,port:$port}},
    {op:"add",path:($health+"/failureThreshold"),value:3}]
   else error("unsupported probe type") end)' <<<"$installed")
legacy_change=(patch "$resource" --type=json -p "$change")
"${legacy[@]}" "${legacy_change[@]}" --dry-run=server -o yaml
```

Review the result before submitting the identical patch. Stop on any conflict:

```bash
"${legacy[@]}" "${legacy_change[@]}"
```

If Core created the `KamiwazaExtension` from App Garden, Core can write the old probe again. Make the same change in the App Garden template.

### B. Platform component (operator-owned)

The operator renders every platform component (Core, Keycloak, the frontend, the metadata catalog, and so on) from the `KamiwazaPlatform`. Neither the platform chart nor the custom resource exposes probe overrides. A wrong probe on a platform component is an operator defect: collect the evidence from Step 1 and Step 2 and report it. Do not patch the Deployment; the operator reverts the change.

### C. Plain Deployment you own

Edit the manifest in source and re-apply (`kubectl apply -f`), or
`kubectl patch deploy <dep> --type=json` if there is no GitOps owner that would revert it.

---

## Verify the fix

After the owner reconciles the change, set `ROLLOUT_GENERATION` to the reviewed new Deployment generation. Review the rendered probe. Stop if it does not match the approved fix. Run the bounded check below. A timeout prints the workload and owner status before failure.

```bash
rc=0
"${client[@]}" rollout status "deployment/$DEPLOYMENT" --timeout=5m || rc=$?
for resource in deployment replicasets pods; do
  if [[ $resource == deployment ]]; then args=("$DEPLOYMENT"); else args=(-l "$SELECTOR"); fi
  "${client[@]}" --request-timeout=15s get "$resource" "${args[@]}" -o json >"$probe_record/$resource.json" || rc=1
done
jq '.items[] | {name:.metadata.name,status:.status}' "$probe_record/pods.json" || rc=1
if [[ -n ${EXT_KIND:-} ]]; then
  kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "${EXT_NS:?}" get "$EXT_KIND" "${EXT_NAME:?}" -o json |
    jq -e --arg kind "$EXT_KIND" --arg uid "${EXT_UID:?}" '
      .status, (.metadata.uid==$uid and (.metadata.generation as $g |
      if $kind=="extension" then any(.status.conditions[]; .type=="Ready" and .status=="True" and .observedGeneration==$g)
      else $kind=="kamiwazaextension" and .status.phase=="Running" and (.status.services|length)>0 and
        all(.status.services[]; .ready==true) end))' || rc=1
fi
test "$rc" = 0
check_controller "$probe_record/deployment.json"
jq -e --argjson generation "${ROLLOUT_GENERATION:?}" --slurpfile old "$probe_record/deployment" \
  --slurpfile original "$probe_record/pods" --slurpfile sets "$probe_record/replicasets.json" \
  --slurpfile pods "$probe_record/pods.json" '
  .metadata.uid as $uid | .metadata.annotations["deployment.kubernetes.io/revision"] as $revision |
  [.spec.replicas, .status.updatedReplicas, .status.readyReplicas] as $counts |
  [$sets[0].items[] | select(any(.metadata.ownerReferences[]; .controller and .uid==$uid))] as $owned |
  [$owned[] | select(.metadata.annotations["deployment.kubernetes.io/revision"]==$revision)] as $current |
  $uid==$old[0].uid and $generation>$old[0].generation and .metadata.generation==$generation and
  .status.observedGeneration==$generation and ($counts|unique|length)==1 and .spec.replicas>0 and
  ($revision|length)>0 and ($current|length)==1 and
  all($owned[]; .metadata.uid==$current[0].metadata.uid or (.spec.replicas==0 and (.status.replicas // 0)==0)) and
  ($pods[0].items|length)==.spec.replicas and all($pods[0].items[];
    .metadata.uid as $pod | ($original[0]|index($pod))==null and .metadata.deletionTimestamp==null and
    any(.metadata.ownerReferences[]; .controller and .uid==$current[0].metadata.uid) and
    any(.status.conditions[]; .type=="Ready" and .status=="True") and
    (.status.containerStatuses|length)>0 and all(.status.containerStatuses[]; .ready and .restartCount==0))' \
  "$probe_record/deployment.json"
```

**Pass:** the new Pod is `1/1 Running` with `restartCount: 0`, and the old ReplicaSet scales to 0. A native `Extension` reports `Ready=True`. A legacy `KamiwazaExtension` reports `phase: Running` and `ready: true` for every service.

---

## Worked example — workroom-manager frontend (basePath 404)

A real case from this platform:

- **Symptom:** `workroom-manager-...-frontend` in `CrashLoopBackOff`; backend healthy
  (`1/2 services ready`); pod logs `▲ Next.js ✓ Ready in 50ms`; last state Exit 0 / Completed.
- **Probe:** startup `exec [node /app/healthcheck.mjs]`, `failureThreshold: 1`.
- **Reproduced:** `node /app/healthcheck.mjs` → exit 1. The script fetched
  `http://127.0.0.1:3000/health`.
- **Found:** app uses `basePath=/workrooms` (`KAMIWAZA_APP_PATH=/workrooms`), so
  `/health` → **404** but `/workrooms/health` → **200**.
- **Fixed:** patched the legacy `KamiwazaExtension` CR's `services[frontend].healthCheck.exec.command`
  to fetch `/workrooms/health`. Operator re-rendered the Deployment; new pod went
  `1/1 Running`, 0 restarts; CR `phase: Running`, `2/2 services ready`.

The fix belongs upstream too: the image's baked-in `/app/healthcheck.mjs` should honor
the app's basePath rather than assuming `/health`. The CR patch is the in-cluster
remediation; the durable fix is in the extension image.

---

## Related

- [`../diagnostic-commands/`](../diagnostic-commands/) — the general triage this branches off.
- [`../../lifecycle/configuration-changes/`](../../lifecycle/configuration-changes/) — apply config changes (overrides) and roll workloads safely.
- [Custom CA trust](../../security/tls-trust/) and [extension egress policy](../../security/transport-egress/).
