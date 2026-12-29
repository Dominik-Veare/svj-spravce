"""Kalendář povinností – vestavěné povinnosti, vlastní termíny, připomínky a záloha."""
import pytest

Y = 2031  # libovolný rok (nezávislý na dnešním datu)


# ------------------------------------------------------------------
# Pomocné funkce
# ------------------------------------------------------------------
MEETINGS_DDL = [
    """CREATE TABLE IF NOT EXISTS meetings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kind TEXT NOT NULL DEFAULT 'assembly',
        title TEXT NOT NULL DEFAULT '',
        meeting_date TEXT NOT NULL,
        minutes_date TEXT DEFAULT '',
        status TEXT NOT NULL DEFAULT 'planned'
    )""",
    """CREATE TABLE IF NOT EXISTS meeting_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        meeting_id INTEGER NOT NULL,
        title TEXT NOT NULL DEFAULT '',
        result TEXT NOT NULL DEFAULT 'pending',
        resolution_type TEXT NOT NULL DEFAULT 'general',
        resolution_year INTEGER DEFAULT NULL
    )""",
]


@pytest.fixture(autouse=True)
def _house(conn):
    """Hospodaření od roku 2020 + tabulky shromáždění podle kontraktu (pokud je nevytvořila migrace)."""
    conn.execute("UPDATE svj_info SET operations_start_date = '2020-01-01' WHERE id = 1")
    for ddl in MEETINGS_DDL:
        conn.execute(ddl)
    conn.commit()


def add_meeting(conn, meeting_date, kind="assembly", status="held", minutes_date="", title="Řádné shromáždění"):
    cur = conn.execute(
        "INSERT INTO meetings (kind, title, meeting_date, minutes_date, status) VALUES (?, ?, ?, ?, ?)",
        (kind, title, meeting_date, minutes_date, status),
    )
    conn.commit()
    return cur.lastrowid


def overview(client, year=Y, today=None):
    r = client.get("/api/obligations", params={"year": year, "today": today or f"{year}-03-01"})
    assert r.status_code == 200, r.text
    return r.json()


def item(data, code):
    found = [i for i in data["items"] if i["code"] == code]
    assert found, f"položka {code} chybí: {[i['code'] for i in data['items']]}"
    return found[0]


# ------------------------------------------------------------------
# Shromáždění
# ------------------------------------------------------------------
def test_assembly_done_when_held(client, conn):
    add_meeting(conn, f"{Y}-05-12")
    it = item(overview(client, today=f"{Y}-06-01"), "assembly")
    assert it["status"] == "done"
    assert it["done_date"] == f"{Y}-05-12"
    assert it["due_date"] == f"{Y}-12-31"


def test_assembly_not_held_timing_and_per_rollam(client, conn):
    add_meeting(conn, f"{Y}-03-01", kind="per_rollam")
    add_meeting(conn, f"{Y}-04-01", status="planned")  # neproběhlo
    assert item(overview(client, today=f"{Y}-09-30"), "assembly")["status"] == "pending"
    it = item(overview(client, today=f"{Y}-10-01"), "assembly")
    assert it["status"] == "soon"  # upozornění od 1. 10.
    assert any("per rollam" in n for n in it["notes"])
    assert item(overview(client, today=f"{Y + 1}-01-02"), "assembly")["status"] == "overdue"


def test_missing_meetings_tables(client, conn):
    conn.execute("DROP TABLE IF EXISTS meeting_votes")
    conn.execute("DROP TABLE IF EXISTS meeting_attendance")
    conn.execute("DROP TABLE IF EXISTS meeting_items")
    conn.execute("DROP TABLE IF EXISTS meetings")
    conn.commit()
    data = overview(client, today=f"{Y}-11-01")
    assert data["meetings_available"] is False
    a = item(data, "assembly")
    assert a["status"] == "soon" and a["unverifiable"] is True
    assert any("Nelze ověřit" in n for n in a["notes"])
    fs = item(data, "financial_statements")
    assert fs["status"] == "overdue" and fs["unverifiable"] is True
    # Ruční potvrzení automatické povinnosti
    r = client.put("/api/obligations/status", json={
        "code": "assembly", "year": Y, "status": "done", "done_date": f"{Y}-06-10", "note": "mimo aplikaci"})
    assert r.status_code == 200, r.text
    a = item(overview(client, today=f"{Y}-11-01"), "assembly")
    assert a["status"] == "done" and a["manual"]["note"] == "mimo aplikaci"
    # alerts nepadají
    assert client.get("/api/alerts", params={"today": f"{Y}-11-01"}).status_code == 200


