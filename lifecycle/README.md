# Lifecycle scenarios

Day-2 changes to a platform that the Kamiwaza Platform Operator manages: upgrades, adoption, configuration changes, drift repair, deletion, retention, and backup. Install a platform with the [quickstart](../quickstart/README.md) first. Each scenario states whether it needs a fresh, existing, or disposable installation.

| Scenario                                        | Start here when                                                                 | Destructive                                                                      |
| ----------------------------------------------- | ------------------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| [Operator chart upgrades](operator-upgrade/)    | Upgrading the shared manager chart, CRDs, policy, or RBAC                       | Roll back only between releases that serve the same CRD schemas                  |
| [Platform upgrades](platform-upgrade/)          | Requesting the exact supported `1.1.0` to `1.3.0` edge                          | Forward-only after the documented migration boundary                             |
| [Configuration changes](configuration-changes/) | Applying a configuration change through the Helm releases, reinstall, uninstall | Uninstall removes the platform root                                              |
| [Adoption](adoption/)                           | Previewing transfer from an explicitly supported Helmfile installation          | Preview is read-only; explicit transfer changes field ownership                  |
| [Adoption rehearsal](adoption-rehearsal/)       | Rehearsing an adoption in isolation with a source fixture                       | Disposable cluster and dedicated manager                                         |
| [Drift repair](drift-repair/)                   | Proving reconciliation after an owned Deployment is deleted                     | Deletes a replaceable Deployment                                                 |
| [Deletion and retention](deletion/)             | Removing a platform root while retaining data by default                        | Root deletion; `DeleteAll` is intentionally not automated here                   |
| [Retention and recovery](retention-recovery/)   | Verifying retained identities on a disposable installation                      | Part 2 deletes databases, volumes, and credentials; disposable installation only |
| [Backup and restore](backup-restore/)           | Checking logical database backups and planning separate snapshot recovery       | No; restores to a separate disposable PostgreSQL server                          |

For diagnosis-first playbooks, see [troubleshooting](../troubleshooting/README.md).
