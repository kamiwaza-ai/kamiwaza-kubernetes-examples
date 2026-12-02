# The external edge: what the platform requires, and what it will not claim

**Scenario:** publish platform paths through a Gateway the administrator owns, with the listener certificate the platform issues, and read back what the platform will and will not assert about that edge. The interesting half is the refusals: an edge the platform cannot prove is an edge the platform reports as unproven.

**Tags:** #security #transport #gateway-api #external-edge #mtls

Every value here is an obviously synthetic placeholder. The only host is the placeholder `kamiwaza-examples.example.com`, no certificate body or key appears in any file, and the material the platform issues is referenced by object name.

## The division of labour

North-south transport is expressed only through Gateway API standard kinds. The operator creates no `Gateway`, no mesh object, and no implementation-specific routing or policy object.

| Object                            | Who creates it | Purpose                                                                        |
| --------------------------------- | -------------- | ------------------------------------------------------------------------------ |
| `Gateway`                         | administrator  | terminates public TLS; the platform reads its status and never writes it       |
| listener certificate `Secret`     | platform       | the material `certificateRefs` names                                           |
| `HTTPRoute`, `ReferenceGrant`     | platform       | attaches platform paths, permits cross-namespace references                    |
| `BackendTLSPolicy`                | platform       | requires the gateway to originate TLS to a platform Service                    |
| edge client-authority `ConfigMap` | platform       | the `ca.crt` the Gateway references for frontend client-certificate validation |

