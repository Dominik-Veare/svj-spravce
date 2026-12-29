import database


def reset_accounting_data(conn=None):
    """
    Vymaže veškerá účetní a finanční data (platby, náklady, ruční účetní doklady a počáteční finanční zůstatky),
    ale PONECHÁ beze změny veškeré údaje o právnické osobě (SVJ, IČO, název, sídlo, účet, předseda, dodavatelé)
    i o bytech (vlastníci, výměry, bankovní účty, variabilní symboly, katastr).

    `conn` – volitelné existující DB připojení (z requestu); bez něj si funkce otevře
    a po dokončení zavře vlastní připojení (použití mimo request, např. z příkazové řádky).
    """
    own_conn = conn is None
    if own_conn:
        conn = database.get_db()
    try:
        cursor = conn.cursor()

        # Odpojit případné vazby revizí na mazané výdaje
        cursor.execute("UPDATE inspections SET expense_id = NULL WHERE expense_id IS NOT NULL")

        # 1. Vymazat všechny platby, výdaje, ignorované měsíce a ruční účetní zápisy
        deleted_payments = cursor.execute("DELETE FROM payments").rowcount
        deleted_expenses = cursor.execute("DELETE FROM expenses").rowcount
        deleted_manual = cursor.execute("DELETE FROM accounting_manual_entries").rowcount
        cursor.execute("DELETE FROM payment_ignored_months")
        # Evidence upomínek se týká smazaných plateb – vymazat také (tabulka nemusí ve starší DB existovat)
        try:
            cursor.execute("DELETE FROM debt_reminders")
        except Exception:
            pass

        # 2. Vynulovat pouze počáteční finanční zůstatky na účtu a ve fondu (údaje o PO SVJ se nemění!)
        cursor.execute("""
        UPDATE svj_info SET
            initial_repair_fund = 0.0,
            initial_bank_balance = 0.0
        WHERE id = 1
        """)

        conn.commit()
    finally:
        if own_conn:
            conn.close()
    return {
        "deleted_payments": deleted_payments,
        "deleted_expenses": deleted_expenses,
        "deleted_manual_entries": deleted_manual
    }


if __name__ == '__main__':
    reset_accounting_data()
