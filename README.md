# DeployBridge

## Review the release

[Portfolio case study](https://vishvendrabhoomidi.com/work/deploybridge) · [Evidence and walkthrough](RELEASE.md) · [GitHub release](https://github.com/Vishvendra07/deploybridge/releases/tag/v0.1.7)


A local implementation workbench for reviewing, applying, and rolling back migrations across healthcare administration, logistics, and B2B sales. All three deployments use the same planner, approval, reconciliation, and version guard.

## Run the sandbox

```sh
docker compose up --build --wait
```

Open [the migration workbench](http://127.0.0.1:8098/). Choose a deployment, prepare a dry run, acknowledge the held identity rows, approve, apply, and reconcile. The dev operator token is `demo-operator`. This sandbox binds the console to loopback and has no public deployment configuration. Set `DEPLOYBRIDGE_OPERATOR_TOKEN` to replace the demo token, then use **Operator** to enter the replacement in the running tab.

The default Compose stack uses PostgreSQL, Temporal, a separate HTTP shipment source, and local synthetic CSV and FHIR fixtures. The optional `fhir` and `gitea` profiles add live local connectors. The `connectors` profile selects both. Both use project-local, synthetic sandbox data. See [the operator guide](docs/OPERATIONS.md).

## Command-line workflow

```sh
python -m bridge.cli discover sales
python -m bridge.cli plan sales
python -m bridge.cli approve sales RUN_ID --hold-ambiguous
python -m bridge.cli apply sales RUN_ID
python -m bridge.cli reconcile sales RUN_ID
python -m bridge.cli support sales RUN_ID
python -m bridge.cli rollback sales RUN_ID
```

The Python CLI requires `httpx`. Use `/docs` on the same service for the OpenAPI schema.

## Tests

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
npm --prefix web ci
npm --prefix web run build
python scripts/smoke.py --report data/compose-smoke.json
```

The last command runs three migrations against a running test stack and writes a sanitized result. `DEPLOYBRIDGE_TEST_POSTGRES` can point the engine suite at a dedicated disposable PostgreSQL database. That suite truncates the migration tables as test setup.

## Design and evidence

- [Case study](docs/CASE-STUDY.md)
- [Architecture and failure recovery](docs/ARCHITECTURE.md)
- [Healthcare deployment mapping and handover](scenarios/healthcare/HANDOVER.md)
- [Logistics deployment mapping and handover](scenarios/logistics/HANDOVER.md)
- [B2B sales deployment mapping and handover](scenarios/sales/HANDOVER.md)
- [Reference projects](NOTICE.md)
