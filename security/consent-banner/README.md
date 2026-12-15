# Consent banner and pre-login consent gate

> [The shared installation was read only. Changing the login page needs explicit approval.](../../VERIFICATION.md#consent-banner)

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
- A platform administrator account. The operator creates `admin`, with its password in Secret `kamiwaza-user-admin` key `password`.
- `kubectl`, `curl`, and `jq` on your workstation.
- Permission to change the platform's login experience. The change applies to every user of the platform. On a shared install, ask its owner first.

## Steps

The steps call `core-api` through a port-forward. You can use the public origin instead (`https://<platform domain>/api/...`) when the Gateway is reachable from your workstation.

1. **Open a port-forward** in a second terminal:

   ```bash
   kubectl -n kamiwaza port-forward svc/core-api 7777:7777
   ```

2. **Get an administrator token:**

   ```bash
   set -euo pipefail
   umask 077
   API=http://127.0.0.1:7777/api
   TOKEN="$(kubectl -n kamiwaza get secret kamiwaza-user-admin -o jsonpath='{.data.password}' | base64 -d |
     curl -fsS --max-time 15 "${API}/auth/token" -d username=admin --data-urlencode password@- -d grant_type=password |
     jq -er '.access_token | strings | select(length > 0)')"
   settings() {
     printf 'Authorization: Bearer %s\n' "$TOKEN" |
       curl -fsS --max-time 15 -H @- "$@" "${API}/security/admin/config"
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
curl -sS "${API}/security/public/config" | jq '{consent_enabled, consent_button_label, banner_enabled, banner_top_text, banner_top_color}'

# The script the frontend and embedded apps load for the gate and the banners.
curl -sS -o /dev/null -w '%{http_code}\n' "${API}/security/embed.js"
```

Expected: `consent_enabled` and `banner_enabled` are `true`, and `embed.js` returns `200`. Open the platform in a private browser window. The consent modal shows before the login page, and the banners show on every page.

## Operator gap

Core also accepts this configuration as process overrides (`KAMIWAZA_SECURITY_CONSENT_ENABLED`, `KAMIWAZA_SECURITY_CONSENT_BUTTON_LABEL`, `KAMIWAZA_SECURITY_BANNER_*`, and the file `config/security/consent.html`). `KamiwazaPlatform` has no field for them, and the operator projects none into `core-api`. You cannot pin the consent gate in declarative configuration. A platform administrator can turn it off through the API.

The earlier version of this example mounted a ConfigMap through Helmfile values. The operator lifecycle does not read Helmfile values, so that path is removed.

## Cleanup

Keep the exclusive window through restoration. If necessary, repeat step 2 and select the recorded recovery directory, not a new one. Stop on any failed request or comparison. A mismatch needs administrator review.

```bash
read_settings > "$recovery/current.json"
cmp "$recovery/request.json" "$recovery/current.json"
settings -X PUT -H 'Content-Type: application/json' --data-binary "@$recovery/original.json" >/dev/null
read_settings > "$recovery/restored.json"
cmp "$recovery/original.json" "$recovery/restored.json"
unset TOKEN
```

Only after the final comparison succeeds, retire the protected copies under your site's retention policy.

## How this example was validated

| Item                                         | Validated with                                                                                                                                                           |
| -------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Step 2, the save in step 3, and Verification | Authenticated read, public configuration and script retrieval succeeded. The revised write and restore procedure was not run on the shared installation.                 |
| `security-config.json`                       | Field names, limits, and hex format checked against the Core `develop` request schema `SecurityConfigUpdate`, which forbids extra fields.                                |
| Operator gap                                 | Searched the operator source, CRDs, and charts: no consent or banner setting is projected. Core `develop` reads the overrides in `kamiwaza/services/security/config.py`. |
