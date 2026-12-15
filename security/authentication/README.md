# Enterprise authentication variants

> [Built-in API sign-in passed. Browser sign-in and enterprise integrations remain untested.](../../VERIFICATION.md#authentication)

Before using these manifests, [prepare release images](../../README.md#prepare-release-images) in a private copy. Stop if any image or allowed prefix still uses `registry.example.invalid/`.

## Purpose

Run four independent authentication profiles: built-in Keycloak, brokered OIDC, SAML, and LDAP through Keycloak. CAC/PIV certificate login is out of the operator's initial scope (operator ADR-0073), so this scenario has no CAC variant. Administrator policy in the operator chart values owns trust and provider configuration. Each `KamiwazaPlatform` selects one approved profile by name in `spec.components.identityAndAccess.profileRef`, and nothing else.

## Grounded design

Identity-provider prerequisites stay outside application custom resources. The immutable administrator policy (`adminPolicy.authProfiles` in `operator-values.yaml`) owns issuer, destination, audience, assurance, session, and Secret or ConfigMap references. The platform resource carries only the profile name, so a platform user cannot change what a profile means.

## Current operator support

| Variant  | Entry point         | Method type           | Current result                                                                                      |
| -------- | ------------------- | --------------------- | --------------------------------------------------------------------------------------------------- |
| Built-in | `variants/built-in` | `BuiltInKeycloak`     | Implemented. Verify readiness and a real sign-in on the selected build.                             |
| OIDC     | `variants/oidc`     | `BrokeredOIDC`        | Accepted by policy, not configured. `identityAndAccess` reports `ProviderIntentUntranslatable`.     |
| SAML     | `variants/saml`     | `SAML`                | Accepted by policy, not configured. `identityAndAccess` reports `ProviderIntentUntranslatable`.     |
| LDAP     | `variants/ldap`     | `LDAPThroughKeycloak` | Accepted by policy, not configured by this operator. Standalone [LDAP](../ldap/) is a separate lab. |

The operator loads all four profiles. At reconcile time it configures only `BuiltInKeycloak` methods. For any other enabled method type, the `identityAndAccess` capability reports `Allowed=false` with reason `ProviderIntentUntranslatable` and the message `authentication method type "<type>" has no installed runtime configurator`. The platform stays `Ready=False`. This is the expected result for the OIDC, SAML, and LDAP variants until the operator gains those configurators. Do not weaken the profile to make them pass.

## Required negative result per variant

| Variant  | External prerequisites                                     | Required negative result                      |
| -------- | ---------------------------------------------------------- | --------------------------------------------- |
| Built-in | bootstrap and durable-admin Secrets                        | malformed bearer denied                       |
| OIDC     | pinned metadata, client Secret, approved HTTPS destination | issuer or signature mismatch denied           |
| SAML     | IdP metadata and SP signing Secret                         | unsigned, stale, or replayed assertion denied |
| LDAP     | bind Secret and approved TLS directory                     | TLS, bind, or immutable-ID mismatch denied    |

Names and keys are declared in `operator-values.yaml`; values are not. Replace every `example.com` or `example.invalid` authority with reviewed infrastructure. Do not commit generated Secrets, metadata containing private endpoints, identities, certificate material, or browser session output.

Built-in initialization seeds only `identity-bootstrap-admin` and `default-platform-admin`. Create routine users, groups, admission decisions, and grants through authenticated application APIs. They are application data, not Kubernetes desired state.

## Prerequisites

- A dedicated cluster that meets the [quickstart prerequisites](../../operator/quickstart/). Use operator Envoy for public discovery. Configure DNS and a verified CA for each tested hostname.
- The operator chart. This scenario installs its own operator release, because the admin policy is immutable and names four watch namespaces. Do not run it against a shared operator release.
- In each variant namespace, the Secrets and ConfigMaps that its profile names:

| Variant  | Secrets                                                                                   | ConfigMaps                                       |
| -------- | ----------------------------------------------------------------------------------------- | ------------------------------------------------ |
| all      | `identity-bootstrap-admin`, `default-platform-admin`, `registry-pull`, `enterprise-trust` | none                                             |
| Built-in | `builtin-keycloak-client` (key `client-secret`)                                           | none                                             |
| OIDC     | `enterprise-oidc-client` (key `client-secret`)                                            | `enterprise-oidc-metadata` (key `metadata.json`) |
| SAML     | `enterprise-saml-sp` (key `signing-key`)                                                  | `enterprise-saml-metadata` (key `metadata.xml`)  |
| LDAP     | `enterprise-ldap-bind` (key `password`)                                                   | none                                             |

The policy also requires `kamiwaza-registry-credentials` (keys `username` and `password`) in the selected platform namespace. Supply the [registry](../../operator/registry/) and update the example registry endpoint for the intended installation.

## Install and run one variant

1. Create all four watched namespaces before installing the dedicated operator. Use the quickstart chart inputs and matching transport pins for a source chart.

   ```bash
   kubectl create -f variants/built-in/namespace.yaml -f variants/oidc/namespace.yaml \
     -f variants/saml/namespace.yaml -f variants/ldap/namespace.yaml
   helm upgrade --install kamiwaza-platform-operator "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
     "${chart_version_args[@]}" \
     --namespace kw-auth-system --create-namespace \
     --values operator-values.yaml \
     --set-string image.digest="${OPERATOR_IMAGE_DIGEST}" \
     --rollback-on-failure --timeout=10m
   ```

2. Create the Secrets and ConfigMaps for the selected variant.

   ```bash
   VARIANT=built-in
   # Choose one of: built-in, oidc, saml, ldap.
   ```

3. Create only the platform. Stop if the name is already in use. Record the UID.

   ```bash
   kubectl create -f "variants/${VARIANT}/platform.yaml" -o jsonpath='{.metadata.uid}{"\n"}'
   ```

4. For **built-in only**, wait for readiness before creating its Job:

   ```bash
   set -euo pipefail
   kubectl -n kw-auth-built-in wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=30m
   job=$(kubectl create -f variants/built-in/auth-checks.yaml -o json)
   name=$(jq -er .metadata.name <<<"$job")
   uid=$(jq -er .metadata.uid <<<"$job")
   kubectl -n kw-auth-built-in wait --for=condition=Complete "job/$name" --timeout=5m
   result=$(kubectl -n kw-auth-built-in logs "job/$name")
   test "$uid" = "$(kubectl -n kw-auth-built-in get job "$name" -o jsonpath='{.metadata.uid}')"
   printf '%s\n' "$result"
   ```

   All four check manifests expire after 240 seconds of active time. If the built-in wait fails, inspect the recorded Job and its events in `kw-auth-built-in` before the 600-second cleanup TTL. Verify `name` and `uid` against the creation receipt. Let the TTL remove the finished Job or delete only with the original UID precondition. Do not retry against a same-name replacement.

   For **OIDC, SAML or LDAP only**, do not create a check Job. Wait for the current refusal instead:

   ```bash
   kubectl -n "kw-auth-${VARIANT}" wait kamiwazaplatform/kamiwaza --timeout=10m \
     --for=jsonpath='{.status.capabilities[?(@.name=="identityAndAccess")].reason}'=ProviderIntentUntranslatable
   ```

5. Read the selected profile from status:

   ```bash
   kubectl -n kw-auth-${VARIANT} get kamiwazaplatform kamiwaza \
     -o jsonpath='{range .status.capabilities[?(@.name=="identityAndAccess")]}{.allowed}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'
   ```

   For built-in, expect `true AuthProfileSelected`. For OIDC, SAML, and LDAP, expect `false ProviderIntentUntranslatable` today (see [Current operator support](#current-operator-support)).

Before you accept `Ready=True`, check that `observedGeneration` on the platform and identity conditions equals the current generation. An unknown profile name gives reason `AuthProfileUnknown` and changes nothing.

## Positive and negative checks

`auth-checks.yaml` requires the selected HTTPS realm issuer, its exact Keycloak JWKS endpoint, an RS256 signing key (at least 2048 bits, exponent 65537), and HTTP 401 for malformed authorization. It does not verify a signed token or browser login. Run it only on a Ready built-in
platform. For the other variants, verify `ProviderIntentUntranslatable`
instead. Do not claim an upstream protocol test passed from this refusal.

After a selected release implements a provider configurator, qualify that
provider's sign-in and invalid cases in disposable infrastructure:

- OIDC: wrong issuer, audience, signature, required ACR, or required AMR.
- SAML: unsigned assertion, wrong audience, expired assertion, and replay.
- LDAP: unavailable StartTLS, invalid bind, and changed username with unchanged `entryUUID`.

Every case must fail closed. Policy acceptance alone is not a passing authentication test.

## Cleanup

```bash
# Verify the selected platform UID against the creation record before deletion.
kubectl -n "kw-auth-${VARIANT}" get kamiwazaplatform/kamiwaza -o jsonpath='{.metadata.uid}{"\n"}'
```

Stop on a mismatch. For built-in only, wait for the generated check Job to expire. Keep the namespace, claims and Secrets. Do not delete the Kustomization.

```bash
kubectl -n "kw-auth-${VARIANT}" delete kamiwazaplatform/kamiwaza --wait=true --timeout=30m
kubectl -n "kw-auth-${VARIANT}" get pvc,secret -o custom-columns='KIND:kind,NAME:metadata.name,UID:metadata.uid'
```

`RetainData` preserves local identity and authorization state. External providers and trust stores remain administrator-owned. Remove the operator release only after every variant platform is deleted, so each finalizer completes.
