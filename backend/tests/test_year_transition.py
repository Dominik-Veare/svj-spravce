"""Přechod roku: předpisy, počáteční zůstatky, proplacení předsedovi; úhrady nedoplatků z vyúčtování."""
import pytest

from services.balances import bank_balance
from tests.test_debts import apt_debt, debts, month_items
from tests.test_finance import Y, apts, expense, pay, reset_finance, set_prescription, settlement, by_unit


def accounting(client, year, mode="full_year"):
    r = client.get(f"/api/accounting/{year}", params={"period_mode": mode})
    assert r.status_code == 200, r.text
    return r.json()


def balances(acc, opening=False):
    """{účet: zůstatek MD − D} bez výsledkových účtů."""
    out = {}
    for r in acc["ledger"]:
        k = ("opening_debit", "opening_credit") if opening else ("total_debit", "total_credit")
        v = round(r[k[0]] - r[k[1]], 2)
        if v and r["code"][0] not in "56" and r["code"] != "961":
            out[r["code"]] = v
    return out


def assert_ok(acc, mixed=False):
    """`mixed` = jen část bytů platí jednotný příspěvek; rozklad 955 vs. FO je pak přibližný."""
    c = acc["checks"]
    assert c["is_balanced_md_d"] and c["is_balanced_bs"] and c["bank_matches_app"], c
    assert mixed or c["repair_fund_difference_breakdown"]["other"] == 0.0


@pytest.fixture(autouse=True)
def valid_account(conn):
    conn.execute("UPDATE svj_info SET bank_account = '19-2000145399/0800' WHERE id = 1")
    conn.commit()


# ---------- Předpisy ----------
def test_prescription_continues_to_next_year(client, conn):
    reset_finance(conn, f"{Y}-01-01")
    a = apts(conn)[0]["id"]
    set_prescription(client, a, Y, 1000.0)
    set_prescription(client, a, Y, 1200.0, 300.0, valid_from_month=7)

    def row(year):
        return next(x for x in client.get(f"/api/payments/{year}").json()["matrix"] if x["apartment_id"] == a)

    nxt = row(Y + 1)
    assert nxt["total_prescribed_year"] == 12 * 1500.0 and nxt["prescription_carried_from_year"] == Y
    assert month_items(apt_debt(debts(client, f"{Y + 1}-01-25", include_settlement=False), a))[-1] == (Y + 1, 1, 1500.0)
    assert client.get(f"/api/qr/prescription/{a}/{Y + 1}/2").json()["amount"] == 1500.0
    # Změna od března: leden a únor podle loňska, loňský předpis zůstane beze změny
    set_prescription(client, a, Y + 1, 2000.0, valid_from_month=3)
    nxt = row(Y + 1)
    assert [nxt["months"][str(m)]["prescribed"] for m in (1, 2, 3, 12)] == [1500.0, 1500.0, 2000.0, 2000.0]
    assert row(Y)["total_prescribed_year"] == 6 * 1000.0 + 6 * 1500.0
    # Nulový předpis = ukončení
    set_prescription(client, a, Y + 2, 0.0, valid_from_month=1)
    assert row(Y + 2)["total_prescribed_year"] == 0.0


def test_editing_carried_prescription_does_not_touch_last_year(client, conn):
    reset_finance(conn, f"{Y}-01-01")
    a = apts(conn)[0]["id"]
    set_prescription(client, a, Y, 1000.0)
    r = client.post("/api/accounting/convert-entry", json={
        "origin_type": "prescription", "target_type": "prescription", "apartment_id": a,
        "year": Y + 1, "month": 5, "amount": 1700, "monthly_amount": 1700, "date": f"{Y + 1}-05-01"})
    assert r.status_code == 200, r.text
    rows = conn.execute("SELECT year, repair_fund FROM prescriptions WHERE apartment_id = ? ORDER BY year", (a,)).fetchall()
    assert [tuple(r) for r in rows] == [(Y, 1000.0), (Y + 1, 1700.0)]


