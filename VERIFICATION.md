# Scenario verification status

**47 scenarios and 4 supporting guides.** These checks do not qualify a release. The native tests used a three-node development installation reporting platform version `1.3.0`, not a signed `1.5.0` installation. They do not establish FIPS compliance or cold pulls of all images.

**Runtime** means an observed result. **Dry run** means the API evaluated the request without persisting it. **Native** identifies the development installation above. **Lab** identifies an earlier environment. **Kind** identifies an isolated Kubernetes 1.36.1 installation with synthetic data, development images and a locally built manager. **Offline** means a render, a focused test or a contract review.

All 28 retained Kustomizations rendered with offline LDAP inputs. Server dry-runs accepted 25 resource instances after adapting names and namespaces: 13 model deployments, seven platforms, four extensions and one sandbox pool. These are not runtime results.

**Earlier cleanup:** The platform was Ready at its current generation. Both manager replicas, both API replicas and all 27 running Pods were ready. Both Helm values matched the restored baseline. The 10 original claims and 11 stateful Pods retained their identities.

**2026-12-16 follow-up:** The native tests below used the development installation, not a signed release. The platform retained all ten claims. A Core tasks Pod and the etcd client check Job changed during configuration tests. Diagnostics found an existing workload failure. The independent review decisions below predate these tests.

