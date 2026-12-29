"""Ustavující shromáždění (při založení SVJ) se počítá jako shromáždění daného roku."""
from datetime import date

Y = date.today().year


def _founding(client, status="held"):
    r = client.post("/api/meetings", json={
        "kind": "founding", "meeting_date": f"{Y}-02-20", "location": "Společné prostory",
    })
    assert r.status_code == 200, r.text
    m = r.json()
    if status != "planned":
        assert client.put(f"/api/meetings/{m['id']}", json={"status": status}).status_code == 200
    return m


def _assembly_item(client):
    items = client.get("/api/obligations", params={"year": Y, "today": f"{Y}-11-01"}).json()["items"]
    return next(i for i in items if i["code"] == "assembly")


def test_founding_kind_accepted_and_labelled(client):
    m = _founding(client, status="planned")
    d = client.get(f"/api/meetings/{m['id']}").json()
    assert d["kind"] == "founding"
    assert d["kind_label"] == "Ustavující shromáždění"
    assert d["title"] == "Ustavující shromáždění"


def test_founding_counts_for_annual_obligation(client):
    assert _assembly_item(client)["status"] != "done"
    _founding(client)
    it = _assembly_item(client)
    assert it["status"] == "done"
    assert any("ustavujícím" in n for n in it.get("notes", []))
    lst = client.get("/api/meetings").json()
    assert lst["held_in_current_year"] == 1


def test_founding_has_quorum_like_assembly(client):
    m = _founding(client, status="planned")
    d = client.get(f"/api/meetings/{m['id']}").json()
    entries = [{"apartment_id": a["apartment_id"], "present": True, "representation": "personal"}
               for a in d["apartments"]]
    r = client.put(f"/api/meetings/{m['id']}/attendance", json={"entries": entries})
    assert r.status_code == 200, r.text
    d = client.get(f"/api/meetings/{m['id']}").json()
    assert d["quorate"] is True and d["present_percent"] == 100


def test_invalid_kind_rejected(client):
    r = client.post("/api/meetings", json={"kind": "nesmysl", "meeting_date": f"{Y}-02-20"})
    assert r.status_code == 400
