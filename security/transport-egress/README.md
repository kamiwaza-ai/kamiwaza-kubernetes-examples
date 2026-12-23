# Egress: closed by default, opened by named destination classes

> [Policy validation passed offline. Network enforcement remains untested.](../../VERIFICATION.md#egress-classes)

**Scenario:** let the platform reach the outside world without giving any workload an open path. Egress starts closed, opens one named destination class at a time, and enforces each class differently depending on who dials it.

**Tags:** #security #transport #egress #mtls #oauth #enforcing-proxy

Every host in this directory is under `example.invalid`, which RFC 6761 guarantees cannot resolve. No credential, certificate body, private host, or working proxy endpoint appears anywhere: credentials are exact-name Secret references the administrator creates, and authorities are referenced as objects.

## The shape

Administrator policy declares destination classes in the operator Helm values, under `adminPolicy.transport.egress`. An extension (`Extension` or `KamiwazaExtension`) selects a class **by name** in `spec.networking.destinationClassRefs` and defines no host, credential, proxy, or exception of its own. No selected class means no external allowance. Model serving does not select classes per `ModelDeployment`: the platform's own model clients use the approved `ModelArtifactRegistry` and `ModelProvider` classes, and served model runtimes reach the outside only through the approved enforcing proxy.

Four networks are denied in every profile and no policy can shorten the list: loopback, link-local, cloud metadata, and unapproved private ranges.

## `enforcementMode` follows who dials

This is the field to read first, and it is not a preference.

| Mode                        | For                                                | What enforces the destination                                                                                                                                        |
| --------------------------- | -------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `PolicyAwareDialer`         | a client the platform builds                       | the platform's resolver and dialer validate name, port, every resolved address, every redirect, and DNS re-resolution before connecting or loading a credential      |
| `PolicyAwareDialerViaProxy` | a platform client that must egress through a proxy | the same dialer, through the named proxy                                                                                                                             |
| `EnforcingProxy`            | an arbitrary model or extension image              | an administrator-owned proxy whose protected evidence proves it enforces destination policy, while the image's own direct external egress is denied by NetworkPolicy |

The arbitrary-image classes are `ExtensionExternalAPI` and `PackageRepository`. Giving either a policy-aware dialer is refused: the dialer is code inside the platform's own clients, and it cannot be given to an image the platform did not build. Declaring it anyway would publish an enforcement nobody performs, which is worse than none because status would report the destination as bounded.

## Client authentication is a separate axis from transport

One closed typed union covers internal hops and egress destinations alike: `None`, `MutualTLS`, `WorkloadIdentityX509`, `OAuth2ClientCredentials`, `CertificateBoundOAuth`, `WorkloadIdentityJWT`. Exactly one variant block is permitted, and fields from any other variant are rejected.

Three rules bite in practice:

- **A client identity belongs to exactly one destination class.** Sharing it makes one far side's compromise a credential for the other, and makes rotating one destination's identity a rotation of the other whether it was ready or not.
- **`maxConnectionAge` may not exceed the credential's lifetime.** A connection older than the certificate presented in its handshake is an authenticated session whose authentication has expired. The bound is the certificate's, not a token's: a token is re-fetched inside a live connection.
- **Credentials load after the destination is verified**, never before, and never appear in a container argument or a log line.

## Files

| File                                                                       | Purpose                                                                                    |
| -------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------ |
| [transport-policy-fragment.yaml](transport-policy-fragment.yaml)           | five destination classes, one client identity, one enforcing proxy, the denied network set |
| [shared-client-identity-refused.yaml](shared-client-identity-refused.yaml) | refused on purpose: one client identity bound to two destination classes                   |
| [arbitrary-image-dialer-refused.yaml](arbitrary-image-dialer-refused.yaml) | refused on purpose: a policy-aware dialer declared for an arbitrary image                  |

## Prerequisites

- The shared operator installation from the [quickstart](../../quickstart/platform/), with the platform `kamiwaza` Ready in `kamiwaza-examples`.
- Your operator values file (`operator-values.local.yaml` in the quickstart).
- To apply the fragment for real: the ConfigMap `enterprise-trust` with the two public roots, the Secrets the fragment names, a reachable corporate proxy with its protected evidence, and an administrator-owned control that protects pod-to-pod traffic in the platform namespace (the fragment carries the minimum Core hops from [../transport-adoption/](../transport-adoption/)). Replace every `example.invalid` host with a real one.

## Steps

1. **Declare the authorities first.** Every `requiredAuthorities` entry has to name an authority the policy declares, or the manager refuses the whole policy with `EgressAuthorityMissing`. Anchors union, so a far side mid-rotation can be covered by two entries at once.

2. **Merge the approved changes** into the current installation. The fragment is a reference, not an upgrade input. Record the installed revision and exact chart. Prepare a private site overlay containing the new revision, approved egress entries and required trust additions only. Helm replaces lists. Preserve every existing authority, target namespace, hop and unrelated class. Keep the installed issuer, scope, pins and pull credentials unchanged. Review the effective difference and stop on drift or conflicting entries.

   ```bash
   set -euo pipefail
   # Use the original quickstart manager.json and independently approved current revision.
   ns=kamiwaza-examples-system
   operator=kamiwaza-platform-operator
   admin=(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n "$ns")
   ns_uid=$("${admin[@]}" get namespace "$ns" -o jsonpath='{.metadata.uid}')
   uid=$("${admin[@]}" get deployment "$operator" -o jsonpath='{.metadata.uid}')
   jq -e --arg c "$EXPECTED_CONTEXT" --arg n "$ns" --arg r "$operator" --arg ns "${ns_uid:?}" --arg uid "${uid:?}" '
     .context==$c and .namespace==$n and .release==$r and .namespaceUID==$ns and .deploymentUID==$uid' "${MANAGER_RECORD:?}"
   helm --kube-context "$EXPECTED_CONTEXT" -n "$ns" history "$operator" --max 1 -o json |
     jq -e --arg v "${MANAGER_REVISION:?}" 'length==1 and .[0].status=="deployed" and (.[0].revision|tostring)==$v'
   helm --kube-context "$EXPECTED_CONTEXT" upgrade kamiwaza-platform-operator "${OPERATOR_CHART:?Set the exact installed chart path}" \
     --namespace kamiwaza-examples-system --reuse-values \
     --values "${EGRESS_VALUES:?Set the reviewed site overlay path}" \
     --rollback-on-failure --timeout=10m
   ```

   The chart renders both refused files without complaint. The manager refuses them when it loads the policy; see [../transport-failure-modes/](../transport-failure-modes/) for how to observe a refusal.

3. **Select classes from workload intent.** An extension names the classes it needs in `spec.networking.destinationClassRefs`, with `spec.networking.networkPolicy.enabled: true`. It cannot add a host, and it cannot widen a class it selects. The API server refuses `destinationClassRefs` without the network policy.

4. **Prove the proxy** if any class uses `EnforcingProxy` or `PolicyAwareDialerViaProxy`. The proxy's `evidenceRef` is protected evidence that it enforces destination policy itself; a proxy that only forwards is not enforcement. Absent or stale evidence reports `EgressEnforcementUnavailable`, and egress stays closed rather than falling back to direct egress.

## Verification

```bash
# Component state and advisories. Exact host and port matrices and proxy
# endpoints are deliberately absent here -- they stay in administrator policy
# and in protected evidence.
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{range .status.components[?(@.name=="trust")]}{.state}{"\t"}{.reason}{"\n"}{end}{range .status.advisories[*]}{.capability}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'

# The destination matrix the operator publishes in its own namespace, as a
# digest. Read the keys and the digest only.
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n kamiwaza-examples-system get configmap \
  kamiwaza-kamiwaza-examples-kamiwaza-egress-matrix -o jsonpath='{.data.matrix-digest}{"\n"}'


# An extension's own transport condition, which is where a selected class that
# cannot be satisfied surfaces.
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n kamiwaza-examples get extensions.extensions.kamiwaza.io,kamiwazaextensions.extensions.kamiwaza.io -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{range .status.conditions[?(@.type=="TransportReady")]}{.status}{"\t"}{.reason}{"\t"}{.message}{end}{"\n"}{end}'

# The floor that keeps an arbitrary image off the internet. Its egress rules
# should reach the approved proxy and nothing else.
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n kamiwaza-examples get networkpolicy
```

## Failure reasons

| Reason                         | Trigger                                                                    | Retry class                                   |
| ------------------------------ | -------------------------------------------------------------------------- | --------------------------------------------- |
| `DestinationUndeclared`        | the workload selected no approved class                                    | terminal until intent changes                 |
| `DestinationDenied`            | host, port, redirect, resolved address, or DNS rebind violates the class   | terminal for that request                     |
| `EgressAuthorityMissing`       | a class requires an authority the policy does not declare                  | terminal until policy changes                 |
| `EgressAuthorityInvalid`       | malformed material, or no valid anchor                                     | terminal until the source changes             |
| `EgressEnforcementUnavailable` | the dialer or the enforcing proxy is unreachable, or its evidence is stale | transient; egress stays closed                |
| `EgressTrustPending`           | the distribution or its cross-namespace copy is not published yet          | transient with bounded backoff                |
| `EgressTrustReadFailed`        | API timeout or throttling                                                  | transient with exponential backoff and jitter |
| `EgressTrustForbidden`         | the exact-name read or publication was denied by RBAC                      | terminal until installation policy changes    |
| `PlaintextDenied`              | a plaintext or private destination has no allowed exception                | terminal until policy changes                 |

## On an installation that has not migrated

Nothing here changes it. With no `adminPolicy.transport.egress` section the installation keeps whatever outbound behaviour it has today; this contract replaces an unrestricted allowance rather than tightening one silently, so the tightening only happens when the section is applied. The first symptom of adopting it is a workload reporting `DestinationUndeclared` — which is the contract working, and is fixed by naming the class that workload needs.

## How this example was validated

Each file was rendered with `helm template` of the operator chart on top of the quickstart `operator-values.yaml`. The rendered policy document was loaded with the operator's own loader, `adminpolicy.LoadPolicy`, which applies the Full rules.

| File                                  | Result                                                                                                                                                                                       |
| ------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `transport-policy-fragment.yaml`      | accepted. The Core and data reconcilers' own checks (`identityRequest` per Core workload, `validateNativeTransport`) on the loaded policy — no refusal.                                      |
| `shared-client-identity-refused.yaml` | **refused on purpose**: `client identity "shared-egress" is already bound to destination class "enterprise-directory"` (`ClientIdentityInvalid`).                                            |
| `arbitrary-image-dialer-refused.yaml` | **refused on purpose**: `destination kind PackageRepository is dialled by an arbitrary image, which requires EnforcingProxy rather than PolicyAwareDialer` (`EgressEnforcementUnavailable`). |

The manager also refuses a `ModelProvider` class that names a `clientIdentityRef`: `model provider credentials must not inherit a class-wide client certificate` (`ClientIdentityInvalid`). That is why `inference-provider` names none.
