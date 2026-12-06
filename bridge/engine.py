from collections import Counter, defaultdict
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from uuid import uuid4

from .config import get_config
from .connectors import fixture, source_rows


class Conflict(ValueError):
    """The requested operation would overwrite current state."""


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(value):
    return sha256(canonical(value).encode()).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def normalize(row):
    email = row.get("email", "").lower()
    phone = re.sub(r"\D", "", row.get("phone", ""))
    if len(phone) == 11 and phone.startswith("1"):
        phone = phone[1:]
    row["email"] = email if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) else ""
    row["phone"] = phone if len(phone) == 10 else ""


def load_run(tx, tenant, run_id):
    row = tx.execute("SELECT * FROM migration WHERE tenant = ? AND id = ?", (tenant, run_id)).fetchone()
    if row is None:
        raise KeyError("Run was not found in this deployment")
    return row


def event(tx, tenant, run_id, code):
    tx.execute("INSERT INTO activity VALUES (?, ?, ?, ?, ?)", (tenant, uuid4().hex, run_id, code, now()))


def prepare_rows(config, source, current):
    fields = config["fields"]
    normalized = []
    for row in source:
        projected = {
            field: row.get(column).strip() if isinstance(row.get(column), str) else ""
            for field, column in fields.items()
        }
        if config["source"] == "csv":
            normalize(projected)
        normalized.append(projected)
    frequencies = {field: Counter(row[field] for row in normalized if row.get(field))
                   for field in ("id", "email", "phone")}
    indexes = defaultdict(set)
    for identity, snapshot in current.items():
        for signal in ("email", "phone"):
            value = snapshot["document"].get(signal)
            if value:
                indexes[signal, value].add(identity)

    changes = []
    for row in normalized:
        source_id = row["id"]
        stage = config["stages"].get(row["stage"])
        matches = sorted(set().union(*(indexes[k, row.get(k)] for k in ("email", "phone"))))
        action, reason = "ready", ""
        target_id = source_id
        if not source_id or not row["name"] or stage is None:
            action, reason = "rejected", "Required source field or stage mapping is missing"
        elif frequencies["id"][source_id] > 1:
            action, reason = "rejected", "Source identifier occurs more than once"
        elif config["source"] == "csv":
            # An independent signal that already identifies one existing row should not
            # be blocked by a different source row presenting conflicting signals.
            strong = [k for k in ("email", "phone") if row.get(k) and frequencies[k][row[k]] == 1]
            if len(matches) > 1 or not strong:
                action, reason = "review", "Identity signals conflict or are insufficient"
            elif matches:
                target_id = matches[0]
        prior = current.get(target_id)
        document = {**row, "id": target_id, "stage": stage or row["stage"]}
        changes.append({
            "source_id": source_id, "target_id": target_id, "document": document,
            "action": action, "reason": reason, "candidates": matches,
            "expected_version": prior["version"] if prior else None,
            "operation": "unchanged" if prior and prior["document"] == document else
                         ("update" if prior else "create"),
        })
    collisions = Counter(row["target_id"] for row in changes if row["action"] == "ready")
    for row in changes:
        if row["action"] == "ready" and collisions[row["target_id"]] > 1:
            row.update(action="review", reason="Multiple source rows resolve to one target")
    return sorted(changes, key=lambda row: (row["source_id"], canonical(row)))


