"""Pravidla párování bankovních pohybů – CRUD, vyhodnocení, vytvoření z transakce, migrace, záloha."""
import pytest

from services.bank_rules import derive_default_rules
from tests.test_bank_import import apt_id, confirm, csv, money, presc, preview


def _rule(client, **kw):
    r = client.post("/api/bank/rules", json=kw)
    assert r.status_code == 200, r.text
    return r.json()


def test_default_rules_on_fresh_db(client):
    rules = client.get("/api/bank/rules").json()
    assert [r["action"] for r in rules] == ["initial_deposit"]
    assert "1. vklad" in rules[0]["match_text"]


def test_crud(client, conn):
    a2 = apt_id(conn, 2)
    rule = _rule(client, name="Test", priority=5, match_account="000051-0123456789/0100", action="owner_payment",
                 split_json=[{"apartment_id": a2}])
    assert rule["match_account"] == "51-123456789/0100"  # normalizace
    assert rule["split_json"] == [{"apartment_id": a2}]
    assert rule["active"] is True

    upd = client.put(f"/api/bank/rules/{rule['id']}", json={**rule, "name": "Upraveno", "active": False})
    assert upd.status_code == 200 and upd.json()["name"] == "Upraveno" and upd.json()["active"] is False

    assert client.delete(f"/api/bank/rules/{rule['id']}").status_code == 200
    assert client.delete(f"/api/bank/rules/{rule['id']}").status_code == 404
    assert client.put("/api/bank/rules/9999", json={**rule}).status_code == 404


@pytest.mark.parametrize("payload", [
    {"name": "Bez podmínky", "action": "ignore"},
    {"name": "Bez bytů", "action": "owner_payment", "match_text": "x"},
    {"name": "Špatná akce", "action": "foo", "match_text": "x"},
    {"name": "Špatná kategorie", "action": "expense", "match_text": "x", "expense_category": "nesmysl"},
    {"name": "", "action": "ignore", "match_text": "x"},
])
def test_validation(client, payload):
    assert client.post("/api/bank/rules", json=payload).status_code == 422


def test_unknown_apartment_rejected(client):
    r = client.post("/api/bank/rules", json={"name": "X", "action": "owner_payment", "match_text": "x",
                                             "split_json": [{"apartment_id": 999}]})
    assert r.status_code == 400


def test_rule_split_two_apartments_by_prescription(client, conn):
    a2, a4 = apt_id(conn, 2), apt_id(conn, 4)
    p2, p4 = presc(conn, 2), presc(conn, 4)
    rule = _rule(client, name="Rodina – byty 2 a 4", match_account="51-999/0100", action="owner_payment",
                 split_json=[{"apartment_id": a2}, {"apartment_id": a4}])
    data = preview(client, csv(f"15.03.2026;51-999;0100;RODINA;{money(p2 + p4)};CZK;;zalohy"))
    it = data["items"][0]
    assert it["matched_type"] == "split_payment"
    assert it["matched_rule_id"] == rule["id"] and it["matched_rule_name"] == rule["name"]
    assert {p["apartment_id"]: p["amount"] for p in it["split_parts"]} == {a2: p2, a4: p4}
    assert data["rules_matched_count"] == 1

    # Jiná výše platby (např. po změně předpisu) se rozdělí ve stejném poměru a součet sedí
    it = preview(client, csv("15.03.2026;51-999;0100;RODINA;6000.00;CZK;;zalohy"))["items"][0]
    amounts = [p["amount"] for p in it["split_parts"]]
    assert sum(amounts) == pytest.approx(6000.0)
    assert amounts[0] == pytest.approx(round(6000 * p2 / (p2 + p4), 2))

    # Opakovaný import po zaúčtování → duplicita i u rozdělené platby
    first = preview(client, csv(f"15.03.2026;51-999;0100;RODINA;{money(p2 + p4)};CZK;;zalohy"))
    confirm(client, first["items"])
    again = preview(client, csv(f"15.03.2026;51-999;0100;RODINA;{money(p2 + p4)};CZK;;zalohy"))["items"][0]
    assert again["is_duplicate"] is True and again["matched_type"] == "split_payment"


