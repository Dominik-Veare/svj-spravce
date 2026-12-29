"""Povinnosti ze stanov SVJ – funkční období předsedy (čl. 4.2), rozpočet (čl. 3.2 c, 5.2),
pojištění domu (čl. 5.3) a limit výdajů předsedy (čl. 4.4)."""
import pytest

Y = 2031  # libovolný rok (nezávislý na dnešním datu)


# ------------------------------------------------------------------
# Pomocné funkce
# ------------------------------------------------------------------
@pytest.fixture(autouse=True)
def _house(conn):
    """Hospodaření od roku 2020, bez výdajů (demo data by ovlivnila pojištění / limit)."""
    conn.execute("UPDATE svj_info SET operations_start_date = '2020-01-01' WHERE id = 1")
    conn.execute("DELETE FROM expenses")
    conn.commit()


def add_meeting(conn, meeting_date, kind="assembly", status="held"):
    cur = conn.execute(
        "INSERT INTO meetings (kind, title, meeting_date, status) VALUES (?, 'Shromáždění', ?, ?)",
        (kind, meeting_date, status),
    )
    conn.commit()
    return cur.lastrowid


def add_resolution(conn, meeting_date, rtype, year=None, result="approved"):
    mid = add_meeting(conn, meeting_date)
    conn.execute(
        "INSERT INTO meeting_items (meeting_id, title, result, resolution_type, resolution_year) VALUES (?, 'Bod', ?, ?, ?)",
        (mid, result, rtype, year),
    )
    conn.commit()
    return mid


def add_expense(conn, d, amount, category="repairs", description="Oprava", supplier=""):
    conn.execute(
        "INSERT INTO expenses (year, date, category, category_name, supplier, description, amount) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (int(d[:4]), d, category, category, supplier, description, amount),
    )
    conn.commit()


def overview(client, year=Y, today=None):
    r = client.get("/api/obligations", params={"year": year, "today": today or f"{year}-03-01"})
    assert r.status_code == 200, r.text
    return r.json()


def find(data, code):
    return [i for i in data["items"] if i["code"] == code]


def item(data, code):
    found = find(data, code)
    assert found, f"položka {code} chybí: {[i['code'] for i in data['items']]}"
    return found[0]


def alerts(client, today):
    data = client.get("/api/alerts", params={"today": today}).json()
    ids = [a["id"] for a in data["alerts"]]
    assert len(ids) == len(set(ids)), "připomínky se zdvojují"
    return data["alerts"]


def set_term(client, start, years=None):
    body = {"chairman_term_start": start}
    if years is not None:
        body["chairman_term_years"] = years
    r = client.put("/api/svj", json=body)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------
# Nastavení
# ------------------------------------------------------------------
def test_settings_defaults_and_keep(client):
    svj = client.get("/api/svj").json()
    assert svj["chairman_term_start"] == ""
    assert svj["chairman_term_years"] == 5
    assert svj["chairman_spending_limit"] == 50000

    r = client.put("/api/svj", json={"chairman_term_start": "2026-06-01", "chairman_term_years": 4,
                                      "chairman_spending_limit": 30000, "payment_due_day": 15})
    assert r.status_code == 200
    # chybějící pole v PUT = ponechat
    r = client.put("/api/svj", json={"name": "SVJ Test"})
    svj = r.json()
    assert svj["chairman_term_start"] == "2026-06-01"
    assert svj["chairman_term_years"] == 4
    assert svj["chairman_spending_limit"] == 30000
    assert svj["payment_due_day"] == 15
    # "" = vymazat začátek období
    assert set_term(client, "")["chairman_term_start"] == ""

    assert client.put("/api/svj", json={"chairman_term_start": "1.6.2026"}).status_code == 400
    assert client.put("/api/svj", json={"chairman_term_years": 0}).status_code == 400
    assert client.put("/api/svj", json={"chairman_spending_limit": -1}).status_code == 400