class Engine:
    def __init__(self, store):
        self.store = store

    def seed(self):
        with self.store.transaction(write=True) as tx:
            result = tx.execute("INSERT INTO bridges VALUES (?) ON CONFLICT DO NOTHING", ("sales",))
            if result.rowcount:
                for document in fixture("sales", "target.json"):
                    tx.execute("INSERT INTO target VALUES (?, ?, ?, ?)", (
                        "sales", document["id"], canonical(document), uuid4().hex,
                    ))

    def discover(self, tenant):
        config = get_config(tenant)
        rows = source_rows(config)
        return {"config": config, "schema": describe(rows), "records": len(rows)}

    def prepare(self, tenant):
        config = get_config(tenant)
        rows = source_rows(config)
        with self.store.transaction(write=True) as tx:
            tx.lock_tenant(tenant)
            if config["source"] == "shipment":
                inbox = tx.execute(
                    "SELECT document FROM webhook_inbox WHERE tenant=? ORDER BY received_at, delivery", (tenant,),
                ).fetchall()
                updates = {}
                for entry in inbox:
                    item = json.loads(entry["document"])
                    updates[item["tracking_number"]] = item
                rows = [row for row in rows if row.get("tracking_number") not in updates]
                rows.extend(updates.values())
            target = {
                row["identity"]: {"version": row["version"], "document": json.loads(row["document"])}
                for row in tx.execute("SELECT * FROM target WHERE tenant=?", (tenant,))
            }
            plan = {
                "config": config, "schema": describe(rows),
                "source_digest": digest(sorted(rows, key=canonical)),
                "changes": prepare_rows(config, rows, target),
            }
            plan_hash = digest(plan)
            run_id = plan_hash
            while True:
                existing = tx.execute(
                    "SELECT state FROM migration WHERE tenant=? AND id=?", (tenant, run_id),
                ).fetchone()
                if not existing or existing["state"] not in ("rolled_back", "superseded"):
                    break
                run_id = digest([plan_hash, run_id])
            inserted = tx.execute(
                "INSERT INTO migration(tenant,id,state,plan) VALUES (?,?,?,?) ON CONFLICT DO NOTHING",
                (tenant, run_id, "planned", canonical(plan)),
            )
            if inserted.rowcount:
                event(tx, tenant, run_id, "plan_prepared")
        return self.status(tenant, run_id)

    def resolve(self, tenant, run_id, source_id, target_id):
        with self.store.transaction(write=True) as tx:
            tx.lock_tenant(tenant)
            record = load_run(tx, tenant, run_id)
            prior_resolution = tx.execute(
                "SELECT * FROM identity_resolution WHERE tenant=? AND source_run=?", (tenant, run_id),
            ).fetchone()
            if prior_resolution:
                if (prior_resolution["source_id"], prior_resolution["target_id"]) != (source_id, target_id):
                    raise Conflict("A different identity resolution superseded this dry run")
                return self.status(tenant, prior_resolution["resolution_run"])
            if record["state"] != "planned":
                raise Conflict("Only a planned migration can resolve a held identity")
            plan = json.loads(record["plan"])
            matches = [row for row in plan["changes"] if row["source_id"] == source_id and row["action"] == "review"]
            if len(matches) != 1 or target_id not in matches[0]["candidates"]:
                raise Conflict("Select a discovered candidate for this held identity")
            if any(row["target_id"] == target_id and row["action"] == "ready" for row in plan["changes"]):
                raise Conflict("This canonical record already has an approved mapping in the preview")
            target = tx.execute(
                "SELECT * FROM target WHERE tenant=? AND identity=?", (tenant, target_id),
            ).fetchone()
            if not target:
                raise Conflict("Canonical record changed since discovery")
            prior = json.loads(target["document"])
            row = matches[0]
            document = {**row["document"], "id":target_id}
            # Resolve the association without replacing established identity signals.
            for field in ("email", "phone"):
                document[field] = prior.get(field) or document.get(field, "")
            row.update(
                target_id=target_id, action="ready", reason="Operator resolved the identity",
                document=document, expected_version=target["version"],
                operation="unchanged" if prior == document else "update",
            )
            plan["parent_run"] = run_id
            resolution_id = digest(plan)
            tx.execute("INSERT INTO migration(tenant,id,state,plan) VALUES (?,?,?,?)", (
                tenant, resolution_id, "planned", canonical(plan),
            ))
            tx.execute("INSERT INTO identity_resolution VALUES (?,?,?,?,?)", (
                tenant, run_id, source_id, target_id, resolution_id,
            ))
            tx.execute("UPDATE migration SET state=? WHERE tenant=? AND id=?", ("superseded", tenant, run_id))
            event(tx, tenant, run_id, "plan_superseded")
            event(tx, tenant, resolution_id, "identity_resolved")
        return self.status(tenant, resolution_id)

    def approve(self, tenant, run_id, operator, skip_review):
        with self.store.transaction(write=True) as tx:
            tx.lock_tenant(tenant)
            record = load_run(tx, tenant, run_id)
            if record["state"] == "approved":
                if record["approved_by"] != operator:
                    raise Conflict("Run already approved by another operator")
            elif record["state"] == "planned":
                plan = json.loads(record["plan"])
                held = [row["source_id"] for row in plan["changes"] if row["action"] == "review"]
                if held and not skip_review:
                    raise Conflict("Confirm that unresolved identity rows should stay on hold")
                tx.execute("UPDATE migration SET state=?, approved_by=?, review=? WHERE tenant=? AND id=?", (
                    "approved", operator, canonical(held), tenant, run_id,
                ))
                event(tx, tenant, run_id, "approved")
            else:
                raise Conflict("Only a planned run can be approved")
        return self.status(tenant, run_id)

    def apply_batch(self, tenant, run_id, size=25):
        with self.store.transaction(write=True) as tx:
            tx.lock_tenant(tenant)
            record = load_run(tx, tenant, run_id)
            if record["state"] in ("applied", "reconciled"):
                return {"written": 0, "remaining": 0}
            if record["state"] not in ("approved", "applying"):
                raise Conflict("Plan must be approved before apply")
            plan = json.loads(record["plan"])
            completed = {row["identity"] for row in tx.execute(
                "SELECT identity FROM journal WHERE tenant=? AND run_id=?", (tenant, run_id),
            )}
            pending = [
                row for row in plan["changes"]
                if row["action"] == "ready" and row["operation"] != "unchanged"
                and row["target_id"] not in completed
            ]
            if record["state"] == "approved":
                event(tx, tenant, run_id, "apply_started")
            for row in pending[:size]:
                identity = row["target_id"]
                prior = tx.execute("SELECT * FROM target WHERE tenant=? AND identity=?", (tenant, identity)).fetchone()
                if (prior["version"] if prior else None) != row["expected_version"]:
                    raise Conflict("Target changed after the dry run")
                new_version = uuid4().hex
                tx.execute(
                    "INSERT INTO target VALUES (?,?,?,?) ON CONFLICT (tenant,identity) DO UPDATE "
                    "SET document=excluded.document, version=excluded.version",
                    (tenant, identity, canonical(row["document"]), new_version),
                )
                tx.execute("INSERT INTO journal VALUES (?,?,?,?,?)", (
                    tenant, run_id, identity, prior["document"] if prior else None, new_version,
                ))
                kind = plan["config"]["outbox"]
                stage = row["document"]["stage"]
                if (kind == "shipment_exception" and stage == "Exception") or (
                    kind == "sales_followup" and stage != "Archived"
                ):
                    tx.execute("INSERT INTO outbox VALUES (?,?,?,?,?)", (
                        tenant, digest([run_id, identity, kind]), run_id, kind, "pending",
                    ))
            remaining = max(len(pending) - size, 0)
            tx.execute("UPDATE migration SET state=? WHERE tenant=? AND id=?", (
                "applying" if remaining else "applied", tenant, run_id,
            ))
            if not remaining:
                event(tx, tenant, run_id, "applied")
            return {"written": min(len(pending), size), "remaining": remaining}

    def apply(self, tenant, run_id):
        result = self.apply_batch(tenant, run_id)
        written = result["written"]
        while result["remaining"]:
            result = self.apply_batch(tenant, run_id)
            written += result["written"]
        return {"written": written, "run": self.status(tenant, run_id)}

    def reconcile(self, tenant, run_id):
        with self.store.transaction(write=True) as tx:
            tx.lock_tenant(tenant)
            row = load_run(tx, tenant, run_id)
            if row["state"] not in ("applied", "reconciled"):
                raise Conflict("Apply must finish before reconciliation")
            plan = json.loads(row["plan"])
            matches = 0
            drift = []
            for change in plan["changes"]:
                if change["action"] != "ready":
                    continue
                identity = change["target_id"]
                target = tx.execute(
                    "SELECT document FROM target WHERE tenant=? AND identity=?", (tenant, identity),
                ).fetchone()
                if target and target["document"] == canonical(change["document"]):
                    matches += 1
                else:
                    drift.append(identity)
            if not drift and row["state"] != "reconciled":
                tx.execute("UPDATE migration SET state=? WHERE tenant=? AND id=?", ("reconciled", tenant, run_id))
                event(tx, tenant, run_id, "reconciled")
            return {"matched": matches, "drift": drift, "verified": not drift}

    def rollback(self, tenant, run_id):
        with self.store.transaction(write=True) as tx:
            tx.lock_tenant(tenant)
            record = load_run(tx, tenant, run_id)
            if record["state"] == "rolled_back":
                return json.loads(record["rollback_result"])
            if record["state"] not in ("applying", "applied", "reconciled"):
                raise Conflict("Run has no applied changes to roll back")
            result = {"restored": 0, "conflicts": []}
            for change in tx.execute(
                "SELECT * FROM journal WHERE tenant=? AND run_id=? ORDER BY identity", (tenant, run_id),
            ).fetchall():
                scope = (tenant, change["identity"], change["new_version"])
                if change["prior_document"] is None:
                    updated = tx.execute("DELETE FROM target WHERE tenant=? AND identity=? AND version=?", scope)
                else:
                    updated = tx.execute(
                        "UPDATE target SET document=?, version=? WHERE tenant=? AND identity=? AND version=?",
                        (change["prior_document"], uuid4().hex, *scope),
                    )
                if updated.rowcount:
                    result["restored"] += 1
                else:
                    result["conflicts"].append(change["identity"])
            tx.execute(
                "UPDATE outbox SET state=? WHERE tenant=? AND run_id=? AND state=?",
                ("cancelled", tenant, run_id, "pending"),
            )
            tx.execute("UPDATE migration SET state=?,rollback_result=? WHERE tenant=? AND id=?", (
                "rolled_back", canonical(result), tenant, run_id,
            ))
            event(tx, tenant, run_id, "rolled_back")
            return result

    def status(self, tenant, run_id):
        with self.store.transaction() as tx:
            row = load_run(tx, tenant, run_id)
            activity = [dict(entry) for entry in tx.execute(
                "SELECT code,at FROM activity WHERE tenant=? AND run_id=? ORDER BY at,id", (tenant, run_id),
            )]
            outputs = dict((entry["state"], entry["count"]) for entry in tx.execute(
                "SELECT state,COUNT(*) AS count FROM outbox WHERE tenant=? AND run_id=? GROUP BY state",
                (tenant, run_id),
            ))
            applied = tx.execute(
                "SELECT COUNT(*) AS total FROM journal WHERE tenant=? AND run_id=?", (tenant, run_id),
            ).fetchone()["total"]
        return {
            "id": run_id, "tenant": tenant, "state": row["state"], "plan": json.loads(row["plan"]),
            "approved_by": row["approved_by"], "applied": applied, "plan_hash": digest(json.loads(row["plan"])),
            "rollback": json.loads(row["rollback_result"]) if row["rollback_result"] else None,
            "activity": activity, "outputs": outputs,
        }

    def support_bundle(self, tenant, run_id):
        record = self.status(tenant, run_id)
        return {
            "format": 1, "tenant": tenant, "state": record["state"], "run_id": run_id,
            "config_revision": record["plan"]["config"]["version"], "applied": record["applied"],
            "activity_codes": [item["code"] for item in record["activity"]],
            "outcome_counts": dict(Counter(row["action"] for row in record["plan"]["changes"])),
            "outbox_counts": record["outputs"],
        }

    def webhook(self, delivery, item):
        tenant = "logistics"
        content = canonical(item)
        fingerprint = digest(item)
        with self.store.transaction(write=True) as tx:
            tx.lock_tenant(tenant)
            created = tx.execute(
                "INSERT INTO webhook_inbox (tenant,delivery,digest,document,received_at) "
                "VALUES (?,?,?,?,?) ON CONFLICT DO NOTHING",
                (tenant, delivery, fingerprint, content, now()),
            ).rowcount
            if not created:
                existing = tx.execute(
                    "SELECT digest FROM webhook_inbox WHERE tenant=? AND delivery=?", (tenant, delivery),
                ).fetchone()
                if existing["digest"] != fingerprint:
                    raise Conflict("Delivery identifier is already bound to different content")
            return {"accepted": True, "replayed": not created}


def describe(rows):
    fields = defaultdict(set)
    for row in rows:
        for key, value in row.items():
            fields[key].add(type(value).__name__)
    return {key: sorted(value) for key, value in sorted(fields.items())}
