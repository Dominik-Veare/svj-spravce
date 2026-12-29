"""Zkušební prostředí s vymyšlenými daty – skutečná databáze, přílohy ani zálohy se nepoužijí.

  .venv\\Scripts\\python backend\\tests\\run_demo.py             server na http://127.0.0.1:8765
  .venv\\Scripts\\python backend\\tests\\run_demo.py --okno      okno aplikace
  … --slozka CESTA   použít / založit data v dané složce (jinak nová dočasná složka)
"""
import argparse
import os
import sys
import tempfile

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def prepare(folder: str):
    """Nasměruje aplikaci do zkušební složky. Musí proběhnout před importem `database`."""
    folder = os.path.abspath(folder)
    project = os.path.dirname(BACKEND)
    if os.path.normcase(folder) in (os.path.normcase(project), os.path.normcase(BACKEND)):
        raise SystemExit("Zkušební složka nesmí být složka projektu – jsou v ní skutečná data.")
    os.makedirs(folder, exist_ok=True)
    os.environ.update(
        SVJ_DATA_DIR=folder,
        SVJ_DB_PATH=os.path.join(folder, "svj_data.db"),
        SVJ_ARCHIVE_DIR=os.path.join(folder, "archiv"),
        SVJ_BACKUP_DIR=os.path.join(folder, "zalohy"),
        LOCALAPPDATA=os.path.join(folder, "localappdata"),  # stav okna a WebView2 odděleně od skutečné aplikace
    )
    return folder


def seed():
    """Dva roky hospodaření: zálohy na služby, nedoplatky, výdaj předsedy i chybný klíč z importu."""
    from datetime import date

    import database
    from tests.demo_data import seed_demo_structure

    database.init_db()
    conn = database.get_db()
    if conn.execute("SELECT COUNT(*) FROM apartments").fetchone()[0]:
        conn.close()
        return
    seed_demo_structure(conn)
    this, last = date.today().year, date.today().year - 1
    # Platné číslo účtu (mod 11), aby šly vytvořit QR platby
    conn.execute("UPDATE svj_info SET operations_start_date = ?, bank_account = '19-2000145399/0800' WHERE id = 1",
                 (f"{last}-01-01",))
    conn.execute("DELETE FROM prescriptions WHERE year = ?", (this,))  # letos platí předpis převzatý z loňska
    apts = conn.execute("""SELECT a.id, a.variable_symbol, p.repair_fund + p.advance_electricity + p.advance_water
                           + p.advance_maintenance AS total FROM apartments a JOIN prescriptions p ON p.apartment_id = a.id
                           ORDER BY a.unit_number""").fetchall()
    for i, a in enumerate(apts):
        for year, months in ((last, 12), (this, date.today().month)):
            for m in range(1, months + 1):
                if i == 1 and m == 11 or i == 3 and year == this and m > months - 2:
                    continue  # nezaplacené měsíce
                conn.execute("""INSERT INTO payments (apartment_id, year, month, amount, payment_date, payment_type,
                                variable_symbol, note) VALUES (?, ?, ?, ?, ?, 'bank', ?, '')""",
                             (a["id"], year, m, a["total"], f"{year}-{m:02d}-12", a["variable_symbol"]))
    expenses = [
        (last, 6, "electricity", "Elektřina společné prostory", "Dodavatel elektřiny", "Vyúčtování elektřiny", 13800, "svj_bank", "area_sqm"),
        (last, 9, "water", "Vodné a stočné", "Vodárna", "Vodné a stočné", 47500, "svj_bank", "persons"),
        (last, 12, "material", "Materiál", "Železářství", "Zámek vchodových dveří", 1890, "chairman", "repair_fund"),
        (this, 3, "repair_maintenance", "Opravy a udržování", "Klempířství", "Oprava okapu", 18500, "svj_bank", "area_sqm"),
        (this, 5, "insurance", "Pojištění", "Pojišťovna", "Pojištění domu", 9600, "svj_bank", "area_sqm"),
        (this, 6, "electricity", "Elektřina společné prostory", "Dodavatel elektřiny", "Záloha elektřina", 12000, "svj_bank", "area_sqm"),
        (this, 9, "water", "Vodné a stočné", "Vodárna", "Vodné a stočné", 38000, "svj_bank", "persons"),
    ]
    for year, m, cat, cat_name, supplier, desc, amount, payer, key in expenses:
        conn.execute("""INSERT INTO expenses (year, date, category, category_name, supplier, description, amount, payer,
                        chairman_reimbursed, reimbursement_date, allocation_key) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)""",
                     (year, f"{year}-{m:02d}-15", cat, cat_name, supplier, desc, amount, payer,
                      f"{year + 1}-01-08" if payer == "chairman" else "", key))
    conn.commit()
    conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--okno", action="store_true")
    parser.add_argument("--slozka")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    folder = prepare(args.slozka or tempfile.mkdtemp(prefix="svj-ukazka-"))
    sys.path.insert(0, BACKEND)
    seed()
    print(f"Ukázková data: {folder}", flush=True)
    if args.okno:
        import desktop
        desktop.main()
    else:
        import uvicorn
        from main import app
        uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
