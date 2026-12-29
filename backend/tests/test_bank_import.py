"""Import bankovních výpisů – parsování vstupů a obecné párování (bez napevno zadaných osob/částek).

Čerstvá DB z conftest: 4 ukázkové byty (VS 101–104, účty 111222333/0300, 222333444/0800,
333444555/0100, 444555666/2010), předpisy pro roky 2025 a 2026, zahájení 2026-03-10.
"""
import pytest

CSV_HEADER = "Datum provedení;Číslo účtu odesílatele;Kód banky odesílatele;Jméno odesílatele;Částka;Měna;Variabilní symbol;Zpráva pro příjemce"


def csv(*rows):
    return "\n".join([CSV_HEADER, *rows])


def presc(conn, unit, year=2026):
    row = conn.execute("""
        SELECT p.repair_fund + p.advance_electricity + p.advance_water + p.advance_maintenance + p.advance_other AS t
        FROM prescriptions p JOIN apartments a ON a.id = p.apartment_id
        WHERE a.unit_number = ? AND p.year = ? ORDER BY p.id DESC LIMIT 1
    """, (unit, year)).fetchone()
    return float(row["t"])


def apt_id(conn, unit):
    return conn.execute("SELECT id FROM apartments WHERE unit_number = ?", (unit,)).fetchone()["id"]


def preview(client, content, filename="vypis.csv"):
    r = client.post("/api/bank/preview", json={"content": content, "filename": filename})
    assert r.status_code == 200, r.text
    return r.json()


def confirm(client, items):
    r = client.post("/api/bank/confirm", json={"items": items})
    assert r.status_code == 200, r.text
    return r.json()


def money(v):
    return f"{v:.2f}"


# ---------- Vstupní formáty ----------

def test_preview_filename_null_does_not_crash(client, conn):
    content = csv(f"15.03.2026;111222333;0300;PETR SVOBODA;{money(presc(conn, 1))};CZK;;Zaloha")
    r = client.post("/api/bank/preview", json={"content": content, "filename": None})
    assert r.status_code == 200, r.text
    assert r.json()["items"][0]["apartment_id"] == apt_id(conn, 1)


def test_preview_filename_missing_and_empty_content(client):
    r = client.post("/api/bank/preview", json={"content": "", "filename": None})
    assert r.status_code == 400


OWN = "0000001234567899"


def _internal(acc16):
    """Vnitřní formát čísla účtu KB: N16 N14 N15 N12 N7–N11 N13 N1–N6."""
    return "".join(acc16[n - 1] for n in (16, 14, 15, 12, 7, 8, 9, 10, 11, 13, 1, 2, 3, 4, 5, 6))


def _gpc_line(acc, amount, code, vs, bank, date_ddmmyy, name, conv=lambda a: a):
    """Pohyb 075 podle dokumentace KB a Fio (128 znaků)."""
    line = "075" + conv(OWN) + conv(acc.replace("-", "").rjust(16, "0")) + "0" * 13
    line += str(int(round(amount * 100))).rjust(12, "0") + code + vs.rjust(10, "0")
    line += "00" + bank + "0558" + "0" * 10 + "000000" + name.ljust(20)[:20] + "0" + "0203" + date_ddmmyy
    assert len(line) == 128
    return line


def _gpc_header(conv=lambda a: a, date="310326"):
    line = "074" + conv(OWN) + "SVJ".ljust(20) + "280226" + "0" * 14 + "+" + "0" * 14 + "+"
    return line + "0" * 15 + "0" * 15 + "003" + date + " " * 14


def test_gpc_input(client, conn):
    p3 = presc(conn, 3)
    content = "\r\n".join([
        _gpc_header(),
        _gpc_line("999888777", p3, "2", "103", "0100", "200326", "VLASTNIK"),
        "078Zaloha byt",
        _gpc_line("7770227", 1250.0, "1", "", "0100", "210326", "ELEKTRARNA VZOR"),
    ])
    data = preview(client, content, "vypis.gpc")
    assert data["total_items"] == 2
    credit, debit = data["items"]
    assert credit["matched_type"] == "apartment_payment"
    assert credit["apartment_id"] == apt_id(conn, 3)
    assert credit["match_source"] == "vs"
    assert debit["matched_type"] == "supplier_expense"
    assert debit["suggested_category"] == "electricity"
    assert (credit["date"], credit["amount"]) == ("2026-03-20", p3)
    assert credit["counter_account"] == "999888777/0100" and credit["message"] == "VLASTNIK Zaloha byt"
    assert debit["date"] == "2026-03-21" and debit["counter_account"] == "7770227/0100"


