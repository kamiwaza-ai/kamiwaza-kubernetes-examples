# LDAP + Keycloak federation — operator guide

This document is the **hands-on runbook** for the `security/ldap` example. Start with the scenario **[README.md](../README.md)** for a one-page overview, then use this guide for step-by-step operations.

**All paths** below are relative to the scenario root **`security/ldap/`** (the directory that contains `kustomization.yaml`).

---

## 1. How this scenario is organized (design)

| Layer                    | Directory                                                      | What operators should know                                                                                                                                                                                                     |
| ------------------------ | -------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Kubernetes manifests** | `namespace.yaml`, `openldap/`, `jobs/`                         | Create the namespace separately. Kustomize builds the lab directory, its content and the bootstrap Job. Images are pinned by digest.                                                                                           |
| **Administrator policy** | `auth-profile-fragment.yaml`, `transport-policy-fragment.yaml` | The auth profile and the egress destination an operator-managed platform uses for a directory the customer owns. Two files because they merge into different sections of the policy document, and each is separately loadable. |
| **LDAP sample LDIF**     | `ldap-samples/`                                                | Optional files you apply yourself with `ldapadd` / `ldapmodify`. Not mounted by default, and no passwords in them.                                                                                                             |
| **Keycloak automation**  | `keycloak-federation/`                                         | Versioned JSON and shell scripts that call the Keycloak Admin API from a workstation.                                                                                                                                          |

**Why split `ldap-samples/` from `keycloak-federation/`?**
Operators think in two systems: the **directory** and the **identity provider**. Keeping Keycloak JSON out of `openldap/` matches that split, and matches the production one — directory team and platform team.

---

## 2. Architecture (mental model)

```text
Browser → Kamiwaza UI / API
            ↓ OIDC
         Keycloak (realm: kamiwaza)
            ↓ read-only user federation
         Directory (lab: namespace ldap)
```

- **Kamiwaza never talks to the directory**; Keycloak does.
- **Groups** in the directory (`user`, `admin`) map to **realm roles**, so tokens carry roles the auth gateway understands. Authorization past that point is ReBAC.
- The federation **reads**. It creates nothing in the directory and writes nothing back.

---

## 3. Lab constants (change for production)

| Item               | Lab value                                                    |
| ------------------ | ------------------------------------------------------------ |
| Directory Service  | `openldap.ldap.svc.cluster.local.:389` (plaintext, lab only) |
| Base DN            | `dc=kamiwaza,dc=local`                                       |
| Federation bind DN | `cn=federation-reader,ou=services,dc=kamiwaza,dc=local`      |
| Keycloak realm     | `kamiwaza`                                                   |
| Demo users         | `alice` (admin+user), `bob`, `carol`                         |
| Passwords          | generated into `local-secrets/`; nothing committed           |
| Addresses          | `*@users.example.invalid` (reserved, non-resolvable)         |

---

## 4. Credentials

