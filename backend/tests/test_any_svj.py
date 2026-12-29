"""Použití v jiném SVJ: víc bytů, symboly podle vlastní soustavy, čtvrtletní platby, podíly z prohlášení."""
import pytest

HEAD = "Datum;Částka;Protiúčet;Název protiúčtu;VS;SS;Zpráva\n"


def preview(client, *rows):
    r = client.post("/api/bank/preview", json={"content": HEAD + "\n".join(rows), "filename": "v.csv"})
    assert r.status_code == 200, r.text
    return r.json()["items"]


def confirm(client, items):
    r = client.post("/api/bank/confirm", json={"items": items})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def house(client, conn):
    """Dům se 30 jednotkami číslovanými od 1, VS = 7000 + číslo, předpis 1 000 Kč + 10 Kč × číslo."""
    for t in ("payments", "expenses", "prescriptions", "apartment_residents", "apartments"):
        conn.execute(f"DELETE FROM {t}")
    conn.execute("UPDATE svj_info SET operations_start_date = '2026-01-01', operations_start_month = 1, chairman_name = ''")
    for n in range(1, 31):
        conn.execute("INSERT INTO apartments (id, unit_number, designation, area_sqm, owner_name, variable_symbol) VALUES (?,?,?,?,?,?)",
                     (n, n, f"Byt {n}", 50 + n, f"Vlastník Zkušební{n:02d}x", f"00{7000 + n}"))
        conn.execute("INSERT INTO prescriptions (apartment_id, year, repair_fund, valid_from_month) VALUES (?, 2026, ?, 1)", (n, 1000 + 10 * n))
    conn.commit()
    return conn


def test_symbol_identifies_the_flat_even_from_foreign_account(client, house):
    house.execute("UPDATE apartments SET owner_bank_account = '19-2000145399/0800' WHERE id = 5")
    house.commit()
    items = preview(client,
                    "10.01.2026;1050;19-2000145399/0800;;7005;;",
                    "11.01.2026;1120;19-2000145399/0800;;0000007012;;platím za syna",
                    "12.01.2026;999;;;;7020;jen specifický symbol",
                    "13.01.2026;1050;19-2000145399/0800;;7020;;překlep v symbolu, částka sedí na účet")
    assert [i["apartment_id"] for i in items] == [5, 12, 20, 5]
    assert [i["match_source"] for i in items] == ["vs", "vs", "vs", "account"]


def test_more_symbols_per_flat_and_unit_number_fallback(client, house):
    house.execute("UPDATE apartments SET variable_symbol = '7001, 555' WHERE id = 1")
    house.execute("UPDATE apartments SET variable_symbol = '' WHERE id = 2")
    house.commit()
    items = preview(client, "10.01.2026;1010;;;555;;", "10.01.2026;500;;;2;;", "10.01.2026;500;;;3;;", "10.01.2026;500;;;101;;")
    # č. 3 má vlastní symbol a částka nesedí; symbol 101 žádnému bytu nepatří (dřív se bral jako byt 1)
    assert [i["apartment_id"] for i in items] == [1, 2, None, None]
    apt = next(a for a in client.get("/api/debts").json()["apartments"] if a["apartment_id"] == 1)
    assert apt["variable_symbol"] == "7001"


def test_quarterly_payment_fills_oldest_unpaid_months(client, house):
    items = preview(client, "05.01.2026;1050;;;7005;;leden", "31.03.2026;2100;;;7005;;zbytek čtvrtletí", "01.04.2026;9450;;;7005;;do konce roku")
    assert [(p["month"], p["amount"]) for p in items[1]["split_parts"]] == [(2, 1050), (3, 1050)]
    assert [p["month"] for p in items[2]["split_parts"]] == list(range(4, 13))
    assert confirm(client, items)["imported_payments"] == 12
    rows = house.execute("SELECT month, amount FROM payments WHERE apartment_id = 5 ORDER BY month").fetchall()
    assert [tuple(r) for r in rows] == [(m, 1050) for m in range(1, 13)]
    again = preview(client, "05.01.2026;1050;;;7005;;leden", "31.03.2026;2100;;;7005;;zbytek čtvrtletí")
    assert not any(i["selected"] and i["split_parts"] for i in again)


