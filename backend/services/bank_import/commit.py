"""Zaúčtování schválených položek náhledu bankovního výpisu (platby, náklady, počáteční vklad, proplacení)."""
from datetime import datetime

from bank_parser import normalize_account, match_account
from fastapi import HTTPException

from services import chairman as chairman_svc
from services.bank_rules import ALLOCATION_KEYS, default_allocation_key

from .common import parse_date


def _upsert_prescription_repair_fund(cursor, apt_id: int, year: int, amount: float):
    """Nastaví měsíční předpis (fond oprav = částka platby), pokud byt v daném roce předpis nemá.
    Funguje s tabulkou s i bez sloupce valid_from_month."""
    cols = [r[1] for r in cursor.execute("PRAGMA table_info(prescriptions)").fetchall()]
    existing = cursor.execute("SELECT id FROM prescriptions WHERE apartment_id = ? AND year = ?", (apt_id, year)).fetchall()
    zero_cols = [c for c in ("advance_electricity", "advance_water", "advance_maintenance", "advance_other") if c in cols]
    if existing:
        sets = ", ".join(["repair_fund = ?"] + [f"{c} = 0.0" for c in zero_cols])
        cursor.execute(f"UPDATE prescriptions SET {sets} WHERE apartment_id = ? AND year = ?", (amount, apt_id, year))
    else:
        ins_cols = ["apartment_id", "year", "repair_fund"] + zero_cols
        vals = [apt_id, year, amount] + [0.0] * len(zero_cols)
        if "valid_from_month" in cols:
            ins_cols.append("valid_from_month")
            vals.append(1)
        cursor.execute(f"INSERT INTO prescriptions ({', '.join(ins_cols)}) VALUES ({', '.join('?' for _ in ins_cols)})", vals)


class _BookedRecords:
    """Záznamy zaúčtované PŘED tímto importem. Každý lze jako duplicitu použít jen jednou,
    takže dvě stejné platby z jednoho dne ve výpisu nejsou duplicitou jedna druhé."""

    def __init__(self, cursor):
        self.cursor = cursor
        self.last_id = {t: cursor.execute(f"SELECT COALESCE(MAX(id), 0) FROM {t}").fetchone()[0]
                        for t in ("payments", "expenses", "accounting_manual_entries")}
        self.used = {t: set() for t in self.last_id}

    def _take(self, table: str, where: str, params: tuple) -> bool:
        for row in self.cursor.execute(
                f"SELECT id FROM {table} WHERE id <= ? AND {where} ORDER BY id", (self.last_id[table], *params)).fetchall():
            if row["id"] not in self.used[table]:
                self.used[table].add(row["id"])
                return True
        return False

    def take_payment(self, apt_id, date_str: str, amount: float) -> bool:
        return self._take("payments", "apartment_id = ? AND payment_date = ? AND ABS(amount - ?) < 0.01",
                          (apt_id, date_str, amount))

    def take_expense(self, date_str: str, amount: float, description: str) -> bool:
        return self._take("expenses", f"{self.EXPENSE} AND description = ?", (date_str, amount, description))

    # Datum a částka, které výdaj má na bankovním výpisu (proplacení předsedovi včetně přeplatku)
    EXPENSE = (f"{chairman_svc.ON_BANK_SQL} AND {chairman_svc.BANK_DATE_SQL} = ? "
               f"AND ABS({chairman_svc.BANK_AMOUNT_SQL} - ?) < 0.01")

    def take_return(self, date_str: str, amount: float) -> bool:
        return self._take("accounting_manual_entries", f"kind = '{chairman_svc.RETURN}' AND date = ? AND ABS(amount - ?) < 0.01",
                          (date_str, amount))

    def take_unselected_duplicate(self, item: dict):
        """Pohyb, který náhled označil jako duplicitu (nezaúčtuje se), obsadí svůj záznam v databázi."""
        date_str, amount = item.get("date"), float(item.get("amount") or 0.0)
        m_type = item.get("matched_type")
        if item.get("split_parts"):
            for part in item["split_parts"]:
                self.take_payment(part.get("apartment_id"), date_str, float(part.get("amount") or 0.0))
        elif m_type == "apartment_payment":
            self.take_payment(item.get("apartment_id"), date_str, amount)
        elif m_type == "chairman_return":
            self.take_return(date_str, amount)
        elif m_type in ("supplier_expense", "operational_income", "chairman_reimbursement"):
            signed = -amount if m_type == "operational_income" else amount
            self.take_expense(date_str, signed, item.get("message") or "") or self._take(
                "expenses", self.EXPENSE, (date_str, signed))


