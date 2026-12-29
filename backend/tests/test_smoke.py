def test_svj_endpoint(client):
    r = client.get("/api/svj")
    assert r.status_code == 200
    assert r.json()["id"] == 1


def test_foreign_origin_is_blocked(client):
    r = client.post("/api/accounting/reset", headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_foreign_host_is_blocked(client):
    r = client.get("/api/svj", headers={"Host": "evil.example"})
    assert r.status_code == 403
