"""Testy přehledu dluhů, upomínek, připomínek (alerts) a zálohy upomínek."""
Y = 2031  # libovolný rok bez vazby na aktuální datum


def reset(conn, start_date=f"{Y}-01-01", due_day=20):
    for t in ("payments", "expenses", "prescriptions", "apartment_residents",
              "accounting_manual_entries", "payment_ignored_months", "debt_reminders"):
        conn.execute(f"DELETE FROM {t}")
    try:
        conn.execute("DELETE FROM settlement_deliveries")
    except Exception:
        pass
    conn.execute("DELETE FROM inspections")
    conn.execute("UPDATE inspection_types SET active = 0")
    conn.execute("""
        UPDATE svj_info SET operations_start_date = ?, operations_start_month = NULL,
            surplus_handling = 'refund', surplus_resolution_ref = '', payment_due_day = ?
        WHERE id = 1
    """, (start_date, due_day))
    conn.commit()


def apt_ids(conn):
    return [r[0] for r in conn.execute("SELECT id FROM apartments ORDER BY unit_number").fetchall()]


def presc(client, apt_id, year, rf, srv=0.0, valid_from_month=None):
    body = {"apartment_id": apt_id, "year": year, "repair_fund": rf, "advance_water": srv}
    if valid_from_month:
        body["valid_from_month"] = valid_from_month
    r = client.post("/api/prescriptions", json=body)
    assert r.status_code == 200, r.text


def pay(client, apt_id, year, month, amount):
    r = client.post("/api/payments", json={
        "apartment_id": apt_id, "year": year, "month": month, "amount": amount,
        "payment_date": f"{year}-{month:02d}-10"})
    assert r.status_code == 200, r.text


def debts(client, as_of, **params):
    r = client.get("/api/debts", params={"as_of": as_of, **params})
    assert r.status_code == 200, r.text
    return r.json()


def apt_debt(data, apt_id):
    return next(a for a in data["apartments"] if a["apartment_id"] == apt_id)


def month_items(a):
    return [(i["year"], i["month"], i["outstanding"]) for i in a["items"] if i["kind"] == "month"]


def full_pay_others(client, conn, year, months, amount, skip):
    for a in apt_ids(conn):
        if a == skip:
            continue
        presc(client, a, year, amount)
        for m in months:
            pay(client, a, year, m, amount)


# ------------------------------------------------------------------
def test_partial_payment_and_due_day(client, conn):
    reset(conn)
    a = apt_ids(conn)[0]
    full_pay_others(client, conn, Y, range(1, 4), 1000.0, a)
    presc(client, a, Y, 1000.0)
    pay(client, a, Y, 1, 1000.0)
    pay(client, a, Y, 2, 400.0)
    # as_of 20. 3. – březen ještě není po splatnosti (splatnost 20., musí být PŘED as_of)
    d = apt_debt(debts(client, f"{Y}-03-20"), a)
    assert month_items(d) == [(Y, 2, 600.0)]
    assert d["prescribed_total"] == 2000.0 and d["paid_total"] == 1400.0
    assert d["debt_total"] == 600.0 and d["overdue_total"] == 600.0
    assert d["oldest_due"]["month"] == 2 and d["oldest_due"]["due_date"] == f"{Y}-02-20"
    assert d["days_overdue"] == 28  # 20. 2. → 20. 3.
    item = d["items"][0]
    assert item["prescribed"] == 1000.0 and item["paid"] == 400.0

    # 21. 3. → březen po splatnosti
    d = apt_debt(debts(client, f"{Y}-03-21"), a)
    assert month_items(d) == [(Y, 2, 600.0), (Y, 3, 1000.0)]
    assert d["debt_total"] == 1600.0

    # Jiný den splatnosti (5.) – březen splatný už 5. 3.
    conn.execute("UPDATE svj_info SET payment_due_day = 5 WHERE id = 1")
    conn.commit()
    d = apt_debt(debts(client, f"{Y}-03-10"), a)
    assert month_items(d) == [(Y, 2, 600.0), (Y, 3, 1000.0)]
    data = debts(client, f"{Y}-03-10")
    assert data["payment_due_day"] == 5
    assert data["debtors_count"] == 1 and data["total_debt"] == 1600.0


def test_ignored_month_and_before_start(client, conn):
    reset(conn, start_date=f"{Y}-03-15")
    a = apt_ids(conn)[0]
    presc(client, a, Y, 800.0)
    r = client.post("/api/payments/ignore-month", json={"apartment_id": a, "year": Y, "month": 4, "ignored": True})
    assert r.status_code == 200, r.text
    d = apt_debt(debts(client, f"{Y}-06-01"), a)
    # leden–únor před zahájením, duben ignorovaný → dluží březen a květen
    assert month_items(d) == [(Y, 3, 800.0), (Y, 5, 800.0)]
    assert d["prescribed_total"] == 1600.0


