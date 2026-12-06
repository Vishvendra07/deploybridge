"""Optional local-model suggestions over field names and independently eligible columns."""

import json
import os
import re
from urllib.parse import urlsplit

import httpx


def field_tokens(name):
    separated = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
    return set(re.findall(r"[a-z0-9]+", separated.lower()))


def suggest(fields, current):
    endpoint = os.getenv("DEPLOYBRIDGE_MODEL_URL")
    model = os.getenv("DEPLOYBRIDGE_MODEL_NAME")
    if not endpoint or not model:
        return {"available": False, "suggestions": {}}
    parsed = urlsplit(endpoint)
    if (
        parsed.scheme != "http" or parsed.hostname not in ("localhost", "127.0.0.1", "host.docker.internal")
        or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment
    ):
        raise ValueError("Mapping suggestions require a local inference endpoint")
    source_tokens = {name: field_tokens(name) for name, types in fields.items() if "str" in types}
    eligible = {}
    for key, configured in current.items():
        target = field_tokens(key)
        matches = sorted(name for name, tokens in source_tokens.items() if target and target.issubset(tokens))
        if matches:
            eligible[key] = matches
        elif configured in source_tokens:
            eligible[key] = [configured]
    if not eligible:
        return {"available": True, "suggestions": {}}
    schema = {
        "type": "object",
        "properties": {key: {"type": "string", "enum": names} for key, names in eligible.items()},
        "required": list(eligible),
        "additionalProperties": False,
    }
    payload = {
        "model": model, "temperature": 0, "max_tokens": 240,
        "response_format": {"type": "json_object", "schema": schema},
        "messages": [
            {
                "role": "system",
                "content": "Map each target field to one of its eligible source columns. Return a flat JSON object.",
            },
            {"role": "user", "content": json.dumps({"eligible_columns": eligible})},
        ],
    }
    with httpx.Client(timeout=45, trust_env=False, follow_redirects=False) as client:
        response = client.post(endpoint.rstrip("/") + "/v1/chat/completions", json=payload)
    response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    try:
        proposal = json.loads(content)
    except (TypeError, json.JSONDecodeError):
        return {"available": True, "suggestions": {}, "discarded": True}
    if not isinstance(proposal, dict):
        return {"available": True, "suggestions": {}, "discarded": True}
    return {"available": True, "suggestions": {
        key: value for key, value in proposal.items() if key in eligible and isinstance(value, str)
        and value in eligible[key] and value != current[key]
    }}