def test_csv_input_matches_by_account_and_vs(client, conn):
    content = csv(
        f"15.03.2026;111222333;0300;PETR SVOBODA;{money(presc(conn, 1))};CZK;;Zaloha",
        "16.03.2026;555;0800;NEZNAMY;777.00;CZK;102;Platba",
    )
    items = preview(client, content)["items"]
    assert items[0]["apartment_id"] == apt_id(conn, 1)
    assert items[0]["match_source"] == "account"
    assert items[0]["month"] == 3 and items[0]["year"] == 2026
    # VS je silný identifikátor – byt se přiřadí bez ohledu na částku
    assert items[1]["matched_type"] == "apartment_payment"
    assert items[1]["apartment_id"] == apt_id(conn, 2)
    assert items[1]["matched_rule_id"] is None and items[1]["matched_rule_name"] is None


def test_text_input_kb_plus(client, conn):
    text = (
        "15. 3. 2026\nPETR SVOBODA\n111222333/0300\nZaloha za byt\n+"
        + f"{presc(conn, 1):,.2f}".replace(",", " ").replace(".", ",") + " CZK\n"
    )
    data = preview(client, text, "vlozeny_text_kb.txt")
    assert data["total_items"] == 1
    assert data["items"][0]["apartment_id"] == apt_id(conn, 1)


# ---------- Obecné párování ----------

def test_owner_account_amount_not_matching_prescription_is_income(client, conn):
    items = preview(client, csv("15.03.2026;111222333;0300;PETR SVOBODA;4000.00;CZK;;Vratka"))["items"]
    assert items[0]["matched_type"] == "operational_income"
    assert items[0]["suggested_apartment_id"] == apt_id(conn, 1)


def test_shared_owner_account_split_by_prescription(client, conn):
    conn.execute("UPDATE apartments SET owner_bank_account = '51-123456789/0100' WHERE unit_number IN (2, 4)")
    conn.commit()
    p2, p4 = presc(conn, 2), presc(conn, 4)
    items = preview(client, csv(f"15.03.2026;51-123456789;0100;MAJITEL;{money(p2 + p4)};CZK;;Zalohy"))["items"]
    it = items[0]
    assert it["matched_type"] == "split_payment"
    parts = {p["apartment_id"]: p["amount"] for p in it["split_parts"]}
    assert parts == {apt_id(conn, 2): p2, apt_id(conn, 4): p4}

    # Platba jen za jeden byt ze sdíleného účtu → jeden byt (podle textu „byt 4“)
    items = preview(client, csv(f"15.03.2026;51-123456789;0100;MAJITEL;{money(p4)};CZK;;za byt 4"))["items"]
    if abs(p2 - p4) < 0.01:
        pytest.skip("stejné předpisy")
    assert items[0]["matched_type"] == "apartment_payment"
    assert items[0]["apartment_id"] == apt_id(conn, 4)


def test_unknown_credit_with_prescription_amount_asks_for_apartment(client, conn):
    items = preview(client, csv(f"15.03.2026;;;NEKDO;{money(presc(conn, 3))};CZK;;Platba"))["items"]
    assert items[0]["matched_type"] == "apartment_payment"
    assert items[0]["apartment_id"] is None