# ------------------------------------------------------------------
# Zápis ze shromáždění
# ------------------------------------------------------------------
def test_minutes_deadline(client, conn):
    mid = add_meeting(conn, f"{Y}-05-10")
    data = overview(client, today=f"{Y}-06-20")
    it = item(data, f"minutes:{mid}")
    assert it["due_date"] == f"{Y}-06-09"  # +30 dní
    assert it["status"] == "overdue"

    conn.execute("UPDATE meetings SET minutes_date = ? WHERE id = ?", (f"{Y}-05-20", mid))
    conn.commit()
    it = item(overview(client, today=f"{Y}-06-20"), f"minutes:{mid}")
    assert it["status"] == "done" and it["done_date"] == f"{Y}-05-20"


def test_minutes_deadline_from_settings(client, conn):
    cols = [r[1] for r in conn.execute("PRAGMA table_info(svj_info)").fetchall()]
    col = "minutes_deadline_days" if "minutes_deadline_days" in cols else "meeting_minutes_days"
    if col not in cols:
        conn.execute(f"ALTER TABLE svj_info ADD COLUMN {col} INTEGER DEFAULT 30")
    conn.execute(f"UPDATE svj_info SET {col} = 15 WHERE id = 1")
    conn.commit()
    mid = add_meeting(conn, f"{Y}-05-10")
    it = item(overview(client, today=f"{Y}-05-12"), f"minutes:{mid}")
    assert it["due_date"] == f"{Y}-05-25"
    assert it["status"] == "soon"


def test_per_rollam_has_no_minutes_item(client, conn):
    mid = add_meeting(conn, f"{Y}-05-10", kind="per_rollam")
    codes = [i["code"] for i in overview(client)["items"]]
    assert f"minutes:{mid}" not in codes


# ------------------------------------------------------------------
# Vyúčtování
# ------------------------------------------------------------------
def test_settlement_delivery(client, conn):
    apts = [r[0] for r in conn.execute("SELECT id FROM apartments ORDER BY unit_number").fetchall()]
    for a in apts[:3]:
        conn.execute("INSERT INTO settlement_deliveries (apartment_id, year, delivered_date) VALUES (?, ?, ?)",
                     (a, Y - 1, f"{Y}-03-15"))
    conn.commit()
    it = item(overview(client, today=f"{Y}-05-02"), "settlement_delivery")
    assert it["status"] == "overdue" and "chybí byt č. 4" in it["detail"]
    assert it["alert"] is False  # připomínku řeší alerts.py samo

    conn.execute("INSERT INTO settlement_deliveries (apartment_id, year, delivered_date) VALUES (?, ?, ?)",
                 (apts[3], Y - 1, f"{Y}-04-20"))
    conn.commit()
    it = item(overview(client, today=f"{Y}-05-02"), "settlement_delivery")
    assert it["status"] == "done" and it["done_date"] == f"{Y}-04-20"


# ------------------------------------------------------------------
# Účetní závěrka, sbírka listin
# ------------------------------------------------------------------
def test_financial_statements(client, conn):
    it = item(overview(client, today=f"{Y}-06-10"), "financial_statements")
    assert it["status"] == "soon" and it["due_date"] == f"{Y}-06-30"
    assert it["recommended_deadline"] is True

    mid = add_meeting(conn, f"{Y}-05-20")
    conn.execute("INSERT INTO meeting_items (meeting_id, result, resolution_type, resolution_year) VALUES (?, 'approved', 'financial_statements', ?)",
                 (mid, Y - 2))  # jiný rok – nepočítá se
    conn.commit()
    assert item(overview(client, today=f"{Y}-07-10"), "financial_statements")["status"] == "overdue"

    conn.execute("INSERT INTO meeting_items (meeting_id, result, resolution_type, resolution_year) VALUES (?, 'approved', 'financial_statements', ?)",
                 (mid, Y - 1))
    conn.commit()
    it = item(overview(client, today=f"{Y}-07-10"), "financial_statements")
    assert it["status"] == "done" and it["done_date"] == f"{Y}-05-20"


def test_statements_publication_manual(client):
    data = overview(client, today=f"{Y + 1}-01-05")
    it = item(data, "statements_publication")
    assert it["status"] == "overdue" and it["manual_only"] is True
    r = client.put("/api/obligations/status", json={
        "code": "statements_publication", "year": Y, "status": "done", "done_date": f"{Y}-09-01", "note": "podáno"})
    assert r.status_code == 200
    it = item(overview(client, today=f"{Y + 1}-01-05"), "statements_publication")
    assert it["status"] == "done" and it["done_date"] == f"{Y}-09-01"
    # zrušení ručního stavu
    client.delete("/api/obligations/status", params={"code": "statements_publication", "year": Y})
    assert item(overview(client, today=f"{Y + 1}-01-05"), "statements_publication")["status"] == "overdue"


