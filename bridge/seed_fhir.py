import os
import time

import httpx

from .connectors import fixture


def main():
    base = os.environ["FHIR_BASE_URL"]
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        try:
            status = httpx.get(f"{base}/metadata", timeout=10)
            if status.is_success:
                break
        except httpx.RequestError:
            pass
        time.sleep(3)
    else:
        raise RuntimeError("FHIR sandbox did not become healthy")
    bundle = fixture("healthcare", "bundle.json")
    response = httpx.post(
        base, json=bundle,
        headers={"Content-Type": "application/fhir+json"}, timeout=90,
    )
    response.raise_for_status()
    entries = response.json().get("entry", [])
    if len(entries) != len(bundle["entry"]) or any(
        not entry.get("response", {}).get("status", "").startswith("2") for entry in entries
    ):
        raise RuntimeError("FHIR did not accept every synthetic bundled resource")


if __name__ == "__main__":
    main()
