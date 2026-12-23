# Custom CA trust on an operator-managed platform

Add an approved server CA for a declared destination. The administrator owns the source CA. The operator builds and distributes the trust bundle. Do not edit that generated bundle or patch application Pods.

**Verification:** A policy-aware consumer, the operator's OIDC discovery client, was rejected without the site CA, connected after it was added, and was rejected again when the site CA changed until the new CA replaced the old one. See [Custom TLS trust verification](../../VERIFICATION.md#custom-tls-trust).

## 1. Publish the approved CA

Check the CA fingerprint through an independent channel. Install only its public certificate. Never place the CA private key in this ConfigMap.

```bash
kubectl -n kamiwaza-examples-system create configmap organization-server-ca \
  --from-file=ca.crt="${ORG_CA_FILE:?Set the reviewed server CA file}"
```

## 2. Reference it in administrator policy

Add the authority to `operator-values.local.yaml`. Preserve existing authority and namespace entries. If the install already sets `transport.issuance`, keep its approved mode and settings.

```yaml
rbac:
  transportManager:
    enabled: true
adminPolicy:
  revision: examples-custom-ca-r1
  transport:
    issuance:
      mode: PlatformIssued
    trust:
      additionalAuthorities:
        - name: organization-server-ca
          configMapRef:
            name: organization-server-ca
            key: ca.crt
```

For a policy-aware caller, reference `organization-server-ca` in the destination's `requiredAuthorities`. For an arbitrary extension or model image, use an [enforcing proxy](../transport-egress/) and its approved trust and evidence. Adding a CA does not grant network access or disable TLS verification.

Apply the updated policy with the [operator release workflow](../../lifecycle/configuration-changes/). Keep the same reviewed chart and image pins when only the policy changes.

## 3. Verify from the approved consumer

Check `status.components` on the platform and the current consumer conditions. Compare the published bundle and approved certificate fingerprints. From the intended workload, perform a real request to the declared hostname. Verify the same request fails on a disposable policy revision without that trust and succeeds after you restore it. Do not use `curl -k` or an unverified endpoint as proof.

For a brokered OIDC provider, the consumer is the operator itself. Without the authority, the provider capability reports `IdentityProviderRejected` with the message `server certificate is not trusted by the platform trust distribution`. The operator reads the authority ConfigMap on its periodic reconcile, not on change. Allow about five minutes after you replace the CA in it before you expect the bundle and the consumer to change.

To change the site CA, replace the certificate in the same ConfigMap. The platform removes the old CA from the bundle, so a server that still presents a certificate from the old CA is rejected. During a planned change, put both CA certificates in the ConfigMap until every server presents the new one. Each change to the bundle restarts the Core workloads that mount it, so expect `Ready=False` for a few minutes after each step.

Use [external edge TLS](../external-edge/) for public listener certificates and client mTLS. The two trust directions have separate authorities.

For an extension, declare the destination in [egress policy](../transport-egress/). Do not patch application images, mutate running Pods, or disable certificate verification to work around a missing authority.
