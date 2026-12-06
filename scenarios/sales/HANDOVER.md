# B2B Sales

- Inputs. Synthetic CRM export and two canonical seed contacts.
- Mapping. Normalize email and US phone signals. Hold disagreeing identities, map stages to the configured routing queue, and leave unmapped statuses rejected.
- Acceptance. The seeded dry run has one update, one create, one identity hold, and one rejection. Approve the unresolved hold explicitly. Reconcile both changed rows and verify a replay writes zero records.
- Handover. Roll back the canonical writes if required and review conflicts for records edited after the run. Pending follow-up work is cancelled on rollback. For an optional Gitea handoff, reconcile local issues using the marker in each issue before closing the run.
