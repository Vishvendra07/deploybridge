import json

import httpx

from bridge.suggestions import suggest


def test_suggestions_never_cross_the_target_specific_allowlist(monkeypatch):
    monkeypatch.setenv("DEPLOYBRIDGE_MODEL_URL", "http://127.0.0.1:18790")
    monkeypatch.setenv("DEPLOYBRIDGE_MODEL_NAME", "fixture-local")
    real_client = httpx.Client

    def reply(request):
        sent = json.loads(request.content)
        schema = sent["response_format"]["schema"]
        assert schema["properties"]["name"]["enum"] == ["displayName"]
        assert schema["properties"]["id"]["enum"] == ["legacy_id"]
        assert schema["properties"]["detail"]["enum"] == ["company"]
        output = {"id": "displayName", "name": "displayName", "detail": "company", "other": "office_phone"}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(output)}}]})

    monkeypatch.setattr(httpx, "Client", lambda **options: real_client(transport=httpx.MockTransport(reply), **options))
    fields = {column: ["str"] for column in ("displayName", "legacy_id", "office_phone", "company")}
    current = {"id": "legacy_id", "name": "office_phone", "detail": "company"}
    assert suggest(fields, current) == {"available": True, "suggestions": {"name": "displayName"}}
