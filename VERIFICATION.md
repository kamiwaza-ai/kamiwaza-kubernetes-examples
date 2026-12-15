# Scenario verification status

**47 scenarios and four supporting guides.** These checks do not qualify a release. The native tests used a three-node development installation reporting platform version `1.3.0`, not a signed `1.5.0` installation. They do not establish FIPS compliance or cold pulls of all images.

**Native** means an observed result on that installation. **Lab** identifies a separate earlier test. **Admission** means the API accepted a dry run. **Offline** means a render, a focused test or a contract review.

All 29 retained Kustomizations rendered with offline LDAP inputs. Server dry-runs accepted 25 resource instances after adapting names and namespaces: 13 model deployments, seven platforms, four extensions and one sandbox pool. These are not runtime results.

Jump to [platform](#platform-and-lifecycle), [models and networking](#models-extensions-scheduling-and-networking), [security](#security), [operations](#operations-observability-tenancy-and-troubleshooting) or [supporting guides](#supporting-guides).

See the [native installation results](https://github.com/kamiwaza-ai/kamiwaza-kubernetes-examples/pull/28#issuecomment-7716163801) and [telemetry, extension and dashboard checks](https://github.com/kamiwaza-ai/kamiwaza-kubernetes-examples/pull/28#issuecomment-7717675028). Follow-up tests covered the registry, directory, hosted credentials and model failures.

## Platform and lifecycle

| Scenario | Evidence | Still requires |
| --- | --- | --- |
| [Quickstart](operator/quickstart/) | **Native:** Current-generation `Ready=True`, verifier and Helm test passed after upgrade. **Lab:** Fresh non-FIPS installation passed. | A fresh install needs pullable signer, agent and proxy images and nodes that can run the pinned Keycloak FIPS image. Test the signed release separately. |
| [First chat](operator/first-chat/) | **Admission:** The CPU model passed server dry-run. | Approved artifact proxy, CA, current enforcement evidence, model startup and a real completion. |
| [Reviewed images](operator/reviewed-image-inventory/) | **Native:** Reviewed development pins matched both managers and eight running Core and frontend containers. **Offline:** Inventory selection and refusal tests. | Signed release metadata, provenance and live use of every selected pin. |
| [Namespace scopes](operator/namespace-scopes/) | **Native:** Manager could read in scope. Node reads, namespace creation, Pod exec and out-of-scope Deployment and Secret access were denied. | A disposable manager for same-namespace placement and watch changes on this build. |
| [Chart upgrades](operator/chart-upgrades/) | **Native:** Manager and application pins upgraded. Stored CRD version stayed `v1alpha1`. Authentication, migrations and scale worked afterward. Temporary Helm changes rolled back to the upgraded values. | A supported release pair with a schema transition. Policy rollback is not a platform downgrade. |
| [Declarative serving](operator/model-serving/) | **Native:** A deleted child Deployment returned with a new UID under the same model. Pause and stop conditions matched intent. | Real inference, matching Core inventory, authorized routing, denial and withdrawal. |
| [Independent extensions](operator/extensions/) | **Native:** A web extension reached Ready and served health 200. The protected route returned 401 without credentials and 200 with them. `DigestMismatch` cleared after restoring the package. | Test the intended application image and policy at the target site. |
| [Drift repair](operator/drift-repair/) | **Lab:** Frontend replacement changed its UID and restored HTTPS 200. Generation, storage, Secrets, Jobs and model and extension roots did not change. | Stateful recovery is a separate procedure. |
| [Adoption](operator/adoption/) | **Offline:** Source revision and ownership checks. | Exact supported source, controller and CRD handoff, preserved service and data. |
| [Controlled upgrade](operator/upgrades/) | **Offline:** Source and forward-only confirmation gates reviewed. | Isolated source installation, tested restore and complete upgrade to the target. |
| [Deletion](operator/deletion/) | **Lab:** `RetainData` preserved PVC, credential and database identities. | Reinstall with exact images, Ready service and successful sign-in. |
| [Registry](operator/registry/) | **Native:** A restricted 1 GiB fixture refused anonymous access (401). Authenticated push and pull succeeded. Manifest and blob bytes matched by digest after Pod replacement. | Documented 100 GiB capacity, trusted node pull and platform model-registry integration. |
| [Transport scopes](operator/transport-scopes/) | **Offline:** Conflicting scope rejected. **Lab:** Watch and RBAC changes. | Bounded copies of trust material and traffic enforcement across scopes. |
| [Production secure](operator/production-secure/) | **Admission:** Secure profile inputs passed dry-run. | Isolated strict installation, protected traffic and fail-closed identity. |
| [Deployment profiles](operator/deployment-profiles/) | **Admission:** Development, production and restricted inputs passed dry-run. | Real failure domains, strict denials and runtime behavior for each profile. |
| [Metadata Catalog](operator/metadata-catalog/) | **Offline:** Controller convergence and withdrawal tests. | Isolated storage, authorized catalog client, Core ingest, disable and re-enable, then query without another ingest. |
| [Retention and recovery](operator/retention-recovery/) | **Offline:** Orphaning, deletion UID gate and revoked authority tests. | Guarded platform deletion in isolation, preserved independent roots and usable recovered data. |
| [Adoption rehearsal](operator/lifecycle-journeys/) | **Lab:** The fixture demonstrated preview rejection and a PVC transfer. | Real service handoff. A synthetic source cannot prove a version upgrade. |
| <a id="failure-diagnosis"></a>[Failure diagnosis](operator/failure-diagnosis/) | **Native:** Admission rejected `Running` and accepted `running`. A missing digest produced `ImagePullBackOff` and a 99-GPU request produced `NoFit`. Both fixtures reached Ready after targeted repairs without forced ownership. They do not serve models. An isolated `TLSRoute` reported `NoMatchingListenerHostname`, then `Accepted=True` and `ResolvedRefs=True` after repair. | The [missing-Secret check](#hosted-providers) stopped before credential repair on this installation. Storage policy rejection needs a disposable platform. `ProviderIntentUntranslatable` blocks the OIDC outage case before issuer contact. It needs a runtime configurator. |

## Models, extensions, scheduling and networking

| Scenario | Evidence | Still requires |
| --- | --- | --- |
| [Local serving](models/local-serving/) | **Native:** NVIDIA and AMD requests reported insufficient capacity. AMD pause scaled to zero, resume returned to `NoFit`, and stop reported `Stopped`. **Admission:** CPU and GPU manifests. | Approved artifact access, real CPU and GPU completions, and lifecycle checks while serving. |
| <a id="hosted-providers"></a>[Hosted providers](models/hosted-provider/) | **Native:** All five providers reported `ProviderCredentialPending` without a Secret. None created a serving workload. **Lab:** OpenRouter reached `HostedByProvider` with a test value. | Authorized credentials, provider inference, Core projection and withdrawal. Neither status proves provider access. |
| [Webhook connector](extensions/http-webhook-connector/) | **Native:** Missing platform authorization and invalid signature each returned 401. Two valid requests returned 202 and left one record. A second key survived receiver downtime and connector replacement, then drained once. | The check used a loopback client, not the packaged credential Job. Signature-only access is not supported. |
| [Tool sandbox](extensions/isolated-tool-sandbox/) | **Offline:** Extension, pool and delegation contract reviewed. | Isolated extension-managed provider, tool execution, containment, denied traffic and teardown. |
| [Persistent extension](extensions/persistent-multiservice/) | **Native:** Worker preceded API. Repeat submissions returned 201 then 200. A replacement worker read the original result. The workflow and webhook state claims kept their UIDs after root deletion. | The test used a UID-guarded eviction, not a namespace-wide eviction role. Test other storage classes separately. |
| [API autoscaling](scheduling/application-api-autoscaling/) | **Native:** 31,613 successful requests. Ready replicas tracked 2, 4, 3, 2, 1 without losing platform readiness in the isolated run. Fixed scale returned to two. | Metrics outage and recovery. Allow time for downscale stabilization; a ten-minute run timed out. |
| [Multi-zone](scheduling/multi-zone/) | **Admission:** Placement inputs passed dry-run. | Three real zones, volume placement, disruption and recovery. Three unlabelled nodes are not three zones. |
| [Gateway access](networking/gateway-api-external-access/) | **Native:** Internal Gateway programmed, TLSRoute accepted and references resolved. Verified TLS passthrough to 9443, discovery, authenticated 200 and anonymous 401. | Public DNS, external listener and browser sign-in. |
| [Controlled egress](networking/controlled-outbound-access/) | **Offline:** Policy loaded. **Lab:** API admission. | Approved enforcing proxy, current conformance evidence, permitted request, denied bypasses and evidence expiry. |
| [Service access](networking/external-access/) | **Native:** Loopback HTTPS verified the certificate, frontend, issuer and signing keys. Protected inventory returned 200 with valid authorization and 401 for absent or malformed authorization. | External traffic and public DNS. |

## Security

| Scenario | Evidence | Still requires |
| --- | --- | --- |
| [Authentication](security/authentication/) | **Native:** Built-in API sign-in and protected access passed. | Browser sign-in. The reviewed operator has no runtime configurators for the enterprise OIDC, SAML or LDAP profiles. |
| [Certificate lifecycle](security/certificate-lifecycle/) | **Lab:** Eight cert-manager Certificates reached Ready. | Renewal and consumer transition for each issuance mode. |
| [Consent banner](security/consent-banner/) | **Native:** Public flags matched the administrator document, `embed.js` returned 200 and anonymous admin access returned 401. **Lab:** Settings changed and were restored. | Approved browser test of modal, acceptance and both banners. Shared login settings stayed unchanged. |
| [Custom TLS trust](security/tls-trust/) | **Offline:** Trust projection contract. | A real consumer connection before and after changing the site CA. |
| [ReBAC](security/rebac/) | **Native:** Five workroom cycles returned 404 before grant, 200 after grant and 404 after revoke. The control stayed denied and the owner retained access. | Cross-tenant checks and producer-owned plan, apply and removal. |
| [LDAP](security/ldap/) | **Native:** Reader saw three fixture users, no password attributes and LDAP write refusal 50. Checks passed after Pod replacement and repeat bootstrap. Two immediate checks could not connect; a later bind passed before reimport. | Keycloak federation, sign-in and group claims. Wait for a successful bind, not just TCP readiness. |
| [External edge mTLS](security/external-edge/) | **Offline:** Policy and CA collision checks. | Public listener with valid, absent and untrusted client certificates. |
| [Egress classes](security/egress/) | **Offline:** Policy loader accepted valid inputs and rejected wrong class and shared client identity. | CNI enforcement, protected proxy, provider access and stale evidence recovery. |
| [Transport failure modes](security/failure-modes/) | **Offline:** Plaintext and authority refusals. | Dependency failures and recovery with administrator-supplied PKI. |
| [Transport migration](security/migration/) | **Offline:** All three stage policies loaded. | Staged runtime transition without exposure or outage. |
| [Rotation and drain](security/rotation-drain/) | **Offline:** Overlap and blocked-consumer tests. | Traffic across both generations, measured drain and final old-key rejection. |

## Operations, observability, tenancy and troubleshooting

| Scenario | Evidence | Still requires |
| --- | --- | --- |
| [Configuration and reinstall](operations/apply-overrides-reinstall/) | **Native:** Changed and restored operator and tenant settings. Original Helm values and existing PVC identities matched afterward. | Data-preserving uninstall and reinstall on exact images in isolation. |
| [Backup and restore](operations/backup-restore/) | **Native:** Both logical archives passed a read-through. **Lab:** Separate restores matched 323 Core and 100 Keycloak public tables, sampled row counts and extension versions. | Writer quiescence, application recovery and independent snapshot restore. |
| [Platform observability](monitoring/platform-observability/) | **Native:** Restricted collector accepted 126 log records. With zero endpoints, platform stayed Ready and inventory returned 200. A replacement collector received 2 spans, 86 metric points and 7 log records. Export returned to disabled. | The collector discarded payloads. This tests resumption, not lossless delivery or a remote backend. |
| [Grafana and Prometheus](monitoring/grafana-prometheus/) | **Native:** Standalone Grafana accepted the dashboard resources. **Offline:** Monitoring manifests and chart values. | Monitoring CRDs, stack rollout, target health, TLS, RBAC and real series. |
| [Tomo workrooms](multi-tenancy/tomo-shared-workrooms/) | **Native:** Core workroom grants and revocation only. | Real catalog app, healthy model, three users, shared chat and cross-tenant denial. |
| [Health probes](troubleshooting/healthcheck-probe/) | **Native:** Wrong path returned 404, kubelet restarted the container with exit 0, and the corrected probe returned 200 with no replacement restart. | Applies to this fixture only. |
| [Diagnostics](troubleshooting/diagnostic-commands/) | **Native:** No errors. One warning for existing sandbox controller restarts. **Lab:** Earlier diagnostics detected missing etcd and edge endpoints. | Investigate restart history separately from current readiness. |

## Supporting guides

| Guide | Verification boundary |
| --- | --- |
| [Grafana dashboards](monitoring/grafana-prometheus/dashboards/) | **Native:** Grafana 13.2.2 created and returned all ten v2 resources (201 and 200). Titles and 191 element identifiers matched. No visual, datasource or disabled-component checks. |
| [Tomo monitoring](monitoring/grafana-prometheus/tomo/) | Requires the installed application schema, telemetry and least-privilege database access. |
| [Keycloak LDAP federation](security/ldap/keycloak-federation/) | Requires an approved realm change. The directory checks did not configure Keycloak. |
| [LDAP samples](security/ldap/ldap-samples/) | Fixture data only. Directory access is not federation proof. |