# ------------------------------------------------------------------
# Daňové přiznání
# ------------------------------------------------------------------
def test_tax_return_not_required(client):
    it = item(overview(client, today=f"{Y}-03-20"), "tax_return")
    assert it["status"] == "soon" and it["due_date"] == f"{Y}-04-01"
    assert it["warning"] == "" and it["alert"] is False
    r = client.put("/api/obligations/status", json={"code": "tax_return", "year": Y, "status": "not_required"})
    assert r.status_code == 200
    assert item(overview(client, today=f"{Y}-04-20"), "tax_return")["status"] == "not_required"
    # „není povinné“ jinde nelze
    r = client.put("/api/obligations/status", json={"code": "statements_publication", "year": Y, "status": "not_required"})
    assert r.status_code == 400
    r = client.put("/api/obligations/status", json={"code": "archive", "year": Y, "status": "done"})
    assert r.status_code == 400


def test_tax_return_rent_warning(client, conn):
    conn.execute("""INSERT INTO expenses (year, date, category, category_name, description, amount)
                    VALUES (?, ?, 'services', 'Služby', 'Daň z pronájmu sušárny', 100)""", (Y - 1, f"{Y - 1}-06-01"))
    conn.commit()
    it = item(overview(client, today=f"{Y}-03-20"), "tax_return")
    assert "pronájm" in it["warning"] and it["alert"] is True
    alerts = client.get("/api/alerts", params={"today": f"{Y}-03-20"}).json()["alerts"]
    assert any(a["id"] == f"obligation-tax_return-{Y}" for a in alerts)


def test_before_operations_start(client, conn):
    conn.execute("UPDATE svj_info SET operations_start_date = ? WHERE id = 1", (f"{Y}-01-01",))
    conn.commit()
    data = overview(client, today=f"{Y}-11-01")
    for code in ("financial_statements", "statements_publication", "tax_return", "settlement_delivery"):
        assert item(data, code)["status"] == "not_required", code
    assert item(data, "assembly")["status"] == "soon"


# ------------------------------------------------------------------
# Revize, archivace, dokumenty
# ------------------------------------------------------------------
def test_inspections_in_year(client, conn):
    type_id = conn.execute("SELECT id FROM inspection_types WHERE active = 1 AND interval_months = 60").fetchone()[0]
    conn.execute("INSERT INTO inspections (type_id, date_performed, result) VALUES (?, ?, 'ok')", (type_id, f"{Y - 5}-06-01"))
    conn.execute("""INSERT INTO inspections (type_id, date_performed, result, defects, defects_deadline)
                    VALUES (?, ?, 'defects', 'Chybí kryt', ?)""", (type_id, f"{Y - 5}-06-01", f"{Y}-02-01"))
    conn.commit()
    data = overview(client, today=f"{Y}-05-20")
    insp = [i for i in data["items"] if i["code"] == f"inspection:{type_id}"]
    assert insp and insp[0]["due_date"] == f"{Y}-06-01" and insp[0]["status"] == "soon"
    assert insp[0]["links"][0]["target"] == "inspections"
    defects = [i for i in data["items"] if i["code"].startswith("defect:")]
    assert defects and defects[0]["status"] == "overdue"
    # v roce provedení je revize splněná
    done = [i for i in overview(client, year=Y - 5, today=f"{Y}-05-20")["items"] if i["code"] == f"inspection:{type_id}"]
    assert done and done[0]["status"] == "done"
    # alerts revize nezdvojují (mají vlastní položky inspection-*)
    alerts = client.get("/api/alerts", params={"today": f"{Y}-05-20"}).json()["alerts"]
    assert not any(a["id"].startswith("obligation-inspection") or a["id"].startswith("obligation-defect") for a in alerts)


def test_archive_info(client):
    it = item(overview(client), "archive")
    assert it["status"] == "info" and str(Y - 6) in it["title"] and it["due_date"] is None
    assert overview(client)["items"][-1]["code"] == "archive"  # bez termínu na konci


def test_documents_valid_until(client, conn):
    conn.execute("INSERT INTO house_documents (title, category, doc_date, valid_until) VALUES ('Pojistná smlouva', 'contracts', ?, ?)",
                 (f"{Y - 1}-01-01", f"{Y}-03-20"))
    conn.commit()
    data = overview(client, today=f"{Y}-03-01")
    docs = [i for i in data["items"] if i["kind"] == "document"]
    assert len(docs) == 1 and docs[0]["status"] == "soon" and "Pojistná smlouva" in docs[0]["title"]
    assert not [i for i in overview(client, year=Y + 1)["items"] if i["kind"] == "document"]


