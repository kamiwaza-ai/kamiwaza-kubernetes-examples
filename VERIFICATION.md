# Scenario verification status

**47 scenarios and 4 supporting guides.** These checks do not qualify a release. The native tests used a three-node development installation reporting platform version `1.3.0`, not a signed `1.5.0` installation. They do not establish FIPS compliance or cold pulls of all images.

**Runtime** means an observed result. **Dry run** means the API evaluated the request without persisting it. **Native** identifies the development installation above. **Lab** identifies an earlier environment. **Offline** means a render, a focused test or a contract review.

All 29 retained Kustomizations rendered with offline LDAP inputs. Server dry-runs accepted 25 resource instances after adapting names and namespaces: 13 model deployments, seven platforms, four extensions and one sandbox pool. These are not runtime results.

**After cleanup:** The platform was Ready at its current generation. Both manager replicas, both API replicas and all 27 running Pods were ready. Both Helm values matched the restored baseline. The 10 original claims and 11 stateful Pods retained their identities.

Jump to [platform](#platform-and-lifecycle), [models, extensions, scheduling and networking](#models-extensions-scheduling-and-networking), [security](#security), [operations, observability, tenancy and troubleshooting](#operations-observability-tenancy-and-troubleshooting) or [supporting guides](#supporting-guides).

See the [native installation results](https://github.com/kamiwaza-ai/kamiwaza-kubernetes-examples/pull/28#issuecomment-7716163801) and [telemetry, extension and dashboard checks](https://github.com/kamiwaza-ai/kamiwaza-kubernetes-examples/pull/28#issuecomment-7717675028). Follow-up tests covered the registry, directory, hosted credentials and model failures.

### What left the inventory

Of 63 previous entries, 12 were retired, not passed:

- The cluster API does not serve the proposed cross-cluster `FederationLink`. This does not affect [directory federation](security/ldap/).
- The regional Bedrock override is obsolete. Use the [hosted provider inputs](models/hosted-provider/#choose-one-variant) for the Region. The native check stopped at the missing credential.
- The historical Helmfile trust guide, demonstration PKI, edge anchor, extensions overview, trust webhook, external model proof of concept, ingress override and two offline Kaizen patches do not apply to the operator. Use [CA trust](security/tls-trust/), [egress](security/egress/) and [external TLS](security/external-edge/).
- The privileged debug Pod required broad access. Use [scoped diagnostics](troubleshooting/diagnostic-commands/) instead.

## Independent review record

On 2026-12-15 the independent reviewer declined `71f5daf`. The following corrections were included in the local `9fa7193` snapshot. A fresh review of `9fa7193` also declined it. The most recent independent decision before these edits was **not ready to ship** on `2bcc16c` (2026-12-16). Later corrections do not inherit approval. No new live qualification occurred.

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

### [Quickstart](operator/quickstart/)

**Runtime (native):** Current-generation `Ready=True`, verifier and Helm test passed after upgrade. **Runtime (lab):** Fresh non-FIPS installation passed.

**Still requires:** A fresh install needs pullable signer, agent and proxy images and nodes that can run the pinned Keycloak FIPS image. Test the signed release separately.

### [First chat](operator/first-chat/)

**Dry run (native):** The CPU model passed server dry-run.

**Still requires:** Approved artifact proxy, CA, current enforcement evidence, model startup and a real completion.

### [Reviewed images](operator/reviewed-image-inventory/)

**Runtime (native):** Reviewed development pins matched both managers and eight running Core and frontend containers. **Offline:** Inventory selection and refusal tests.

**Still requires:** Signed release metadata, provenance and live use of every selected pin.

### [Namespace scopes](operator/namespace-scopes/)

**Runtime (native):** Manager could read in scope. Node reads, namespace creation, Pod exec and out-of-scope Deployment and Secret access were denied.

**Still requires:** A disposable manager for same-namespace placement and watch changes on this build.

### [Chart upgrades](operator/chart-upgrades/)

**Runtime (native):** Manager and application pins upgraded. Stored CRD version stayed `v1alpha1`. Authentication, migrations and scale worked afterward. Temporary Helm changes rolled back to the upgraded values.

**Still requires:** A supported release pair with a schema transition. Policy rollback is not a platform downgrade.

### [Declarative serving](operator/model-serving/)

**Runtime (native):** A deleted child Deployment returned with a new UID under the same model. Pause and stop conditions matched intent.

**Still requires:** Real inference, matching Core inventory, authorized routing, denial and withdrawal.

### [Independent extensions](operator/extensions/)

**Offline:** The public bundle hashes to `a683f8178baf…` and its ConfigMap and Extension pins match. Every mirror substitution changes the bytes and requires repinning. **Runtime (native):** An earlier web extension (bundle `cbdaa2abe6cc…`) reached Ready and served health 200. The protected route returned 401 without credentials and 200 with them. `DigestMismatch` cleared after restoring the package.

**Still requires:** Test the intended application image and policy at the target site.

### [Drift repair](operator/drift-repair/)

**Runtime (lab):** Frontend replacement changed its UID and restored HTTPS 200. Generation, storage, Secrets, Jobs, model roots and legacy extension roots did not change. The baseline did not include native Extension roots.

**Still requires:** Repeat stateless frontend replacement on the native build. See [retention and recovery](#retention-and-recovery) for stateful data.

### [Adoption](operator/adoption/)

**Offline:** Source revision and ownership checks.

**Still requires:** Exact supported source, controller and CRD handoff, preserved service and data.

### [Controlled upgrade](operator/upgrades/)

**Offline:** Source and forward-only confirmation gates reviewed.

**Still requires:** Isolated source installation, tested restore and complete upgrade to the target.

### [Deletion](operator/deletion/)

**Runtime (lab):** `RetainData` preserved PVC, credential and database identities.

**Still requires:** Reinstall with exact images, Ready service and successful sign-in.

### [Registry](operator/registry/)

**Runtime (native):** A restricted 1 GiB fixture refused anonymous access (401). Authenticated push and pull succeeded. Manifest and blob bytes matched by digest after Pod replacement.

**Still requires:** Documented 100 GiB capacity, trusted node pull and platform model-registry integration.

### [Transport scopes](operator/transport-scopes/)

**Offline:** Conflicting scope rejected. **Runtime (lab):** Both approved namespaces had matching bundle digests and revisions, no authority Secret and no default account access to manager Secrets.

**Still requires:** Repeat distribution on the native build and test cross-scope traffic enforcement.

### [Production secure](operator/production-secure/)

**Dry run (native):** Secure profile inputs passed dry-run. **Offline:** The revised policy Job refuses a replacement platform UID. The updated installation and pull Secret wiring have not been tested live.

**Still requires:** Isolated strict installation, protected traffic and fail-closed identity.

### [Deployment profiles](operator/deployment-profiles/)

**Dry run (native):** Development, production and restricted inputs passed dry-run.

**Still requires:** Real failure domains, strict denials and runtime behavior for each profile.

### [Metadata Catalog](operator/metadata-catalog/)

**Offline:** Controller convergence and withdrawal tests.

**Still requires:** Isolated storage, authorized catalog client, Core ingest, disable and re-enable, then query without another ingest.

### [Retention and recovery](operator/retention-recovery/)

**Offline:** Orphaning, deletion UID gate and revoked authority tests.

**Still requires:** Guarded platform deletion in isolation, preserved independent roots and usable recovered data.

### [Adoption rehearsal](operator/lifecycle-journeys/)

**Runtime (lab):** The fixture demonstrated preview rejection and a PVC transfer.

**Still requires:** Real service handoff. A synthetic source cannot prove a version upgrade.

### [Failure diagnosis](operator/failure-diagnosis/)

- **Dry run (native):** The API rejected `Running` and accepted `running`. Neither request changed a resource.
- **Runtime (native):** A missing digest produced `ImagePullBackOff` and a 99-GPU request produced `NoFit`. Both reached Ready after targeted repairs without forced ownership. Neither fixture serves a model.
- **Runtime (native):** An isolated `TLSRoute` reported `NoMatchingListenerHostname`, then `Accepted=True` and `ResolvedRefs=True` after repair.
- **Runtime (native):** The [missing-Secret check](operator/failure-diagnosis/#missing-secret) reported `ProviderCredentialPending`. Credential repair and inference remain untested.

**Still requires:** A disposable platform for storage policy rejection. The OIDC case requires a dedicated manager, a disposable platform and a runtime configurator. `ProviderIntentUntranslatable` blocks the outage case before issuer contact.

## Models, extensions, scheduling and networking

### [Local serving](models/local-serving/)

**Runtime (native):** NVIDIA and AMD requests reported insufficient capacity. AMD pause scaled to zero, resume returned to `NoFit`, and stop reported `Stopped`. **Dry run (native):** CPU and GPU manifests.

**Still requires:** Approved artifact access, real CPU and GPU completions, and lifecycle checks while serving.

### [Hosted providers](models/hosted-provider/)

**Runtime (native):** All five providers reported `ProviderCredentialPending` without a Secret. None created a serving workload. **Runtime (lab):** OpenRouter reached `HostedByProvider` with a test value.

**Still requires:** Authorized credentials, provider inference, Core projection and withdrawal. Neither status proves provider access.

### [Webhook connector](extensions/http-webhook-connector/)

**Runtime (native):** Missing platform authorization and invalid signature each returned 401. Two valid requests returned 202 and left one record. A second key survived receiver downtime and connector replacement, then drained once. **Offline:** After the staging fix, a local process replacement test recovered both keys, stored no extra key and drained the queue.
**Dry run (native):** The API accepted the revised bundle reference, the earlier text-log receiver Deployment (before the SQLite change) and the four phases of the earlier `urlopen` Job in `receipt-inputs-4b3fa98.tar`. **Offline:** Concurrent submissions to the SQLite receiver stored one record.

**Still requires:** Admit both the SQLite receiver and the current direct, no-redirect Job. Run both with the revised bundle on a cluster. The native result used a separate client before the staging fix.

### [Tool sandbox](extensions/isolated-tool-sandbox/)

**Offline:** Extension, pool and delegation contract reviewed.

**Still requires:** Isolated extension-managed provider, tool execution, containment, denied traffic and teardown.

### [Persistent extension](extensions/persistent-multiservice/)

**Runtime (native):** Worker preceded API. Repeat submissions returned 201 then 200. A replacement worker read the original result. The workflow and webhook state claims kept their UIDs after root deletion.

**Dry run (native):** The API accepted the previous workflow Job. The runtime test used a separate client and UID-guarded eviction. **Offline:** The current Job checks both worker controller chains against the installation UIDs. Its new permissions and behavior still require admission and runtime verification.

**Still requires:** Run the revised Job in a disposable namespace. Test other storage classes separately.

### [API autoscaling](scheduling/application-api-autoscaling/)

**Runtime (native):** 31,613 successful requests with the earlier client. Ready replicas tracked 2, 4, 3, 2, 1 without losing platform readiness in the isolated run. Fixed scale returned to two. **Offline:** The current load and multi-zone Jobs ignore environment proxies, reject redirects and require HTTP 200 or 204 from the original health endpoint. Neither revised Job has run live.

**Still requires:** Metrics outage and recovery. Allow time for downscale stabilization; a ten-minute run timed out.

### [Multi-zone](scheduling/multi-zone/)

**Dry run (native):** The API accepted the placement inputs and the earlier continuity Job using `urlopen`. **Offline:** The redirect-refusing Job reported successful samples and failed on interruption. Admission of that revision remains open.

**Still requires:** Three real zones, volume placement, disruption and recovery. Three unlabelled nodes are not three zones.

### [Gateway access](networking/gateway-api-external-access/)

**Runtime (native):** Internal Gateway programmed, TLSRoute accepted and references resolved. Verified TLS passthrough to 9443, discovery, authenticated 200 and anonymous 401.

**Still requires:** Public DNS, external listener and browser sign-in.

### [Controlled egress](networking/controlled-outbound-access/)

**Offline:** Policy loaded. **Dry run (lab):** API admission.

**Still requires:** Approved enforcing proxy, current conformance evidence, permitted request, denied bypasses and evidence expiry.

### [Service access](networking/external-access/)

**Runtime (native):** Loopback HTTPS verified the certificate, frontend, issuer and signing keys. Protected inventory returned 200 with valid authorization and 401 for absent or malformed authorization.

**Still requires:** External traffic and public DNS.

## Security

### [Authentication](security/authentication/)

**Runtime (native):** Built-in API sign-in and protected access passed.

**Still requires:** Browser sign-in. The reviewed operator has no runtime configurators for the enterprise OIDC, SAML or LDAP profiles.

### [Certificate lifecycle](security/certificate-lifecycle/)

**Runtime (lab):** Eight cert-manager Certificates reached Ready.

**Still requires:** Renewal and consumer transition for each issuance mode.

### [Consent banner](security/consent-banner/)

**Runtime (native):** Public flags matched the administrator document, `embed.js` returned 200 and anonymous admin access returned 401. **Runtime (lab):** Settings changed and were restored.

**Still requires:** Approved browser test of modal, acceptance and both banners. Shared login settings stayed unchanged.

### [Custom TLS trust](security/tls-trust/)

**Offline:** Trust projection contract.

**Still requires:** A real consumer connection before and after changing the site CA.

### [ReBAC](security/rebac/)

**Runtime (native):** Five workroom cycles returned 404 before grant, 200 after grant and 404 after revoke. The control stayed denied and the owner retained access.

**Still requires:** Cross-tenant checks and producer-owned plan, apply and removal.

### [LDAP](security/ldap/)

**Runtime (native):** Reader saw three fixture users, no password attributes and LDAP write refusal 50. Checks passed after Pod replacement and repeat bootstrap. Two immediate checks could not connect; a later bind passed before reimport.

**Still requires:** The [LDAP operator runbook](security/ldap/docs/OPERATOR_GUIDE.md) still needs approved Keycloak federation, sign-in and group checks. Require a successful bind, not just TCP readiness.

### [External edge mTLS](security/external-edge/)

**Offline:** Policy and CA collision checks.

**Still requires:** Public listener with valid, absent and untrusted client certificates.

### [Egress classes](security/egress/)

**Offline:** Policy loader accepted valid inputs and rejected wrong class and shared client identity.

**Still requires:** CNI enforcement, protected proxy, provider access and stale evidence recovery.

### [Transport failure modes](security/failure-modes/)

**Offline:** Plaintext and authority refusals.

**Still requires:** Dependency failures and recovery with administrator-supplied PKI.

### [Transport migration](security/migration/)

**Offline:** All three stage policies loaded.

**Still requires:** Staged runtime transition without exposure or outage.

### [Rotation and drain](security/rotation-drain/)

**Offline:** Overlap and blocked-consumer tests.

**Still requires:** Traffic across both generations, measured drain and final old-key rejection.

## Operations, observability, tenancy and troubleshooting

### [Configuration and reinstall](operations/apply-overrides-reinstall/)

**Runtime (native):** Changed and restored operator and tenant settings. Original Helm values and existing PVC identities matched afterward.

**Still requires:** Data-preserving uninstall and reinstall on exact images in isolation.

### [Backup and restore](operations/backup-restore/)

**Runtime (native):** Both logical archives passed a read-through. **Runtime (lab):** Separate restores matched 323 Core and 100 Keycloak public tables, sampled row counts and extension versions.

**Still requires:** Writer quiescence, application recovery and independent snapshot restore.

### [Platform observability](monitoring/platform-observability/)

**Runtime (native):** Restricted collector accepted 126 log records. With zero endpoints, platform stayed Ready and inventory returned 200. A replacement collector received 2 spans, 86 metric points and 7 log records. Export returned to disabled.

**Dry run (native):** The API accepted the earlier `urlopen` counter Job. **Offline:** The current client ignores proxy settings, refuses redirects and requires HTTP 200. The counter tests distinguish increases, resets and no change.

**Still requires:** Admit and run the current counter Job. The test measured resumption, not lossless delivery or a remote backend.

### [Grafana and Prometheus](monitoring/grafana-prometheus/)

**Runtime (native):** Standalone Grafana accepted earlier resources (receipt recorded at `647ddb7`). The current `kam-01`, `kam-04`, `kam-05`, `kam-06`, `kam-07`, `kam-09` and `kam-10` bodies have not been imported. **Offline:** Monitoring manifests and chart values.

**Still requires:** Monitoring CRDs, stack rollout, target health, TLS, RBAC and real series.

### [Tomo workrooms](multi-tenancy/tomo-shared-workrooms/)

**Runtime (native):** Core workroom grants and revocation only.

**Still requires:** Real catalog app, healthy model, three users, shared chat and cross-tenant denial.

### [Health probes](troubleshooting/healthcheck-probe/)

**Runtime (native):** Wrong path returned 404, kubelet restarted the container with exit 0, and the corrected probe returned 200 with no replacement restart.

**Scope:** The restart and recovery check is complete for this fixture only.

### [Diagnostics](troubleshooting/diagnostic-commands/)

**Runtime (native, earlier diagnostics before `a126538`):** No errors. One warning for existing sandbox controller restarts. **Offline:** The single-snapshot verifier rejected stale Ready and missing component data. **Runtime (lab):** Earlier diagnostics detected missing etcd and edge endpoints.

**Still requires:** Run the revised diagnostics on the native installation. Investigate restart history separately from current readiness.

## Supporting guides

### [Grafana dashboards](monitoring/grafana-prometheus/dashboards/)

**Runtime (native):** The receipt at `647ddb7` records that Grafana 13.2.2 created and returned all ten then-tested v2 resources (201 and 200). Titles and 191 element identifiers matched. No visual, datasource or disabled-component checks. **Offline:** Current JSON parses, including revised `kam-01`, `kam-04`, `kam-05`, `kam-06`, `kam-07`, `kam-09` and `kam-10`. **Still requires:** Reimport every resource without an exact byte match to the tested import inputs, compare returned content and run the queries.

### [Tomo monitoring](monitoring/grafana-prometheus/tomo/)

No query against a Tomo database was recorded. Verify that a dashboard query returns the expected series through the intended reader role on an installation with the application schema and telemetry.

### [Keycloak LDAP federation](security/ldap/keycloak-federation/)

Requires an approved realm change. The directory checks did not configure Keycloak.

### [LDAP samples](security/ldap/ldap-samples/)

Fixture data only. Directory access is not federation proof.