# ------------------------------------------------------------------
# a) Funkční období předsedy
# ------------------------------------------------------------------
def test_chairman_term_missing_start(client):
    data = overview(client)
    it = item(data, "chairman_term_missing")
    assert it["status"] == "info" and it["due_date"] is None
    assert "Nastavení" in it["detail"]
    assert not find(data, "chairman_term")


def test_chairman_term_timing_and_alerts(client):
    set_term(client, f"{Y - 5}-06-01")  # konec období 1. 6. Y
    end = f"{Y}-06-01"
    it = item(overview(client, today=f"{Y - 1}-11-01"), "chairman_term")
    assert it["due_date"] == end and it["status"] == "pending"
    assert "končí funkční období 1. 6. 2031" in it["title"] and "rejstří" in it["title"]
    # od 6 měsíců předem: v roce konce „blíží se“, v předchozím (aktuálním) roce se zobrazí také
    assert item(overview(client, today=f"{Y}-01-15"), "chairman_term")["status"] == "soon"
    prev = overview(client, year=Y - 1, today=f"{Y - 1}-12-15")
    assert item(prev, "chairman_term")["status"] == "soon"
    assert not find(overview(client, year=Y - 1, today=f"{Y - 1}-11-15"), "chairman_term")

    a = [x for x in alerts(client, f"{Y - 1}-12-15") if x["id"] == f"obligation-chairman_term-{end}"]
    assert len(a) == 1 and a[0]["severity"] == "warn"

    # po termínu – i v dalším roce, dokud není splněno
    assert item(overview(client, today=f"{Y}-07-01"), "chairman_term")["status"] == "overdue"
    nxt = overview(client, year=Y + 1, today=f"{Y + 1}-02-01")
    assert item(nxt, "chairman_term")["status"] == "overdue"
    assert any(x["id"] == f"obligation-chairman_term-{end}" and x["severity"] == "bad"
               for x in alerts(client, f"{Y + 1}-02-01"))


def test_chairman_term_done_by_election(client, conn):
    set_term(client, f"{Y - 5}-06-01")
    # volba víc než 12 měsíců před koncem se nepočítá, zamítnutá také ne
    add_resolution(conn, f"{Y - 1}-05-01", "board_election")
    add_resolution(conn, f"{Y}-05-01", "board_election", result="rejected")
    assert item(overview(client, today=f"{Y}-07-01"), "chairman_term")["status"] == "overdue"

    add_resolution(conn, f"{Y}-05-20", "board_election")
    it = item(overview(client, today=f"{Y}-07-01"), "chairman_term")
    assert it["status"] == "done" and it["done_date"] == f"{Y}-05-20"
    assert any("přenastavit" in n for n in it["notes"])
    # nic se automaticky nepřepisuje
    assert client.get("/api/svj").json()["chairman_term_start"] == f"{Y - 5}-06-01"
    # splněná položka se do dalšího roku nepřenáší a nepřipomíná
    assert not find(overview(client, year=Y + 1, today=f"{Y + 1}-02-01"), "chairman_term")
    assert not any(x["id"].startswith("obligation-chairman_term") for x in alerts(client, f"{Y}-07-01"))


def test_chairman_term_manual_and_custom_years(client):
    set_term(client, f"{Y - 4}-03-10", years=4)  # konec 10. 3. Y
    it = item(overview(client, today=f"{Y}-04-01"), "chairman_term")
    assert it["due_date"] == f"{Y}-03-10" and it["status"] == "overdue"
    r = client.put("/api/obligations/status", json={"code": "chairman_term", "year": it["year"], "status": "done",
                                                    "done_date": f"{Y}-03-01", "note": "zvolen per rollam"})
    assert r.status_code == 200
    assert item(overview(client, today=f"{Y}-04-01"), "chairman_term")["status"] == "done"


