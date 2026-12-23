# Multi-tenancy scenarios

These scenarios use real Kamiwaza applications and authorization boundaries.
They do not manufacture tenant-specific Kubernetes APIs that the current
platform does not expose.

| Scenario                                            | Tenant boundary                                                           | Shared resources                                                           |
| --------------------------------------------------- | ------------------------------------------------------------------------- | -------------------------------------------------------------------------- |
| [Manager namespace scopes](namespace-scopes/)       | Manager placement and watch authority chosen by the cluster administrator | One shared manager                                                         |
| [Tomo shared-workroom isolation](shared-workrooms/) | Authenticated tenant and workroom context enforced by ReBAC               | One Kamiwaza platform, one Tomo deployment, administrator-published models |

## Current Kubernetes API boundary

`KamiwazaPlatform` carries no model list. Core creates a
`ModelDeployment` when an administrator deploys a model through Kamiwaza, and
the operator reconciles it. A `ModelDeployment` is not a tenant resource.
`KamiwazaExtension` is a deprecated kind that Core owns. It carries owner and
workroom attribution from the authenticated platform extension API. The
platform installation, not the tenant, selects its namespace.

The Tomo scenario therefore exercises the supported product boundary:

- one main platform;
- one real Tomo deployment from the shipped application catalog;
- two authenticated tenants with separate claims and ReBAC tuples;
- tenant/workroom-scoped agents, conversations, files, and model use; and
- Kubernetes inspection of the real generated extension and model resources.

A future namespace-per-tenant model or tenant-authored model CRD requires
operator/API design before an example can claim it works.
