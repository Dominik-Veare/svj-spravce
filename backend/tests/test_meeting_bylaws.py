"""Shromáždění podle stanov SVJ: náhradní shromáždění (čl. 3.4) a lhůta per rollam (čl. 3.5)."""
from datetime import date, timedelta
from fractions import Fraction

import database
from services import meetings as svc
from tests.test_meetings import add_item, apt_ids, attend, create, item_of, set_areas, vote

Y = 2031


def failed_meeting(client, conn, areas=(50, 50, 60, 40), meeting_date=f"{Y}-05-20"):
    """Shromáždění, které proběhlo a nebylo usnášeníschopné (přítomno přesně 50 %)."""
    ids = set_areas(conn, list(areas))
    m = create(client, meeting_date=meeting_date, meeting_time="18:00", chair_name="Jan Novák")
    a = add_item(client, m["id"], title="Účetní závěrka", resolution_type="financial_statements",
                 resolution_year=Y - 1, majority_type="simple_present")
    b = add_item(client, m["id"], title="Změna stanov", majority_type="three_quarters_present",
                 resolution_type="bylaws_change")
    attend(client, m["id"], {ids[0], ids[1]}, ids)
    vote(client, a["id"], {ids[0]: "for", ids[1]: "for"})
    r = client.put(f"/api/meetings/{m['id']}", json={"status": "held"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["quorate"] is False and d["can_call_substitute"] is True
    return d, ids


# ------------------------------------------------------------------
# Kvórum náhradního shromáždění – přesně, bez zaokrouhlovací chyby
# ------------------------------------------------------------------
def test_substitute_quorum_pure():
    assert svc.is_quorate(Fraction(50), Fraction(100), 51) is False
    assert svc.is_quorate(Fraction(51), Fraction(100), 51) is True          # přesně 51 % stačí
    assert svc.is_quorate(Fraction(5099, 100), Fraction(100), 51) is False
    # 5,1 / 10: v plovoucí čárce 5.1 * 100 = 509.99999999999994 < 510 – zlomky to spočítají přesně
    assert 5.1 * 100 < 510
    assert svc.is_quorate(svc._frac(5.1), svc._frac(10), 51) is True
    # Běžné shromáždění: přesně 50 % nestačí, 50,5 % ano (náhradní s 51 % ne)
    assert svc.is_quorate(Fraction(101, 2), Fraction(100)) is True
    assert svc.is_quorate(Fraction(101, 2), Fraction(100), 51) is False
    assert svc.is_quorate(Fraction(0), Fraction(0), 51) is False


def test_substitute_deadline_pure():
    # Lhůta stanov se vztahuje na SVOLÁNÍ (rozeslání pozvánky), ne na konání
    c = svc.substitute_deadline_check("2031-05-20", "2031-06-20", 15)
    assert c["status"] == "pending" and c["latest_date"] == "2031-06-04" and "do 4. 6. 2031" in c["message"]
    c = svc.substitute_deadline_check("2031-05-20", "2031-06-20", 15, "2031-06-04")
    assert c["status"] == "ok" and c["days_after"] == 15
    c = svc.substitute_deadline_check("2031-05-20", "2031-06-20", 15, "2031-06-05")
    assert c["status"] == "late" and "nejpozději do 15 dní" in c["message"]
    assert svc.substitute_deadline_check("2031-05-20", "2031-05-20", 15)["status"] == "invalid"


# ------------------------------------------------------------------
# Svolání náhradního shromáždění
# ------------------------------------------------------------------
def test_call_substitute_copies_agenda_and_date(client, conn):
    orig, ids = failed_meeting(client, conn)
    r = client.post(f"/api/meetings/{orig['id']}/substitute", json={})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["kind"] == "assembly" and s["status"] == "planned"
    assert s["substitute_for_id"] == orig["id"] and s["is_substitute"] is True
    assert s["kind_label"] == "Náhradní shromáždění"
    assert s["title"].startswith("Náhradní shromáždění")
    assert s["meeting_date"] > f"{Y}-05-20"             # navrženo s ohledem na lhůtu pozvánky
    assert s["meeting_time"] == "18:00" and s["location"] == orig["location"]
    assert s["substitute_deadline"]["status"] == "pending"   # pozvánka zatím nerozeslána
    d = client.put(f"/api/meetings/{s['id']}", json={"invitation_sent_date": f"{Y}-05-25"}).json()
    assert d["substitute_deadline"]["status"] == "ok"
    assert s["substitute_for"]["id"] == orig["id"]
    # Program zkopírován bez hlasů a výsledků
    assert [(i["order_no"], i["title"], i["majority_type"], i["resolution_type"], i["resolution_year"])
            for i in s["items"]] == [(i["order_no"], i["title"], i["majority_type"], i["resolution_type"],
                                      i["resolution_year"]) for i in orig["items"]]
    assert all(i["votes"] == [] and i["result"] == "pending" and not i["result_override"] for i in s["items"])
    assert not s["attendance_recorded"]
    # Hlasy původního shromáždění zůstaly
    o = client.get(f"/api/meetings/{orig['id']}").json()
    assert len(o["items"][0]["votes"]) == 2
    assert [x["id"] for x in o["substitutes"]] == [s["id"]] and o["can_call_substitute"] is False
    # Druhé náhradní za stejné shromáždění nelze
    assert client.post(f"/api/meetings/{orig['id']}/substitute", json={}).status_code == 409
    # Seznam obsahuje vazbu původní ↔ náhradní
    lst = {m["id"]: m for m in client.get("/api/meetings", params={"year": Y}).json()["meetings"]}
    assert lst[s["id"]]["substitute_for"]["id"] == orig["id"]
    assert lst[orig["id"]]["substitutes"][0]["id"] == s["id"]


def test_substitute_quorum_51_percent_via_api(client, conn):
    orig, ids = failed_meeting(client, conn)
    set_areas(conn, [50, 50, 1, 99])                     # celkem 200 → 1 % = 2 hlasy
    s = client.post(f"/api/meetings/{orig['id']}/substitute", json={}).json()
    it = s["items"][0]
    # 50 % → ne
    d = attend(client, s["id"], {ids[0], ids[1]}, ids)
    assert d["present_percent"] == 50.0 and d["quorate"] is False
    assert d["quorum_percent"] == 51 and "51 %" in d["quorum_rule"]
    # přesně 51 % (50 + 50 + 1 + ... = 102 / 200) → ano
    set_areas(conn, [51, 50, 1, 98])
    d = attend(client, s["id"], {ids[0], ids[1]}, ids)
    assert d["present_percent"] == 50.5 and d["quorate"] is False   # 50,5 % < 51 %
    d = attend(client, s["id"], {ids[0], ids[1], ids[2]}, ids)
    assert d["present_percent"] == 51.0 and d["quorate"] is True
    # Pravidla většiny se nemění: rozhoduje většina přítomných
    d = vote(client, it["id"], {ids[0]: "for", ids[1]: "against", ids[2]: "for"})
    assert item_of(d, it["id"])["computed_result"] == "approved"      # 52 / 102 > 50 %
    d = vote(client, it["id"], {ids[0]: "for", ids[1]: "against", ids[2]: "against"})
    assert item_of(d, it["id"])["computed_result"] == "rejected"      # 51 / 102 = 50 % – nestačí


def test_substitute_late_date_warns_and_validation(client, conn):
    orig, _ = failed_meeting(client, conn)
    # Pozdní svolání (pozvánka po lhůtě) se uloží, ale s varováním
    r = client.post(f"/api/meetings/{orig['id']}/substitute", json={"meeting_date": f"{Y}-06-25"})
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    d = client.put(f"/api/meetings/{sid}", json={"invitation_sent_date": f"{Y}-06-05"}).json()
    assert d["substitute_deadline"]["status"] == "late" and d["substitute_deadline"]["latest_date"] == f"{Y}-06-04"
    # Pozvánka v lhůtě → v pořádku
    d = client.put(f"/api/meetings/{sid}", json={"invitation_sent_date": f"{Y}-06-01"}).json()
    assert d["substitute_deadline"]["status"] == "ok" and d["is_substitute"]


def test_substitute_not_allowed(client, conn):
    ids = set_areas(conn, [50, 50, 60, 40])
    # Plánované
    m = create(client)
    assert client.post(f"/api/meetings/{m['id']}/substitute", json={}).status_code == 400
    # Usnášeníschopné
    attend(client, m["id"], set(ids), ids)
    client.put(f"/api/meetings/{m['id']}", json={"status": "held"})
    assert client.get(f"/api/meetings/{m['id']}").json()["can_call_substitute"] is False
    assert client.post(f"/api/meetings/{m['id']}/substitute", json={}).status_code == 400
    # Per rollam
    pr = create(client, kind="per_rollam", meeting_date=f"{Y}-06-30", status="held")
    assert client.post(f"/api/meetings/{pr['id']}/substitute", json={}).status_code == 400
    # Datum před / v den původního
    orig, _ = failed_meeting(client, conn)
    assert client.post(f"/api/meetings/{orig['id']}/substitute",
                       json={"meeting_date": orig["meeting_date"]}).status_code == 400
    # Náhradní za náhradní nelze
    s = client.post(f"/api/meetings/{orig['id']}/substitute", json={}).json()
    client.put(f"/api/meetings/{s['id']}", json={"status": "held"})
    assert client.get(f"/api/meetings/{s['id']}").json()["can_call_substitute"] is False
    assert client.post(f"/api/meetings/{s['id']}/substitute", json={}).status_code == 400


def test_substitute_days_from_settings(client, conn):
    svj = client.get("/api/svj").json()
    assert svj["substitute_meeting_days"] == 15 and svj["substitute_quorum_percent"] == 51
    assert svj["per_rollam_response_days"] == 15
    r = client.put("/api/svj", json=svj | {"substitute_meeting_days": 10, "substitute_quorum_percent": 60,
                                          "per_rollam_response_days": 20})
    assert r.status_code == 200, r.text
    # PUT bez nových polí je ponechá
    keep = {k: v for k, v in r.json().items()
            if k not in ("substitute_meeting_days", "substitute_quorum_percent", "per_rollam_response_days")}
    r = client.put("/api/svj", json=keep)
    assert (r.json()["substitute_meeting_days"], r.json()["substitute_quorum_percent"],
            r.json()["per_rollam_response_days"]) == (10, 60, 20)
    assert client.put("/api/svj", json=svj | {"substitute_meeting_days": -1}).status_code == 400
    assert client.put("/api/svj", json=svj | {"substitute_quorum_percent": 0}).status_code == 400
    assert client.put("/api/svj", json=svj | {"substitute_quorum_percent": 101}).status_code == 400
    assert client.put("/api/svj", json=svj | {"per_rollam_response_days": 400}).status_code == 400

    orig, _ = failed_meeting(client, conn)
    s = client.post(f"/api/meetings/{orig['id']}/substitute", json={}).json()
    assert s["substitute_deadline"]["latest_date"] == f"{Y}-05-30" and s["quorum_percent"] == 60
    assert client.get("/api/meetings").json()["settings"]["substitute_days"] == 10


def test_delete_original_keeps_substitute(client, conn):
    orig, _ = failed_meeting(client, conn)
    s = client.post(f"/api/meetings/{orig['id']}/substitute", json={}).json()
    assert client.delete(f"/api/meetings/{orig['id']}").status_code == 200
    d = client.get(f"/api/meetings/{s['id']}").json()
    assert d["substitute_for_id"] is None and d["is_substitute"] is False and len(d["items"]) == 2


def test_substitute_document_title(client, conn):
    orig, ids = failed_meeting(client, conn)
    s = client.post(f"/api/meetings/{orig['id']}/substitute", json={}).json()
    attend(client, s["id"], set(ids), ids)
    r = client.post(f"/api/meetings/{s['id']}/close", json={"create_document": True})
    assert r.status_code == 200, r.text
    doc = conn.execute("SELECT * FROM house_documents WHERE id = ?", (r.json()["house_document_id"],)).fetchone()
    assert doc["title"].startswith("Náhradní shromáždění") and "náhradní shromáždění" in doc["meeting_attendees"]


# ------------------------------------------------------------------
# Kalendář povinností: náhradní shromáždění = proběhlé shromáždění roku
# ------------------------------------------------------------------
def test_substitute_counts_for_annual_obligation(client, conn):
    cy = date.today().year
    conn.execute("UPDATE svj_info SET operations_start_date = '2020-01-01' WHERE id = 1")
    conn.commit()
    orig, _ = failed_meeting(client, conn, meeting_date=f"{cy - 1}-12-22")

    def assembly():
        r = client.get("/api/obligations", params={"year": cy, "today": f"{cy}-11-01"})
        assert r.status_code == 200, r.text
        return next(i for i in r.json()["items"] if i["code"] == "assembly")

    assert assembly()["status"] != "done"
    s = client.post(f"/api/meetings/{orig['id']}/substitute", json={"meeting_date": f"{cy}-01-05"}).json()
    assert s["substitute_deadline"]["status"] in ("pending", "ok")
    assert assembly()["status"] != "done"                 # jen naplánované
    client.put(f"/api/meetings/{s['id']}", json={"status": "held"})
    it = assembly()
    assert it["status"] == "done" and it["done_date"] == f"{cy}-01-05"
    assert client.get("/api/meetings").json()["held_in_current_year"] == 1


# ------------------------------------------------------------------
# Per rollam – lhůta pro vyjádření
# ------------------------------------------------------------------
def test_per_rollam_prefills_response_deadline(client, conn):
    r = client.post("/api/meetings", json={"kind": "per_rollam", "invitation_sent_date": f"{Y}-06-10"})
    assert r.status_code == 200, r.text
    assert r.json()["meeting_date"] == f"{Y}-06-25"
    r = client.post("/api/meetings", json={"kind": "per_rollam"})
    assert r.json()["meeting_date"] == (date.today() + timedelta(days=15)).isoformat()
    # Lhůta ze stanov v Nastavení
    svj = client.get("/api/svj").json()
    client.put("/api/svj", json=svj | {"per_rollam_response_days": 21})
    r = client.post("/api/meetings", json={"kind": "per_rollam", "invitation_sent_date": f"{Y}-06-10"})
    assert r.json()["meeting_date"] == f"{Y}-07-01"
    # Shromáždění (zasedání) datum stále vyžaduje
    assert client.post("/api/meetings", json={"kind": "assembly"}).status_code == 400


def test_per_rollam_short_response_window_warns(client, conn):
    m = create(client, kind="per_rollam", meeting_date=f"{Y}-06-20", invitation_sent_date=f"{Y}-06-10")
    inv = client.get(f"/api/meetings/{m['id']}", params={"today": f"{Y}-06-11"}).json()["deadlines"]["invitation"]
    assert inv["status"] == "short" and inv["days_before"] == 10 and inv["required_days"] == 15
    assert "nejméně 15 dní" in inv["message"] and "25. 6." in inv["message"]
    # Přesně 15 dní → v pořádku
    client.put(f"/api/meetings/{m['id']}", json={"meeting_date": f"{Y}-06-25"})
    inv = client.get(f"/api/meetings/{m['id']}", params={"today": f"{Y}-06-11"}).json()["deadlines"]["invitation"]
    assert inv["status"] == "ok"
    # Lhůta per rollam se řídí per_rollam_response_days, ne lhůtou pozvánky
    svj = client.get("/api/svj").json()
    client.put("/api/svj", json=svj | {"per_rollam_response_days": 20, "meeting_invitation_days": 5})
    inv = client.get(f"/api/meetings/{m['id']}", params={"today": f"{Y}-06-11"}).json()["deadlines"]["invitation"]
    assert inv["status"] == "short" and inv["required_days"] == 20
    # Bez data rozeslání: nejzazší den rozeslání = termín − lhůta
    m2 = create(client, kind="per_rollam", meeting_date=f"{Y}-08-31")
    inv = client.get(f"/api/meetings/{m2['id']}", params={"today": f"{Y}-08-01"}).json()["deadlines"]["invitation"]
    assert inv["latest_send_date"] == f"{Y}-08-11" and inv["status"] == "pending"


def test_per_rollam_late_response_not_counted(client, conn):
    ids = set_areas(conn, [50, 50, 60, 40])
    m = create(client, kind="per_rollam", meeting_date=f"{Y}-06-30", invitation_sent_date=f"{Y}-06-10")
    it = add_item(client, m["id"], title="Výměna oken")
    vote(client, it["id"], {ids[0]: "for", ids[1]: "for"}, response_date=f"{Y}-06-20")
    vote(client, it["id"], {ids[2]: "for"}, response_date=f"{Y}-07-01")      # po termínu
    d = client.get(f"/api/meetings/{m['id']}", params={"today": f"{Y}-07-02"}).json()
    i = item_of(d, it["id"])
    # 100 / 200 – odpověď bytu 3 (60) se nezapočítá, jinak by 160 / 200 stačilo
    assert i["votes_for"] == 100 and i["votes_late"] == 1 and i["result"] == "rejected"
    assert next(v for v in i["votes"] if v["apartment_id"] == ids[2])["late"] is True
    assert d["responded_count"] == 2 and d["late_responses_count"] == 1
    # Odpověď v den termínu se započítá
    vote(client, it["id"], {ids[2]: "for"}, response_date=f"{Y}-06-30")
    d = client.get(f"/api/meetings/{m['id']}", params={"today": f"{Y}-07-02"}).json()
    assert item_of(d, it["id"])["result"] == "approved" and d["late_responses_count"] == 0


# ------------------------------------------------------------------
# Migrace a záloha
# ------------------------------------------------------------------
def test_migration_keeps_meetings_items_votes(tmp_path, monkeypatch):
    path = str(tmp_path / "old.db")
    monkeypatch.setattr(database, "DB_PATH", path)
    full = list(database.MIGRATIONS)
    idx = full.index(database._migration_meetings_bylaws)
    monkeypatch.setattr(database, "MIGRATIONS", full[:idx])
    database.init_db()
    from tests.demo_data import seed_demo_structure
    c = database.get_db()
    seed_demo_structure(c)
    assert "substitute_for_id" not in [r[1] for r in c.execute("PRAGMA table_info(meetings)")]
    aid = c.execute("SELECT id FROM apartments ORDER BY id").fetchone()[0]
    for kind in ("assembly", "founding", "per_rollam"):
        mid = c.execute("INSERT INTO meetings (kind, title, meeting_date, status) VALUES (?, 'x', '2030-05-01', 'held')",
                        (kind,)).lastrowid
        iid = c.execute("INSERT INTO meeting_items (meeting_id, title) VALUES (?, 'Bod')", (mid,)).lastrowid
        c.execute("INSERT INTO meeting_attendance (meeting_id, apartment_id, present) VALUES (?, ?, 1)", (mid, aid))
        c.execute("INSERT INTO meeting_votes (item_id, apartment_id, vote) VALUES (?, ?, 'for')", (iid, aid))
    c.commit()
    counts = lambda: [c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]  # noqa: E731
                      for t in ("meetings", "meeting_items", "meeting_attendance", "meeting_votes")]
    before = counts()
    assert before == [3, 3, 3, 3]

    monkeypatch.setattr(database, "MIGRATIONS", full)
    database.run_migrations(c)
    assert c.execute("PRAGMA user_version").fetchone()[0] == len(database.MIGRATIONS)
    assert counts() == before
    assert "substitute_for_id" in [r[1] for r in c.execute("PRAGMA table_info(meetings)")]
    assert c.execute("SELECT COUNT(*) FROM meetings WHERE substitute_for_id IS NOT NULL").fetchone()[0] == 0
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    svj = c.execute("SELECT substitute_meeting_days, substitute_quorum_percent, per_rollam_response_days "
                    "FROM svj_info WHERE id = 1").fetchone()
    assert tuple(svj) == (15, 51, 15)
    # Idempotence
    database._migration_meetings_bylaws(c.cursor())
    assert counts() == before
    # Vazba na původní: smazání původního ji vynuluje (ON DELETE SET NULL), ne smaže náhradní
    ids = [r[0] for r in c.execute("SELECT id FROM meetings ORDER BY id")]
    c.execute("UPDATE meetings SET substitute_for_id = ? WHERE id = ?", (ids[0], ids[1]))
    c.execute("DELETE FROM meetings WHERE id = ?", (ids[0],))
    c.commit()
    assert c.execute("SELECT substitute_for_id FROM meetings WHERE id = ?", (ids[1],)).fetchone()[0] is None
    assert counts() == [2, 2, 2, 2]
    c.close()


def test_backup_roundtrip_with_substitute(client, conn):
    orig, ids = failed_meeting(client, conn)
    s = client.post(f"/api/meetings/{orig['id']}/substitute", json={}).json()
    svj = client.get("/api/svj").json()
    client.put("/api/svj", json=svj | {"substitute_meeting_days": 12, "substitute_quorum_percent": 55,
                                      "per_rollam_response_days": 18})
    exp = client.get("/api/backup/export").json()
    assert {m["id"]: m["substitute_for_id"] for m in exp["meetings"]}[s["id"]] == orig["id"]
    assert exp["svj_info"]["substitute_quorum_percent"] == 55
    conn.execute("DELETE FROM meetings")
    conn.execute("UPDATE svj_info SET substitute_meeting_days = 15, substitute_quorum_percent = 51, per_rollam_response_days = 15")
    conn.commit()
    r = client.post("/api/backup/import", json=exp)
    assert r.status_code == 200, r.text
    d = client.get(f"/api/meetings/{s['id']}").json()
    assert d["substitute_for_id"] == orig["id"] and d["is_substitute"] and len(d["items"]) == 2
    assert len(client.get(f"/api/meetings/{orig['id']}").json()["items"][0]["votes"]) == 2
    svj = client.get("/api/svj").json()
    assert (svj["substitute_meeting_days"], svj["substitute_quorum_percent"], svj["per_rollam_response_days"]) == (12, 55, 18)

    # Starší záloha bez sloupce substitute_for_id a bez nových nastavení
    old = exp | {"meetings": [{k: v for k, v in m.items() if k != "substitute_for_id"} for m in exp["meetings"]],
                 "svj_info": {k: v for k, v in exp["svj_info"].items()
                              if k not in ("substitute_meeting_days", "substitute_quorum_percent", "per_rollam_response_days")}}
    assert client.post("/api/backup/import", json=old).status_code == 200
    assert conn.execute("SELECT COUNT(*) FROM meetings WHERE substitute_for_id IS NOT NULL").fetchone()[0] == 0
    assert client.get("/api/svj").json()["substitute_quorum_percent"] == 55   # nastavení ponecháno

    # Záloha s náhradním, ale bez původního → osiřelá vazba se vynuluje
    orphan = exp | {"meetings": [m for m in exp["meetings"] if m["id"] != orig["id"]]}
    assert client.post("/api/backup/import", json=orphan).status_code == 200
    assert conn.execute("SELECT substitute_for_id FROM meetings WHERE id = ?", (s["id"],)).fetchone()[0] is None