def test_prescription_change_and_overpayment_credit(client, conn):
    reset(conn)
    a = apt_ids(conn)[0]
    presc(client, a, Y, 1000.0)
    presc(client, a, Y, 1500.0, valid_from_month=3)
    pay(client, a, Y, 1, 1000.0)
    pay(client, a, Y, 2, 1000.0)
    pay(client, a, Y, 3, 1000.0)  # po zvýšení platí po staru
    pay(client, a, Y, 4, 1000.0)
    d = apt_debt(debts(client, f"{Y}-04-25"), a)
    assert month_items(d) == [(Y, 3, 500.0), (Y, 4, 500.0)]
    assert d["prescribed_total"] == 5000.0

    # Přeplatek v květnu (ještě nesplatném) se započte na nejstarší dluh
    pay(client, a, Y, 5, 1700.0)
    d = apt_debt(debts(client, f"{Y}-05-02"), a)
    assert month_items(d) == []
    assert d["debt_total"] == 0.0 and d["balance"] == 700.0  # květen ještě není splatný


def test_multiple_years_and_as_of(client, conn):
    reset(conn, start_date=f"{Y}-11-01")
    a = apt_ids(conn)[0]
    presc(client, a, Y, 900.0)
    presc(client, a, Y + 1, 1100.0)
    pay(client, a, Y, 11, 900.0)
    # prosinec Y nezaplacen, leden Y+1 částečně
    pay(client, a, Y + 1, 1, 100.0)
    d = apt_debt(debts(client, f"{Y + 1}-02-10", include_settlement=False), a)
    assert month_items(d) == [(Y, 12, 900.0), (Y + 1, 1, 1000.0)]
    assert d["oldest_due"] == {"year": Y, "month": 12, "kind": "month", "due_date": f"{Y}-12-20"}

    # as_of v minulosti: jen listopad + prosinec Y → dluží prosinec
    d = apt_debt(debts(client, f"{Y}-12-31", include_settlement=False), a)
    assert month_items(d) == [(Y, 12, 900.0)]
    # as_of před zahájením: nic
    d = apt_debt(debts(client, f"{Y}-06-30"), a)
    assert d["items"] == [] and d["prescribed_total"] == 0.0


def test_settlement_deficit_closed_year(client, conn):
    reset(conn)
    a = apt_ids(conn)[0]
    for apt in apt_ids(conn):
        presc(client, apt, Y, 0.0, srv=100.0)
        for m in range(1, 13):
            pay(client, apt, Y, m, 100.0)
        presc(client, apt, Y + 1, 0.0)  # předpis platí i v dalším roce, dokud se nezmění
    # Náklad služeb 8000 Kč rovným dílem → každý byt 2000 Kč, zálohy 1200 → nedoplatek 800
    r = client.post("/api/expenses", json={
        "year": Y, "date": f"{Y}-06-15", "category": "services", "category_name": "services",
        "description": "voda", "amount": 8000.0, "payer": "svj_bank", "chairman_reimbursed": 1,
        "allocation_key": "equal"})
    assert r.status_code == 200, r.text

    # Před výchozí lhůtou (30. 8. Y+1) a bez doručení se nedoplatek nezapočítá
    d = apt_debt(debts(client, f"{Y + 1}-05-01"), a)
    assert d["settlement_debt"] == 0.0
    # Po výchozí lhůtě ano
    d = apt_debt(debts(client, f"{Y + 1}-09-01"), a)
    assert d["settlement_debt"] == 800.0
    sett = [i for i in d["items"] if i["kind"] == "settlement"]
    assert sett[0]["year"] == Y and sett[0]["due_date"] == f"{Y + 1}-08-30" and sett[0]["overdue"]

    # Doručení evidované → lhůta 4 měsíce od doručení, zahrne se hned (zatím nesplatné)
    try:
        conn.execute("INSERT INTO settlement_deliveries (apartment_id, year, delivered_date) VALUES (?, ?, ?)",
                     (a, Y, f"{Y + 1}-02-01"))
        conn.commit()
    except Exception:
        return  # modul doručení ještě není v DB
    d = apt_debt(debts(client, f"{Y + 1}-05-01"), a)
    assert d["settlement_debt"] == 800.0 and d["overdue_total"] == 0.0
    assert [i["due_date"] for i in d["items"] if i["kind"] == "settlement"] == [f"{Y + 1}-06-01"]


def test_invalid_as_of(client):
    assert client.get("/api/debts", params={"as_of": "nesmysl"}).status_code == 400


# ------------------------------------------------------------------
def test_svj_payment_due_day(client):
    svj = client.get("/api/svj").json()
    assert svj["payment_due_day"] == 20
    body = {k: v for k, v in svj.items() if k != "id"}
    r = client.put("/api/svj", json={**body, "payment_due_day": 15})
    assert r.status_code == 200 and r.json()["payment_due_day"] == 15
    # Bez pole → ponechá uloženou hodnotu
    body.pop("payment_due_day")
    assert client.put("/api/svj", json=body).json()["payment_due_day"] == 15
    assert client.put("/api/svj", json={**body, "payment_due_day": 40}).status_code == 400


