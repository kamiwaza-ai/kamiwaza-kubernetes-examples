# Security scenarios index

This folder follows a scenario-first layout: one subdirectory per runnable security pattern, each with a `README.md`, explicit prerequisites, step ordering, and verification commands.

## Dimensions

| Dimension           | Options in this repo today                                                       |
| ------------------- | -------------------------------------------------------------------------------- |
| Identity source     | Keycloak local users, LDAP federation, OIDC/SAML profiles                        |
| Authorization model | RBAC baseline, optional ReBAC tenant-aware checks                                |
| TLS / mTLS          | Server TLS and optional client-certificate validation at the operator Envoy edge |
| Transport planes    | Issuance, trust distribution, edge, internal hops, egress                        |
| Secret handling     | Kubernetes Secrets (templates + kustomize generation for local labs)             |
| Values integration  | Operator chart values (`adminPolicy`) and `KamiwazaPlatform` spec patches        |

## Scenario matrix

| Scenario                                            | Identity source                        | Authorization                      | TLS / mTLS                                                  | Key toggles / knobs                                                                | Main artifacts                                                                   |
| --------------------------------------------------- | -------------------------------------- | ---------------------------------- | ----------------------------------------------------------- | ---------------------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| [authentication](authentication)                    | Built-in Keycloak, OIDC, SAML variants | ReBAC                              | TLS                                                         | `spec.components.identityAndAccess.identityProviders` and `sessions`               | Operator values + one platform per variant + in-cluster auth checks              |
| [consent-banner](consent-banner)                    | Pre-login consent UX                   | N/A                                | TLS                                                         | Core `PUT /api/security/admin/config` (`consent_enabled`, `banner_enabled`)        | Consent HTML + settings JSON                                                     |
| [rebac](rebac)                                      | Keycloak JWT claims                    | ReBAC posture                      | TLS                                                         | `spec.components.identityAndAccess.rebac`                                          | Platform chart values and decision checks                                        |
| [ldap](ldap)                                        | Standalone LDAP lab                    | Read-only binds                    | Plaintext LDAP, isolated lab only                           | Customer directories require LDAPS or mandatory StartTLS                           | Directory fixture and lab federation procedure                                   |
| [tls-trust](tls-trust)                              | N/A                                    | N/A                                | Custom CA projection                                        | `transport.trust.additionalAuthorities`                                            | CA source and operator policy                                                    |
| [external-edge](external-edge)                      | N/A                                    | Separate application authorization | Envoy client certificates                                   | `transport.edge.clientCertificate`                                                 | Policy and CA collision refusal                                                  |
| [transport-egress](transport-egress/)               | N/A (outbound)                         | N/A                                | TLS and mutual TLS per destination class                    | `transport.egress.destinations[]`, `enforcementMode`, `transport.egress.proxies[]` | Transport policy fragment with five destination classes + two refused fragments  |
| [transport-failure-modes](transport-failure-modes/) | N/A                                    | N/A                                | `AdministratorSupplied` issuance                            | `transport.issuance.mode: AdministratorSupplied`, `expiryWarningBefore`            | The reason and retry-class table + one loadable fragment + two refused fragments |
| [transport-adoption](transport-adoption/)           | N/A                                    | N/A                                | staged adoption of the transport planes                     | absence of `transport` means today's behaviour; `expirationPolicy`                 | Three staged policy fragments, one accepted in Full and refused in regulated     |
| [transport-rotation](transport-rotation/)           | N/A                                    | N/A                                | authority rotation, connection drain                        | `expirationPolicy`, `maxConnectionAge`, `transport.kamiwaza.ai/rotate-authority`   | Transport policy fragment + rotation request patch + one refused fragment        |
| [transport-scopes](transport-scopes/)               | N/A                                    | Tenant authorization per namespace | Transport policy under a strict and a relaxed manager scope | manager watch scope, `transport` policy                                            | Two installations differing only in watch scope                                  |

For issuer selection, renewal and key replacement, use [Certificate lifecycle](certificate-lifecycle/). Run rotation only on a dedicated installation.

## Structure expectations for new scenarios

Keep each scenario self-contained:

1. `README.md` with goal, prerequisites, steps, and verification.
2. Operator chart values or `KamiwazaPlatform` merge patches when platform settings are needed. Never Helmfile values: the operator does not read them.
3. Kubernetes manifests and/or kustomization files in the same scenario folder.
4. Optional sample data/scripts clearly marked as lab-only.
5. `*-fragment.yaml` for administrator policy fragments, with the root key the published schema declares, so a fragment can be validated before it is merged.
6. At least one refused example per scenario, named `*-refused.yaml`, with the observed refusal quoted in its header. A directory that only shows the happy path teaches nothing about what a cluster does when a dependency is missing, which is when the example is read.
7. A "How this example was validated" section naming the validator per file and its result. Validate against a parser, a schema, or the platform's own loader — never by eye. A published example that does not load costs a reader their own debugging time on somebody else's mistake.
