# Enterprise authentication variants

> [Built-in API and browser sign-in passed over verified HTTPS. Enterprise providers still lack runtime configurators.](../../VERIFICATION.md#authentication)

Before using these manifests, [prepare release images](../../README.md#prepare-release-images) in a private copy. Stop if any image or allowed prefix still uses `registry.example.invalid/`.

## Purpose

Run one installation per variant: built-in, OIDC, SAML or LDAP. External providers supplement built-in sign-in. CAC/PIV is outside this scenario.

## Grounded design

Set login providers and session limits in each platform YAML under `spec.components.identityAndAccess`. The trusted administrator of that namespace supplies the referenced Secrets and ConfigMaps there. Operator policy controls destinations, trust roots and assurance floors. Never place credentials in either values file.

## Current operator support

| Variant  | Entry point         | Method type           | Current result                                                                                      |
| -------- | ------------------- | --------------------- | --------------------------------------------------------------------------------------------------- |
| Built-in | `variants/built-in` | `BuiltInKeycloak`     | Implemented. Verify readiness and a real sign-in on the selected build.                             |
| OIDC     | `variants/oidc`     | `BrokeredOIDC`        | Accepted by policy, not configured. `identityAndAccess` reports `ProviderIntentUntranslatable`.     |
| SAML     | `variants/saml`     | `SAML`                | Accepted by policy, not configured. `identityAndAccess` reports `ProviderIntentUntranslatable`.     |
| LDAP     | `variants/ldap`     | `LDAPThroughKeycloak` | Accepted by policy, not configured by this operator. Standalone [LDAP](../ldap/) is a separate lab. |

The operator validates the destination and reads local inputs. A missing Secret or ConfigMap leaves the provider pending. Invalid material blocks it. Valid input alone does not establish runtime sign-in: expect `ProviderIntentUntranslatable` until the runtime confirms configuration. Do not weaken the provider settings to make the checks pass.

## Required negative result per variant

| Variant  | External prerequisites                                     | Required negative result                      |
| -------- | ---------------------------------------------------------- | --------------------------------------------- |
| Built-in | bootstrap and durable-admin Secrets                        | malformed bearer denied                       |
| OIDC     | pinned metadata, client Secret, approved HTTPS destination | issuer or signature mismatch denied           |
| SAML     | IdP metadata and SP signing Secret                         | unsigned, stale, or replayed assertion denied |
| LDAP     | bind Secret and approved TLS directory                     | TLS, bind, or immutable-ID mismatch denied    |

Names and keys are declared in each `platform.yaml`; values are not. Replace every `example.com` or `example.invalid` authority with reviewed infrastructure. Do not commit generated Secrets, metadata containing private endpoints, identities, certificate material, or browser session output.

Use separate passwords for the identity bootstrap account and the durable platform administrator. For the reviewed initializer, `defaultPlatformAdmin` must reference `kamiwaza-user-admin` (key `password`). The initializer looks up `kamiwaza-user-<username>` for the seeded `admin` user. A different name can leave the realm using a different password from the one you supplied.

Create routine users, groups, admission decisions, and grants through authenticated application APIs. They are application data, not Kubernetes desired state.

## Prerequisites

- A dedicated cluster that meets the [quickstart prerequisites](../../operator/quickstart/). Use operator Envoy for public discovery. Configure DNS and a verified CA for each tested hostname.
- The operator chart. This scenario installs its own operator release, because the admin policy is immutable and names four watch namespaces. Do not run it against a shared operator release.
- In each variant namespace, the Secrets and ConfigMaps that its platform names:

| Variant  | Secrets                                                                                | ConfigMaps                                       |
| -------- | -------------------------------------------------------------------------------------- | ------------------------------------------------ |
| all      | `identity-bootstrap-admin`, `kamiwaza-user-admin`, `registry-pull`, `enterprise-trust` | none                                             |
| Built-in | none (managed initialization)                                                          | none                                             |
| OIDC     | `enterprise-oidc-client` (key `client-secret`)                                         | `enterprise-oidc-metadata` (key `metadata.json`) |
| SAML     | `enterprise-saml-sp` (key `signing-key`)                                               | `enterprise-saml-metadata` (key `metadata.xml`)  |
| LDAP     | `enterprise-ldap-bind` (key `password`)                                                | none                                             |

Each platform’s `spec.modelRegistry` also requires `kamiwaza-registry-credentials` (keys `username` and `password`) in the selected platform namespace. Supply the [registry](../../operator/registry/) and supply a separate `model-registry-reader` pull-only Docker config and trust the registry CA. The selected authority must match the administrator allowlist.

## Install and run one variant

1. Create all four watched namespaces before installing the dedicated operator. Set the quickstart chart inputs and matching transport pins for a source chart before starting. Keep the same shell through installation.

   ```bash
   set -euo pipefail
   umask 077
   test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
   case "${CHART_REPOSITORY:?Set the reviewed quickstart chart source}" in
     oci://*) chart_version_args=(--version "${CHART_VERSION:?Set the exact reviewed chart version}") ;;
     /*) chart_version_args=() ;;
     *) echo 'Use the approved OCI source or absolute pinned chart directory.' >&2; exit 1 ;;
   esac
   : "${OPERATOR_IMAGE_DIGEST:?Set the approved operator image digest}"
   helm show chart "${CHART_REPOSITORY}/kamiwaza-platform-operator" "${chart_version_args[@]}" >/dev/null
   auth_record=$(mktemp -d)
   printf 'Private installation receipts: %s\n' "$auth_record"
   helm --kube-context "$EXPECTED_CONTEXT" list -n kw-auth-system --filter '^kamiwaza-platform-operator$' -o json |
     jq -e 'type=="array" and length==0'
   for variant in built-in oidc saml ldap; do
     kubectl --context "$EXPECTED_CONTEXT" --request-timeout=30s create -f "variants/$variant/namespace.yaml" \
       -o jsonpath='{.metadata.uid}' >"$auth_record/$variant.namespace"
     test -s "$auth_record/$variant.namespace"
   done
   kubectl --context "$EXPECTED_CONTEXT" --request-timeout=30s create namespace kw-auth-system \
     -o jsonpath='{.metadata.uid}' >"$auth_record/manager.namespace"
   ```

   Pause here. Have the registry administrator provision `kamiwaza-image-pull` in `kw-auth-system` using the approved pull-only procedure. This manager Secret is separate from `registry-pull` in each tenant. In the same shell, verify the original namespace and render the manager with the approved chart:

   ```bash
   manager_namespace() {
     local uid
     uid=$(<"$auth_record/manager.namespace")
     test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace kw-auth-system -o jsonpath='{.metadata.uid}')" = "${uid:?}"
   }
   manager_namespace
   manager_args=(kamiwaza-platform-operator "${CHART_REPOSITORY}/kamiwaza-platform-operator"
     "${chart_version_args[@]}" --namespace kw-auth-system --values operator-values.yaml
     --set-string image.digest="${OPERATOR_IMAGE_DIGEST:?}" --set-json 'image.pullSecrets=["kamiwaza-image-pull"]')
   helm --kube-context "$EXPECTED_CONTEXT" template "${manager_args[@]}" >"$auth_record/manager.yaml"
   yq -o=json 'select(.kind=="Deployment" and .metadata.name=="kamiwaza-platform-operator")' "$auth_record/manager.yaml" |
     jq -se 'select(length==1) | .[0].spec.template.spec | select(any(.imagePullSecrets[]; .name=="kamiwaza-image-pull")) | {imagePullSecrets,images:[.containers[].image]}'
   ```

   Verify the rendered manager digest and pull Secret. Install the same immutable chart and values only after approval:

   ```bash
   manager_namespace
   helm --kube-context "$EXPECTED_CONTEXT" install "${manager_args[@]}" --wait \
     --timeout=10m -o json | jq -er 'select(.info.status=="deployed") | .version' >"$auth_record/revision"
   kubectl --context "$EXPECTED_CONTEXT" -n kw-auth-system rollout status deployment/kamiwaza-platform-operator --timeout=5m
   ```

   On a conflict or unknown outcome, stop. Preserve the partial receipts. Never upgrade an existing release or adopt its namespaces.

2. Create the Secrets and ConfigMaps for the selected variant.

   ```bash
   VARIANT=built-in
   # Choose one of: built-in, oidc, saml, ldap.
   ```

3. Create only the platform. Stop if the name is already in use. Record the UID.

   ```bash
   test "$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace "kw-auth-$VARIANT" -o jsonpath='{.metadata.uid}')" = "$(<"$auth_record/$VARIANT.namespace")"
   kubectl --context "$EXPECTED_CONTEXT" --request-timeout=30s create -f "variants/${VARIANT}/platform.yaml" \
     -o jsonpath='{.metadata.uid}' >"$auth_record/$VARIANT.platform"
   ```

4. For **built-in only**, wait for readiness before creating its Job:

   ```bash
   set -euo pipefail
   kubectl --context "${EXPECTED_CONTEXT:?}" -n kw-auth-built-in wait --for=condition=Ready kamiwazaplatform/kamiwaza --timeout=30m
   job=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=30s create -f variants/built-in/auth-checks.yaml -o json)
   name=$(jq -er .metadata.name <<<"$job")
   uid=$(jq -er .metadata.uid <<<"$job")
   jq -e '{name:.metadata.name,uid:.metadata.uid}' <<<"$job" >"$auth_record/built-in.job.json"
   printf 'Checking built-in Job. Keep %s/built-in.job.json on timeout.\n' "$auth_record"
   kubectl --context "${EXPECTED_CONTEXT:?}" -n kw-auth-built-in wait --for=condition=Complete "job/$name" --timeout=5m
   result=$(timeout -k 5s 30s kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kw-auth-built-in logs "job/$name")
   test "$uid" = "$(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kw-auth-built-in get job "$name" -o jsonpath='{.metadata.uid}')"
   printf '%s\n' "$result"
   ```

   All four check manifests expire after 240 seconds of active time. If the built-in wait fails, inspect the recorded Job and its events in `kw-auth-built-in` before the 600-second cleanup TTL. Verify `name` and `uid` against the creation receipt. Let the TTL remove the finished Job or delete only with the original UID precondition. Do not retry against a same-name replacement.

   For **OIDC, SAML or LDAP only**, do not create a check Job. Wait for the current refusal instead:

   ```bash
   kubectl --context "${EXPECTED_CONTEXT:?}" -n "kw-auth-${VARIANT}" wait kamiwazaplatform/kamiwaza --timeout=10m \
     --for=jsonpath='{.status.capabilities[?(@.name=="identityProvider.enterprise-'"${VARIANT}"'")].reason}'=ProviderIntentUntranslatable
   ```

5. Read provider status, including the observed generation and policy revision:

   ```bash
   kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kw-auth-${VARIANT} get kamiwazaplatform kamiwaza \
     -o jsonpath='{range .status.capabilities[?(@.name=="identityProvider.enterprise-'"${VARIANT}"'")]}{.allowed}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'
   ```

   The built-in variant has no external provider row. Verify the platform Ready condition and the login check Job instead. For external methods, require a current generation before interpreting the result. A pending dependency is not proof of runtime activation.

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
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "kw-auth-${VARIANT}" get kamiwazaplatform/kamiwaza -o jsonpath='{.metadata.uid}{"\n"}'
```

Stop on a mismatch. For built-in only, wait for the generated check Job to expire. Keep the namespace, claims and Secrets. Do not delete the Kustomization.

```bash
uid=$(<"${auth_record:?}/$VARIANT.platform")
jq -n --arg uid "${uid:?}" '{apiVersion:"v1",kind:"DeleteOptions",preconditions:{uid:$uid}}' |
  kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s delete --raw "/apis/platform.kamiwaza.ai/v1alpha1/namespaces/kw-auth-$VARIANT/kamiwazaplatforms/kamiwaza" -f - >/dev/null
kubectl --context "${EXPECTED_CONTEXT:?}" -n "kw-auth-${VARIANT}" wait --for=delete kamiwazaplatform/kamiwaza --timeout=30m
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "kw-auth-${VARIANT}" get pvc,secret -o custom-columns='KIND:kind,NAME:metadata.name,UID:metadata.uid'
```

`RetainData` preserves local identity and authorization state. External providers and trust stores remain administrator-owned. Remove the operator release only after every variant platform is deleted, so each finalizer completes.
