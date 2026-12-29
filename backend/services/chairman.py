"""Peníze mezi účtem SVJ a předsedou: proplacené výdaje, přeplatek proplacení a jeho vratka.

Předseda výdaj zaplatí ze svého (5xx / 325) a SVJ mu ho proplatí (325 / 221). Když z účtu odejde víc,
než byl náklad, rozdíl NENÍ náklad a jeho vrácení NENÍ příspěvek ani příjem SVJ:

    přeplatek   325 / 221   kind = 'chairman_overpaid'   (předseda dluží SVJ)
    vratka      221 / 325   kind = 'chairman_return'     (dluh předsedy zaniká)

Obojí je interní doklad v accounting_manual_entries s vazbou expense_id na proplacený výdaj, takže se
promítne do banky a účtu 325, ale ne do nákladů, fondu oprav, příspěvků ani vyúčtování.
"""
import re
from datetime import date
from typing import Optional

from bank_parser import match_account, normalize_account
from services.bank_rules import strip_accents
from services.money import round2

OVERPAID = "chairman_overpaid"
RETURN = "chairman_return"

# Kdy a kolik u výdaje skutečně odešlo z účtu (včetně přeplatku proplacení)
BANK_DATE_SQL = "CASE WHEN payer = 'chairman' THEN COALESCE(NULLIF(reimbursement_date, ''), date) ELSE date END"
BANK_AMOUNT_SQL = ("(amount + COALESCE((SELECT SUM(m.amount) FROM accounting_manual_entries m "
                   f"WHERE m.expense_id = expenses.id AND m.kind = '{OVERPAID}'), 0))")
ON_BANK_SQL = "(payer <> 'chairman' OR chairman_reimbursed = 1)"

IMPORT_NOTE = "Proplaceno bankovním převodem (import z banky)"
# Zálohy dodavatelům a poplatky banky se platí přímo z účtu SVJ
DIRECT_CATEGORIES = ("electricity", "water", "bank_fee")

_TITLES = {"ing", "mgr", "bc", "judr", "mudr", "phdr", "rndr", "phd", "csc", "mba", "bca", "doc", "prof", "arch", "dis",
           "predseda", "predsedkyne"}


class ChairmanError(ValueError):
    """Neplatné zadání – text je určený uživateli."""


def _words(text: str) -> list:
    return re.findall(r"[a-z0-9]+", strip_accents(text or "").replace("ph.d", "phd"))


def name_in_text(chairman_name: str, text: str) -> bool:
    """Celé jméno předsedy (bez titulů, na pořadí nezáleží) v textu platby."""
    name = [w for w in _words(chairman_name) if len(w) >= 2 and w not in _TITLES]
    return len(name) >= 2 and set(name) <= set(_words(text))


def is_chairman_transfer(svj: dict, counter_account: str, message: str) -> bool:
    own = svj.get("chairman_bank_account") or ""
    if own and counter_account and match_account(counter_account, own):
        return True
    return name_in_text(svj.get("chairman_name") or "", message)


# ---------- Čtení ----------
def linked_entries(conn) -> dict:
    """expense_id -> {'overpaid': Kč, 'returned': Kč}"""
    out = {}
    for r in conn.execute("SELECT expense_id, kind, SUM(amount) AS s FROM accounting_manual_entries "
                          "WHERE expense_id IS NOT NULL AND kind IN (?, ?) GROUP BY expense_id, kind", (OVERPAID, RETURN)):
        rec = out.setdefault(r["expense_id"], {"overpaid": 0.0, "returned": 0.0})
        rec["overpaid" if r["kind"] == OVERPAID else "returned"] = round2(r["s"])
    return out


def open_balance(conn) -> float:
    """> 0 = předseda má SVJ vrátit přeplatek; < 0 = vratka, ke které chybí snížený náklad."""
    return round2(conn.execute(
        "SELECT COALESCE(SUM(CASE WHEN kind = ? THEN amount WHEN kind = ? THEN -amount ELSE 0 END), 0) "
        "FROM accounting_manual_entries", (OVERPAID, RETURN)).fetchone()[0])


def _expense(conn, expense_id: int) -> dict:
    row = conn.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
    if not row:
        raise ChairmanError("Výdaj nebyl nalezen")
    return dict(row)


def _insert(conn, kind: str, date_str: str, amount: float, description: str, expense_id: Optional[int], note: str = ""):
    debit, credit = ("325", "221") if kind == OVERPAID else ("221", "325")
    conn.execute("""
        INSERT INTO accounting_manual_entries
            (year, date, doc_number, description, debit_account, credit_account, amount, note, kind, expense_id)
        VALUES (?, ?, '', ?, ?, ?, ?, ?, ?, ?)
    """, (int(date_str[:4]), date_str, description, debit, credit, round2(amount), note, kind, expense_id))


