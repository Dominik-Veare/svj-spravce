"""Roční vypořádání záloh: 314 do nákladů, 324 podle výsledku vyúčtování služeb."""
import pytest

from services.money import round2
from tests.test_finance import Y, apts, expense, pay, reset_finance, set_prescription, settlement
from tests.test_year_transition import accounting, assert_ok, balances


def manual(client, year, debit, credit, amount, month=12):
    r = client.post("/api/accounting/manual", json={"year": year, "date": f"{year}-{month:02d}-15", "description": "ruční",
                                                    "debit_account": debit, "credit_account": credit, "amount": amount})
    assert r.status_code == 200, r.text


def apt_balances(acc):
    return {x["apartment_id"]: x["balance"] for x in acc["apartments_analytical"]}


def costs(acc):
    return {r["code"]: r["closing_balance"] for r in acc["ledger"] if r["code"][0] == "5" and r["closing_balance"]}


def test_supplier_advances_from_repair_fund(client, conn):
    """Jednotný příspěvek: zálohy dodavatelům jdou z fondu oprav, rozdíl proti aplikaci zmizí."""
    reset_finance(conn, f"{Y}-01-01", initial_rf=10000.0, initial_bank=10000.0)
    for apt in apts(conn):
        set_prescription(client, apt["id"], Y, 1000.0)
        for m in range(1, 13):
            pay(client, apt["id"], Y, m, 1000.0)
    expense(client, Y, 3000.0, "area_sqm", category="electricity")
    expense(client, Y, 2000.0, "persons", category="water")
    expense(client, Y, -500.0, "area_sqm", category="electricity")
    acc = accounting(client, Y)
    b = balances(acc)
    assert "314" not in b and "324" not in b and "311" not in b
    assert b["955"] == -(10000 + 48000 - 4500) and costs(acc) == {"502": 4500.0}
    assert acc["checks"]["repair_fund_difference_955_vs_app"] == 0.0 and acc["checks"]["is_zero_profit"]
    assert acc["annex"]["services_summary"]["total_services_cost"] == 4500.0
    assert_ok(acc)
    assert "314" not in balances(accounting(client, Y + 1), opening=True)


def test_running_year_keeps_advances_open(client, conn):
    from datetime import date
    cy = date.today().year
    reset_finance(conn, f"{cy}-01-01")
    expense(client, cy, 3000.0, "area_sqm", category="electricity", month=1)
    assert balances(accounting(client, cy, "to_date"))["314"] == 3000.0
    assert "314" not in balances(accounting(client, cy, "full_year"))


def test_refund_larger_than_advances(client, conn):
    reset_finance(conn, f"{Y}-01-01", initial_rf=10000.0, initial_bank=10000.0)
    expense(client, Y, 1000.0, "repair_fund", category="electricity")
    expense(client, Y, -1800.0, "repair_fund", category="electricity")
    acc = accounting(client, Y)
    assert "314" not in balances(acc) and balances(acc)["955"] == -10800.0
    assert acc["checks"]["is_zero_profit"]
    assert_ok(acc)


def test_received_compensation_does_not_stay_on_314(client, conn):
    reset_finance(conn, f"{Y}-01-01", initial_rf=10000.0, initial_bank=10000.0)
    expense(client, Y, 9000.0, "repair_fund", category="repair_maintenance")
    expense(client, Y, -4000.0, "repair_fund", category="repair_maintenance")
    acc = accounting(client, Y)
    b = balances(acc)
    assert "314" not in b and b["955"] == -5000.0 and b["221"] == 5000.0
    # Kompenzace je příspěvek do fondu, náklad na opravu zůstává v plné výši
    assert costs(acc) == {"511": 9000.0} and acc["checks"]["is_zero_profit"]
    assert_ok(acc)


@pytest.mark.parametrize("credit", ["955", "324"])
def test_manual_clearing_is_not_repeated(client, conn, credit):
    services = credit == "324"
    reset_finance(conn, f"{Y}-01-01", initial_rf=10000.0, initial_bank=10000.0)
    for apt in apts(conn):
        set_prescription(client, apt["id"], Y, 1000.0, 100.0 if services else 0.0)
    expense(client, Y, 3000.0, "equal", category="electricity")
    expected = balances(accounting(client, Y))
    manual(client, Y, "502", "314", 2000.0)
    manual(client, Y, credit, "649", 2000.0)
    acc = accounting(client, Y)
    assert balances(acc) == expected and costs(acc) == {"502": 3000.0}
    assert_ok(acc)


def _services_years(client, conn, years):
    """Byt 1 a 2 platí vše (přeplatek), byt 3 neplatí od července, byt 4 neplatí nic."""
    reset_finance(conn, f"{Y}-01-01", initial_rf=10000.0, initial_bank=90000.0)
    a = [x["id"] for x in apts(conn)]
    for year in years:
        for i, aid in enumerate(a):
            set_prescription(client, aid, year, 700.0, 433.33)
            for m in range(1, (13, 13, 7, 1)[i]):
                pay(client, aid, year, m, 1133.33)
        expense(client, year, 7001.01, "area_sqm", category="electricity")
        expense(client, year, 5000.0, "persons", category="water")
        expense(client, year, 1000.0, "equal", category="services")
    return a


@pytest.mark.parametrize("mode", ["refund", "carry_over"])
def test_owner_advances_match_settlement(client, conn, mode):
    years = (Y, Y + 1, Y + 2)
    _services_years(client, conn, years)
    conn.execute("UPDATE svj_info SET surplus_handling = ?, surplus_resolution_ref = 'x' WHERE id = 1", (mode,))
    conn.commit()
    unpaid_fund, refunds, deficits = {}, 0.0, {}
    for year in years:
        acc = accounting(client, year)
        assert_ok(acc)
        assert acc["checks"]["is_zero_profit"]
        results = {s["apartment_id"]: s for s in settlement(client, year)["settlements"]}
        assert any(s["balance"] > 0 for s in results.values()) and any(s["balance"] < 0 for s in results.values())
        t = acc["annex"]["repair_fund_table"]
        assert round2(t["opening_balance"] + t["prescribed_additions"] - t["used_for_admin_and_repairs"]) == t["closing_balance"]
        surplus = sum(max(s["balance"], 0) for s in results.values())
        refunds = refunds + surplus if mode == "refund" else surplus
        b = balances(acc)
        assert "314" not in b
        assert b["324"] == round2(-refunds)  # na 324 zbývají přesně přeplatky k vrácení / k převodu
        for aid, s in results.items():
            adv = s["advances"]
            unpaid_fund[aid] = unpaid_fund.get(aid, 0) + adv["prescribed_repair_fund_year"] - adv["paid_repair_fund_gross"]
            deficit = max(-s["balance"], 0)
            deficits[aid] = deficits.get(aid, 0) + deficit if mode == "refund" else deficit
            assert apt_balances(acc)[aid] == round2(unpaid_fund[aid] + deficits[aid])


def test_surplus_refund_clears_324(client, conn):
    _services_years(client, conn, (Y,))
    surplus = settlement(client, Y)["summary"]["total_refund"]
    assert surplus > 0
    for apt in apts(conn):
        set_prescription(client, apt["id"], Y + 1, 0.0)
    manual(client, Y + 1, "324", "221", surplus, month=6)
    acc = accounting(client, Y + 1)
    assert "324" not in balances(acc)
    assert_ok(acc)
