# Migration architecture

```mermaid
flowchart LR
  UI[React console] --> API[FastAPI]
  CLI[CLI] --> API
  API --> SRC[FHIR / shipments / CSV]
  API --> DB[(PostgreSQL)]
  API --> TW[Temporal workflow]
  TW --> WORKER[Batch activity]
  WORKER --> DB
  API --> GITEA[Optional Gitea sandbox]
```

Discovery produces a field/type summary. Planning joins an immutable input digest, mapping revision, and observed target versions. The plan is content addressed. An identical post-rollback plan gets a new execution ID and retains its plan fingerprint. Approval locks that execution to its original snapshot and records held identity rows. Every target change pairs the new version with its prior state in the journal. Batches can safely resume because completed rows and local outbox entries commit in the same transaction.

A tenant-row lock serializes plan preparation, application, webhook ingestion, reconciliation, and rollback within one deployment. Version checks prevent a plan from overwriting intervening edits. Rollback restores only versions written by that run and cancels pending local outbox work. The Gitea sandbox handoff checks a deterministic issue marker before creating an issue. A delivered issue requires operator reconciliation if it is edited or removed.

SQLite supports a lightweight local API development path. PostgreSQL and Temporal form the Compose path. The choices make transaction and workflow boundaries visible and allow tests to inject interrupted work independently. An event-driven alternative using separate services would add a message and deployment boundary to this small workflow.

## Limits

The local operator token is tailored to a loopback sandbox. Production operation requires authenticated tenant users, encrypted credential storage, per-connector scopes, durable OAuth sessions, full FHIR pagination, and explicit retention policies. The optional local mapping endpoint sends discovered field names and types to a local model and returns deterministic, allowlisted suggestions for human review. Only the checked-in YAML mapping affects a run.
