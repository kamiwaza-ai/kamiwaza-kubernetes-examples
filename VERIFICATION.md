# Scenario verification status

These results are not release support. The development review used operator `develop` at `602f73eccca15a83458c7edd75e486e4c04e0320` (chart platform version `1.3.0`). Core source was reviewed at `c62430e8cbbaba22791b8a69fe5ccd2927dc6474`. The live lab used the reviewed Core digest and a different manager. It did not qualify a fresh exact-image installation. Use the signed `1.5.0` inventory only for that release, not for development testing.

**Evidence levels:** A render proves local shape. Admission proves API acceptance. A focused test proves its specific contract. A lab observation proves that behavior only. Any remaining requirement in the last column is **not verified**. Do not substitute a prior release, another image digest, synthetic data, or a permissive policy for a missing test.

A fresh exact-develop install needs the reviewed, pullable signer, agent, and proxy images, and nodes that can run the pinned Keycloak FIPS image. Live model and egress tests also need an approved enforcing proxy, its CA, and current conformance evidence.

## Checks on the corrected examples

- All 33 Kustomizations render with the documented LDAP and CA inputs.
- Of 53 exact-develop Helm combinations, 50 render. The scope conflict and
  the two proposed federation inputs are refused as expected. The operator
  policy loader accepted 30 documents and refused six negative fixtures.
- Both administrator-owned Gateway resources passed strict server dry-run.
  Neither was created. This did not verify Gateway forwarding.
- The local connector fixture rejected an invalid key and signature and
  queued one item for duplicate submissions. It did not exercise Envoy.
- The existing platform passed the diagnostic edge endpoint check. Its
  diagnostic report had no failures and one warning about Pod restarts.

## Platform and lifecycle

| Scenario                                               | Evidence                                                                                | Not verified or not supported                                                                       |
| ------------------------------------------------------ | --------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| [Quickstart](operator/quickstart/)                     | Chart render, strict admission, version/generation checks on an existing lab platform.  | Fresh exact-image install; signed `1.5.0` release runtime.                                          |
| [First chat](operator/first-chat/)                     | CPU intent rendered and admitted on dry-run.                                            | Model startup and real completion through an approved artifact proxy.                               |
| [Reviewed images](operator/reviewed-image-inventory/)  | Helper tests and exact-develop inventory selection.                                     | Signed release provenance and live use of every release pin.                                        |
| [Namespace scopes](operator/namespace-scopes/)         | Policy checks and earlier bounded/all-namespace lab RBAC transitions.                   | Same-namespace placement and exact-manager scope changes.                                           |
| [Chart upgrades](operator/chart-upgrades/)             | Earlier same-build rollout and rollback.                                                | Two reviewed versions, schema transition, and post-upgrade platform behavior.                       |
| [Declarative serving](operator/model-serving/)         | Controller contract; earlier lab model recovered from scheduling and image-pull errors. | Recreated child UID plus real completion; exact Core inventory, route, denial, and withdrawal.      |
| [Independent extensions](operator/extensions/)         | Bundle digest; earlier lab digest refusal and restoration.                              | Real application readiness, authorized route, and isolated cleanup.                                 |
| [Drift repair](operator/drift-repair/)                 | Desired-state controller contract.                                                      | Replace a run-owned child and verify new UID, preserved state, and working traffic.                 |
| [Adoption](operator/adoption/)                         | Focused revision and ownership checks.                                                  | Real supported source, reviewed controller/CRD handoff, and complete service and data preservation. |
| [Controlled upgrade](operator/upgrades/)               | Source and forward-only confirmation gates reviewed.                                    | Complete real source-to-target upgrade with tested restore.                                         |
| [Deletion](operator/deletion/)                         | Earlier lab `RetainData` preserved PVC and credential identities and database IDs.      | Ready service and sign-in after reinstall with exact images.                                        |
| [Registry](operator/registry/)                         | Earlier lab registry authenticated push and pull preserved the digest.                  | Documented storage size, trusted node pull, and platform model-registry use.                        |
| [Transport scopes](operator/transport-scopes/)         | Expected scope conflict refusal; earlier watch/RBAC changes.                            | Bounded trust copies and real traffic enforcement.                                                  |
| [Production secure](operator/production-secure/)       | Manifest and policy checks.                                                             | End-to-end strict deployment, protected traffic, and fail-closed identity.                          |
| [Deployment profiles](operator/deployment-profiles/)   | Profile input and placement contract review.                                            | Real failure domains, strict policy denials, and profile behavior.                                  |
| [Metadata Catalog](operator/metadata-catalog/)         | Focused controller convergence and withdrawal tests.                                    | Real Core ingest, disable/enable, and query without re-ingest.                                      |
| [Retention and recovery](operator/retention-recovery/) | Operator tests for orphaning, deletion UID gate, and revoked authority.                 | Live guarded deletion, preserved independent roots, and usable recovered data.                      |
| [Adoption rehearsal](operator/lifecycle-journeys/)     | Earlier fixture showed preview rejection and a PVC transfer.                            | Complete service handoff; synthetic fixture does not prove a version upgrade.                       |
| [Failure diagnosis](operator/failure-diagnosis/)       | Earlier lab invalid-state, credential, image-pull, and scheduling scenarios.            | Identity and storage outages and recovery on a healthy, exact build.                                |

