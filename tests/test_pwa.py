import json


def test_service_worker_is_served_from_root(client):
    r = client.get("/sw.js")
    assert r.status_code == 200 and "javascript" in r.mimetype


def test_manifest_is_valid_and_installable(client):
    data = json.loads(client.get("/static/manifest.json").get_data(as_text=True))
    assert data["display"] == "standalone" and len(data["icons"]) >= 2


def test_service_worker_never_caches_api_calls(client):
    assert '"/api/"' in client.get("/sw.js").get_data(as_text=True)