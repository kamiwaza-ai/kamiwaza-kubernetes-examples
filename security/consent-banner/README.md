# Consent banner and pre-login consent gate

> See [verification status](../../VERIFICATION.md) for observed results and unverified steps.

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
   API=http://localhost:7777/api
   TOKEN="$(kubectl -n kamiwaza get secret kamiwaza-user-admin -o jsonpath='{.data.password}' | base64 -d |
     curl -sS -X POST "${API}/auth/token" -d username=admin --data-urlencode password@- -d grant_type=password |
     jq -r .access_token)"
   ```

   The password arrives on standard input, so it stays out of your shell history and the process table.

3. **Save the current settings, then write the new ones:**

   ```bash
   curl -sS -H "Authorization: Bearer ${TOKEN}" "${API}/security/admin/config" |
     jq 'del(.markings_enabled, .marking_top, .marking_bottom)' > /tmp/security-config.previous.json

   jq --rawfile html security/consent-banner/consent.html '.consent_content = $html' \
     security/consent-banner/security-config.json |
     curl -sS -X PUT -H "Authorization: Bearer ${TOKEN}" -H 'Content-Type: application/json' \
       --data-binary @- "${API}/security/admin/config" | jq '{consent_enabled, banner_enabled, banner_top_text}'
   ```

   The response is the stored document. A `422` names the field that failed validation.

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

Restore the settings saved in step 3:

```bash
curl -sS -X PUT -H "Authorization: Bearer ${TOKEN}" -H 'Content-Type: application/json' \
  --data-binary @/tmp/security-config.previous.json "${API}/security/admin/config" >/dev/null
rm /tmp/security-config.previous.json
unset TOKEN
```

## How this example was validated

| Item                                         | Validated with                                                                                                                                                                                                                                      |
| -------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Step 2, the save in step 3, and Verification | Run as written against an operator-managed platform through a `core-api` port-forward: token issued, saved document has exactly the fields `PUT` accepts, public config and `embed.js` returned `200`. The `PUT` was not run on the shared install. |
| `security-config.json`                       | Field names, limits, and hex format checked against the Core `develop` request schema `SecurityConfigUpdate`, which forbids extra fields.                                                                                                           |
| Operator gap                                 | Searched the operator source, CRDs, and charts: no consent or banner setting is projected. Core `develop` reads the overrides in `kamiwaza/services/security/config.py`.                                                                            |
