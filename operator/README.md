# Platform operator scenarios

These scenarios exercise the declarative Kamiwaza lifecycle provided by the Kamiwaza Platform Operator. They use one shared manager with separate controllers for `KamiwazaPlatform`, `Extension`, and `ModelDeployment` resources.

The quickstart uses two Helm releases. `kamiwaza-platform-operator` owns the CRDs, the manager, and administrator policy. `kamiwaza-platform` owns one `KamiwazaPlatform`.

The operator is under release verification. Use these workflows on disposable or explicitly approved clusters until your Kamiwaza release publishes the operator as a supported lifecycle authority. Existing Helmfile installations remain Helmfile-managed unless you complete the explicit adoption workflow.

## Responsibilities

| Actor                 | Owns                                                                                                                                 |
| --------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| Cluster administrator | Operator release, CRDs, administrator policy, watched namespaces, shared prerequisites, external Secrets, and optional RBAC overlays |
| Platform user         | Platform release values and `Extension` intent in approved namespaces                                                                |
| Shared manager        | Platform children, extension children, model workloads, status, and continuous drift repair within installed authority               |

The manager never installs CRDs, StorageClasses, ingress controllers, certificate controllers, device plugins, or registries during reconciliation.

## Choose the installation

Read the scenario prerequisites before selecting a manager or platform. Use the [quickstart](quickstart/#4-install-the-shared-manager) in that environment. For a permitted change to a shared manager, preserve the installed policy, merge lists and use a new `adminPolicy.revision`. Follow the [chart upgrade workflow](chart-upgrades/) and wait for rollout. Never apply a dedicated test policy to a shared installation.

## Scenario index

| Scenario                                              | Start here when                                                        | Destructive                                                     |
| ----------------------------------------------------- | ---------------------------------------------------------------------- | --------------------------------------------------------------- |
| [Quickstart](quickstart/)                             | Installing a fresh platform in a bounded namespace                     | No                                                              |
| [Reviewed image inventory](reviewed-image-inventory/) | Applying release-reviewed image digests to platform intent             | No                                                              |
| [Namespace scopes](namespace-scopes/)                 | Choosing manager placement and watch authority                         | No                                                              |
| [Transport scopes](transport-scopes/)                 | Pairing transport policy with the manager's watch scope                | No                                                              |
| [Operator chart upgrades](chart-upgrades/)            | Upgrading the shared manager chart, CRDs, policy, or RBAC              | Roll back only between releases that serve the same CRD schemas |
| [Model serving](model-serving/)                       | Observing `ModelDeployment` and its operator-owned children            | Deletes a replaceable child Deployment                          |
| [Extensions](extensions/)                             | Deploying an independent extension root through the shared manager     | No                                                              |
| [Drift repair](drift-repair/)                         | Proving reconciliation after an owned Deployment is deleted            | Deletes a replaceable Deployment                                |
| [Adoption](adoption/)                                 | Previewing transfer from an explicitly supported Helmfile installation | Preview is read-only; explicit transfer changes field ownership |
| [Upgrades](upgrades/)                                 | Requesting the exact supported `1.1.0` to `1.3.0` edge                 | Forward-only after the documented migration boundary            |
| [Deletion and retention](deletion/)                   | Removing a platform root while retaining data by default               | Root deletion; `DeleteAll` is intentionally not automated here  |
| [Development registry](registry/)                     | Supplying an administrator-owned OCI registry in an isolated lab       | No platform owner reference; not a production default           |

Product-level tenant and workroom isolation lives under
[multi-tenancy](../multi-tenancy/), not under operator installation examples.

Additional scenarios:

- [First chat](first-chat/): check artifact access and run a completion.
- [Failure diagnosis](failure-diagnosis/): test one failure at a time. The identity outage requires a dedicated manager and disposable platform.
- [Retention and recovery](retention-recovery/): verify retained identities on a disposable installation.
- [Lifecycle journeys](lifecycle-journeys/): rehearse an adoption in isolation.
- [Production security](production-secure/): qualify a strict profile.
- [Deployment profiles](deployment-profiles/): compare runtime requirements.
- [Metadata catalog](metadata-catalog/): verify ingest and retained data.

## Common prerequisites

- A dedicated target such as `kamiwaza-examples`; never use an existing `kamiwaza` namespace for smoke tests.
- Kubernetes `1.34` through `1.37`, matching the chart `kubeVersion` contract.
- `kubectl` and Helm `4.2` or later.
- Bash `4.4` or later for the guide commands. They expand arrays that can be empty under `set -u`; on macOS, install a current Bash instead of the system Bash 3.2.
- Access to a signed operator chart or a reviewed local operator checkout.
- A dynamic RWO StorageClass.
- A cert-manager `ClusterIssuer` for quickstart certificates. The quickstart does not require a Gateway.
- A signed Kamiwaza license Secret if your build requires a license.
- Registry credentials for the digest-pinned operator and platform images.

Start with [quickstart](quickstart/). Every other scenario states whether it requires a fresh or existing installation.