# ------------------------------------------------------------------
# Vlastní termíny
# ------------------------------------------------------------------
def test_custom_recurring(client):
    r = client.post("/api/obligations/custom", json={
        "title": "Konec pojistky", "due_date": f"{Y}-03-15", "recurrence": "yearly", "remind_days": 20, "note": "Kooperativa"})
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    it = item(overview(client, today=f"{Y}-03-01"), f"custom:{cid}")
    assert it["status"] == "soon"
    assert item(overview(client, today=f"{Y}-02-01"), f"custom:{cid}")["status"] == "pending"

    r = client.post(f"/api/obligations/custom/{cid}/done", json={"done_date": f"{Y}-03-10", "note": "prodlouženo"})
    body = r.json()
    assert body["item"]["done_date"] == f"{Y}-03-10"
    nxt = body["next"]
    assert nxt["due_date"] == f"{Y + 1}-03-15" and nxt["title"] == "Konec pojistky"
    # opětovné odškrtnutí nevytvoří další výskyt
    assert client.post(f"/api/obligations/custom/{cid}/done", json={}).json()["next"] is None
    assert item(overview(client, year=Y + 1, today=f"{Y}-03-20"), f"custom:{nxt['id']}")["status"] == "pending"

    # zrušení odškrtnutí smaže nesplněný další výskyt
    client.post(f"/api/obligations/custom/{cid}/undo")
    ids = [c["id"] for c in client.get("/api/obligations/custom").json()]
    assert nxt["id"] not in ids


def test_custom_every_n_months_and_carry_over(client):
    cid = client.post("/api/obligations/custom", json={
        "title": "Odečet vodoměrů", "due_date": f"{Y}-11-30", "recurrence": "months", "interval_months": 6}).json()["id"]
    nxt = client.post(f"/api/obligations/custom/{cid}/done", json={}).json()["next"]
    assert nxt["due_date"] == f"{Y + 1}-05-30"
    # nesplněný termín z minulého roku se přenese do aktuálního roku jako „po termínu“
    old = client.post("/api/obligations/custom", json={"title": "Výročí smlouvy", "due_date": f"{Y - 1}-12-01"}).json()["id"]
    it = item(overview(client, year=Y, today=f"{Y}-02-01"), f"custom:{old}")
    assert it["status"] == "overdue"
    # validace
    assert client.post("/api/obligations/custom", json={"title": "x", "due_date": "31.12.2031"}).status_code == 400
    assert client.post("/api/obligations/custom", json={"title": "x", "due_date": f"{Y}-01-01",
                                                        "recurrence": "months"}).status_code == 400
    assert client.delete(f"/api/obligations/custom/{old}").status_code == 200


def test_upcoming_and_alerts(client, conn):
    client.post("/api/obligations/custom", json={"title": "Konec pojistky", "due_date": f"{Y}-03-10"})
    up = client.get("/api/obligations/upcoming", params={"today": f"{Y}-03-01", "limit": 50}).json()
    titles = [i["title"] for i in up["items"]]
    assert "Konec pojistky" in titles
    assert not any("DPPO" in t for t in titles)  # bez pronájmu se nepřipomíná
    alerts = client.get("/api/alerts", params={"today": f"{Y}-03-01"}).json()["alerts"]
    ob = [a for a in alerts if a["category"] == "obligations"]
    assert any(a["title"] == "Konec pojistky" and a["severity"] == "warn" for a in ob)
    assert all(a["target"] == "obligations" for a in ob)
    # vyúčtování se nezdvojuje
    assert not any(a["id"].startswith("obligation-settlement") for a in alerts)
    # sbírka listin za Y-2 je po termínu (31. 12. Y-1) → připomínka
    assert any(a["id"] == f"obligation-statements_publication-{Y - 1}" and a["severity"] == "bad" for a in ob)


# ------------------------------------------------------------------
# Záloha
# ------------------------------------------------------------------
def test_backup_roundtrip_and_old_backup(client):
    client.post("/api/obligations/custom", json={"title": "Konec pojistky", "due_date": f"{Y}-03-10"})
    client.put("/api/obligations/status", json={"code": "tax_return", "year": Y, "status": "not_required", "note": "jen příspěvky"})
    exp = client.get("/api/backup/export").json()
    assert len(exp["obligation_custom"]) == 1 and len(exp["obligation_status"]) == 1

    # starší záloha bez nových tabulek → data kalendáře zůstanou
    old = {k: v for k, v in exp.items() if k not in ("obligation_custom", "obligation_status")}
    assert client.post("/api/backup/import", json=old).status_code == 200
    assert len(client.get("/api/obligations/custom").json()) == 1

    # záloha s tabulkami → obnoví se přesně
    client.post("/api/obligations/custom", json={"title": "Navíc", "due_date": f"{Y}-05-10"})
    assert client.post("/api/backup/import", json=exp).status_code == 200
    custom = client.get("/api/obligations/custom").json()
    assert [c["title"] for c in custom] == ["Konec pojistky"]
    assert item(overview(client, today=f"{Y}-05-01"), "tax_return")["status"] == "not_required"
