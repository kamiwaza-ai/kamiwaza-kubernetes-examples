# Cross-Kamiwaza federation

> See [verification status](../../VERIFICATION.md) for observed results and unverified steps.

## Purpose

Declare two independent Kamiwaza installations that trust each other without merging trust domains or transferring resource authority. Each installation accepts its own one-way `FederationLink`. Mutual trust needs both links.

## Contract status

This scenario is a proposed contract. The current operator does not support it:

- The operator serves no `FederationLink` kind. The compatibility matrix lists `FederationLink` as `Proposed` with reason `LifecycleGateIncomplete`.
- The operator chart rejects `adminPolicy.federation`: `additional properties 'federation' not allowed`.
- ADR-0062 removed the governed protocol plane. The earlier version of this scenario sent remote requests through that plane. No operator or Core path now forwards a request to a remote installation. This scenario therefore checks link trust and identity only.

You can render each side now. A server-side apply fails until the API, CEL rules, status contract, chart values, and controller exist. The proposed group is `federation.kamiwaza.ai`, which follows ADR-0065.

## Design

- SPIFFE federation is one-way. Each side names the foreign trust domain, the bundle endpoint, and the endpoint profile. Bundles stay distinct. Mutual authentication needs two acceptances, not a shared root.
- The operator owns local trust projection and observed status. Core authorization owns model, agent, and tool grants.
- The remote endpoint is the remote Core API, `core-api` in namespace `kamiwaza`, through the remote Gateway. The local side accepts only the exact remote `core-api` SPIFFE identity.

References:

- <https://github.com/spiffe/spiffe/blob/main/standards/SPIFFE_Federation.md>
- <https://gateway-api.sigs.k8s.io/>

## Boundaries

- A `FederationLink` holds only desired state and an administrator profile reference.
- The administrator profile binds the remote cluster ID, destination class, trust domain, bundle endpoint, bundle destination class, and exact accepted identities. Each destination class owns its reviewed host and port.
- Remote membership grants no resource access.
- Bundle refresh uses the last verified bundle for at most `maximumBundleStaleness`. New remote authentication fails after that time.
- Suspension and deletion remove local acceptance only. They never delete remote objects or the reciprocal link.

## Files

| Side | Administrator policy              | Tenant entry point                |
| ---- | --------------------------------- | --------------------------------- |
| east | `admin/east-policy-fragment.yaml` | `cluster-east/kustomization.yaml` |
| west | `admin/west-policy-fragment.yaml` | `cluster-west/kustomization.yaml` |

Each side uses the platform from its own [operator quickstart](../../operator/quickstart/) in namespace `kamiwaza`. Use two kubeconfig contexts. Never apply both sides to one cluster.

## Render now

```bash
kubectl kustomize cluster-east
kubectl kustomize cluster-west
```

The `adminPolicy.transport.egress` part of each fragment is valid now. The `adminPolicy.federation` part is not.

## Steps after operator support exists

1. Record each operator release revision.
2. Merge each policy fragment into its side's operator release with `helm upgrade --reuse-values`. This step changes the shared install. Union `transport.egress.destinations` with the existing entries.
3. Apply and verify each side:

   ```bash
   kubectl --context kamiwaza-east apply --server-side --field-manager=platform-operator-user -k cluster-east
   kubectl --context kamiwaza-west apply --server-side --field-manager=platform-operator-user -k cluster-west
   kubectl --context kamiwaza-east -n kamiwaza wait --for=condition=Ready federationlink/west --timeout=10m
   kubectl --context kamiwaza-west -n kamiwaza wait --for=condition=Ready federationlink/east --timeout=10m
   kubectl --context kamiwaza-east -n kamiwaza logs job/federation-check
   kubectl --context kamiwaza-west -n kamiwaza logs job/federation-check
   ```

Expected: each link reports `TrustBundleReady`, `RemoteIdentityVerified`, `TransportReady`, and `Ready` for the observed generation. Status shows the remote cluster ID and trust domain, and never shows credentials.

## Failure exercises

1. Block one bundle endpoint. Status becomes degraded. New remote authentication fails after `15m`.
2. Restore the endpoint. Bundle refresh recovers without edits to either link.
3. Set east `spec.state` to `Suspended`. East stops accepting west. West keeps its independent link.
4. Set `Active` again. Reconciliation reuses the same profile.
5. Rotate a foreign bundle with an overlap window. Both generations work during the overlap. The retired key fails after the overlap.

## Cleanup

```bash
kubectl --context kamiwaza-east delete -k cluster-east
kubectl --context kamiwaza-west delete -k cluster-west
helm --kube-context kamiwaza-east rollback kamiwaza-platform-operator <east-revision> -n kamiwaza-system
helm --kube-context kamiwaza-west rollback kamiwaza-platform-operator <west-revision> -n kamiwaza-system
```
