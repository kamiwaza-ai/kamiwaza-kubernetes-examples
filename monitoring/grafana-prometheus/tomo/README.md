# Tomo monitoring

> [No Tomo database query was run with the intended dashboard reader.](../../../VERIFICATION.md#tomo-monitoring)

`connect-tomo.sh` connects every installed Tomo extension to this monitoring stack for two dashboards:

- `../dashboards/kam-10-tomo-product.json`, **Tomo product insight**: how do members use Tomo, where do they struggle, and which features earn their place?
- `../dashboards/kam-09-tomo.json`, **Tomo operations**: is Tomo answering members, and how are its models and tools doing?

## What Tomo records, and where

| Question                                                                                                                                         | Where Tomo keeps the answer                                                                           | Read through           |
| ------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------- | ---------------------- |
| Who sent what kind of input, to which model, agent, and effort                                                                                   | `conversation_input`, one row per message, steer, or stop                                             | `turns()`, `members()` |
| Which features members used                                                                                                                      | `audit_event`, one row per member action                                                              | `member_events()`      |
| How members rated answers (attributed to the named turn; an unnamed vote only when unambiguous; only for a voter who acted in that conversation) | `audit_event`, `member.chat.feedback` rows                                                            | `answer_votes()`       |
| Which models answered, how fast, with how many tokens                                                                                            | `llm_audit_event`, one row per model call                                                             | `model_calls()`        |
| Which connector tools ran, and how they ended                                                                                                    | `capability_invocation_receipt`                                                                       | `connector_calls()`    |
| First-party tool calls by tool and outcome                                                                                                       | `tool_run_total{tool, capability, outcome}`                                                           | Prometheus             |
| Model-call failures by provider route and reason, live                                                                                           | `kaizen_llm_request_total{route, purpose, outcome, failure}`                                          | Prometheus             |
| Member API, search, scheduled tasks, sandboxes, dependencies                                                                                     | `kaizen_member_request_*`, `kaizen_retrieval_*`, `kaizen_task_*`, `sandbox_*`, `kaizen_dependency_up` | Prometheus             |

Tomo's metrics deliberately carry the provider route, not the model or the member: a label per model or member would multiply every series. Those are recorded only in the database, so product and per-model views come from there. The metrics are the live, alertable view; the database is the durable, per-member and per-model view.

The API serves `/metrics` on port 8000. The background and document workers serve it on port 9100. Each process counts only what it handled, so every panel sums across them.

## What the reporting functions expose

With `--database`, `connect-tomo.sh` installs `reporting.sql` in the `tomo_reporting` schema in each install's database, with one function per source above. Each takes a time range and returns rows without content: no message text, prompt, name, or email, and no audit payload except a vote's direction. In both turn and vote results, `agent_name` holds a per-install keyed pseudonym, not the private label. Reapply the reviewed reporting functions before enabling the dashboard. Do not use this dashboard with earlier functions returning raw labels.

A member appears only as `member_key`, a keyed hash of their identity. The key is random per install and lives in `tomo_reporting.member_key_secret`, which the reader cannot read, so a key cannot be reversed by hashing known identities. A member keeps the same key across runs of the script, which is what lets kam-10 count active members, repeat use, and retention.

The function bodies are plain SQL text, so PostgreSQL records no dependency on Tomo's tables. A Tomo migration never fails because of them; a column Tomo renames makes only the panel that reads it report an error until `reporting.sql` is updated.

## Connect

Use Bash 4+, `kubectl`, `sha256sum`, OpenSSL and `jq`. Use a dedicated database server per install. Reserve the example's object names and restrict writes to the monitoring administrator. Verify that no old connection uses those names. Do not connect existing independently managed readers or shared databases.

Use Bash, jq, GNU timeout and a PodMonitor CRD supporting `portNumber`. Reads have a 15-second request limit. Database exec has a 45-second wall-clock limit and 5-second kill grace. A database failure leaves the scrape in place. Inspect staged resources before rerunning.

The script discovers served `Extension` and [catalog `KamiwazaExtension`](../../../multi-tenancy/tomo-shared-workrooms/) resources labelled `extensions.kamiwaza.io/name=kaizen`. Add `--extension NAME` to select one. The same name in both kinds is ambiguous and stops the run. Use a DNS label of at most 63 characters. For `--database`, start with a letter and use at most 50 characters to leave room for `-reporting-db`. Verify the actual Pods before connecting: native `kamiwaza.ai/extension` and `kamiwaza.ai/component` (or the `kamiwaza.io` pair on builds that use it), or catalog `extensions.kamiwaza.io/deployment-id` and `extensions.kamiwaza.io/service`. Require `api-backend` (8000), `background-worker` and `document-worker` (9100) and, for the database, `postgres`. If the selected release uses different labels, components or ports, stop. In the stack values keep only served Extension kinds and their corresponding list/watch grants. Require the recording rule `kamiwaza_extension_pod_labels` and check the actual Prometheus targets before trusting dashboards. Failed discovery stops the run. Empty discovery leaves existing connections untouched. Each connection uses the source namespace and Extension name as its identity. The first 24 hexadecimal characters of their SHA-256 hash identify the PodMonitor, datasource Secret and Grafana UID. Both dashboards select **Tomo · namespace/install**.

**Before making any change**, reserve an exclusive deployment window. For every selected installation review the effective ingress policies on the API, both workers and, for database access, PostgreSQL. Confirm that each Pod is already ingress-isolated and that separate policies admit every required application caller, including the application's database client. A first ingress policy can interrupt existing callers. Stop if any allowance or isolation is unknown. Have a member run an authenticated request and confirm a successful application database read before and after each stage. If either fails, withdraw only this connection and investigate.

Before connecting or removing, set `EXPECTED_CONTEXT` from the approved installation record and `TOMO_STATE` to a dedicated private directory outside the checkout (mode `0700`). Export both. Keep an exclusive change window. Reuse the same protected directory for retries and withdrawal, even after the Extension disappears. It records both namespace UIDs and the created objects. Each successful create gets its own UID receipt. Stop for administrator reconciliation on a missing receipt for an existing object, an unknown write outcome, a changed namespace or a replaced object. Never adopt an unrecorded existing connection.

Set `TOMO_INGRESS_REVIEWED` to the reviewed source namespace only after those checks. Do not leave it exported.

```bash
TOMO_INGRESS_REVIEWED=kamiwaza monitoring/grafana-prometheus/tomo/connect-tomo.sh --namespace kamiwaza --monitoring-namespace monitoring
```

By default only step 1 runs. For steps 2 and 3, require DBA approval, an encrypted database listener with a certificate for `<install>-reporting-db.<namespace>.svc.cluster.local` and its CA trusted by Grafana. Verify the server name and chain from Grafana first. If that cannot be established, leave database integration off. Do not reuse an older plaintext datasource.

Obtain `DB_CONTROLLER_UID` from the reviewed direct controller of this installation's database Pod. Verify its owner chain up to the selected extension first. Obtain `DB_SYSTEM_ID` from the DBA's provisioning record. Require a single Ready, nonterminating database Pod and no concurrent rollout. The database stage checks EndpointSlice Pod identities before writes and before publishing. If the Service has not converged, verify it and rerun.

```bash
TOMO_INGRESS_REVIEWED=kamiwaza DB_CONTROLLER_UID="${DB_CONTROLLER_UID:?}" DB_SYSTEM_ID="${DB_SYSTEM_ID:?}" \
  monitoring/grafana-prometheus/tomo/connect-tomo.sh --namespace kamiwaza --extension "${INSTALL:?}" --database
```

1. A PodMonitor and NetworkPolicy admit Prometheus to the API and worker metrics. Port 8000 also serves the authenticated member API.
2. The script applies the Service and ingress policy, verifies endpoints and stages a dedicated datasource Secret before provisioning PostgreSQL. A transaction creates `grafana_reader` and `tomo_reporting` together. It records the connection key and Secret UID in both comments. A mismatch, including an existing unmarked role or schema, stops database setup. Before publishing, setup requires the six-connection limit and refuses role memberships, administrative privileges and effective table or column access to application data or the reporting key, including through `PUBLIC`. If a previously published reader has drifted, withdraw access immediately and have the DBA review it. The reader gets reporting function access, a six-connection limit and a 15-second statement timeout **by default at login**. Sessions can change the timeout. Require a DBA-enforced query budget and verify it with the actual reader if a hard limit is necessary.
3. The script rechecks endpoints and labels the Secret for Grafana. Check that Grafana can query the reporting functions and that Prometheus sees the selected namespace and install. Successful configuration alone does not prove either query works.

## Retry and remove

A failed connection returns status 3 after trying other installs. After an interrupted pair, first verify the recorded object and confirm the other name is absent. Rerun to create only the missing peer, or withdraw the verified partial set. If an object exists without a receipt, never infer its identity. Reruns reuse the staged credential, even after a failed transaction. They never reset a working password. For rotation, have the DBA stage a separate reader and verify a second datasource before retiring the old one. Never overwrite a credential in place.

Withdrawal needs permission to check every expected object name, including optional database resources and the datasource Secret. A live or unreadable peer without a receipt stops all writes. Confirm absence or reconcile the original creation with the administrator.

A complete older `scrape` or `database` receipt is read as two ordered identities. Keep the original files. The script checks both names, copies the original UIDs into individual receipts and checks live identities before withdrawal. For an incomplete pair, a `.new` file or an unknown creation outcome, preserve all files and stop. Have the administrator reconcile creation audit records, live UIDs and effective ingress before separately approving any corrective action. Never infer ownership from names alone. Retry uses a server dry-run diff for an existing peer and refuses drift. Updating configuration requires separate approval and a conditional write with the original UID and current resourceVersion.

Before removing or reusing an installation name, review its labels and withdraw its connection explicitly:

```bash
monitoring/grafana-prometheus/tomo/connect-tomo.sh --namespace kamiwaza --remove --extension "${INSTALL:?Set the approved extension}"
```

This withdraws the matching scrape, Service and network policies. It replaces the datasource Secret with a Grafana deletion instruction. Verify removal in Grafana before deleting that retired Secret. No run automatically prunes another installation or drops database objects. Have the DBA disable the matching reader and review dependent objects and retention before retiring it and the schema. Compare both database comments to the original Secret UID and connection key recorded before removal. Never drop an unrelated role or schema. Do not reconnect a retired name until that review is complete. To reconnect, delete the retired Secret and rerun with the same `TOMO_STATE`. The script refuses while the retired Secret or any withdrawn object still exists. It then moves the old receipts, with their UIDs, into a `withdrawn.*` directory beside the new ones. A reader role or schema that still carries the old UID stops provisioning for DBA review.

## Boundaries

- Grafana reads each Tomo database directly. That couples kam-09 and kam-10 to Tomo's schema, and crosses each install's isolation for one role and one port. The functions, the read-only role, and the connection limit keep that crossing narrow; withdraw network access with `--remove` and retire the reader separately.
- The optional datasource requires `verify-full`. Metrics-only runs do not withdraw a previously installed datasource.
- Anyone who can edit dashboards in Grafana can call the functions with their own SQL. They return no content and no identity, but they do reveal usage volume, timing, and one member's activity pattern under a pseudonymous key.
