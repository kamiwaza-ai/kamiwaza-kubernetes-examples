# Kamiwaza Kubernetes examples

Scenario workflows for running **[Kamiwaza](https://kamiwaza.ai)** on Kubernetes through the Kamiwaza Platform Operator. Each use case defines prerequisites, ordered steps, manifests, and verification.

**These examples do not define release support.** Use the versions, image digests, compatibility artifact, and security requirements shipped with your Kamiwaza release. Lab defaults must be replaced before production use.

Start with [verification results for 47 scenarios](VERIFICATION.md). “Native” means a development installation reporting `1.3.0`, not release qualification. For example, a [hosted provider](VERIFICATION.md#hosted-providers) can report a missing credential without making an inference request.

---

## Official documentation

- Platform deployment and architecture: the **[Kamiwaza docs](https://docs.kamiwaza.ai)** and the documentation shipped with your Kamiwaza release.
- This repository adds executable scenario workflows; it does not replace release documentation or expand the operator's published compatibility matrix.

---

## Prerequisites

### Prepare release images

`registry.example.invalid/` is deliberately not a pull source. For scenarios using this prefix, use a private working copy. Set `RELEASE_MIRROR` to the approved registry and repository prefix **without** a trailing slash. The mirror must preserve the relative paths and immutable digests. Compare each enabled capability, repository and SHA-256 against the signed inventory for your release. Verify access and signature policy before installing anything. Stop if a required digest is unavailable or differs. The only deliberate exception is the all-zero digest in `operator/failure-diagnosis/cases/image-pull-failure/failure.yaml`: verify the approved repository, confirm that digest is absent, and verify the signed repair image is pullable. For another release, regenerate the pins through the [reviewed image inventory](operator/reviewed-image-inventory/) and review policy allowlists separately. Do not substitute a tag.

Obtain the expected SHA-256 values for `examples.tar` and `receipt-inputs-4b3fa98.tar` from the owner’s authenticated release handoff, separately from the archive download. Run `sha256sum -c SHA256SUMS` beside both files and match both hashes against that handoff. A checksum shipped beside the files alone does not establish approval. Stop if either reference is missing or differs. Set `EXAMPLES_ARCHIVE` to the absolute path of the verified history-free `examples.tar`. In Bash with GNU sed:

```bash
set -euo pipefail
umask 077
[[ ${RELEASE_MIRROR:?} =~ ^[a-z0-9.-]+(:[0-9]+)?(/[a-z0-9._-]+)*$ ]]
private_examples=$(mktemp -d)
tar -xf "${EXAMPLES_ARCHIVE:?}" -C "$private_examples"
printf 'Private extraction root: %s\n' "$private_examples"
cd "$private_examples"
find . -type f -name '*.yaml' -exec sed -i "s|registry\.example\.invalid/|$RELEASE_MIRROR/|g" {} +
```

The inventory check validates links and evidence text. It does not execute archive extraction or mirror substitution. Inspect the private YAML diff and verify the pins separately.

The standalone platform manifests for authentication, the catalog and production security illustrate development inputs. Their version alone does not identify a signed build. For a signed installation, regenerate the complete `spec.images.pinned` list from that build's verified inventory, including `sessionStore/application` for a bundled store. Review the vendor mirror path separately. Changing a prefix does not convert development digests into release digests.

For [independent extensions](operator/extensions/#change-the-bundle), recompute and verify both package pins after substitution. Run the selected scenario from this private directory. In a fresh Bash shell, set `private_examples` to the printed absolute path. For example, run `read -r -p "Private extraction root: " private_examples` and paste that path. Never commit or publish the rendered files. The digest-pinned images and allowlists are examples, not a statement of public registry availability.

Assumed for most scenarios unless stated otherwise:

| Requirement        | Notes                                                                                                      |
| ------------------ | ---------------------------------------------------------------------------------------------------------- |
| Kubernetes cluster | Use a version supported by the selected operator release. The current chart accepts `1.34` through `1.37`. |
| `kubectl`          | Configure it for an explicitly reviewed cluster context.                                                   |
| Helm 4.2 or later  | Required for the operator and platform chart workflows.                                                    |
| Kustomize          | Available through `kubectl apply -k` for scenario resources.                                               |

Choose the environment **before installing or upgrading a release**. Check the scenario prerequisites. Use the [operator quickstart](operator/quickstart/) only in the selected environment. Never apply an overlay for a dedicated manager to a shared release. The [identity outage case](operator/failure-diagnosis/#identity-dependency-outage) requires a dedicated manager and a disposable platform.

**Use an approved source snapshot.** Distribute only the reviewed file tree without Git history, refs, tags or local evidence directories. Do not publish the working branch or its ancestors. Earlier revisions included private image locations. Verify the signed release inventory separately from the source archive.

For separate review, initialize a new private repository from the approved snapshot. This repository does not include a separate reuse license. Confirm permission with the rights holder before redistribution. A platform license file is not a license for these examples.

---

## Scenario index

Category indexes:

- **Platform operator:** [operator/README.md](operator/README.md)
- **Multi-tenancy:** [multi-tenancy/README.md](multi-tenancy/README.md)
- **Monitoring:** [monitoring/README.md](monitoring/README.md)
- **Networking:** [networking/README.md](networking/README.md)
- **Operations:** [operations/README.md](operations/README.md)
- **Security:** [security/README.md](security/README.md)
- **Troubleshooting:** [troubleshooting/README.md](troubleshooting/README.md)

| Scenario                                                  | Path                                                                             | Tags                                          |
| --------------------------------------------------------- | -------------------------------------------------------------------------------- | --------------------------------------------- |
| Fresh operator installation                               | [operator/quickstart](operator/quickstart)                                       | #operator #quickstart #fresh-install          |
| Reviewed image inventory for platform intent              | [operator/reviewed-image-inventory](operator/reviewed-image-inventory)           | #operator #images #supply-chain #fips         |
| Operator namespace scopes                                 | [operator/namespace-scopes](operator/namespace-scopes)                           | #operator #rbac #multi-tenant                 |
| Operator Helm chart upgrade                               | [operator/chart-upgrades](operator/chart-upgrades)                               | #operator #helm #crd                          |
| Declarative model serving                                 | [operator/model-serving](operator/model-serving)                                 | #operator #models #serving #drift-repair      |
| Independent extension lifecycle                           | [operator/extensions](operator/extensions)                                       | #operator #extensions                         |
| Operator drift repair                                     | [operator/drift-repair](operator/drift-repair)                                   | #operator #day2 #reconciliation               |
| Existing installation adoption                            | [operator/adoption](operator/adoption)                                           | #operator #migration #adoption                |
| Controlled operator upgrade                               | [operator/upgrades](operator/upgrades)                                           | #operator #upgrade #migration                 |
| Platform deletion and retention                           | [operator/deletion](operator/deletion)                                           | #operator #deletion #retention                |
| Administrator-owned development registry                  | [operator/registry](operator/registry)                                           | #operator #registry #development              |
| Transport under a strict and a relaxed scope              | [operator/transport-scopes](operator/transport-scopes)                           | #operator #transport #namespaces #rbac        |
| First chat quickstart                                     | [operator/first-chat](operator/first-chat)                                       | #operator #quickstart #models                 |
| Production-secure platform                                | [operator/production-secure](operator/production-secure)                         | #operator #security #production               |
| Organization deployment profiles                          | [operator/deployment-profiles](operator/deployment-profiles)                     | #operator #profiles #helm-values              |
| Metadata Catalog opt-in                                   | [operator/metadata-catalog](operator/metadata-catalog)                           | #operator #catalog                            |
| Retention, deletion, and recovery                         | [operator/retention-recovery](operator/retention-recovery)                       | #operator #retention #recovery                |
| Adoption rehearsal with a source fixture                  | [operator/lifecycle-journeys](operator/lifecycle-journeys)                       | #operator #adoption #migration                |
| Condition-driven failure diagnosis                        | [operator/failure-diagnosis](operator/failure-diagnosis)                         | #operator #troubleshooting #conditions        |
| Local model-serving matrix                                | [models/local-serving](models/local-serving)                                     | #models #serving #gpu                         |
| Hosted model providers                                    | [models/hosted-provider](models/hosted-provider)                                 | #models #providers                            |
| HTTP webhook connector                                    | [extensions/http-webhook-connector](extensions/http-webhook-connector)           | #extensions #webhook                          |
| Isolated tool sandbox                                     | [extensions/isolated-tool-sandbox](extensions/isolated-tool-sandbox)             | #extensions #sandbox #isolation               |
| Persistent multi-service extension                        | [extensions/persistent-multiservice](extensions/persistent-multiservice)         | #extensions #storage                          |
| Application API autoscaling                               | [scheduling/application-api-autoscaling](scheduling/application-api-autoscaling) | #scheduling #autoscaling #hpa                 |
| Multi-zone scheduling and disruption                      | [scheduling/multi-zone](scheduling/multi-zone)                                   | #scheduling #availability #disruption         |
| Administrator-owned Gateway in front of the platform edge | [networking/gateway-api-external-access](networking/gateway-api-external-access) | #networking #gateway-api #tls                 |
| Controlled outbound access                                | [networking/controlled-outbound-access](networking/controlled-outbound-access)   | #networking #egress #networkpolicy            |
| Platform observability                                    | [monitoring/platform-observability](monitoring/platform-observability)           | #monitoring #opentelemetry                    |
| Enterprise authentication variants                        | [security/authentication](security/authentication)                               | #security #auth #oidc #saml                   |
| Certificate ownership and rotation                        | [security/certificate-lifecycle](security/certificate-lifecycle)                 | #security #tls #cert-manager #rotation        |
| Apply configuration changes, reinstall, and uninstall     | [operations/apply-overrides-reinstall](operations/apply-overrides-reinstall)     | #operations #helm #reinstall                  |
| Healthcheck probe kills a healthy container               | [troubleshooting/healthcheck-probe](troubleshooting/healthcheck-probe)           | #troubleshooting #probes                      |
| Tomo shared-workroom tenant isolation                     | [multi-tenancy/tomo-shared-workrooms](multi-tenancy/tomo-shared-workrooms)       | #multi-tenancy #tomo #rebac #models           |
| Grafana + Prometheus monitoring                           | [monitoring/grafana-prometheus](monitoring/grafana-prometheus)                   | #monitoring #prometheus #grafana #loki        |
| Service access patterns                                   | [networking/external-access](networking/external-access)                         | #networking #port-forward #ingress            |
| Backup and restore                                        | [operations/backup-restore](operations/backup-restore)                           | #operations #backup #postgres #etcd           |
| Consent modal + classification banners                    | [security/consent-banner](security/consent-banner)                               | #security #compliance #helm-values            |
| Custom TLS trust for the platform                         | [security/tls-trust](security/tls-trust)                                         | #security #tls #pki                           |
| Relationship authorization posture                        | [security/rebac](security/rebac)                                                 | #security #rebac #authz                       |
| LDAP + Keycloak federation (read-only, pinned)            | [security/ldap](security/ldap)                                                   | #security #ldap #keycloak #read-only #pinned  |
| External edge TLS and client certificates                 | [security/external-edge](security/external-edge)                                 | #security #transport #external-edge           |
| Egress destination classes and enforcing proxy            | [security/egress](security/egress)                                               | #security #transport #egress #enforcing-proxy |
| Transport failure modes and their reasons                 | [security/failure-modes](security/failure-modes)                                 | #security #transport #failure #fail-closed    |
| Staged transport migration                                | [security/migration](security/migration)                                         | #security #transport #migration #profiles     |
| Authority rotation and connection drain                   | [security/rotation-drain](security/rotation-drain)                               | #security #transport #rotation #drain         |
| Diagnostic commands                                       | [troubleshooting/diagnostic-commands](troubleshooting/diagnostic-commands)       | #troubleshooting #diagnostics #health-check   |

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

Add a directory with a `README.md` and the required manifests or scripts. Link it from this index and [record the evidence](VERIFICATION.md). State which steps require a disposable installation.

Check the scenario index and verification entries from the repository root. CI runs the same test:

```bash
python3 -m unittest discover -s tests -p 'test_scenario_inventory.py'
```

Run the offline catalog HTTP, manager receipt and worker identity fixtures with Python, PyYAML, Bash and jq. The inventory check covers navigation and evidence text only. The Job suite checks the quickstart receipt handoff. To evaluate the shipped dashboard queries against synthetic series, put Prometheus `promtool` (tested with 2.53.3) on `PATH`. Neither check contacts a live service. They do not qualify the installed dashboards or the catalog API.

```bash
python3 -m unittest discover -s tests -p test_example_jobs.py
python3 tests/verify_dashboard_queries.py
```

**Lint and format** ([pre-commit](https://pre-commit.com)):

- Run `pre-commit install` from the repository root, then `pre-commit run --all-files`.
