# Keycloak declarative LDAP federation (lab)

> [Federation was not run. Obtain approval for a disposable realm before continuing.](../../../VERIFICATION.md#keycloak-ldap-federation)

Scripts and JSON that apply **read-only** directory federation to Keycloak. Run them from a workstation with `curl`, `jq`, and `kubectl` against `KEYCLOAK_URL`; see the [workstation federation procedure](../docs/OPERATOR_GUIDE.md#6a-from-your-workstation). Stop unless the reader checks passed and you have approval to change a disposable realm.

There is no in-cluster Job for this any more. The Job that used to run it installed its tooling from the internet at container start, so nothing about it could be pinned.

| File                                 | Role                                                                           |
| ------------------------------------ | ------------------------------------------------------------------------------ |
| **`manifest.json`**                  | Realm, provider, mapper files, group→role mappings, sync options               |
| **`ldap-provider.json`**             | User federation provider payload: `READ_ONLY`, no registrations, reader bindDn |
| **`mappers/*.json`**                 | Attribute and group mappers                                                    |
| **`keycloak-declarative-common.sh`** | Shared REST helpers                                                            |
| **`apply-keycloak-ldap.sh`**         | Create provider, mappers, group role mappings, then sync                       |
| **`validate-keycloak-ldap.sh`**      | Checks the provider is read-only and the federated user arrived                |
| **`revert-keycloak-ldap.sh`**        | Remove the federation (lab teardown)                                           |

Use curl 7.84 or newer. Reserve an exclusive change window on a disposable realm. Have its administrator prepare empty top-level `user` and `admin` fixture groups with no subgroups, client roles or realm roles. Restrict membership changes to this exercise. Apply refuses an existing provider. Retain the private `FEDERATION_STATE` directory. It records the server, realm and provider IDs and only the grants created by this run. Do not recreate a missing receipt. If interrupted, inspect the realm for unrecorded changes before proceeding.

Select `KEYCLOAK_URL` explicitly for every command. For the local forward both shells must use the same approved context and namespace UIDs. The client requires the approved CA, DNS name and installation key pin from the workstation procedure. For remote HTTPS select credentials for that authority and directory; the scripts do not fetch them from Kubernetes. For approved teardown, use the same environment and receipt with `bash revert-keycloak-ldap.sh`. This removes recorded grants and the matching provider, including its mappers and imported users by default. Review any remaining groups separately. Do not run teardown during other realm changes.

For an older `https://localhost:8443` receipt, keep `provider` and `grants` intact. Verify the original installation, namespace identities, Service certificate pin and directory with the administrator first. Set `APPROVED_LEGACY_REALM` and `APPROVED_LEGACY_PROVIDER` from the independent original record, not from a fresh lookup. Revert checks the pinned connection and both original IDs before recording `pinned-provider` alongside the old receipt. On missing evidence, ambiguity or changed identity, stop for administrator reconciliation. Never rewrite the original URL by hand.

The bind credential is never written into these files. `apply-keycloak-ldap.sh` reads `LDAP_BIND_PASSWORD`, and fills it from Secret `openldap-secret` key `federation-bind-password` only when `KEYCLOAK_URL=https://localhost:8443` selects the approved local forward and `kubectl` is available — the read-only federation account, never the directory manager.

Treat the DNs and URLs here as a **pattern**, not a configuration: align them, the transport, and the credential storage with your own directory and identity policy. `auth-profile-fragment.yaml` in the scenario root is the shape that policy takes for an operator-managed platform.
