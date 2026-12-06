import csv
import json
import os

import httpx

from .config import ROOT


def fixture(tenant, name):
    return json.loads((ROOT / "scenarios" / tenant / name).read_text(encoding="utf-8"))


def fetch_list(client, url, params=None):
    response = client.get(url, params=params)
    response.raise_for_status()
    return response.json()


def fhir_rows():
    base = os.getenv("FHIR_BASE_URL")
    if base:
        resources = []
        with httpx.Client(timeout=15) as client:
            for resource in ("Patient", "Appointment", "DocumentReference"):
                bundle = fetch_list(client, f"{base}/{resource}", {"_count": 100})
                if any(link["relation"] == "next" for link in bundle.get("link", [])):
                    raise ValueError("FHIR demo snapshot exceeds the connector's page limit")
                resources.extend(entry["resource"] for entry in bundle.get("entry", []))
    else:
        resources = [entry["resource"] for entry in fixture("healthcare", "bundle.json")["entry"]]
    patients = {
        resource["id"]: resource["name"][0]["text"]
        for resource in resources if resource["resourceType"] == "Patient"
    }
    documents = {
        resource["subject"]["reference"]: resource["description"]
        for resource in resources if resource["resourceType"] == "DocumentReference"
    }
    rows = []
    for resource in resources:
        if resource["resourceType"] != "Appointment":
            continue
        patient = next(
            (item["actor"]["reference"] for item in resource["participant"]
             if item.get("actor", {}).get("reference", "").startswith("Patient/")),
            "Patient/",
        )
        rows.append({
            "appointment_id": resource["id"], "patient_alias": patients.get(patient[8:]),
            "status": resource["status"], "document": documents.get(patient, ""),
        })
    return rows


def source_rows(config):
    match config["source"]:
        case "fhir":
            return fhir_rows()
        case "shipment":
            base = os.getenv("SHIPMENT_BASE_URL")
            if base:
                with httpx.Client(timeout=10) as client:
                    return fetch_list(client, f"{base}/shipments")
            return fixture("logistics", "shipments.json")
        case "csv":
            with (ROOT / "scenarios" / config["tenant"] / "export.csv").open(
                encoding="utf-8-sig", newline=""
            ) as stream:
                return list(csv.DictReader(stream))
        case _:
            raise ValueError("Unsupported source connector")


def public_github_repositories(owner):
    with httpx.Client(timeout=10, headers={"Accept": "application/vnd.github+json"}) as client:
        rows = fetch_list(client, f"https://api.github.com/users/{owner}/repos", {"per_page": 30})
    return [{"id": row["id"], "name": row["name"], "archived": row["archived"]} for row in rows]
