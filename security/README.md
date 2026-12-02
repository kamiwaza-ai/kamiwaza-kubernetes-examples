# Security scenarios index

This folder follows a scenario-first layout: one subdirectory per runnable security pattern, each with a `README.md`, explicit prerequisites, step ordering, and verification commands.

## Dimensions

| Dimension           | Options in this repo today                                                   |
| ------------------- | ---------------------------------------------------------------------------- |
| Identity source     | Keycloak local users, LDAP federation, CAC/PIV cert flow, OIDC/SAML profiles |
| Authorization model | RBAC baseline, optional ReBAC tenant-aware checks                            |
| TLS / mTLS          | Standard TLS, client-certificate validation at an administrator-owned edge   |
| Transport planes    | Issuance, trust distribution, edge, internal hops, egress                    |
| Secret handling     | Kubernetes Secrets (templates + kustomize generation for local labs)         |
| Values integration  | Operator chart values (`adminPolicy`) and `KamiwazaPlatform` spec patches    |

## Scenario matrix

| Scenario                         | Identity source                                   | Authorization                     | TLS / mTLS                                                     | Key toggles / knobs                                                                                  | Main artifacts                                                                                                        |
| -------------------------------- | ------------------------------------------------- | --------------------------------- | -------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| [authentication](authentication) | Built-in Keycloak, CAC, OIDC, SAML, LDAP variants | ReBAC                             | TLS                                                            | `adminPolicy.authProfiles`, `spec.components.identityAndAccess.profileRef`                           | Operator values + one platform per variant + in-cluster auth checks                                                   |
| [consent-banner](consent-banner) | Pre-login consent UX                              | N/A                               | TLS                                                            | Core `PUT /api/security/admin/config` (`consent_enabled`, `banner_enabled`)                          | Consent HTML + settings JSON                                                                                          |
| [cac](cac)                       | CAC/PIV certificate login                         | ReBAC pre-admission               | client certificates at an external edge                        | auth profile `X509CAC` in `adminPolicy.authProfiles`, `spec.components.identityAndAccess.profileRef` | Auth profile fragment + platform patch + Gateway reference + evidence shapes + client-authority kustomization         |
| [rebac](rebac)                   | Keycloak JWT claims                               | ReBAC, producer-owned grant edges | TLS                                                            | `spec.components.identityAndAccess.rebac.*`                                                          | Platform patch + plan/diff/apply workflow script + `GrantManifest` examples (one refused on purpose)                  |
| [ldap](ldap)                     | LDAP via Keycloak federation                      | RBAC/ReBAC compatible             | TLS                                                            | declarative read-only Keycloak federation bundle; `LDAPThroughKeycloak` auth profile                 | Digest-pinned kustomize stack (directory + bootstrap Job) + declarative bundle + auth profile fragment                |
| [tls-trust](tls-trust)           | N/A (transport trust)                             | N/A                               | Custom CA + BYO TLS                                            | `core.trustManager.enabled`, `AWS_CA_BUNDLE`/`SSL_CERT_FILE`, `build-trust-bundle-configmap.sh`      | Values snippet + CA Secret (kustomize/template) + build-trust-bundle-configmap.sh + BYO ingress manifests + verify.sh |
| [external-edge](external-edge)   | N/A (transport edge)                              | N/A                               | platform-issued listener certificate, edge client certificates | `transport.edge.*`, Gateway API `>= 1.5.0` for client certificates                                   | Transport policy fragment + Gateway listener contract + one refused fragment                                          |
| [egress](egress)                 | N/A (outbound)                                    | N/A                               | TLS and mutual TLS per destination class                       | `transport.egress.destinations[]`, `enforcementMode`, `transport.egress.proxies[]`                   | Transport policy fragment with five destination classes + two refused fragments                                       |
| [failure-modes](failure-modes)   | N/A                                               | N/A                               | `AdministratorSupplied` issuance                               | `transport.issuance.mode: AdministratorSupplied`, `expiryWarningBefore`                              | The reason and retry-class table + one loadable fragment + two refused fragments                                      |
| [migration](migration)           | N/A                                               | N/A                               | staged adoption of the transport planes                        | absence of `transport` means today's behaviour; `expirationPolicy`                                   | Three staged policy fragments, one accepted in Full and refused in regulated                                          |
| [rotation-drain](rotation-drain) | N/A                                               | N/A                               | authority rotation, connection drain                           | `expirationPolicy`, `maxConnectionAge`, `transport.kamiwaza.io/rotate-authority`                     | Transport policy fragment + rotation request patch + one refused fragment                                             |

## Structure expectations for new scenarios

Keep each scenario self-contained:

1. `README.md` with goal, prerequisites, steps, and verification.
2. Operator chart values or `KamiwazaPlatform` merge patches when platform settings are needed. Never Helmfile values: the operator does not read them.
3. Kubernetes manifests and/or kustomization files in the same scenario folder.
4. Optional sample data/scripts clearly marked as lab-only.
5. `*-fragment.yaml` for administrator policy fragments, with the root key the published schema declares, so a fragment can be validated before it is merged.
6. At least one refused example per scenario, named `*-refused.yaml`, with the observed refusal quoted in its header. A directory that only shows the happy path teaches nothing about what a cluster does when a dependency is missing, which is when the example is read.
7. A "How this example was validated" section naming the validator per file and its result. Validate against a parser, a schema, or the platform's own loader — never by eye. A published example that does not load costs a reader their own debugging time on somebody else's mistake.
