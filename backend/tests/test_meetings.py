"""Testy modulu Shromáždění: podíly, usnášeníschopnost, většiny, per rollam, lhůty, záloha, kontrakt."""
from datetime import date
from fractions import Fraction

import pytest

from services import meetings as svc

Y = 2031


def set_areas(conn, areas):
    """Plochy bytů podle pořadí unit_number (pro přesné hranice podílů)."""
    ids = apt_ids(conn)
    for aid, area in zip(ids, areas):
        conn.execute("UPDATE apartments SET area_sqm = ? WHERE id = ?", (area, aid))
    conn.commit()
    return ids


def apt_ids(conn):
    return [r[0] for r in conn.execute("SELECT id FROM apartments ORDER BY unit_number").fetchall()]


def create(client, **kw):
    body = {"kind": "assembly", "meeting_date": f"{Y}-05-20", "location": "Společná místnost"} | kw
    r = client.post("/api/meetings", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def add_item(client, mid, **kw):
    body = {"title": "Bod", "proposal": "Návrh", "majority_type": "simple_present"} | kw
    r = client.post(f"/api/meetings/{mid}/items", json=body)
    assert r.status_code == 200, r.text
    return r.json()["items"][-1]


def attend(client, mid, present_ids, all_ids, proxy=None):
    entries = []
    for a in all_ids:
        e = {"apartment_id": a, "present": a in present_ids}
        if proxy and a in proxy:
            e |= {"representation": "proxy", "proxy_name": proxy[a], "proxy_document": True}
        entries.append(e)
    r = client.put(f"/api/meetings/{mid}/attendance", json={"entries": entries})
    assert r.status_code == 200, r.text
    return r.json()


def vote(client, item_id, votes, **extra):
    r = client.put(f"/api/meeting-items/{item_id}/votes",
                   json={"votes": [{"apartment_id": a, "vote": v} | extra for a, v in votes.items()]})
    assert r.status_code == 200, r.text
    return r.json()


def item_of(detail, item_id):
    return next(i for i in detail["items"] if i["id"] == item_id)


# ------------------------------------------------------------------
# Čistá logika
# ------------------------------------------------------------------
def test_quorum_boundary_pure():
    assert not svc.is_quorate(Fraction(1, 2), Fraction(1))
    assert svc.is_quorate(Fraction(1, 2) + Fraction(1, 10**6), Fraction(1))
    assert not svc.is_quorate(Fraction(0), Fraction(0))


@pytest.mark.parametrize("mtype,for_w,present,total,per_rollam,expected", [
    ("simple_present", 51, 100, 200, False, True),
    ("simple_present", 50, 100, 200, False, False),       # přesně polovina přítomných nestačí
    ("three_quarters_present", 75, 100, 200, False, True),  # přesně 3/4 stačí
    ("three_quarters_present", 74, 100, 200, False, False),
    ("majority_all", 100, 150, 200, False, False),          # přesně polovina všech nestačí
    ("majority_all", 101, 150, 200, False, True),
    ("unanimous", 199, 200, 200, False, False),
    ("unanimous", 200, 200, 200, False, True),
    ("simple_present", 100, 200, 200, True, False),         # per rollam: ze všech hlasů
    ("simple_present", 101, 120, 200, True, True),
    ("three_quarters_present", 150, 200, 200, True, True),
    ("three_quarters_present", 149, 160, 200, True, False),
])
def test_majority_types_pure(mtype, for_w, present, total, per_rollam, expected):
    assert svc.majority_met(mtype, Fraction(for_w), Fraction(present), Fraction(total), per_rollam) is expected


# ------------------------------------------------------------------
# Usnášeníschopnost podle podílů
# ------------------------------------------------------------------
def test_shares_and_quorum_exact_half(client, conn):
    ids = set_areas(conn, [50, 50, 60, 40])
    m = create(client)
    d = attend(client, m["id"], {ids[0], ids[1]}, ids)
    assert [a["share_percent"] for a in d["apartments"]] == [25.0, 25.0, 30.0, 20.0]
    assert d["total_votes"] == 200 and d["present_votes"] == 100
    assert d["present_percent"] == 50.0
    assert d["quorate"] is False  # přesně 50 % = není většina všech hlasů
    d = attend(client, m["id"], {ids[0], ids[1], ids[3]}, ids)
    assert d["present_percent"] == 70.0 and d["quorate"] is True


def test_share_follows_settlement_share_percent(client, conn):
    m = create(client)
    d = client.get(f"/api/meetings/{m['id']}").json()
    total = sum(r[0] for r in conn.execute("SELECT area_sqm FROM apartments").fetchall())
    for a in d["apartments"]:
        assert a["share_percent"] == round(a["area_sqm"] / total * 100, 2)


def test_not_quorate_rejects_and_proxy(client, conn):
    ids = set_areas(conn, [50, 50, 60, 40])
    m = create(client)
    it = add_item(client, m["id"])
    # Zmocněnec bez jména → chyba
    r = client.put(f"/api/meetings/{m['id']}/attendance", json={"entries": [
        {"apartment_id": ids[0], "present": True, "representation": "proxy"}]})
    assert r.status_code == 400
    d = attend(client, m["id"], {ids[0], ids[1]}, ids, proxy={ids[1]: "Karel Zmocněnec"})
    apt2 = next(a for a in d["apartments"] if a["apartment_id"] == ids[1])
    assert apt2["representation"] == "proxy" and apt2["proxy_name"] == "Karel Zmocněnec" and apt2["proxy_document"]
    d = vote(client, it["id"], {ids[0]: "for", ids[1]: "for"})
    i = item_of(d, it["id"])
    assert i["computed_result"] == "rejected" and "usnášeníschopné" in i["computed_reason"]
    # Nepřítomný byt hlasovat nesmí
    r = client.put(f"/api/meeting-items/{it['id']}/votes", json={"votes": [{"apartment_id": ids[2], "vote": "for"}]})
    assert r.status_code == 400


def test_majorities_via_api(client, conn):
    ids = set_areas(conn, [50, 50, 60, 40])
    m = create(client)
    simple = add_item(client, m["id"], title="Prostá")
    three_q = add_item(client, m["id"], title="3/4", majority_type="three_quarters_present")
    all_maj = add_item(client, m["id"], title="Většina všech", majority_type="majority_all")
    unan = add_item(client, m["id"], title="Všichni", majority_type="unanimous")
    attend(client, m["id"], {ids[0], ids[2], ids[3]}, ids)  # 150 / 200 = 75 %
    # pro: 60 + 40 = 100 / 150 přítomných (66,7 %), 50 % všech
    votes = {ids[0]: "against", ids[2]: "for", ids[3]: "for"}
    for it in (simple, three_q, all_maj, unan):
        d = vote(client, it["id"], votes)
    assert item_of(d, simple["id"])["result"] == "approved"
    assert item_of(d, three_q["id"])["result"] == "rejected"
    assert item_of(d, all_maj["id"])["result"] == "rejected"  # přesně 50 % všech nestačí
    assert item_of(d, unan["id"])["result"] == "rejected"
    # Zdržel se se počítá jako „ne pro“ – 60 pro ze 150 přítomných
    d = vote(client, simple["id"], {ids[3]: "abstain"})
    assert item_of(d, simple["id"])["result"] == "rejected"
    # Bez hlasů = pending
    pend = add_item(client, m["id"], title="Bez hlasování")
    d = client.get(f"/api/meetings/{m['id']}").json()
    assert item_of(d, pend["id"])["result"] == "pending"


def test_override_requires_note(client, conn):
    ids = apt_ids(conn)
    m = create(client)
    it = add_item(client, m["id"])
    assert client.put(f"/api/meeting-items/{it['id']}/override", json={"result": "approved"}).status_code == 400
    r = client.put(f"/api/meeting-items/{it['id']}/override", json={"result": "approved", "note": "chyba v zápisu hlasů"})
    assert r.status_code == 200
    i = item_of(r.json(), it["id"])
    assert i["result"] == "approved" and i["result_override"] and i["computed_result"] == "pending"
    # Ruční výsledek se nepřepíše přepočtem
    attend(client, m["id"], set(ids), ids)
    d = vote(client, it["id"], {a: "against" for a in ids})
    assert item_of(d, it["id"])["result"] == "approved"
    d = client.put(f"/api/meeting-items/{it['id']}/override", json={"result": None}).json()
    assert item_of(d, it["id"])["result"] == "rejected"


# ------------------------------------------------------------------
# Per rollam
# ------------------------------------------------------------------
def test_per_rollam(client, conn):
    ids = set_areas(conn, [50, 50, 60, 40])
    m = create(client, kind="per_rollam", meeting_date=f"{Y}-06-30", invitation_sent_date=f"{Y}-06-10")
    it = add_item(client, m["id"], title="Výměna oken")
    d = client.get(f"/api/meetings/{m['id']}", params={"today": f"{Y}-06-15"}).json()
    assert item_of(d, it["id"])["result"] == "pending"
    # Bez prezence – u per rollam hlasují všechny byty; 50 + 50 = 100 / 200 → ještě ne většina všech
    vote(client, it["id"], {ids[0]: "for", ids[1]: "for"}, response_date=f"{Y}-06-12")
    d = client.get(f"/api/meetings/{m['id']}", params={"today": f"{Y}-06-15"}).json()
    i = item_of(d, it["id"])
    assert i["result"] == "pending" and i["for_percent_of_all"] == 50.0
    assert all(v["response_date"] == f"{Y}-06-12" for v in i["votes"])
    # Po termínu: nevyjádření = nesouhlas → nepřijato
    d = client.get(f"/api/meetings/{m['id']}", params={"today": f"{Y}-07-01"}).json()
    assert item_of(d, it["id"])["result"] == "rejected"
    # Další souhlas → 160 / 200 → přijato (i před termínem)
    vote(client, it["id"], {ids[2]: "for"}, response_date=f"{Y}-06-14")
    d = client.get(f"/api/meetings/{m['id']}", params={"today": f"{Y}-06-15"}).json()
    assert item_of(d, it["id"])["result"] == "approved"
    assert d["responded_count"] == 3
    # Lhůta výzvy: 20 dní ≥ 15
    assert d["deadlines"]["invitation"]["status"] == "ok"


def test_per_rollam_all_responded_rejected_before_deadline(client, conn):
    ids = apt_ids(conn)
    m = create(client, kind="per_rollam", meeting_date=f"{Y}-06-30")
    it = add_item(client, m["id"], majority_type="three_quarters_present")
    vote(client, it["id"], {ids[0]: "for", ids[1]: "for", ids[2]: "against", ids[3]: "for"})
    d = client.get(f"/api/meetings/{m['id']}", params={"today": f"{Y}-06-01"}).json()
    # 58,5 + 62 + 64,5 = 185 / 260 = 71 % < 75 % a všichni odpověděli → nepřijato
    assert item_of(d, it["id"])["result"] == "rejected"


# ------------------------------------------------------------------
# Lhůty
# ------------------------------------------------------------------
def test_invitation_and_minutes_deadlines(client, conn):
    m = create(client, meeting_date=f"{Y}-05-20")
    dl = client.get(f"/api/meetings/{m['id']}", params={"today": f"{Y}-05-01"}).json()["deadlines"]
    assert dl["invitation"]["latest_send_date"] == f"{Y}-05-05" and dl["invitation"]["status"] == "pending"
    dl = client.get(f"/api/meetings/{m['id']}", params={"today": f"{Y}-05-06"}).json()["deadlines"]
    assert dl["invitation"]["status"] == "overdue"
    client.put(f"/api/meetings/{m['id']}", json={"invitation_sent_date": f"{Y}-05-10"})
    dl = client.get(f"/api/meetings/{m['id']}", params={"today": f"{Y}-05-11"}).json()["deadlines"]
    assert dl["invitation"]["status"] == "short" and dl["invitation"]["days_before"] == 10
    client.put(f"/api/meetings/{m['id']}", json={"invitation_sent_date": f"{Y}-05-05"})  # přesně 15 dní
    dl = client.get(f"/api/meetings/{m['id']}", params={"today": f"{Y}-05-11"}).json()["deadlines"]
    assert dl["invitation"]["status"] == "ok"

    client.put(f"/api/meetings/{m['id']}", json={"status": "held"})
    dl = client.get(f"/api/meetings/{m['id']}", params={"today": f"{Y}-06-10"}).json()["deadlines"]
    assert dl["minutes"]["due_date"] == f"{Y}-06-19" and dl["minutes"]["status"] == "pending"
    dl = client.get(f"/api/meetings/{m['id']}", params={"today": f"{Y}-06-20"}).json()["deadlines"]
    assert dl["minutes"]["status"] == "overdue"
    client.put(f"/api/meetings/{m['id']}", json={"minutes_date": f"{Y}-06-25"})
    dl = client.get(f"/api/meetings/{m['id']}", params={"today": f"{Y}-06-30"}).json()["deadlines"]
    assert dl["minutes"]["status"] == "late"


def test_configurable_deadlines(client, conn):
    svj = client.get("/api/svj").json()
    assert svj["meeting_invitation_days"] == 15 and svj["meeting_minutes_days"] == 30
    r = client.put("/api/svj", json=svj | {"meeting_invitation_days": 20, "meeting_minutes_days": 14})
    assert r.status_code == 200, r.text
    # PUT bez polí lhůt je ponechá
    r = client.put("/api/svj", json={k: v for k, v in r.json().items()
                                     if k not in ("meeting_invitation_days", "meeting_minutes_days")})
    assert r.json()["meeting_invitation_days"] == 20 and r.json()["meeting_minutes_days"] == 14
    m = create(client, meeting_date=f"{Y}-05-21")
    dl = client.get(f"/api/meetings/{m['id']}", params={"today": f"{Y}-04-01"}).json()["deadlines"]
    assert dl["invitation"]["latest_send_date"] == f"{Y}-05-01"
    assert dl["minutes"]["due_date"] == f"{Y}-06-04"
    assert client.put("/api/svj", json=svj | {"meeting_minutes_days": -1}).status_code == 400


def test_current_year_warning(client, conn):
    cy = date.today().year
    d = client.get("/api/meetings").json()
    assert d["held_in_current_year"] == 0
    m = create(client, meeting_date=f"{cy}-01-15")
    client.put(f"/api/meetings/{m['id']}", json={"status": "held"})
    d = client.get("/api/meetings", params={"year": cy}).json()
    assert d["held_in_current_year"] == 1 and len(d["meetings"]) == 1
    assert client.get("/api/meetings", params={"year": cy - 1}).json()["meetings"] == []


# ------------------------------------------------------------------
# Uzavření, dokumenty, kontrakt
# ------------------------------------------------------------------
def full_meeting(client, conn, year=Y):
    ids = apt_ids(conn)
    m = create(client, meeting_date=f"{year}-04-10", chair_name="Jan Novák", recorder_name="Marie Černá")
    fs = add_item(client, m["id"], title="Účetní závěrka", resolution_type="financial_statements",
                  resolution_year=year - 1, resolution_text="Shromáždění schvaluje účetní závěrku.")
    sur = add_item(client, m["id"], title="Přeplatky", resolution_type="surplus_carry_over")
    attend(client, m["id"], set(ids), ids)
    vote(client, fs["id"], {a: "for" for a in ids})
    vote(client, sur["id"], {a: "for" for a in ids})
    return m, fs, sur


def test_close_creates_document_and_contract(client, conn):
    m, fs, sur = full_meeting(client, conn)
    assert client.post(f"/api/meetings/{m['id']}/items", json={"title": "x", "resolution_type": "financial_statements"}).status_code == 400
    r = client.post(f"/api/meetings/{m['id']}/close", json={"create_document": True, "minutes_date": f"{Y}-04-20"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == "closed" and d["house_document_id"]
    doc = conn.execute("SELECT * FROM house_documents WHERE id = ?", (d["house_document_id"],)).fetchone()
    assert doc["category"] == "meetings" and doc["doc_date"] == f"{Y}-04-10"
    assert "Účetní závěrka" in doc["meeting_agenda"] and "PŘIJATO" in doc["meeting_resolution"]
    assert item_of(d, sur["id"])["surplus_ref_text"] == f"usnesení shromáždění ze dne 10. 4. {Y} bod 2"
    # Uzavřené nelze upravovat
    assert client.post(f"/api/meetings/{m['id']}/items", json={"title": "Další"}).status_code == 409
    # Kontrakt: proběhlé shromáždění roku Y
    held = conn.execute(
        "SELECT COUNT(*) FROM meetings WHERE status IN ('held','closed') AND substr(meeting_date,1,4)=?", (str(Y),)
    ).fetchone()[0]
    assert held == 1
    # Kontrakt: schválená závěrka za rok Y-1
    approved = conn.execute(
        "SELECT COUNT(*) FROM meeting_items WHERE resolution_type='financial_statements' AND result='approved' "
        "AND resolution_year=?", (Y - 1,)
    ).fetchone()[0]
    assert approved == 1
    row = conn.execute("SELECT * FROM meetings WHERE id = ?", (m["id"],)).fetchone()
    for col in ("id", "kind", "title", "meeting_date", "location", "invitation_sent_date", "minutes_date",
                "chair_name", "recorder_name", "status", "house_document_id", "note", "created_at"):
        assert col in row.keys()
    assert row["minutes_date"] == f"{Y}-04-20" and row["kind"] == "assembly"
    irow = conn.execute("SELECT * FROM meeting_items WHERE id = ?", (fs["id"],)).fetchone()
    for col in ("id", "meeting_id", "order_no", "title", "proposal", "resolution_text", "majority_type",
                "result", "resolution_type", "resolution_year"):
        assert col in irow.keys()
    # Opětovné uzavření aktualizuje stejný dokument, smazání shromáždění dokument ponechá
    client.post(f"/api/meetings/{m['id']}/reopen")
    d2 = client.post(f"/api/meetings/{m['id']}/close", json={"create_document": True}).json()
    assert d2["house_document_id"] == d["house_document_id"]
    assert conn.execute("SELECT COUNT(*) FROM house_documents").fetchone()[0] == 1
    assert client.delete(f"/api/meetings/{m['id']}").status_code == 200
    assert conn.execute("SELECT COUNT(*) FROM house_documents").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM meeting_items").fetchone()[0] == 0


def test_contract_result_stays_in_sync(client, conn):
    """Kalendář povinností čte `result` přímo z DB – musí odpovídat aktuálnímu vyhodnocení."""
    m, fs, _ = full_meeting(client, conn)
    ids = apt_ids(conn)
    vote(client, fs["id"], {a: "against" for a in ids})
    assert conn.execute("SELECT result FROM meeting_items WHERE id = ?", (fs["id"],)).fetchone()[0] == "rejected"
    attend(client, m["id"], set(), ids)  # nikdo přítomen → hlasy smazány → pending
    assert conn.execute("SELECT result FROM meeting_items WHERE id = ?", (fs["id"],)).fetchone()[0] == "pending"


def test_snapshot_weights_on_close(client, conn):
    m, fs, _ = full_meeting(client, conn)
    before = client.post(f"/api/meetings/{m['id']}/close", json={"create_document": False}).json()
    conn.execute("UPDATE apartments SET area_sqm = area_sqm * 3 WHERE unit_number = 1")
    conn.commit()
    after = client.get(f"/api/meetings/{m['id']}").json()
    assert [a["share_percent"] for a in after["apartments"]] == [a["share_percent"] for a in before["apartments"]]


# ------------------------------------------------------------------
# Záloha
# ------------------------------------------------------------------
def test_backup_roundtrip_and_old_backup(client, conn):
    m, fs, sur = full_meeting(client, conn)
    client.post(f"/api/meetings/{m['id']}/close", json={"create_document": True})
    exp = client.get("/api/backup/export").json()
    for t in ("meetings", "meeting_items", "meeting_attendance", "meeting_votes"):
        assert len(exp[t]) > 0
    # Smazat a obnovit
    conn.execute("DELETE FROM meetings")
    conn.commit()
    r = client.post("/api/backup/import", json=exp)
    assert r.status_code == 200, r.text
    d = client.get(f"/api/meetings/{m['id']}").json()
    assert d["status"] == "closed" and len(d["items"]) == 2
    assert item_of(d, fs["id"])["result"] == "approved"
    assert len(item_of(d, fs["id"])["votes"]) == 4
    assert d["house_document_id"] == exp["meetings"][0]["house_document_id"]

    # Stará záloha bez tabulek shromáždění → stávající shromáždění zůstanou
    old = {k: v for k, v in exp.items() if not k.startswith("meeting")}
    r = client.post("/api/backup/import", json=old)
    assert r.status_code == 200, r.text
    assert conn.execute("SELECT COUNT(*) FROM meetings").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM meeting_votes").fetchone()[0] == 8

    # Stará záloha bez dokumentů schůzí → vazba house_document_id se vynuluje
    old2 = old | {"house_documents": []}
    assert client.post("/api/backup/import", json=old2).status_code == 200
    assert conn.execute("SELECT house_document_id FROM meetings").fetchone()[0] is None
