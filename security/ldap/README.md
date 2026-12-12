# LDAP + Keycloak federation (read-only)

> See [verification status](../../VERIFICATION.md) for observed results and unverified steps.

**Scenario:** federate a directory into Kamiwaza through Keycloak, **read-only**, with a referenced bind credential and every image pinned by digest. A lab directory stands in for the customer-owned one so the federation can be exercised end to end.

**Tags:** #security #ldap #keycloak #read-only #pinned

## What this example restricts itself to

- **Read-only federation.** `editMode: READ_ONLY` and `syncRegistrations: false`: the platform reads accounts and group membership and writes nothing back. The directory belongs to whoever owns it, and a federation that can write to it is a federation that can lock out its users.
- **A referenced bind credential.** The federation binds as `cn=federation-reader,ou=services,…`, not as the directory manager, and its credential comes from Secret `openldap-secret` key `federation-bind-password`. Directory access control grants that account read on the user and group branches, nothing on password hashes, and no write anywhere. The bootstrap Job proves it: the Job fails rather than report a read-only federation it does not have.
- **Pinned images.** Every image is `docker.io/osixia/openldap:1.5.0@sha256:18742e9c449c9c1afe129d3f2f3ee15fb34cc43e5f940a20f3399728f41d7c28`. The tag is there to read; the digest is what runs.
- **A closed mapper vocabulary.** Mappers project directory attributes and directory group membership onto reviewed claims. Nothing manufactures a group, a role, or a tenant the directory does not state; group membership becomes a realm role, and authorization past that point is ReBAC.
- **No credential in Git.** Every password is generated locally into `local-secrets/`, which Git ignores. No sample LDIF, ConfigMap, or Secret manifest in this directory carries a password or a hash.

## What is not here any more

- **The directory web UI.** It bound as the directory manager and existed to write to the directory, which is the opposite of what this example now demonstrates. It also pulled an unpinned third-party image and patched it at container start.
- **The in-cluster federation Job.** It installed packages from the internet at run time, so nothing about it could be pinned. The same declarative bundle runs from a workstation instead, which is where an administrator applying identity configuration is anyway.

## Prerequisites

- A platform the operator reconciles in namespace `kamiwaza`, with `spec.components.identityAndAccess.enabled: true`. The operator then runs Keycloak (Service `keycloak`, port 443) and keeps the master-realm administrator password in Secret `kamiwaza-user-admin` key `password`. This example pins its own images; the Keycloak image comes from the platform's pinned image set.
- Network reach from the Keycloak pod to Service `openldap.ldap` on port 389. The operator's `keycloak` NetworkPolicy restricts ingress only, so no egress rule is needed by default. Add one if your cluster applies an egress default-deny.
- `kubectl` with kustomize support, plus `curl` and `jq` on the workstation that applies the federation.
- Permission to change the Keycloak `kamiwaza` realm. The federation is realm configuration that the operator does not own and does not revert. On a shared install, ask its owner first.

## Steps

```bash
# 1) generate the lab credentials (Git ignores local-secrets/)
mkdir -p security/ldap/local-secrets
for name in admin-password config-password federation-bind-password demo-user-password; do
  openssl rand -hex 32 > "security/ldap/local-secrets/${name}"
done

# 2) apply the directory, its content, and the read-only bind account
kubectl apply -k security/ldap

# 3) wait for the bootstrap Job, which also proves the bind account is read-only
kubectl -n ldap wait --for=condition=complete job/ldap-bootstrap-import --timeout=300s

# 4) reach the Keycloak admin API; the operator routes only /realms, /resources,
#    and the discovery document through the Gateway, not /admin
kubectl -n kamiwaza port-forward svc/keycloak 8443:443 &

# 5) apply the declarative federation from your workstation
#    (KEYCLOAK_INSECURE_TLS=1: the certificate names the Service, not localhost)
cd security/ldap/keycloak-federation
KEYCLOAK_INSECURE_TLS=1 ./apply-keycloak-ldap.sh
KEYCLOAK_INSECURE_TLS=1 ./validate-keycloak-ldap.sh
```

Hex rather than base64: these values are written into LDIF, where a value beginning with a space or a colon has to be base64-encoded to be read back correctly.

## Layout

| Group                  | Paths                                                        | Purpose                                                                                        |
| ---------------------- | ------------------------------------------------------------ | ---------------------------------------------------------------------------------------------- |
| **Manifests**          | `kustomization.yaml`, `namespace.yaml`, `openldap/`, `jobs/` | Runnable resources (`kubectl apply -k .`)                                                      |
| **Federation bundle**  | `keycloak-federation/`                                       | Declarative Keycloak LDAP provider, mappers, and apply/validate/revert scripts                 |
| **Auth profile**       | `auth-profile-fragment.yaml`                                 | Loadable `profiles` fragment; merge as `adminPolicy.authProfiles` in the operator chart values |
| **Egress destination** | `transport-policy-fragment.yaml`                             | Loadable `transport` fragment; merge under `adminPolicy.transport.egress.destinations`         |
| **Sample data**        | `ldap-samples/`                                              | Optional LDIF for labs, with no passwords in it                                                |
| **Runbook**            | `docs/OPERATOR_GUIDE.md`                                     | Step-by-step operations and troubleshooting                                                    |