Jump to [platform](#platform-and-lifecycle), [models, extensions, scheduling and networking](#models-extensions-scheduling-and-networking), [security](#security), [operations, observability, tenancy and troubleshooting](#operations-observability-tenancy-and-troubleshooting) or [supporting guides](#supporting-guides).

See the [native installation results](https://github.com/kamiwaza-ai/kamiwaza-kubernetes-examples/pull/28#issuecomment-7716163801) and [telemetry, extension and dashboard checks](https://github.com/kamiwaza-ai/kamiwaza-kubernetes-examples/pull/28#issuecomment-7717675028). Follow-up tests covered the registry, directory, hosted credentials and model failures.

**2026-12-23 layout change:** Scenarios moved from `operator/` and `operations/` into task-based folders: `quickstart/`, `production/`, `lifecycle/` and `catalog/`, plus the existing `security/`, `models/`, `extensions/`, `multi-tenancy/`, `networking/`, `scheduling/` and `troubleshooting/` folders. The four transport scenarios under `security/` gained a `transport-` prefix. No scenario was retired or added, and the results below did not change. Entries in `verify/history.tsv` and the reports under `verify/mutation/` recorded before this date name the earlier paths.

### What left the inventory

Of 63 previous entries, 12 were retired, not passed:

- The cluster API does not serve the proposed cross-cluster `FederationLink`. This does not affect [directory federation](security/ldap/).
- The regional Bedrock override is obsolete. Use the [hosted provider inputs](models/hosted-provider/#choose-one-variant) for the Region. The native check stopped at the missing credential.
- The historical Helmfile trust guide, demonstration PKI, edge anchor, extensions overview, trust webhook, external model proof of concept, ingress override and two offline Kaizen patches do not apply to the operator. Use [CA trust](security/tls-trust/), [egress](security/transport-egress/) and [external TLS](security/external-edge/).
- The privileged debug Pod required broad access. Use [scoped diagnostics](troubleshooting/diagnostic-commands/) instead.

On 2026-12-18 the Gateway access scenario and the `rejected-gateway-route` diagnosis case were also retired, not passed. The front door in front of `kamiwaza-envoy:9443` belongs to the administrator, and the operator does not depend on a Gateway implementation. Internal Gateway runs had passed, but public DNS, an external listener and browser sign-in were never verified. [Service access](networking/external-access/#verify-public-access) keeps the public check without prescribing a front door.

## Site prerequisites outside the lab

The lab cannot produce some evidence, so these items are site prerequisites, not lab gates. A "Still requires" line below that names one of them stays open until a site verifies it. Each item needs a site that has the resource:

- A signed `1.5.0` release, including the FIPS images and a cold pull of every image.
- Three real failure zones, for placement, disruption and recovery.
- NVIDIA and AMD accelerators, for device requests, utilization and inference.
- Public DNS and external traffic through the administrator's front door.
- A supported release pair, for upgrade and adoption with a schema transition.
- The application image the site intends to run, tested with its own policy.

## Independent review record

On 2026-12-15 the independent reviewer declined `71f5daf`. The following corrections were included in the local `9fa7193` snapshot. A fresh review of `9fa7193` also declined it. The most recent independent decision before these edits was **not ready to ship** on `2bcc16c` (2026-12-16). Later corrections do not inherit approval. The tables record the gaps at review time.

| Prior finding | Correction checked offline at `9fa7193`                                           | Still needs live evidence  |
| ------------- | --------------------------------------------------------------------------------- | -------------------------- |
| F1            | Standalone policy changes rejected mismatched contexts, namespaces and revisions. | Manager policy rollout     |
| F2            | Fresh production setup and receipt checks refused a replacement platform.         | Strict production install  |
| F3            | Existing monitoring integration stopped on an occupied or unreadable target.      | Selected stack integration |
| F4            | Withdrawal checked five peers and preserved policy on denied reads.               | Authorized withdrawal      |
| F5            | Drift selection refused a different workload or owner.                            | Controlled recovery        |
| F6            | Both catalog Jobs rejected redirects and unexpected response codes.               | Catalog requests           |
| F7            | Two-namespace PostgreSQL fixtures distinguished rates, sizes and utilization.     | Scraped series             |
| F8            | Tomo request fixtures distinguished missing, zero and three errors.               | Dashboard reimport         |
| F9            | Partial creation retained successful identities in both extension guides.         | Interrupted installation   |
| F10           | Both guides checked package bytes and digest-bound cleanup.                       | Approved packages          |
| F11           | EndpointSlice checks distinguished ready, empty and denied reads.                 | Site diagnostics           |
| F12           | Probe patch preview checked original identity and rejected stale readiness.       | Owned rollout              |
| F13           | A timed-out probe collected status and failed.                                    | Failure rehearsal          |

### Subsequent decisions

Each row names the snapshot judged, not a verdict on the following changes. All findings were accepted. The corrected snapshots through `2bcc16c` received another independent review. The last row describes this revision, pending independent review. The checks below used local fixtures, not new cluster operations. Earlier route, collector and Pod shell checks were one-off runs. The workstation suite now exercises those published checks.

| Reviewed snapshot | Independent decision | Corrections and offline check                                                                                                                                                       | Remaining live prerequisite                                                              |
| ----------------- | -------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| `9fa7193`         | No, 11 findings      | `b5464f0`: checked original exporter and worker identities, policy deletion, readiness, catalog HTTP and `promtool` queries.                                                        | Native rollout, exporter retirement and catalog                                          |
| `b5464f0`         | No, 9 findings       | `295d81d`: refused replacement managers and platforms, tested both probe patch variants, hosted credentials and disruption ownership.                                               | Image pull, hosted provider and multi-zone disruption                                    |
| `295d81d`         | No, 11 findings      | `e939c60`: exercised First chat handoff, model timeouts, resumed exporter withdrawal, bounded Jobs and missing telemetry.                                                           | Inference, monitoring integration and Job completion                                     |
| `e939c60`         | No, 8 findings       | `009fbc8`: checked policy guards, conditional egress cleanup, installation identity and authentication conflicts. Retired obsolete waivers.                                         | Approved administrator changes and strict identity                                       |
| `009fbc8`         | No, 10 findings      | `ee06016`: checked route creation, collector and manager inputs, proxy keys, incident counts, renderer diagnostics and terminal Jobs. Added the secure manifest to the Job receipt. | Route exposure, collector traffic and incident capture                                   |
| `ee06016`         | No, 11 findings      | `08d06ac`: checked service and collector identities before exposure, manager readiness, grant withdrawal, private previews and scoped telemetry.                                    | Live routing, sink activation, Loki and fresh dashboard imports                          |
| `08d06ac`         | No, 14 findings      | `de1fdad`: pseudonymize agent labels, check route endpoints and active sinks, bind model streams to owned Pods, save partial catalog results and reject redirected health checks.   | Real routing, export, model traffic, catalog recovery and reporting database deployment  |
| `de1fdad`         | No, 11 findings      | `3005964`: verify serving addresses, device requests, route status and OIDC targets; recover mixed Job logs and bound writes.                                                       | Admission of the new Job, real endpoint transitions and accelerator use                  |
| `3005964`         | No, 9 findings       | `d56b152`: compare live route intent, verify database, model and telemetry destinations, check policy before setup, preserve interrupted logs and label submissions.                | Live routing, reporting access, model traffic, telemetry and ambiguous writes            |
| `d56b152`         | No, 8 findings       | `720600b`: recheck route acceptance and listener programming, reject proxy routing, check database DNS and model image, and use the private extraction root.                        | DNS changes, admission of the three direct clients and live recovery                     |
| `720600b`         | No, 8 findings       | `87f903e`: require exact conditions and approved DNS, verify direct Service routing and Pod readiness, timestamp the continuity probe and retain load results promptly.             | Live DNS, three-zone eviction and full downscale observation                             |
| `87f903e`         | No, 9 findings       | `0a87d18`: check webhook targets before setup, require TCP and bracket eviction samples, share verified load targets and preserve failed Job logs.                                  | Live credential setup, eviction, scaling and inference                                   |
| `0a87d18`         | No, 7 findings       | `2bcc16c`: resolve Service targets against Ready Pods, pin the webhook chart, check direct receiver responses, and require probe progress after recovery.                           | Gateway publication, live webhook delivery, three-zone disruption and scaling            |
| `2bcc16c`         | No, 8 findings       | Current changes: check listener permissions, collector readiness, chart pins, pull credentials, zone placement and fresh metrics; separate webhook admission revisions.             | Live chart installation, DNS publication, metrics recovery and current webhook admission |

### Checks for findings against `de1fdad`

All eleven were accepted and addressed in `3005964`. Run `python3 -m unittest discover -s tests -p test_workstation_checks.py` for the fixtures below. The inventory command is `python3 -m unittest discover -s tests -p test_scenario_inventory.py`. Manual comparisons are not automated checks.

| Finding                               | Correction and result                                                                             | Still requires             |
| ------------------------------------- | ------------------------------------------------------------------------------------------------- | -------------------------- |
| F1: Envoy address drift               | Gateway, collector and Core fixture rejected different Pod addresses and families.                | Gateway traffic            |
| F2: OIDC disclosure after replacement | Operator fixture observed zero Secret writes on changed namespace, platform, manager or revision. | Dedicated manager          |
| F3: Mixed catalog logs                | Failed Job fixture recovered the matching URN before the traceback.                               | Live ingestion failure     |
| F4: OTLP port drift                   | Collector fixture rejected a different resolved port.                                             | Real export                |
| F5: Continuity evidence               | Inventory passed. Both multi-zone entries now distinguish the earlier admitted Job.               | Current Job admission      |
| F6: Server lane mismatch              | Model fixture rejected changed images and device requests.                                        | Accelerator utilization    |
| F7: Unrelated continuity responder    | Core fixture rejected endpoints outside the verified set.                                         | Three zones                |
| F8: Pending parent                    | Route fixture accepted delayed current status, not stale status.                                  | Gateway controller         |
| F9: Unbounded writes                  | Manual Bash parsing and deadline inspection passed.                                               | Interrupted cluster writes |
| F10: Missing replay inputs            | Workstation suite passed with the published guide and jq inputs.                                  | Site-specific behavior     |
| F11: Diagnostic success line          | Manual comparison matched the healthy external-component output.                                  | Live diagnostics           |

## Offline receipt revisions

The `commit` column in `verify/history.tsv` and `verify/ledger.tsv` records HEAD when the command ran. For measurements on an edited tree it is the **base**, not necessarily the tested source. In particular, inventory hash `67d2be3331dd61fb` and workstation hash `73b69d1b0e605b76` ran over edits based on `8ba0afe`. The companion `receipt-inputs-4b3fa98.tar` contains the file tree from `4b3fa985983f7021d80249ac7f9a442635a5c6fe` with only private YAML image locations replaced. No file in either covered set required substitution. Extract it separately and run the two commands from its `verify/ledger.tsv` at its root. Its `verify/mutation/` reports describe the original runs. No repository history is required. Timestamps refer to the original offline runs, not a release or a live test.

## Platform and lifecycle

### [Quickstart](quickstart/platform/)

**Runtime (native):** Current-generation `Ready=True`, verifier and Helm test passed after upgrade. **Runtime (lab):** Fresh non-FIPS installation passed.

**Runtime (Kind):** The fresh non-FIPS installation passed the verifier and Helm test at generation 3. This Core build required a license. The administrator Secret name also mattered; see [authentication](#authentication).

**Still requires:** A fresh install needs pullable signer, agent and proxy images and nodes that can run the pinned Keycloak FIPS image. Test the signed release separately.

### [First chat](quickstart/first-chat/)

**Dry run (native):** The CPU model passed server dry-run.

**Runtime (Kind):** The pinned CPU server returned a nonempty completion with the expected model ID and a normal stop. The lab staged the approved artifact in an offline init image and verified its SHA-256 before startup. The request used the recorded Service backend, not Core inference routing.

**Runtime (native):** The lab staged the same weights offline and verified their SHA-256 in the init container. On a Ready platform, both a member and an administrator found the deployment in Core inventory. Both received a nonempty answer with the expected model and `stop` through `/runtime/models/{deploymentId}/v1/chat/completions`. The same anonymous request returned 401.

**Runtime (Kind, enforcing proxy):** The CPU model first reported `WorkloadIdentityRejected`, because the local-serving fragment declared transport without the `CoreToServedModel` hop. The fragment now declares it. The artifact download then failed: curl applies `CURL_CA_BUNDLE` to the origin, not to an HTTPS proxy. The template now passes `--proxy-cacert`. With both corrections, the init container downloaded 105,664,172 bytes through the proxy (CONNECT 200 to the two approved hosts), verified the SHA-256 and the model reached Ready. Through the edge, an administrator and a member each received a completion (200) and the anonymous request returned 401.

**Still requires:** Nothing in the lab.

### [Reviewed images](production/image-inventory/)

**Runtime (native):** Reviewed development pins matched both managers and eight running Core and frontend containers. **Offline:** Inventory selection and refusal tests.

**Follow-up (native):** All 46 observed regular and init container instances across 21 platform-owned Pods matched the expected image identities. This is runtime evidence, not signature verification.

**Signed 1.3.0:** Both charts, the operator archive and the manager digest map passed SHA-256 and signature verification. The inventory contained 24 roles and 21 distinct references. All 19 GitHub-backed references passed digest and provenance checks. Vendor checks for the session store and proxy timed out. The bundled store brings the non-catalog selection to 13 roles.

**Runtime (isolated):** All 45 container observations in 20 owned Pods matched ten development references. Six references also appeared in the signed inventory.

**Still requires:** Vendor verification and a complete signed installation. Development runtime matches do not prove release or FIPS qualification.

### [Namespace scopes](multi-tenancy/namespace-scopes/)

**Runtime (native):** Manager could read in scope. Node reads, namespace creation, Pod exec and out-of-scope Deployment and Secret access were denied.

**Runtime (Kind):** The manager and platform shared a namespace. The same release switched to all-namespace watch with two targets, then returned to one. Both replicas and the platform reached Ready under each policy revision.

**Scope:** Each mode passed 23 authorization checks. The broad watch could read platform and model resources outside the allowlist. It could not read, list or create Secrets there or patch Deployments there. Restoration removed the additional grants.

### [Chart upgrades](lifecycle/operator-upgrade/)

**Runtime (native):** Manager and application pins upgraded. Stored CRD version stayed `v1alpha1`. Authentication, migrations and scale worked afterward. Temporary Helm changes rolled back to the upgraded values.

**Preview:** Compared both signed 1.3.0 targets and hooks with installed development releases. Seven CRDs used `v1alpha1` storage in both. The signed target lacks the development API's `spec.upgradeConfirmation` field.

**Still requires:** A supported release pair with a schema transition. Policy rollback is not a platform downgrade.

### [Declarative serving](models/declarative-serving/)

**Runtime (native):** A deleted child Deployment returned with a new UID under the same model. Pause and stop conditions matched intent.

**Runtime (Kind):** Two diagnostic deployment IDs appeared in authenticated Core inventory. The placement fixture recovered after removing the GPU request. Its controller recreated a deleted child under the same model UID. Stopping the model left zero desired and observed replicas.

**Runtime (Kind):** Core listed the exact deployment ID. A signed-in member and an administrator each received a nonempty completion through the HTTPS route. The same anonymous request returned `401`.

Pause and stop left the same Service with zero endpoints. The route returned `404` after stop. Each resume restored a ready endpoint and a member completion. Deleting the model removed its Deployment, Service and EndpointSlices.

**Scope:** The CPU engine used checksum-verified offline weights. This checks inference and route authorization, not an external model download or cross-tenant isolation.

### [Independent extensions](extensions/native-extension/)

**Offline:** The public bundle hashes to `a683f8178baf…` and its ConfigMap and Extension pins match. Every mirror substitution changes the bytes and requires repinning. **Runtime (native):** An earlier web extension (bundle `cbdaa2abe6cc…`) reached Ready and served health 200. The protected route returned 401 without credentials and 200 with them. `DigestMismatch` cleared after restoring the package.

**Follow-up (native):** With the installed development frontend and its recomputed package digest, `example-web` reached Ready, reported `DigestMismatch` on changed bytes, and recovered when the original bytes returned. Removing the root and bundle left platform generation, claims and workloads unchanged. Nested Kind could not start the user-namespace sandbox; k3s could.

**Still requires:** Test the intended application image and policy at the target site.

### [Drift repair](lifecycle/drift-repair/)

**Runtime (lab):** Frontend replacement changed its UID and restored HTTPS 200. Generation, storage, Secrets, Jobs, model roots and legacy extension roots did not change. The baseline did not include native Extension roots.

**Runtime (native):** The operator replaced the deleted frontend in 33.4 seconds. HTTPS returned HTML. The platform generation, 19 Secret metadata pairs, three completed Jobs, ten claims and independent extension did not change during repair.

**Scope:** This measures stateless recovery, not downtime. See [retention and recovery](#retention-and-recovery) for stateful data.

### [Adoption](lifecycle/adoption/)

**Blocked:** The signed 1.3.0 metadata matches the exact 1.1.0 retirement edge. Preview renders, but the chart rejects the required confirmation and the CRD lacks the field. The development controller passed isolated handoff checks.

**Still requires:** Exact supported source, controller and CRD handoff, preserved service and data.

### [Controlled upgrade](lifecycle/platform-upgrade/)

**Blocked:** The signed 1.3.0 chart rejects `spec.upgradeConfirmation`. The active 1.2.0 source is unsupported. Development API-server tests covered denied preflight, reuse of completed migrations and retention of failed Jobs. No live migration ran.

**Still requires:** Isolated source installation, tested restore and complete upgrade to the target.

### [Deletion](lifecycle/deletion/)

**Runtime (lab):** `RetainData` preserved PVC, credential and database identities.

**Runtime (Kind):** After `RetainData` uninstall, the edge Pod continued draining. Once the old workloads exited, reinstalling the same chart and values gave the platform a new UID. All nine PVCs and 17 generated Secrets kept their UIDs and changed to the new owner label. No old labels remained. The independent Extension and ModelDeployment survived. Both PostgreSQL Pods changed, but both database system identifiers matched. The verifier, Helm test and administrator sign-in passed. The owner reopened the original workroom and the revoked member still received 404.

**Scope:** The test covered `RetainData` with synthetic data. Eight claims were Bound and one awaited a workload. It did not simulate losing a volume.

### [Registry](production/private-registry/)

**Runtime (native, before the HTTPS change):** A restricted 1 GiB fixture refused anonymous access (401). Authenticated push and pull succeeded. Manifest and blob bytes matched by digest after Pod replacement.

**Signed example:** The standalone registry digest matched the signed archive and the remote manifest. All five resources passed server dry-run with `100Gi`. No volume was allocated.

**HTTPS (loopback):** Core `411bd0487d` (published as `0a1c16459c` after a rebase; the two differ only in diff context lines) and the registry configuration from `39a8ba8500` ran against Distribution 2.8.3 with temporary storage, credentials and a private test CA. The test changed the bind address and file paths. TLS 1.3 negotiated. Anonymous access returned 401. Core pushed an 8 KiB file and pulled identical bytes by manifest digest before and after replacing the server certificate and restarting the registry. Expired, wrong-host and untrusted certificates each stopped the download before it created a file.

**Model staging (loopback):** Core `43479d0d89` (published as `e24af9ac7c` after a rebase, with an identical patch) ran both staging scripts with upstream `crane` 0.22.1 and a temporary Docker configuration. A private mount namespace resolved the registry Service name to loopback. Both scripts retrieved the expected bytes. The single-file script rejected expired, wrong-host and untrusted certificates. After password rotation, it refused the old credential. Core and staging succeeded with the replacement. Against an HTTP-only server, Core and both scripts failed without sending an HTTP GET. Both scripts recovered after HTTPS returned.

**Runtime (Kind):** The signed registry image ran from the five published resources with a 5 GiB claim and a certificate from a private lab CA that the platform trust bundle already held. TLS 1.2, an untrusted CA and anonymous `/v2/` were refused. A pushed 8 KiB artifact pulled back byte-identical by digest before and after Pod eviction, with the claim and volume unchanged. A node that trusted the lab CA, without skipping verification, pulled an image with the reader credential and was refused without it. The operator continuity probe reported `ModelArtifactStoreReady`. After publisher password rotation it reported `ModelArtifactCredentialsRejected`; after the credential Secret was replaced it returned to Ready and Core rolled with the new credential version. Core's staging init container, rendered by Core with the signed model-fetch image, staged the blob with a matching SHA-256 before and after reader rotation. A stale reader credential produced `ModelFetchFailed`.

**Finding:** Staging follows an HTTPS redirect to plain HTTP. A registry that answered every blob with an `http://` location received a plaintext GET without the credential, and the init container accepted the bytes. The digest still protects integrity, but model bytes travel unencrypted. The fix belongs in the model-fetch image. The operator does not watch credential Secrets, so recovery after the replacement waited for the 10-minute blocked-platform backstop (7 minutes 45 seconds here).

**Still requires:** Staging that refuses redirects to HTTP, repository-scoped authorization (Distribution needs a token server, and the operator probe sends only Basic authentication) and 100 GiB of storage.

### [Transport scopes](security/transport-scopes/)

**Offline:** Conflicting scope rejected. **Runtime (lab):** Both approved namespaces had matching bundle digests and revisions, no authority Secret and no default account access to manager Secrets.

**Runtime (native):** The platform trust bundle matched its digest and policy revision. Two isolated namespace administrators authenticated with three effective groups each. Both used dedicated ServiceAccounts outside the trust targets.

All 12 checks in their own namespaces allowed access. All 36 checks against the peer, platform and manager namespaces denied access. Eight complete rules reviews confirmed the scope. Both test namespaces were removed.

**Runtime (Kind):** The manager ran in its own namespace with a Calico network policy enforcer. Adding a second approved namespace published the distribution there with the same digest and policy revision, no owner reference and no authority Secret. The platform stayed `Ready=True`. A tenant administrator bound to `admin` in that namespace could create Deployments there. All 18 checks against the manager and platform namespaces were denied, including both authority Secrets, `pods/exec`, ServiceAccount tokens and impersonation.

A Pod in the tenant namespace that copied the application API's labels could not connect to the application API, the edge, the relational store, the session store or the coordination store. From the platform namespace, the application API and the edge accepted the same probe.

Removing the namespace from all three lists in one revision left the copy behind and raised `TrustDistributionRetained`. During the manager rollout, the old manager briefly reported `EgressTrustForbidden` for about 30 seconds. Restoring the grant for one revision pruned the copy and cleared the advisory. The two-step procedure is now in the example.

With `watchAnyNamespace: true`, the platform stayed `Ready=True`. The manager could list Pods and ConfigMaps in other namespaces but could not read, list, create, update or delete Secrets outside the approved namespace. Returning to the bounded scope removed the cluster-wide read again.

**Still requires:** Nothing in the lab. A site with a different policy enforcer should repeat the traffic checks.

### [Production secure](production/secure-deploy/)

**Dry run:** The signed manager chart rendered with the secure overlay. The platform with regenerated pins and the four policy-check objects passed strict server admission. **Offline:** The policy Job refuses a replacement platform UID. No approved production identity or protected domain was available.

**Runtime (Kind):** A fresh installation in new namespaces used 16 administrator-created Secrets and a locally built manager. Without internal hops, `durableData` blocked with `HopUnprotected` and the application did not start. With the hops and client certificate now in `operator-values.yaml`, the platform reported `Ready` with 20 platform-owned hops. The model artifact, catalog and telemetry components reported `DisabledByPlan`. The policy Job confirmed the platform UID and generation. Unauthenticated API requests through the edge returned 401. Cleanup removed the check grants by UID and deleted the platform. All nine claims and 37 Secrets kept their UIDs.

**Scope:** The test used Kind with a development CA, not an approved production identity or protected domain. It used one failure-domain label per worker, not real zones. The registry was not deployed because the empty registry grant disables model artifacts.

### [Deployment profiles](production/deployment-profiles/)

**Runtime (isolated):** Development and restricted reached current `Ready=True`, `Blocked=False` and passed Helm tests. The restricted manager reported the requested policy revision without changing the development platform intent. Production passed server dry-run only.

**API-server tests:** Five independent platforms with the restricted policy refused the domain, storage class, `DeleteAll`, external telemetry and adoption requests. Each reported the expected current-generation blocker. The existing test resources did not change. These tests used a separate Kubernetes 1.37 API server, not the running installation.

**Still requires:** Production in three real zones and full installation and recovery checks for the five refusals.

### [Metadata Catalog](catalog/metadata-catalog/)

**Offline:** Controller convergence and withdrawal tests.

**Runtime (Kind):** All eight catalog image pins were available. With `PlatformTLS` as the default, enabling the catalog reported `HopUnprotected` before ingestion. Identity, API and web reported `DependencyBlocked`. Withdrawal restored Ready with all nine claim and 17 Secret identities unchanged.

A second run used the reviewed policy: `CoreToCatalog` as `ProxyTerminated` with platform-issued workload identity, and the approved `CatalogInternal` plaintext exemption. The platform reached Ready with the catalog enabled. An authorized ingest created a container and a dataset and verified their relationship. Disabling the catalog reached Ready with no catalog Pods. Re-enabling reached Ready again. All three catalog claims and seven catalog Secrets kept the same UIDs through both changes. A query without another ingest then returned the same relationship. The metadata API accepted the application API's workload identity and refused a client without one at the TLS handshake. The run also found that the application API dropped the dataset's container link and that the retrieval streamer had no client identity; both are fixed in the application images it used.

**Still requires:** Restoring a retrieval stream from a data-backed dataset was not exercised.

### [Retention and recovery](lifecycle/retention-recovery/)

**Offline:** Orphaning, deletion UID gate and revoked authority tests.

**Runtime (Kind):** `RetainAll` added the `orphan` finalizer. A member signed out, signed back in and opened the same workroom by name and ID. A separately targeted standby process restored `RetainData`. All 57 recorded object identities matched, including nine claims and 17 Secrets.

**Runtime (Kind, `RetainAll` uninstall):** After uninstall the orphaned workloads kept running. Following the README, the administrator discarded 121 orphaned objects, including the StatefulSets with background propagation. Two objects first refused discard and both are now fixed in the operator: the `core-etcd-client-check` Job carried no platform UID label, and the route store admission policy refused deletion by anyone but the garbage collector. The reinstalled platform got a new UID, reached Ready and passed `helm test`. All 38 retained claims and Secrets kept their UIDs, and 37 moved to the new owner label. The retired `core-api-edge-serving-tls` Secret kept the old label. Core republished both model routes and an existing workroom returned 200 with its name.

**Runtime (Kind, `DeleteAll`):** Without the destructive grant the platform reported `OperationNotAllowed`. With the retention overlay and the confirmation token, uninstall removed all 37 owned claims and Secrets. The protected pull and license Secrets and the ModelDeployment roots were unchanged. Removing the overlay withdrew the grant again.

**Findings:** `DeleteAll` leaves 11 TLS Secrets issued by cert-manager, because cert-manager keeps a Secret after its Certificate is deleted. It also leaves `core-api-edge-serving-tls` with its private key, and the claims of a previously enabled metadata catalog, which carry no platform UID label. Delete these by UID after uninstall.

**Still requires:** Orphan recovery on a production storage class.

### [Adoption rehearsal](lifecycle/adoption-rehearsal/)

**Runtime (lab):** The fixture demonstrated preview rejection and a PVC transfer.

**Runtime (native):** The original curl image failed to pull. With the corrected digest, the published Job verified the source marker in 11 seconds. The source claim was Bound. This run stopped before preview or transfer.

**Still requires:** Real service handoff. A synthetic source cannot prove a version upgrade.

### [Failure diagnosis](troubleshooting/failure-diagnosis/)

- **Dry run (native):** The API rejected `Running` and accepted `running`. Neither request changed a resource.
- **Runtime (native):** A missing digest produced `ImagePullBackOff` and a 99-GPU request produced `NoFit`. Both reached Ready after targeted repairs without forced ownership. Neither fixture serves a model.
- **Runtime (Kind):** The [missing-Secret check](troubleshooting/failure-diagnosis/#missing-secret) changed from `ProviderCredentialPending` to `HostedByProvider` when the test Secret appeared. The missing image produced `ImagePullBackOff`; the reviewed development image restored Ready.
- **Runtime (Kind):** Before the scheduler fix, a 99-GPU request stayed `Pending` despite a pure capacity shortage. With the local fix, the same object reported `NoFit`, reason `insufficient_capacity`, and `requestedGPUCount: 99`. Removing only the two GPU fields restored Ready. No GPU or inference was used.

- **Runtime (native):** A class outside policy produced `StorageClassNotAllowed`, `statefulStorage` was `Blocked` and `Ready=False`. All ten claims retained their UIDs. Helm rollback restored readiness.

- **Runtime (Kind):** The [identity outage case](troubleshooting/failure-diagnosis/#identity-dependency-outage) ran with a dedicated manager built from unpublished operator commit `e70c28214d` on a disposable platform, platform-issued transport, and an in-cluster test issuer approved by a private-range exception. Earlier builds blocked platform-issued transport on the idle compute worker. Without the Secret, the provider reported `EgressTrustPending`. With it, `IdentityProviderConverged` and `Ready=True`. With the issuer scaled to zero, the next periodic reconcile (about 4.5 minutes later) reported `DependencyUnavailable` and `identityAndAccess` `Progressing`, not `Blocked`. With the issuer back, the provider converged and `Ready=True` returned within 25 seconds. The generation stayed 10 throughout. Both releases were rolled back and only the recorded Secret was deleted.

- **Runtime (Kind):** The shipped [identity outage overlays](troubleshooting/failure-diagnosis/cases/identity-dependency-outage/) ran unchanged on the same disposable platform and manager, with the issuer name `idp-failure.example.invalid`. Without the Secret, the provider reported `EgressTrustPending`. After the Secret appeared, the next periodic reconcile (about 4.5 minutes later) reported `DependencyUnavailable` with "the approved name does not exist". `identityAndAccess` stayed `Progressing`, not `Blocked`, and the generation did not change. The operator does not watch the referenced Secret, so a new Secret waits for that reconcile. Both releases were rolled back and the Secret was deleted by UID.

**Still requires:** End-user sign-in through the brokered provider is not tested.

## Models, extensions, scheduling and networking

### [Local serving](models/local-serving/)

**Runtime (native):** NVIDIA and AMD requests reported insufficient capacity. AMD pause scaled to zero, resume returned to `NoFit`, and stop reported `Stopped`. **Dry run (native):** CPU and GPU manifests.

**Runtime (Kind):** The pinned CPU engine served the verified artifact staged offline. The original 32-token stream ended with `length` instead of `stop`. With a one-word request, greedy decoding and a 128-token limit, the stream returned content, `stop` and `[DONE]` before pause and after resume. Pause and stop scaled the Deployment to zero. The stopped model retained its Service. Deleting the model removed both children.

**Follow-up (native):** The CPU stream returned content for the expected model, `stop` and `[DONE]`. The lab reduced CPU requests to fit the nodes. It kept the original limits and used verified offline weights. Separate NVIDIA and AMD deployments reported `NoFit` for their requested devices. The lab checked that the Deployment, Service, Pods and EndpointSlices disappeared between runs.

**Still requires:** The proxy-backed artifact download and inference on real NVIDIA and AMD devices.

### [Hosted providers](models/hosted-provider/)

**Runtime (Kind):** Azure AI, Bedrock, Google Vertex, OpenAI-compatible and OpenRouter each changed from `ProviderCredentialPending` to `HostedByProvider` after a synthetic Secret was created. None published an in-cluster endpoint or created a serving workload.

**Scope:** The reviewed Core projector excludes `spec.external`. A separate hosted fixture remained absent from authenticated inventory for 61 seconds after becoming Ready. The credential checks do not establish provider authentication, inference or route withdrawal.

### [Offline model import](models/offline-model-import/)

This scenario applies to a Helm-installed Kamiwaza 1.4.1 or later, not to an operator-managed platform. The checks used the field kit from kajiya `release/1.4` (`f40aa50b`) and the Core chart from deploy `release/1.4` (`c71e2931`).

**Runtime (connected host):** `kz-model-pack.sh pack` packed `Qwen/Qwen3-0.6B-GGUF` at commit `23749fef` (the Q8_0 GGUF and `LICENSE`) on the release `model-fetch` image for `linux/amd64` and `linux/arm64`, without pushing. It printed the manifest sha256 and a values entry. `verify` accepted the OCI layout on both platforms, and refused a wrong manifest sha256. The image was copied to a loopback registry, then copied again as Docker schema 2, which gave it a new digest. `verify` accepted both copies with the original manifest sha256. It refused a copy with one changed byte in `LICENSE` and named that file.

**Offline:** The printed entry rendered through the Core chart. It produced one Job, `core-model-import-qwen3-0-6b-gguf-<hash>`, labelled `kamiwaza.ai/offline-model-import=qwen3-0-6b-gguf`, with a 3600-second deadline, a `stage-weights` init container and an `import` container. It also produced the import ServiceAccount, Role and RoleBinding. With `global.imageRegistryPrefix` set, the rendered `stage-weights` image was `<prefix>/images/model-qwen3-0.6b-gguf:2026-12-23`. Core `release/1.4` writes the receipt fields `model_id` and `changed` that the guide reads.

**Still requires:** An import Job on a live Helm install: the pull, copy, file check, registry push, receipt, and a model deployment from the **Models** page.

### [Webhook connector](extensions/http-webhook-connector/)

**Runtime (native):** Missing platform authorization and invalid signature each returned 401. Two valid requests returned 202 and left one record. A second key survived receiver downtime and connector replacement, then drained once. **Offline:** After the staging fix, a local process replacement test recovered both keys, stored no extra key and drained the queue.
**Dry run (native):** The API accepted the revised bundle reference, the earlier text-log receiver Deployment (before the SQLite change) and the four phases of the earlier `urlopen` Job in `receipt-inputs-4b3fa98.tar`. **Offline:** Concurrent submissions to the SQLite receiver stored one record.

**Follow-up (native):** The revised connector reached Ready. All four direct Job phases passed admission. Direct requests to the SQLite receiver returned 201 then 200. One record survived Pod replacement.

**Runtime (Kind):** The internal Envoy Service name verified with its cert-manager CA, not the transport Server CA. A short-lived member credential passed the identity check. The nested runtime refused the connector Pod's `sysfs` mount with `operation not permitted`.

**Runtime (native, current Job):** The edge refused anonymous requests. An invalid signature with a member credential returned 401. Two valid submissions returned 202 and produced one SQLite record.

With the receiver offline, the connector held one queued entry before and after Pod replacement. Both PVC identities stayed unchanged. After recovery, the queue drained. Both `after` Jobs counted two records in total, one more than `before`. The new key accounted for that record.

**Repeat (native):** The platform reported Ready at the same generation before and after a second cycle. The record count increased from three to four. Both final checks agreed and the queue was empty.

**Scope:** This check counts stored records, not network attempts. It tests Pod replacement on retained storage, not loss of that storage.

### [Tool sandbox](extensions/isolated-tool-sandbox/)

**Offline:** Extension, pool and delegation contract reviewed.

**Runtime (Kind):** The dedicated manager selected `ExtensionManaged`. The pool reported `CapacityDelegated`, but the nested runtime refused the controller Pod's `sysfs` mount with `hostUsers: false`. The worker ServiceAccount disabled token mounting. The lab removed the pool, extension and fixture namespace.

**Runtime (native):** The controller reached Ready, but its first API request failed. The API server ran outside a Pod. An administrator allowed only the controller to reach the approved API backend on TCP 6443. The Job verified the echo, worker restrictions and automatic deletion. Removing that rule stopped execution before worker creation. Restoring it let a second worker run and disappear. Both workers used `hostUsers: false` without a ServiceAccount token.

**Restart (native):** The lab interrupted the controller before its 15-second cleanup. The original worker reached its deadline. An administrator-created copy with an unmatched node selector remained Pending. The replacement controller removed both within five minutes.

**Runtime (Kind, worker isolation):** Calico enforced the policies. An administrator allowed only the controller to reach the API server backend. From two live workers created by the controller, connections to the API server backend, the API Service, a Service and a Pod in another namespace and the metadata address all timed out. A lab Log-then-Deny policy recorded each attempt, matched by worker address, bound source port and destination. Without that policy a third worker still timed out on all five, so the shipped default-deny and DNS-only policies isolate the worker by themselves. Both tool invocations still returned their marker. The nested runtime needed the Kind node's two `/sys` file overmounts removed before `hostUsers: false` Pods could start.

**Finding:** The operator policy change that added the sandbox namespace changed Core's configuration checksum and rolled Core. Ready was false for about three minutes after the rollback.

**Still requires:** Nothing in the lab.

### [Persistent extension](extensions/persistent-multiservice/)

**Runtime (native):** Worker preceded API. Repeat submissions returned 201 then 200. A replacement worker read the original result. The workflow and webhook state claims kept their UIDs after root deletion.

**Follow-up (native):** The current Job verified both controller chains, creation, replay and the same result after eviction. Removing the test binding produced `VerificationRejected`. Restoring it recovered the same Extension and claim.

**Scope:** This run used `local-path`. Test other storage classes separately.

### [API autoscaling](scheduling/api-autoscaling/)

**Runtime (native):** The earlier client completed 31,613 requests. The current Job completed 25,554. Ready replicas tracked 2, 4, 3, 2, 1. The platform stayed Ready. Stopping Metrics Server produced `FailedGetResourceMetric`. Fresh samples restored `ScalingActive` on the same HPA. Fixed scale returned to two.

**Scope:** Allow time for downscale stabilization. The current run took more than ten minutes to return to one replica.

### [Multi-zone](scheduling/multi-zone/)

**Dry run (native):** The API accepted the placement inputs. **Runtime (native):** The current continuity Job recorded 300 successful samples in 303.79 seconds without disruption. **Offline:** The Job failed on interruption.

**Placement:** Both storage classes used `WaitForFirstConsumer`. The selectors found two Ready API Pods, three etcd members and one relationship-store Pod. No schedulable node had a zone label.

**Still requires:** Three real zones, volume placement, disruption and recovery. Three unlabelled nodes are not three zones.

### [Controlled egress](networking/outbound-access/)

**Offline:** Policy loaded. **Dry run (lab):** API admission.

**Runtime (Kind):** A lab Envoy CONNECT proxy with an allowlist served as the enforcing proxy, with a fresh conformance record. Evidence for an older policy revision correctly produced `EgressEnforcementUnavailable`. The check Job returned its marker through the proxy (CONNECT 200). Direct connections to a public address, the metadata address and a private address were dropped by Calico and counted by a lab deny policy. Through the proxy, the same destinations received CONNECT 403. Deleting the evidence set `TransportReady=False` with `EgressEnforcementUnavailable` within 45 seconds. The Deployment kept its proxy settings and restoring the evidence restored Ready. An undeclared class produced `DestinationUndeclared` without rewriting the workload.

**Corrections:** The bundle used Python `urllib`, which sends a plaintext CONNECT to an `https://` proxy. It now opens TLS to the proxy first. The README selected the container `client`; the operator names it `component`. The README no longer claims that expired evidence removes the proxy settings.

**Still requires:** A production enforcing proxy at the site.

### [Service access](networking/external-access/)

**Runtime (native):** Loopback HTTPS verified the certificate, frontend, issuer and signing keys. Protected inventory returned 200 with valid authorization and 401 for absent or malformed authorization.

**Browser (native):** Chromium trusted the listener CA in a temporary profile. The browser kept the platform hostname through a loopback forward. Sign-in and the protected inventory request both returned 200.

**Still requires:** External traffic and public DNS.

## Security

### [Authentication](security/authentication/)

**Runtime (native):** Built-in API and browser sign-in passed after the upgrade. The browser read the protected deployment inventory. Anonymous access and a malformed bearer token each returned 401.

**Runtime (Kind):** A custom `defaultPlatformAdmin` name left a second `kamiwaza-user-admin` Secret and the supplied password returned 401. Using `kamiwaza-user-admin` for the durable credential restored sign-in and protected reads (200). Keep the bootstrap password separate.

**Runtime (Kind):** A local member signed in through Chromium over verified HTTPS, created a workroom, signed out and reopened it after signing back in.

**Runtime (Kind, brokered OIDC):** A test Keycloak 26.4.7 issuer with a private CA acted as the enterprise provider, reached only through an approved destination class. The first run failed: platform Keycloak did not trust the platform distribution, so discovery passed in the operator while the token call failed. The operator fix projects the distribution into Keycloak. Afterwards, a user in the mapped group signed in and received the `user` role, and a user without the group was refused with no session. A changed issuer was refused at admission. A second provider whose discovery named another issuer was refused, and the first kept working. With the issuer down, the provider reported `DependencyUnavailable`, `Blocked=False`, and local administrator sign-in kept working. Recovery converged within a minute of the issuer returning.

**Findings:** Provider status is checked on reconcile, so it stayed converged during the outage until a reconcile ran. One unreachable provider sets platform `Ready=False`. An issuer rebuild that changes subjects locks brokered users out until an administrator removes the federated link. A retired provider stays in Keycloak with `enabled: false`.

**Still requires:** SAML and LDAP profiles at a site, and an ID token signed with a key outside the issuer's JWKS.

### [Certificate lifecycle](security/certificate-lifecycle/)

**Runtime (lab):** Eight cert-manager Certificates reached Ready.

**Follow-up (native and Kind):** TLS 1.3 verified against the published trust bundle on both installations. In Kind, cert-manager reported 11 certificate expiry series. The platform deferred a Server `RenewCertificate` request to the next maintenance window. Reapplying the request left the ledger and bundle unchanged. Clearing it restored `TransportReady`. This did not rotate the independent edge certificate.

**Runtime (Kind):** Inside the maintenance window, the Server CA certificate changed but its public key did not. The Client CA stayed unchanged. The existing Core API leaf verified under the renewed CA. Replay did not advance the ledger. Clearing the request restored Ready. See [rotation and drain](#rotation-and-drain) for key replacement.

**Runtime (Kind, component certificates):** This run covered the cert-manager component certificates that `adminPolicy.trust` requests, not a `ControllerIssued` transport authority. A renewal was requested for the Envoy listener, Keycloak and session store certificates. cert-manager reissued all three. Envoy served the new certificate within three minutes without a restart. The session store rolled once and served its new certificate, and Core stayed `Ready`. Keycloak served the old certificate, still valid, until its hourly certificate reload. It served the new one 48 minutes after renewal, without a restart. Before, during and after, discovery through Envoy returned 200 and protected routes returned 401, each over TLS verified against the lab CA.

**Runtime (Kind, `AdministratorSupplied`):** See [transport failure modes](#transport-failure-modes). The authority validation and expiry warning work, but the variant issues no workload identity.

**Still requires:** The `ControllerIssued` transport variant on a dedicated installation.

### [Consent banner](security/consent-banner/)

**Runtime (native):** Public flags matched the administrator document, `embed.js` returned 200 and anonymous admin access returned 401. **Runtime (lab):** Settings changed and were restored.

**Runtime (Kind):** After reinstall, the administrator wrote the complete example document with its HTML. Readback matched, both public flags were true, `embed.js` returned 200 and anonymous administrator access returned 401. Restoring the previous document produced an exact match.

**Scope:** In a fresh Chromium session, the agreement appeared before login. After acceptance, both `DEMO` banners appeared on the login page and on Home. Logout showed the agreement again. A second acceptance returned to Login.

The complete settings document matched the original after restoration. The shared login settings did not change.

### [Custom TLS trust](security/tls-trust/)

**Offline:** Trust projection contract.

**Runtime (native):** A client that trusted the listener CA received 200. An isolated client without the issuer rejected the certificate. The trusted client received 200 again. This did not change the site's trust distribution.

**Runtime (Kind):** The consumer was the operator's OIDC discovery client on a policy-aware destination class, built from unpublished operator commit `e70c28214d`. The issuer presented a certificate from an administrator-owned CA that was not in the bundle, and the provider reported `IdentityProviderRejected` (`server certificate is not trusted by the platform trust distribution`). A new policy revision added the CA as `organization-server-ca` and named it in the destination's `requiredAuthorities`. The provider converged within a minute and `Ready=True` followed. The site CA then changed: the issuer was reissued from a second CA with no policy or spec change. The next periodic reconcile rejected it. After the ConfigMap was replaced with the second CA, the next periodic reconcile (about five minutes) removed the first CA from the bundle, added the second, and the provider converged. The generation stayed 13 throughout.

**Runtime (Kind, planned overlap):** With the same consumer and manager, the ConfigMap first held only CA v1 and the provider converged. Both CAs were then placed in the ConfigMap, and the bundle held both within a minute. The issuer was reissued from CA v2. A direct check verified its certificate with v2 and rejected it with v1. Ten minutes later, v1 was removed from the ConfigMap and left the bundle. From the first convergence until rollback 20 minutes later, every status read showed `IdentityProviderConverged`, except one read that timed out. The generation did not change. Each bundle change restarted the Core workloads that mount the bundle, and `Ready=False` lasted about three minutes for each change. Both releases were rolled back. The Secret, ConfigMap and issuer namespace were deleted by UID.

**Still requires:** An extension or model consumer behind an enforcing proxy.

### [ReBAC](security/rebac/)

**Runtime (native):** Five workroom cycles returned 404 before grant, 200 after grant and 404 after revoke. The control stayed denied and the owner retained access.

**Runtime (Kind):** Three newly created users signed in. A persistent workroom returned 404, 200 and 404 to the viewer before grant, after grant and after revocation. The owner received 200 and the ungranted control received 404 throughout.

**Runtime (native):** The authenticated Core OpenAPI document listed individual grants but none of the three producer operations under `/v1/grants/changes/`.

**Runtime (Kind, cross-tenant):** The lab replaced the realm's two fixed `tenant` and `tenant_id` claims with a mapping from a user attribute for the duration of the check. One owner and one peer signed in to the default tenant and one user signed in to `tenant-b`. Each owner created a persistent workroom. Before any grant, each workroom returned 200 to its owner and 404 to the other three callers, and each listing showed only the caller's own workroom. A same-tenant grant made the peer's request return 200. Cross-tenant grants in both directions did not give access: both requests still returned 404. The default-tenant administrator also received 404 for both workrooms. A user with no tenant claim signed in but received 401 `Unable to resolve tenant` from the workroom API. The realm mappings were then restored.

**Finding:** Core accepted both cross-tenant invitations with 201 and stored an active member row in the inviting tenant. The invitation does not give access, but the inviter's member list then shows the other tenant's user ID and username. Core contains a guard that would reject the invitation into the `tenant-b` workroom, but no code calls it. Core stores no tenant for a local user, so that guard cannot reject the invitation into the default tenant. A deleted user's workroom in a non-default tenant cannot be deleted by the default-tenant administrator.

**Still requires:** Producer-owned plan, apply and removal.

### [LDAP](security/ldap/)

**Runtime (native):** Reader saw three fixture users, no password attributes and LDAP write refusal 50. Checks passed after Pod replacement and repeat bootstrap. Two immediate checks could not connect; a later bind passed before reimport.

**Runtime (isolated realm):** The [LDAP operator runbook](security/ldap/docs/OPERATOR_GUIDE.md) passed with a fresh directory and Keycloak 26.4.7. All three users signed in. Alice received both mapped roles. Bob and Carol received `user` but not `admin`. Alice opened the account page in a browser over verified HTTPS.

**Scope:** The realm was separate from the shared platform. This checks directory federation, not application authorization or a production directory.

### [External edge mTLS](security/external-edge/)

**Offline:** Policy and CA collision checks.

**Runtime (Kind):** The Envoy ingress listener on port 9443 returned HTTP 200 with a valid client certificate, rejected the missing certificate with `certificate_required` and rejected the untrusted issuer with `unknown_ca`. A second valid connection returned 200. After restoration the listener returned 200 without a client certificate.

**Scope:** The test forwarded raw TLS to one recorded Envoy Pod with the platform hostname and independent client and server authorities. It did not test an external load balancer.

### [Egress classes](security/transport-egress/)

**Offline:** Policy loader accepted valid inputs and rejected wrong class and shared client identity.

**Runtime (Kind):** See [controlled egress](#controlled-egress) for CNI enforcement, a protected proxy and evidence removal and recovery.

**Still requires:** Provider access through a production proxy.

### [Transport failure modes](security/transport-failure-modes/)

**Offline:** Plaintext and authority refusals.

**Runtime (Kind):** After premature anchor retirement, new identity enrollment failed and the relationship store stalled. The corrected manager rolled the signer and recovered the same platform without replacing retained data.

**Runtime (Kind, `AdministratorSupplied`):** A fresh platform used the fragment with the lab trust domain and lab-only authorities. The trust component reported each defect with `SuppliedMaterialInvalid` and the exact cause: a missing Secret, a missing key, a certificate that is not a CA, a root placed before its intermediate and a private key in place of a certificate. The key bytes did not appear. An intermediate expiring in 10 days, inside the 720-hour window, produced `SuppliedMaterialExpiring` while the trust component stayed Ready. Valid material produced `TransportReady` and the trust bundle published both chains. Deleting the Secret blocked the trust component and its dependants again without changing running Pods, and restoring it recovered.

**Findings:** The operator does not watch the authority Secret. A change is noticed at the next platform update, or by the 10-minute blocked-platform backstop (about six minutes here). The platform never reached Ready: no workload identity exists under this issuance mode, so the protected relationship store reported `HopUnprotected` and model serving `WorkloadIdentityRejected`. `identitySecretPrefix` is published but no workload reads those Secrets. The relationship store message also asked for a field this mode refuses; the operator now names the mode instead.

**Still requires:** A workload identity source for this issuance mode.

### [Transport migration](security/transport-adoption/)

**Offline:** The Full profile accepted all three stages. With the Ray internal hop removed, the Regulated rules accepted stages 1 and 3 and rejected stage 2 with `PlaintextDenied` on `CoreToObjectStorage`.

**Runtime (Kind):** One running platform moved through stages 1, 2 and 3 in order, each as a new policy revision over the complete operator values, with authenticated requests through the Envoy edge throughout. Each stage reached Ready. The stage 1 to 2 transition passed 7,455 of 7,455 probes and stage 3 passed 792 of 792. `helm test` passed at stage 3, `core-api` reported `Rollout`, and the trust bundle named the stage 3 revision. Stage 2 first failed: the Core task worker dialed the Ray head by a name its certificate does not carry. The corrected manager fixed it. A lab script error then reapplied pre-migration values for about 1.5 minutes, and the Keycloak restart it caused failed 171 of 1,322 probes outside any stage transition.

**Findings:** Every stage needs `platformIssued.workloadIdentity`, or the relationship store is refused. An enabled metadata catalog is refused under `PlatformTLS`, so the run disabled it; the [Metadata Catalog](#metadata-catalog) run later passed with `CoreToCatalog` as `ProxyTerminated`. `CoreToObjectStorage` declared `PlatformTLS` in stage 3 still reports `HopUnprotected`, because the operator does not terminate TLS for the pinned object store. `clientIdentityRef` on `CoreToKeyValueStore` has no runtime effect.

**Still requires:** An object store that terminates TLS, so that stage 3 removes the last unprotected Core hop.

### [Rotation and drain](security/transport-rotation/)

**Offline:** Overlap and blocked-consumer tests.

**Runtime (Kind):** Before correction, trust reported `TransportReady` after key replacement, but the API and compute listeners verified only with the retired CA. The replacement CA alone failed verification on both.

**Patched manager (Kind):** A second Server key replacement kept both anchors across a manager restart. Four Deployments converged. The API and compute listeners verified with TLS 1.3 during overlap, after issuer promotion, after retirement and at Ready. Both rejected the old CA alone at Ready.

**Phase 1 (Kind):** The API, compute head, scheduler and authorization service reported `Rollout`. No deployed workload reported `ConnectionScoped`. The host memory guard interrupted monitoring and platform workloads. The run stopped before another CA change.

**Runtime (Kind, continuous traffic):** The first Server key replacement wedged: the signer kept a listener certificate from the retired key, every new enrollment failed with `bad certificate` and 5,879 of 6,760 edge requests returned 503 over 19 minutes. The operator fix makes the signer follow the current authority, and the wedged platform recovered without other intervention. A Client key replacement then passed 756 of 757 requests and a second Server key replacement passed 626 of 627, both without a signer restart. Each single 503 coincided with the replacement of the last API replica. After each Server replacement, the API, edge authorization and compute listeners verified with the new CA alone and rejected the previous one. A chat through the edge succeeded afterwards.

**Still requires:** A drain measurement with a real `ConnectionScoped` consumer.

## Operations, observability, tenancy and troubleshooting

### [Configuration and reinstall](lifecycle/configuration-changes/)

**Runtime (native):** Changed and restored operator and tenant settings. Original Helm values and existing PVC identities matched afterward.

**Runtime (Kind):** The [reinstall](#deletion) used the recorded development pins and complete values. The new platform reached current-generation Ready, retained the original cluster identity and accepted the original administrator credential.

**Scope:** The reinstall reused the same chart and retained storage. It did not change application versions or restore from archives.

### [Backup and restore](lifecycle/backup-restore/)

**Runtime (native):** Both logical archives passed a read-through. **Runtime (lab):** Separate restores matched 323 Core and 100 Keycloak public tables, sampled row counts and extension versions.

**Runtime (Kind):** A separate, socket-only PostgreSQL instance restored both archives with matching table counts, representative rows and extension versions. A second pair restored the named synthetic workroom and three enabled users into two new databases. This was not an application cutover or a coordinated storage snapshot.

**Runtime (Kind, recovery point):** The lab gate stopped the operator and every database writer. Both PostgreSQL servers then showed no other sessions and the edge returned 503. Volumes archived during the gate started in a separate namespace with the same system identifiers, the marker workroom with its two members, four ReBAC relations and both Keycloak users. After changes past the recovery point, both databases were restored in place from the logical archives. A user created later could not sign in, a workroom deleted later returned for its owner and its viewer, and a later workroom returned 404. The platform reached Ready about 60 seconds after the gate opened.

**Caveats:** A Deployment reports zero replicas while its Pods still terminate and hold sessions, so the gate must wait for the Pods and then check `pg_stat_activity`. With the operator stopped, platform status stays `Ready=True` and does not prove readiness. ReBAC relations live in the Core database, so its archive covers them. A logical restore into a new server was not tested and may need the ReBAC datastore repair procedure. Object storage, model artifacts, etcd and the session store are outside these archives.

**Still requires:** Nothing in the lab.

### [Platform observability](monitoring/platform-observability/)

**Runtime (native):** Restricted collector accepted 126 log records. With zero endpoints, platform stayed Ready and inventory returned 200. A replacement collector received 2 spans, 86 metric points and 7 log records. Export returned to disabled.

**Follow-up (native):** The current counter Job measured increases before the outage and after collector replacement. With no collector endpoints, HTTPS worked and the platform stayed Ready. Export returned to disabled.

**Runtime (Kind):** With zero collector endpoints, the platform stayed Ready at the same generation and the signed-in deployment API returned 200. Separate counter Jobs measured new signals before the outage and on the replacement Pod. Restoring the original platform values disabled export in status and Core.

**Scope:** The test measured resumption, not lossless delivery, browser rendering or a remote backend.

### [Grafana and Prometheus](monitoring/grafana-prometheus/)

**Runtime (native):** Standalone Grafana accepted all ten current [dashboards](#grafana-dashboards). The cluster lacked the APIs for five monitor resources, one Issuer and one Certificate. **Offline:** Monitoring manifests and chart values.

**Runtime (Kind):** The stack provisioned all ten dashboards. The cert-manager v1.21.3 controller Service named its metrics port `http-metrics`; the old selection silently missed it. After correction, all eight independently inventoried targets had fresh healthy samples: three etcd members, two managers, authorization, compute and cert-manager. The Ready query returned 1. Metadata Catalog was disabled.

**Phase 1 (Kind):** Grafana 13.2.2 returned ten matching dashboard specifications with 191 elements. Chromium rendered Ready, Blocked `0` and Progressing `0` on the overview. All eight dashboard query requests returned `200`.

All ten monitoring containers stayed Ready without restarts across 21 samples over 8 minutes 15 seconds. A later recovery interval produced three fresh eight-target checks over 80 seconds. Each returned Ready `1` and 12 certificate series.

The Docker host's `earlyoom` journal recorded `SIGTERM` for Grafana and Prometheus during the interruptions. Both restarted again after recovery. The host memory guard stayed enabled.

**Stability (Kind):** Over 88 minutes covering a model chat, egress changes, a manager rollout and three authority rotations, the eight monitoring Pods recorded no restarts. Every scrape target stayed up except replaced Pods during rollouts. Rule evaluation failures and sample-limit rejections were 0. The Ready query returned 1 except during the recorded rotation and egress changes.

**Still requires:** The optional database exporter, logs and Tomo reporting. The kube-state-metrics values no longer list `KamiwazaExtension` resources, which hold the inline extension credentials described under [Tomo workrooms](#tomo-workrooms). A recording rule derives `kamiwaza_extension_info` for catalog installs from pod labels; their conditions are not exported.

### [Tomo workrooms](multi-tenancy/shared-workrooms/)

**Runtime (native):** Core workroom grants and revocation only.

**Runtime (Kind):** Three authenticated members saw the same CPU deployment. All belonged to one tenant.

**Phase 2 (Kind):** The catalog Tomo 0.10.2 ran against a 32k-context model with two tenants from identity-provider claims. Tenant B's lists omitted every Tenant A agent, conversation and file, and each direct request returned 404; the reverse direction also held. In a Tenant A workroom, a Tomo launched there by a Tenant A administrator served the owner and the collaborator. The collaborator accepted the invitation, read the shared agent, the conversation and the owner's linked file, and completed a turn on the expected model. The owner read the collaborator's linked revision. Tenant B received 404 for the workroom, its Tomo and every resource in it. No Tomo Secret value appeared in Events or logs.

**Findings:** A Global Tomo refuses model turns for a session bound to another workroom, so collaboration needs a deployment in that workroom. Tomo's deployment-wide `shared` file visibility crosses tenants. A `KamiwazaExtension` holds generated credentials in its spec, so the operator no longer aggregates that kind into `view`. Kamiwaza deleted a first workroom launch after two polls of a transient `Degraded` phase; the retry succeeded.

**Still requires:** Browser checks of the same flow and the bundled-monitoring reader.

### [Health probes](troubleshooting/healthcheck-probe/)

**Runtime (native):** Wrong path returned 404, kubelet restarted the container with exit 0, and the corrected probe returned 200 with no replacement restart.

**Scope:** The restart and recovery check is complete for this fixture only.

### [Diagnostics](troubleshooting/diagnostic-commands/)

**Runtime (native, earlier diagnostics before `a126538`):** No errors. One warning for existing sandbox controller restarts. **Offline:** The single-snapshot verifier rejected stale Ready and missing component data. **Runtime (lab):** Earlier diagnostics detected missing etcd and edge endpoints.

**Follow-up (native):** The revised script exited 1. It found an existing workload readiness failure and one restart warning. Eight checks passed, including etcd, both PostgreSQL probes and the edge endpoints.

**Scope:** This verifies detection, not a healthy namespace. Investigate restart history separately from current readiness.

## Supporting guides

### [Grafana dashboards](monitoring/grafana-prometheus/dashboards/)

**Runtime (native):** The earlier `647ddb7` receipt checked titles and element identifiers only. A new comparison found that Grafana dropped 52 transformation IDs across seven dashboards. With the corrected v2 fields, Grafana 13.2.2 created all ten dashboards (201) and returned matching specs (200), including all 191 elements. The guide accepted all ten on replay and refused a changed title without overwriting it.

**Runtime (Kind):** The chart sidecar delivered all ten exact v2 specs (191 elements) over verified HTTPS. The dashboard Ready expression returned 1 through the Prometheus datasource.

**Still requires:** Visual checks, disabled-panel behavior, logs and Tomo reporting.

### [Tomo monitoring](monitoring/grafana-prometheus/tomo/)

Neither installation had a selected Tomo deployment. No reporting database or approved reader was available. Verify that a dashboard query returns the expected series through the intended reader role on an installation with the application schema and telemetry.

### [Keycloak LDAP federation](security/ldap/keycloak-federation/)

**Runtime (isolated realm):** Apply and validation passed over verified HTTPS. The scripts created the read-only provider, configured four mappers, mapped two groups and synchronized three users. The application client returned the expected realm roles. Receipt-based removal left no imported users, provider or group role grants. Both original empty groups remained.

**Scope:** Tested with a dedicated Keycloak 26.4.7 instance and generated credentials. The shared realm was not changed.

### [LDAP samples](security/ldap/ldap-samples/)

Fixture data only. Directory access is not federation proof.
