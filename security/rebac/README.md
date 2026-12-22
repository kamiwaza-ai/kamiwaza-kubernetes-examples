# Relationship authorization posture

Check that Kamiwaza uses relationship-based authorization with SpiceDB. The platform operator owns deployment and backend configuration. Core owns resource grants and authorization decisions.

**Verification:** All five [workroom checks](../../VERIFICATION.md#rebac) returned 404 before grant, 200 after grant and 404 after revocation. A cross-tenant check kept both workrooms at 404 for the other tenant, even after a cross-tenant invitation was accepted. These checks did not test the producer's full authorization workflow.

## Check the installed posture

Use the platform namespace from the [quickstart](../../operator/quickstart/). The default posture enables ReBAC with no community fallback. To declare it explicitly, add [platform-rebac.yaml](platform-rebac.yaml) to the platform Helm values. Use the [platform change workflow](../../operations/apply-overrides-reinstall/); do not patch the Helm-owned resource directly.

```bash
NS=kamiwaza-examples
kubectl -n "$NS" get kamiwazaplatform kamiwaza \
  -o jsonpath='{.spec.components.identityAndAccess.rebac}{"\n"}'
kubectl -n "$NS" get configmap core-config \
  -o jsonpath='{.data.AUTH_REBAC_ENABLED}{"\n"}{.data.AUTH_REBAC_BACKEND}{"\n"}'
kubectl -n "$NS" rollout status deployment/spicedb --timeout=5m
```

Require `true` and `spicedb`. A Ready backend is not proof of an access decision.

## Tenants

Use the identity provider's approved group and claim mappings. Verify each test subject's tenant claims after sign-in with the administrator's approved tooling. Do not print tokens. Do not infer a Core tenant from a Kubernetes namespace.

On a disposable installation, use the selected release's supported product workflow to grant one test identity access to a test resource. Confirm that identity can read it and a second identity without the grant cannot. Revoke the grant and confirm access is gone. Do not widen access when the expected result is denial.

The grant contract specifies `POST /api/v1/grants/changes/plan`, `POST /api/v1/grants/changes/apply` and `POST /api/v1/grants/changes/remove`. The reviewed Core does not expose these operations.

The individual grant API is not a substitute for producer ownership, a plan or a consistency checkpoint.