def test_rule_split_with_shares_and_fixed_amounts(client, conn):
    a1, a3 = apt_id(conn, 1), apt_id(conn, 3)
    _rule(client, name="Půl na půl", match_text="spolecna platba", action="owner_payment",
          split_json=[{"apartment_id": a1, "share": 1}, {"apartment_id": a3, "share": 1}])
    it = preview(client, csv("15.03.2026;;;X;5000.00;CZK;;Společná platba"))["items"][0]
    assert [p["amount"] for p in it["split_parts"]] == [2500.0, 2500.0]

    _rule(client, name="Pevná část", priority=1, match_text="pevna", action="owner_payment",
          split_json=[{"apartment_id": a1, "amount": 1000}, {"apartment_id": a3}])
    it = preview(client, csv("15.03.2026;;;X;3000.00;CZK;;pevna"))["items"][0]
    assert [p["amount"] for p in it["split_parts"]] == [1000.0, 2000.0]


def test_rule_ignore_and_priority(client, conn):
    _rule(client, name="Ignorovat převody", priority=1, match_text="prevod mezi ucty", action="ignore")
    _rule(client, name="Náklad úklid", priority=2, match_text="prevod", action="expense",
          expense_category="services", expense_allocation_key="equal")
    items = preview(client, csv(
        "15.03.2026;;;X;-100.00;CZK;;Převod mezi účty",
        "16.03.2026;;;X;-200.00;CZK;;převod úklid",
        "17.03.2026;;;X;300.00;CZK;;Převod mezi účty",
    ))["items"]
    assert items[0]["matched_type"] == "ignored" and items[0]["selected"] is False
    assert items[0]["matched_rule_name"] == "Ignorovat převody"
    assert items[1]["matched_type"] == "supplier_expense"
    assert items[1]["suggested_category"] == "services" and items[1]["allocation_key"] == "equal"
    assert items[2]["matched_type"] == "ignored"

    res = confirm(client, [{**i, "selected": True} if i["matched_type"] == "ignored" else i for i in items])
    assert res["imported_expenses"] == 1
    row = conn.execute("SELECT category, allocation_key FROM expenses").fetchone()
    assert (row["category"], row["allocation_key"]) == ("services", "equal")


def test_inactive_rule_and_direction(client, conn):
    _rule(client, name="Neaktivní", active=False, match_text="zaloha", action="ignore")
    _rule(client, name="Jen debet", match_direction="debit", match_text="zaloha", action="ignore")
    items = preview(client, csv(f"15.03.2026;111222333;0300;X;{money(presc(conn, 1))};CZK;;zaloha"))["items"]
    assert items[0]["matched_rule_id"] is None
    assert items[0]["apartment_id"] == apt_id(conn, 1)


def test_rule_by_vs_and_amount(client, conn):
    _rule(client, name="Pojistné", match_vs="0042", match_amount=-6800, action="expense", expense_category="insurance")
    items = preview(client, csv(
        "15.03.2026;;;POJ;-6800.00;CZK;42;x",
        "15.03.2026;;;POJ;-6801.00;CZK;42;x",
    ))["items"]
    assert items[0]["suggested_category"] == "insurance" and items[0]["matched_rule_id"]
    assert items[1]["matched_rule_id"] is None


def test_chairman_loan_rule(client, conn):
    conn.execute("UPDATE svj_info SET chairman_name = 'Karel Testovací'")
    conn.commit()
    _rule(client, name="Půjčka předsedy", priority=1, match_text="pujcka", action="chairman_loan")
    items = preview(client, csv("10.03.2026;;;K;2000.00;CZK;;půjčka předsedy"))["items"]
    assert items[0]["matched_type"] == "initial_deposit" and items[0]["is_chairman_loan"] is True
    confirm(client, items)
    row = conn.execute("SELECT supplier, payer FROM expenses").fetchone()
    assert (row["supplier"], row["payer"]) == ("Karel Testovací", "chairman")