In this operator release the listener certificate `Secret` and the edge client-authority `ConfigMap` are contract only: the operator validates the policy fields, but it does not write either object. See [Operator gaps](#operator-gaps-in-this-release).

## Three things the platform refuses to pretend

**It will not assert edge TLS it has not proven.** For every listener it depends on, the proof is `Programmed=True` **and** `ResolvedRefs=True` **and** `Accepted=True`, each at the object's own generation. `Programmed` alone reports that configuration was generated, not that references resolved. Short of that the outcome is `EdgeListenerUnverified`, and no issuer is derived from an assertion that the edge terminated TLS.

**It will not emit an object the implementation would reject.** Scheme redirect and `BackendTLSPolicy` are Extended Gateway API features, so `RequireWhenSupported` emits them only where the feature is attested (`adminPolicy.dependencies.gatewayAPI.attestedFeatures`) or advertised by the GatewayClass, and reports `EdgeFeatureUnsupported` where it is not. In this release only `BackendTLSPolicy` is emitted; the redirect filter is not.

**It will not accept "verify if presented".** Only the mode that requires a valid client certificate is expressible. The insecure fallback mode admits an absent certificate and an invalid certificate alike; a Gateway reporting it produces `EdgeInsecureValidationDetected` and the published contract is treated as unsatisfied.

## The Gateway API floor is a hard gate, not advice

An edge client-certificate requirement needs Gateway API **v1.5.0** or later. Below that bundle the frontend validation fields are _pruned by the API server rather than rejected_, so the Gateway is admitted and enforces nothing while the platform would report success. The platform therefore refuses the requirement at policy load rather than writing a field that will vanish:

```text
edge client certificates require the Gateway API floor:
transport.edge.clientCertificate.mode: mode RequireValid is refused: client
certificates need Gateway API v1.5.0 or later, and the attested range
">=1.4.0 <2.0.0" is not contained in >=1.5.0; no client-certificate field is
written, because a bundle below the floor prunes it silently and the Gateway
would be accepted while enforcing nothing (EdgeFeatureUnsupported)
```

That is the result with the chart default `adminPolicy.dependencies.gatewayAPI.versionConstraint: ">=1.4.0 <2.0.0"`. The fragment states `">=1.5.0 <2.0.0"`, so "we upgraded it" is stated where the platform can read it. State it only when the installed bundle is v1.5.0 or later.

## Files

| File                                                                                         | Purpose                                                                                      |
| -------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------- |
| [transport-policy-fragment.yaml](transport-policy-fragment.yaml)                             | the edge plane of one transport policy: listener, redirect, backend TLS, client certificates |
| [gateway-listener-contract.yaml](gateway-listener-contract.yaml)                             | reference shape for the administrator's Gateway listeners (not for applying as-is)           |
| [edge-client-authority-collision-refused.yaml](edge-client-authority-collision-refused.yaml) | refused on purpose: the edge client authority shares a ConfigMap with the trust bundle       |

The frontend client-certificate stanza lives in [../cac/gateway-frontend-validation.yaml](../cac/gateway-frontend-validation.yaml), with the CAC/PIV origin contract beside it. It is kept out of the listener file here because those fields need v1.5.0 while the listener fields work on every supported bundle, and one manifest that half-applies is worse than two that state their floor.

## Prerequisites

- The shared operator installation from the [quickstart](../../operator/quickstart/), with the platform `kamiwaza` Ready in `kamiwaza-examples` and the domain `kamiwaza-examples.example.com`.
- Your operator values file (`operator-values.local.yaml` in the quickstart).
- Gateway API v1.5.0 or later, with an implementation that serves `BackendTLSPolicy` and HTTP-to-HTTPS scheme redirect.
- An administrator-owned control that protects pod-to-pod traffic in the platform namespace. The fragment carries the minimum Core hops from [../migration/](../migration/).
- The listener certificate Secret `kamiwaza-gateway-tls` in `kamiwaza-examples`, created by the administrator (for example with cert-manager). The operator does not write it in this release.

## Steps

1. **Check the Gateway shape** against your cluster:

   ```bash
   kubectl apply --dry-run=server --validate=strict \
     -f security/external-edge/gateway-listener-contract.yaml
   ```

   Replace `example-gateway-class` with your GatewayClass. The listener Secret name must match `transport.edge.listenerCertificateSecretName`.

2. **Apply the fragment** on top of your operator values, with a new revision:

   ```bash
   export CHART_REPOSITORY=oci://registry.example.com/kamiwaza   # as in the quickstart
   helm upgrade kamiwaza-platform-operator \
     "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
     --namespace kamiwaza-examples-system \
     --values operator-values.local.yaml \
     --values security/external-edge/transport-policy-fragment.yaml \
     --set adminPolicy.revision=examples-edge-r1 \
     --rollback-on-failure --timeout=10m
   ```

   The policy ConfigMap is immutable, so a changed document needs a new revision. Without the `gatewayAPI` attestation in the fragment, the manager refuses `clientCertificate` with `EdgeFeatureUnsupported`.

3. **Publish the edge conformance evidence** if `forwardingMode` is set. Gateway API standardizes no client-certificate header, so certificate identity reaches the origin only through administrator-owned edge behaviour, and the platform credits it only against recorded, revision-bound evidence. The record shape is [../cac/edge-conformance-evidence.example.yaml](../cac/edge-conformance-evidence.example.yaml).

4. **Add the frontend client-certificate validation** to your Gateway from [../cac/gateway-frontend-validation.yaml](../cac/gateway-frontend-validation.yaml). Create its authority ConfigMap yourself until the operator publishes it.

## Verification

```bash
# The three conditions the platform credits, per listener, at the observed generation.
kubectl -n kamiwaza-examples get gateway kamiwaza-gateway \
  -o jsonpath='{range .status.listeners[*]}{.name}{"\t"}{range .conditions[*]}{.type}={.status}{" "}{end}{"\n"}{end}'

# The transport outcome and every advisory attached to it.
kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{range .status.components[*]}{.name}{"\t"}{.state}{"\t"}{.reason}{"\n"}{end}'
kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{range .status.advisories[*]}{.capability}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'

# The standard objects the platform owns at the edge.
kubectl -n kamiwaza-examples get httproute,backendtlspolicy,referencegrant
```

Expect one `BackendTLSPolicy` per published backend, and every listener with `Accepted=True ResolvedRefs=True Programmed=True`.

## Failure reasons

| Reason                           | Trigger                                                                            | Retry class                                             |
| -------------------------------- | ---------------------------------------------------------------------------------- | ------------------------------------------------------- |
| `EdgeListenerUnverified`         | listener status absent or stale                                                    | transient                                               |
| `EdgeFeatureUnsupported`         | a required Gateway API feature is not advertised, or the bundle is below the floor | terminal until the implementation or the policy changes |
| `EdgeInsecureValidationDetected` | the Gateway reports insecure frontend validation                                   | terminal until the Gateway changes                      |

## Operator gaps in this release

The operator accepts these policy fields and validates them, but no component acts on them yet:

- `edge.httpsRedirect`: `routing.SchemeRedirect()` exists and nothing calls it, so the platform HTTPRoutes carry no redirect filter.
- `edge.listenerCertificate: PlatformIssued` and `listenerCertificateSecretName`: the operator issues no listener Secret. Create it yourself.
- `edge.clientCertificate`: the operator publishes no edge client-authority ConfigMap and writes no frontend validation. Apply it to your own Gateway from the CAC example.

`edge.backendTLS` and the Gateway API attestation are enforced.

## On an installation that has not migrated

Nothing here changes it. With no `adminPolicy.transport` section the platform reports no hop plane and publishes no edge objects for this contract — exactly what it did before. To adopt the edge, apply the fragment with a new revision. To reverse it, apply your previous values with a new revision.

## How this example was validated

The two policy files were rendered with `helm template` of the operator chart on top of the quickstart `operator-values.yaml`. The rendered policy document was loaded with the operator's own loader, `adminpolicy.LoadPolicy`, which applies the Full rules.

| File                                           | Result                                                                                                                                                                                                                                             |
| ---------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `transport-policy-fragment.yaml`               | accepted with `>=1.5.0 <2.0.0` attested, and refused with `EdgeFeatureUnsupported` at the chart default `>=1.4.0 <2.0.0`. The Core and data reconcilers' own checks (`identityRequest` per Core workload, `validateNativeTransport`) — no refusal. |
| `edge-client-authority-collision-refused.yaml` | **refused on purpose**: `the edge client authority set must not share ConfigMap "kamiwaza-trust-bundle" with the server trust bundle` (`EdgeInsecureValidationDetected`).                                                                          |
| `gateway-listener-contract.yaml`               | `kubectl apply --dry-run=server --validate=strict` against a cluster with Gateway API v1.6 standard-channel CRDs — accepted.                                                                                                                       |

`../cac/gateway-frontend-validation.yaml` was accepted by the same server dry run. On Gateway API v1.4 the API server drops or refuses `spec.tls`, which is why the floor exists.