## The lab directory is not the contract

The directory in `openldap/` serves plaintext LDAP on the cluster network. That is a teaching directory: it is enough to exercise federation, and it does **not** satisfy the transport a real federation requires.

[auth-profile-fragment.yaml](auth-profile-fragment.yaml) is the shape administrator policy takes for a directory you actually own: `ldaps://`, or `ldap://` with `startTlsRequired: true`, because a plaintext bind puts the credential on the network before any upgrade; a declared `Directory` egress destination the platform's policy-aware dialer reaches it through; and the same read-only edit mode, referenced bind credential, closed mapper vocabulary, and bounded synchronization this lab uses.

The operator accepts this profile, but does not apply it yet. See [Operator gap](#operator-gap).

## Verify

```bash
kubectl -n ldap get pods
kubectl -n ldap get job ldap-bootstrap-import

# The federation account reads the user branch...
kubectl -n ldap get secret openldap-secret -o jsonpath='{.data.federation-bind-password}' | base64 -d |
  kubectl -n ldap exec -i deploy/openldap -- sh -lc 'read -r pw
    ldapsearch -x -LLL -H ldap://127.0.0.1:389 \
      -D "cn=federation-reader,ou=services,dc=kamiwaza,dc=local" -w "$pw" \
      -b "ou=people,dc=kamiwaza,dc=local" "(objectClass=inetOrgPerson)" dn'

# ...and cannot read a password hash.
kubectl -n ldap get secret openldap-secret -o jsonpath='{.data.federation-bind-password}' | base64 -d |
  kubectl -n ldap exec -i deploy/openldap -- sh -lc 'read -r pw
    ldapsearch -x -LLL -H ldap://127.0.0.1:389 \
      -D "cn=federation-reader,ou=services,dc=kamiwaza,dc=local" -w "$pw" \
      -b "uid=alice,ou=people,dc=kamiwaza,dc=local" -s base userPassword'
```

The credential arrives on standard input rather than on a command line, so it stays out of your shell history and out of the process table. The second command returns the entry with no `userPassword` attribute, which is the read restriction working.

For script-based validation and troubleshooting, use `docs/OPERATOR_GUIDE.md`.

## Notes

- Lab users are **`alice`**, **`bob`**, and **`carol`**, sharing the generated `demo-user-password`. `alice` is in the `admin` and `user` groups; the others are in `user`.
- `dc=kamiwaza,dc=local` is the stock example base DN and `users.example.invalid` is a reserved non-resolvable domain (RFC 6761). Both are synthetic. Replace them for anything real.

## Operator gap

The operator accepts a `LDAPThroughKeycloak` method in `adminPolicy.authProfiles`, and `auth-profile-fragment.yaml` loads. The operator has no runtime configurator for that method. A platform that selects the profile reports `ProviderIntentUntranslatable` on the identity capability and does not configure Keycloak. Until the operator implements the method, the workstation bundle in `keycloak-federation/` is the supported path. It writes the same read-only provider through the Keycloak admin API.

## Cleanup

```bash
# with the port-forward from step 4 still open
cd security/ldap/keycloak-federation
KEYCLOAK_INSECURE_TLS=1 ./revert-keycloak-ldap.sh
cd -
kubectl delete -k security/ldap
rm -rf security/ldap/local-secrets
```

`revert-keycloak-ldap.sh` removes only the provider, mappers, and role mappings named in `manifest.json`. It also removes the users it imported unless you set `REVERT_SKIP_REMOVE_IMPORTED_USERS=1`.

## How this example was validated

| Item                                                                        | Validated with                                                                                                                                                                         |
| --------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `kustomization.yaml` (`namespace.yaml`, `openldap/`, `jobs/`)               | `kubectl apply -k --dry-run=server --validate=strict` with throwaway `local-secrets/` files: every object accepted.                                                                    |
| `auth-profile-fragment.yaml` and `transport-policy-fragment.yaml`           | Merged into [../authentication/operator-values.yaml](../authentication/operator-values.yaml), rendered with `helm template`, and loaded through the manager's policy loader: accepted. |
| Keycloak admin access (port-forward, `admin`, Secret `kamiwaza-user-admin`) | Token request and a read of the realm's user-storage components against an operator-managed Keycloak: both succeeded. No change was made.                                              |
| `keycloak-federation/*.sh`                                                  | `bash -n` syntax check.                                                                                                                                                                |
| Operator gap                                                                | Read from the operator auth component: only `BuiltInKeycloak` methods have a configurator.                                                                                             |