def test_reminders_crud_and_backup(client, conn):
    reset(conn)
    a = apt_ids(conn)[0]
    r = client.post("/api/debt-reminders", json={"apartment_id": a, "date": f"{Y}-03-01", "amount": 600, "method": "email"})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    assert client.post("/api/debt-reminders", json={"apartment_id": a, "date": "x", "amount": 1}).status_code == 400
    assert client.post("/api/debt-reminders", json={"apartment_id": a, "date": f"{Y}-03-01", "method": "fax"}).status_code == 400
    r = client.put(f"/api/debt-reminders/{rid}", json={"apartment_id": a, "date": f"{Y}-03-02", "amount": 650, "method": "print", "note": "osobně"})
    assert r.status_code == 200 and r.json()["amount"] == 650
    lst = client.get("/api/debt-reminders", params={"apartment_id": a}).json()
    assert len(lst) == 1 and lst[0]["unit_number"] == 1
    assert apt_debt(debts(client, f"{Y}-03-05"), a)["last_reminder"]["date"] == f"{Y}-03-02"

    exported = client.get("/api/backup/export").json()
    assert len(exported["debt_reminders"]) == 1
    # Stará záloha bez tabulky → upomínky zůstanou
    old = {k: v for k, v in exported.items() if k != "debt_reminders"}
    assert client.post("/api/backup/import", json=old).status_code == 200
    assert len(client.get("/api/debt-reminders").json()) == 1
    # Prázdný seznam → smazat, plná záloha → obnovit
    assert client.post("/api/backup/import", json={**exported, "debt_reminders": []}).status_code == 200
    assert client.get("/api/debt-reminders").json() == []
    assert client.post("/api/backup/import", json=exported).status_code == 200
    assert client.get("/api/debt-reminders").json()[0]["note"] == "osobně"

    assert client.delete(f"/api/debt-reminders/{client.get('/api/debt-reminders').json()[0]['id']}").status_code == 200
    assert client.delete("/api/debt-reminders/99999").status_code == 404


# ------------------------------------------------------------------
def test_alerts(client, conn):
    reset(conn)
    today = f"{Y + 1}-05-15"

    a = apt_ids(conn)[0]
    full_pay_others(client, conn, Y + 1, range(1, 5), 500.0, a)
    presc(client, a, Y + 1, 500.0)
    # Dlužník: byt a nezaplatil nic za Y+1
    # Revize prošlá + závada po termínu
    t = conn.execute("SELECT id FROM inspection_types ORDER BY id LIMIT 1").fetchone()[0]
    conn.execute("UPDATE inspection_types SET active = 1, interval_months = 12 WHERE id = ?", (t,))
    conn.commit()
    r = client.post("/api/inspections", json={
        "type_id": t, "date_performed": f"{Y}-03-01", "result": "defects",
        "defects": "Chybí kryt", "defects_deadline": f"{Y}-04-01"})
    assert r.status_code == 200, r.text
    # Neproplacený výdaj předsedy
    r = client.post("/api/expenses", json={
        "year": Y + 1, "date": f"{Y + 1}-02-01", "category": "repairs", "category_name": "Opravy",
        "description": "žárovky", "amount": 350.0, "payer": "chairman", "chairman_reimbursed": 0,
        "allocation_key": "area_sqm"})
    assert r.status_code == 200, r.text

    data = client.get("/api/alerts", params={"today": today}).json()
    cats = {x["category"] for x in data["alerts"]}
    assert {"inspections", "defects", "debts", "expenses"} <= cats
    debt = next(x for x in data["alerts"] if x["category"] == "debts")
    assert debt["target"] == "debts" and "Byt č. 1" in debt["title"]
    assert data["alerts"][0]["severity"] == "bad"

    # Vyúčtování za minulý rok – po 30. 4. bez doručení (jen pokud existuje tabulka doručení)
    has_deliveries = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='settlement_deliveries'").fetchone()
    sett = [x for x in data["alerts"] if x["category"] == "settlement"]
    if has_deliveries:
        assert sett and sett[0]["target"] == "settlement"
        for apt in apt_ids(conn):
            conn.execute("INSERT INTO settlement_deliveries (apartment_id, year, delivered_date) VALUES (?, ?, ?)",
                         (apt, Y, f"{Y + 1}-03-01"))
        conn.commit()
        data = client.get("/api/alerts", params={"today": today}).json()
        assert not [x for x in data["alerts"] if x["category"] == "settlement"]
    else:
        assert not sett
    # Před 30. 4. se vyúčtování nehlásí
    early = client.get("/api/alerts", params={"today": f"{Y + 1}-04-30"}).json()
    assert not [x for x in early["alerts"] if x["category"] == "settlement"]


def test_alerts_empty(client, conn):
    reset(conn)
    conn.execute("DELETE FROM expenses")
    conn.commit()
    data = client.get("/api/alerts", params={"today": f"{Y}-01-05"}).json()
    assert data["count"] == 0 and data["alerts"] == []
