from contextlib import asynccontextmanager
from datetime import timedelta
from hashlib import sha256
import hmac
import logging
import os
from pathlib import Path
import re

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from temporalio.client import Client, WorkflowFailureError
from temporalio.exceptions import WorkflowAlreadyStartedError
from temporalio.service import RPCError

from .config import ROOT, TENANTS, get_config
from .connectors import public_github_repositories
from .engine import Conflict, Engine
from .storage import Store
from .workflows import ApplyMigration, QUEUE


LOGGER = logging.getLogger(__name__)


class Approval(BaseModel):
    operator: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9._@ -]+$")
    skip_review: bool = False


class IdentityResolution(BaseModel):
    source_id: str = Field(min_length=1, max_length=200)
    target_id: str = Field(min_length=1, max_length=200)

class Shipment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tracking_number: str = Field(min_length=1, max_length=80)
    route: str = Field(min_length=1, max_length=200)
    status: str = Field(pattern=r"^(in_transit|delayed|delivered)$")
    service: str = Field(min_length=1, max_length=120)


def operator_request(x_deploybridge_operator: str = Header(default="")):
    token = os.getenv("DEPLOYBRIDGE_OPERATOR_TOKEN", "demo-operator")
    if not hmac.compare_digest(x_deploybridge_operator.encode(), token.encode()):
        raise HTTPException(401, "Operator credential required")