# ------------------------------------------------------------------
# b) Rozpočet
# ------------------------------------------------------------------
def test_budget_next_year(client, conn):
    it = item(overview(client, today=f"{Y}-09-01"), "budget")
    assert it["title"] == f"Rozpočet na rok {Y + 1} schválit shromážděním"
    assert it["due_date"] == f"{Y}-12-31" and it["status"] == "pending"
    assert item(overview(client, today=f"{Y}-10-15"), "budget")["status"] == "soon"
    assert any(a["id"] == f"obligation-budget-{Y}" for a in alerts(client, f"{Y}-10-15"))

    add_resolution(conn, f"{Y}-11-20", "budget", Y)  # rozpočet na jiný rok – nepočítá se
    assert item(overview(client, today=f"{Y + 1}-01-10"), "budget")["status"] == "overdue"
    add_resolution(conn, f"{Y}-11-20", "budget", Y + 1, result="rejected")
    assert item(overview(client, today=f"{Y + 1}-01-10"), "budget")["status"] == "overdue"
    add_resolution(conn, f"{Y}-11-25", "budget", Y + 1)
    it = item(overview(client, today=f"{Y + 1}-01-10"), "budget")
    assert it["status"] == "done" and it["done_date"] == f"{Y}-11-25"
    assert not any(a["id"] == f"obligation-budget-{Y}" for a in alerts(client, f"{Y + 1}-01-10"))


def test_budget_current_year(client, conn):
    it = item(overview(client), "budget_current")
    assert it["status"] == "info" and "nebyl" in it["warning"] and it["alert"] is False
    add_resolution(conn, f"{Y - 1}-12-01", "budget", Y)
    assert item(overview(client), "budget_current")["status"] == "done"


def test_budget_founding_year(client, conn):
    conn.execute("UPDATE svj_info SET operations_start_date = ? WHERE id = 1", (f"{Y}-04-01",))
    conn.commit()
    data = overview(client, today=f"{Y}-05-01")
    cur = item(data, "budget_current")
    assert cur["status"] == "info" and cur["warning"] == "" and "rok zahájení" in cur["detail"]
    assert item(data, "budget")["status"] == "pending"  # rozpočet na Y+1 je potřeba už v roce vzniku
    before = overview(client, year=Y - 1, today=f"{Y}-05-01")
    assert item(before, "budget")["status"] == "not_required"
    assert not find(before, "budget_current")


# ------------------------------------------------------------------
# c) Pojištění
# ------------------------------------------------------------------
def test_insurance(client, conn):
    it = item(overview(client, today=f"{Y}-03-01"), "insurance")
    assert it["status"] == "soon" and it["due_date"] == f"{Y}-12-31" and "ověřte" in it["detail"]
    assert any(a["id"] == f"obligation-insurance-{Y}" for a in alerts(client, f"{Y}-03-01"))
    assert item(overview(client, today=f"{Y + 1}-01-05"), "insurance")["status"] == "overdue"
    # minulý rok se v připomínkách neopakuje
    assert not any(a["id"] == f"obligation-insurance-{Y}" for a in alerts(client, f"{Y + 1}-01-05"))

    add_expense(conn, f"{Y}-04-10", 12000, category="insurance", supplier="Pojišťovna")
    it = item(overview(client, today=f"{Y}-05-01"), "insurance")
    assert it["status"] == "done" and it["done_date"] == f"{Y}-04-10" and "Pojišťovna" in it["detail"]
    assert not any(a["id"].startswith("obligation-insurance") for a in alerts(client, f"{Y}-05-01"))


