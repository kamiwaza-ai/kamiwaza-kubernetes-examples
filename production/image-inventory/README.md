# Apply a reviewed image inventory

> [The 1.3.0 release signatures and 19 image attestations verified. Two vendor images and full signed runtime coverage remain open.](../../VERIFICATION.md#reviewed-images)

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

- The [operator quickstart](../../quickstart/platform/) installed, with its values files
  copied to local working files.
- Python 3, Helm `4.2` or later, `jq` and `kubectl`.
- The signed operator release artifact for the selected Kamiwaza release.
- Registry access for every digest in that release.

Extract `dist/compatibility.json` from the signed release artifact. Verify the
artifact and its provenance with the procedure shipped in the same release
before using the inventory. A file copied from another release, a pull-request
artifact, or an image tag is not release evidence. The helper accepts only
schema `platform.kamiwaza.ai/release-metadata-v3`.

From the repository root:

```bash
set -euo pipefail
umask 077
records=$(mktemp -d /tmp/reviewed-images.XXXXXXXX)
printf 'Private image records: %s\n' "$records"
cd production/image-inventory
export RELEASE_METADATA=/absolute/path/to/dist/compatibility.json
python3 -m json.tool "${RELEASE_METADATA}" >/dev/null
```

## 1. Select enabled capabilities

Pass each capability enabled by the platform values. The quickstart uses:

| Capability          | Include when                                          |
| ------------------- | ----------------------------------------------------- |
| `durableData`       | Always                                                |
| `identityAndAccess` | `spec.components.identityAndAccess.enabled` is `true` |
| `relationshipStore` | The platform runs its own relationship store          |
| `applicationAPI`    | Always                                                |
| `webInterface`      | Always                                                |
| `objectStorage`     | Always                                                |
| `sessionStore`      | Administrator policy uses `Bundled` (the default)     |
| `metadataCatalog`   | `spec.components.metadataCatalog.enabled` is `true`   |

Do not select `platformTransport`. The certificate signer, the workload
identity agent, and the Envoy transport proxy are administrator policy. Pin
them in the operator release under `adminPolicy.images.pinned`. The owned edge
needs its proxy even when optional transport policy is absent. The helper
refuses that capability.

Render the pins for the quickstart capabilities:

```bash
./render-platform-images.py "${RELEASE_METADATA}" \
  --capability durableData \
  --capability identityAndAccess \
  --capability relationshipStore \
  --capability applicationAPI \
  --capability webInterface \
  --capability objectStorage \
  --capability sessionStore \
  >"$records/kamiwaza-images.values.json"

python3 -m json.tool "$records/kamiwaza-images.values.json" >/dev/null
```

Omit `--capability sessionStore` for an external or disabled store. Add
`--capability metadataCatalog` only after enabling that component in the
platform values. The signed `1.3.0` inventory has 13 roles for the selection
above and 21 with the catalog. Check role identities, not just the count.

The output sets only `spec.version` and `spec.images.pinned`. Each pin names
`capability`, `role`, and the digest reference `ref`. JSON is valid YAML, so
the file is a values file for the `kamiwaza-platform` chart.

## 2. Render the platform release

Keep all files outside the checkout. Use the [installed release preview](../../lifecycle/configuration-changes/) with `TARGET=platform`, `OVERLAY="$records/kamiwaza-images.values.json"`, the exact installed chart and the recorded revision. In the preview, redirect `diff` output to `"$records/change.diff"` before the exit-code check. Review it privately, never in a recording. Helm replaces lists, so require every intended role in the final pin list. Stop on application version change and use the [upgrade procedure](../../lifecycle/platform-upgrade/) instead.

A missing required role is refused by platform preflight. A repository outside
administrator policy is reported as blocked. Do not bypass either result by
adding a tag or widening repository policy without review.

## 3. Apply and verify

Use the platform apply block in the preview guide with the same arguments. After the Helm test, capture runtime observations privately:

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get kamiwazaplatform kamiwaza -o json |
  jq -er '.spec.images.pinned[] | [.capability,.role,.ref] | @tsv' >"$records/declared.tsv"
kubectl --context "${EXPECTED_CONTEXT:?}" -n kamiwaza-examples get pods -o json |
  jq -r '.items[] | select(.metadata.deletionTimestamp == null) as $pod |
    ($pod.status.initContainerStatuses[]?, $pod.status.containerStatuses[]?) |
    select(.state.running or .state.terminated.exitCode == 0) |
    select(.imageID != null and .imageID != "") |
    [$pod.metadata.name,$pod.metadata.uid,.name,.image,.imageID] | @tsv' >"$records/observed.tsv"
```

For each selected capability and role, identify its intended workload and container from the reviewed release. Match owner UIDs, Pod UID and container name, including init containers and completed Jobs. Require current Ready replicas for long-running workloads. Record the exact observed digest for each. For a multi-architecture index, verify the running node's platform manifest and configuration against the signed index. If the runtime reports a shared or ambiguous image ID, require administrator runtime evidence for the requested reference and selected child. A requested image alone is not proof. List each missing or pending role as **unobserved**. Do not claim complete coverage with any unobserved pin or mismatch.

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
records. Keep them in the approved deployment system or securely retire the private records. Do not commit organization-specific registries or release artifacts
to this public examples repository.
