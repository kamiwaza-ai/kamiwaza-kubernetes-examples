# Networking scenarios index

Network access and outbound control for a Kamiwaza platform that the Kamiwaza
Platform Operator manages.

| Scenario                    | Path                                                       | Focus                                                          |
| --------------------------- | ---------------------------------------------------------- | -------------------------------------------------------------- |
| Gateway API external access | [gateway-api-external-access](gateway-api-external-access) | Administrator-owned TLS passthrough to the operator Envoy edge |
| Controlled outbound access  | [controlled-outbound-access](controlled-outbound-access)   | Extension destination class through an enforcing proxy         |
| Service access patterns     | [external-access](external-access)                         | Port-forward to operator Services for diagnosis                |
