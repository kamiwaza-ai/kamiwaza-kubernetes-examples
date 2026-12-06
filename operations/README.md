# Operations

Day-2 procedures for a running Kamiwaza platform that the Kamiwaza Platform
Operator manages. Each subfolder is a self-contained procedure with
verification steps.

**Tags:** #operations #day2 #maintenance

## Procedures

| Procedure                                                  | When to use                                                                   |
| ---------------------------------------------------------- | ----------------------------------------------------------------------------- |
| [`apply-overrides-reinstall/`](apply-overrides-reinstall/) | Apply a configuration change through the Helm releases, reinstall, uninstall. |
| [`backup-restore/`](backup-restore/)                       | Back up the databases and etcd, prove the backup, recover from volumes.       |

## Related

- [`../operator/`](../operator/): operator lifecycle scenarios, such as
  upgrades, deletion, and drift repair.
- [`../troubleshooting/`](../troubleshooting/): diagnosis-first playbooks.