## Models, extensions, scheduling, networking

| Scenario                                                    | Evidence                                                                 | Not verified or not supported                                                                                         |
| ----------------------------------------------------------- | ------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------- |
| [Local serving](models/local-serving/)                      | Render and API checks for CPU and GPU manifests.                         | Real CPU/GPU inference and pause/stop on approved hardware and proxy.                                                 |
| [Hosted providers](models/hosted-provider/)                 | Provider variants rendered; earlier credential presence check.           | Real provider authentication and inference; exact Core projection.                                                    |
| [Webhook connector](extensions/http-webhook-connector/)     | Package pin, policy, and local signature and queue checks.               | Authenticated edge delivery, one receiver result, and outage recovery. Anonymous HMAC-only delivery is not supported. |
| [Tool sandbox](extensions/isolated-tool-sandbox/)           | Native Extension and SandboxPool inputs, delegation contract.            | Tool execution, actual containment, denied traffic, and teardown.                                                     |
| [Persistent extension](extensions/persistent-multiservice/) | Package and policy checks.                                               | PVC identity and one durable result after worker eviction.                                                            |
| [API autoscaling](scheduling/application-api-autoscaling/)  | Live `/scale`, metrics, and CPU requests; controller authority tests.    | HPA-driven scale-up and scale-down under a measured workload.                                                         |
| [Multi-zone](scheduling/multi-zone/)                        | Platform values and placement inputs.                                    | Three real failure domains, storage placement, disruption, and recovery.                                              |
| [Gateway access](networking/gateway-api-external-access/)   | Operator Envoy contract; Gateway and TLSRoute passed strict API dry-run. | A real Gateway serves passthrough to `9443`, public DNS, sign-in, and denial.                                         |
| [Controlled egress](networking/controlled-outbound-access/) | Policy load and prior API admission.                                     | Genuine conformance result, permitted request, denied bypasses, and evidence expiry.                                  |
| [Service access](networking/external-access/)               | Verified TLS, frontend, and correct OIDC issuer through loopback.        | External listener, public DNS, and authenticated access.                                                              |

## Security

| Scenario                                                                                       | Evidence                                                                             | Not verified or not supported                                                                                         |
| ---------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------- |
| [Authentication](security/authentication/)                                                     | Built-in discovery and auth gate tests.                                              | Signed-in flow. The reviewed operator has no OIDC, SAML, or LDAP runtime configurators for these enterprise profiles. |
| [Certificate lifecycle](security/certificate-lifecycle/)                                       | Prior lab certificates and focused rotation tests.                                   | Fresh issuance, renewal, and consumer transitions for each of the three modes.                                        |
| [Consent banner](security/consent-banner/)                                                     | Public config served; unauthenticated admin config denied.                           | Admin update, persistence, and consent in the browser.                                                                |
| [Custom TLS trust](security/tls-trust/)                                                        | Trust projection contract.                                                           | Real connection from the authorized consumer before and after a site CA change.                                       |
| [Old Kaizen template repair](security/tls-trust/extensions/kaizen-offline-template-livepatch/) | Historical instructions only.                                                        | Not an operator workflow. Validate a reviewed offline-ready catalog artifact instead.                                 |
| [Old Kaizen font repair](security/tls-trust/extensions/kaizen-offline-frontend-font-hotfix/)   | Historical instructions only.                                                        | Not an operator workflow. Validate bundled assets in the actual offline app.                                          |
| [ReBAC](security/rebac/)                                                                       | Backend and configuration observed.                                                  | Authenticated allow, deny, and revoke. Producer-owned plan/apply/remove is not supported by the reviewed Core.        |
| [LDAP](security/ldap/)                                                                         | Earlier standalone read-only bind, refusal, and persisted restart.                   | Real Keycloak federation, sign-in, and group claims on the selected build.                                            |
| [External edge mTLS](security/external-edge/)                                                  | Policy and CA collision validation path.                                             | Valid client, missing client, and untrusted client TLS outcomes at the public listener.                               |
| [Egress classes](security/egress/)                                                             | Manager accepted positive policy and refused wrong class and shared client identity. | Real CNI, protected proxy, provider egress, and stale evidence recovery.                                              |
| [Transport failure modes](security/failure-modes/)                                             | Expected policy-level plaintext and authority refusals.                              | Live unavailable/recovered dependencies and administrator-supplied PKI.                                               |
| [Transport migration](security/migration/)                                                     | All three stage policies loaded.                                                     | Staged runtime transition with no uncontrolled exposure or outage.                                                    |
| [Rotation and drain](security/rotation-drain/)                                                 | Rotation overlap and blocked-consumer tests.                                         | Traffic across both generations, drain time, and final old-key rejection.                                             |

