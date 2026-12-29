"""Převody mezi účtem SVJ a předsedou: proplacení, přeplatek proplacení a jeho vratka.

Předseda z demo dat je „Jan Novák (Předseda)“; jeho účet 19-777/0100 patří zároveň bytům 1 a 2."""
import pytest

from services.accounting import build_accounting_data
from services.balances import bank_balance, repair_fund_balance
from services.chairman import linked_entries, name_in_text, open_balance
from tests.test_bank_import import confirm, csv, preview

ACC = "19-777"


@pytest.fixture(autouse=True)
def structure(conn):
    conn.execute("DELETE FROM payments")
    conn.execute("DELETE FROM expenses")
    conn.execute("DELETE FROM bank_match_rules")
    conn.execute("UPDATE apartments SET owner_bank_account = ? WHERE unit_number IN (1, 2)", (ACC + "/0100",))
    conn.execute("""INSERT INTO bank_match_rules (name, priority, match_direction, match_account, action, split_json)
                    SELECT 'Sloučená', 50, 'credit', ?, 'owner_payment',
                           '[' || GROUP_CONCAT('{"apartment_id": ' || id || '}') || ']'
                    FROM apartments WHERE unit_number IN (1, 2)""", (ACC + "/0100",))
    conn.commit()


def row(date, amount, msg="", name="JAN NOVÁK"):
    return f"{date};{ACC};0100;{name};{amount:.2f};CZK;;{msg}"


def snapshot(conn):
    books = build_accounting_data(conn, 2026)
    return {"bank": bank_balance(conn, 2026), "fund": repair_fund_balance(conn, 2026),
            "325": next(r["closing_balance"] for r in books["ledger"] if r["code"] == "325")}


def one(conn, sql, *p):
    return dict(conn.execute(sql, p).fetchone())


def test_name_matching():
    assert name_in_text("Mgr. Jan Novák", "NOVÁK JAN - materiál")
    assert not name_in_text("Mgr. Jan Novák", "JANA NOVÁKOVÁ")
    assert not name_in_text("Novák", "NOVÁK")


def test_overpaid_reimbursement_and_its_return(client, conn):
    before = snapshot(conn)
    p = preview(client, csv(row("15.09.2026", -2400, "materiál")))
    assert p["items"][0]["matched_type"] == "chairman_reimbursement"
    confirm(client, p["items"])
    exp = one(conn, "SELECT * FROM expenses")
    assert (exp["payer"], exp["chairman_reimbursed"], exp["reimbursement_date"]) == ("chairman", 1, "2026-09-15")
    assert one(conn, "SELECT chairman_bank_account AS a FROM svj_info")["a"].endswith("777/0100")

    # Vratka se nesmí rozdělit na příspěvky bytů, i když existuje pravidlo na tento účet
    p = preview(client, csv(row("20.09.2026", 1200, "vracím")))
    item = p["items"][0]
    assert item["matched_type"] == "chairman_return" and not item["split_parts"]
    assert exp["id"] in [e["id"] for e in p["chairman_expenses"]]
    item["return_expense_id"] = exp["id"]
    assert confirm(client, p["items"])["imported_returns"] == 1

    after = snapshot(conn)
    assert conn.execute("SELECT COUNT(*) FROM payments").fetchone()[0] == 0
    assert one(conn, "SELECT amount FROM expenses")["amount"] == 1200
    assert after["bank"] == round(before["bank"] - 1200, 2)
    assert after["fund"] == round(before["fund"] - 1200, 2)
    assert after["325"] == before["325"]
    assert open_balance(conn) == 0

    # Opakovaný import téhož výpisu nic nepřidá
    p = preview(client, csv(row("15.09.2026", -2400, "materiál"), row("20.09.2026", 1200, "vracím")))
    assert [i["is_duplicate"] for i in p["items"]] == [True, True]
    for i in p["items"]:
        i["selected"] = True
        i["is_duplicate"] = False
    assert confirm(client, p["items"])["skipped_duplicates"] == 2
    assert snapshot(conn) == after


def test_regular_contribution_from_chairman_stays_contribution(client, conn):
    from tests.test_bank_import import presc
    total = presc(conn, 1) + presc(conn, 2)
    p = preview(client, csv(row("20.09.2026", total)))
    assert p["items"][0]["matched_type"] == "split_payment"


def test_correct_already_imported_records(client, conn):
    """Náklad zapsaný z účtu SVJ v plné výši se opraví z obrazovky Výdaje."""
    conn.execute("""INSERT INTO expenses (year, date, category, category_name, description, amount, payer, chairman_reimbursed, allocation_key)
                    VALUES (2026, '2026-09-15', 'repair_maintenance', 'Opravy', 'Odchozí úhrada', 2400, 'svj_bank', 1, 'repair_fund')""")
    conn.commit()
    eid = one(conn, "SELECT id FROM expenses")["id"]
    before = snapshot(conn)
    r = client.post(f"/api/expenses/{eid}/overpayment", json={"actual_cost": 1200, "transferred": 2400})
    assert r.status_code == 200, r.text
    mid = snapshot(conn)
    assert mid["bank"] == before["bank"] and mid["fund"] == before["fund"] + 1200 and mid["325"] == -1200
    listed = client.get("/api/expenses?year=2026").json()
    assert listed["summary"]["chairman_overpaid"] == 1200 and listed["expenses"][0]["overpaid"] == 1200
    assert any(a["id"] == "chairman-overpaid" for a in client.get("/api/alerts").json()["alerts"])

    # Import vratky ji sám přiřadí k čekajícímu přeplatku
    p = preview(client, csv(row("18.09.2026", 1200)))
    assert p["items"][0]["return_expense_id"] == eid
    confirm(client, p["items"])
    assert open_balance(conn) == 0 and snapshot(conn)["bank"] == before["bank"] + 1200
    assert linked_entries(conn)[eid] == {"overpaid": 1200, "returned": 1200}


