# Tomo shared-workroom isolation

> [Private isolation, same-tenant shared chat and cross-tenant denial passed in a Kind lab.](../../VERIFICATION.md#tomo-workrooms)

Deploy the real Tomo application from the Kamiwaza application catalog, then prove that two tenants share the main platform and its published models without sharing private agents, conversations, files, or credentials.

**Tags:** #multi-tenancy #tomo #rebac #workrooms #models

The current catalog identifier is `kaizen`; the displayed product name may be Tomo or Kaizen depending on the selected Kamiwaza release. Always use the template and image digests shipped with that release.

## Architecture

- One `KamiwazaPlatform` provides authentication, ReBAC, and shared platform capabilities.
- Core-created `ModelDeployment` resources publish serving inventory. The operator reconciles them.
- A Tomo deployed in the Global workroom serves private use. Workroom collaboration uses a Tomo deployed inside that workroom: a Global deployment refuses model turns for a session bound to another workroom.
- Tenant identity comes from authenticated `tenant_id` and `tenant` claims.
- Workroom membership controls shared Tomo resources inside a tenant.
- Kubernetes contains the Core-created extension and `ModelDeployment` resources. Users do not manage generated children directly.

## Prerequisites

1. A Ready platform with ReBAC enabled and community fallback disabled. Require the approved identity configuration already in force and verify the [tenant claims](#2-verify-tenant-claims-before-deploying-tomo). Do not install a second manager. The authentication variant lab requires a separate cluster.
2. At least one Ready model listed in the selected Core build and authorized for the test users. Prefer an administrator-deployed model. For a declarative model, verify both Core inventory and a permitted inference request. The quickstart does not deploy a model. The model's context window must exceed 8,192 tokens: Tomo's own prompt uses about 8,100, so an 8k model fails every turn.
3. Tomo present in the application catalog for the selected release.
4. Administrator policy that trusts the catalog template for member inference. Without it, every Tomo turn is refused:

   ```yaml
   adminPolicy:
     interactiveInferenceTemplates: [kaizen]
   ```

   The platform trusts only a deployment that a Kamiwaza administrator launched from the genuine catalog template. Exact runtime identifiers are not accepted.

5. Four test identities:
   - Tenant A owner
   - Tenant A collaborator
   - Tenant A administrator, holding the Kamiwaza `admin` role, who launches the workroom Tomo
   - Tenant B user
6. The identity provider issues matching `tenant_id` and `tenant` claims. The Tenant A users receive the same value; the Tenant B user receives a different value.

Configure claims with the administrator-supported identity profile. See [ReBAC tenants](../../security/rebac/#tenants). Grant test access through the selected release's supported product workflow. A Kubernetes namespace is not a Core tenant. Stop if the selected release cannot establish the test identities or their access.

## 1. Verify the main platform and shared model

Set `PLATFORM_NS` from the selected installation receipt. The catalog namespace may differ:

```bash
kubectl -n "${PLATFORM_NS:?}" wait \
  --for=condition=Ready kamiwazaplatform/kamiwaza \
  --timeout=45m
kubectl -n "${PLATFORM_NS:?}" get modeldeployments.serving.kamiwaza.io \
  -o custom-columns='NAME:.metadata.name,READY:.status.conditions[?(@.type=="Ready")].status,ID:.spec.deploymentId'
```

Require at least one Ready model. `ModelDeployment` is inspection-only for tenant users. Desired model intent stays with the platform administrator.

## 2. Verify tenant claims before deploying Tomo

Have each test user sign in and inspect the identity endpoint or decoded access-token claims through the approved administrative tooling. Require:

| User                  | `tenant_id`        | `tenant`                |
| --------------------- | ------------------ | ----------------------- |
| Tenant A owner        | Tenant A stable ID | Same Tenant A stable ID |
| Tenant A collaborator | Tenant A stable ID | Same Tenant A stable ID |
| Tenant B user         | Tenant B stable ID | Same Tenant B stable ID |

Stop if either claim is absent or the two claims disagree. Re-login after changing identity-provider mappers so the test does not use stale tokens.

## 3. Deploy Tomo from the shipped catalog

Sign in as a Kamiwaza administrator. Template trust follows the administrator role recorded in Kamiwaza's user record, not an identity-provider role alone:

1. Open **App Garden** in the Kamiwaza UI.
2. Refresh or synchronize the shipped catalog.
3. Select **Tomo**. On releases that still expose the catalog identifier, select `kaizen`.
4. Review the release version, image digests, required storage, sandbox capability, and environment settings.
5. Keep authentication enabled and TLS verification enabled.
6. Deploy and wait for the application status to become Running.

Do not replace this step with a hand-written demonstration extension. The platform renders the release's actual Tomo Compose/template contract into its `KamiwazaExtension` resource.

This deployment serves section 4. Section 5 deploys a second Tomo inside the shared workroom.

Find the generated resource. Match it to the deployment you just created.
If several resources match the catalog identifier, do not select the first.

```bash
kubectl get kamiwazaextensions.extensions.kamiwaza.io -A \
  -l extensions.kamiwaza.io/name=kaizen

test -n "${TOMO_NAMESPACE:?Set the namespace of the reviewed deployment}"
test -n "${TOMO_EXTENSION:?Set the name of the reviewed deployment}"
kubectl -n "${TOMO_NAMESPACE}" wait \
  --for=condition=Ready \
  "kamiwazaextension/${TOMO_EXTENSION}" \
  --timeout=15m
```

Inspect names and status only; do not print Secret data:

```bash
kubectl -n "${TOMO_NAMESPACE}" get kamiwazaextension "${TOMO_EXTENSION}" \
  -o custom-columns=NAME:.metadata.name,TYPE:.spec.type,VERSION:.spec.extensionRef.version,PHASE:.status.phase
kubectl -n "${TOMO_NAMESPACE}" get deployment,statefulset,service,pvc \
  -l "extensions.kamiwaza.io/deployment-id=${TOMO_EXTENSION}"
```

For [optional monitoring](../../monitoring/grafana-prometheus/tomo/), check the catalog Pod labels and ports. Do not select an identically named native `Extension`.

## 4. Prove private tenant isolation

As the Tenant A owner:

1. Open Tomo.
2. Create a private agent named `tenant-a-private-agent` using the Ready shared model.
3. Start a private conversation and add a file named `tenant-a-private.txt` with private visibility. Never use the deployment-wide `shared` visibility in this scenario: it makes a file readable by every user of the deployment, across tenants.
4. Record the agent, conversation, and file identifiers without recording tokens or file content.

As the Tenant B user in a separate browser profile:

1. Open the same Tomo deployment.
2. Confirm `tenant-a-private-agent`, its conversation, and `tenant-a-private.txt` are absent from list and search results.
3. Attempt direct navigation to each recorded Tenant A identifier.
4. Require a not-found or authorization-denied result. Any returned resource content is a failure.
5. Create `tenant-b-private-agent` and verify the Tenant A owner cannot see it.

## 5. Prove same-tenant workroom collaboration

As the Tenant A owner:

1. Create a shared workroom.
2. Add the Tenant A collaborator and the Tenant A administrator through the supported workroom membership flow.

As the Tenant A administrator, enter the workroom and deploy Tomo from App Garden as in section 3. Wait for Running. Use this workroom deployment for the rest of the section.

As the Tenant A owner:

1. Enter the workroom and open its Tomo.
2. Create an agent that uses the shared model and share it with the collaborator.
3. Start a conversation and invite the collaborator.
4. Upload `shared-check.txt` with private visibility, wait until it is ready, then link it into the conversation. The link shares a snapshot with conversation members only.

As the Tenant A collaborator:

1. Enter the workroom, open its Tomo and accept the invitation.
2. Confirm the agent, the conversation and the linked `shared-check.txt` are visible.
3. Send a new turn and confirm the completed response reports the same runtime model attribution expected by the platform.
4. Upload a revised `shared-check-v2.txt` privately and link it into the conversation. Confirm the owner reads its content.

Tomo versions a linked file only within its owner's own files, so a collaborator shares a revision as a new link rather than as a new version of the owner's file.

As the Tenant B user, verify that the workroom, its Tomo, and the agent, conversation and both files remain unavailable.

## 6. Verify model and credential boundaries

- Both tenants may use only models allowed by platform/runtime authorization.
- Neither tenant creates or patches `ModelDeployment`.
- A workroom collaborator cannot use creator-private model or connector credentials. Use a workroom-shared credential binding or remove the private dependency.
- Private Secret values never appear in status, Events, logs, or this evidence record. A `KamiwazaExtension` carries the application's generated credentials in `spec.secrets.data`, so treat read access to that kind as read access to Secrets. The operator's `view` aggregation excludes it.
- Tenant isolation is enforced by authenticated tenant/workroom context and ReBAC, not by trusting client-supplied headers.

## 7. Capture operator evidence

```bash
kubectl -n "${TOMO_NAMESPACE}" get kamiwazaextension "${TOMO_EXTENSION}" \
  -o jsonpath='{range .status.conditions[*]}{.type}{"\t"}{.status}{"\t"}{.reason}{"\n"}{end}'
kubectl -n "${PLATFORM_NS:?}" get kamiwazaplatform kamiwaza \
  -o custom-columns='READY:.status.conditions[?(@.type=="Ready")].status,CURRENT:.status.currentVersion,OBSERVED:.status.observedGeneration'
kubectl -n "${PLATFORM_NS:?}" get modeldeployments.serving.kamiwaza.io
```

The evidence must show one healthy main platform, the real Tomo extension Running, shared models Ready, same-tenant collaboration working, and cross-tenant direct access denied.

## Cleanup

Delete test workrooms, agents, conversations, and files through Tomo first. Remove the workroom Tomo from inside its workroom, then the Global Tomo, through App Garden only when no other user depends on them. Let the extension finalizer complete; do not delete generated Deployments, PVCs, or the `Extension` directly as a shortcut.
