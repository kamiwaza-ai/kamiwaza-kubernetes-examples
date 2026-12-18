# Rotation and drain: how a certificate change costs a restart, or does not

> [A corrected manager completed key replacement and both listeners rejected the old CA. Drain remains unmeasured.](../../VERIFICATION.md#rotation-and-drain)

**Scenario:** rotate a platform authority without dropping a request, and know before you start which workloads restart, which reload in place, and which drain their connections. The cost is a property of the consuming workload, not of the platform, so the platform publishes the matrix rather than assuming.

**Tags:** #security #transport #rotation #drain #reload-class

## Three reload classes, one downgrade

| Class              | Meaning                                                                 | Requirement                                                                                                                                                 |
| ------------------ | ----------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `Reload`           | the process re-reads its certificate and trust files without restarting | must be **proven** in conformance, by rotating material and observing a successful handshake with no restart                                                |
| `Rollout`          | the process reads material at start                                     | roll the workload when its trust digest or required identity generation changes                                                                             |
| `ConnectionScoped` | established connections keep the material they were established with    | the consumer enforces a maximum connection age no greater than the remaining credential lifetime, and drains or reauthenticates before expiry or revocation |

The downgrade is the whole reason the classes are declared rather than inferred: **an unproven `Reload` claim is treated as `Rollout`**, and so is an unrecognised or absent one. A class the platform cannot enforce would otherwise leave a process running on retired material. Verified against the platform's own function:

```text
Reload declared, proven      -> Reload
Reload declared, unproven    -> Rollout
SomethingElse declared       -> Rollout
```

Projected volumes are never mounted with a `subPath`, because a `subPath` mount is not refreshed when its source changes — a detail that silently converts every `Reload` consumer into one serving expired material.

## The drain arithmetic, computed rather than described

Two numbers bound a connection-scoped consumer: the connection age its policy declares, and the credential's **remaining** lifetime. The enforced ceiling is the smaller of the two, and the drain window is one ceiling long. Recomputed here from the functions that enforce it:

| Class              | Declared age | Remaining credential life | Enforced maximum age | Drain grace |
| ------------------ | ------------ | ------------------------- | -------------------- | ----------- |
| `ConnectionScoped` | 30m          | 1h30m                     | 30m                  | 30m         |
| `ConnectionScoped` | 30m          | 10m                       | **10m**              | 10m         |
| `ConnectionScoped` | unset        | 1h30m                     | 1h30m                | 1h30m       |
| `ConnectionScoped` | 30m          | expired                   | 0                    | 0           |
| `Rollout`          | 30m          | 1h30m                     | 0 (not applicable)   | 0           |

Read the second row: a certificate near expiry shortens the connections it authenticated, not the other way round. Read the fourth: when the credential has expired or its deadline cannot be observed, nothing is held and whatever remains drains now. A declared grace shorter than the window is honoured; a longer one is clamped, because a grace beyond the window would keep a request running on an expired credential, and a zero grace would cut off a request that could still have finished inside the credential's remaining life.

Policy has to agree with itself for any of this to hold, which is why a connection age longer than its client identity's validity is refused at policy load rather than at handshake time.

## Rotation is a protocol, selected by one field

**`RenewCertificate`** reissues the authority certificate over the existing key. Existing leaves still verify, so: publish the new authority certificate, republish the distribution, roll the `Rollout`-class consumers. **One rollout.**

**`ReplaceKey`** means a new authority key, so every leaf must be reissued and the old anchor must stay trusted until that is done. Three phases, and the order is not optional:

1. **Trust the new anchor.** The distribution carries the retiring and the replacement anchor at once, and consumers roll or reload until every one of them trusts both. The platform's own client identity is not rotated in this phase, so the operator cannot lock itself out of the workloads it manages.
2. **Issue under the new key.** Leaves are reissued and consumers pick them up.
3. **Drop the retired anchor.** Only after every consumer is _observed_ on the new generation.

The operator checks the observed rollout of each consumer before promoting the issuer and again before retiring the old anchor. A manager restart resumes from the recorded generation. `AuthorityAnchorRetentionRequired` identifies consumers that still need to roll. Elapsed time is not proof of adoption.

**Rotation is not revocation.** A certificate issued under the retiring client authority stays valid until it expires or until phase 3 drops the anchor. Where revocation is actually required it is an authority-side action _plus_ phase 3.

Automatic renewal, manual rotation, and the rollouts they cause are all confined to the platform's `spec.certificates.maintenanceWindows` when set. A window shorter than the reconcile interval slips the work to the next window rather than skipping it.

## Files

| File                                                             | Purpose                                                                                        |
| ---------------------------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| [transport-policy-fragment.yaml](transport-policy-fragment.yaml) | rotation policy, short-lived workload identity, and connection ages that fit their credentials |
| [rotate-authority-request.yaml](rotate-authority-request.yaml)   | a merge patch requesting one manual rotation of one authority role                             |
| [connection-age-refused.yaml](connection-age-refused.yaml)       | refused on purpose: a 4000h connection age against a 2160h certificate                         |

## Prerequisites

- A dedicated disposable operator installation from the [quickstart](../../operator/quickstart/), with the platform `kamiwaza` Ready in `kamiwaza-examples` and the domain `kamiwaza-examples.example.com`. Replace both in the fragment with your values.
- Your operator values file (`operator-values.local.yaml` in the quickstart).
- An administrator-owned control that protects pod-to-pod traffic in the platform namespace, such as a service mesh. The fragment declares the Ray internal hop as `MeshDelegated` and `AdminAttested`; see [../migration/](../migration/#why-stage-1-is-more-than-one-field).

## Applying the policy

Use the fragment only on a dedicated PlatformIssued test manager. Record the installed revision and reconcile the proposed rotation settings with its full values. Preserve issuance, existing trust targets, authorities and image pins. Set a new policy revision. Review the rendered changes against the installation record. Stop on any unrelated change or intervening upgrade.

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
helm --kube-context "$EXPECTED_CONTEXT" upgrade kamiwaza-platform-operator "${OPERATOR_CHART:?Set the installed chart path}" \
  --namespace kamiwaza-examples-system --reuse-values \
  --values "${ROTATION_VALUES:?Set the reviewed rotation overlay}" \
  --rollback-on-failure --timeout=10m
helm --kube-context "$EXPECTED_CONTEXT" test kamiwaza --namespace kamiwaza-examples --timeout 35m
```

The chart renders `connection-age-refused.yaml` without complaint, because the refusal is a cross-reference rule in the manager, not a schema rule. The new manager Pod refuses the policy when it starts and logs the reason, the running manager keeps the previous policy, and `--rollback-on-failure` restores the previous release.

## Requesting a rotation

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n kamiwaza-examples patch kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  --type merge --patch-file security/rotation-drain/rotate-authority-request.yaml
```

`transport.kamiwaza.ai/rotate-authority` is `Server` or `Client` — two roles, never one, so a leaked client-authority key cannot mint a server identity and revoking client trust does not invalidate every server certificate. `transport.kamiwaza.ai/rotate-operation` is `RenewCertificate` or `ReplaceKey`.

The request is carried out once. The ledger ConfigMap `kamiwaza-<namespace>-<platform>-authority-generations` in the operator namespace records which request was honoured. An annotation left in place does not rotate again on the next reconcile. To ask for the same operation again, remove the annotation and set it once more:

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n kamiwaza-examples annotate kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  transport.kamiwaza.ai/rotate-authority- transport.kamiwaza.ai/rotate-operation-
```

Outside the platform's `spec.certificates.maintenanceWindows`, the operator defers the request and reports the deferral; it does not skip it. The platform owns its windows. To confine rotation to Saturday 02:00 UTC, set one before the request:

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n kamiwaza-examples patch kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  --type merge --patch '{"spec":{"certificates":{"maintenanceWindows":["0 2 * * 6"]}}}'
```

## Verification

Record the original public CA before replacement. During overlap, verify the actual API and compute listeners against the published bundle using their certificate DNS names. After retirement, open fresh TLS connections to each listener. Require success with the new CA alone and certificate verification failure with the retired CA alone. A connection timeout is not evidence of rejection. Check signer rollout and new enrollment separately from `TransportReady`.

Start authenticated traffic before the request. Continue through retirement and the final Ready check. Record request times, response codes, latency and the longest sampling gap. Verify each response body. Count timeouts and errors without retrying them away.

Watch the authority ledger and consumer Pods during the same interval. Record the Pod UID, `transport.kamiwaza.ai/authority-generations`, readiness, deletion timestamp and final deletion event. Keep the event times from one clock.

Check when the last replica with an old leaf stopped serving. Report final Pod deletion separately. A terminating Pod can remain visible after it stops receiving new connections. Do not infer either time from Deployment availability alone.

For `ConnectionScoped`, keep a connection open across the change. Record when that connection drains or reauthenticates. A fresh handshake does not test this. If no workload declares this class, report the drain as untested.

```bash
# The reload class and, for a connection-scoped consumer, the enforced ceiling.
# Both are annotations on the pod template, so they are readable per workload
# rather than aggregated into one number.
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n kamiwaza-examples get deployment -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.spec.template.metadata.annotations.transport\.kamiwaza\.ai/reload-class}{"\t"}{.spec.template.metadata.annotations.transport\.kamiwaza\.ai/max-connection-age}{"\n"}{end}'

# Rotation phase and what phase 3 is waiting for. The trust component carries
# AuthorityRotationPhase or AuthorityAnchorRetentionRequired while a rotation
# runs, and TransportReady when none is in progress.
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n kamiwaza-examples get kamiwazaplatforms.platform.kamiwaza.ai kamiwaza \
  -o jsonpath='{range .status.components[?(@.name=="trust")]}{.state}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}'

# The ledger keys. Read the key names only; do not print the values.
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n kamiwaza-examples-system get configmap \
  kamiwaza-kamiwaza-examples-kamiwaza-authority-generations -o jsonpath='{.data}' | jq -r 'keys[]'

# Record the distribution digest. Issuer promotion can change identity
# generations while the overlap bundle stays the same.
kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n kamiwaza-examples get configmap kamiwaza-trust-bundle \
  -o jsonpath='{.metadata.labels.transport\.kamiwaza\.ai/bundle-digest}{"\t"}{.metadata.annotations.transport\.kamiwaza\.ai/policy-revision}{"\n"}'
```

## Failure reasons

| Reason                             | Trigger                                                          | Retry class                     |
| ---------------------------------- | ---------------------------------------------------------------- | ------------------------------- |
| `AuthorityRotationPhase`           | a rotation phase is in progress; carries the phase               | transient                       |
| `AuthorityAnchorRetentionRequired` | issuer promotion or anchor retirement waits for consumer rollout | transient                       |
| `ReloadUnproven`                   | an in-place reload claim has no conformance evidence             | advisory; treated as `Rollout`  |
| `ClientIdentityPending`            | a referenced identity is validly requested but not issued yet    | transient                       |
| `ClientIdentityInvalid`            | material malformed, expired, revoked, or policy-incompatible     | terminal until material changes |
| `SuppliedMaterialExpiring`         | unrenewable administrator material inside its warning window     | advisory, blocking after expiry |

## On an installation that has not migrated

Nothing here changes it. With no `adminPolicy.transport` section there are no platform authorities to rotate, no reload classes published, and no drain bounds enforced; the annotations the verification commands read are simply absent. Under `AdministratorSupplied` the same three phases apply but the administrator performs them, and the platform reports which phase it observes rather than driving one.

## How this example was validated

| File                             | Validated with                                                                                                                                                                                                                                                                                                           |
| -------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `transport-policy-fragment.yaml` | `helm template` of the operator chart on top of the quickstart values, then the operator's loader `adminpolicy.LoadPolicy` on the rendered policy (Full rules) — accepted. The Core and data reconcilers' own checks (`identityRequest` per Core workload, `validateNativeTransport`) on the loaded policy — no refusal. |
| `connection-age-refused.yaml`    | Same render and loader — **refused on purpose**: `connection age 4000h exceeds the 2160h lifetime of client identity "core-client"` (`ClientIdentityInvalid`).                                                                                                                                                           |
| `rotate-authority-request.yaml`  | `kubectl apply --dry-run=server --validate=strict` of the request merged into a complete platform object — accepted.                                                                                                                                                                                                     |

Every number in the drain table above was recomputed from `trust.MaximumConnectionAge`, `trust.BoundedDrainGrace`, and `trust.EffectiveReloadClass` rather than transcribed, and the reload-class rows are that function's own output.
