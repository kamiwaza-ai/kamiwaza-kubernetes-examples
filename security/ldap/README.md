# LDAP + Keycloak federation (read-only)

> [Reader checks, federation, sign-in and removal passed in an isolated lab.](../../VERIFICATION.md#ldap)

**Scenario:** federate a directory into Kamiwaza through Keycloak, **read-only**, with a referenced bind credential and every image pinned by digest. A lab directory stands in for the customer-owned one so the federation can be exercised end to end.

**Tags:** #security #ldap #keycloak #read-only #pinned

## What this example restricts itself to

- **Read-only federation.** `editMode: READ_ONLY` and `syncRegistrations: false`: the platform reads accounts and group membership and writes nothing back. The directory belongs to whoever owns it, and a federation that can write to it is a federation that can lock out its users.
- **A referenced bind credential.** The federation binds as `cn=federation-reader,ou=services,…`, not as the directory manager, and its credential comes from Secret `openldap-secret` key `federation-bind-password`. The bootstrap Job requires the three lab accounts, no returned `userPassword` attributes and LDAP denial 50 for replacing Alice's description. This does not test writes to groups or every directory attribute.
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

Run from the repository root in an isolated lab. The directory serves plaintext LDAP. Restrict network access to the lab clients. Use a new namespace with no concurrent writers. Never reuse an existing `ldap` namespace or credential directory.

```bash
set -euo pipefail
umask 077
mkdir security/ldap/local-secrets
for name in admin-password config-password federation-bind-password demo-user-password; do
  value=$(openssl rand -hex 32)
  printf %s "$value" > "security/ldap/local-secrets/${name}"
  unset value
done
test "$(kubectl config current-context)" = "${EXPECTED_CONTEXT:?}"
LDAP_NS_UID=$(kubectl --context "${EXPECTED_CONTEXT:?}" create -f security/ldap/namespace.yaml -o jsonpath='{.metadata.uid}')
printf 'Lab namespace UID: %s\n' "$LDAP_NS_UID"
lab_record=$(mktemp)
printf 'Original lab record: %s\n' "$lab_record"
kubectl --context "${EXPECTED_CONTEXT:?}" create -k security/ldap -o jsonpath='{.kind}{" "}{.metadata.name}{" "}{.metadata.uid}{"\n"}' >"$lab_record"
LDAP_DEPLOYMENT_UID=$(awk '$1=="Deployment" && $2=="openldap" {print $3;n++} END {exit n!=1}' "$lab_record")
kubectl --context "${EXPECTED_CONTEXT:?}" -n ldap wait --for=condition=complete job/ldap-bootstrap-import --timeout=300s
```

Record the UIDs for cleanup. Stop on a creation error. Use hex without a trailing newline because the clients read password files verbatim. Check a real bind under [Verify](#verify) before proceeding. Two immediate reconnects failed after a Pod replacement in the native test, even though the readiness probe passed.

Stop here for standalone LDAP. Only with approval to change a disposable realm, follow the [federation runbook](docs/OPERATOR_GUIDE.md#6-keycloak-federation). Its sync can create users and grant roles.

## Layout

| Group                  | Paths                                                        | Purpose                                                                                        |
| ---------------------- | ------------------------------------------------------------ | ---------------------------------------------------------------------------------------------- |
| **Manifests**          | `kustomization.yaml`, `namespace.yaml`, `openldap/`, `jobs/` | Separate namespace creation and directory resources                                            |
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

In the creation shell, first run [Verify the directory Pod](docs/OPERATOR_GUIDE.md#verify-the-directory-pod) with the original context, `LDAP_NS_UID` and `LDAP_DEPLOYMENT_UID`. Do not run the user-add section for a standalone bind.

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" -n ldap get pods
kubectl --context "${EXPECTED_CONTEXT:?}" -n ldap get job ldap-bootstrap-import

# At the prompt, enter the generated federation-bind-password.
test "$(lab_pod)" = "$original"
"${lab[@]}" exec -it "$pod" -c openldap -- ldapsearch -x -LLL -W -A \
  -H ldap://127.0.0.1:389 -D "cn=federation-reader,ou=services,dc=kamiwaza,dc=local" \
  -b "ou=people,dc=kamiwaza,dc=local" "(objectClass=inetOrgPerson)" uid userPassword
```

Expect the DNs for `alice`, `bob` and `carol` and no `userPassword` attribute. `-A` shows attribute names without values. A failed bind or empty result does not prove the restriction. `-W` prompts without putting the password in client arguments.

For script-based validation and troubleshooting, use `docs/OPERATOR_GUIDE.md`.

## Notes

- Lab users are **`alice`**, **`bob`**, and **`carol`**, sharing the generated `demo-user-password`. `alice` is in the `admin` and `user` groups; the others are in `user`.
- `dc=kamiwaza,dc=local` is the stock example base DN and `users.example.invalid` is a reserved non-resolvable domain (RFC 6761). Both are synthetic. Replace them for anything real.

## Operator gap

The operator accepts a `LDAPThroughKeycloak` method in `adminPolicy.authProfiles`, and `auth-profile-fragment.yaml` loads. The operator has no runtime configurator for that method. A platform that selects the profile reports `ProviderIntentUntranslatable` on the identity capability and does not configure Keycloak. The workstation bundle in `keycloak-federation/` is an example for an approved disposable realm, not a release support claim. Only the administrator token request and component read were observed on the installation. Provider creation, synchronization, sign-in and teardown still require live verification.

## Cleanup

If you configured federation, first follow the [federation guide](keycloak-federation/) to undo only your lab changes. Reverting can remove imported users. Skip this step for standalone LDAP.

Compare the live namespace and object UIDs with your creation records. Stop if the namespace changed, if you cannot confirm ownership or if another workload uses the directory. The completed Job may already have expired.

```bash
test "$(kubectl --context "${EXPECTED_CONTEXT:?}" get namespace ldap -o jsonpath='{.metadata.uid}')" = "${LDAP_NS_UID:?missing creation UID}" || exit 1
kubectl --context "${EXPECTED_CONTEXT:?}" -n ldap get deployment,job,service,configmap,secret,pvc -l kamiwaza.ai/example=ldap-keycloak-federation \
  -o custom-columns='KIND:kind,NAME:metadata.name,UID:metadata.uid'
```

Only after the comparison, remove the lab workload. Keep both claims, bootstrap data and credentials for recovery.

```bash
kubectl --context "${EXPECTED_CONTEXT:?}" -n ldap delete job/ldap-bootstrap-import --ignore-not-found
kubectl --context "${EXPECTED_CONTEXT:?}" -n ldap delete deployment/openldap service/openldap
```

Deleting `openldap-data` or `openldap-config` can destroy the directory. Retire storage, credentials and the dedicated namespace separately only after the owner approves data loss and confirms no unrelated resources remain. Never use `kubectl delete -k` as routine teardown.

## How this example was validated

| Item                                                                        | Validated with                                                                                                                                                                         |
| --------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `kustomization.yaml` (`openldap/`, `jobs/`)                                 | `kubectl apply -k --dry-run=server --validate=strict` with throwaway `local-secrets/` files: every object accepted.                                                                    |
| `auth-profile-fragment.yaml` and `transport-policy-fragment.yaml`           | Merged into [../authentication/operator-values.yaml](../authentication/operator-values.yaml), rendered with `helm template`, and loaded through the manager's policy loader: accepted. |
| Keycloak admin access (port-forward, `admin`, Secret `kamiwaza-user-admin`) | Token request and a read of the realm's user-storage components against an operator-managed Keycloak: both succeeded. No change was made.                                              |
| `keycloak-federation/*.sh`                                                  | Applied, validated and reverted against a separate Keycloak 26.4.7 realm over verified HTTPS. All three directory users signed in. Alice also opened her account in a browser.         |
| Operator gap                                                                | Read from the operator auth component: only `BuiltInKeycloak` methods have a configurator.                                                                                             |
