#!/usr/bin/env bash
# Apply declarative LDAP user federation to Keycloak (create only).
#
# Requires: bash, curl, jq
#
# Defaults (export before running to override):
#   KEYCLOAK_URL              required; for local lookup use https://localhost:8443 (kubectl -n kamiwaza port-forward svc/keycloak 8443:443)
#   KEYCLOAK_ADMIN_PASSWORD   local forward only: from kubectl secret kamiwaza/kamiwaza-user-admin when unset and kubectl works
#   LDAP_BIND_PASSWORD        read-only federation bind credential; from kubectl secret
#                             ldap/openldap-secret key federation-bind-password when unset
#
# Optional:
#   KEYCLOAK_ADMIN            default admin
#   KEYCLOAK_TOKEN_REALM      default master
#   KEYCLOAK_INSECURE_TLS=1   skip TLS verify (local dev when CA is not in system trust store)
#
# Usage:
#   KEYCLOAK_URL=https://localhost:8443 ./apply-keycloak-ldap.sh
#   # For a remote authority, first select its administrator and approved directory credentials.
#   export KEYCLOAK_URL=https://other.example
#   unset KEYCLOAK_INSECURE_TLS  # Verify the remote server using its trusted CA.
#   ./apply-keycloak-ldap.sh

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=/dev/null
source "${ROOT}/keycloak-declarative-common.sh"

kc_decl_load_env apply

require_cmd curl
require_cmd jq
load_manifest

check_sync() {
  local sync_json=$1 counts
  counts=$(jq -ec 'select([.added,.updated,.failed] | all(type=="number" and .>=0 and floor==.)) |
    {added,updated,failed}' <<<"$sync_json") || {
    echo 'Invalid sync result. Keep the receipt and review the realm.' >&2
    return 1
  }
  echo "$counts"
  jq -e '.failed==0' <<<"$counts" >/dev/null || {
    echo 'Incomplete sync. Keep the receipt and reconcile the users and grants.' >&2
    return 1
  }
  jq -e '.added==0 and .updated==0' <<<"$counts" >/dev/null || return 0
  cat <<EOF >&2

  note: sync reported 0 imported / 0 updated users. Common causes:
    - LDAP has no users under ou=people yet (wait for ldap-bootstrap-import Job, or ldapadd ldap-samples/bootstrap.ldif from security/ldap per docs/OPERATOR_GUIDE.md).
    - OpenLDAP is not in this cluster (expect openldap.ldap.svc.cluster.local).
    - User DN / object classes do not match the LDAP provider (see ldap-provider.json).

  Run the interactive reader check in security/ldap/README.md under Verify. Keep the apply receipt.
EOF
  return 1
}

echo "Applying Keycloak LDAP federation from ${DECL_ROOT} (realm: $(realm_name))..."
echo "  KEYCLOAK_URL=${KEYCLOAK_URL}"

TOKEN="$(get_access_token)"
RID="$(realm_internal_id "$TOKEN")"
LDAP_NAME="$(ldap_provider_name)"
LDAP_CID="$(find_ldap_component_id "$TOKEN" "$RID")"

if [[ -n $LDAP_CID ]]; then
  echo 'Provider already exists. No changes made.' >&2
  exit 1
fi
check_fixture_groups "$TOKEN"
umask 077
mkdir "${FEDERATION_STATE:?Set a new private receipt directory outside the checkout}"
: >"$FEDERATION_STATE/grants"
# Only the creation response identifies the provider created by this request.
BODY=$(build_ldap_component_body "$RID")
location=$(kc_curl -fsS -X POST "$(kc_admin_api)/realms/$(realm_name)/components" \
  -H @<(printf 'Authorization: Bearer %s\n' "$TOKEN") -H 'Content-Type: application/json' \
  --data-binary @- -o /dev/null -w '%header{location}' <<<"$BODY")
unset BODY
LDAP_CID=${location##*/}
[[ $LDAP_CID =~ ^[a-zA-Z0-9_-]+$ ]] || {
  echo 'Missing creation ID. Inspect the realm before continuing.' >&2
  exit 1
}
federation_identity >"$FEDERATION_STATE/provider"
[[ $(find_ldap_component_id "$TOKEN" "$RID") == "$LDAP_CID" ]] || exit 1

_mapper_count="$(jq '.mappers | length' "$_MNF")"
echo "  applying ${_mapper_count} user federation mapper(s) (includes group-ldap-mapper for LDAP groups → Keycloak groups)..."
while IFS= read -r row; do
  [[ -z $row ]] && continue
  f="$(echo "$row" | jq -r .file)"
  apply_mapper "$TOKEN" "$LDAP_CID" "$f"
done < <(jq -c '.mappers[]' "$_MNF")

verify_federation_mappers_present "$TOKEN" "$LDAP_CID" || exit 1

echo "  applying declared group->realm role mappings..."
apply_declared_group_role_mappings "$TOKEN"
verify_declared_group_role_mappings "$TOKEN" || exit 1

if [[ $sync_enabled == true ]]; then
  echo "  running user sync ($(mnf '.apply.sync_action // "triggerFullSync"'))..."
  SYNC_JSON="$(run_full_sync "$TOKEN" "$LDAP_CID")"
  check_sync "$SYNC_JSON"
  verify_fixture_users "$TOKEN" "$LDAP_CID"
fi

echo "Done."
