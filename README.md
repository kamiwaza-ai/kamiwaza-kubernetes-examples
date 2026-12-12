# Kamiwaza Kubernetes examples

Scenario workflows for running **[Kamiwaza](https://kamiwaza.ai)** on Kubernetes through the Kamiwaza Platform Operator. Each use case defines prerequisites, ordered steps, manifests, and verification.

**These examples do not define release support.** Use the versions, image digests, compatibility artifact, and security requirements shipped with your Kamiwaza release. Lab defaults must be replaced before production use.

Check [scenario verification status](VERIFICATION.md) before you run a guide.
It separates render checks, live behavior, and unverified prerequisites.

---

## Official documentation

- Platform deployment and architecture: the **[Kamiwaza docs](https://docs.kamiwaza.ai)** and the documentation shipped with your Kamiwaza release.
- This repository adds executable scenario workflows; it does not replace release documentation or expand the operator's published compatibility matrix.

---

## Prerequisites

Assumed for most scenarios unless stated otherwise:

| Requirement        | Notes                                                                                                      |
| ------------------ | ---------------------------------------------------------------------------------------------------------- |
| Kubernetes cluster | Use a version supported by the selected operator release. The current chart accepts `1.34` through `1.37`. |
| `kubectl`          | Configure it for an explicitly reviewed cluster context.                                                   |
| Helm 4.2 or later  | Required for the operator and platform chart workflows.                                                    |
| Kustomize          | Available through `kubectl apply -k` for scenario resources.                                               |

Install the shared manager once through the
[operator quickstart](operator/quickstart/#4-install-the-shared-manager).
Most scenarios reuse that release. Scenarios that need a separate platform or
manager policy name their dedicated environment and administrator prerequisites.

**Clone this repository:**

```bash
git clone <YOUR_GIT_REMOTE>/kamiwaza-kubernetes-examples.git
cd kamiwaza-kubernetes-examples
```

Use your organization’s fork when changes require separate review.

---

## Scenario index

Category indexes:

- **Platform operator:** [operator/README.md](operator/README.md)
- **Federation:** [federation/README.md](federation/README.md)
- **Multi-tenancy:** [multi-tenancy/README.md](multi-tenancy/README.md)
- **Monitoring:** [monitoring/README.md](monitoring/README.md)
- **Networking:** [networking/README.md](networking/README.md)
- **Operations:** [operations/README.md](operations/README.md)
- **Security:** [security/README.md](security/README.md)
- **Troubleshooting:** [troubleshooting/README.md](troubleshooting/README.md)

| Scenario                                                  | Path                                                                                                                                   | Tags                                                        |
| --------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------- |
| Fresh operator installation                               | [operator/quickstart](operator/quickstart)                                                                                             | #operator #quickstart #fresh-install                        |
| Reviewed image inventory for platform intent              | [operator/reviewed-image-inventory](operator/reviewed-image-inventory)                                                                 | #operator #images #supply-chain #fips                       |
| Operator namespace scopes                                 | [operator/namespace-scopes](operator/namespace-scopes)                                                                                 | #operator #rbac #multi-tenant                               |
| Operator Helm chart upgrade                               | [operator/chart-upgrades](operator/chart-upgrades)                                                                                     | #operator #helm #crd                                        |
| Declarative model serving                                 | [operator/model-serving](operator/model-serving)                                                                                       | #operator #models #serving #drift-repair                    |
| Independent extension lifecycle                           | [operator/extensions](operator/extensions)                                                                                             | #operator #extensions                                       |
| Operator drift repair                                     | [operator/drift-repair](operator/drift-repair)                                                                                         | #operator #day2 #reconciliation                             |
| Existing installation adoption                            | [operator/adoption](operator/adoption)                                                                                                 | #operator #migration #adoption                              |
| Controlled operator upgrade                               | [operator/upgrades](operator/upgrades)                                                                                                 | #operator #upgrade #migration                               |
| Platform deletion and retention                           | [operator/deletion](operator/deletion)                                                                                                 | #operator #deletion #retention                              |
| Administrator-owned development registry                  | [operator/registry](operator/registry)                                                                                                 | #operator #registry #development                            |
| Transport under a strict and a relaxed scope              | [operator/transport-scopes](operator/transport-scopes)                                                                                 | #operator #transport #namespaces #rbac                      |
| First chat quickstart                                     | [operator/first-chat](operator/first-chat)                                                                                             | #operator #quickstart #models                               |
| Production-secure platform                                | [operator/production-secure](operator/production-secure)                                                                               | #operator #security #production                             |
| Organization deployment profiles                          | [operator/deployment-profiles](operator/deployment-profiles)                                                                           | #operator #profiles #helm-values                            |
| Metadata Catalog opt-in                                   | [operator/metadata-catalog](operator/metadata-catalog)                                                                                 | #operator #catalog                                          |
| Retention, deletion, and recovery                         | [operator/retention-recovery](operator/retention-recovery)                                                                             | #operator #retention #recovery                              |
| Adoption rehearsal with a source fixture                  | [operator/lifecycle-journeys](operator/lifecycle-journeys)                                                                             | #operator #adoption #migration                              |
| Condition-driven failure diagnosis                        | [operator/failure-diagnosis](operator/failure-diagnosis)                                                                               | #operator #troubleshooting #conditions                      |
| Local model-serving matrix                                | [models/local-serving](models/local-serving)                                                                                           | #models #serving #gpu                                       |
| Hosted model providers                                    | [models/hosted-provider](models/hosted-provider)                                                                                       | #models #providers                                          |
| HTTP webhook connector                                    | [extensions/http-webhook-connector](extensions/http-webhook-connector)                                                                 | #extensions #webhook                                        |
| Isolated tool sandbox                                     | [extensions/isolated-tool-sandbox](extensions/isolated-tool-sandbox)                                                                   | #extensions #sandbox #isolation                             |
| Persistent multi-service extension                        | [extensions/persistent-multiservice](extensions/persistent-multiservice)                                                               | #extensions #storage                                        |
| Application API autoscaling                               | [scheduling/application-api-autoscaling](scheduling/application-api-autoscaling)                                                       | #scheduling #autoscaling #hpa                               |
| Multi-zone scheduling and disruption                      | [scheduling/multi-zone](scheduling/multi-zone)                                                                                         | #scheduling #availability #disruption                       |
| Administrator-owned Gateway in front of the platform edge | [networking/gateway-api-external-access](networking/gateway-api-external-access)                                                       | #networking #gateway-api #tls                               |
| Controlled outbound access                                | [networking/controlled-outbound-access](networking/controlled-outbound-access)                                                         | #networking #egress #networkpolicy                          |
| Platform observability                                    | [monitoring/platform-observability](monitoring/platform-observability)                                                                 | #monitoring #opentelemetry                                  |
| Enterprise authentication variants                        | [security/authentication](security/authentication)                                                                                     | #security #auth #oidc #saml #ldap                           |
| Certificate ownership and rotation                        | [security/certificate-lifecycle](security/certificate-lifecycle)                                                                       | #security #tls #cert-manager #rotation                      |
| Apply configuration changes, reinstall, and uninstall     | [operations/apply-overrides-reinstall](operations/apply-overrides-reinstall)                                                           | #operations #helm #reinstall                                |
| Healthcheck probe kills a healthy container               | [troubleshooting/healthcheck-probe](troubleshooting/healthcheck-probe)                                                                 | #troubleshooting #probes                                    |
| Cross-Kamiwaza federation                                 | [federation/cross-kamiwaza](federation/cross-kamiwaza)                                                                                 | #federation #multi-cluster #spiffe #fail-closed             |
| Tomo shared-workroom tenant isolation                     | [multi-tenancy/tomo-shared-workrooms](multi-tenancy/tomo-shared-workrooms)                                                             | #multi-tenancy #tomo #rebac #models                         |
| Grafana + Prometheus monitoring                           | [monitoring/grafana-prometheus](monitoring/grafana-prometheus)                                                                         | #monitoring #prometheus #grafana #loki                      |
| Service access patterns                                   | [networking/external-access](networking/external-access)                                                                               | #networking #port-forward #ingress                          |
| Backup and restore                                        | [operations/backup-restore](operations/backup-restore)                                                                                 | #operations #backup #postgres #etcd                         |
| Archived Kaizen offline template repair                   | [security/tls-trust/extensions/kaizen-offline-template-livepatch](security/tls-trust/extensions/kaizen-offline-template-livepatch)     | #legacy #offline                                            |
| Archived Kaizen offline font repair                       | [security/tls-trust/extensions/kaizen-offline-frontend-font-hotfix](security/tls-trust/extensions/kaizen-offline-frontend-font-hotfix) | #legacy #offline                                            |
| Consent modal + classification banners                    | [security/consent-banner](security/consent-banner)                                                                                     | #security #compliance #helm-values                          |
| Custom TLS trust for the platform                         | [security/tls-trust](security/tls-trust)                                                                                               | #security #tls #pki                                         |
| Relationship authorization posture                        | [security/rebac](security/rebac)                                                                                                       | #security #rebac #authz                                     |
| LDAP + Keycloak federation (read-only, pinned)            | [security/ldap](security/ldap)                                                                                                         | #security #ldap #keycloak #read-only #pinned                |
| External edge TLS and client certificates                 | [security/external-edge](security/external-edge)                                                                                       | #security #transport #external-edge                         |
| Egress destination classes and enforcing proxy            | [security/egress](security/egress)                                                                                                     | #security #transport #egress #enforcing-proxy               |
| Transport failure modes and their reasons                 | [security/failure-modes](security/failure-modes)                                                                                       | #security #transport #failure #fail-closed                  |
| Staged transport migration                                | [security/migration](security/migration)                                                                                               | #security #transport #migration #profiles                   |
| Authority rotation and connection drain                   | [security/rotation-drain](security/rotation-drain)                                                                                     | #security #transport #rotation #drain                       |
| Diagnostic commands                                       | [troubleshooting/diagnostic-commands](troubleshooting/diagnostic-commands)                                                             | #troubleshooting #diagnostics #health-check                 |
| Debug container (offline + Claude Code)                   | [troubleshooting/debug-container](troubleshooting/debug-container)                                                                     | #troubleshooting #debug-container #claude #bedrock #offline |

---

## Scenario practices used here

- **One scenario = one directory** with a `README.md` (goal, prerequisites, steps, verification).
- **Kustomize** for ConfigMaps built from files (keeps large blobs out of hand-edited YAML).
- **Lab defaults** are clearly labeled and must be replaced before use outside a disposable cluster.
- **Helm releases** use a pinned version or a commit-pinned source checkout. The operator chart retains its CRDs and updates them with the manager. Follow the [chart upgrade procedure](operator/chart-upgrades/).
- **Kubernetes resources** use `kubectl diff` before server-side apply with an explicit field manager. Do not force field conflicts outside a reviewed adoption transfer.
- **Secrets stay out of Git, custom resources, command output, and status.** Examples create only Secret references or interactive lab inputs.
- **Use real shipped components.** When a release includes an application such as Tomo, deploy that catalog artifact and inspect its generated resources instead of inventing a demonstration extension.
- **Keep supported and proposed contracts distinct.** Runnable examples use released APIs. A contract-design example must identify every proposed API, render offline, and remain blocked from server-side apply until its CRD, validation, status, controller, and conformance checks exist.

---

## Contributing

Add a subdirectory with `README.md` plus manifests or scripts. Prefer small, composable steps and document ordering (e.g. ConfigMap before Deployment volume mount).

**Lint and format** ([pre-commit](https://pre-commit.com)):

- Run `pre-commit install` from the repository root, then `pre-commit run --all-files`.
