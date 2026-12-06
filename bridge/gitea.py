"""OAuth authorization-code flow and idempotent issue handoff for a configured local Gitea."""
from hashlib import sha256
import base64
import hmac
import os
import re
from secrets import token_urlsafe
from threading import Lock
from time import monotonic
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from .engine import load_run, event

router = APIRouter(prefix="/api/connectors/gitea")
session_lock = Lock()
pending: dict = {}
sessions: dict = {}
cookie_name = "deploybridge_gitea"


def config():
    keys = ("GITEA_BASE_URL", "GITEA_CLIENT_ID", "GITEA_CLIENT_SECRET", "GITEA_REDIRECT_URI", "GITEA_REPOSITORY")
    values = tuple(os.getenv(key) for key in keys)
    if any(not value for value in values):
        raise HTTPException(503, "Configure the local Gitea OAuth application first")
    base, client_id, client_secret, redirect_uri, repository = values
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+", repository):
        raise HTTPException(503, "Invalid Gitea repository setting")
    return base.rstrip("/"), client_id, client_secret, redirect_uri, repository


def expire(state):
    for key, value in list(state.items()):
        if value[0] <= monotonic():
            del state[key]


@router.get("/connect")
def connect():
    base, client_id, _, redirect_uri, _ = config()
    state, verifier = token_urlsafe(32), token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
    with session_lock:
        expire(pending)
        if len(pending) >= 100:
            raise HTTPException(429, "Too many pending connection attempts")
        pending[state] = (monotonic() + 600, verifier)
    query = urlencode({
        "response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri,
        "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
        "scope": "write:issue read:repository",
    })
    response = RedirectResponse(f"{base}/login/oauth/authorize?{query}")
    response.set_cookie("deploybridge_oauth", state, httponly=True, samesite="lax", max_age=600,
                        secure=urlsplit(redirect_uri).scheme == "https")
    return response


@router.get("/callback")
def callback(request: Request, code: str, state: str):
    base, client_id, secret, redirect_uri, _ = config()
    binding = request.cookies.get("deploybridge_oauth", "")
    if not hmac.compare_digest(binding.encode(), state.encode()):
        raise HTTPException(400, "Invalid OAuth state")
    with session_lock:
        expire(pending)
        attempt = pending.pop(state, None)
    if attempt is None:
        raise HTTPException(400, "OAuth state expired or used")
    response = httpx.post(
        f"{os.getenv('GITEA_INTERNAL_URL', base).rstrip('/')}/login/oauth/access_token",
        data={"grant_type": "authorization_code", "code": code, "client_id": client_id,
              "client_secret": secret, "redirect_uri": redirect_uri, "code_verifier": attempt[1]},
        timeout=10,
    )
    response.raise_for_status()
    token = response.json().get("access_token")
    if not token:
        raise HTTPException(502, "OAuth provider did not return an access token")
    session = token_urlsafe(32)
    with session_lock:
        expire(sessions)
        sessions[session] = (monotonic() + 3_600, token)
    redirect = RedirectResponse("/", status_code=303)
    redirect.delete_cookie("deploybridge_oauth")
    redirect.set_cookie(cookie_name, session, httponly=True, samesite="strict", max_age=3_600,
                        secure=urlsplit(redirect_uri).scheme == "https")
    return redirect


def existing_markers(client, endpoint):
    existing = set()
    for page in range(1, 101):
        response = client.get(endpoint, params={"state": "all", "limit": 50, "page": page})
        response.raise_for_status()
        issues = response.json()
        for issue in issues:
            existing.update(re.findall(r"deploybridge:[a-f0-9]{64}", issue.get("body") or ""))
        if len(issues) < 50:
            return existing
    raise HTTPException(409, "Gitea handoff repository exceeds the reconciliation limit")


@router.post("/handoff/{run_id}")
def handoff(request: Request, run_id: str):
    # This custom header is required alongside the strict SameSite session.
    from .api import operator_request

    operator_request(request.headers.get("x-deploybridge-operator", ""))
    base, _, _, _, repository = config()
    with session_lock:
        expire(sessions)
        session = sessions.get(request.cookies.get(cookie_name))
    if session is None:
        raise HTTPException(401, "Connect Gitea before handing off work")
    engine = request.app.state.engine
    internal = os.getenv("GITEA_INTERNAL_URL", base).rstrip("/")
    endpoint = f"{internal}/api/v1/repos/{repository}/issues"
    sent = 0
    # Serialize one sandbox handoff per tenant with rollback. A remote issue marker
    # allows an interrupted request to discover effects before sending again.
    with engine.store.transaction(write=True) as tx:
        tx.lock_tenant("sales")
        run = load_run(tx, "sales", run_id)
        if run["state"] != "reconciled":
            raise HTTPException(409, "Reconcile the run before handing off work")
        rows = tx.execute(
            "SELECT id FROM outbox WHERE tenant=? AND run_id=? AND kind=? AND state=? ORDER BY id",
            ("sales", run_id, "sales_followup", "pending"),
        ).fetchall()
        if rows:
            with httpx.Client(headers={"Authorization": f"Bearer {session[1]}"}, timeout=10) as client:
                existing = existing_markers(client, endpoint)
                for row in rows:
                    identity = row["id"]
                    marker = f"deploybridge:{identity}"
                    if marker not in existing:
                        response = client.post(endpoint, json={
                            "title": f"Sales follow-up {identity[:10]}",
                            "body": f"Follow-up from a synthetic DeployBridge run.\n\n{marker}",
                        })
                        response.raise_for_status()
                        sent += 1
                    tx.execute("UPDATE outbox SET state=? WHERE tenant=? AND id=?",
                               ("delivered", "sales", identity))
            event(tx, "sales", run_id, "gitea_handoff")
    return {"new_issues": sent, "handoff_rows": len(rows)}
