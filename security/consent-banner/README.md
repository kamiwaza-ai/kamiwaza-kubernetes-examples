# Consent banner and pre-login consent gate

> [A private browser showed the agreement and both banners. The original settings matched after restoration.](../../VERIFICATION.md#consent-banner)

**Scenario:** turn on the pre-login consent gate and the top and bottom handling banners on an operator-managed platform. Core stores this configuration in its database, and an administrator sets it through the Core security API.

**Tags:** #security #compliance #core-api

## What you get

- A consent modal that every browser shows before login, with the HTML in [consent.html](consent.html).
- Top and bottom banners with the text and colors in [security-config.json](security-config.json).
- An audit record for each change and for each consent acceptance.

## How Core reads this configuration

Core reads consent and banner settings from two sources:

1. **Administrator-persisted values** in the Core database. `PUT /api/security/admin/config` writes them. An administrator token is required.
2. **Process overrides**: the `KAMIWAZA_SECURITY_*` environment variables and the file `$KAMIWAZA_ROOT/config/security/consent.html`. When set, they win over the persisted values.

The operator owns the `core-api` Deployment and sets no override, so this example uses source 1. See [Operator gap](#operator-gap).

## Files

| File                                         | Purpose                                                                                    |
| -------------------------------------------- | ------------------------------------------------------------------------------------------ |
| [consent.html](consent.html)                 | Consent modal body (HTML, at most 10,000 characters).                                      |
| [security-config.json](security-config.json) | The complete settings document. `consent_content` is filled from `consent.html` in step 3. |

`PUT` replaces the complete document. Every field above is part of it, and Core rejects unknown fields. Colors are six-digit hex codes. Banner text is at most 200 characters.

## Prerequisites

- A platform the operator reconciles in namespace `kamiwaza`, with `spec.components.identityAndAccess.enabled: true`.
- A short-lived administrator token from the approved sign-in flow for this exact installation. Do not extract the administrator password from a Kubernetes Secret.
- `kubectl`, `curl`, and `jq` on your workstation.
- Permission to change the platform's login experience. The change applies to every user of the platform. On a shared install, ask its owner first.

## Steps

1. **Verify the installation.** Require a dedicated HTTPS origin with a trusted CA and a certificate key pin approved for this installation. Do not use a shared hostname, a loopback forward, a self-discovered key or a redirect. Get the original context, namespace UID, platform name and UID, hostname and `sha256//…` pin from the independently verified installation record. Stop if the release has no such endpoint.

   ```bash
   set -euo pipefail
   set +x
   umask 077
   [[ ${CONSENT_HOST:?} =~ ^[a-z0-9.-]+$ && ${CONSENT_PIN:?} =~ ^sha256//[A-Za-z0-9+/]{43}=$ ]]
   API="https://$CONSENT_HOST/api"
   target=(kubectl --context "${EXPECTED_CONTEXT:?}" --request-timeout=15s -n kamiwaza)
   installation() {
     test "$("${target[@]}" get namespace kamiwaza -o jsonpath='{.metadata.uid}')" = "${CONSENT_NS_UID:?}" || return 1
     test "$("${target[@]}" get kamiwazaplatform "${PLATFORM_NAME:?}" -o jsonpath='{.metadata.uid}')" = "${PLATFORM_UID:?}" || return 1
     printf '%s\n' "$EXPECTED_CONTEXT" "$CONSENT_NS_UID" "$PLATFORM_NAME" "$PLATFORM_UID" "$API" "$CONSENT_PIN"
   }
   request() {
     curl -q --noproxy '*' --proto '=https' --pinnedpubkey "$CONSENT_PIN" -fsS --max-time 15 --location --max-redirs 0 "$@"
   }
   approved=$(installation)
   request "$API/security/public/config" | jq -e 'type=="object"' >/dev/null
   ```

2. **Authorize the request.** Paste only the scoped token at the hidden prompt. Do not save it with the recovery files.

   ```bash
   read -rsp 'Platform administrator token: ' TOKEN
   printf '\n'
   settings() {
     test "$(installation)" = "$approved" || return 1
     printf 'Authorization: Bearer %s\n' "${TOKEN:?}" |
       request -H @- "$@" "${API}/security/admin/config"
   }
   read_settings() {
     settings | jq -Se --slurpfile example security/consent-banner/security-config.json '
       del(.markings_enabled, .marking_top, .marking_bottom)
       | select(keys == ($example[0] | keys))
       | select((.consent_enabled | type) == "boolean" and (.banner_enabled | type) == "boolean")'
   }
   ```

3. **Save before writing.** Run from the repository root during an exclusive change window. The API replaces the whole document and does not offer a conditional write. Keep the protected recovery directory until you verify restoration.

   ```bash
   recovery=$(mktemp -d "${RECOVERY_ROOT:?set a protected persistent directory}/consent.XXXXXXXX")
   printf 'Recovery directory: %s\n' "$recovery"
   printf '%s\n' "$approved" >"$recovery/installation"
   read_settings > "$recovery/original.json"
   jq -Se --rawfile html security/consent-banner/consent.html '.consent_content = $html' \
     security/consent-banner/security-config.json > "$recovery/request.json"
   settings -X PUT -H 'Content-Type: application/json' --data-binary "@$recovery/request.json" >/dev/null
   read_settings > "$recovery/applied.json"
   cmp "$recovery/request.json" "$recovery/applied.json"
   ```

   Stop on any error. After an interrupted write, inspect the live settings and compare them to both saved documents before deciding whether to restore. Do not overwrite another administrator's change.

## Verification

```bash
# The public view that browsers read before login. No token is needed.
request "${API}/security/public/config" | jq '{consent_enabled, consent_button_label, banner_enabled, banner_top_text, banner_top_color}'

# The script the frontend and embedded apps load for the gate and the banners.
request -o /dev/null -w '%{http_code}\n' "${API}/security/embed.js"
```

Expect `consent_enabled` and `banner_enabled` to be `true` and `embed.js` to return `200`. These checks do not test the browser.

1. Open the platform in a new private browser window. Require **System Access Agreement** before sign-in.
2. Select **Accept**. Check for **DEMO** at both the top and bottom of the page.
3. Sign in with a test account. Check both banners again on **Home**.
4. Select **Logout** from the account menu. If the agreement reappears, select **Accept** again before checking for **Login**.

## Operator gap

Core also accepts this configuration as process overrides (`KAMIWAZA_SECURITY_CONSENT_ENABLED`, `KAMIWAZA_SECURITY_CONSENT_BUTTON_LABEL`, `KAMIWAZA_SECURITY_BANNER_*`, and the file `config/security/consent.html`). `KamiwazaPlatform` has no field for them, and the operator projects none into `core-api`. You cannot pin the consent gate in declarative configuration. A platform administrator can turn it off through the API.

The earlier version of this example mounted a ConfigMap through Helmfile values. The operator lifecycle does not read Helmfile values, so that path is removed.

## Cleanup

Keep the exclusive window through restoration. If necessary, repeat steps 1 and 2 and select the recorded recovery directory, not a new one. Stop on any failed request or comparison. A mismatch needs administrator review.

```bash
printf '%s\n' "$approved" | cmp "${recovery:?}/installation" -
read_settings > "$recovery/current.json"
cmp "$recovery/request.json" "$recovery/current.json"
settings -X PUT -H 'Content-Type: application/json' --data-binary "@$recovery/original.json" >/dev/null
read_settings > "$recovery/restored.json"
cmp "$recovery/original.json" "$recovery/restored.json"
unset TOKEN
```

Only after the final comparison succeeds, retire the protected copies under your site's retention policy.

## How this example was validated

| Item                                | Validated with                                                                                                                                                           |
| ----------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| API write, verification and restore | In Kind, the document with the example HTML matched after write. Both public flags were true, the script returned 200 and the original document matched after restore.   |
| Browser and shared installation     | Chromium showed the agreement before login and again after logout. Both banners appeared before and after sign-in. The shared installation remained read-only.           |
| `security-config.json`              | Field names, limits, and hex format checked against the Core `develop` request schema `SecurityConfigUpdate`, which forbids extra fields.                                |
| Operator gap                        | Searched the operator source, CRDs, and charts: no consent or banner setting is projected. Core `develop` reads the overrides in `kamiwaza/services/security/config.py`. |
