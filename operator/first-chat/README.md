# First chat quickstart

## Purpose

Create one fresh platform and one small local `ModelDeployment`, then send one chat request to the served model. No UI action or product API creates model intent.

## Grounded design

One scenario directory holds ordered apply steps and a real chat check. Administrator policy in `operator-values.yaml` owns the namespace, registry, trust, Gateway, and outbound access. Tenant YAML owns typed platform and model intent.

- `ModelDeployment` is `serving.kamiwaza.io/v1alpha1`. `spec.deploymentId` is a UUID. `spec.state` is `running`, `paused`, or `stopped`.
- The engine-authored `spec.carriedPodTemplate` fetches the pinned GGUF artifact into an `emptyDir` and verifies its SHA-256. The operator does not download artifacts. A carried template cannot mount a PersistentVolumeClaim, a Secret, or a ConfigMap.
- Served-model Pods have no direct external egress. The `pull-model` init container reaches Hugging Face only through the approved enforcing proxy.
- The operator owns the model Deployment, Service, ServiceAccount, and NetworkPolicy. The NetworkPolicy admits only `core-api`, so the check uses a port-forward.

The [local model-serving matrix](../../models/local-serving/) covers GPU lanes and the `paused` and `stopped` states.

## Prerequisites

- Kubernetes 1.34 or later, the operator chart, and the cert-manager and trust-manager versions in `operator-values.yaml`.
- A dynamic RWO StorageClass. Replace `example-rwo` in `operator-values.yaml` and `platform.yaml`.
- The administrator-owned Gateway `kamiwaza-gateway` in `kw-first-chat`, DNS for `first-chat.example.invalid`, and certificate Secret `kamiwaza-gateway-tls`.
- Pull Secrets `registry-pull` and `kamiwaza-registry-credentials`, and every Secret under `spec.secrets.existing` in `platform.yaml`, in `kw-first-chat`.
- An HTTPS egress proxy that enforces destination policy. Replace `https://egress-proxy.example.invalid:3128` in `operator-values.yaml`. The proxy must admit `huggingface.co` and the CDN hosts that the download redirects to.
- In the operator namespace: ConfigMap `egress-proxy-root` (key `ca.crt`) with the CA that signs the proxy certificate, and ConfigMap `first-chat-egress-conformance` (key `result.json`) with the current proxy conformance result.
- Published certificate signer and workload identity agent images, pinned under `adminPolicy.images.pinned` with `capability: platformTransport`. The release data carries placeholder digests for these two images.

Replace every example domain and endpoint first.

## Install the operator

Use the [shared operator installation](../quickstart/) with this scenario's `operator-values.yaml`. The values set `rbac.transportManager.enabled: true`, because they carry `adminPolicy.transport`.

## Apply

```bash
kubectl diff --server-side --field-manager=platform-operator-user -k .
kubectl apply --server-side --field-manager=platform-operator-user -k .
```

## Observe

```bash
kubectl -n kw-first-chat wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=30m
kubectl -n kw-first-chat wait --for=condition=Ready modeldeployment/smollm2-cpu --timeout=20m
kubectl -n kw-first-chat get modeldeployment smollm2-cpu \
  -o jsonpath='{.status.phase}{"\t"}{.status.conditions[?(@.type=="Ready")].reason}{"\n"}'
kubectl -n kw-first-chat get deploy,svc,networkpolicy smollm2-cpu
kubectl -n kw-first-chat logs deploy/smollm2-cpu -c pull-model
```

Expected: phase `Ready`. The init log shows that the SHA-256 check passed.

## Chat check

```bash
kubectl -n kw-first-chat port-forward deploy/smollm2-cpu 18080:8080 &
curl -s http://127.0.0.1:18080/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"model":"smollm2-135m-instruct","messages":[{"role":"user","content":"Reply with exactly: declarative chat ready"}],"max_tokens":32}' \
  | python3 -c 'import json,sys; b=json.load(sys.stdin); print(b["model"], b["choices"][0]["finish_reason"])'
kill %1
```

Expected: model `smollm2-135m-instruct` and a stop reason. The command prints no answer text and no credential.

## Failure and reapply

A missing Secret, an unavailable StorageClass, or an unreachable proxy stays visible through conditions and the `pull-model` log. Reapplying the directory is a no-op for converged resources and never creates a second model identity. `spec.deploymentId` is immutable.

## Cleanup

```bash
kubectl -n kw-first-chat delete modeldeployment/smollm2-cpu kamiwazaplatform/kamiwaza
kubectl -n kw-first-chat get pvc
```

The operator deletes the model children with the `ModelDeployment`. The artifact is in an `emptyDir`, so no model data remains. `RetainData` preserves platform claims. Delete retained PVCs only after you review their contents. The Gateway, the proxy, controller installations, and prerequisite Secrets stay administrator-owned.

## Known operator gaps

- A declaratively applied `ModelDeployment` does not enter the Kamiwaza model inventory. The application API and the web interface do not list it, and the authenticated `/runtime/models/<deploymentId>` path does not route to it. Only models that the application creates appear there. The chat check therefore uses a port-forward.