def test_supplier_electricity_and_water_from_settings(client, conn):
    conn.execute("""UPDATE svj_info SET supplier_electricity_account = '1111/0300', supplier_electricity_name = 'Elektro Novak s.r.o.',
                    supplier_water_account = '2222/0600', supplier_water_name = 'Vodarna Horni Dolni a.s.', bank_monthly_fee = 55""")
    conn.commit()
    items = preview(client, csv(
        "16.03.2026;1111;0300;X;-1000.00;CZK;;Zaloha",
        "16.03.2026;2222;0600;Y;-400.00;CZK;;Zaloha",
        "17.03.2026;;;ELEKTRO NOVAK;-300.00;CZK;;doplatek",
        "31.03.2026;;;;-55.00;CZK;;",
        "31.03.2026;;;;-120.00;CZK;;nakup naradi",
    ))["items"]
    assert [i["suggested_category"] for i in items] == ["electricity", "water", "electricity", "bank_fee", "material"]
    assert items[0]["supplier"] == "Elektro Novak s.r.o."
    assert items[1]["supplier"] == "Vodarna Horni Dolni a.s."


def test_chairman_reimbursement(client, conn):
    conn.execute("""INSERT INTO expenses (year, date, category, category_name, supplier, description, amount, payer, chairman_reimbursed)
                    VALUES (2026, '2026-03-01', 'material', 'Materiál', 'OBI', 'Žárovky', 333.0, 'chairman', 0)""")
    conn.commit()
    items = preview(client, csv("20.03.2026;;;PREDSEDA;-333.00;CZK;;proplaceni"))["items"]
    assert items[0]["matched_type"] == "chairman_reimbursement"


# ---------- Počáteční vklad a rok zahájení ----------

def test_initial_deposit_by_default_text_rule(client, conn):
    items = preview(client, csv("10.03.2026;;;JAN NOVAK;1234.56;CZK;;1. vklad při založení účtu"))["items"]
    it = items[0]
    assert it["matched_type"] == "initial_deposit"
    assert it["matched_rule_name"] == "1. vklad při založení účtu"
    res = confirm(client, items)
    assert res["imported_payments"] == 1
    svj = conn.execute("SELECT initial_bank_balance FROM svj_info").fetchone()
    assert svj["initial_bank_balance"] == pytest.approx(1234.56)


def test_initial_deposit_duplicate_when_already_booked(client, conn):
    conn.execute("UPDATE svj_info SET initial_bank_balance = 999")
    conn.execute("""INSERT INTO expenses (year, date, category, category_name, description, amount)
                    VALUES (2026, '2026-03-12', 'other', 'x', 'x', 1)""")
    conn.commit()
    items = preview(client, csv("10.03.2026;;;JAN NOVAK;999.00;CZK;;1. vklad"))["items"]
    assert items[0]["matched_type"] == "initial_deposit"
    assert items[0]["is_duplicate"] is True and items[0]["selected"] is False


def test_start_year_other_than_2026(client, conn):
    conn.execute("UPDATE svj_info SET operations_start_date = '2027-05-03', operations_start_month = 5")
    conn.commit()
    p1 = presc(conn, 1)  # pro rok 2027 předpis není → použije se poslední starší (2026)
    content = csv(
        "03.05.2027;;;JAN NOVAK;500.00;CZK;;vklad",  # obecné „vklad“ v měsíci zahájení
        f"10.05.2027;111222333;0300;PETR SVOBODA;{money(p1)};CZK;;Zaloha",
    )
    data = preview(client, content)
    items = data["items"]
    assert items[0]["matched_type"] == "initial_deposit"
    assert items[1]["apartment_id"] == apt_id(conn, 1)
    assert items[1]["year"] == 2027 and items[1]["month"] == 5
    confirm(client, items)
    row = conn.execute("SELECT year, month FROM payments").fetchone()
    assert (row["year"], row["month"]) == (2027, 5)

    # „vklad“ mimo měsíc zahájení už počáteční vklad není
    items = preview(client, csv("03.06.2027;;;JAN NOVAK;500.00;CZK;;vklad"))["items"]
    assert items[0]["matched_type"] == "operational_income"


# ---------- Duplicity ----------

