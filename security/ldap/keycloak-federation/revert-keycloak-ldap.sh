#!/usr/bin/env bash
# Revert declarative LDAP user federation (removes only resources described in manifest.json).
#
# Order: group->role mappings listed in manifest -> LDAP mappers listed in manifest
# -> optional remove-imported-users -> LDAP provider.
#
# Requires Bash, curl 7.84+ and jq. Follow the verified transport and
# credential procedure in ../docs/OPERATOR_GUIDE.md before running.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=/dev/null
source "${ROOT}/keycloak-declarative-common.sh"

kc_decl_load_env revert

require_cmd curl
require_cmd jq
load_manifest

echo "Reverting Keycloak LDAP federation from ${DECL_ROOT} (realm: $(realm_name))..."
echo "  KEYCLOAK_URL=${KEYCLOAK_URL}"

TOKEN="$(get_access_token)"
RID="$(realm_internal_id "$TOKEN")"
LDAP_CID="$(find_ldap_component_id "$TOKEN" "$RID")"

receipt="${FEDERATION_STATE:?Set the private apply receipt directory}"
if [[ -z $LDAP_CID || ! -f $receipt/grants || ! -f $receipt/provider ]]; then
  echo 'Missing provider or apply receipt. Refusing teardown.' >&2
  exit 1
fi
expected=$(federation_identity)
if [[ $expected != "$(<"$receipt/provider")" ]]; then
  # Old loopback receipts predate installation-specific TLS. Require explicit
  # reconciliation with the independent creation record, never a live lookup.
  [[ $KEYCLOAK_URL == https://localhost:8443 && ${APPROVED_LEGACY_PROVIDER:-} == "$LDAP_CID" && ${APPROVED_LEGACY_REALM:-} == "$RID" ]] || {
    echo 'Provider identity changed. Refusing teardown.' >&2
    exit 1
  }
  jq -e --arg realm "$RID" --arg provider "$LDAP_CID" '
    .=={url:"https://localhost:8443",realm:$realm,provider:$provider}' "$receipt/provider" >/dev/null
  if [[ ! -e $receipt/pinned-provider ]]; then
    (
      set -C
      printf '%s\n' "$expected" >"$receipt/pinned-provider"
    )
  fi
  [[ $(<"$receipt/pinned-provider") == "$expected" ]] || exit 1
fi
remove_recorded_grants "$TOKEN"

# Delete mappers (children first). Reverse index loop for bash 3.2 (no mapfile).
_mapper_len="$(jq '.mappers | length' "$_MNF")"
for ((idx = _mapper_len - 1; idx >= 0; idx--)); do
  row="$(jq -c ".mappers[${idx}]" "$_MNF")"
  mname="$(echo "$row" | jq -r .name)"
  mid="$(find_mapper_component_id "$TOKEN" "$LDAP_CID" "$mname")"
  if [[ -n $mid ]]; then
    kc_expect_status 204 -X DELETE "$(kc_admin_api)/realms/$(realm_name)/components/${mid}" \
      -H @<(printf 'Authorization: Bearer %s\n' "$TOKEN") >/dev/null
    kc_expect_status 404 "$(kc_admin_api)/realms/$(realm_name)/components/${mid}" \
      -H @<(printf 'Authorization: Bearer %s\n' "$TOKEN")
    echo "  deleted mapper: ${mname} (${mid})"
  else
    echo "  mapper not present: ${mname}"
  fi
done

if [[ ${REVERT_SKIP_REMOVE_IMPORTED_USERS:-} == "1" ]]; then
  echo "  skipping remove-imported-users (REVERT_SKIP_REMOVE_IMPORTED_USERS=1)"
elif [[ $removal_enabled == true ]]; then
  echo "  removing users imported from this provider..."
  if ! kc_expect_status 204 -X POST \
    "$(kc_admin_api)/realms/$(realm_name)/user-storage/${LDAP_CID}/remove-imported-users" \
    -H @<(printf 'Authorization: Bearer %s\n' "$TOKEN") \
    -H "Content-Type: application/json" \
    -d '{}' >/dev/null; then
    echo "  remove-imported-users failed; provider retained" >&2
    exit 1
  fi
fi

kc_expect_status 204 -X DELETE "$(kc_admin_api)/realms/$(realm_name)/components/${LDAP_CID}" \
  -H @<(printf 'Authorization: Bearer %s\n' "$TOKEN") >/dev/null
kc_expect_status 404 "$(kc_admin_api)/realms/$(realm_name)/components/${LDAP_CID}" \
  -H @<(printf 'Authorization: Bearer %s\n' "$TOKEN")
echo "  deleted LDAP provider: $(ldap_provider_name) (${LDAP_CID})"
echo "Done."