def test_rule_from_transaction(client, conn):
    a1, a3 = apt_id(conn, 1), apt_id(conn, 3)
    items = preview(client, csv("15.03.2026;123456;0100;NEZNAMY;1800.00;CZK;;najem garaz"))["items"]
    it = items[0]
    # Uživatel ručně rozdělil platbu na 2 byty a chce z toho pravidlo
    it["matched_type"] = "split_payment"
    it["split_parts"] = [{"apartment_id": a1, "amount": 900}, {"apartment_id": a3, "amount": 900}]

    draft = client.post("/api/bank/rules/from-transaction", json={"item": it, "save": False})
    assert draft.status_code == 200, draft.text
    assert draft.json()["saved"] is False
    assert draft.json()["rule"]["match_account"] == "123456/0100"
    assert client.get("/api/bank/rules").json()[-1]["action"] == "initial_deposit"  # nic neuloženo

    saved = client.post("/api/bank/rules/from-transaction", json={"item": it, "name": "Garáž"}).json()
    assert saved["saved"] is True
    assert saved["rule"]["action"] == "owner_payment"
    assert [p["apartment_id"] for p in saved["rule"]["split_json"]] == [a1, a3]

    again = preview(client, csv("15.04.2026;123456;0100;NEZNAMY;1800.00;CZK;;najem garaz"))["items"][0]
    assert again["matched_rule_id"] == saved["rule"]["id"]
    assert again["matched_type"] == "split_payment"

    # Výdaj → pravidlo podle textu (bez účtu)
    exp = preview(client, csv("20.03.2026;;;;-450.00;CZK;;Kominik Horák"))["items"][0]
    exp["suggested_category"] = "inspection"
    rule = client.post("/api/bank/rules/from-transaction", json={"item": exp}).json()["rule"]
    assert rule["action"] == "expense" and rule["expense_category"] == "inspection"
    assert rule["match_text"] == "kominik horak" and rule["match_direction"] == "debit"


def test_migration_derives_split_rule_from_history(conn):
    a2, a4 = apt_id(conn, 2), apt_id(conn, 4)
    for d in ("2026-03-20", "2026-04-22"):
        for a in (a2, a4):
            conn.execute("""INSERT INTO payments (apartment_id, year, month, amount, payment_date, note)
                            VALUES (?, 2026, 3, 2500, ?, ?)""",
                         (a, d, f"Import KB ({d}) - sloučená platba z účtu 51-777/0100: RODINA"))
    # Skupina bez účtu v poznámce → odvodí se ze společného účtu bytů
    conn.execute("UPDATE apartments SET owner_bank_account = '9999/0300' WHERE id IN (?, ?)", (apt_id(conn, 1), apt_id(conn, 3)))
    for a in (apt_id(conn, 1), apt_id(conn, 3)):
        conn.execute("INSERT INTO payments (apartment_id, year, month, amount, payment_date, note) VALUES (?, 2026, 3, 100, '2026-03-05', 'spolecne')", (a,))
    rules = derive_default_rules(conn.cursor())
    by_acc = {r.get("match_account"): r for r in rules if r["action"] == "owner_payment"}
    assert set(by_acc) == {"51-777/0100", "9999/0300"}
    assert by_acc["51-777/0100"]["split_json"] == [{"apartment_id": a2}, {"apartment_id": a4}]
    assert any(r["action"] == "initial_deposit" for r in rules)


def test_backup_roundtrip_and_old_backup(client):
    _rule(client, name="Zálohované", match_text="abc", action="ignore")
    exported = client.get("/api/backup/export").json()
    assert any(r["name"] == "Zálohované" for r in exported["bank_match_rules"])

    # Stará záloha bez tabulky pravidel → pravidla zůstanou
    old = {k: v for k, v in exported.items() if k != "bank_match_rules"}
    assert client.post("/api/backup/import", json=old).status_code == 200
    assert any(r["name"] == "Zálohované" for r in client.get("/api/bank/rules").json())

    # Záloha s prázdným seznamem pravidel → pravidla se obnoví do stavu zálohy
    assert client.post("/api/backup/import", json={**exported, "bank_match_rules": []}).status_code == 200
    assert client.get("/api/bank/rules").json() == []
    assert client.post("/api/backup/import", json=exported).status_code == 200
    rules = client.get("/api/bank/rules").json()
    assert any(r["name"] == "Zálohované" for r in rules)
    assert all(isinstance(r["split_json"], list) for r in rules)