# ---------- Počáteční zůstatky ----------
def test_all_balance_accounts_open_with_last_year_closing(client, conn):
    reset_finance(conn, f"{Y}-03-10", initial_rf=5000.0, initial_bank=8000.0)
    a = apts(conn)
    for i, apt in enumerate(a):
        set_prescription(client, apt["id"], Y, 1000.0, 500.0 if i else 0.0)
        for m in range(3, 9 + i):  # byty dluží různě, poslední nejméně
            pay(client, apt["id"], Y, m, 1500.0)
    pay(client, a[3]["id"], Y, 12, 9000.0)  # přeplatek
    expense(client, Y, 3000.0, "area_sqm", category="electricity")     # záloha 314
    expense(client, Y, 1000.0, "equal", category="services")
    expense(client, Y, 700.0, "repair_fund", payer="chairman", reimbursed=0, category="material")  # závazek 325
    r = client.post("/api/accounting/manual", json={"year": Y, "date": f"{Y}-05-01", "description": "úrok",
                                                    "debit_account": "221", "credit_account": "649", "amount": 12.5})
    assert r.status_code == 200
    first = accounting(client, Y)
    closing = balances(first)
    assert {"221", "311", "324", "325", "955", "901"} <= set(closing) and "314" not in closing
    closing["901"] = round(closing["901"] - first["income_statement"]["profit_after_tax"], 2)  # HV → jmění

    for year in (Y + 1, Y + 2):
        acc = accounting(client, year)
        opening = balances(acc, opening=True)
        assert opening == {k: v for k, v in closing.items() if v}
        assert_ok(acc)
        prev = accounting(client, year - 1)["balance_sheet"]
        assert acc["balance_sheet"]["opening_assets_total"] == prev["assets_total"]
        assert acc["balance_sheet"]["opening_liabilities_total"] == prev["liabilities_total"]
        closing = balances(acc)
        closing["901"] = round(closing.get("901", 0) - acc["income_statement"]["profit_after_tax"], 2)
    assert_ok(first, mixed=True)
    # Dluh po bytech se nese dál
    by = {x["apartment_id"]: x for x in accounting(client, Y + 1)["apartments_analytical"]}
    last = {x["apartment_id"]: x["balance"] for x in first["apartments_analytical"]}
    assert {k: v["opening_balance"] for k, v in by.items()} == last


def test_negative_opening_bank_balance(client, conn):
    reset_finance(conn, f"{Y}-01-01", initial_rf=0.0, initial_bank=-300.0)
    for year in (Y, Y + 1):
        assert_ok(accounting(client, year))
        assert balances(accounting(client, year))["221"] == -300.0


# ---------- Proplacení předsedovi ----------
def test_chairman_reimbursed_in_january(client, conn):
    reset_finance(conn, f"{Y}-01-01", initial_rf=1500.0, initial_bank=1500.0)
    e = expense(client, Y, 700.0, "repair_fund", payer="chairman", reimbursed=0, category="material", month=12)
    r = client.post(f"/api/expenses/{e['id']}/reimburse", json={"reimbursement_date": f"{Y + 1}-01-08"})
    assert r.status_code == 200
    assert bank_balance(conn, as_of_year=Y) == 1500.0 and bank_balance(conn, as_of_year=Y + 1) == 800.0
    assert bank_balance(conn, as_of_date=f"{Y + 1}-01-07") == 1500.0
    first, second = accounting(client, Y), accounting(client, Y + 1)
    assert balances(first)["325"] == -700.0 and "325" not in balances(second)
    assert_ok(first)
    assert_ok(second)


# ---------- Dluhy se zálohami na služby ----------
def _year_with_deficit(client, conn):
    """Byt 1: předpis 500 FO + 500 služby, prosinec nezaplacen, náklad služeb 6500 na byt → nedoplatek 1000."""
    reset_finance(conn, f"{Y}-01-01")
    conn.execute("UPDATE svj_info SET payment_due_day = 20 WHERE id = 1")
    conn.commit()
    for apt in apts(conn):
        set_prescription(client, apt["id"], Y, 500.0, 500.0)
        set_prescription(client, apt["id"], Y + 1, 0.0)
        for m in range(1, 12):
            pay(client, apt["id"], Y, m, 1000.0)
    expense(client, Y, 4 * 6500.0, "equal")
    return apts(conn)[0]["id"]