Use the [creation procedure](../README.md#steps) once. It records ownership and generates four restricted local files with no trailing newline. Never regenerate credentials over an existing installation.

Kustomize turns them into Secret `openldap-secret` in namespace `ldap`:

| Key                        | Used by                                                          |
| -------------------------- | ---------------------------------------------------------------- |
| `admin-password`           | the directory manager; the bootstrap Job imports content with it |
| `config-password`          | granting the read-only account its read access, once             |
| `federation-bind-password` | the federation bind account, and nothing else                    |
| `demo-user-password`       | the three lab users                                              |

The Job sets reader and demo-user passwords, not the directory manager or configuration password. Changing a Kubernetes Secret alone does not rotate those directory credentials. Do not use this bootstrap as a rotation procedure.

---

## 5. Bootstrap Job

`ldap-bootstrap-import` is the only writer of the directory tree. It:

1. waits for the directory to answer;
2. imports `openldap-bootstrap` (the tree, `ou=services`, three users, two groups) — idempotently, so an existing entry is skipped;
3. creates `cn=federation-reader,ou=services,…`;
4. grants that account **read** on the base DN, inserted ahead of the shipped catch-all rule. The password rule already ahead of it keeps `userPassword` unreadable, so the federation reads accounts and never their password hashes;
5. sets the federation and lab-user credentials from the Secret; and
6. checks that the account can read the three fixture users and that LDAP returns result 50 when it tries to replace Alice’s description. This does not establish denial for every operation or attribute.

```bash
kubectl -n ldap wait --for=condition=complete job/ldap-bootstrap-import --timeout=300s
kubectl -n ldap get job ldap-bootstrap-import -o json |
  jq -e --arg uid "${BOOTSTRAP_UID:?Set the Job UID from the creation receipt}" '
    .metadata.uid == $uid and any(.status.conditions[]; .type == "Complete" and .status == "True")' || exit 1
kubectl -n ldap logs job/ldap-bootstrap-import
```

The Job receipt is separate local evidence, not proof of a remote directory. To repeat bootstrap, verify the [lab identities](../README.md#cleanup) first. Delete only your completed Job if it still exists, then run `kubectl create -f jobs/ldap-bootstrap-job.yaml` from `security/ldap`. Record the new Job UID.

Optional richer content lives in `ldap-samples/bootstrap.ldif` (`title`, `manager`, …). Apply it before the Job, or on a fresh directory, because `ldapadd -c` skips DNs that already exist. Set any password it needs afterwards with `ldappasswd`, which prompts.

---

## 6. Keycloak federation

**Stop here for standalone LDAP.** Continue only with permission to change a disposable realm. Sync can create users and grant roles. First confirm that the reader binds, sees the three expected users without password attributes and receives LDAP result 50 for the test write. Stop if the directory or realm is shared or any check fails.

### 6a. From your workstation

Use two dedicated shells in `security/ldap`. From the independently approved installation record export `EXPECTED_CONTEXT`, `PLATFORM_NS_UID` for `kamiwaza`, and `LDAP_NS_UID` for `ldap` in **both** shells. Keep the kubeconfig fixed. Do not use a pre-existing forward. In the first shell:

```bash
set -euo pipefail
export KAMIWAZA_NAMESPACE=kamiwaza
source keycloak-federation/keycloak-declarative-common.sh
check_forward_target
kubectl --context "$EXPECTED_CONTEXT" -n "$KAMIWAZA_NAMESPACE" port-forward --address 127.0.0.1 svc/keycloak 8443:443
```

In the second shell, export `KAMIWAZA_NAMESPACE=kamiwaza`, `KEYCLOAK_URL=https://localhost:8443`, `KEYCLOAK_SERVICE_DNS` (the certificate's Service DNS name), `KEYCLOAK_CA` (approved CA file) and `KEYCLOAK_PIN` (the installation-specific public key pin in curl `sha256//` format). Get these from the approved certificate record, never from the open port. Stop if the key is shared across installations or the record is missing. The client connects to loopback with the Service name for TLS and checks the CA, hostname and key on every request. Close the forward after the exercise.

Have the administrator provision empty top-level `user` and `admin` fixture groups without subgroups, client roles or realm roles in a disposable realm. Use curl 7.84 or later. During an exclusive change window, create a new provider and save its removal receipt outside the checkout. Keep this directory until you complete the [teardown procedure](../keycloak-federation/).

```bash
export FEDERATION_STATE="$(mktemp -d)/federation"
(
  cd keycloak-federation || exit 1
  bash apply-keycloak-ldap.sh
)
```

Select `KEYCLOAK_URL` explicitly. Only `https://localhost:8443` permits cluster credential lookup. For a remote HTTPS authority supply credentials from its approved credential store instead. The scripts sign in as the operator's master-realm administrator `admin`; `KEYCLOAK_ADMIN_PASSWORD` comes from Secret `kamiwaza/kamiwaza-user-admin` key `password`. `LDAP_BIND_PASSWORD` comes from Secret `ldap/openldap-secret` key `federation-bind-password`. On the local forward, both are read with `kubectl` when not exported. Unverified TLS is not permitted.

### 6b. Admin Console parity

Add provider **Enterprise LDAP** and mirror the URL, bind DN, users DN, and object classes from `ldap-provider.json`. Keep **Edit mode** on `READ_ONLY` and **Sync registrations** off. Use **Test connection** and **Test authentication** before saving.

---

## 7. Mapping summary

| Directory                                           | Keycloak                                                                         |
| --------------------------------------------------- | -------------------------------------------------------------------------------- |
| `uid`                                               | username                                                                         |
| `mail`                                              | `email`                                                                          |
| `givenName`                                         | `firstName`                                                                      |
| `sn`                                                | `lastName`                                                                       |
| Groups under `ou=groups` (`groupOfNames`, `member`) | Imported groups; `user` / `admin` mapped to realm roles **`user`** / **`admin`** |

No mapper assigns a group, role, or tenant the directory does not state. A user who is in no directory group arrives with no group, which is the directory's answer rather than a default this example invents.

---

## 8. Sync, login test, validate

1. Keycloak: **User federation → Enterprise LDAP → Synchronize all users**.
2. Confirm `alice`, `bob` and `carol` each belong to the new federation.
3. Log in through Keycloak as **`alice`** with the generated `demo-user-password`.
4. Inspect the access token from an approved application client that includes the `roles` scope and the realm-role mapper. Alice's `realm_access.roles` should include **`user`** and **`admin`**. Bob and Carol should have **`user`** but not **`admin`**. The administrative `admin-cli` client can omit role claims even after a successful sign-in. Do not change realm grants to compensate for missing client scopes.

```bash
(cd keycloak-federation && bash validate-keycloak-ldap.sh)
```

`validate-keycloak-ldap.sh` checks that the live provider still reports `editMode: READ_ONLY`, `syncRegistrations: false`, and the read-only bind account — a configuration that drifted in the Admin Console is caught here.

---

## 9. Adding users (`ldap-samples/user-template.ldif`)

### Verify the directory Pod

Use this block for both a standalone bind and a user addition. Set `EXPECTED_CONTEXT`, `LDAP_NS_UID` and `LDAP_DEPLOYMENT_UID` from the original lab record. Keep the lab exclusive. Stop if the Pod changes.

```bash
set -euo pipefail
lab=(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=30s -n ldap)
lab_pod() {
  local pod rs
  test "$(kubectl config current-context)" = "$EXPECTED_CONTEXT" || return 1
  test "$("${lab[@]}" get namespace ldap -o jsonpath='{.metadata.uid}')" = "${LDAP_NS_UID:?}" || return 1
  test "$("${lab[@]}" get deployment openldap -o jsonpath='{.metadata.uid}')" = "${LDAP_DEPLOYMENT_UID:?}" || return 1
  pod=$("${lab[@]}" get pods -l app=openldap -o json | jq -ec '
    select(.items|length==1) | .items[0] | select(.metadata.deletionTimestamp==null and
      any(.status.containerStatuses[]; .name=="openldap" and .ready==true))') || return 1
  rs=$(jq -ec '.metadata.ownerReferences[] | select(.controller and .kind=="ReplicaSet")' <<<"$pod") || return 1
  "${lab[@]}" get replicaset "$(jq -er .name <<<"$rs")" -o json |
    jq -e --argjson rs "$rs" --arg owner "$LDAP_DEPLOYMENT_UID" '
      .metadata.uid==$rs.uid and any(.metadata.ownerReferences[]; .controller and .kind=="Deployment" and .uid==$owner)' >/dev/null || return 1
  jq -er '[.metadata.name,.metadata.uid] | @tsv' <<<"$pod"
}
original=$(lab_pod)
read -r pod uid <<<"$original"
test -n "${uid:?}"
```

### Create one user

Copy `ldap-samples/user-template.ldif` to `MY.ldif`, replace its placeholders and omit the `demo-engineering` block unless that group exists. Review every change. Set `NEW_LDAP_UID` to the approved new login before starting. This procedure accepts the template's plain, unfolded fields only. The first entry must add this exact DN. The remaining entries can only add this user to the template groups. On partial failure, inspect the existing entry and group memberships before deciding how to recover. Never reset an existing user's password as a retry.

```bash
[[ ${NEW_LDAP_UID:?} =~ ^[a-z][a-z0-9_-]{0,30}$ ]]
dn="uid=$NEW_LDAP_UID,ou=people,dc=kamiwaza,dc=local"
ldif=$(<MY.ldif)
awk -v dn="$dn" -v login="$NEW_LDAP_UID" '
  /^#/ || /^$/ {next}
  /^dn:/ {n++; line=0}
  {line++}
  n==0 || n>3 || /^ / || /[<>\r]/ {exit 1}
  n==1 {
    if (line==1 && $0!="dn: " dn) exit 1
    if (line==2 && $0!="changetype: add") exit 1
    if ($1=="uid:") {if ($2!=login || NF!=2) exit 1; seen++}
    next
  }
  {group=(n==2 ? "user" : "demo-engineering")
   expected[1]="dn: cn=" group ",ou=groups,dc=kamiwaza,dc=local"
   expected[2]="changetype: modify"; expected[3]="add: member"; expected[4]="member: " dn
   expected[5]="-"; expected[6]="add: memberUid"; expected[7]="memberUid: " login
   if ($0!=expected[line]) exit 1}
  END {if (seen!=1 || n<2 || line!=7) exit 1}' <<<"$ldif"
remote="/tmp/${uid:?}.${RANDOM}.${RANDOM}.ldif"
clean_ldif() {
  test "$(lab_pod)" = "$original" || return 1
  "${lab[@]}" exec "$pod" -c openldap -- rm -f "$remote"
}
(
  test "$(lab_pod)" = "$original"
  trap clean_ldif EXIT
  "${lab[@]}" exec -i "$pod" -c openldap -- sh -c 'umask 077; set -C; cat >"$1"' sh "$remote" <<<"$ldif"
  test "$(lab_pod)" = "$original"
  "${lab[@]}" exec -it "$pod" -c openldap -- ldapmodify -x -W -H ldap://127.0.0.1:389 \
    -D "cn=admin,dc=kamiwaza,dc=local" -f "$remote"
  clean_ldif
  trap - EXIT
)
test "$(lab_pod)" = "$original"
"${lab[@]}" exec -it "$pod" -c openldap -- ldapsearch -x -LLL -W -H ldap://127.0.0.1:389 \
  -D "cn=admin,dc=kamiwaza,dc=local" -s base -b "$dn" "(uid=$NEW_LDAP_UID)" dn |
  tr -d '\r' | grep -Fx "dn: $dn"
test "$(lab_pod)" = "$original"
"${lab[@]}" exec -it "$pod" -c openldap -- ldappasswd -x -W -H ldap://127.0.0.1:389 \
  -D "cn=admin,dc=kamiwaza,dc=local" -S "$dn"
```

Enter the manager password at the `-W` prompt. `ldappasswd -S` also prompts for the new password. Do not put passwords in command arguments or the LDIF.

Then Keycloak: **Synchronize changed users**.

---

## 10. Production alignment

- `ldaps://`, or `ldap://` with StartTLS required. The lab directory serves neither; see `auth-profile-fragment.yaml` for the shape a real directory takes.
- A read-only bind account, as here, and a credential from your own secret store rather than a local file.
- Declare the directory as a `Directory` egress destination so the platform's policy-aware dialer bounds which host and port the federation may reach.
- Document the synchronization interval and what happens when a person leaves the organisation: with `editMode: READ_ONLY`, the directory is the answer to that question.

---

## 11. Troubleshooting

| Symptom                             | Check                                                                                                                                                                                                                                                 |
| ----------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Bootstrap Job fails                 | `kubectl logs -n ldap job/ldap-bootstrap-import` — directory readiness, ConfigMap `openldap-bootstrap`, and the four Secret keys.                                                                                                                     |
| Job fails on the read-only proof    | The bind account can write. Check that the access rule inserted at step 4 above was not replaced, and that the account is not the directory manager.                                                                                                  |
| Federation reads nothing            | The bind account has no read access, which the directory reports as `No such object` rather than as a permission error. Delete the completed Job and re-apply so it grants the access again.                                                          |
| `0 users` synced                    | Empty directory, or the users DN and object classes do not match `ldap-provider.json`. `ldapsearch` on `ou=people` as the bind account.                                                                                                               |
| TLS errors from workstation scripts | Check the approved Service DNS name, CA and installation key pin.                                                                                                                                                                                     |
| DNS: FQDNs resolve to the wrong IP  | Clusters whose node search domain has a wildcard record can hijack `*.svc.cluster.local` under the default `ndots:5`. The Job sets `dnsConfig.options: [{name: ndots, value: "1"}]` and the FQDN carries a trailing dot to force absolute resolution. |

---

## 12. Observe Kamiwaza auth (optional)

```bash
kubectl logs -n kamiwaza deployment/core-api --tail=200 | \
  awk '/forwardauth|User headers:|Auth success for user/{print}'
```