def test_insurance_manual_and_anniversary(client, conn):
    add_expense(conn, f"{Y - 1}-06-15", 12000, category="insurance")
    # loni placeno v červnu – letos upozorňovat až od výročí
    assert item(overview(client, today=f"{Y}-03-01"), "insurance")["status"] == "pending"
    assert not any(a["id"] == f"obligation-insurance-{Y}" for a in alerts(client, f"{Y}-03-01"))
    assert item(overview(client, today=f"{Y}-06-20"), "insurance")["status"] == "soon"

    r = client.put("/api/obligations/status", json={"code": "insurance", "year": Y, "status": "done",
                                                    "done_date": f"{Y}-06-01", "note": "pojistka č. 123, platná do 31. 12. 2033"})
    assert r.status_code == 200
    it = item(overview(client, today=f"{Y}-06-20"), "insurance")
    assert it["status"] == "done" and "123" in it["manual"]["note"]


# ------------------------------------------------------------------
# Limit výdajů předsedy
# ------------------------------------------------------------------
def test_expenses_over_limit_flags(client, conn):
    add_expense(conn, f"{Y}-02-01", 60000, description="Oprava střechy", supplier="Pokrývač")
    add_expense(conn, f"{Y}-02-02", 60000, category="bank_fee", description="Poplatek")
    add_expense(conn, f"{Y}-02-03", 50000, description="Přesně limit")
    add_expense(conn, f"{Y}-02-04", 40000, description="Malování")
    data = client.get("/api/expenses", params={"year": Y}).json()
    flags = {e["description"]: e["over_chairman_limit"] for e in data["expenses"]}
    assert flags == {"Oprava střechy": True, "Poplatek": False, "Přesně limit": False, "Malování": False}
    assert data["summary"]["over_chairman_limit_count"] == 1
    assert data["summary"]["chairman_limit"] == 50000

    client.put("/api/svj", json={"chairman_spending_limit": 30000})
    assert client.get("/api/expenses", params={"year": Y}).json()["summary"]["over_chairman_limit_count"] == 3
    client.put("/api/svj", json={"chairman_spending_limit": 0})  # 0 = nehlídat
    assert client.get("/api/expenses", params={"year": Y}).json()["summary"]["over_chairman_limit_count"] == 0


def test_chairman_limit_obligation(client, conn):
    assert not find(overview(client), "chairman_limit")
    add_expense(conn, f"{Y}-02-01", 60000, description="Oprava střechy", supplier="Pokrývač")
    add_expense(conn, f"{Y}-02-02", 70000, category="bank_fee")
    it = item(overview(client), "chairman_limit")
    assert it["status"] == "info" and it["alert"] is False and it["over_limit_count"] == 1
    assert any("Oprava střechy" in n and "60 000" in n for n in it["notes"])
    # usnesení jiného typu / zamítnuté / v jiném roce nestačí
    add_resolution(conn, f"{Y}-05-01", "board_election")
    add_resolution(conn, f"{Y}-05-01", "general", result="rejected")
    add_resolution(conn, f"{Y - 1}-05-01", "general")
    assert find(overview(client), "chairman_limit")
    add_resolution(conn, f"{Y}-06-01", "general")
    assert not find(overview(client), "chairman_limit")
    # jiný rok bez usnesení se hlásí zvlášť
    add_expense(conn, f"{Y + 1}-03-01", 80000)
    assert find(overview(client, year=Y + 1), "chairman_limit")


def test_new_items_alerts_no_duplicates(client, conn):
    set_term(client, f"{Y - 5}-01-31")
    add_expense(conn, f"{Y}-02-01", 60000)
    found = alerts(client, f"{Y}-12-20")  # kontrola duplicit v alerts()
    ids = {a["id"] for a in found}
    assert f"obligation-chairman_term-{Y}-01-31" in ids
    assert f"obligation-budget-{Y}" in ids
    assert f"obligation-insurance-{Y}" in ids
    assert not any("chairman_limit" in i or "budget_current" in i for i in ids)  # jen informace
    up = client.get("/api/obligations/upcoming", params={"today": f"{Y}-12-20", "limit": 50}).json()
    up_ids = [i["id"] for i in up["items"]]
    assert len(up_ids) == len(set(up_ids))