def test_unpaid_advance_is_not_counted_twice(client, conn):
    a = _year_with_deficit(client, conn)
    # Před vyúčtováním dluží celý prosinec
    d = apt_debt(debts(client, f"{Y + 1}-02-01"), a)
    assert (d["months_debt"], d["settlement_debt"]) == (1000.0, 0.0)
    # Po vyúčtování: zálohy 11 × 500 = 5500 → nedoplatek 1000 (včetně prosincové zálohy) + 500 do fondu oprav
    d = apt_debt(debts(client, f"{Y + 1}-09-01"), a)
    assert (d["months_debt"], d["settlement_debt"], d["debt_total"]) == (500.0, 1000.0, 1500.0)
    assert d["items"][0]["fund_only"] is True


@pytest.mark.parametrize("mode", ["refund", "carry_over"])
def test_settlement_deficit_can_be_paid(client, conn, mode):
    a = _year_with_deficit(client, conn)
    conn.execute("UPDATE svj_info SET surplus_handling = ?, surplus_resolution_ref = 'x' WHERE id = 1", (mode,))
    conn.commit()

    def pay_deficit(amount, date=f"{Y + 1}-09-05"):
        return client.post("/api/payments", json={"apartment_id": a, "year": Y, "month": 1, "amount": amount,
                                                  "payment_date": date, "settlement_year": Y})

    assert pay_deficit(100, f"{Y}-12-01").status_code == 400  # před koncem vyúčtovaného roku
    p = pay_deficit(400.0)
    assert p.status_code == 200 and (p.json()["year"], p.json()["month"]) == (Y + 1, 9)
    d = apt_debt(debts(client, f"{Y + 1}-09-10"), a)
    assert d["settlement_debt"] == 600.0 and d["months_debt"] == 500.0
    assert client.get(f"/api/qr/settlement/{Y}/{a}").json()["amount"] == 600.0
    assert pay_deficit(600.0).status_code == 200
    d = apt_debt(debts(client, f"{Y + 1}-09-10"), a)
    assert d["settlement_debt"] == 0.0 and d["months_debt"] == 500.0
    assert client.get(f"/api/qr/settlement/{Y}/{a}").status_code == 400
    # Úhrada nesmí vytvořit přeplatek v dalším roce ani zvýšit fond oprav, na účet ale přišla
    nxt = by_unit(settlement(client, Y + 1))[1]
    assert nxt["advances"]["total_paid_year"] == 0.0 and nxt["balance"] == 0.0
    acc = accounting(client, Y + 1)
    assert_ok(acc)
    assert sum(e["amount"] for e in acc["journal"] if e["credit_account"] == "311" and e["source_type"] == "payment") == 1000.0
    # Po doplacení zbývá na 311 jen neuhrazený prosincový příspěvek do fondu oprav
    assert next(x["balance"] for x in acc["apartments_analytical"] if x["apartment_id"] == a) == 500.0
    # „Ignorovat měsíc“ smaže jen platby předpisu
    client.post("/api/payments/ignore-month", json={"apartment_id": a, "year": Y + 1, "month": 9, "ignored": True})
    assert conn.execute("SELECT COUNT(*) FROM payments WHERE settlement_year = ?", (Y,)).fetchone()[0] == 2


def test_bank_import_recognizes_settlement_payment(client, conn, monkeypatch):
    from tests.test_bank_import import _confirm, csv, preview
    import services.debts as debts_module
    from datetime import date as real_date

    class FakeDate(real_date):
        @classmethod
        def today(cls):
            return cls(Y + 1, 9, 10)

    monkeypatch.setattr(debts_module, "date", FakeDate)
    a = _year_with_deficit(client, conn)
    content = csv(f"05.09.{Y + 1};111222333;0300;PETR SVOBODA;1000,00;CZK;;Doplatek")
    set_prescription(client, a, Y + 1, 700.0)
    items = preview(client, content)["items"]
    assert items[0]["settlement_year"] == Y and items[0]["apartment_id"] == a
    _confirm(client, items)
    assert apt_debt(debts(client, f"{Y + 1}-09-10"), a)["settlement_debt"] == 0.0
    assert preview(client, content)["items"][0]["is_duplicate"] is True
