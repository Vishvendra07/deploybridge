# DeployBridge local verification

The PostgreSQL and Temporal Compose smoke completed all three synthetic deployments. A first run used the bundled FHIR fixture. A subsequent run used the official local HAPI FHIR sandbox for healthcare, the Compose shipment HTTP service for logistics, and the synthetic CRM CSV for sales. The same results were observed in both runs.

| Deployment | Source records | Applied | Replay writes | Reconciled | Rolled back |
| --- | ---: | ---: | ---: | ---: | ---: |
| Healthcare | 2 | 2 | 0 | 2 | 2 |
| Logistics | 4 | 3 | 0 | 3 | 3 |
| B2B Sales | 4 | 2 | 0 | 2 | 2 |

The sales plan held one ambiguous identity and rejected one unmapped status. A separate browser test selected a discovered canonical candidate and verified the resulting new dry run was approvable. Approval explicitly kept the held record out of the apply run. The unit and HTTP test suite covers interrupted batching, concurrent retry, rollback preservation of operator edits, stale target versions, signed webhook replay, cross-deployment lookups, and OAuth and local handoff contracts.

Desktop Chromium ran the entire sales operator workflow. The 390 px mobile check ran discovery with no horizontal page overflow. The demo recording and screenshot depict synthetic sandbox data.

An additional browser run used a native local Gitea 28.4.0 sandbox and the real authorization-code flow with S256 PKCE and scoped issue/repository access. Applying and reconciling two sales records produced two follow-up issues in the private fixture repository, and both outbox entries were delivered. The live public GitHub connector returned repository metadata.

The local HAPI FHIR 9.0.0 capability response reported FHIR R4 (4.0.1). The live source contained two Patient resources, two Appointments, and one DocumentReference. The seed replay accepted the same five resource IDs. A separate Temporal test stopped the worker before applying a sales run. The API returned HTTP 202 with zero writes, and the restarted worker applied two records. Reconciliation verified both, and rollback restored both.

A separate live local Qwen2.5 0.5B F16 check suggested the display-name source column for an intentionally mismatched test mapping. Per-target column allowlists constrained the JSON response and filtered it again before display. The versioned YAML retained its original SHA-256.
