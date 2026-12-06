from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from bridge.api import create_app


def test_oauth_state_pkce_and_idempotent_issue_reconciliation(tmp_path, monkeypatch):
    for key, value in {
        "GITEA_BASE_URL":"http://localhost:8030", "GITEA_CLIENT_ID":"demo-test-app",
        "GITEA_CLIENT_SECRET":"demo-test-secret", "GITEA_REDIRECT_URI":"http://testserver/api/connectors/gitea/callback",
        "GITEA_REPOSITORY":"sandbox/follow-ups",
    }.items():
        monkeypatch.setenv(key, value)
    import httpx
    from bridge import gitea

    issues = []
    class LocalIssueAPI:
        def __init__(self, *_, **__):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def get(self, endpoint, params):
            assert endpoint.endswith("/api/v1/repos/sandbox/follow-ups/issues")
            return httpx.Response(200, json=issues, request=httpx.Request("GET", endpoint))

        def post(self, endpoint, json):
            issues.append(json)
            return httpx.Response(201, json=json, request=httpx.Request("POST", endpoint))

    def token(endpoint, data, timeout):
        assert data["grant_type"] == "authorization_code"
        assert len(data["code_verifier"]) > 32
        return httpx.Response(200, json={"access_token":"demo-exchange"}, request=httpx.Request("POST", endpoint))

    monkeypatch.setattr(gitea.httpx, "post", token)
    with TestClient(create_app(str(tmp_path / "oauth.sqlite"))) as client:
        connected = client.get("/api/connectors/gitea/connect", follow_redirects=False)
        assert connected.status_code == 307
        params = parse_qs(urlsplit(connected.headers["location"]).query)
        assert params["code_challenge_method"] == ["S256"]
        callback = "/api/connectors/gitea/callback"
        assert client.get(callback, params={"code":"demo","state":"wrong"}).status_code == 400
        assert client.get(callback, params={"code":"demo","state":params["state"][0]}, follow_redirects=False).status_code == 303
        assert client.get(callback, params={"code":"demo","state":params["state"][0]}).status_code == 400
        header = {"X-DeployBridge-Operator":"demo-operator"}
        url = "/api/deployments/sales/runs"
        migration = client.post(url, headers=header).json()["id"]
        run = url + "/" + migration
        client.post(run + "/approve", headers=header, json={"operator":"test","skip_review":True}).raise_for_status()
        client.post(run + "/apply", headers=header).raise_for_status()
        client.post(run + "/reconcile", headers=header).raise_for_status()
        with monkeypatch.context() as patch:
            patch.setattr(gitea.httpx, "Client", LocalIssueAPI)
            url = "/api/connectors/gitea/handoff/" + migration
            assert client.post(url, headers=header).json() == {"new_issues":2,"handoff_rows":2}
            assert client.post(url, headers=header).json() == {"new_issues":0,"handoff_rows":0}
    assert len(issues) == 2
    assert all("example.test" not in issue["body"] for issue in issues)