def test_reimport_marks_everything_duplicate(client, conn):
    conn.execute("UPDATE apartments SET owner_bank_account = '51-123456789/0100' WHERE unit_number IN (2, 4)")
    conn.commit()
    p1, p2, p4 = presc(conn, 1), presc(conn, 2), presc(conn, 4)
    content = csv(
        f"15.03.2026;111222333;0300;PETR SVOBODA;{money(p1)};CZK;;Zaloha",
        f"15.03.2026;51-123456789;0100;MAJITEL;{money(p2 + p4)};CZK;;Zalohy 2 byty",
        "16.03.2026;7770227;0100;CEZ;-1250.00;CZK;;Zaloha elektrina",
        "17.03.2026;333;0100;NEKDO;150.00;CZK;;vratka",
    )
    first = preview(client, content)
    assert first["duplicates_count"] == 0
    res = confirm(client, first["items"])
    assert res["imported_payments"] == 3  # 1 + 2 části
    assert res["imported_expenses"] == 2

    second = preview(client, content)
    assert second["duplicates_count"] == 4
    assert all(i["is_duplicate"] and not i["selected"] for i in second["items"])
    split = second["items"][1]
    assert split["matched_type"] == "split_payment"
    assert {p["month"] for p in split["split_parts"]} == {3}

    # Potvrzení duplicit (i kdyby je uživatel zaškrtl) nic nezdvojí
    for i in second["items"]:
        i["selected"] = True
    res = confirm(client, second["items"])
    assert res["imported_payments"] == 0 and res["imported_expenses"] == 0
    assert conn.execute("SELECT COUNT(*) AS c FROM payments").fetchone()["c"] == 3


def test_next_month_allocated_for_second_payment(client, conn):
    p1 = presc(conn, 1)
    content = csv(
        f"05.03.2026;111222333;0300;PETR SVOBODA;{money(p1)};CZK;;Zaloha",
        f"25.03.2026;111222333;0300;PETR SVOBODA;{money(p1)};CZK;;Zaloha",
    )
    items = preview(client, content)["items"]
    assert [i["month"] for i in items] == [3, 4]


def test_shared_account_without_prescriptions_splits_equally_and_sets_prescriptions(client, conn):
    conn.execute("UPDATE apartments SET owner_bank_account = '51-123456789/0100' WHERE unit_number IN (2, 4)")
    conn.execute("UPDATE prescriptions SET repair_fund = 0, advance_electricity = 0, advance_water = 0, advance_maintenance = 0, advance_other = 0")
    conn.commit()
    items = preview(client, csv("15.03.2026;51-123456789;0100;MAJITEL;5000.00;CZK;;Zalohy"))["items"]
    assert items[0]["matched_type"] == "split_payment"
    assert [p["amount"] for p in items[0]["split_parts"]] == [2500.0, 2500.0]
    confirm(client, items)
    # Nulové předpisy se nastaví podle zaúčtovaných plateb (funguje i s valid_from_month)
    rows = conn.execute("""SELECT a.unit_number, p.repair_fund FROM prescriptions p JOIN apartments a ON a.id = p.apartment_id
                           WHERE p.year = 2026 AND a.unit_number IN (2, 4)""").fetchall()
    assert {r["unit_number"]: r["repair_fund"] for r in rows} == {2: 2500.0, 4: 2500.0}


# ---------- GPC: vnitřní formát účtů KB, storno, chybějící datum ----------
def test_gpc_internal_account_format_of_kb():
    from bank_parser import parse_abo_gpc
    acc = "0000191107340237"  # 19-1107340237 (obě části splňují kontrolu mod 11)
    for conv in (lambda a: a, _internal):
        txs = parse_abo_gpc("\n".join([_gpc_header(conv), _gpc_line(acc, 52.01, "2", "1", "8100", "270326", "ADAMOVSKE", conv)]))
        assert [(t["counter_account"], t["amount"], t["variable_symbol"], t["date"]) for t in txs] == [
            ("19-1107340237/8100", 52.01, "1", "2026-03-27")]


