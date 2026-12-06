# DeployBridge · Three migrations through one implementation workflow

Implementations often fail at the handoff between a customer export and an internal application. The first retry can duplicate records. An ambiguous match can merge the wrong people. A rollback can erase later operator changes. DeployBridge makes each decision and protected write inspectable.

## Architecture and operator workflow

A connector reads a versioned source snapshot. The planner validates a customer mapping, records proposed changes and held identities, and hashes the plan. The operator reviews unresolved identities and approves that exact hash. Temporal drives the durable apply workflow, PostgreSQL guards target versions, and reconciliation compares the intended and observed state. The React workbench and CLI use the same API.

All three deployments reuse this workflow. HAPI FHIR serves synthetic appointments, people, and document metadata. The logistics sandbox provides a shipment HTTP feed and signed events. Sales uses a seeded CSV and a Gitea issue outbox for follow-up.

## Results

| Deployment | Proposed writes applied | Replay writes | Verified by reconciliation | Restored by rollback |
| --- | ---: | ---: | ---: | ---: |
| Healthcare | 2 | 0 | 2 | 2 |
| Logistics | 3 | 0 | 3 | 3 |
| B2B sales | 2 | 0 | 2 | 2 |

A separate Chromium run resolved a held identity into a new plan. Another authorized a real local Gitea application with PKCE and narrow scopes, then sent two follow-ups to a private fixture repository. A Temporal outage probe queued a sales migration while its worker was stopped and recovered both writes after the restart. The unit suite covered a partially applied batch, concurrent retries, and a rollback that preserves a later operator edit.

## Trade-offs

A plan snapshots source records so approval has a stable meaning across retries. That makes long-running plans explicit and prevents edits from appearing silently, at the cost of requiring a new plan for amended input. Version-guarded rollback can finish partially when an operator has changed a previously migrated record. The support bundle reports that conflict without exporting raw source records or credentials.

The repository includes [operator instructions](OPERATIONS.md), [architecture notes](ARCHITECTURE.md), and [verification details](../EVIDENCE.md).
