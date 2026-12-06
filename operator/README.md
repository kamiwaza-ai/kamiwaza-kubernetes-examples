# Platform operator scenarios

These scenarios exercise the declarative Kamiwaza lifecycle provided by the Kamiwaza Platform Operator. They use one shared manager with separate controllers for `KamiwazaPlatform`, `KamiwazaExtension`, and `ModelDeployment` resources.

Helm is the complete install interface. An installation is three Helm releases: `kamiwaza-platform-bootstrap` for cluster prerequisites, `kamiwaza-platform-operator` for the CRDs, the manager, and the immutable admin policy, and `kamiwaza-platform` for one `KamiwazaPlatform`.

The operator is under release verification. Use these workflows on disposable or explicitly approved clusters until your Kamiwaza release publishes the operator as a supported lifecycle authority. Existing Helmfile installations remain Helmfile-managed unless you complete the explicit adoption workflow.

## Responsibilities

| Actor                 | Owns                                                                                                                                                  |
| --------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| Cluster administrator | Bootstrap and operator releases, CRDs, immutable admin policy, watched namespaces, shared prerequisites, external Secrets, and optional RBAC overlays |
| Platform user         | Platform release values and `KamiwazaExtension` intent in approved namespaces                                                                         |
| Shared manager        | Platform children, extension children, model workloads, status, and continuous drift repair within installed authority                                |

The manager never installs CRDs, StorageClasses, ingress controllers, certificate controllers, device plugins, or registries during reconciliation.

## One shared installation

Install the manager once through the [quickstart](quickstart/#4-install-the-shared-manager).
All other scenarios reuse that Helm release. A scenario-specific
`operator-values.yaml` is an overlay for the same release, not instructions to
install another operator. Pass it after the quickstart operator values, with a
new `adminPolicy.revision`. Apply policy changes through the
[chart upgrade workflow](chart-upgrades/) and wait for the manager rollout
before applying namespaced scenario resources.

## Scenario index

| Scenario                                              | Start here when                                                        | Destructive                                                     |
| ----------------------------------------------------- | ---------------------------------------------------------------------- | --------------------------------------------------------------- |
| [Quickstart](quickstart/)                             | Installing one fresh `1.3.0` platform in a bounded namespace           | No                                                              |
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

## Common prerequisites

- A dedicated target such as `kamiwaza-examples`; never use an existing `kamiwaza` namespace for smoke tests.
- Kubernetes `1.34` through `1.37`, matching the chart `kubeVersion` contract.
- `kubectl` and Helm `4.2` or later.
- Access to a signed operator chart or a reviewed local operator checkout.
- A dynamic RWO StorageClass.
- The routing and trust prerequisites selected by immutable admin policy. The quickstart values use a Gateway API implementation with an existing Gateway and a cert-manager `ClusterIssuer`.
- A Kamiwaza license Secret.
- Registry credentials for the digest-pinned operator and platform images.
- A DNS name routed to the selected gateway.

Start with [quickstart](quickstart/). Every other scenario states whether it requires a fresh or existing installation.