def test_yearly_payment_in_advance_continues_to_next_year(client, house):
    item = preview(client, "05.12.2026;3150;;;7005;;")[0]
    assert item["split_parts"][0]["month"] == 1  # nejdřív nejstarší nezaplacené měsíce
    house.execute("UPDATE svj_info SET operations_start_date = '2026-11-01', operations_start_month = 11")
    house.commit()
    item = preview(client, "05.12.2026;3150;;;7005;;")[0]
    assert [(p["year"], p["month"]) for p in item["split_parts"]] == [(2026, 11), (2026, 12), (2027, 1)]


def test_reimport_of_months_payment_is_duplicate(client, house):
    row = "31.03.2026;3150;;;7005;;čtvrtletí"
    confirm(client, preview(client, row))
    item = preview(client, row)[0]
    assert item["is_duplicate"] and not item["selected"]


def test_same_symbol_for_more_flats_splits_by_prescription(client, house):
    house.execute("UPDATE apartments SET variable_symbol = '900' WHERE id IN (1, 2, 3)")
    house.commit()
    all_flats, one, odd = preview(client, "10.01.2026;3060;;;900;;", "10.02.2026;1020;;;900;;", "10.03.2026;777;;;900;;")
    assert [(p["apartment_id"], p["amount"]) for p in all_flats["split_parts"]] == [(1, 1010), (2, 1020), (3, 1030)]
    assert one["apartment_id"] == 2
    assert odd["apartment_id"] is None and "vyberte byt" in odd["status_text"]


def test_supplier_name_is_kept_from_statement(client, house):
    confirm(client, preview(client, "10.01.2026;-500;51-777/0100;Úklid Vzor s.r.o.;;;leden"))
    row = house.execute("SELECT supplier, description FROM expenses").fetchone()
    assert "Úklid Vzor" in row["supplier"] and "KB" not in row["supplier"]


def test_many_debtors_are_one_alert(client, house):
    house.execute("DELETE FROM prescriptions WHERE apartment_id > 6")
    house.execute("UPDATE prescriptions SET year = 2025")
    house.execute("UPDATE svj_info SET operations_start_date = '2025-01-01'")
    house.commit()
    debts = [a for a in client.get("/api/alerts").json()["alerts"] if a["category"] == "debts"]
    assert [a["id"] for a in debts] == ["debts-summary"] and "6 bytů" in debts[0]["title"]


# ---------- podíly ----------
def _apt(client, i):
    return next(a for a in client.get("/api/apartments").json()["apartments"] if a["id"] == i)


def _set_share(client, i, share):
    return client.put(f"/api/apartments/{i}", json={**_apt(client, i), "ownership_share": share})


def test_declared_shares_replace_area_only_when_complete(client, conn):
    ids = [a["id"] for a in client.get("/api/apartments").json()["apartments"]]
    by_area = _apt(client, ids[0])["share_percent"]
    for i in ids[:-1]:
        assert _set_share(client, i, "2 000/10000").status_code == 200
    assert _apt(client, ids[0])["share_percent"] == by_area  # poslední byt podíl nemá
    assert _set_share(client, ids[-1], "40 %").status_code == 200
    data = client.get("/api/apartments").json()
    assert data["shares_source"] == "declared" and data["shares_total_percent"] == 100
    assert [a["share_percent"] for a in data["apartments"]] == [20, 20, 20, 40]

    r = client.post("/api/expenses", json={"year": 2026, "date": "2026-05-01", "category": "services", "category_name": "Správa",
                                           "description": "Správa domu", "amount": 1000, "allocation_key": "share"})
    assert r.status_code == 200, r.text
    rows = client.get("/api/settlement/2026").json()["settlements"]
    got = [next(i["apt_share_amount"] for i in s["allocated_items"] if i["description"] == "Správa domu") for s in rows]
    assert got == [200, 200, 200, 400]


@pytest.mark.parametrize("bad", ["abc", "5", "3/2", "0/100", "1/0"])
def test_invalid_share_is_rejected(client, bad):
    assert _set_share(client, client.get("/api/apartments").json()["apartments"][0]["id"], bad).status_code == 400


def test_duplicate_unit_number_has_czech_message(client):
    apt = client.get("/api/apartments").json()["apartments"][0]
    r = client.post("/api/apartments", json={**apt, "id": None})
    assert r.status_code == 400 and "už existuje" in r.json()["detail"]


def test_statutory_body(client):
    svj = client.get("/api/svj").json()
    assert svj["statutory_body"] == "chairman"
    assert client.put("/api/svj", json={**svj, "statutory_body": "committee"}).json()["statutory_body"] == "committee"
    assert client.put("/api/svj", json={**svj, "statutory_body": "x"}).status_code == 400
