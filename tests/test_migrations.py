from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import hmac
import json
import os

import pytest
from fastapi.testclient import TestClient

from bridge.api import create_app
from bridge.config import TENANTS
from bridge.engine import Conflict, Engine, canonical
from bridge.storage import Store


@pytest.fixture
def engine(tmp_path):
    dsn = os.getenv("DEPLOYBRIDGE_TEST_POSTGRES") or str(tmp_path / "bridge.sqlite")
    store = Store(dsn)
    if store.postgres:
        with store.transaction(write=True) as tx:
            tx.execute("TRUNCATE identity_resolution, webhook_inbox, outbox, activity, journal, migration, target, bridges")
    service = Engine(store)
    service.seed()
    return service


@pytest.mark.parametrize("tenant,expected", [("healthcare", 2), ("logistics", 3), ("sales", 2)])
def test_scenarios(engine, tenant, expected):
    run = engine.prepare(tenant)
    assert engine.prepare(tenant)["id"] == run["id"]
    run_id = run["id"]
    with pytest.raises(Conflict):
        engine.apply(tenant, run_id)
    if tenant == "sales":
        with pytest.raises(Conflict, match="on hold"):
            engine.approve(tenant, run_id, "reviewer", False)
    approved = engine.approve(tenant, run_id, "reviewer", True)
    assert approved["state"] == "approved"
    first = engine.apply_batch(tenant, run_id, 1)
    assert first == {"written": 1, "remaining": expected - 1}
    result = engine.apply(tenant, run_id)
    assert result["written"] == expected - 1
    assert result["run"]["applied"] == expected
    assert engine.apply(tenant, run_id)["written"] == 0
    assert engine.reconcile(tenant, run_id) == {"matched": expected, "drift": [], "verified": True}
    diagnostic = engine.support_bundle(tenant, run_id)
    assert diagnostic["applied"] == expected
    assert "Rowan" not in json.dumps(diagnostic)
    assert "document" not in json.dumps(diagnostic)
    restored = engine.rollback(tenant, run_id)
    assert restored == {"restored": expected, "conflicts":[]}
    assert engine.rollback(tenant, run_id) == restored
    if tenant == "logistics":
        assert engine.status(tenant, run_id)["outputs"] == {"cancelled": 1}


def test_concurrent_retries_and_partition_after_batch(engine):
    tenant = "logistics"
    plan = engine.prepare(tenant)
    run_id = plan["id"]
    engine.approve(tenant, run_id, "reviewer", True)
    first = engine.apply_batch(tenant, run_id, 1)
    assert first["remaining"] == 2
    recovered_engine = Engine(Store(engine.store.dsn))
    with ThreadPoolExecutor(max_workers=3) as pool:
        operations = list(pool.map(lambda _: recovered_engine.apply(tenant, run_id), range(3)))
    assert sum(item["written"] for item in operations) == 2
    assert engine.reconcile(tenant, run_id)["verified"]
    with engine.store.transaction() as tx:
        assert tx.execute("SELECT COUNT(*) AS n FROM outbox WHERE tenant=?", (tenant,)).fetchone()["n"] == 1


def test_rollback_preserves_operator_edit(engine):
    tenant = "sales"
    run = engine.prepare(tenant)
    run_id = run["id"]
    engine.approve(tenant, run_id, "reviewer", True)
    engine.apply(tenant, run_id)
    with engine.store.transaction(write=True) as tx:
        tx.execute("UPDATE target SET document=?,version=? WHERE tenant=? AND identity=?",
                   (canonical({"name":"Operator edit"}), "manual-edit", tenant, "account-rowan"))
    assert engine.reconcile(tenant, run_id)["drift"] == ["account-rowan"]
    result = engine.rollback(tenant, run_id)
    assert result == {"restored":1, "conflicts":["account-rowan"]}
    with engine.store.transaction() as tx:
        row = tx.execute("SELECT version FROM target WHERE tenant=? AND identity=?",
                         (tenant, "account-rowan")).fetchone()
    assert row["version"] == "manual-edit"


def test_stale_plan_cannot_overwrite(engine):
    tenant = "sales"
    run = engine.prepare(tenant)
    run_id = run["id"]
    engine.approve(tenant, run_id, "reviewer", True)
    with engine.store.transaction(write=True) as tx:
        tx.execute("UPDATE target SET version=? WHERE tenant=? AND identity=?", ("changed", tenant, "account-rowan"))
    with pytest.raises(Conflict, match="Target changed"):
        engine.apply(tenant, run_id)
    assert engine.status(tenant, run_id)["applied"] == 0


def test_api_and_webhook(tmp_path, monkeypatch):
    monkeypatch.setenv("SHIPMENT_WEBHOOK_SECRET", "test-signing")
    with TestClient(create_app(str(tmp_path / "http.sqlite"))) as client:
        headers = {"X-DeployBridge-Operator": "demo-operator"}
        assert [row["tenant"] for row in client.get("/api/deployments").json()] == list(TENANTS)
        assert client.post("/api/deployments/logistics/runs").status_code == 401
        path = "/api/connectors/shipment/webhook"
        raw = b'{"tracking_number":"SH-new","route":"East","status":"delayed","service":"standard"}'
        assert client.post(path, content=raw, headers={"X-Delivery-Id":"event-01"}).status_code == 401

        def event_headers(data):
            return {"X-Delivery-Id":"event-01", "X-Signature":"sha256=" + hmac.new(
                b"test-signing", b"event-01." + data, sha256,
            ).hexdigest()}

        assert client.post(path, content=raw, headers=event_headers(raw)).json()["replayed"] is False
        assert client.post(path, content=raw, headers=event_headers(raw)).json()["replayed"] is True
        changed = raw.replace(b"East", b"West")
        assert client.post(path, content=changed, headers=event_headers(changed)).status_code == 409
        prepared = client.post("/api/deployments/logistics/runs", headers=headers).json()
        assert any(row["source_id"] == "SH-new" for row in prepared["plan"]["changes"])
        assert client.get("/api/deployments/healthcare/runs/" + prepared["id"]).status_code == 404
        prefix = "/api/deployments/logistics/runs/" + prepared["id"]
        assert client.post(prefix + "/approve", headers=headers, json={"operator":"reviewer"}).status_code == 200
        assert client.post(prefix + "/apply", headers=headers).json()["written"] == 4
        assert client.post(prefix + "/reconcile", headers=headers).json()["verified"] is True
        assert client.get(prefix + "/support").headers["content-disposition"].startswith("attachment")
        assert client.post(prefix + "/rollback", headers=headers).json()["restored"] == 4


def test_ambiguous_identity_can_be_resolved_into_a_new_dry_run(engine):
    old = engine.prepare("sales")
    with pytest.raises(Conflict, match="already has an approved mapping"):
        engine.resolve("sales", old["id"], "C-10423", "account-rowan")
    new = engine.resolve("sales", old["id"], "C-10423", "account-maya")
    assert new["id"] != old["id"]
    assert engine.resolve("sales", old["id"], "C-10423", "account-maya")["id"] == new["id"]
    assert engine.status("sales", old["id"])["state"] == "superseded"
    with pytest.raises(Conflict):
        engine.approve("sales", old["id"], "reviewer", True)
    assert engine.approve("sales", new["id"], "reviewer", False)["state"] == "approved"
    assert engine.apply("sales", new["id"])["written"] == 3
    with engine.store.transaction() as tx:
        row = tx.execute("SELECT document FROM target WHERE tenant=? AND identity=?",
                         ("sales", "account-maya")).fetchone()
    assert json.loads(row["document"])["phone"] == "7345550119"
