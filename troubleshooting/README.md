# Troubleshooting scenarios index

Diagnostic tools and runbooks for a Kamiwaza platform that the Kamiwaza Platform Operator manages.

| Scenario                                    | Path                                       | Focus                                                                                                                                              |
| ------------------------------------------- | ------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| Diagnostic commands                         | [diagnostic-commands](diagnostic-commands) | Read-only status-first checks: platform conditions and components, workloads, routes, models, and a report script                                  |
| Debug container (offline + Claude Code)     | [debug-container](debug-container)         | Load the SRE jump-pod image from a tar, apply RBAC + pod; optional Bedrock-wired Claude Code                                                       |
| Healthcheck probe kills a healthy container | [healthcheck-probe](healthcheck-probe)     | Diagnose a probe kill (exit 0, `Completed`) and fix the probe at its owner: extension artifact, legacy `KamiwazaExtension`, or your own Deployment |
