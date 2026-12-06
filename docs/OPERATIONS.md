# Sandbox operations

Use `docker compose up --build --wait` for the default stack. If Docker's default address pools are exhausted, add a machine-local Compose override specifying an unused RFC1918 subnet for the default network. Leave other Docker networks untouched.

## Optional live local integrations

- HAPI FHIR. Run `docker compose up -d fhir`, then `docker compose run --build --rm seed-fhir`. Set `FHIR_BASE_URL=http://fhir:8080/fhir` before starting or recreating the API and worker with `docker compose up --build --wait api worker`. The one-shot seed polls readiness and checks the result of each resource write. The seed contains only synthetic patients, appointment records, and document metadata.
- Gitea. Start the `gitea` service with `docker compose up -d gitea`. Add a local demo operator and local issue repository. Register an OAuth application in that sandbox with callback `http://127.0.0.1:8098/api/connectors/gitea/callback`. Configure `GITEA_BASE_URL`, `GITEA_CLIENT_ID`, `GITEA_CLIENT_SECRET`, `GITEA_REDIRECT_URI`, and `GITEA_REPOSITORY` in the ignored `.env`. Use the browser-facing Gitea URL as the base URL. The Compose API defaults to http://gitea:3000 for its internal connection. Connect after reconciling a sales run, then click **Create Gitea follow-up issues**. The issue body is a synthetic run marker.
- Shipment signatures. The fixture webhook uses HMAC SHA-256 over the ASCII delivery ID, a period, and the exact received JSON bytes. Pass the ID in `X-Delivery-Id` and the signature as `sha256=HEX` in `X-Signature`. Override `SHIPMENT_WEBHOOK_SECRET` for a local run.
- Public GitHub discovery. `GET /api/connectors/github/{owner}` reads the first 30 public repository summaries. The migration demo never depends on this endpoint.
- Mapping suggestions. Set `DEPLOYBRIDGE_MODEL_URL` and `DEPLOYBRIDGE_MODEL_NAME` for a local llama.cpp-compatible chat endpoint with JSON-schema response mode. Request suggestions by POSTing to `/api/deployments/{tenant}/suggestions` with the operator header. Inspect the suggestions and update the versioned mapping explicitly for a new dry run.
