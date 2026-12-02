# Enterprise authentication variants

## Purpose

Run five independent authentication profiles: built-in Keycloak, brokered OIDC, SAML, LDAP through Keycloak, and X.509 CAC. Administrator policy in the operator chart values owns trust and provider configuration. Each `KamiwazaPlatform` selects one approved profile by name in `spec.components.identityAndAccess.profileRef`, and nothing else.

## Grounded design

Identity-provider prerequisites stay outside application custom resources. The immutable administrator policy (`adminPolicy.authProfiles` in `operator-values.yaml`) owns issuer, destination, audience, assurance, session, edge evidence, and Secret or ConfigMap references. The platform resource carries only the profile name, so a platform user cannot change what a profile means.

## Current operator support

| Variant  | Entry point         | Method type           | Current result                                                                                         |
| -------- | ------------------- | --------------------- | ------------------------------------------------------------------------------------------------------ |
| Built-in | `variants/built-in` | `BuiltInKeycloak`     | Supported. The platform reaches `Ready=True`.                                                          |
| CAC      | `variants/cac`      | `X509CAC`             | Supported. The operator renders the method configuration and the edge intent. See [../cac](../cac).    |
| OIDC     | `variants/oidc`     | `BrokeredOIDC`        | Accepted by policy, not configured. `identityAndAccess` reports `ProviderIntentUntranslatable`.        |
| SAML     | `variants/saml`     | `SAML`                | Accepted by policy, not configured. `identityAndAccess` reports `ProviderIntentUntranslatable`.        |
| LDAP     | `variants/ldap`     | `LDAPThroughKeycloak` | Accepted by policy, not configured. Use the declarative federation bundle in [../ldap](../ldap) today. |

The operator loads all five profiles. At reconcile time it configures only `BuiltInKeycloak` and `X509CAC` methods. For any other enabled method type, the `identityAndAccess` capability reports `Allowed=false` with reason `ProviderIntentUntranslatable` and the message `authentication method type "<type>" has no installed runtime configurator`. The platform stays `Ready=False`. This is the expected result for the OIDC, SAML, and LDAP variants until the operator gains those configurators. Do not weaken the profile to make them pass.

## Required negative result per variant

| Variant  | External prerequisites                                              | Required negative result                      |
| -------- | ------------------------------------------------------------------- | --------------------------------------------- |
| Built-in | bootstrap and durable-admin Secrets                                 | malformed bearer denied                       |
| OIDC     | pinned metadata, client Secret, approved HTTPS destination          | issuer or signature mismatch denied           |
| SAML     | IdP metadata and SP signing Secret                                  | unsigned, stale, or replayed assertion denied |
| LDAP     | bind Secret and approved TLS directory                              | TLS, bind, or immutable-ID mismatch denied    |
| CAC      | client CA, revocation evidence, edge evidence, edge client identity | direct origin and forged headers denied       |

Names and keys are declared in `operator-values.yaml`; values are not. Replace every `example.com` or `example.invalid` authority with reviewed infrastructure. Do not commit generated Secrets, metadata containing private endpoints, identities, certificate material, or browser session output.

Built-in initialization seeds only `identity-bootstrap-admin` and `default-platform-admin`. Create routine users, groups, admission decisions, and grants through authenticated application APIs. They are application data, not Kubernetes desired state.

## Prerequisites

- A cluster that runs Kubernetes 1.34 or later, with Gateway API, cert-manager (the policy selects `trust.managementPolicy: CertManager`), and the Gateway `gateway-system/identity-gateway` with an `https` listener.
- The operator chart. This scenario installs its own operator release, because the admin policy is immutable and names five watch namespaces. Do not run it against a shared operator release.
- In each variant namespace, the Secrets and ConfigMaps that its profile names:

| Variant  | Secrets                                                                                   | ConfigMaps                                                                                         |
| -------- | ----------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------- |
| all      | `identity-bootstrap-admin`, `default-platform-admin`, `registry-pull`, `enterprise-trust` | none                                                                                               |
| Built-in | `builtin-keycloak-client` (key `client-secret`)                                           | none                                                                                               |
| OIDC     | `enterprise-oidc-client` (key `client-secret`)                                            | `enterprise-oidc-metadata` (key `metadata.json`)                                                   |
| SAML     | `enterprise-saml-sp` (key `signing-key`)                                                  | `enterprise-saml-metadata` (key `metadata.xml`)                                                    |
| LDAP     | `enterprise-ldap-bind` (key `password`)                                                   | none                                                                                               |
| CAC      | none                                                                                      | `cac-client-authorities`, `cac-revocation-evidence`, `edge-conformance`, `kamiwaza-edge-client-ca` |

