"""QR Platba (SPAYD, IBAN) a evidence doručení vyúčtování."""
import pytest

from services.qr import QrPaymentError, build_spayd, czech_account_to_iban, iban_is_valid, qr_svg

Y = 2032  # libovolný rok


# ------------------------------------------------------------------
# IBAN / SPAYD
# ------------------------------------------------------------------
@pytest.mark.parametrize("account, iban", [
    ("19-2000145399/0800", "CZ6508000000192000145399"),   # příklad ČNB / ČS
    ("178124-4159/0710", "CZ6907101781240000004159"),     # příklad ČNB
    ("2000145399/0100", "CZ2201000000002000145399"),
    (" 19 - 2000145399 / 0800 ", "CZ6508000000192000145399"),
    ("CZ65 0800 0000 1920 0014 5399", "CZ6508000000192000145399"),  # hotový IBAN
])
def test_czech_account_to_iban(account, iban):
    assert czech_account_to_iban(account) == iban
    assert iban_is_valid(iban)


@pytest.mark.parametrize("account", [
    "", "abc", "12345/080", "19-2000145398/0800",          # překlep → mod 11
    "CZ6608000000192000145399",                              # špatný kontrolní součet IBAN
    "0/0100",
])
def test_invalid_accounts(account):
    with pytest.raises(QrPaymentError):
        czech_account_to_iban(account)


def test_build_spayd_format():
    p = build_spayd("19-2000145399/0800", 1234.5, vs="103", message="Příspěvek byt 3 06/2026*",
                    recipient="SVJ Dům", due_date="2026-08-30")
    assert p["spayd"] == ("SPD*1.0*ACC:CZ6508000000192000145399*AM:1234.50*CC:CZK*X-VS:103"
                          "*MSG:Prispevek byt 3 06/2026*RN:SVJ Dum*DT:20260830")


@pytest.mark.parametrize("amount", [0, -5, "x"])
def test_build_spayd_bad_amount(amount):
    with pytest.raises(QrPaymentError):
        build_spayd("19-2000145399/0800", amount)


def test_build_spayd_bad_vs():
    with pytest.raises(QrPaymentError):
        build_spayd("19-2000145399/0800", 100, vs="12345678901")


def test_qr_svg_is_svg():
    svg = qr_svg("SPD*1.0*ACC:CZ6508000000192000145399*AM:1.00*CC:CZK")
    assert svg.startswith("<svg") and "viewBox" in svg and "#fff" in svg


# ------------------------------------------------------------------
# Pomocné funkce pro API testy
# ------------------------------------------------------------------
def setup_house(conn, account="19-2000145399/0800"):
    """SVJ s účtem, hospodaření od 1. 1. Y, jeden testovací byt (VS 777) s předpisem."""
    for t in ("payments", "expenses", "prescriptions", "payment_ignored_months", "settlement_deliveries"):
        conn.execute(f"DELETE FROM {t}")
    conn.execute("""UPDATE svj_info SET bank_account = ?, name = 'SVJ Testovací', operations_start_date = ?,
                    operations_start_month = NULL, surplus_handling = 'refund' WHERE id = 1""",
                 (account, f"{Y}-01-01"))
    cur = conn.execute("""INSERT INTO apartments (unit_number, designation, area_sqm, persons_count, owner_name,
                          owner_email, variable_symbol) VALUES (99, 'Test', 50, 1, 'Test Vlastník', 't@example.cz', '777')""")
    apt_id = cur.lastrowid
    conn.execute("""INSERT INTO prescriptions (apartment_id, year, repair_fund, advance_water, valid_from_month)
                    VALUES (?, ?, 1000, 500, 1)""", (apt_id, Y))
    conn.execute("""INSERT INTO prescriptions (apartment_id, year, repair_fund, advance_water, valid_from_month)
                    VALUES (?, ?, 1200, 500, 7)""", (apt_id, Y))
    conn.commit()
    return apt_id