def commit_bank_items(conn, items: list) -> dict:
    """Hromadně zaúčtuje schválené položky (seznam slovníků ve tvaru z náhledu)."""
    cursor = conn.cursor()
    svj = dict(cursor.execute("SELECT * FROM svj_info WHERE id = 1").fetchone())
    ops_dt = parse_date(svj.get("operations_start_date")) or datetime.now()
    chairman = (svj.get("chairman_name") or "").strip() or "Předseda SVJ"
    bank_label = (svj.get("bank_name") or "").strip() or "Banka"

    imported_payments = 0
    imported_returns = 0
    imported_expenses = 0
    reimbursed_count = 0
    skipped_duplicates = 0
    accounts_learned = []

    def learn_account(apt_id: int, acc: str):
        if not acc or not apt_id:
            return
        clean_acc = normalize_account(acc.strip())
        if not clean_acc or clean_acc == "0" or len(clean_acc) < 4:
            return
        row = cursor.execute("SELECT unit_number, owner_bank_account FROM apartments WHERE id = ?", (apt_id,)).fetchone()
        cur_acc = (row["owner_bank_account"] or "").strip() if row else ""
        if not cur_acc:
            cursor.execute("UPDATE apartments SET owner_bank_account = ? WHERE id = ?", (clean_acc, apt_id))
            accounts_learned.append(f"Byt {row['unit_number'] if row else apt_id}: {clean_acc}")
        elif not match_account(clean_acc, cur_acc):
            new_acc = f"{cur_acc}, {clean_acc}"
            cursor.execute("UPDATE apartments SET owner_bank_account = ? WHERE id = ?", (new_acc, apt_id))
            accounts_learned.append(f"Byt {row['unit_number']}: přidán účet {clean_acc}")

    def fail(text):
        conn.rollback()
        raise HTTPException(status_code=400, detail=text)

    def item_year_month(item, p_date):
        dt = parse_date(p_date)
        year = item.get("year") or (dt.year if dt else ops_dt.year)
        month = item.get("month") or (dt.month if dt else ops_dt.month)
        return int(year), int(month)

    def alloc_for(item, cat):
        key = item.get("allocation_key")
        return key if key and key in ALLOCATION_KEYS else default_allocation_key(cat)

    earliest_date = None
    payments_by_apt = {}  # (apt_id, year) -> měsíční částka

    booked = _BookedRecords(cursor)
    for item in items:
        if item.get("is_duplicate") and not item.get("selected"):
            booked.take_unselected_duplicate(item)

    for item in items:
        if not item.get("selected"):
            continue

        m_type = item.get("matched_type")
        p_date = item.get("date") or datetime.now().strftime("%Y-%m-%d")
        if not earliest_date or p_date < earliest_date:
            earliest_date = p_date

        counter_acc = (item.get("counter_account") or "").strip()
        vs = item.get("variable_symbol", "")
        year, month = item_year_month(item, p_date)

        # 1. Sloučená platba rozdělená na více bytů
        if m_type == "split_payment" or (item.get("split_parts") and len(item.get("split_parts")) > 0):
            for part in item.get("split_parts", []):
                p_apt_id = part.get("apartment_id")
                if p_apt_id:
                    part_amt = float(part.get("amount") or 0.0)
                    part_month = int(part.get("month") or month)
                    part_year = int(part.get("year") or year)
                    part_note = f"Import z banky ({p_date}) - sloučená platba z účtu {counter_acc}: {item.get('message', '')}".strip()

                    if booked.take_payment(p_apt_id, p_date, part_amt):
                        skipped_duplicates += 1
                        continue

                    cursor.execute("""
                    INSERT INTO payments (apartment_id, year, month, amount, payment_date, payment_type, variable_symbol, note)
                    VALUES (?, ?, ?, ?, ?, 'bank', ?, ?)
                    """, (p_apt_id, part_year, part_month, part_amt, p_date, vs, part_note))
                    imported_payments += 1
                    payments_by_apt[(p_apt_id, part_year)] = part_amt
                    learn_account(p_apt_id, counter_acc)

        # 2. Běžná platba jednoho bytu
        elif m_type == "apartment_payment" or (item.get("apartment_id") and m_type in ["none", "unknown_credit"]):
            apt_id = item.get("apartment_id")
            amount = float(item.get("amount") or 0.0)
            if apt_id:
                note = f"Import z banky ({p_date}): {item.get('message', '')}".strip()
                if booked.take_payment(apt_id, p_date, amount):
                    skipped_duplicates += 1
                    continue

                cursor.execute("""
                INSERT INTO payments (apartment_id, year, month, amount, payment_date, payment_type, variable_symbol, note, settlement_year)
                VALUES (?, ?, ?, ?, ?, 'bank', ?, ?, ?)
                """, (apt_id, year, month, amount, p_date, vs, note, item.get("settlement_year")))
                imported_payments += 1
                if not item.get("settlement_year"):
                    payments_by_apt[(apt_id, year)] = amount
                learn_account(apt_id, counter_acc)
            else:
                # Příchozí platba bez vybraného bytu → provozní příjem, aby zůstatek banky vždy seděl
                desc = item.get("message") or "Příchozí platba (nezařazený byt)"
                partner = counter_acc or f"{bank_label} (Příjem)"
                if booked.take_expense(p_date, -amount, desc):
                    skipped_duplicates += 1
                    continue
                cursor.execute("""
                INSERT INTO expenses (year, date, category, category_name, supplier, invoice_number, description, amount, payer, chairman_reimbursed, reimbursement_date, reimbursement_note, allocation_key)
                VALUES (?, ?, 'other', 'Provozní náklady', ?, '', ?, ?, 'svj_bank', 1, '', '', ?)
                """, (year, p_date, partner, desc, -amount, alloc_for(item, "other")))
                imported_expenses += 1

        # 3. Počáteční vklad při založení účtu
        elif m_type == "initial_deposit":
            amount = float(item.get("amount") or 0.0)
            note = f"1. vklad při založení účtu ({p_date}): {item.get('message', '')}".strip()

            # Přesná hodnota (nepřičítá se – opakovaný import nezdvojí počáteční stav)
            cursor.execute("""
            UPDATE svj_info SET
                initial_bank_balance = ?,
                initial_repair_fund = ?
            WHERE id = 1
            """, (amount, amount))

            if item.get("is_chairman_loan"):
                existing_loan = cursor.execute(
                    "SELECT id FROM expenses WHERE date = ? AND ABS(amount - ?) < 0.01 AND payer = 'chairman'",
                    (p_date, amount)
                ).fetchone()
                if not existing_loan:
                    cursor.execute("""
                    INSERT INTO expenses (year, date, category, category_name, supplier, invoice_number, description, amount, payer, chairman_reimbursed, reimbursement_date, reimbursement_note, allocation_key)
                    VALUES (?, ?, 'repairs', 'Vklad předsedy při založení', ?, '', ?, ?, 'chairman', 0, '', '', 'repair_fund')
                    """, (year, p_date, chairman, note, amount))
            imported_payments += 1

        # 4. Proplacení výdaje předsedovi
        elif m_type == "chairman_reimbursement":
            exp_id = item.get("reimburse_expense_id")
            if chairman_svc.learn_account(cursor, svj, counter_acc, item.get("message") or ""):
                accounts_learned.append(f"Předseda: {svj['chairman_bank_account']}")
            exp = cursor.execute("SELECT amount FROM expenses WHERE id = ? AND payer = 'chairman' AND chairman_reimbursed = 0",
                                 (exp_id,)).fetchone() if exp_id else None
            paid = float(item.get("amount") or 0.0)
            if exp_id and not exp:
                fail(f"Výdaj předsedy k proplacení ze dne {p_date} už neexistuje nebo je proplacený. Načtěte výpis znovu.")
            if exp and paid < float(exp["amount"]) - 0.004:
                fail(f"Převod {paid:g} Kč ze dne {p_date} je nižší než vybraný výdaj předsedy ({exp['amount']:g} Kč).")
            if exp and paid > float(exp["amount"]) + 0.004:
                # Proplaceno víc, než byl náklad → rozdíl má předseda vrátit
                chairman_svc.set_overpayment(cursor, exp_id, exp["amount"], paid, p_date, attach_loose=False)
                cursor.execute("UPDATE expenses SET reimbursement_note = ? WHERE id = ?", (chairman_svc.IMPORT_NOTE, exp_id))
                reimbursed_count += 1
            elif exp_id:
                cursor.execute("""
                UPDATE expenses SET
                    chairman_reimbursed = 1,
                    reimbursement_date = ?,
                    reimbursement_note = ?
                WHERE id = ? AND payer = 'chairman'
                """, (p_date, chairman_svc.IMPORT_NOTE, exp_id))
                reimbursed_count += 1
            else:
                cat = item.get("suggested_category", "other")
                cat_name = item.get("suggested_category_name", "Proplacení výdaje předsedovi")
                desc = item.get("message") or item.get("status_text") or "Proplacení výdaje předsedovi"
                amt = float(item.get("amount") or 0.0)
                if booked.take_expense(p_date, amt, desc):
                    skipped_duplicates += 1
                    continue
                cursor.execute("""
                INSERT INTO expenses (year, date, category, category_name, supplier, invoice_number, description, amount, payer, chairman_reimbursed, reimbursement_date, reimbursement_note, allocation_key)
                VALUES (?, ?, ?, ?, 'Předseda SVJ', '', ?, ?, 'chairman', 1, ?, ?, ?)
                """, (year, p_date, cat, cat_name, desc, amt, p_date, chairman_svc.IMPORT_NOTE, alloc_for(item, cat)))
                imported_expenses += 1
                reimbursed_count += 1

        # 4b. Vratka přeplatku od předsedy (není příspěvek ani příjem)
        elif m_type == "chairman_return":
            amt = float(item.get("amount") or 0.0)
            if booked.take_return(p_date, amt):
                skipped_duplicates += 1
                continue
            try:
                chairman_svc.add_return(cursor, p_date, amt, item.get("return_expense_id"),
                                        note=f"Import z banky ({p_date}): {item.get('message') or ''}".strip())
            except chairman_svc.ChairmanError as e:
                fail(str(e))
            if chairman_svc.learn_account(cursor, svj, counter_acc, item.get("message") or ""):
                accounts_learned.append(f"Předseda: {svj['chairman_bank_account']}")
            imported_returns += 1

        # 5. Výdaj SVJ / Dodavatel
        elif m_type == "supplier_expense":
            cat = item.get("suggested_category", "other")
            cat_name = item.get("suggested_category_name", "Ostatní provoz")
            desc = item.get("message") or item.get("status_text") or "Bankovní platba"
            amt = float(item.get("amount") or 0.0)

            if booked.take_expense(p_date, amt, desc):
                skipped_duplicates += 1
                continue

            cursor.execute("""
            INSERT INTO expenses (year, date, category, category_name, supplier, invoice_number, description, amount, payer, chairman_reimbursed, reimbursement_date, reimbursement_note, allocation_key)
            VALUES (?, ?, ?, ?, ?, '', ?, ?, 'svj_bank', 1, '', '', ?)
            """, (year, p_date, cat, cat_name, item.get("supplier") or counter_acc or bank_label, desc, amt, alloc_for(item, cat)))
            imported_expenses += 1

        # 6. Příjem v rámci provozních nákladů (vratka, kompenzace, mimořádná úhrada nákladu)
        elif m_type == "operational_income":
            cat = item.get("suggested_category", "other")
            cat_name = item.get("suggested_category_name", "Provozní náklady")
            desc = item.get("message") or item.get("description") or "Příjem v rámci provozních nákladů"
            amt = float(item.get("amount") or 0.0)
            partner = item.get("counter_account") or f"{bank_label} (Příjem)"

            if booked.take_expense(p_date, -amt, desc):
                skipped_duplicates += 1
                continue

            cursor.execute("""
            INSERT INTO expenses (year, date, category, category_name, supplier, invoice_number, description, amount, payer, chairman_reimbursed, reimbursement_date, reimbursement_note, allocation_key)
            VALUES (?, ?, ?, ?, ?, '', ?, ?, 'svj_bank', 1, '', '', ?)
            """, (year, p_date, cat, cat_name, partner, desc, -amt, alloc_for(item, cat)))
            imported_expenses += 1
        # matched_type 'ignored' (pravidlo ignore) ani neznámé typy se nezaúčtují

    # Aktualizovat počátek účtování v svj_info (nejstarší datum ze všech plateb/výdajů)
    if earliest_date:
        try:
            cur_start = svj.get("operations_start_date") or ""
            effective_start = earliest_date if (not cur_start or earliest_date < cur_start) else cur_start
            start_m = int(effective_start.split("-")[1])
            cursor.execute("""
            UPDATE svj_info SET
                operations_start_date = ?,
                operations_start_month = ?
            WHERE id = 1
            """, (effective_start, start_m))
        except Exception:
            pass

    # První nastavení: dokud SVJ nemá žádný nenulový předpis (ani z dřívějších let), odvodí se z plateb.
    # Jakmile předpisy existují, import je nikdy nemění – platí dál i v novém roce (services/periods.py).
    presc_set = []
    for yr in sorted({y for (_, y) in payments_by_apt}):
        nonzero = cursor.execute("""
            SELECT COUNT(*) AS cnt FROM prescriptions
            WHERE year <= ? AND (repair_fund + advance_electricity + advance_water + advance_maintenance + advance_other) > 0
        """, (yr,)).fetchone()["cnt"]
        if nonzero == 0:
            for (apt_id, y), monthly_amt in payments_by_apt.items():
                if y == yr:
                    _upsert_prescription_repair_fund(cursor, apt_id, yr, monthly_amt)
                    unit = cursor.execute("SELECT unit_number FROM apartments WHERE id = ?", (apt_id,)).fetchone()
                    presc_set.append(f"byt č. {unit['unit_number'] if unit else apt_id}: {monthly_amt:g} Kč")

    conn.commit()

    msg_learned = f" Čísla účtů byla automaticky zapamatována: {', '.join(accounts_learned)}." if accounts_learned else ""
    msg_presc = (f" Měsíční předpisy byly nastaveny podle plateb ({', '.join(presc_set)}) – zkontrolujte je v Platbách."
                 if presc_set else "")
    msg_ret = f" Vratky od předsedy: {imported_returns}." if imported_returns else ""
    msg_dup = f" Přeskočeno {skipped_duplicates} duplicitních položek." if skipped_duplicates > 0 else ""
    return {
        "status": "ok",
        "imported_payments": imported_payments,
        "imported_expenses": imported_expenses,
        "reimbursed_count": reimbursed_count,
        "imported_returns": imported_returns,
        "skipped_duplicates": skipped_duplicates,
        "message": f"Úspěšně zaúčtováno: {imported_payments} plateb vlastníků a {imported_expenses} nákladů.{msg_ret}{msg_dup}{msg_learned}{msg_presc}"
    }
