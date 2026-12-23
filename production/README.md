# Production scenarios

Inputs and profiles that take a platform beyond a lab installation. Install with the [quickstart](../quickstart/README.md) first, then replace its lab defaults with the release-reviewed inputs below.

| Scenario                                     | Start here when                                                  | Destructive                                           |
| -------------------------------------------- | ---------------------------------------------------------------- | ----------------------------------------------------- |
| [Reviewed image inventory](image-inventory/) | Applying release-reviewed image digests to platform intent       | No                                                    |
| [Development registry](private-registry/)    | Supplying an administrator-owned OCI registry in an isolated lab | No platform owner reference; not a production default |
| [Deployment profiles](deployment-profiles/)  | Comparing runtime requirements across organization profiles      | Disposable cluster and dedicated manager              |
| [Production security](secure-deploy/)        | Qualifying a strict profile                                      | Dedicated test cluster                                |
