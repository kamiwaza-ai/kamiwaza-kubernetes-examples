# Quickstart scenarios

Start here. These scenarios install Kamiwaza and run a first chat through the declarative lifecycle provided by the Kamiwaza Platform Operator. They use one shared manager with separate controllers for `KamiwazaPlatform`, `Extension`, and `ModelDeployment` resources.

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

Read the scenario prerequisites before selecting a manager or platform. Use the [quickstart](platform/#4-install-the-shared-manager) in that environment. For a permitted change to a shared manager, preserve the installed policy, merge lists and use a new `adminPolicy.revision`. Follow the [chart upgrade workflow](../lifecycle/operator-upgrade/) and wait for rollout. Never apply a dedicated test policy to a shared installation.

## Scenario index

| Scenario                  | Start here when                                    | Destructive |
| ------------------------- | -------------------------------------------------- | ----------- |
| [Quickstart](platform/)   | Installing a fresh platform in a bounded namespace | No          |
| [First chat](first-chat/) | Checking artifact access and running a completion  | No          |

After the quickstart, continue with the category that matches the task:

| Category                                        | Covers                                                                                        |
| ----------------------------------------------- | --------------------------------------------------------------------------------------------- |
| [Production](../production/README.md)           | Image inventory, private registry, deployment profiles, and the production-secure profile     |
| [Lifecycle](../lifecycle/README.md)             | Chart and platform upgrades, adoption, drift repair, deletion, retention, backup, and changes |
| [Security](../security/README.md)               | Authentication, authorization, certificates, and transport policy                             |
| [Multi-tenancy](../multi-tenancy/README.md)     | Manager namespace scopes and workroom isolation                                               |
| [Catalog](../catalog/README.md)                 | The opt-in Metadata Catalog                                                                   |
| [Troubleshooting](../troubleshooting/README.md) | Condition-driven failure diagnosis and diagnostic commands                                    |

Model serving and independent extensions live under [models](../models/declarative-serving/) and [extensions](../extensions/native-extension/).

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

Start with [the platform quickstart](platform/). Every other scenario states whether it requires a fresh or existing installation.
