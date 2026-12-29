"""Fiktivní ukázková data pro testy.

Produkční `init_db()` vytváří prázdnou databázi; testy si tuto strukturu
(4 byty, předpisy, údaje SVJ a dodavatelů) doplní samy.
"""
from datetime import datetime

DEMO_APARTMENTS = [
    (1, "Byt č. 1 (Přízemí vlevo)", 0, 58.5, 2, "Petr Svoboda", "svoboda@example.cz", "+420 601 111 222", "111222333/0300", "101", "Trvalý pobyt"),
    (2, "Byt č. 2 (Přízemí vpravo)", 0, 62.0, 1, "Marie Černá", "cerna@example.cz", "+420 602 222 333", "222333444/0800", "102", "Seniorka"),
    (3, "Byt č. 3 (1. patro vlevo)", 1, 75.0, 3, "Jan & Eva Novákovi", "novak@example.cz", "+420 777 123 456", "333444555/0100", "103", "Byt předsedy"),
    (4, "Byt č. 4 (1. patro vpravo)", 1, 64.5, 2, "Ing. Tomáš Dvořák", "dvorak@example.cz", "+420 608 444 555", "444555666/2010", "104", "Pronajímán"),
]


def seed_demo_structure(conn):
    """Doplní fiktivní SVJ, 4 byty a předpisy (jen pokud byty ještě nejsou)."""
    cur = conn.cursor()
    cur.execute("""
        UPDATE svj_info SET
            name = 'Společenství vlastníků jednotek pro dům č.p. 42', ico = '12345678',
            address = 'Hlavní 42, 110 00 Praha 1', bank_account = '1234567890/0800',
            bank_name = 'Česká spořitelna', chairman_name = 'Jan Novák (Předseda)',
            chairman_phone = '+420 777 123 456', chairman_email = 'predseda@example.cz',
            initial_repair_fund = 25000.0, initial_bank_balance = 32000.0,
            supplier_electricity_account = '35-123456/0100', supplier_electricity_name = 'ELEKTRÁRNA VZOR, A.S.',
            supplier_water_account = '27-654321/0100', supplier_water_name = 'VODÁRNA VZOR, S.R.O.',
            bank_monthly_fee = 39.0, chairman_spending_limit = 50000
        WHERE id = 1
    """)
    if cur.execute("SELECT COUNT(*) FROM apartments").fetchone()[0] == 0:
        cur.executemany("""
            INSERT INTO apartments (unit_number, designation, floor, area_sqm, persons_count, owner_name,
                                    owner_email, owner_phone, owner_bank_account, variable_symbol, note)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, DEMO_APARTMENTS)
        # Osoby v bytech = vlastníci (stejně jako dřívější migrace 5 na prázdné DB)
        for apt in cur.execute("SELECT id, owner_name, owner_phone, owner_email, note FROM apartments").fetchall():
            cur.execute("""
                INSERT INTO apartment_residents (apartment_id, full_name, role, phone, email, counts_for_services, note)
                VALUES (?, ?, 'owner', ?, ?, 1, ?)
            """, (apt[0], apt[1], apt[2], apt[3], apt[4]))
        cy = datetime.now().year
        for apt_id, sqm, persons in cur.execute("SELECT id, area_sqm, persons_count FROM apartments").fetchall():
            for yr in (cy - 1, cy):
                cur.execute("""
                    INSERT OR IGNORE INTO prescriptions
                        (apartment_id, year, repair_fund, advance_electricity, advance_water, advance_maintenance, advance_other)
                    VALUES (?, ?, ?, 250.0, ?, 200.0, 0.0)
                """, (apt_id, yr, round(sqm * 25, 0), round(persons * 400.0, 0)))
    conn.commit()
