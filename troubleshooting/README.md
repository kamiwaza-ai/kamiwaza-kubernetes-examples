# Troubleshooting scenarios index

Diagnostic tools and runbooks for a Kamiwaza platform that the Kamiwaza Platform Operator manages.

| Scenario                                    | Path                                       | Focus                                                                                                                                              |
| ------------------------------------------- | ------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| Condition-driven failure diagnosis          | [failure-diagnosis](failure-diagnosis/)    | Test one failure at a time from platform conditions; the identity outage needs a dedicated manager and a disposable platform                       |
| Diagnostic commands                         | [diagnostic-commands](diagnostic-commands) | Read-only status-first checks: platform conditions and components, workloads, routes, models, and a report script                                  |
| Healthcheck probe kills a healthy container | [healthcheck-probe](healthcheck-probe)     | Diagnose a probe kill (exit 0, `Completed`) and fix the probe at its owner: extension artifact, legacy `KamiwazaExtension`, or your own Deployment |
