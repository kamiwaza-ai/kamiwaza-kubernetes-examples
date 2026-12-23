# Offline model import (air-gapped, Helm install)

> [A pack and a transfer that changed the digest both verified. The chart rendered the import Job, but no live install ran it.](../../VERIFICATION.md#offline-model-import)

**Scenario:** an air-gapped site receives only container images. It must run a Hugging Face model on the platform's own engines (llama.cpp, vLLM). Without internet access a model download fails with HTTP 503 and `Model hub (huggingface.co) unreachable: ...`. Pack the model into an image on a connected machine, carry the image in with the release images, and import it with one Helm value.

**Applies to:** Kamiwaza 1.4.1 and later, **installed with the Kamiwaza Helm chart and field kit**. The value is `core.offlineModelImports` in the chart's values. A platform managed by the Kamiwaza Platform Operator does not read this value. There, stage verified weights as in [declarative model serving](../../operator/model-serving/) instead.

**Tags:** #models #offline #air-gapped #helm-values

The full procedure, with sizing and every error message, is the field kit README (section 8, "Optional: bring a model in offline") and the Kamiwaza docs page [Import a Model Without Internet Access](https://docs.kamiwaza.ai/models/offline-model-import).

## Prerequisites

- Kamiwaza 1.4.1 or later, installed with Helm and the release's field kit. The chart refuses to render the import unless:
  - the built-in model registry is enabled (`registry.enabled` is not `false`), and neither `global.modelRegistry` nor `core.scheduler.registryExternalHost` is set;
  - `core.auth.enabled` is `true` (the import writes to Core's PostgreSQL database);
  - the Core image is pinned by tag or digest (release values and the field kit pin one).
- On a connected machine: the same field kit, `python3`, and a Docker `buildx` that builds multi-platform images, signed in to the registry you push to. For a gated or private model, `HF_TOKEN` set to a Hugging Face token.
- On the site: the field kit directory with its `site.env`, so `verify` can read your registry.
- Free space in the platform's model registry of at least 1.1 times the model size. The import checks this before it pushes anything. This is a separate limit from `stagingSize`, which is the import Job's own scratch space.

## Steps

The example packs `Qwen/Qwen3-0.6B-GGUF` and tags it `2026-12-23`. Use your own model and a tag you never reuse.

1. **Pack** (connected machine, in the field kit directory). Keep only the files the engine needs:

   ```bash
   REPO="registry.example.com/images/model-qwen3-0.6b-gguf:2026-12-23"
   bash kz-model-pack.sh pack Qwen/Qwen3-0.6B-GGUF --revision main \
     --include 'Qwen3-0.6B-Q8_0.gguf' --include LICENSE \
     --primary-file Qwen3-0.6B-Q8_0.gguf \
     --image "$REPO" --output-oci model-oci
   ```

   It downloads and checks each file, builds the image on the release's `model-fetch` image, and pushes it. It prints the image, the **manifest sha256** (64 hex characters) and the values entry. Keep all three. `--revision` accepts a branch, tag or commit and records the commit it resolved.

2. **Check before transfer:**

   ```bash
   bash kz-model-pack.sh verify model-oci --manifest-sha256 <manifest sha256>
   ```

   It prints `OK <platform>` for each platform, then `verified`.

3. **Transfer** the image beside the release images, to `<registry>/<project>/images/<name>:<tag>`. `<name>` is the last part of the repository you packed to; here it is `model-qwen3-0.6b-gguf`. Do not reuse a release image's name. A transfer that changes the image digest is fine: the manifest sha256 is the trust anchor, not the digest.

4. **Verify at the site** (field kit directory; it reads your registry with `site.env`'s account when the image host is its `HARBOR_URL`):

   ```bash
   bash kz-model-pack.sh verify <registry>/<project>/images/model-qwen3-0.6b-gguf:2026-12-23 \
     --manifest-sha256 <manifest sha256>
   ```

   Anything other than `verified` names the file that is missing or changed. Do not import until it passes.

5. **Configure.** Put the printed entry into a values file, for example `values-models.yaml`, under your existing `core:` key. [`values-snippet.yaml`](values-snippet.yaml) shows its shape. Keep `name`, `manifestSha256` and `stagingSize` as printed, keep `tag` equal to the tag you transferred, and leave `digest: ""` unless your transfer kept the digest. A stale digest wins over the tag.

6. **Import.** Upgrade with the file added. Use the path you installed with:

   - The field kit's `helm upgrade --install` block: add `-f values-models.yaml` to `VALUES=`, just before `-f values-kamiwaza.yaml`, and run the whole block again. Keep Helm's `--timeout` above the import's deadline: `70m` covers the default `activeDeadlineSeconds` of 3600. For a larger model, raise `activeDeadlineSeconds` by about one hour per 25 GB and set `--timeout` to the deadline plus 10 minutes.
   - `kz-install.sh`: add `--values values-models.yaml`. It waits for the longest deadline plus 10 minutes, and never under 70 minutes.
   - Argo CD: nothing waits for the import. After the Application syncs with the new values, use the wait below.

   The chart refuses a deadline at or above `core.scheduler.installerHelmTimeout` when that value is set.

## Verification

`MODEL` is the entry's `name`.

```bash
MODEL=qwen3-0-6b-gguf
kubectl -n kamiwaza wait --for=condition=complete --timeout=65m job -l kamiwaza.ai/offline-model-import="$MODEL"
kubectl -n kamiwaza logs -l kamiwaza.ai/offline-model-import="$MODEL" -c import --tail=-1 | grep '"model_id"'
```

The wait prints `condition met`. The last command prints one JSON receipt with the model's `model_id`, each file, and `changed`. `"changed": true` means the model was imported now; `"changed": false` means it was already there. Then open **Models** in the UI: the model shows as downloaded. Deploy it.

If the wait times out, read the `stage-weights` and `import` container logs and `kubectl describe` the Job and Pod. `ImagePullBackOff` means the image is not at the transferred path, lacks your nodes' platform, or the pull account cannot read it. `FileDigestMismatch` names a changed file. `RegistryInsufficientSpace` means the model registry is too full. Fix the cause, then delete the failed Job and rerun the same `helm upgrade`:

```bash
kubectl -n kamiwaza delete job -l kamiwaza.ai/offline-model-import="$MODEL"
```

## Upgrades and cleanup

The Job is `core-model-import-<name>-<hash>`. The hash covers the whole rendered Job spec, including the entry and the Core image, so an upgrade that changes the Core image starts a new import Job. An unchanged model is a no-op (`"changed": false`), but the new Job still pulls the weights image. After a successful import, either remove the entry from your values file (the imported model stays) or keep the weights image in the site registry. An entry whose image was pruned fails at the next upgrade with `ImagePullBackOff` on `stage-weights`.

## Trust boundary

`verify` and the import check every file against the manifest sha256 before anything is stored. The `stage-weights` init container itself runs from the weights image, before that check, so the check protects the model files, not the code in that step. The pack builds on the release's `model-fetch` image. Pin `digest` when your transfer preserves digests.

## Alternative

If your site already serves the model from an HTTPS endpoint, register it as an external model instead (docs: **OpenAI-Compatible Chat**). A private address needs `core.scheduler.allowInsecureModelEndpoints: true`. For a private CA, see [custom TLS trust](../../security/tls-trust/).