# ------------------------------------------------------------------
# QR endpointy
# ------------------------------------------------------------------
def test_qr_prescription_uses_valid_prescription(client, conn):
    apt_id = setup_house(conn)
    r = client.get(f"/api/qr/prescription/{apt_id}/{Y}/6")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["amount"] == 1500.0
    assert d["vs"] == "777"
    assert d["iban"] == "CZ6508000000192000145399"
    assert f"MSG:Prispevek byt 99 06/{Y}" in d["spayd"]
    assert d["svg"].startswith("<svg")

    r = client.get(f"/api/qr/prescription/{apt_id}/{Y}/7")
    assert r.json()["amount"] == 1700.0

    r = client.get(f"/api/qr/prescription/{apt_id}/{Y}/7?format=svg")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/svg+xml")


def test_qr_prescription_errors(client, conn):
    apt_id = setup_house(conn)
    assert client.get(f"/api/qr/prescription/{apt_id}/{Y}/13").status_code == 400
    assert client.get(f"/api/qr/prescription/999999/{Y}/1").status_code == 404
    r = client.get(f"/api/qr/prescription/{apt_id}/{Y - 1}/5")  # před zahájením hospodaření
    assert r.status_code == 400
    conn.execute("INSERT INTO payment_ignored_months (apartment_id, year, month) VALUES (?, ?, 3)", (apt_id, Y))
    conn.commit()
    r = client.get(f"/api/qr/prescription/{apt_id}/{Y}/3")
    assert r.status_code == 400 and "ignorovaný" in r.json()["detail"]


@pytest.mark.parametrize("account, fragment", [("", "není vyplněný"), ("124/0800", "neplatný")])
def test_qr_missing_or_invalid_svj_account(client, conn, account, fragment):
    apt_id = setup_house(conn, account=account)
    r = client.get(f"/api/qr/payment?apartment_id={apt_id}&amount=100")
    assert r.status_code == 400
    assert fragment in r.json()["detail"]


def test_qr_custom_payment(client, conn):
    apt_id = setup_house(conn)
    r = client.get(f"/api/qr/payment?apartment_id={apt_id}&amount=250.5&message=Doplatek")
    assert r.status_code == 200, r.text
    assert "AM:250.50" in r.json()["spayd"] and "MSG:Doplatek" in r.json()["spayd"]
    assert client.get(f"/api/qr/payment?apartment_id={apt_id}&amount=0").status_code == 400


def test_qr_settlement_deficit_only(client, conn):
    apt_id = setup_house(conn)
    # Bez plateb a s nákladem → nedoplatek všech bytů
    conn.execute("""INSERT INTO expenses (year, date, category, category_name, description, amount, payer,
                    chairman_reimbursed, allocation_key) VALUES (?, ?, 'services', 'services', 'x', 100000, 'svj_bank', 1, 'area_sqm')""",
                 (Y, f"{Y}-03-01"))
    conn.commit()
    s = client.get(f"/api/settlement/{Y}").json()
    mine = next(x for x in s["settlements"] if x["apartment_id"] == apt_id)
    assert mine["result_status"] == "deficit"
    r = client.get(f"/api/qr/settlement/{Y}/{apt_id}")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["amount"] == round(-mine["balance"], 2)
    assert f"DT:{Y + 1}0830" in d["spayd"]  # výchozí lhůta 30. 8. následujícího roku

    conn.execute("DELETE FROM expenses")
    conn.commit()
    assert client.get(f"/api/qr/settlement/{Y}/{apt_id}").status_code == 400


