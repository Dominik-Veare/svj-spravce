"""Testy výpočetní logiky: vyúčtování, fond oprav, zůstatek účtu, předpisy od měsíce, osoboměsíce."""
from datetime import datetime

import pytest

from services.balances import bank_balance, repair_fund_balance
from services.money import allocate_largest_remainder, round2

Y = 2031  # libovolný rok bez vazby na 2026


# ------------------------------------------------------------------
# Pomocné funkce
# ------------------------------------------------------------------
def reset_finance(conn, start_date, initial_rf=10000.0, initial_bank=10000.0):
    for t in ("payments", "expenses", "prescriptions", "apartment_residents",
              "accounting_manual_entries", "payment_ignored_months"):
        conn.execute(f"DELETE FROM {t}")
    conn.execute("""
        UPDATE svj_info SET operations_start_date = ?, operations_start_month = NULL,
            initial_repair_fund = ?, initial_bank_balance = ?,
            surplus_handling = 'refund', surplus_resolution_ref = ''
        WHERE id = 1
    """, (start_date, initial_rf, initial_bank))
    conn.commit()


def apts(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM apartments ORDER BY unit_number").fetchall()]


def set_prescription(client, apt_id, year, rf, srv=0.0, valid_from_month=None):
    body = {"apartment_id": apt_id, "year": year, "repair_fund": rf, "advance_water": srv}
    if valid_from_month:
        body["valid_from_month"] = valid_from_month
    r = client.post("/api/prescriptions", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def pay(client, apt_id, year, month, amount):
    r = client.post("/api/payments", json={
        "apartment_id": apt_id, "year": year, "month": month, "amount": amount,
        "payment_date": f"{year}-{month:02d}-10"})
    assert r.status_code == 200, r.text
    return r.json()


def expense(client, year, amount, key, payer="svj_bank", reimbursed=1, category="services", month=6):
    r = client.post("/api/expenses", json={
        "year": year, "date": f"{year}-{month:02d}-15", "category": category, "category_name": category,
        "description": f"test {key}", "amount": amount, "payer": payer,
        "chairman_reimbursed": reimbursed, "allocation_key": key})
    assert r.status_code == 200, r.text
    return r.json()


def settlement(client, year):
    r = client.get(f"/api/settlement/{year}")
    assert r.status_code == 200, r.text
    return r.json()


def by_unit(data):
    return {s["unit_number"]: s for s in data["settlements"]}


# ------------------------------------------------------------------
# Zaokrouhlení a metoda největšího zbytku
# ------------------------------------------------------------------
@pytest.mark.parametrize("amount,weights", [
    (100.01, [1, 1, 1]),
    (0.03, [1, 1, 1, 1]),
    (55613.1, [60, 60, 60, 60]),
    (1234.57, [58.5, 62, 75, 64.5]),
    (-99.99, [2, 1, 3, 2]),
    (10.0, [0, 0, 0]),
])
def test_largest_remainder_sum_is_exact(amount, weights):
    shares = allocate_largest_remainder(amount, list(enumerate(weights)))
    assert round2(sum(shares.values())) == round2(amount)
    assert all(round2(v) == v for v in shares.values())


def test_amounts_are_rounded_on_write(client, conn):
    a = apts(conn)[0]
    p = pay(client, a["id"], Y, 1, 100.005)
    assert p["amount"] == 100.01
    e = expense(client, Y, 33.333, "area_sqm")
    assert e["amount"] == 33.33
    set_prescription(client, a["id"], Y, 1000.004, 0.0)
    row = conn.execute("SELECT repair_fund FROM prescriptions WHERE apartment_id = ? AND year = ?", (a["id"], Y)).fetchone()
    assert row["repair_fund"] == 1000.0


# ------------------------------------------------------------------
# Vyúčtování – klíče, součet podílů
# ------------------------------------------------------------------
def test_settlement_keys_and_exact_sum(client, conn):
    reset_finance(conn, f"{Y}-01-01")
    a = apts(conn)  # plochy 58.5 / 62 / 75 / 64.5, osoby 2 / 1 / 3 / 2, bez záznamů osob → fallback
    for apt in a:
        set_prescription(client, apt["id"], Y, 500.0, 1000.0)
    expense(client, Y, 1000.01, "area_sqm")
    expense(client, Y, 400.03, "equal")
    expense(client, Y, 1200.07, "persons")
    expense(client, Y, 5000.0, "repair_fund", category="repair_maintenance")

    data = settlement(client, Y)
    s = by_unit(data)
    # Součet podílů = náklad (u každého nákladu zvlášť)
    for exp_id in {it["expense_id"] for x in data["settlements"] for it in x["allocated_items"]}:
        items = [it for x in data["settlements"] for it in x["allocated_items"] if it["expense_id"] == exp_id]
        assert round2(sum(it["apt_share_amount"] for it in items)) == items[0]["total_expense"]
    # Náklad z FO se nerozúčtovává
    assert all(it["allocation_key"] != "repair_fund" for x in data["settlements"] for it in x["allocated_items"])
    assert round2(sum(x["actual_services_cost"] for x in data["settlements"])) == round2(1000.01 + 400.03 + 1200.07)

    def share(unit, key):
        return next(it["apt_share_amount"] for it in s[unit]["allocated_items"] if it["allocation_key"] == key)

    # Plocha: 75 / 260 z 1000.01 ≈ 288.46
    assert abs(share(3, "area_sqm") - 1000.01 * 75 / 260) < 0.011
    # Rovným dílem
    assert sorted(share(u, "equal") for u in s) == [100.0, 100.01, 100.01, 100.01]
    # Osoby (fallback persons_count × 12 měsíců): 3 osoby z 8
    assert s[3]["person_months"] == 36 and s[3]["person_months_source"] == "persons_count"
    assert data["total_person_months"] == 96
    assert abs(share(3, "persons") - 1200.07 * 36 / 96) < 0.011
    assert "osoboměsíců" in next(it["formula"] for it in s[3]["allocated_items"] if it["allocation_key"] == "persons")
    # FO: počáteční 10000 + příspěvky (nic nezaplaceno) − 5000
    assert data["summary"]["current_repair_fund_balance"] == 5000.0
    assert data["summary"]["total_repair_fund_expenses"] == 5000.0


def test_person_months_with_move_in_and_out(client, conn):
    reset_finance(conn, f"{Y}-01-01")
    a = apts(conn)
    ids = [x["id"] for x in a]

    def resident(apt_id, name, vf="", vt="", counts=True):
        r = client.post("/api/residents", json={
            "apartment_id": apt_id, "full_name": name, "counts_for_services": counts,
            "valid_from": vf, "valid_to": vt, "sync_persons_count": False})
        assert r.status_code == 200, r.text
        return r.json()

    resident(ids[0], "Celý rok")
    rb = resident(ids[0], "Přistěhovaný", vf=f"{Y}-07-15")       # 7–12 → 6 měsíců (i část měsíce se počítá)
    assert rb["valid_from"] == f"{Y}-07-15" and rb["valid_to"] == ""
    resident(ids[1], "Odstěhovaný", vt=f"{Y}-03-01")              # 1–3 → 3 měsíce
    resident(ids[3], "Nepočítá se", counts=False)
    resident(ids[3], "Počítá se")                                  # 12
    # byt 3 bez záznamů → persons_count (3) × 12 = 36
    expense(client, Y, 1000.0, "persons", category="water")

    s = by_unit(settlement(client, Y))
    assert s[1]["person_months"] == 18
    assert s[2]["person_months"] == 3
    assert s[3]["person_months"] == 36
    assert s[4]["person_months"] == 12
    total = 18 + 3 + 36 + 12
    assert round2(sum(x["actual_services_cost"] for x in s.values())) == 1000.0
    assert abs(s[1]["actual_services_cost"] - 1000 * 18 / total) < 0.011

    # Úprava osoby bez dat (starý frontend) data pobytu nemaže
    r = client.put(f"/api/residents/{rb['id']}", json={"full_name": "Přistěhovaný", "apartment_id": ids[0]})
    assert r.status_code == 200 and r.json()["valid_from"] == f"{Y}-07-15"
    # Neplatné období
    r = client.put(f"/api/residents/{rb['id']}", json={"full_name": "X", "valid_to": f"{Y}-01-01"})
    assert r.status_code == 400


def test_surplus_refund_vs_carry_over(client, conn):
    reset_finance(conn, f"{Y}-01-01")
    a = apts(conn)
    for apt in a:
        set_prescription(client, apt["id"], Y, 1000.0, 500.0)
        for m in range(1, 13):
            pay(client, apt["id"], Y, m, 1500.0)
    expense(client, Y, 4000.0, "equal")  # 1000 na byt, zálohy na služby 6000 → přeplatek 5000

    data = settlement(client, Y)
    s1 = by_unit(data)[1]
    assert s1["advances"]["paid_services"] == 6000.0
    assert s1["advances"]["paid_repair_fund"] == 12000.0
    assert s1["balance"] == 5000.0
    assert s1["result_status"] == "refund"
    assert "PŘEPLATEK K VRÁCENÍ" in s1["result_label"]
    assert s1["owner_bank_account"] in s1["result_label"]
    assert s1["refund_due_date"] == f"{Y + 1}-08-30"  # 30. 4. + 4 měsíce
    # Přeplatek nesmí být ve fondu oprav: 10000 + 4 × 12000
    fo = 10000.0 + 4 * 12000.0
    assert data["summary"]["current_repair_fund_balance"] == fo
    # Datum doručení → +4 měsíce
    r = client.get(f"/api/settlement/{Y}", params={"delivery_date": f"{Y + 1}-02-10"})
    assert by_unit(r.json())[1]["refund_due_date"] == f"{Y + 1}-06-10"

    # Přepnutí na převod dle usnesení
    svj = client.get("/api/svj").json()
    svj.update({"surplus_handling": "carry_over", "surplus_resolution_ref": "usnesení shromáždění ze dne 1. 3. 2031, bod 4"})
    r = client.put("/api/svj", json=svj)
    assert r.status_code == 200 and r.json()["surplus_handling"] == "carry_over"
    data = settlement(client, Y)
    s1 = by_unit(data)[1]
    assert s1["result_status"] == "carry_over"
    assert s1["result_label"] == f"PŘEVOD DO ROKU {Y + 1} dle usnesení shromáždění ze dne 1. 3. 2031, bod 4"
    assert data["summary"]["current_repair_fund_balance"] == fo  # režim FO neovlivní
    # Další rok: převod jako závazek vůči vlastníkovi
    nxt = by_unit(settlement(client, Y + 1))[1]
    assert nxt["carried_over_from_previous"] == 5000.0
    assert nxt["balance"] == 5000.0
    assert settlement(client, Y + 1)["summary"]["initial_repair_fund"] == fo

    # Neplatná hodnota
    svj["surplus_handling"] = "keep"
    assert client.put("/api/svj", json=svj).status_code == 400


def test_unified_contribution_covers_services_from_contribution(client, conn):
    """Předpis jen v repair_fund (jednotný příspěvek, jako v reálné DB): náklady služeb kryje příspěvek."""
    reset_finance(conn, f"{Y}-03-10")
    a = apts(conn)
    for apt in a:
        r = client.post("/api/prescriptions/simple", json={"apartment_id": apt["id"], "year": Y, "monthly_amount": 2500})
        assert r.status_code == 200
        for m in range(3, 13):
            pay(client, apt["id"], Y, m, 2500.0)
    expense(client, Y, 4000.0, "equal")
    expense(client, Y, 1000.0, "repair_fund", category="repair_maintenance")
    data = settlement(client, Y)
    s1 = by_unit(data)[1]
    assert s1["balance"] == 0.0 and s1["result_status"] == "settled"
    assert s1["advances"]["services_covered_by_contributions"] == 1000.0
    assert s1["advances"]["paid_services"] == 1000.0
    assert s1["advances"]["paid_repair_fund"] == 24000.0
    assert data["summary"]["current_repair_fund_balance"] == 10000.0 + 4 * 25000.0 - 4000.0 - 1000.0
    assert data["operations_start_month"] == 3 and data["active_months_count"] == 10


# ------------------------------------------------------------------
# Fond oprav a zůstatek účtu – jeden zdroj pravdy
# ------------------------------------------------------------------
def test_dashboard_matches_settlement_and_bank(client, conn):
    cy = datetime.now().year
    reset_finance(conn, f"{cy - 1}-01-01", initial_rf=20000.0, initial_bank=30000.0)
    a = apts(conn)
    for yr in (cy - 1, cy):
        for apt in a:
            set_prescription(client, apt["id"], yr, 1000.0, 500.0)
            for m in (1, 2, 3):
                pay(client, apt["id"], yr, m, 1500.0)
        expense(client, yr, 3000.0, "area_sqm")
        expense(client, yr, 2000.0, "repair_fund", category="repair_maintenance")
    expense(client, cy, 700.0, "area_sqm", payer="chairman", reimbursed=0)   # neproplaceno → účet ne
    expense(client, cy, 300.0, "area_sqm", payer="chairman", reimbursed=1)   # proplaceno → účet ano
    r = client.post("/api/accounting/manual", json={
        "year": cy, "date": f"{cy}-02-01", "description": "úrok", "debit_account": "221",
        "credit_account": "649", "amount": 12.34})
    assert r.status_code == 200
    r = client.post("/api/accounting/manual", json={
        "year": cy, "date": f"{cy}-02-02", "description": "poplatek", "debit_account": "549",
        "credit_account": "221", "amount": 2.34})
    assert r.status_code == 200

    dash = client.get("/api/dashboard").json()
    sett = settlement(client, cy)
    assert dash["estimated_repair_fund"] == sett["summary"]["current_repair_fund_balance"]
    assert dash["estimated_repair_fund"] == repair_fund_balance(conn, cy)
    # FO = 20000 + 2 roky × 4 byty × 3 měsíce × 1000 − 2 × 2000
    assert dash["estimated_repair_fund"] == 20000.0 + 2 * 12000.0 - 4000.0
    # Počátek roku cy ve vyúčtování = konec roku cy-1
    assert sett["summary"]["initial_repair_fund"] == 20000.0 + 12000.0 - 2000.0
    # Účet: 30000 + platby 2×18000 − výdaje z účtu 2×5000 − proplacené 300 + 12.34 − 2.34
    expected_bank = round2(30000 + 36000 - 10000 - 300 + 12.34 - 2.34)
    assert dash["bank_balance"] == expected_bank == bank_balance(conn, as_of_year=cy)
    # Účetnictví: 221 = bankovní zůstatek aplikace
    acc = client.get(f"/api/accounting/{cy}", params={"period_mode": "full_year"}).json()
    assert acc["checks"]["bank_balance_221"] == expected_bank
    assert acc["checks"]["bank_matches_app"] is True
    assert acc["checks"]["app_repair_fund_balance"] == dash["estimated_repair_fund"]
    assert acc["checks"]["is_balanced_md_d"] and acc["checks"]["is_balanced_bs"]


def test_accounting_services_settled_against_324(client, conn):
    reset_finance(conn, f"{Y}-01-01")
    a = apts(conn)
    for apt in a:
        set_prescription(client, apt["id"], Y, 1000.0, 500.0)
        for m in range(1, 13):
            pay(client, apt["id"], Y, m, 1500.0)
    expense(client, Y, 4000.0, "equal", category="services")
    acc = client.get(f"/api/accounting/{Y}", params={"period_mode": "full_year"}).json()
    ledger = {r["code"]: r for r in acc["ledger"]}
    # Zálohy na služby 4 × 6000 − náklady služeb 4000 = výsledek vyúčtování (přeplatky)
    assert ledger["324"]["closing_balance"] == 20000.0
    # 955 = počáteční 10000 + předpisy FO 48000 (náklady služeb FO nečerpají)
    assert ledger["955"]["closing_balance"] == 58000.0
    assert acc["checks"]["services_cost_settled_against_324"] == 4000.0
    assert acc["checks"]["is_balanced_bs"] and acc["checks"]["is_zero_profit"]
    assert acc["checks"]["repair_fund_difference_955_vs_app"] == 0.0


# ------------------------------------------------------------------
# Předpis platný od měsíce
# ------------------------------------------------------------------
def test_prescription_change_mid_year(client, conn):
    reset_finance(conn, f"{Y}-01-01")
    a = apts(conn)
    apt = a[0]["id"]
    set_prescription(client, apt, Y, 1000.0, 500.0)                      # leden–červen
    r = set_prescription(client, apt, Y, 1500.0, 500.0, valid_from_month=7)  # od července
    assert r["valid_from_month"] == 7
    for m in range(1, 13):
        pay(client, apt, Y, m, 1500.0 if m < 7 else 2000.0)

    rows = conn.execute("SELECT valid_from_month FROM prescriptions WHERE apartment_id = ? AND year = ? ORDER BY 1", (apt, Y)).fetchall()
    assert [r[0] for r in rows] == [1, 7]

    mat = client.get(f"/api/payments/{Y}").json()
    row = next(x for x in mat["matrix"] if x["apartment_id"] == apt)
    assert row["months"]["6"]["prescribed"] == 1500.0
    assert row["months"]["7"]["prescribed"] == 2000.0
    assert row["months"]["7"]["prescription_valid_from_month"] == 7
    assert row["total_prescribed_year"] == 6 * 1500 + 6 * 2000
    assert row["year_balance"] == 0.0
    assert [h["valid_from_month"] for h in row["prescription_history"]] == [1, 7]

    pres = client.get(f"/api/prescriptions/{Y}").json()
    item = next(x for x in pres if x["apartment_id"] == apt)
    assert item["total_monthly"] == 1500.0  # rok mimo aktuální → předpis platný od ledna
    assert [h["valid_from_month"] for h in item["history"]] == [1, 7]
    assert {"repair_fund", "services_monthly", "total_monthly", "unit_number"} <= set(item)

    s = by_unit(settlement(client, Y))[a[0]["unit_number"]]
    assert s["advances"]["paid_services"] == 12 * 500.0
    assert s["advances"]["paid_repair_fund"] == 6 * 1000.0 + 6 * 1500.0

    # Quick-pay bere předpis platný v daném měsíci
    conn.execute("DELETE FROM payments WHERE apartment_id = ? AND year = ? AND month = 8", (apt, Y))
    conn.commit()
    r = client.post("/api/payments/quick-pay", json={"apartment_id": apt, "year": Y, "month": 8})
    assert r.status_code == 200 and r.json()["amount"] == 2000.0

    # Účetnictví předepisuje měsíce podle platného předpisu
    acc = client.get(f"/api/accounting/{Y}", params={"period_mode": "full_year"}).json()
    an = next(x for x in acc["apartments_analytical"] if x["apartment_id"] == apt)
    assert an["prescribed"] == 6 * 1500 + 6 * 2000

    # Smazání změny → celý rok platí lednový předpis
    pid = next(h["id"] for h in item["history"] if h["valid_from_month"] == 7)
    assert client.delete(f"/api/prescriptions/{pid}").status_code == 200
    mat = client.get(f"/api/payments/{Y}").json()
    assert next(x for x in mat["matrix"] if x["apartment_id"] == apt)["months"]["12"]["prescribed"] == 1500.0


def test_post_prescription_without_valid_from_updates_current(client, conn):
    """Starý frontend (bez valid_from_month) upraví předpis, který GET zobrazuje jako aktuální."""
    cy = datetime.now().year
    reset_finance(conn, f"{cy}-01-01")
    apt = apts(conn)[0]["id"]
    set_prescription(client, apt, cy, 1000.0, valid_from_month=1)
    set_prescription(client, apt, cy, 2000.0, valid_from_month=datetime.now().month)
    r = client.post("/api/prescriptions/simple", json={"apartment_id": apt, "year": cy, "monthly_amount": 2222})
    assert r.status_code == 200
    item = next(x for x in client.get(f"/api/prescriptions/{cy}").json() if x["apartment_id"] == apt)
    assert item["total_monthly"] == 2222.0
    if datetime.now().month != 1:
        assert item["history"][0]["repair_fund"] == 1000.0


# ------------------------------------------------------------------
# Ignorované měsíce a rok zahájení bez napevno 2026
# ------------------------------------------------------------------
def test_ignored_months(client, conn):
    reset_finance(conn, f"{Y}-01-01")
    a = apts(conn)
    apt = a[0]["id"]
    for x in a:
        set_prescription(client, x["id"], Y, 1000.0)
    r = client.post("/api/payments/ignore-month", json={"apartment_id": apt, "year": Y, "month": 2, "ignored": True})
    assert r.status_code == 200
    row = next(x for x in client.get(f"/api/payments/{Y}").json()["matrix"] if x["apartment_id"] == apt)
    assert row["months"]["2"]["status"] == "ignored" and row["months"]["2"]["prescribed"] == 0.0
    assert row["total_prescribed_year"] == 11000.0
    # Fallback osoboměsíců nepočítá ignorovaný měsíc
    s = by_unit(settlement(client, Y))[a[0]["unit_number"]]
    assert s["person_months"] == a[0]["persons_count"] * 11
    acc = client.get(f"/api/accounting/{Y}", params={"period_mode": "full_year"}).json()
    an = next(x for x in acc["apartments_analytical"] if x["apartment_id"] == apt)
    assert an["prescribed"] == 11000.0


def test_start_year_from_settings_not_2026(client, conn):
    reset_finance(conn, "2027-05-01")
    a = apts(conn)
    for x in a:
        set_prescription(client, x["id"], 2027, 1000.0, 200.0)
        set_prescription(client, x["id"], 2028, 1000.0, 200.0)
    mat = client.get("/api/payments/2027").json()
    assert mat["operations_start_month"] == 5
    assert mat["operations_start_date"] == "2027-05-01"
    assert mat["active_months_count"] == 8
    row = mat["matrix"][0]
    assert row["months"]["4"]["status"] == "before_start"
    assert row["months"]["5"]["prescribed"] == 1200.0
    assert row["total_prescribed_year"] == 8 * 1200.0

    mat28 = client.get("/api/payments/2028").json()
    assert mat28["operations_start_month"] == 1 and mat28["active_months_count"] == 12
    mat26 = client.get("/api/payments/2026").json()
    assert mat26["active_months_count"] == 0

    s = settlement(client, 2027)
    assert s["operations_start_date"] == "2027-05-01" and s["active_months_count"] == 8
    assert by_unit(s)[3]["person_months"] == a[2]["persons_count"] * 8

    acc = client.get("/api/accounting/2027", params={"period_mode": "full_year"}).json()
    assert acc["start_month"] == 5
    assert acc["annex"]["period_text"].startswith("Od 1. 5. 2027")
    acc28 = client.get("/api/accounting/2028", params={"period_mode": "full_year"}).json()
    assert acc28["start_month"] == 1


def test_start_year_derived_when_date_missing(client, conn):
    reset_finance(conn, "")
    a = apts(conn)
    pay(client, a[0]["id"], 2029, 6, 100.0)
    pay(client, a[0]["id"], 2030, 1, 100.0)
    from services.periods import operations_start
    st = operations_start(conn)
    assert st["year"] == 2029 and st["month"] == 1 and st["source"] == "data"
    # Bez dat → aktuální rok
    reset_finance(conn, "")
    assert operations_start(conn)["year"] == datetime.now().year


# ------------------------------------------------------------------
# Záloha / obnova s novými sloupci
# ------------------------------------------------------------------
def test_backup_roundtrip_and_old_backup(client, conn):
    reset_finance(conn, f"{Y}-01-01")
    apt = apts(conn)[0]["id"]
    set_prescription(client, apt, Y, 1000.0)
    set_prescription(client, apt, Y, 1200.0, valid_from_month=4)
    client.post("/api/residents", json={"apartment_id": apt, "full_name": "A", "valid_from": f"{Y}-02-03"})
    exp = client.get("/api/backup/export").json()
    assert {p["valid_from_month"] for p in exp["prescriptions"]} == {1, 4}
    assert client.post("/api/backup/import", json=exp).status_code == 200
    rows = conn.execute("SELECT valid_from_month FROM prescriptions WHERE apartment_id = ? ORDER BY 1", (apt,)).fetchall()
    assert [r[0] for r in rows] == [1, 4]
    assert conn.execute("SELECT valid_from FROM apartment_residents").fetchone()[0] == f"{Y}-02-03"

    # Stará záloha bez nových sloupců
    for p in exp["prescriptions"]:
        p.pop("valid_from_month")
    exp["prescriptions"] = [p for p in exp["prescriptions"] if p["repair_fund"] == 1000.0]
    for r in exp["apartment_residents"]:
        r.pop("valid_from"), r.pop("valid_to")
    for k in ("surplus_handling", "surplus_resolution_ref"):
        exp["svj_info"].pop(k)
    assert client.post("/api/backup/import", json=exp).status_code == 200
    assert conn.execute("SELECT valid_from_month FROM prescriptions").fetchone()[0] == 1
    assert conn.execute("SELECT valid_from FROM apartment_residents").fetchone()[0] in ("", None)
