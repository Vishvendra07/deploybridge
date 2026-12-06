import argparse
import json
import os
import sys

import httpx

from .config import TENANTS


def main():
    parser = argparse.ArgumentParser(prog="deploybridge")
    parser.add_argument("--base", default="http://127.0.0.1:8098")
    parser.add_argument("action", choices=(
        "discover", "plan", "status", "resolve", "approve", "apply", "reconcile", "rollback", "support",
    ))
    parser.add_argument("tenant", choices=TENANTS)
    parser.add_argument("run", nargs="?")
    parser.add_argument("--operator", default="local-operator")
    parser.add_argument("--source-id")
    parser.add_argument("--target-id")
    parser.add_argument("--hold-ambiguous", action="store_true")
    args = parser.parse_args()

    prefix = f"/api/deployments/{args.tenant}"
    method, body = "GET", None
    if args.action == "discover":
        suffix = "/discover"
    elif args.action == "plan":
        method, suffix = "POST", "/runs"
    else:
        if not args.run:
            parser.error("this operation requires a run ID")
        suffix = f"/runs/{args.run}"
        if args.action != "status":
            suffix += f"/{args.action}"
        if args.action not in ("status", "support"):
            method = "POST"
        if args.action == "resolve":
            if not args.source_id or not args.target_id:
                parser.error("resolve requires --source-id and --target-id")
            body = {"source_id": args.source_id, "target_id": args.target_id}
        if args.action == "approve":
            body = {"operator": args.operator, "skip_review": args.hold_ambiguous}

    try:
        response = httpx.request(
            method, args.base.rstrip("/") + prefix + suffix, json=body, timeout=35,
            headers={"X-DeployBridge-Operator": os.getenv("DEPLOYBRIDGE_OPERATOR_TOKEN", "demo-operator")},
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        print(error.response.text, file=sys.stderr)
        return 1
    except httpx.RequestError as error:
        print(str(error), file=sys.stderr)
        return 1
    print(json.dumps(response.json(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