## Operations, observability, tenancy, troubleshooting

| Scenario                                                             | Evidence                                                         | Not verified or not supported                                                                                   |
| -------------------------------------------------------------------- | ---------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| [Configuration and reinstall](operations/apply-overrides-reinstall/) | Chart and retention contracts.                                   | Healthy configuration change and data-preserving reinstall on exact images.                                     |
| [Backup and restore](operations/backup-restore/)                     | Source databases, volume identities, and etcd endpoint checked.  | Independent restore of both databases, tested writer isolation, storage recovery, and application verification. |
| [Platform observability](monitoring/platform-observability/)         | Earlier collector started and exported its own metrics.          | A real Core signal in the configured sink and recovery from sink outage.                                        |
| [Grafana and Prometheus](monitoring/grafana-prometheus/)             | Static monitoring manifests and focused values tests.            | Monitoring stack and target health, TLS/RBAC, and dashboard series.                                             |
| [Tomo workrooms](multi-tenancy/tomo-shared-workrooms/)               | Core and operator boundaries reviewed.                           | Real catalog app, model, three identities, shared chat, and cross-tenant direct denial.                         |
| [Federation](federation/cross-kamiwaza/)                             | Both intent trees render offline.                                | Proposed only: `FederationLink` and `adminPolicy.federation` are not served.                                    |
| [Health probes](troubleshooting/healthcheck-probe/)                  | Earlier live liveness restart and readiness withdrawal/recovery. | Fixture does not qualify every platform probe.                                                                  |
| [Diagnostics](troubleshooting/diagnostic-commands/)                  | Read-only platform, database, coordination, and edge checks.     | Does not qualify public access or application behavior.                                                         |
| [Debug container](troubleshooting/debug-container/)                  | Earlier lab read permissions and negative RBAC.                  | Approved image and real external model session.                                                                 |

## Supporting guides

| Guide                                                                          | Verification boundary                                                                  |
| ------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------- |
| [Grafana dashboards](monitoring/grafana-prometheus/dashboards/)                | Not verified against live series or disabled-by-plan components.                       |
| [Tomo monitoring](monitoring/grafana-prometheus/tomo/)                         | Exact application schema, telemetry, and least-privilege database access not verified. |
| [Keycloak LDAP federation](security/ldap/keycloak-federation/)                 | Lab-only realm edits; current operator-managed profile and sign-in not verified.       |
| [LDAP samples](security/ldap/ldap-samples/)                                    | Fixture data; not identity federation proof.                                           |
| [Bedrock custom region](security/tls-trust/bedrock-custom-region/)             | Render only. A provider-signed request on an exact build was not verified.             |
| [Demo PKI](security/tls-trust/demo-pki/)                                       | Lab material only. Do not trust demo keys on shared systems.                           |
| [Legacy edge anchor](security/tls-trust/edge-anchor/)                          | Historical source; use current platform TLS and verify the real client chain.          |
| [Legacy extension trust](security/tls-trust/extensions/)                       | Historical source; use declared operator trust and verify the consumer.                |
| [Legacy trust webhook](security/tls-trust/extensions/extension-trust-webhook/) | Separate mutating webhook; not required or qualified for operator native trust.        |
| [External model PoC](security/tls-trust/external-model-poc/)                   | Not verified as a current authorized inference path.                                   |
| [Legacy BYO ingress](security/tls-trust/ingress/)                              | Vendor-specific historical instructions; not part of operator reconciliation.          |
| [Legacy Helmfile trust](security/tls-trust/legacy-helmfile.md)                 | Archived. Do not apply to an operator-managed platform.                                |