def test_return_recorded_first_is_linked_later(client, conn):
    p = preview(client, csv(row("15.09.2026", -2400), row("20.09.2026", 1200)))
    confirm(client, p["items"])
    assert open_balance(conn) == -1200
    bank = snapshot(conn)["bank"]
    eid = one(conn, "SELECT id FROM expenses")["id"]
    body = {"actual_cost": 1200, "transferred": 2400, "returned_date": "2026-09-19"}
    assert client.post(f"/api/expenses/{eid}/overpayment", json=body).status_code == 200
    assert open_balance(conn) == 0 and snapshot(conn)["bank"] == bank


def test_transfer_higher_than_waiting_expense(client, conn):
    conn.execute("""INSERT INTO expenses (year, date, category, category_name, description, amount, payer, chairman_reimbursed, allocation_key)
                    VALUES (2026, '2026-09-10', 'material', 'Materiál', 'Spotřební materiál', 1200, 'chairman', 0, 'repair_fund')""")
    conn.commit()
    eid = one(conn, "SELECT id FROM expenses")["id"]
    p = preview(client, csv(row("15.09.2026", -2400)))
    p["items"][0]["reimburse_expense_id"] = eid
    confirm(client, p["items"])
    assert open_balance(conn) == 1200
    assert conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0] == 1
    assert preview(client, csv(row("15.09.2026", -2400)))["items"][0]["is_duplicate"]
    # Nižší převod než výdaj se odmítne a nic se nezapíše
    conn.execute("UPDATE expenses SET chairman_reimbursed = 0")
    conn.execute("DELETE FROM accounting_manual_entries")
    conn.commit()
    p = preview(client, csv(row("16.09.2026", -500)))
    p["items"][0]["reimburse_expense_id"] = eid
    assert client.post("/api/bank/confirm", json={"items": p["items"]}).status_code == 400
    assert one(conn, "SELECT chairman_reimbursed AS r FROM expenses")["r"] == 0


def test_mark_via_chairman_keeps_balances(client, conn):
    for d, a in (("JAN NOVÁK - dlažba", 1500), ("Odchozí úhrada", 700)):
        conn.execute("""INSERT INTO expenses (year, date, category, category_name, description, amount, payer, chairman_reimbursed, allocation_key)
                        VALUES (2026, '2026-05-15', 'repair_maintenance', 'Opravy', ?, ?, 'svj_bank', 1, 'repair_fund')""", (d, a))
    conn.commit()
    before = snapshot(conn)
    rows = client.get("/api/expenses?year=2026").json()["expenses"]
    assert {r["description"]: r["names_chairman"] for r in rows} == {"JAN NOVÁK - dlažba": True, "Odchozí úhrada": False}
    r = client.post("/api/expenses/mark-via-chairman", json={"ids": [r["id"] for r in rows]})
    assert r.json()["changed"] == 2
    assert snapshot(conn) == before
    p = preview(client, csv(row("15.05.2026", -1500, "dlažba")))
    assert p["items"][0]["is_duplicate"]


def test_validation_and_delete(client, conn):
    conn.execute("""INSERT INTO expenses (year, date, category, category_name, description, amount, payer, chairman_reimbursed, allocation_key)
                    VALUES (2026, '2026-09-15', 'material', 'M', 'X', 2400, 'svj_bank', 1, 'repair_fund')""")
    conn.commit()
    eid = one(conn, "SELECT id FROM expenses")["id"]
    url = f"/api/expenses/{eid}/overpayment"
    for body in ({"actual_cost": 0, "transferred": 2400}, {"actual_cost": 2500, "transferred": 2400},
                 {"actual_cost": 1200, "transferred": 2400, "returned_date": "nesmysl"}):
        assert client.post(url, json=body).status_code == 400
    assert one(conn, "SELECT amount, payer FROM expenses") == {"amount": 2400, "payer": "svj_bank"}
    client.post(url, json={"actual_cost": 1200, "transferred": 2400, "returned_date": "2026-09-20"})
    client.delete(f"/api/expenses/{eid}")
    assert [r["kind"] for r in conn.execute("SELECT kind FROM accounting_manual_entries")] == ["chairman_return"]


def test_rules_for_chairman(client, conn):
    conn.execute("DELETE FROM bank_match_rules")
    conn.commit()
    for action in ("chairman_return", "chairman_reimbursement"):
        r = client.post("/api/bank/rules", json={"name": action, "match_account": "555666/0100", "action": action})
        assert r.status_code == 200, r.text
    p = preview(client, csv("01.09.2026;555666;0100;EVA;300.00;CZK;;x", "02.09.2026;555666;0100;EVA;-300.00;CZK;;x"))
    assert [i["matched_type"] for i in p["items"]] == ["chairman_return", "chairman_reimbursement"]