# ---------- Zápis (volající dělá commit) ----------
def set_overpayment(conn, expense_id: int, actual_cost: float, transferred: float, transfer_date: str = "",
                    attach_loose: bool = True) -> float:
    """Zapíše, že výdaj stál `actual_cost`, ale z účtu SVJ odešlo předsedovi `transferred`. Vrací přeplatek."""
    exp = _expense(conn, expense_id)
    actual_cost, transferred = round2(actual_cost), round2(transferred)
    if actual_cost <= 0:
        raise ChairmanError("Skutečný náklad musí být vyšší než 0 Kč")
    if transferred < actual_cost:
        raise ChairmanError("Převedená částka nemůže být nižší než skutečný náklad")
    if transfer_date:
        when = transfer_date
    elif exp["payer"] == "chairman":
        when = exp.get("reimbursement_date") or exp["date"]
    else:
        when = exp["date"]
    try:
        date.fromisoformat(when)
    except ValueError:
        raise ChairmanError("Neplatné datum převodu (očekáváno RRRR-MM-DD)")
    conn.execute("""
        UPDATE expenses SET amount = ?, payer = 'chairman', chairman_reimbursed = 1, reimbursement_date = ?,
            reimbursement_note = COALESCE(NULLIF(reimbursement_note, ''), 'Převedeno z účtu SVJ')
        WHERE id = ?
    """, (actual_cost, when, expense_id))
    conn.execute("DELETE FROM accounting_manual_entries WHERE expense_id = ? AND kind = ?", (expense_id, OVERPAID))
    over = round2(transferred - actual_cost)
    if over > 0:
        _insert(conn, OVERPAID, when, over, f"Přeplatek proplacení předsedovi: {exp['description']}", expense_id)
        # Vratka zapsaná dřív, než se vědělo, ke kterému výdaji patří
        if attach_loose and not linked_entries(conn).get(expense_id, {}).get("returned"):
            loose = conn.execute("SELECT id FROM accounting_manual_entries WHERE kind = ? AND expense_id IS NULL "
                                 "AND ABS(amount - ?) < 0.01 AND date >= ? ORDER BY date LIMIT 1", (RETURN, over, when)).fetchone()
            if loose:
                conn.execute("UPDATE accounting_manual_entries SET expense_id = ? WHERE id = ?", (expense_id, loose["id"]))
    return over


def add_return(conn, date_str: str, amount: float, expense_id: Optional[int] = None, note: str = ""):
    """Vratka od předsedy na účet SVJ. S výdajem bez evidovaného přeplatku zároveň sníží jeho náklad o vrácenou částku."""
    amount = round2(amount)
    if amount <= 0:
        raise ChairmanError("Vrácená částka musí být vyšší než 0 Kč")
    try:
        date.fromisoformat(date_str or "")
    except ValueError:
        raise ChairmanError("Neplatné datum vratky (očekáváno RRRR-MM-DD)")
    desc = "Vratka přeplatku proplacení od předsedy"
    if expense_id:
        exp = _expense(conn, expense_id)
        link = linked_entries(conn).get(expense_id, {"overpaid": 0.0, "returned": 0.0})
        if link["overpaid"] <= 0:
            if amount >= round2(exp["amount"]):
                raise ChairmanError(f"Vratka {amount:g} Kč musí být nižší než výdaj „{exp['description']}“ ({exp['amount']:g} Kč)")
            set_overpayment(conn, expense_id, exp["amount"] - amount, exp["amount"], attach_loose=False)
        elif amount > round2(link["overpaid"] - link["returned"]):
            raise ChairmanError(f"Vratka {amount:g} Kč je vyšší než zbývající přeplatek "
                                f"{round2(link['overpaid'] - link['returned']):g} Kč u výdaje „{exp['description']}“")
        desc += f": {exp['description']}"
    _insert(conn, RETURN, date_str, amount, desc, expense_id, note)


def learn_account(conn, svj: dict, counter_account: str, message: str) -> str:
    """Podle jména ve zprávě si zapamatuje účet předsedy (jen dokud není vyplněný v Nastavení)."""
    acc = normalize_account(counter_account or "")
    if (svj.get("chairman_bank_account") or "") or len(acc) < 4 or not name_in_text(svj.get("chairman_name") or "", message):
        return ""
    conn.execute("UPDATE svj_info SET chairman_bank_account = ? WHERE id = 1", (acc,))
    svj["chairman_bank_account"] = acc
    return acc


def detach_expense(conn, expense_id: int):
    """Před smazáním výdaje: přeplatek patřil k témuž převodu, vratka je samostatný pohyb a zůstává."""
    conn.execute("DELETE FROM accounting_manual_entries WHERE expense_id = ? AND kind = ?", (expense_id, OVERPAID))
    conn.execute("UPDATE accounting_manual_entries SET expense_id = NULL WHERE expense_id = ?", (expense_id,))


def mark_paid_via_chairman(conn, ids: list) -> int:
    """Náklady zapsané jako placené přímo z účtu SVJ změní na výdaje předsedy proplacené týž den.
    Zůstatek banky, náklady ani fond oprav se nemění."""
    changed = 0
    for expense_id in ids:
        changed += conn.execute("""
            UPDATE expenses SET payer = 'chairman', chairman_reimbursed = 1, reimbursement_date = date, reimbursement_note = ?
            WHERE id = ? AND payer = 'svj_bank' AND amount > 0
        """, (IMPORT_NOTE, expense_id)).rowcount
    return changed