def create_app(dsn=None):
    @asynccontextmanager
    async def lifespan(app):
        engine = Engine(Store(dsn))
        engine.seed()
        app.state.engine = engine
        address = os.getenv("TEMPORAL_ADDRESS")
        app.state.temporal = await Client.connect(address) if address else None
        yield

    app = FastAPI(title="DeployBridge", version="0.1.0", lifespan=lifespan)

    def engine(request: Request):
        return request.app.state.engine

    @app.exception_handler(Conflict)
    async def handle_conflict(_, error):
        return JSONResponse(status_code=409, content={"detail": str(error)})

    @app.exception_handler(KeyError)
    async def handle_missing(_, error):
        return JSONResponse(status_code=404, content={"detail": error.args[0]})

    @app.exception_handler(httpx.HTTPError)
    async def handle_upstream(_, __):
        return JSONResponse(status_code=502, content={"detail": "Source connector unavailable"})

    @app.get("/api/health")
    def health():
        return {"status": "ready"}

    @app.get("/api/deployments")
    def deployments():
        return [get_config(tenant) for tenant in TENANTS]

    @app.get("/api/deployments/{tenant}/discover")
    def discover(tenant: str, service=Depends(engine)):
        return service.discover(tenant)

    @app.post("/api/deployments/{tenant}/suggestions", dependencies=[Depends(operator_request)])
    def suggestions(tenant: str, service=Depends(engine)):
        from .suggestions import suggest

        discovery = service.discover(tenant)
        return suggest(discovery["schema"], discovery["config"]["fields"])

    @app.post("/api/deployments/{tenant}/runs", dependencies=[Depends(operator_request)])
    def prepare(tenant: str, service=Depends(engine)):
        return service.prepare(tenant)

    @app.get("/api/deployments/{tenant}/runs/{run_id}")
    def status(tenant: str, run_id: str, service=Depends(engine)):
        return service.status(tenant, run_id)

    @app.post("/api/deployments/{tenant}/runs/{run_id}/resolve", dependencies=[Depends(operator_request)])
    def resolve(tenant: str, run_id: str, body: IdentityResolution, service=Depends(engine)):
        return service.resolve(tenant, run_id, body.source_id, body.target_id)

    @app.post("/api/deployments/{tenant}/runs/{run_id}/approve", dependencies=[Depends(operator_request)])
    def approve(tenant: str, run_id: str, body: Approval, service=Depends(engine)):
        return service.approve(tenant, run_id, body.operator, body.skip_review)

    @app.post("/api/deployments/{tenant}/runs/{run_id}/apply", dependencies=[Depends(operator_request)])
    async def apply(tenant: str, run_id: str, request: Request, service=Depends(engine)):
        from fastapi.concurrency import run_in_threadpool

        client = request.app.state.temporal
        if client is None:
            return await run_in_threadpool(service.apply, tenant, run_id)
        record = await run_in_threadpool(service.status, tenant, run_id)
        if record["state"] in ("applied", "reconciled"):
            return {"written": 0, "run": record}
        if record["state"] not in ("approved", "applying"):
            raise Conflict("Plan must be approved before apply")
        workflow_id = f"deploybridge-{tenant}-{run_id}"
        try:
            try:
                handle = await client.start_workflow(
                    ApplyMigration.run, args=[tenant, run_id], id=workflow_id, task_queue=QUEUE,
                    task_timeout=timedelta(seconds=30),
                )
            except WorkflowAlreadyStartedError:
                handle = client.get_workflow_handle(workflow_id)
            import asyncio

            try:
                written = await asyncio.wait_for(handle.result(), timeout=25)
            except TimeoutError:
                return JSONResponse(
                    status_code=202,
                    content={"written": 0, "run": await run_in_threadpool(service.status, tenant, run_id)},
                )
        except WorkflowFailureError as error:
            if getattr(error.cause, "type", None) == "migration_conflict":
                raise Conflict("Target changed after the dry run") from error
            raise HTTPException(503, "Migration worker could not finish this run") from error
        except RPCError as error:
            LOGGER.warning("Temporal %s for %s: %s", error.status, workflow_id, error.message)
            raise HTTPException(503, "Migration worker unavailable") from error
        return {"written": written, "run": await run_in_threadpool(service.status, tenant, run_id)}

    @app.post("/api/deployments/{tenant}/runs/{run_id}/reconcile", dependencies=[Depends(operator_request)])
    def reconcile(tenant: str, run_id: str, service=Depends(engine)):
        return service.reconcile(tenant, run_id)

    @app.post("/api/deployments/{tenant}/runs/{run_id}/rollback", dependencies=[Depends(operator_request)])
    def rollback(tenant: str, run_id: str, service=Depends(engine)):
        return service.rollback(tenant, run_id)

    @app.get("/api/deployments/{tenant}/runs/{run_id}/support")
    def support(tenant: str, run_id: str, service=Depends(engine)):
        return JSONResponse(
            content=service.support_bundle(tenant, run_id),
            headers={"Content-Disposition": 'attachment; filename="deploybridge-support.json"'},
        )

    @app.post("/api/connectors/shipment/webhook")
    async def shipment(
        request: Request, service=Depends(engine), x_delivery_id: str = Header(),
        x_signature: str = Header(default=""),
    ):
        from fastapi.concurrency import run_in_threadpool
        from pydantic import ValidationError

        secret = os.getenv("SHIPMENT_WEBHOOK_SECRET")
        if not secret:
            raise HTTPException(503, "Shipment signing secret is unconfigured")
        if re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", x_delivery_id) is None:
            raise HTTPException(422, "Invalid delivery identifier")
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 8_192:
                raise HTTPException(413, "Shipment event exceeds the size limit")
        expected = "sha256=" + hmac.new(secret.encode(), x_delivery_id.encode() + b"." + raw, sha256).hexdigest()
        if not hmac.compare_digest(expected.encode(), x_signature.encode()):
            raise HTTPException(401, "Invalid webhook signature")
        try:
            item = Shipment.model_validate_json(raw).model_dump()
        except ValidationError as error:
            raise HTTPException(422, "Malformed shipment event") from error
        return await run_in_threadpool(service.webhook, x_delivery_id, item)

    @app.get("/api/connectors/github/{owner}")
    def github(owner: str):
        if re.fullmatch(r"[a-zA-Z0-9-]{1,39}", owner) is None:
            raise HTTPException(422, "Invalid GitHub owner")
        return public_github_repositories(owner)

    from .gitea import router

    app.include_router(router)
    web = Path(os.getenv("DEPLOYBRIDGE_WEB_ROOT", str(ROOT / "web" / "dist")))
    if web.is_dir():
        app.mount("/", StaticFiles(directory=web, html=True), name="console")
    return app


app = create_app()
