# Local model-serving matrix

> See [Local serving verification](../../VERIFICATION.md#local-serving) for observed results and unverified steps.

## Purpose

Serve one pinned SmolLM2 artifact through one `ModelDeployment` on CPU, NVIDIA, or AMD hardware. The tenant declares the model identity, the engine-authored Pod template, and the accelerator demand. Administrator policy owns outbound access. Kube-scheduler and the administrator-installed device plugins own placement and allocation.

## Contract

- `ModelDeployment` is `serving.kamiwaza.io/v1alpha1`. A served model sets `spec.engineName` and `spec.carriedPodTemplate`, and never `spec.external`.
- `spec.deploymentId` is a UUID. It is immutable.
- `spec.state` is `running`, `paused`, or `stopped`.
- `spec.gpuCount` and `spec.requiredVendor` (`nvidia` or `amd`) make the operator add the device request (`nvidia.com/gpu` or `amd.com/gpu`) to the first container.
- The operator owns the Deployment, Service, ServiceAccount, and NetworkPolicy. It hardens the Pod and refuses a template with host access, added capabilities, Secret or ConfigMap environment, pull Secrets, or any volume other than `emptyDir` and `downwardAPI`.
- The operator does not download artifacts. The template fetches the artifact into an `emptyDir` and verifies its SHA-256.
- The model lives in the platform namespace `kamiwaza-examples`. Only there does the platform project the authenticated model proxy and the trust bundle.
- `status.phase` is `Pending`, `Ready`, `Failed`, or `NoFit`. The `Ready` condition is the source of truth.

## Prerequisites

- A Ready `KamiwazaPlatform` in namespace `kamiwaza-examples`, installed by the [shared operator quickstart](../../operator/quickstart/).
- An administrator-owned HTTPS egress proxy that enforces destination policy. The fragment names it `https://model-egress-proxy.egress-proxy.svc.cluster.local:3128`. Change the URL to your proxy. The proxy must admit `huggingface.co` and the CDN host that the download redirects to. Add that host to `hosts` in the fragment if it is not in the list.
- ConfigMap `model-egress-proxy-ca` (key `ca.crt`) in the operator namespace. It holds the CA that signs the proxy certificate.
- ConfigMap `model-egress-proxy-evidence` (key `conformance.json`) in the operator namespace. It holds the proof that the proxy enforces destination policy.
- For the `nvidia` lane: the NVIDIA device plugin and a free `nvidia.com/gpu`.
- For the `amd` lane: the AMD device plugin and a free `amd.com/gpu`. The Pod runs as UID 65532, so the device plugin must give non-root access to the devices.

Served-model Pods in `kamiwaza-examples` have no direct external egress. Without the proxy, the `pull-model` init container fails.

## Files

| Path                   | Purpose                                                             |
| ---------------------- | ------------------------------------------------------------------- |
| `operator-values.yaml` | Operator chart additions: one authority, one destination, one proxy |
| `base/`                | The CPU `ModelDeployment`                                           |
| `cpu/`                 | CPU lane                                                            |
| `nvidia/`              | NVIDIA lane: CUDA image, `gpuCount: 1`, full GPU offload            |
| `amd/`                 | AMD lane: ROCm image, `gpuCount: 1`, full GPU offload               |
| `lifecycle/paused`     | Same model with `state: paused`                                     |
| `lifecycle/stopped`    | Same model with `state: stopped`                                    |

## Steps

1. Record the current operator release revision. You use it to revert.

   ```bash
   helm -n kamiwaza-examples-system history kamiwaza-platform-operator --max 1
   ```

2. Merge the fragment into the operator release. This step changes the shared install.

   The fragment adds `transport.trust.additionalAuthorities`, `transport.egress.destinations`, and `transport.egress.proxies`. Helm replaces lists. If the release already sets any of these lists, write the union of the existing entries and the fragment entries into the fragment first.

   ```bash
   helm upgrade kamiwaza-platform-operator <operator-chart> -n kamiwaza-examples-system \
     --reuse-values -f operator-values.yaml
   ```

3. Apply exactly one lane.

   ```bash
   kubectl diff --server-side --field-manager=model-owner -k cpu
   kubectl apply --server-side --field-manager=model-owner -k cpu
   kubectl -n kamiwaza-examples wait --for=condition=Ready modeldeployment/smollm2 --timeout=20m
   ```

## Verification

```bash
kubectl -n kamiwaza-examples get modeldeployment smollm2 \
  -o jsonpath='{.status.phase}{"\t"}{.status.conditions[?(@.type=="Ready")].reason}{"\t"}{.status.endpoint}{"\n"}'
kubectl -n kamiwaza-examples get deploy,svc,networkpolicy smollm2
kubectl -n kamiwaza-examples logs deploy/smollm2 -c pull-model
```

Expected: `Ready`, reason `KubernetesWorkloadReady`, and an endpoint on the Service. The init log ends with `OK`.

The model NetworkPolicy admits only `core-api`. Use a port-forward to send one streamed request:

```bash
kubectl -n kamiwaza-examples port-forward deploy/smollm2 18080:8080 &
curl -sN http://127.0.0.1:18080/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"model":"smollm2-135m-instruct","messages":[{"role":"user","content":"Reply with ready"}],"max_tokens":16,"stream":true}' \
  | grep -c '^data: {'
kill %1
```

Expected: a count greater than 1.

For a GPU lane, check that the device request is on the Pod:

```bash
kubectl -n kamiwaza-examples get deploy smollm2 -o jsonpath='{.spec.template.spec.containers[0].resources.limits}{"\n"}'
```

If no device is free, `status.phase` is `NoFit` and `status.noFit.reason` is `insufficient_capacity`. The operator does not fall back to CPU.

## Lifecycle

```bash
kubectl apply --server-side --field-manager=model-owner -k lifecycle/paused
kubectl -n kamiwaza-examples get deploy smollm2 -o jsonpath='{.spec.replicas}{"\n"}'
kubectl apply --server-side --field-manager=model-owner -k lifecycle/stopped
kubectl apply --server-side --field-manager=model-owner -k cpu
kubectl -n kamiwaza-examples wait --for=condition=Ready modeldeployment/smollm2 --timeout=20m
```

`paused` and `stopped` scale the Deployment to 0 and keep the Service. Reapplying the lane returns to `running`. A no-op reapply keeps the same `deploymentId` and Ready status.

## Cleanup

```bash
kubectl -n kamiwaza-examples delete modeldeployment smollm2
helm rollback kamiwaza-platform-operator <revision-from-step-1> -n kamiwaza-examples-system
```

The operator deletes its children with the `ModelDeployment`. The artifact is in an `emptyDir`, so no data remains.

## Limits

- A declaratively applied `ModelDeployment` does not appear in the Kamiwaza model inventory or the inference API. Only models that Core creates appear there.
- A served model outside the platform namespace does not become Ready when the platform protects the Core-to-model hop.
