# shellcheck shell=bash
# Shared helpers for apply-keycloak-ldap.sh and revert-keycloak-ldap.sh.
# Requires: bash, curl, jq

set -euo pipefail

DECL_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export DECL_ROOT

manifest_path() {
  echo "${DECL_ROOT}/manifest.json"
}

load_manifest() {
  local mf
  mf="$(manifest_path)"
  [[ -f $mf ]] || {
    echo "error: missing ${mf}" >&2
    exit 1
  }
  export _MNF="$mf"
  jq -e '(.apply | if has("sync_after_apply") then (.sync_after_apply | type == "boolean") else true end) and
    (.revert | if has("remove_imported_users_before_delete") then (.remove_imported_users_before_delete | type == "boolean") else true end)' "$mf" >/dev/null
  sync_enabled=$(mnf '.apply | if has("sync_after_apply") then .sync_after_apply else true end')
  removal_enabled=$(mnf '.revert | if has("remove_imported_users_before_delete") then .remove_imported_users_before_delete else true end')
}

mnf() {
  jq -r "$1" "$_MNF"
}

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || {
    echo "error: required command not found: $1" >&2
    exit 1
  }
}

kc_curl() {
  local transport=()
  if [[ ${KEYCLOAK_URL:?} == https://localhost:8443 ]]; then
    transport=(--noproxy '*' --cacert "${KEYCLOAK_CA:?}" --pinnedpubkey "${KEYCLOAK_PIN:?}"
      --connect-to "${KEYCLOAK_SERVICE_DNS:?}:443:127.0.0.1:8443")
  fi
  # Bash 3.2 treats an empty array expansion as unbound under set -u.
  curl -q --connect-timeout 5 --max-time 120 ${transport[@]+"${transport[@]}"} "$@"
}

check_forward_target() {
  local namespace=${KAMIWAZA_NAMESPACE:-kamiwaza}
  [[ $(kubectl config current-context) == "${EXPECTED_CONTEXT:?}" ]] || return 1
  [[ $(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace "$namespace" -o jsonpath='{.metadata.uid}') == "${PLATFORM_NS_UID:?}" ]] || return 1
  [[ $(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s get namespace ldap -o jsonpath='{.metadata.uid}') == "${LDAP_NS_UID:?}" ]] || return 1
}

kc_decl_load_env() {
  local mode="${1:-apply}" namespace="${KAMIWAZA_NAMESPACE:-kamiwaza}"
  [[ ${KEYCLOAK_URL:?Select the approved HTTPS authority} == https://* ]] || return 1
  [[ -z ${KEYCLOAK_INSECURE_TLS:-} ]] || {
    echo 'Unverified TLS is not supported' >&2
    return 1
  }
  if [[ $KEYCLOAK_URL == https://localhost:8443 ]]; then
    check_forward_target || return 1
    [[ ${KEYCLOAK_SERVICE_DNS:?} =~ ^[a-z0-9.-]+$ && ${KEYCLOAK_PIN:?} =~ ^sha256//[A-Za-z0-9+/]{43}=$ ]] || return 1
    kc_curl -fsS -o /dev/null "$(kc_admin_base)/realms/master" || return 1
    if [[ -z ${KEYCLOAK_ADMIN_PASSWORD:-} ]]; then
      KEYCLOAK_ADMIN_PASSWORD=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n "$namespace" get secret kamiwaza-user-admin -o jsonpath='{.data.password}' | base64 -d) || return 1
    fi
    if [[ $mode == apply && -z ${LDAP_BIND_PASSWORD:-} ]]; then
      LDAP_BIND_PASSWORD=$(kubectl --context "$EXPECTED_CONTEXT" --request-timeout=15s -n ldap get secret openldap-secret -o jsonpath='{.data.federation-bind-password}' | base64 -d) || return 1
    fi
  fi
  : "${KEYCLOAK_ADMIN_PASSWORD:?Supply the administrator credential for this authority}"
  if [[ $mode == apply ]]; then
    : "${LDAP_BIND_PASSWORD:?Supply the approved directory reader credential}"
  fi
}

# Base URL with no trailing slash (e.g. https://localhost:8443)
kc_admin_base() {
  local u="${KEYCLOAK_URL:-}"
  if [[ $u == https://localhost:8443 ]]; then u="https://${KEYCLOAK_SERVICE_DNS:?}"; fi
  u="${u%/}"
  [[ -n $u ]] || {
    echo "error: KEYCLOAK_URL is not set (example: https://localhost:8443)" >&2
    exit 1
  }
  echo "$u"
}

kc_token_url() {
  local realm="${KEYCLOAK_TOKEN_REALM:-master}"
  echo "$(kc_admin_base)/realms/${realm}/protocol/openid-connect/token"
}

kc_admin_api() {
  echo "$(kc_admin_base)/admin"
}

get_access_token() {
  local user pass
  user="${KEYCLOAK_ADMIN:-admin}"
  pass="${KEYCLOAK_ADMIN_PASSWORD:-}"
  [[ -n $pass ]] || {
    echo "error: KEYCLOAK_ADMIN_PASSWORD is not set" >&2
    exit 1
  }
  local resp
  resp="$(kc_curl -sS -X POST "$(kc_token_url)" \
    -H "Content-Type: application/x-www-form-urlencoded" \
    -d "client_id=admin-cli" \
    --data-urlencode "username=${user}" \
    --data-urlencode password@<(printf '%s' "$pass") \
    -d "grant_type=password")"
  local tok
  tok="$(echo "$resp" | jq -r '.access_token // empty')"
  [[ -n $tok && $tok != "null" ]] || {
    echo "error: failed to obtain admin access_token (check URL, realm, and credentials)" >&2
    exit 1
  }
  echo "$tok"
}

realm_name() {
  mnf '.realm'
}

realm_internal_id() {
  local token="$1"
  kc_curl -sS -f "$(kc_admin_api)/realms/$(realm_name)" \
    -H @<(printf 'Authorization: Bearer %s\n' "$token") | jq -er '.id | strings | select(length > 0)'
}

ldap_provider_name() {
  mnf '.ldap_provider.name'
}

ldap_provider_type() {
  mnf '.ldap_provider.provider_type'
}

kc_read_array() {
  local response
  response=$(kc_curl -sS -w '\n%{http_code}' "$@") || return 1
  [[ ${response##*$'\n'} == 200 ]] || return 1
  jq -ec 'arrays | select(all(.[]; (.id|type)=="string"))' <<<"${response%$'\n'*}"
}

find_ldap_component_id() {
  local token="$1" realm_id="$2"
  local name
  name="$(ldap_provider_name)"
  kc_read_array -G "$(kc_admin_api)/realms/$(realm_name)/components" \
    -H @<(printf 'Authorization: Bearer %s\n' "$token") \
    --data-urlencode "parent=${realm_id}" \
    --data-urlencode "type=$(ldap_provider_type)" |
    jq -r --arg n "$name" '[.[] | select(.name==$n)] | if length>1 then error("Ambiguous LDAP provider") else .[0].id // empty end'
}

find_mapper_component_id() {
  local token="$1" ldap_cid="$2" mname="$3"
  kc_read_array -G "$(kc_admin_api)/realms/$(realm_name)/components" \
    -H @<(printf 'Authorization: Bearer %s\n' "$token") \
    --data-urlencode "parent=${ldap_cid}" \
    --data-urlencode "type=org.keycloak.storage.ldap.mappers.LDAPStorageMapper" |
    jq -r --arg n "$mname" '[.[] | select(.name==$n)] | if length>1 then error("Ambiguous LDAP mapper") else .[0].id // empty end'
}

ldap_bind_password() {
  local p="${LDAP_BIND_PASSWORD:-}"
  [[ -n $p ]] || {
    echo "error: LDAP_BIND_PASSWORD is not set (read-only federation bind credential)" >&2
    exit 1
  }
  echo "$p"
}

build_ldap_component_body() {
  local realm_id="$1"
  local cfg_file
  cfg_file="${DECL_ROOT}/$(jq -r '.ldap_provider.config_file' "$_MNF")"
  [[ -f $cfg_file ]] || {
    echo "error: missing ldap config file: ${cfg_file}" >&2
    exit 1
  }
  local pw
  pw="$(ldap_bind_password)"
  jq --arg pid "$realm_id" --rawfile pw <(printf '%s' "$pw") \
    '. + {parentId: $pid} | .config += {bindCredential: [$pw]}' \
    "$cfg_file"
}

federation_identity() {
  jq -nc --arg url "$(kc_admin_base)" --arg realm "$RID" --arg provider "${LDAP_CID:?}" \
    '{url:$url,realm:$realm,provider:$provider}'
}

verify_mapper() {
  local token=$1 parent=$2 path=$3 name id response
  name=$(jq -er .name "$path") || return 1
  id=$(find_mapper_component_id "$token" "$parent" "$name") || return 1
  [[ -n $id ]] || return 1
  response=$(kc_curl -sS -w '\n%{http_code}' "$(kc_admin_api)/realms/$(realm_name)/components/$id" \
    -H @<(printf 'Authorization: Bearer %s\n' "$token")) || return 1
  [[ ${response##*$'\n'} == 200 ]] || return 1
  jq -e --arg id "$id" --arg parent "$parent" --slurpfile expected "$path" '
    . as $live | $expected[0] as $want |
    .id==$id and .parentId==$parent and .name==$want.name and
    .providerId==$want.providerId and .providerType==$want.providerType and
    all($want.config|to_entries[]; $live.config[.key]==.value)' <<<"${response%$'\n'*}" >/dev/null
}

verify_federation_mappers() {
  local file files
  # Read the list first: a failed jq inside a process substitution would end the loop silently.
  files=$(jq -er '.mappers | arrays | select(length>0) | .[].file | strings' "$_MNF") || {
    echo "No mappers declared in $_MNF" >&2
    return 1
  }
  while read -r file; do
    verify_mapper "$1" "$2" "$DECL_ROOT/$file" || {
      echo "Missing or changed mapper: $file" >&2
      return 1
    }
  done <<<"$files"
}

apply_mapper() {
  local token="$1" ldap_cid="$2" mapper_file_rel="$3"
  local path="${DECL_ROOT}/${mapper_file_rel}"
  [[ -f $path ]] || {
    echo "error: missing mapper file: ${path}" >&2
    exit 1
  }
  local mname
  mname="$(jq -r .name "$path")"
  echo "  applying federation mapper: ${mname} (${mapper_file_rel})"
  local existing_id
  existing_id="$(find_mapper_component_id "$token" "$ldap_cid" "$mname")"
  local body
  body="$(jq --arg pid "$ldap_cid" '. + {parentId: $pid}' "$path")"
  if [[ -n $existing_id ]]; then
    local current merged
    current="$(kc_curl -sS -f "$(kc_admin_api)/realms/$(realm_name)/components/${existing_id}" \
      -H @<(printf 'Authorization: Bearer %s\n' "$token"))"
    merged="$(echo "$current" | jq --argjson d "$body" \
      '.name = $d.name | .providerId = $d.providerId | .providerType = $d.providerType | .parentId = $d.parentId | .config = $d.config')"
    kc_expect_status 204 -X PUT "$(kc_admin_api)/realms/$(realm_name)/components/${existing_id}" \
      -H @<(printf 'Authorization: Bearer %s\n' "$token") \
      -H "Content-Type: application/json" \
      --data-binary @- <<<"$merged" >/dev/null

  else
    kc_expect_status 201 -X POST "$(kc_admin_api)/realms/$(realm_name)/components" \
      -H @<(printf 'Authorization: Bearer %s\n' "$token") \
      -H "Content-Type: application/json" \
      --data-binary @- <<<"$body" >/dev/null

  fi
}

verify_fixture_users() {
  local token=$1 provider=$2 user
  for user in alice bob carol; do
    if ! kc_curl -fsS -G "$(kc_admin_api)/realms/$(realm_name)/users" \
      -H @<(printf 'Authorization: Bearer %s\n' "$token") \
      --data-urlencode "username=$user" --data-urlencode exact=true |
      jq -e --arg id "${provider:?}" --arg username "$user" '
        length==1 and .[0].username==$username and .[0].federationLink==$id' >/dev/null; then
      echo "Incomplete federation for $user. Keep the apply receipt." >&2
      return 1
    fi
  done
}

run_full_sync() {
  local token="$1" ldap_cid="$2"
  local action
  action="$(mnf '.apply.sync_action // "triggerFullSync"')"
  kc_curl -sS -f -X POST \
    "$(kc_admin_api)/realms/$(realm_name)/user-storage/${ldap_cid}/sync?action=${action}" \
    -H @<(printf 'Authorization: Bearer %s\n' "$token") \
    -H "Content-Type: application/json" \
    -d '{}'
}

manifest_has_group_role_mappings() {
  [[ "$(jq 'has("group_role_mappings") and (.group_role_mappings | type == "array") and (.group_role_mappings | length > 0)' "$_MNF")" == "true" ]]
}

group_path_from_name() {
  local name="$1"
  if [[ $name == /* ]]; then
    echo "$name"
  else
    echo "/${name}"
  fi
}

find_group_id_by_path() {
  local token="$1" group_path="$2"
  local enc
  enc="$(jq -rn --arg v "$group_path" '$v|@uri')"
  local resp
  resp="$(kc_curl -sS "$(kc_admin_api)/realms/$(realm_name)/group-by-path/${enc}" \
    -H @<(printf 'Authorization: Bearer %s\n' "$token") || true)"
  echo "$resp" | jq -r '.id // empty' 2>/dev/null || true
}

# The administrator supplies empty, isolated fixture groups. Never adopt members.
# One "name<TAB>id" line per checked group; no associative array, for Bash 3.2.
fixture_groups=
check_fixture_groups() {
  local token=$1 name gid endpoint path
  while read -r name; do
    gid=$(find_group_id_by_path "$token" "$(group_path_from_name "$name")")
    [[ $gid =~ ^[a-zA-Z0-9_-]+$ ]] || {
      echo "Missing fixture group: $name" >&2
      return 1
    }
    path="$(kc_admin_api)/realms/$(realm_name)/groups/$gid"
    for endpoint in 'members?max=1' 'children?max=1' role-mappings; do
      if ! kc_curl -fsS "$path/$endpoint" -H @<(printf 'Authorization: Bearer %s\n' "$token") | jq -e --arg check "$endpoint" '
        if $check == "role-mappings" then
          type == "object" and (.realmMappings == null or .realmMappings == []) and
          (.clientMappings == null or .clientMappings == {})
        else . == [] end' >/dev/null; then
        echo "Require empty group without children, client roles or realm roles: $name" >&2
        return 1
      fi
    done
    fixture_groups+=$name$'\t'$gid$'\n'
  done < <(jq -r '.group_role_mappings[].group_name' "$_MNF" | sort -u)
}

find_realm_role_representation_by_name() {
  local token="$1" role_name="$2"
  local enc
  enc="$(jq -rn --arg v "$role_name" '$v|@uri')"
  local resp
  resp="$(kc_curl -sS "$(kc_admin_api)/realms/$(realm_name)/roles/${enc}" \
    -H @<(printf 'Authorization: Bearer %s\n' "$token") || true)"
  if [[ "$(echo "$resp" | jq -r '.name // empty' 2>/dev/null || true)" == "$role_name" ]]; then
    echo "$resp"
  fi
}

ensure_group_has_realm_role() {
  local token="$1" group_name="$2" role_name="$3"
  local gpath gid checked role_rep role_id has_role
  gpath="$(group_path_from_name "$group_name")"
  gid="$(find_group_id_by_path "$token" "$gpath")"
  [[ -n $gid ]] || {
    echo "error: Keycloak group not found for mapping: ${group_name} (path ${gpath})" >&2
    return 1
  }
  checked=$(awk -F'\t' -v name="$group_name" '$1 == name { print $2 }' <<<"$fixture_groups")
  [[ -n $checked && $gid == "$checked" ]] || {
    echo "error: group ${group_name} was not checked in preflight" >&2
    return 1
  }
  role_rep="$(find_realm_role_representation_by_name "$token" "$role_name")"
  role_id="$(echo "$role_rep" | jq -r '.id // empty')"
  [[ -n $role_id ]] || {
    echo "error: required realm role missing: ${role_name} (mapping ${group_name} -> ${role_name})" >&2
    return 1
  }
  has_role="$(kc_curl -sS -f "$(kc_admin_api)/realms/$(realm_name)/groups/${gid}/role-mappings/realm" \
    -H @<(printf 'Authorization: Bearer %s\n' "$token") | jq -r --arg rn "$role_name" 'any(.[]; .name == $rn)')"
  if [[ $has_role == "true" ]]; then
    echo "  role mapping already present: ${group_name} -> ${role_name}"
    return 0
  fi
  # Record the grant before requesting it: a timeout can hide an applied grant,
  # and revert skips recorded grants that are absent.
  jq -nc --arg group "$gid" --arg role "$role_id" --arg name "$role_name" \
    '{group:$group,role:$role,name:$name}' >>"$FEDERATION_STATE/grants" || return 1
  kc_curl -sS -f -X POST "$(kc_admin_api)/realms/$(realm_name)/groups/${gid}/role-mappings/realm" \
    -H @<(printf 'Authorization: Bearer %s\n' "$token") \
    -H "Content-Type: application/json" \
    -d "[${role_rep}]" >/dev/null
  echo "  added role mapping: ${group_name} -> ${role_name}"
}

apply_declared_group_role_mappings() {
  local token="$1"
  manifest_has_group_role_mappings || {
    echo "  no group->realm role mappings declared in manifest"
    return 0
  }
  local row gname rname
  while IFS= read -r row; do
    [[ -z $row ]] && continue
    gname="$(echo "$row" | jq -r '.group_name')"
    rname="$(echo "$row" | jq -r '.realm_role_name')"
    ensure_group_has_realm_role "$token" "$gname" "$rname"
  done < <(jq -c '.group_role_mappings[]' "$_MNF")
}

verify_declared_group_role_mappings() {
  local token="$1"
  manifest_has_group_role_mappings || return 0
  local missing=0
  local row gname rname gpath gid has_role
  while IFS= read -r row; do
    [[ -z $row ]] && continue
    gname="$(echo "$row" | jq -r '.group_name')"
    rname="$(echo "$row" | jq -r '.realm_role_name')"
    gpath="$(group_path_from_name "$gname")"
    gid="$(find_group_id_by_path "$token" "$gpath")"
    if [[ -z $gid ]]; then
      echo "error: verify failed, group not found: ${gname} (path ${gpath})" >&2
      missing=1
      continue
    fi
    has_role="$(kc_curl -sS -f "$(kc_admin_api)/realms/$(realm_name)/groups/${gid}/role-mappings/realm" \
      -H @<(printf 'Authorization: Bearer %s\n' "$token") | jq -r --arg rn "$rname" 'any(.[]; .name == $rn)')"
    if [[ $has_role != "true" ]]; then
      echo "error: verify failed, mapping missing: ${gname} -> ${rname}" >&2
      missing=1
    fi
  done < <(jq -c '.group_role_mappings[]' "$_MNF")
  return "$missing"
}

kc_expect_status() {
  local expected="$1" status
  shift
  status=$(kc_curl -sS -o /dev/null -w '%{http_code}' "$@") || return 1
  [[ $status == "$expected" ]] || {
    echo "Unexpected Keycloak response: HTTP $status (expected $expected). Keep the receipt." >&2
    return 1
  }
}

recorded_mapping() {
  kc_read_array "$1" -H @<(printf 'Authorization: Bearer %s\n' "$2") |
    jq -ec --arg id "$3" '[.[] | select(.id==$id)]'
}

remove_recorded_grants() {
  local token="$1" row gid role body endpoint
  while IFS= read -r row; do
    gid=$(jq -er '.group' <<<"$row")
    role=$(jq -er '.role' <<<"$row")
    endpoint="$(kc_admin_api)/realms/$(realm_name)/groups/${gid}/role-mappings/realm"
    body=$(recorded_mapping "$endpoint" "$token" "$role")
    [[ $body != '[]' ]] || continue
    kc_expect_status 204 -X DELETE "$endpoint" \
      -H @<(printf 'Authorization: Bearer %s\n' "$token") -H 'Content-Type: application/json' \
      --data-binary @- <<<"$body"
    body=$(recorded_mapping "$endpoint" "$token" "$role")
    [[ $body == '[]' ]] || return 1
  done <"$FEDERATION_STATE/grants"
}