## Install and run one variant

1. Install the operator with this scenario's values. Use the procedure in the [operator quickstart](../../operator/quickstart/), with `operator-values.yaml` from this directory:

   ```bash
   helm upgrade --install kamiwaza-platform-operator "${OPERATOR_CHART}" \
     --namespace kw-auth-system --create-namespace \
     --values operator-values.yaml \
     --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
     --atomic --timeout=10m
   ```

2. Create the variant namespace, then its Secrets and ConfigMaps from the table above.

   ```bash
   VARIANT=built-in
   kubectl apply --server-side --field-manager=platform-operator-user -f variants/${VARIANT}/namespace.yaml
   ```

3. Apply the variant:

   ```bash
   kubectl diff --server-side --field-manager=platform-operator-user -k variants/${VARIANT}
   kubectl apply --server-side --field-manager=platform-operator-user -k variants/${VARIANT}
   ```

4. Wait for the platform, then read the check Job:

   ```bash
   kubectl -n kw-auth-${VARIANT} wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=30m
   kubectl -n kw-auth-${VARIANT} logs job/auth-check
   ```

5. Read the selected profile from status:

   ```bash
   kubectl -n kw-auth-${VARIANT} get kamiwazaplatform kamiwaza \
     -o jsonpath='{range .status.capabilities[?(@.name=="identityAndAccess")]}{.allowed}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'
   ```

   For built-in and CAC, expect `true AuthProfileSelected`. For OIDC, SAML, and LDAP, expect `false ProviderIntentUntranslatable` today (see [Current operator support](#current-operator-support)).

Before you accept `Ready=True`, check that `observedGeneration` on the platform and identity conditions equals the current generation. An unknown profile name gives reason `AuthProfileUnknown` and changes nothing.

## Positive and negative checks

`auth-checks.yaml` sends a malformed bearer to `/api/models/` and requires a refusal. It also performs bounded discovery or protocol rejection for the profile. Replace public authorities first. Complete one browser sign-in only where redirect protocols require it. Confirm runtime identity uses the provider's immutable subject and the configured audience, ACR/AMR, tenant context, and ReBAC checks.

Run one provider-specific invalid case in disposable infrastructure:

- OIDC: wrong issuer, audience, signature, required ACR, or required AMR.
- SAML: unsigned assertion, wrong audience, expired assertion, and replay.
- LDAP: unavailable StartTLS, invalid bind, and changed username with unchanged `entryUUID`.
- CAC: untrusted issuer, missing client-auth EKU, stale revocation evidence, oversized header, and direct-origin forged headers.

Every case must fail closed. Policy acceptance alone is not a passing authentication test.

## Cleanup

```bash
kubectl delete -k variants/${VARIANT}
kubectl -n kw-auth-${VARIANT} get pvc
```

`RetainData` preserves local identity and authorization state. External providers and trust stores remain administrator-owned. Remove the operator release only after every variant platform is deleted, so each finalizer completes.

## How this example was validated

| File                                                             | Validated with                                                                                                                                                                                                                                                                                                                                                                                              |
| ---------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `operator-values.yaml`                                           | `helm template` against the operator chart renders the admin-policy ConfigMap. The policy document it produces was loaded through the manager's own policy loader, including cross-references: accepted, five profiles. Earlier versions were refused for `kubernetes-tokenreview-v1` attestation profiles, an undeclared `cac-edge-client` client identity, and a missing `rbac.transportManager.enabled`. |
| `variants/*/platform.yaml`, `namespace.yaml`, `auth-checks.yaml` | `kubectl apply --dry-run=server --validate=strict` against the served `platform.kamiwaza.ai/v1alpha1` CRD, with the namespace replaced by one that exists: accepted. Every image digest is copied from the operator release's reviewed-image record (`charts/kamiwaza-platform/values.yaml`).                                                                                                               |
| Profile support table                                            | Read from the operator's auth component, which configures only `BuiltInKeycloak` and `X509CAC` methods.                                                                                                                                                                                                                                                                                                     |