# ------------------------------------------------------------------
# Doručení vyúčtování
# ------------------------------------------------------------------
def test_delivery_crud_and_settlement_due_date(client, conn):
    apt_id = setup_house(conn)
    ov = client.get(f"/api/settlement-deliveries/{Y}").json()
    assert ov["delivered"] == 0 and ov["total"] >= 1

    r = client.post("/api/settlement-deliveries", json={
        "apartment_id": apt_id, "year": Y, "delivered_date": f"{Y + 1}-02-10", "method": "email", "note": "pdf"})
    assert r.status_code == 200, r.text
    rec = r.json()
    # opakovaný zápis = přepis (jeden záznam na byt a rok)
    r = client.post("/api/settlement-deliveries", json={
        "apartment_id": apt_id, "year": Y, "delivered_date": f"{Y + 1}-02-15", "method": "posta"})
    assert r.json()["id"] == rec["id"] and r.json()["method"] == "posta"

    ov = client.get(f"/api/settlement-deliveries/{Y}").json()
    assert ov["delivered"] == 1

    s = client.get(f"/api/settlement/{Y}").json()
    mine = next(x for x in s["settlements"] if x["apartment_id"] == apt_id)
    others = [x for x in s["settlements"] if x["apartment_id"] != apt_id]
    assert mine["due_date_source"] == "delivered"
    assert mine["delivery"]["delivered_date"] == f"{Y + 1}-02-15"
    assert s["deliveries_summary"]["delivered"] == 1
    # lhůta 4 měsíce od doručení (jen u přeplatku / nedoplatku je vyplněná)
    if mine["refund_due_date"]:
        assert mine["refund_due_date"] == f"{Y + 1}-06-15"
    for o in others:
        assert o["due_date_source"] == "default"
        if o["refund_due_date"]:
            assert o["refund_due_date"] == f"{Y + 1}-08-30"

    r = client.put(f"/api/settlement-deliveries/{rec['id']}", json={"delivered_date": f"{Y + 1}-03-01", "method": "osobne"})
    assert r.status_code == 200 and r.json()["delivered_date"] == f"{Y + 1}-03-01"

    assert client.post("/api/settlement-deliveries", json={
        "apartment_id": apt_id, "year": Y, "delivered_date": "1. 3.", "method": "osobne"}).status_code == 400
    assert client.post("/api/settlement-deliveries", json={
        "apartment_id": apt_id, "year": Y, "delivered_date": f"{Y}-03-01", "method": "holub"}).status_code == 400

    assert client.delete(f"/api/settlement-deliveries/{rec['id']}").status_code == 200
    assert client.delete(f"/api/settlement-deliveries/{rec['id']}").status_code == 404


def test_delivery_due_date_for_deficit(client, conn):
    apt_id = setup_house(conn)
    conn.execute("""INSERT INTO expenses (year, date, category, category_name, description, amount, payer,
                    chairman_reimbursed, allocation_key) VALUES (?, ?, 'services', 'services', 'x', 100000, 'svj_bank', 1, 'area_sqm')""",
                 (Y, f"{Y}-03-01"))
    conn.commit()
    client.post("/api/settlement-deliveries", json={
        "apartment_id": apt_id, "year": Y, "delivered_date": f"{Y + 1}-01-31", "method": "datova_schranka"})
    s = client.get(f"/api/settlement/{Y}").json()
    mine = next(x for x in s["settlements"] if x["apartment_id"] == apt_id)
    assert mine["refund_due_date"] == f"{Y + 1}-05-31"
    qr = client.get(f"/api/qr/settlement/{Y}/{apt_id}").json()
    assert f"DT:{Y + 1}0531" in qr["spayd"]


def test_backup_includes_deliveries_and_old_backup_restores(client, conn):
    apt_id = setup_house(conn)
    client.post("/api/settlement-deliveries", json={
        "apartment_id": apt_id, "year": Y, "delivered_date": f"{Y + 1}-02-10", "method": "email"})
    backup = client.get("/api/backup/export").json()
    assert len(backup["settlement_deliveries"]) == 1

    # Obnova úplné zálohy
    conn.execute("DELETE FROM settlement_deliveries")
    conn.commit()
    r = client.post("/api/backup/import", json=backup)
    assert r.status_code == 200, r.text
    assert conn.execute("SELECT COUNT(*) FROM settlement_deliveries").fetchone()[0] == 1

    # Stará záloha bez tabulky → obnova projde, evidence doručení zůstane
    old = {k: v for k, v in backup.items() if k != "settlement_deliveries"}
    r = client.post("/api/backup/import", json=old)
    assert r.status_code == 200, r.text
    assert conn.execute("SELECT COUNT(*) FROM settlement_deliveries").fetchone()[0] == 1
