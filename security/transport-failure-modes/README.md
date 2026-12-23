# Failure modes: what the platform says when something it does not own is missing

> [Platform signer enrollment failed and recovered. Administrator-supplied authorities were refused and recovered live, but that mode supplies no workload identity, so a Full platform stays Blocked.](../../VERIFICATION.md#transport-failure-modes)

**Scenario:** read the transport plane's failure surface before you meet it in production. Every dependency the platform does not own — an external PKI, a certificate controller, the signer, an enforcing proxy, a Gateway — has a named outcome, a retry class, and an owner.

**Tags:** #security #transport #failure #fail-closed #reasons

The policy loader rejects two examples and accepts the administrator-supplied policy. None of the three files contains credentials or certificates.

## The two kinds of failure, and why they are not the same

**Terminal** means retrying the same input cannot clear it: rejected material, a denied authorization decision, a policy that refuses what it was asked. The object stays failed and the platform stops asking.

**Transient** means the dependency is unavailable rather than wrong: a refused dial, a timeout, DNS, a 5xx, throttling, a conflict. The object stays in a non-terminal phase with a reason that names the dependency, and backoff is bounded with jitter so a dependency shared by many objects is not hit by a synchronised herd when it recovers.

Getting this backwards is expensive in both directions. A terminal failure retried forever hides a decision somebody has to make; a transient failure marked terminal turns a thirty-second outage into a manual recovery. An X.509 verification failure is terminal. A dial failure to the same endpoint is transient.

**One dependency's outage does not abort the rest of the reconcile.** A later independent step still runs, so a Core API blip does not silently skip provisioning that had nothing to do with it.

## The failure surface, by dependency

| Dependency                                  | When it is missing or wrong                                                     | Reason                                                                                | Class                                               |
| ------------------------------------------- | ------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------- | --------------------------------------------------- |
| external PKI (`AdministratorSupplied`)      | chain unordered, unvalidatable, or a required key absent                        | `SuppliedMaterialInvalid`                                                             | terminal until the material changes                 |
| external PKI                                | inside the expiry warning window                                                | `SuppliedMaterialExpiring`                                                            | advisory before expiry, blocking after              |
| certificate controller (`ControllerIssued`) | certificate intent created and never fulfilled                                  | `IssuerIntentUnfulfilled`                                                             | transient, escalating on a bounded deadline         |
| the isolated signer                         | unreachable, slow, or answering with something unparseable                      | `WorkloadIdentityUnavailable`, `WorkloadIdentityTimeout`, `WorkloadIdentityMalformed` | transient, transient, terminal                      |
| the signer                                  | token, CSR, peer identity, or source policy invalid                             | `WorkloadIdentityRejected`                                                            | terminal until the input changes                    |
| an enforcing proxy                          | unreachable, or its evidence stale                                              | `EgressEnforcementUnavailable`                                                        | transient; a bounded profile stays closed           |
| the Gateway                                 | status absent or stale                                                          | `EdgeListenerUnverified`                                                              | transient                                           |
| the Gateway                                 | a required Extended feature is not advertised, or the bundle is below the floor | `EdgeFeatureUnsupported`                                                              | terminal until the implementation or policy changes |
| the trust distribution                      | not published yet / read failed / read forbidden                                | `EgressTrustPending`, `EgressTrustReadFailed`, `EgressTrustForbidden`                 | transient, transient with jitter, terminal          |

There is no unauthenticated fallback anywhere in that table. Every one of these fails closed.

## Prerequisites

- The shared operator installation from the [quickstart](../../quickstart/platform/), with the platform `kamiwaza` Ready in `kamiwaza-examples`.
- Your operator values file (`operator-values.local.yaml` in the quickstart).
- To apply `administrator-supplied-fragment.yaml` for real: an external PKI that issues a server and a client authority, the Secret `enterprise-transport-authorities` (keys `server-ca.pem` and `client-ca.pem`) in the operator namespace, and an administrator-owned control that protects pod-to-pod traffic in the platform namespace.

## Steps

1. Render the two examples. This checks chart input and output only. It does not invoke the manager policy loader or prove refusal. The [recorded refusals](../../VERIFICATION.md#transport-failure-modes) come from separate offline policy checks.

   ```bash
   export CHART_REPOSITORY=oci://registry.example.com/kamiwaza   # as in the quickstart
   for f in unresolved-authority-refused plaintext-without-exemption-refused; do
     helm template kamiwaza-platform-operator \
       "${CHART_REPOSITORY}/kamiwaza-platform-operator" \
       --namespace kamiwaza-examples-system \
       --values operator-values.local.yaml \
       --values "security/transport-failure-modes/${f}.yaml" \
       --show-only templates/admin-policy.yaml >/dev/null && echo "${f}: renders"
   done
   ```

2. To check refusal independently, use the policy loader for your exact build offline. Require the expected reason from the table. Do not install a refused policy on a shared manager.

3. Only on a disposable installation with the external PKI in place, follow the [chart upgrade procedure](../../lifecycle/operator-upgrade/) with `administrator-supplied-fragment.yaml` and a new revision. The fragment sets `adminPolicy.transport.issuance.platformIssued: null`. This clears the `platformIssued` settings of your base values. If you remove that line and your base values set `platformIssued`, the loader refuses the policy with `IssuanceModeUnsatisfied`. Pass `--set adminPolicy.transport.issuance.platformIssued=null` to get the same result.

   Expect the platform to stay Blocked. This mode validates and publishes the authorities but issues no workload identity, so a hop that requires one is refused (see [live results](#live-results)).

4. After you create, replace or delete the authority Secret, update the platform object, for example with a new annotation value, so that the next reconcile reads it. The operator reads the Secret but does not watch it. Without an update, a blocked platform notices the change within 10 minutes.

## What cannot be shown from a repository

A dependency outage is a runtime condition. Nothing in this directory can make a signer time out or a proxy disappear, and a file claiming to demonstrate one would be a claim rather than a demonstration. What is published here is the half that _is_ checkable without a cluster: the documents the platform refuses at policy load, before anything is written.

The operator tests simulate unavailable, timeout and malformed responses with fakes and interceptors. They do not establish live outage behavior. Verify the dependency transition, reason and recovery on an isolated installation.

## Live results

A disposable Kind installation applied the fragment with lab-only authorities. Each authority Secret change was followed by a platform update, and each outcome appeared within 15 seconds.

| Authority Secret                        | Trust component                                                                          |
| --------------------------------------- | ---------------------------------------------------------------------------------------- |
| absent at install                       | Blocked `SuppliedMaterialInvalid`, naming the namespace and Secret                       |
| a certificate that is not a CA          | Blocked `SuppliedMaterialInvalid`, naming the certificate                                |
| root before its intermediate            | Blocked `SuppliedMaterialInvalid`, naming the order                                      |
| `client-ca.pem` absent                  | Blocked `SuppliedMaterialInvalid`, naming the key                                        |
| a private key in place of a certificate | Blocked `SuppliedMaterialInvalid`; the key bytes do not appear in status                 |
| intermediate expiring inside the window | Ready `SuppliedMaterialExpiring`, naming the authority and the expiry                    |
| valid                                   | Ready `TransportReady`; the trust bundle publishes both chains                           |
| deleted after Ready, then restored      | Blocked with dependants `DependencyBlocked` and running Pods unchanged, then Ready again |

Without a platform update, the change appeared only at the 10-minute blocked-platform backstop, after about six minutes in this run.

The platform did not reach Ready. The relationship store reported `HopUnprotected` and model serving reported `WorkloadIdentityRejected`, because only `PlatformIssued` issues workload identities. The internal Secret contract names an `identitySecretPrefix`, but no workload reads those Secrets. Until the operator adds an identity source for this mode, use it only to validate supplied authorities.

## Files

| File                                                                                 | Purpose                                                                                    |
| ------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------ |
| [administrator-supplied-fragment.yaml](administrator-supplied-fragment.yaml)         | the issuance mode with the largest failure surface, loadable, with its four outcomes named |
| [unresolved-authority-refused.yaml](unresolved-authority-refused.yaml)               | refused on purpose: a destination requires an authority nothing declares                   |
| [plaintext-without-exemption-refused.yaml](plaintext-without-exemption-refused.yaml) | refused on purpose, and refused earlier: a plaintext hop with no exemption                 |

`AdministratorSupplied` is here rather than in the migration directory for one reason: it is the only mode where the platform **renews nothing**, and says so. Expiry becomes your calendar's problem, and the platform's job shrinks to warning you inside `expiryWarningBefore`. An installation that adopts it and does not read that warning has a working cluster until the day it does not.

## Verification

```bash
# The reason and message on the trust component, which is where a terminal
# refusal lands. Under AdministratorSupplied, a missing or invalid authority
# Secret is named here by namespace, name, and key.
kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{range .status.components[?(@.name=="trust")]}{.state}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'

# Advisories: one line per unproven or exempt control, so every open action is
# visible at once rather than one per reconcile in the log.
kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{range .status.advisories[*]}{.capability}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'

# Conditions, which carry the same reasons in condition form.
kubectl -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{range .status.conditions[*]}{.type}{"\t"}{.status}{"\t"}{.reason}{"\n"}{end}'

# Events, for the transitions status does not keep.
kubectl -n kamiwaza-examples get events --field-selector involvedObject.kind=KamiwazaPlatform
```

A blocked platform is a result, not a signal to bypass policy. Correct the dependency, the policy, or the intent the reason names.

## On an installation that has not migrated

Nothing here changes it. None of these reasons can be reported by an installation with no `adminPolicy.transport` section, because none of the planes that produce them are declared. The first of them an installation sees is the one belonging to the plane it just adopted.

## How this example was validated

Each file was rendered with `helm template` of the operator chart on top of the quickstart `operator-values.yaml`. The rendered policy document was loaded with the operator's own loader, `adminpolicy.LoadPolicy`, which applies the Full rules.

| File                                       | Result                                                                                                                                                        |
| ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `administrator-supplied-fragment.yaml`     | accepted. The Core and data reconcilers' own checks (`identityRequest` per Core workload, `validateNativeTransport`) on the loaded policy — no refusal.       |
| `unresolved-authority-refused.yaml`        | **refused on purpose**: `transport.egress.destinations[0].requiredAuthorities[0]: authority "enterprise-root-2028" is not declared (EgressAuthorityMissing)`. |
| `plaintext-without-exemption-refused.yaml` | **refused on purpose**: `transport.internal.hops[0].exemption: plaintext transport requires an exemption (PlaintextDenied)`.                                  |

The chart schema accepts all three files. Both refusals come from the manager's policy rules, which see the whole document at once.

The operator does not publish the AdministratorSupplied Secret contract in `KamiwazaPlatform` status. It builds the contract internally, and the trust component message names a missing Secret. Read the message, not a status field. The [live results](#live-results) came from a separate Kind run.