def test_gpc_sample_from_kb_documentation():
    """Vzorový soubor z dokumentace KB (Klientský formát ABO)."""
    from bank_parser import parse_abo_gpc
    line = ("0757258226710500005723411073000000012270000000010000000052012000000000105810005580000000"
            "001000000ADAMOVSKE STROJIRNY 01501271201")
    t = parse_abo_gpc(line + "\n078Platba za elektrinu")[0]
    assert (t["amount"], t["is_credit"], t["variable_symbol"], t["date"]) == (52.01, True, "1", "2001-12-27")
    assert t["counter_account"] == "1107340237/8100"
    assert t["message"] == "ADAMOVSKE STROJIRNY Platba za elektrinu"


def test_gpc_reversal_and_date_fallback():
    from bank_parser import parse_abo_gpc
    txs = parse_abo_gpc("\n".join([
        _gpc_header(), _gpc_line("7770227", 100, "4", "", "0100", "000000", "CEZ"),
        _gpc_line("7770227", 100, "5", "", "0100", "000000", "CEZ")]))
    assert [t["is_credit"] for t in txs] == [True, False]
    assert all(t["date"] == "2026-03-31" and t["message"].startswith("STORNO") for t in txs)


# ---------- Stejné platby z jednoho dne ----------
def _confirm(client, items):
    r = client.post("/api/bank/confirm", json={"items": items})
    assert r.status_code == 200, r.text
    return r.json()


def test_identical_payments_same_day_are_both_booked(client, conn):
    row = f"15.03.2026;111222333;0300;PETR SVOBODA;{money(presc(conn, 1))};CZK;;Zaloha"
    fee = "16.03.2026;555;0800;Zednik;-500,00;CZK;;Oprava"
    one, two = csv(row, fee), csv(row, row, fee, fee)
    count = lambda t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    p0, e0 = count("payments"), count("expenses")
    res = _confirm(client, preview(client, one)["items"])
    assert (res["imported_payments"], res["imported_expenses"]) == (1, 1)
    # Druhý výpis: první z dvojice už v databázi je, druhá se musí zaúčtovat
    items = preview(client, two)["items"]
    assert sorted(i["is_duplicate"] for i in items) == [False, False, True, True]
    res = _confirm(client, items)
    assert (res["imported_payments"], res["imported_expenses"], res["skipped_duplicates"]) == (1, 1, 0)
    assert (count("payments") - p0, count("expenses") - e0) == (2, 2)
    # Třetí import téhož výpisu už nic nepřidá, ani když uživatel duplicity ručně zaškrtne
    items = preview(client, two)["items"]
    assert all(i["is_duplicate"] for i in items)
    res = _confirm(client, [{**i, "selected": True} for i in items])
    assert res["skipped_duplicates"] == 4 and (count("payments") - p0, count("expenses") - e0) == (2, 2)


def test_import_does_not_change_prescriptions_in_new_year(client, conn):
    before = [tuple(r) for r in conn.execute("SELECT * FROM prescriptions").fetchall()]
    items = preview(client, csv("15.01.2027;111222333;0300;PETR SVOBODA;4500,00;CZK;101;Ctvrtleti"))["items"]
    items[0].update(matched_type="apartment_payment", apartment_id=apt_id(conn, 1), selected=True)
    _confirm(client, items)
    assert [tuple(r) for r in conn.execute("SELECT * FROM prescriptions").fetchall()] == before
    rows = {p["unit_number"]: p for p in client.get("/api/prescriptions/2027").json()}
    assert rows[1]["total_monthly"] == presc(conn, 1) and rows[1]["carried_from_year"] == 2026


def test_import_default_allocation_keys(client, conn):
    from services.bank_rules import CATEGORY_NAMES, default_allocation_key
    keys = {c: default_allocation_key(c) for c in CATEGORY_NAMES}
    assert keys.pop("water") == "persons" and keys.pop("electricity") == "area_sqm"
    assert set(keys.values()) == {"repair_fund"}


def test_own_account_is_not_counterparty(client, conn):
    conn.execute("UPDATE svj_info SET bank_account = '19-1107340237/0100' WHERE id = 1")
    conn.commit()
    content = "Datum;Částka;Informace;Reference\n15.03.2026;100,00;19-1107340237/0100;7770227/0100\n"
    assert preview(client, content)["items"][0]["counter_account"] == "7770227/0100"
