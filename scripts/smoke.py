"""Exercise all three scenarios through the live local API, including restart-safe replay."""

import argparse
import json
from pathlib import Path
import time

import httpx


def run(client, tenant):
    path = f"/api/deployments/{tenant}"

    def call(method, suffix, payload=None):
        response = client.request(method, path + suffix, json=payload)
        response.raise_for_status()
        return response.json()

    discovery = call("GET", "/discover")
    planned = call("POST", "/runs")
    assert planned["state"] in ("planned", "approved"), "Expected a new or approved migration"
    assert planned["id"] == call("POST", "/runs")["id"]
    path += "/runs/" + planned["id"]
    if planned["state"] == "planned":
        call("POST", "/approve", {"operator":"smoke-runner", "skip_review":True})
    first = call("POST", "/apply")
    deadline = time.monotonic() + 60
    applied = first["run"]
    while applied["state"] in ("approved", "applying") and time.monotonic() < deadline:
        time.sleep(.5)
        applied = call("GET", "")
    assert applied["state"] == "applied"
    repeat = call("POST", "/apply")
    assert repeat["written"] == 0
    reconciled = call("POST", "/reconcile")
    assert reconciled["verified"]
    support = call("GET", "/support")
    assert "changes" not in support
    rolled_back = call("POST", "/rollback")
    assert rolled_back["restored"] == applied["applied"]
    assert not rolled_back["conflicts"]
    return {
        "deployment":tenant, "connector":discovery["config"]["source"],
        "source_records":discovery["records"], "run_id":planned["id"],
        "outcomes":support["outcome_counts"], "applied":applied["applied"],
        "replay_writes":repeat["written"], "reconciled":reconciled["matched"],
        "rolled_back":rolled_back["restored"], "checks":"passed",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8098")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    with httpx.Client(base_url=args.base, headers={"X-DeployBridge-Operator":"demo-operator"}, timeout=35) as client:
        report = [run(client, tenant) for tenant in ("healthcare", "logistics", "sales")]
    serialized = json.dumps(report, indent=2) + "\n"
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(serialized, encoding="utf-8")
    print(serialized)


if __name__ == "__main__":
    main()
