# Apply a reviewed image inventory

> [Running development pins matched. Signed release provenance remains unverified.](../../VERIFICATION.md#reviewed-images)

Use the image inventory shipped with a Kamiwaza release to create auditable
`KamiwazaPlatform.spec.images.pinned` intent. This workflow works for every
qualified image variant because the platform API records image digests, not a
compliance mode.

**Tags:** #operator #images #supply-chain #fips

This example does not decide whether an image is approved or FIPS-qualified.
That decision belongs to signed release evidence. The helper validates selected
inventory entries and refuses tags, duplicate roles, unknown capabilities, and
non-resolving placeholder digests.

The `kamiwaza-platform` chart already ships the reviewed pins of its own
release as chart defaults. Use this workflow when the platform must run a
reviewed set from a different signed release metadata file, for example a
release whose platform chart you do not install unchanged.

## Prerequisites

- The [operator quickstart](../quickstart/) installed, with its values files
  copied to local working files.
- Python 3, Helm `4.2` or later, and `kubectl`.
- The signed operator release artifact for the selected Kamiwaza release.
- Registry access for every digest in that release.

Extract `dist/compatibility.json` from the signed release artifact. Verify the
artifact and its provenance with the procedure shipped in the same release
before using the inventory. A file copied from another release, a pull-request
artifact, or an image tag is not release evidence. The helper accepts only
schema `platform.kamiwaza.ai/release-metadata-v3`.

From the repository root:

```bash
cd operator/reviewed-image-inventory
export RELEASE_METADATA=/absolute/path/to/dist/compatibility.json
python3 -m json.tool "${RELEASE_METADATA}" >/dev/null
```

## 1. Select enabled capabilities

Pass each capability enabled by the platform values. The quickstart uses:

| Capability          | Include when                                          |
| ------------------- | ----------------------------------------------------- |
| `durableData`       | Always                                                |
| `identityAndAccess` | `spec.components.identityAndAccess.enabled` is `true` |
| `relationshipStore` | ReBAC is enabled                                      |
| `applicationAPI`    | Always                                                |
| `webInterface`      | Always                                                |
| `objectStorage`     | Always                                                |
| `metadataCatalog`   | `spec.components.metadataCatalog.enabled` is `true`   |

Do not select `platformTransport`. The certificate signer, the workload
identity agent, and the Envoy transport proxy are administrator policy. Pin
them in the operator release under `adminPolicy.images.pinned`, and only when
the admin policy declares platform transport. The helper refuses that
capability.

Render the pins for the quickstart capabilities:

```bash
./render-platform-images.py "${RELEASE_METADATA}" \
  --capability durableData \
  --capability identityAndAccess \
  --capability relationshipStore \
  --capability applicationAPI \
  --capability webInterface \
  --capability objectStorage \
  >kamiwaza-images.values.json

python3 -m json.tool kamiwaza-images.values.json
```

Add `--capability metadataCatalog` only after enabling that component in the
platform values.

The output sets only `spec.version` and `spec.images.pinned`. Each pin names
`capability`, `role`, and the digest reference `ref`. JSON is valid YAML, so
the file is a values file for the `kamiwaza-platform` chart.

## 2. Render the platform release

Pass the pins as the last values file. Helm replaces a list as a whole, so the
rendered `spec.images.pinned` contains only the selected pins and none of the
chart defaults. This step does not contact the cluster:

```bash
helm template kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples \
  --values ../quickstart/platform-values.local.yaml \
  --values kamiwaza-images.values.json \
  >kamiwaza-platform.reviewed.yaml
```

Review the exact change before you upgrade the release:

```bash
helm get manifest kamiwaza --namespace kamiwaza-examples \
  >kamiwaza-platform.current.yaml
diff -u kamiwaza-platform.current.yaml kamiwaza-platform.reviewed.yaml
```

A missing required role is refused by platform preflight. A repository outside
administrator policy is reported as blocked. Do not bypass either result by
adding a tag or widening repository policy without review.

## 3. Apply and verify

```bash
helm upgrade kamiwaza "${CHART_REPOSITORY}/kamiwaza-platform" \
  "${chart_version_args[@]}" \
  --namespace kamiwaza-examples \
  --values ../quickstart/platform-values.local.yaml \
  --values kamiwaza-images.values.json \
  --timeout=5m

helm test kamiwaza --namespace kamiwaza-examples --timeout 35m

kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{range .spec.images.pinned[*]}{.capability}{"/"}{.role}{"\t"}{.ref}{"\n"}{end}'

kubectl -n kamiwaza-examples get pods \
  -o jsonpath='{range .items[*].spec.containers[*]}{.image}{"\n"}{end}' \
  | sort -u
```

Compare the declared pins, observed Pod images, and signed release inventory.
All three must identify the reviewed digests. Image names or tags alone do not
prove that match.

For a FIPS-qualified release, retain the release's exact-image scan,
attestation, and runtime evidence with the installation record. The operator
uses the same platform API and workload contract for standard and qualified
images. It does not infer or advertise FIPS status from an image name.

## Update procedure

Do not edit one digest in place. Obtain the next signed release metadata,
regenerate the pins, inspect the full rendered diff, then follow the release's
upgrade procedure. Upgrade the operator release before the platform release.
This keeps related application and migration roles on the set tested together.

## Local helper verification

The focused checks exercise capability filtering, exact-digest refusal, the
schema version, and the output shape:

```bash
python3 -m unittest discover -s . -p 'test_render_platform_images.py'
```

## Cleanup

The generated values file and rendered manifests are local installation
records. Keep them in the approved deployment system or remove them from this
checkout. Do not commit organization-specific registries or release artifacts
to this public examples repository.
